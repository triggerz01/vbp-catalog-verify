# -*- coding: utf-8 -*-
"""药品集采与医保目录交叉核验系统 · Flask 后端
选项 1：传统动态网站（Flask + SQLite + Jinja），SQL 全部手写、服务端执行，不用 ORM。
角色权限在应用层 + SQL 层实现（SQLite 不支持 GRANT）。
"""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.exceptions import NotFound

from db import query, query_one, get_db, close_db
import llm as llmmod

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.teardown_appcontext(close_db)

ROLES = {"admin": "管理员", "hospital": "医院采购", "pharma": "药企合规",
         "researcher": "研究员", "public": "公众"}
PROVINCES = ["北京", "天津", "上海", "重庆", "河北", "山西", "辽宁", "吉林", "黑龙江",
             "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南",
             "广东", "海南", "四川", "贵州", "云南", "陕西", "甘肃", "青海", "内蒙古",
             "广西", "西藏", "宁夏", "新疆"]


def province_choices():
    """表单列出所有已收录省份，避免保存时遗漏数据库中的值。"""
    return sorted(set(PROVINCES) | {r["province"] for r in query("SELECT DISTINCT province FROM supply_province")})


def unmatched_selected_catalog():
    """仅核对中选记录关联的品种；一个品种的多条批文只显示一次。"""
    return query(
        "SELECT DISTINCT d.generic_name, d.core_name FROM selected_item s "
        "JOIN drug d ON d.drug_id=s.drug_id WHERE NOT EXISTS("
        " SELECT 1 FROM catalog_entry c WHERE c.norm_name LIKE '%'||d.core_name||'%'"
        " OR d.core_name LIKE '%'||c.norm_name||'%')")


def comparable_price_gaps(limit=20):
    """只比较同批次、同品规、同包装的真实清单价格。"""
    return query(
        "SELECT s.product_name,s.dosage_form,s.specification,s.pack_desc,s.pack_qty,s.pack_unit,"
        " COUNT(*) n,COUNT(DISTINCT s.manufacturer_id) mfr_count,"
        " ROUND(MIN(s.price),2) pmin,ROUND(MAX(s.price),2) pmax,"
        " ROUND(MAX(s.price)-MIN(s.price),2) gap"
        " FROM selected_item s WHERE s.data_kind='真实' AND s.manufacturer_id IS NOT NULL"
        " GROUP BY s.batch_id,s.product_name,s.dosage_form,s.specification,"
        " s.pack_desc,s.pack_qty,s.pack_unit"
        " HAVING COUNT(DISTINCT s.manufacturer_id)>1 AND MAX(s.price)-MIN(s.price)>1"
        " ORDER BY gap DESC LIMIT ?", (limit,))


def pagination_links(endpoint, page, page_count):
    args = request.args.to_dict(flat=True)
    args.pop("page", None)
    prev_url = url_for(endpoint, **args, page=page - 1) if page > 1 else None
    next_url = url_for(endpoint, **args, page=page + 1) if page < page_count else None
    return prev_url, next_url


AUDIT_ACTIONS = {"insert": "新增", "update": "编辑", "delete": "删除", "invalidate": "标记失效"}


def audit_db():
    """在管理员使用审计功能时，为旧数据库补建审计表。"""
    db = get_db()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone():
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        ddl = schema.split("-- audit_log: begin", 1)[1].split("-- audit_log: end", 1)[0]
        db.executescript("BEGIN IMMEDIATE;\n" + ddl + "COMMIT;")
    return db


# ---------- 登录与角色 ----------
def verify_pw(pw, stored):
    try:
        head, salt, h = stored.split("$")
        it = int(head.split(":")[2])
        return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), it).hex() == h
    except Exception:
        return False


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return query_one("SELECT * FROM user_account WHERE user_id=?", (uid,))


@app.context_processor
def inject_user():
    return {"me": current_user(), "ROLES": ROLES}


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        u = current_user()
        if not u or u["role"] != "admin":
            abort(403)
        return f(*a, **kw)
    return wrapper


# ---------- 登录 / 注销 ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = query_one("SELECT * FROM user_account WHERE username=?", (request.form["username"].strip(),))
        if u and verify_pw(request.form["password"], u["password_hash"]):
            session["uid"] = u["user_id"]
            flash(f"已登录：{u['display_name']}（{ROLES[u['role']]}）", "ok")
            destination = request.args.get("next", "")
            parsed = urlsplit(destination)
            if not (destination.startswith("/") and not destination.startswith("//")
                    and not parsed.scheme and not parsed.netloc and "\\" not in destination
                    and all(ord(ch) >= 32 for ch in destination)):
                destination = url_for("workspace")
            return redirect(destination)
        flash("账号或口令不正确", "err")
    accounts = query("SELECT username,display_name,role FROM user_account ORDER BY user_id")
    return render_template("login.html", accounts=accounts)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------- 工作台 ----------
@app.route("/")
def index():
    stats = {
        "selected": query_one("SELECT COUNT(*) c FROM selected_item")["c"],
        "mfr": query_one("SELECT COUNT(*) c FROM manufacturer")["c"],
        "catalog": query_one("SELECT COUNT(*) c FROM catalog_entry")["c"],
        "violation": query_one("SELECT COUNT(*) c FROM violation")["c"],
        "conflict": query_one("SELECT COUNT(*) c FROM v_violation_conflict")["c"],
        "no_approval": query_one("SELECT COUNT(*) c FROM v_catalog_no_approval")["c"],
    }
    conflicts = query("SELECT * FROM v_violation_conflict")
    drug_kinds = query("SELECT data_kind, COUNT(*) n FROM drug GROUP BY data_kind ORDER BY data_kind")
    province_kinds = query("SELECT data_kind, COUNT(*) n FROM supply_province GROUP BY data_kind ORDER BY data_kind")
    return render_template("index.html", stats=stats, conflicts=conflicts,
                           drug_kinds=drug_kinds, province_kinds=province_kinds)


# ---------- 角色工作台（登录后按服务端角色渲染） ----------
@app.route("/workspace")
@login_required
def workspace():
    u = current_user()
    role = u["role"]
    stats = {
        "selected": query_one("SELECT COUNT(*) c FROM selected_item")["c"],
        "mfr": query_one("SELECT COUNT(*) c FROM manufacturer")["c"],
        "catalog": query_one("SELECT COUNT(*) c FROM catalog_entry")["c"],
        "violation": query_one("SELECT COUNT(*) c FROM violation")["c"],
        "conflict": query_one("SELECT COUNT(*) c FROM v_violation_conflict")["c"],
        "no_approval": query_one("SELECT COUNT(*) c FROM v_catalog_no_approval")["c"],
        "announcement": query_one("SELECT COUNT(*) c FROM announcement")["c"],
    }
    conflicts = query("SELECT * FROM v_violation_conflict")
    not_in_catalog = unmatched_selected_catalog()
    price_gap = comparable_price_gaps(10)
    ctx = {"u": u, "stats": stats, "conflicts": conflicts,
           "not_in_catalog": not_in_catalog, "price_gap": price_gap}

    if role == "hospital":
        ctx["prov_count"] = query_one("SELECT COUNT(DISTINCT province) c FROM supply_province")["c"]
        ctx["province_kinds"] = query(
            "SELECT data_kind, COUNT(*) n, COUNT(DISTINCT province) provinces "
            "FROM supply_province GROUP BY data_kind ORDER BY data_kind")
        ctx["provinces"] = query("SELECT DISTINCT province FROM supply_province ORDER BY province")
        ctx["cat_ab"] = query("SELECT category,COUNT(*) n FROM catalog_entry GROUP BY category")
        return render_template("ws_hospital.html", **ctx)

    if role == "pharma":
        mid = request.args.get("mid", type=int)
        ctx["mfrs"] = query("SELECT manufacturer_id,name FROM manufacturer m WHERE EXISTS("
                            "SELECT 1 FROM selected_item s WHERE s.manufacturer_id=m.manufacturer_id) ORDER BY name")
        ctx["mid"] = mid
        if mid:
            ctx["sel_mfr"] = query_one("SELECT * FROM manufacturer WHERE manufacturer_id=?", (mid,))
            ctx["mfr_items"] = query("SELECT s.*,b.batch_no FROM selected_item s JOIN vbp_batch b ON b.batch_id=s.batch_id WHERE s.manufacturer_id=? ORDER BY s.seq_no", (mid,))
            ctx["mfr_viols"] = query("SELECT * FROM violation WHERE manufacturer=(SELECT name FROM manufacturer WHERE manufacturer_id=?)", (mid,))
            ctx["mfr_stat"] = query_one("SELECT COUNT(*) n,ROUND(AVG(price),2) avg_p FROM selected_item WHERE manufacturer_id=?", (mid,))
        ctx["no_approval_list"] = query("SELECT * FROM v_catalog_no_approval")
        return render_template("ws_pharma.html", **ctx)

    if role == "researcher":
        ctx["data_kind"] = query("SELECT data_kind,COUNT(*) n FROM selected_item GROUP BY data_kind")
        return render_template("ws_researcher.html", **ctx)

    if role == "admin":
        ctx["mock_stat"] = query("SELECT data_kind,COUNT(*) n FROM selected_item GROUP BY data_kind")
        ctx["drug_kinds"] = query("SELECT data_kind, COUNT(*) n FROM drug GROUP BY data_kind ORDER BY data_kind")
        ctx["province_kinds"] = query(
            "SELECT data_kind, COUNT(*) n FROM supply_province GROUP BY data_kind ORDER BY data_kind")
        ctx["recent_operations"] = audit_db().execute(
            "SELECT * FROM audit_log ORDER BY created_at DESC, log_id DESC LIMIT 20").fetchall()
        ctx["audit_actions"] = AUDIT_ACTIONS
        return render_template("ws_admin.html", **ctx)

    return redirect(url_for("index"))


# ---------- 中选记录：组合检索 ----------
@app.route("/selected")
def selected():
    q = request.args.get("q", "").strip()
    mfr = request.args.get("mfr", "").strip()
    remark = request.args.get("remark", "").strip()
    prov = request.args.get("province", "").strip()
    raw_min, raw_max = request.args.get("pmin", "").strip(), request.args.get("pmax", "").strip()
    error = None
    prices = []
    for label, raw in (("最低价", raw_min), ("最高价", raw_max)):
        if not raw:
            prices.append(None)
            continue
        try:
            price = Decimal(raw)
        except InvalidOperation:
            price = None
        if price is None or not price.is_finite() or price < 0:
            error = f"{label}须填写非负数字。"
            break
        prices.append(float(price))
    if not error and prices[0] is not None and prices[1] is not None and prices[0] > prices[1]:
        error = "最低价不能高于最高价。"

    from_sql = ("FROM selected_item s "
                "LEFT JOIN manufacturer m ON m.manufacturer_id=s.manufacturer_id "
                "LEFT JOIN drug d ON d.drug_id=s.drug_id "
                "JOIN vbp_batch b ON b.batch_id=s.batch_id WHERE 1=1 ")
    args = []
    if q:
        from_sql += " AND s.product_name LIKE ?"
        args.append(f"%{q}%")
    if mfr:
        from_sql += " AND m.name LIKE ?"
        args.append(f"%{mfr}%")
    if remark:
        from_sql += " AND s.remark=?"
        args.append(remark)
    if prov:
        from_sql += " AND EXISTS(SELECT 1 FROM supply_province sp WHERE sp.selected_id=s.selected_id AND sp.province=?)"
        args.append(prov)
    if not error and prices[0] is not None:
        from_sql += " AND s.price>=?"
        args.append(prices[0])
    if not error and prices[1] is not None:
        from_sql += " AND s.price<=?"
        args.append(prices[1])
    total = query_one("SELECT COUNT(*) c " + from_sql, args)["c"] if not error else 0
    page_count = max(1, (total + 24) // 25)
    page = max(1, min(request.args.get("page", 1, type=int) or 1, page_count))
    rows = query("SELECT s.*, m.name mfr_name, d.generic_name, d.approval_no, b.batch_no "
                 + from_sql + " ORDER BY s.seq_no,s.selected_id LIMIT 25 OFFSET ?",
                 [*args, (page - 1) * 25]) if not error else []
    prev_url, next_url = pagination_links("selected", page, page_count)
    provinces = query("SELECT DISTINCT province FROM supply_province ORDER BY province")
    return render_template("selected.html", rows=rows, provinces=provinces,
                           total=total, page=page, page_count=page_count,
                           prev_url=prev_url, next_url=next_url, error=error)


@app.route("/selected/<int:sid>")
def selected_detail(sid):
    s = query_one("SELECT * FROM v_selected_full WHERE selected_id=?", (sid,))
    if not s:
        abort(404)
    provs = query("SELECT province,data_kind FROM supply_province WHERE selected_id=?", (sid,))
    approval = query_one("SELECT s.data_kind AS selected_data_kind,s.batch_id,s.pack_desc,s.pack_qty,s.pack_unit,"
                         " d.data_kind,d.status FROM selected_item s "
                         "LEFT JOIN drug d ON d.drug_id=s.drug_id WHERE s.selected_id=?", (sid,))
    # 价格对比要求同批次、同剂型规格和包装，且数据性质相同。
    peers = query("SELECT s.selected_id,s.seq_no,m.name mfr,s.price,s.remark FROM selected_item s "
                  "LEFT JOIN manufacturer m ON m.manufacturer_id=s.manufacturer_id "
                  "WHERE s.batch_id=? AND s.product_name=? AND s.dosage_form IS ? "
                  "AND s.specification IS ? AND s.pack_desc IS ? AND s.pack_qty IS ? "
                  "AND s.pack_unit IS ? AND s.data_kind=? AND s.selected_id<>? ORDER BY s.price",
                  (approval["batch_id"], s["product_name"], s["dosage_form"], s["specification"],
                   approval["pack_desc"], approval["pack_qty"], approval["pack_unit"],
                   approval["selected_data_kind"], sid))
    # 关联违规（企业名+药品名弱关联）
    viols = query("SELECT v.* FROM violation v JOIN manufacturer m ON m.name=v.manufacturer "
                  "WHERE v.product_name=? AND m.manufacturer_id=(SELECT manufacturer_id FROM selected_item WHERE selected_id=?)",
                  (s["product_name"], sid))
    # 目录匹配（按核心名）
    cats = query("SELECT c.* FROM catalog_entry c WHERE c.norm_name IN "
                 "(SELECT core_name FROM drug WHERE drug_id=(SELECT drug_id FROM selected_item WHERE selected_id=?)) "
                 "OR EXISTS(SELECT 1 FROM drug d WHERE d.drug_id=(SELECT drug_id FROM selected_item WHERE selected_id=?) "
                 "AND (c.norm_name LIKE '%'||d.core_name||'%' OR d.core_name LIKE '%'||c.norm_name||'%'))",
                 (sid, sid))
    history = []
    u = current_user()
    if u and u["role"] == "admin":
        history = audit_db().execute(
            "SELECT * FROM audit_log WHERE target_table='selected_item' AND target_id=? "
            "ORDER BY created_at DESC, log_id DESC", (sid,)).fetchall()
    return render_template("selected_detail.html", s=s, provs=provs, approval=approval,
                           peers=peers, viols=viols, cats=cats, history=history,
                           audit_actions=AUDIT_ACTIONS)


# ---------- 医保目录 ----------
@app.route("/catalog")
def catalog():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "").strip()
    sql = "SELECT * FROM catalog_entry WHERE 1=1"
    args = []
    if q:
        sql += " AND product_name LIKE ?"
        args.append(f"%{q}%")
    if cat:
        sql += " AND category=?"
        args.append(cat)
    sql += " ORDER BY CAST(catalog_no AS INTEGER), entry_id LIMIT 300"
    rows = query(sql, args)
    return render_template("catalog.html", rows=rows)


# ---------- 企业 ----------
@app.route("/manufacturers")
def manufacturers():
    q = request.args.get("q", "").strip()
    scope = "all" if request.args.get("scope") == "all" else "selected"
    from_sql = ("FROM manufacturer m LEFT JOIN selected_item s "
                "ON s.manufacturer_id=m.manufacturer_id WHERE m.name LIKE ? "
                "GROUP BY m.manufacturer_id")
    if scope == "selected":
        from_sql += " HAVING COUNT(s.selected_id)>0"
    args = (f"%{q}%",)
    total = query_one("SELECT COUNT(*) c FROM (SELECT m.manufacturer_id " + from_sql + ")", args)["c"]
    page_count = max(1, (total + 24) // 25)
    page = max(1, min(request.args.get("page", 1, type=int) or 1, page_count))
    rows = query("SELECT m.*, COUNT(s.selected_id) n, ROUND(AVG(s.price),2) avg_p "
                 + from_sql + " ORDER BY n DESC,m.name LIMIT 25 OFFSET ?", (*args, (page - 1) * 25))
    prev_url, next_url = pagination_links("manufacturers", page, page_count)
    return render_template("manufacturers.html", rows=rows, scope=scope, total=total,
                           page=page, page_count=page_count,
                           prev_url=prev_url, next_url=next_url)


@app.route("/manufacturers/<int:mid>")
def manufacturer_detail(mid):
    m = query_one("SELECT * FROM manufacturer WHERE manufacturer_id=?", (mid,))
    if not m:
        abort(404)
    items = query("SELECT s.*, b.batch_no FROM selected_item s JOIN vbp_batch b ON b.batch_id=s.batch_id "
                  "WHERE s.manufacturer_id=? ORDER BY s.seq_no", (mid,))
    viols = query("SELECT * FROM violation WHERE manufacturer=?", (m["name"],))
    return render_template("manufacturer_detail.html", m=m, items=items, viols=viols)


# ---------- 违规名单 ----------
@app.route("/violations")
def violations():
    rows = query("SELECT v.*, a.title src_title, a.url src_url FROM violation v "
                 "LEFT JOIN announcement a ON a.announcement_id=v.source_announcement_id")
    return render_template("violations.html", rows=rows)


# ---------- 核验中心 ----------
@app.route("/verify")
@login_required
def verify():
    conflict = query("SELECT * FROM v_violation_conflict")
    no_approval = query("SELECT * FROM v_catalog_no_approval")
    approval_total = query_one("SELECT COUNT(*) c FROM v_catalog_approval_status")["c"]
    approval_matched = approval_total - len(no_approval)
    # 集采品种未入医保目录（按核心名找空）
    not_in_catalog = unmatched_selected_catalog()
    price_gap = comparable_price_gaps(20)
    return render_template("verify.html", conflict=conflict, no_approval=no_approval,
                           approval_total=approval_total, approval_matched=approval_matched,
                           not_in_catalog=not_in_catalog, price_gap=price_gap)


# ---------- 统计分析 ----------
@app.route("/stats")
@login_required
def stats():
    by_remark = query("SELECT remark, COUNT(*) n, ROUND(AVG(price),2) avg_p FROM selected_item GROUP BY remark")
    by_mfr = query("SELECT m.name, COUNT(*) n, ROUND(AVG(s.price),2) avg_p, ROUND(MIN(s.price),2) mn, ROUND(MAX(s.price),2) mx "
                   "FROM selected_item s JOIN manufacturer m ON m.manufacturer_id=s.manufacturer_id "
                   "GROUP BY m.name HAVING n>=2 ORDER BY n DESC, avg_p DESC LIMIT 15")
    by_cat = query("SELECT category, COUNT(*) n FROM catalog_entry GROUP BY category")
    by_prov = query("SELECT province, data_kind, COUNT(*) n FROM supply_province "
                    "GROUP BY province, data_kind ORDER BY n DESC LIMIT 15")
    top_price = query("SELECT s.product_name, m.name mfr, s.price, s.remark FROM selected_item s "
                      "LEFT JOIN manufacturer m ON m.manufacturer_id=s.manufacturer_id ORDER BY s.price DESC LIMIT 10")
    return render_template("stats.html", by_remark=by_remark, by_mfr=by_mfr, by_cat=by_cat,
                           by_prov=by_prov, top_price=top_price)


# ---------- 公告（来源追溯） ----------
@app.route("/announcements")
def announcements():
    rows = query("SELECT a.*, (SELECT COUNT(*) FROM selected_item s WHERE s.source_announcement_id=a.announcement_id) n_sel,"
                 " (SELECT COUNT(*) FROM catalog_entry c WHERE c.source_announcement_id=a.announcement_id) n_cat,"
                 " (SELECT COUNT(*) FROM violation v WHERE v.source_announcement_id=a.announcement_id) n_vio"
                 " FROM announcement a")
    return render_template("announcements.html", rows=rows)


# ---------- 大模型 API 设置（key 存本机进程，Cookie 只存随机标识） ----------
@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        if request.form.get("clear_key") == "1":
            llmmod.clear_session_key(session)
            flash("已清除当前会话保存的 API key，并停用环境变量回退", "ok")
        elif request.form.get("llm_key", "").strip():
            llmmod.set_session_key(session, request.form["llm_key"].strip())
            flash("已保存 API 设置（key 暂存于本机服务进程）", "ok")
        else:
            # 空输入仅修改地址和模型，保留已配置的 key。
            has_key = bool(llmmod.get_config(session)["key"])
            flash("已保存地址和模型，原 API key 已保留" if has_key
                  else "已保存地址和模型，尚未配置 API key", "ok")
        session["llm_base_url"] = request.form.get("llm_base_url", "").strip() or llmmod.DEFAULT_BASE_URL
        session["llm_model"] = request.form.get("llm_model", "").strip() or llmmod.DEFAULT_MODEL
        return redirect(url_for("ask"))
    cfg = llmmod.get_config(session)
    return render_template("settings.html", base_url=cfg["base_url"],
                           model=cfg["model"], has_key=bool(cfg["key"]))


# ---------- 自然语言查询（Text2SQL，增量功能，不替代原查询） ----------
@app.route("/ask", methods=["GET", "POST"])
def ask():
    u = current_user()
    role = u["role"] if u else None
    ctx = {"question": "", "sql": "", "rows": None, "cols": None,
           "error": None, "elapsed": None, "truncated": False}
    if request.method == "POST":
        q = request.form.get("question", "").strip()
        edited = request.form.get("edited_sql", "").strip()
        cfg = llmmod.get_config(session)
        if not edited and not q:
            ctx["error"] = "请输入问题或 SQL。"
            return render_template("ask.html", **ctx)
        if not edited and not cfg["key"]:
            flash("请先在「API 设置」里填入大模型 API key", "err")
            return redirect(url_for("settings"))
        ctx["question"] = q
        if edited:
            sql = llmmod.clean_sql(edited)
        else:
            try:
                sql = llmmod.generate_sql(q, role, cfg)
            except Exception as exc:
                ctx["error"] = f"调用大模型失败：{exc}"
                return render_template("ask.html", **ctx)
        ctx["sql"] = sql
        started = time.perf_counter()
        try:
            ctx["rows"], ctx["cols"], _, ctx["truncated"] = llmmod.execute_safe_query(
                get_db(), sql, role)
        except sqlite3.Error as exc:
            if not edited:  # 仅在模型生成了语法错误时回喂修正一次。
                try:
                    sql = llmmod.generate_sql(q, role, cfg, error_hint=str(exc))
                    ctx["sql"] = sql
                    ctx["rows"], ctx["cols"], _, ctx["truncated"] = llmmod.execute_safe_query(
                        get_db(), sql, role)
                except (llmmod.UnsafeQueryError, llmmod.QueryLimitError, sqlite3.Error) as retry_exc:
                    ctx["error"] = f"查询失败：{retry_exc}"
                except Exception as retry_exc:
                    ctx["error"] = f"调用大模型失败：{retry_exc}"
            else:
                ctx["error"] = f"查询失败：{exc}"
        except (llmmod.UnsafeQueryError, llmmod.QueryLimitError) as exc:
            ctx["error"] = str(exc)
        if ctx["rows"] is not None:
            ctx["elapsed"] = round(time.perf_counter() - started, 3)
    return render_template("ask.html", **ctx)


# ---------- 数据管理（仅 admin）：中选记录 CRUD ----------
def admin_csrf_token():
    token = session.get("admin_csrf_token")
    if not isinstance(token, str) or len(token) != 43:
        token = secrets.token_urlsafe(32)
        session["admin_csrf_token"] = token
    return token


app.jinja_env.globals["admin_csrf_token"] = admin_csrf_token


def require_admin_csrf():
    token = session.get("admin_csrf_token")
    submitted = request.form.get("csrf_token", "")
    if not isinstance(token, str) or not submitted or not secrets.compare_digest(token, submitted):
        abort(400)


def selected_snapshot(db, sid):
    row = db.execute("SELECT * FROM selected_item WHERE selected_id=?", (sid,)).fetchone()
    if row is None:
        return None
    snapshot = dict(row)
    snapshot["supply_provinces"] = [
        dict(p) for p in db.execute(
            "SELECT province,data_kind FROM supply_province WHERE selected_id=? ORDER BY province", (sid,))
    ]
    return json.dumps(snapshot, ensure_ascii=False, indent=2)


def log_selected_change(db, sid, action, old_value, new_value, reason):
    # 应用层可直接取得当前账号和操作原因；与业务写入共用连接和事务。
    db.execute(
        "INSERT INTO audit_log(operator,action,target_table,target_id,old_value,new_value,reason) "
        "VALUES(?,?,'selected_item',?,?,?,?)",
        (current_user()["username"], action, sid, old_value, new_value, reason))


@app.route("/admin/selected/new", methods=["GET", "POST"])
@admin_required
def admin_selected_new():
    if request.method == "POST":
        require_admin_csrf()
        f = request.form
        db = audit_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            # SQLite 默认可能复用已删除的最大主键，审计历史必须保留原有归属。
            sid = db.execute(
                "SELECT MAX(COALESCE((SELECT MAX(selected_id) FROM selected_item), 0), "
                "COALESCE((SELECT MAX(target_id) FROM audit_log WHERE target_table='selected_item'), 0)) + 1"
            ).fetchone()[0]
            db.execute(
                "INSERT INTO selected_item(selected_id,batch_id,drug_id,seq_no,product_name,dosage_form,specification,"
                "pack_qty,pack_unit,manufacturer_id,price,remark,status,source_announcement_id,data_kind)"
                " VALUES(?,1,NULL,?,?,?,?,?,?,?,?,?,'有效',NULL,'模拟')",
                (sid, int(f["seq_no"]), f["product_name"], f["dosage_form"], f["specification"],
                 int(f["pack_qty"] or 0), f["pack_unit"], int(f["manufacturer_id"]),
                 float(f["price"]), f["remark"]))
            for p in request.form.getlist("provinces"):
                db.execute("INSERT OR IGNORE INTO supply_province(selected_id,province,data_kind) VALUES(?,?,'模拟')", (sid, p))
            log_selected_change(db, sid, "insert", None, selected_snapshot(db, sid), "管理员新增中选记录")
            db.execute("COMMIT")
            flash("已新增中选记录", "ok")
            return redirect(url_for("selected_detail", sid=sid))
        except Exception as e:
            db.rollback()
            flash(f"新增失败：{e}", "err")
    mfrs = query("SELECT manufacturer_id,name FROM manufacturer ORDER BY name")
    return render_template("admin_selected_form.html", mfrs=mfrs, s=None,
                           province_options=province_choices(), real_provs=[])


@app.route("/admin/selected/<int:sid>/edit", methods=["GET", "POST"])
@admin_required
def admin_selected_edit(sid):
    s = query_one("SELECT * FROM selected_item WHERE selected_id=?", (sid,))
    if not s:
        abort(404)
    # 官方清单行保留原文和来源；管理表单只允许编辑模拟记录。
    if s["data_kind"] != "模拟":
        abort(403)
    if request.method == "POST":
        require_admin_csrf()
        f = request.form
        db = audit_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            old_value = selected_snapshot(db, sid)
            if old_value is None:
                abort(404)
            db.execute("UPDATE selected_item SET product_name=?,dosage_form=?,specification=?,price=?,"
                       "remark=?,status=?,manufacturer_id=? WHERE selected_id=?",
                       (f["product_name"], f["dosage_form"], f["specification"], float(f["price"]),
                        f["remark"], f["status"], int(f["manufacturer_id"]), sid))
            # 表单只管理模拟省份；真实省份来自公告，不能因编辑其它字段而丢失。
            db.execute("DELETE FROM supply_province WHERE selected_id=? AND data_kind='模拟'", (sid,))
            for p in request.form.getlist("provinces"):
                db.execute("INSERT OR IGNORE INTO supply_province(selected_id,province,data_kind) VALUES(?,?,'模拟')", (sid, p))
            log_selected_change(db, sid, "update", old_value, selected_snapshot(db, sid), "管理员编辑中选记录")
            db.execute("COMMIT")
            flash("已保存", "ok")
            return redirect(url_for("selected_detail", sid=sid))
        except NotFound:
            db.rollback()
            raise
        except Exception as e:
            db.rollback()
            flash(f"保存失败：{e}", "err")
    mfrs = query("SELECT manufacturer_id,name FROM manufacturer ORDER BY name")
    provs = [r["province"] for r in query(
        "SELECT province FROM supply_province WHERE selected_id=? AND data_kind='模拟'", (sid,))]
    real_provs = [r["province"] for r in query(
        "SELECT province FROM supply_province WHERE selected_id=? AND data_kind='真实'", (sid,))]
    return render_template("admin_selected_form.html", mfrs=mfrs, s=s, provs=provs,
                           real_provs=real_provs, province_options=province_choices())


@app.route("/admin/selected/<int:sid>/delete", methods=["POST"])
@admin_required
def admin_selected_delete(sid):
    s = query_one("SELECT data_kind FROM selected_item WHERE selected_id=?", (sid,))
    if not s:
        abort(404)
    if s["data_kind"] != "模拟":
        abort(403)
    require_admin_csrf()
    db = audit_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        old_value = selected_snapshot(db, sid)
        db.execute("DELETE FROM supply_province WHERE selected_id=?", (sid,))
        db.execute("DELETE FROM selected_item WHERE selected_id=?", (sid,))
        if old_value is not None:
            log_selected_change(db, sid, "delete", old_value, None, "管理员删除中选记录")
        db.execute("COMMIT")
        flash("已删除", "ok")
    except Exception as e:
        db.rollback()
        flash(f"删除失败：{e}", "err")
    return redirect(url_for("selected"))


# ---------- 违规记录处理：将中选记录标记失效（核验闭环写操作） ----------
@app.route("/admin/selected/<int:sid>/invalidate", methods=["POST"])
@admin_required
def admin_selected_invalidate(sid):
    require_admin_csrf()
    db = audit_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        old_value = selected_snapshot(db, sid)
        db.execute("UPDATE selected_item SET status='失效' WHERE selected_id=?", (sid,))
        if old_value is not None:
            log_selected_change(db, sid, "invalidate", old_value, selected_snapshot(db, sid),
                                "管理员标记失效（核验处置）")
    flash("已将该中选记录标记为「失效」，核验矛盾随之消除", "ok")
    return redirect(url_for("verify"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=bool(os.environ.get("APP_DEBUG")))
