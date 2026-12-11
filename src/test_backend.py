# -*- coding: utf-8 -*-
"""端到端测试：在库副本上运行，不改动样本库。运行：python test_backend.py"""
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="medtest_"))
shutil.copy(os.environ.get("DB_PATH", ROOT / "med_stat.sqlite"), TMP / "test.sqlite")
os.environ["DB_PATH"] = str(TMP / "test.sqlite")

import app as appmod

app = appmod.app
app.config["TESTING"] = True

passed, failed = 0, 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK {name}")
    else:
        failed += 1
        print(f"  FAIL {name}")


def login(c, u="admin", p="meddemo"):
    return c.post("/login", data={"username": u, "password": p}, follow_redirects=True)


def count_conflict():
    cx = sqlite3.connect(os.environ["DB_PATH"])
    n = cx.execute("SELECT COUNT(*) FROM v_violation_conflict").fetchone()[0]
    cx.close()
    return n


def audit_rows():
    with closing(sqlite3.connect(os.environ["DB_PATH"])) as cx:
        cx.row_factory = sqlite3.Row
        return cx.execute("SELECT * FROM audit_log ORDER BY log_id").fetchall()


def main():
    c = app.test_client()
    if not os.environ.get("SECRET_KEY"):
        check("未配置密钥时不用公开固定密钥", app.secret_key != "med-stat-demo-key")
    print("== 公共页面（未登录） ==")
    for path in ["/", "/selected", "/catalog", "/manufacturers", "/violations", "/announcements"]:
        check(f"GET {path} =200", c.get(path).status_code == 200)
    check("GET /login =200", c.get("/login").status_code == 200)
    check("未登录 /verify 跳登录(302)", c.get("/verify").status_code == 302)
    check("未登录 /stats 跳登录(302)", c.get("/stats").status_code == 302)

    print("== 公共首页（无角色全集/无演示口令） ==")
    r = c.get("/")
    check("首页无角色卡片全集", "按角色使用".encode() not in r.data)
    check("首页无各角色工作台标题", "医院采购工作台".encode() not in r.data and "数据管理工作台".encode() not in r.data)
    check("首页无演示口令", "meddemo".encode() not in r.data)
    check("首页含核心查询", "查询中选与价格".encode() in r.data)

    print("== 检索与详情（公开） ==")
    check("检索吡拉西坦含结果", "吡拉西坦注射液".encode() in c.get("/selected?q=吡拉西坦").data)
    r = c.get("/selected?pmin=abc")
    check("错误价格输入显示提示而非 500", r.status_code == 200 and "须填写非负数字".encode() in r.data)
    r = c.get("/selected?pmin=10&pmax=5")
    check("价格上下界倒置有提示", r.status_code == 200 and "最低价不能高于最高价".encode() in r.data)
    r = c.get("/selected?page=2")
    check("中选记录按 25 条分页", r.status_code == 200 and "共 121 条".encode() in r.data
          and "第 2 / 5 页".encode() in r.data and r.data.count(b"<tr>") == 26)
    r = c.get("/manufacturers")
    check("企业默认只列有中选记录者并分页", r.status_code == 200 and "共 75 家".encode() in r.data
          and r.data.count(b"<tr>") == 26)
    r = c.get("/manufacturers?scope=all&q=珠海和凡")
    check("企业可搜索全部来源企业", r.status_code == 200 and "珠海和凡".encode() in r.data)
    r = c.get("/selected/16")
    check("中选16详情=200", r.status_code == 200)
    check("公开详情不显示内部审计", "变更历史".encode() not in r.data)
    check("中选16含珠海和凡", "珠海和凡".encode() in r.data)
    check("中选16命中违规弱关联", "违规记录".encode() in r.data)
    check("中选16含目录匹配吡拉西坦", "1132".encode() in r.data)
    check("详情不比较不同包装规格的价格", "暂无可直接比较的同品规记录".encode() in r.data)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    check("历史证据视图区分无证据与现行待核实", cx.execute(
        "SELECT COUNT(*) FROM v_catalog_no_approval").fetchone()[0] == 0 and cx.execute(
        "SELECT COUNT(*) FROM v_catalog_approval_status WHERE historical_approval_count>0"
        ).fetchone()[0] == 76)
    check("内部 ANN 编号不冒充官方公告文号", cx.execute(
        "SELECT COUNT(*) FROM announcement WHERE notice_no LIKE 'ANN-%'").fetchone()[0] == 0
        and cx.execute("SELECT COUNT(*) FROM violation WHERE notice_no LIKE 'ANN-%'").fetchone()[0] == 0)
    cx.close()
    with app.app_context():
        gaps = appmod.comparable_price_gaps()
    check("价差核验排除吡拉西坦不同规格包装", all(
        p["product_name"] != "吡拉西坦注射液" for p in gaps))

    print("== 角色工作台：五种身份内容不同 ==")
    check("未登录 /workspace 跳登录(302)", c.get("/workspace").status_code == 302)
    r = login(c, "hospital01")
    check("医院登录默认进工作台", "医院采购工作台".encode() in r.data)
    check("医院台含违规风险", "违规风险".encode() in r.data)
    check("医院台无数据管理术语", "数据管理工作台".encode() not in r.data and "标记失效".encode() not in r.data)
    r = c.post("/login?next=https://example.org", data={"username": "hospital01", "password": "meddemo"})
    check("登录拒绝外站 next 跳转", r.status_code == 302 and r.headers["Location"] == "/workspace")
    c.get("/logout")
    r = login(c, "pharma01")
    check("药企台", "药企合规工作台".encode() in r.data)
    check("药企台用选择企业(非我司)", "选择企业".encode() in r.data and "我司".encode() not in r.data)
    check("药企台含竞争价格", "竞争价格".encode() in r.data)
    c.get("/logout")
    r = login(c, "researcher01")
    check("研究员台", "研究员工作台".encode() in r.data)
    check("研究员台含四类核验", "四类交叉核验".encode() in r.data)
    check("研究员台含核验口径", "核验口径".encode() in r.data)
    check("研究员台无管理操作", "标记失效".encode() not in r.data and "新增中选".encode() not in r.data)
    check("研究员详情不显示内部审计", "变更历史".encode() not in c.get("/selected/16").data)
    # 研究员可读核验中心
    r = c.get("/verify")
    check("研究员可读核验中心", r.status_code == 200)
    check("核验1珠海和凡", "珠海和凡".encode() in r.data)
    check("核验3西地那非/地夸磷索钠", "西地那非".encode() in r.data and "地夸磷索钠".encode() in r.data)
    check("历史批文结果标为待核实", "当前批准状态".encode() in r.data and "无有效批文".encode() not in r.data)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    cx.execute("INSERT INTO drug(approval_no,generic_name,core_name,manufacturer_id,status,data_kind) "
               "VALUES('TEST-NON-SELECTED','测试非中选药品','测试非中选药品',1,'在产','模拟')")
    cx.commit()
    cx.close()
    check("目录核对不包含非中选药品", "测试非中选药品".encode() not in c.get("/verify").data)
    c.get("/logout")

    print("== 越权与管理员 ==")
    login(c, "researcher01")
    check("普通角色访问 admin=403", c.get("/admin/selected/new").status_code == 403)
    check("普通角色写操作=403", c.post("/admin/selected/16/invalidate").status_code == 403)
    c.get("/logout")
    r = login(c, "admin")
    check("管理员台", "数据管理工作台".encode() in r.data)
    check("管理员台含标记失效", "标记失效".encode() in r.data)
    check("管理员台含待处置冲突", "待处置冲突".encode() in r.data)
    new_form = c.get("/admin/selected/new")
    with c.session_transaction() as sess:
        csrf_token = sess.get("admin_csrf_token")
    check("管理表单生成 CSRF token", isinstance(csrf_token, str) and len(csrf_token) == 43)
    check("管理表单与工作台提交 CSRF token", b'name="csrf_token"' in new_form.data
          and b'name="csrf_token"' in r.data)
    check("管理员详情显示变更历史区域", "变更历史".encode() in c.get("/selected/16").data)
    audit_start = len(audit_rows())

    print("== 管理员 CRUD ==")
    check("无 CSRF token 的新增被拒绝", c.post("/admin/selected/new").status_code == 400)
    check("无 CSRF token 的标记失效被拒绝", c.post("/admin/selected/16/invalidate").status_code == 400)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    real_before = cx.execute(
        "SELECT product_name,price,data_kind,source_announcement_id FROM selected_item WHERE selected_id=16"
    ).fetchone()
    cx.close()
    real_detail = c.get("/selected/16").data
    check("真实中选详情标明来源边界", "清单记录·真实".encode() in real_detail
          and "真实公告记录保留原文".encode() in real_detail
          and b"/admin/selected/16/edit" not in real_detail)
    check("真实中选失效表单含 CSRF token", b'name="csrf_token"' in real_detail)
    check("真实中选编辑入口拒绝", c.get("/admin/selected/16/edit").status_code == 403)
    check("真实中选修改请求拒绝", c.post("/admin/selected/16/edit",
          data={"product_name": "伪造药品", "price": "999"}).status_code == 403)
    check("真实中选删除请求拒绝", c.post("/admin/selected/16/delete").status_code == 403)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    real_after = cx.execute(
        "SELECT product_name,price,data_kind,source_announcement_id FROM selected_item WHERE selected_id=16"
    ).fetchone()
    cx.close()
    check("真实中选原文保持不变", real_after == real_before)
    check("被拒绝的管理写入不记审计", len(audit_rows()) == audit_start)

    r = c.post("/admin/selected/new", data={
        "seq_no": 900, "product_name": "测试药品X", "dosage_form": "片剂",
        "specification": "10mg", "price": "9.9", "pack_qty": 1, "pack_unit": "盒",
        "manufacturer_id": 1, "remark": "中选药品", "provinces": ["北京", "山东"],
        "csrf_token": csrf_token}, follow_redirects=False)
    check("新增中选302", r.status_code == 302)
    sid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    check("新增后可访问详情", c.get(f"/selected/{sid}").status_code == 200)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    simulated = cx.execute(
        "SELECT data_kind,source_announcement_id FROM selected_item WHERE selected_id=?", (sid,)
    ).fetchone()
    cx.close()
    detail = c.get(f"/selected/{sid}").data
    check("模拟记录不冒用官方公告", simulated == ("模拟", None)
          and "清单记录·模拟".encode() in detail
          and "无官方来源公告".encode() in detail)
    check("无 CSRF token 的编辑被拒绝", c.post(f"/admin/selected/{sid}/edit").status_code == 400)
    check("无 CSRF token 的删除被拒绝", c.post(f"/admin/selected/{sid}/delete").status_code == 400)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    cx.execute("INSERT INTO supply_province(selected_id,province,data_kind) VALUES(?,?,'真实')", (sid, "青海"))
    cx.commit()
    cx.close()
    check("详情逐条标明真实省份", "青海 · 真实".encode() in c.get(f"/selected/{sid}").data)
    r = c.post(f"/admin/selected/{sid}/edit", data={
        "product_name": "测试药品X改", "dosage_form": "片剂", "specification": "20mg",
        "price": "12.5", "remark": "中选药品", "status": "有效", "manufacturer_id": 1,
        "provinces": ["北京"], "csrf_token": csrf_token})
    check("编辑302", r.status_code == 302)
    detail = c.get(f"/selected/{sid}").get_data(as_text=True)
    check("编辑后名称生效", "测试药品X改" in detail)
    check("管理员详情按倒序展示本条历史", "变更历史" in detail and
          0 <= detail.find("管理员编辑中选记录") < detail.find("管理员新增中选记录"))
    viewer = app.test_client()
    check("公众看不到操作人和变更历史", "变更历史" not in viewer.get(f"/selected/{sid}").get_data(as_text=True)
          and "管理员编辑中选记录" not in viewer.get(f"/selected/{sid}").get_data(as_text=True))
    cx = sqlite3.connect(os.environ["DB_PATH"])
    real_province = cx.execute("SELECT data_kind FROM supply_province WHERE selected_id=? AND province='青海'", (sid,)).fetchone()
    cx.close()
    check("编辑模拟省份保留真实省份", real_province == ("真实",))
    r = c.post("/admin/selected/new", data={
        "seq_no": 901, "product_name": "非法价", "dosage_form": "片剂", "specification": "1mg",
        "price": "-5", "pack_qty": 1, "pack_unit": "盒", "manufacturer_id": 1, "remark": "中选药品",
        "csrf_token": csrf_token},
        follow_redirects=True)
    check("负价格被CHECK拒绝", "失败".encode() in r.data)
    check("非法写入未记审计", len(audit_rows()) == audit_start + 2)
    before = count_conflict()
    c.post("/admin/selected/16/invalidate", data={"csrf_token": csrf_token})
    c.post("/admin/selected/17/invalidate", data={"csrf_token": csrf_token})
    after = count_conflict()
    check(f"核验闭环：标记失效后矛盾 {before}->{after}", after == before - 2)
    r = c.post(f"/admin/selected/{sid}/delete", data={"csrf_token": csrf_token})
    check("删除302", r.status_code == 302)
    check("删除后404", c.get(f"/selected/{sid}").status_code == 404)

    print("== 操作审计 ==")
    logs = audit_rows()[audit_start:]
    expected = [("insert", sid), ("update", sid), ("invalidate", 16),
                ("invalidate", 17), ("delete", sid)]
    actions_match = [(log["action"], log["target_id"]) for log in logs] == expected
    check("四类操作均留审计且目标正确", actions_match)
    check("日志含操作人、目标表、时间和原因", actions_match and all(
        log["operator"] == "admin" and log["target_table"] == "selected_item"
        and log["created_at"] and log["reason"] for log in logs))
    if actions_match:
        inserted, updated, first_invalid, second_invalid, deleted = logs
        old = json.loads(updated["old_value"])
        new = json.loads(updated["new_value"])
        check("新增、编辑、删除快照边界一致",
              inserted["old_value"] is None and updated["new_value"] == deleted["old_value"]
              and deleted["new_value"] is None)
        check("快照含价格、真实性和真实省份保留",
              old["price"] == 9.9 and new["price"] == 12.5 and new["data_kind"] == "模拟"
              and {(p["province"], p["data_kind"]) for p in old["supply_provinces"]}
              == {("北京", "模拟"), ("山东", "模拟"), ("青海", "真实")}
              and {(p["province"], p["data_kind"]) for p in new["supply_provinces"]}
              == {("北京", "模拟"), ("青海", "真实")})
        check("标记失效保存状态变更", all(
            json.loads(log["old_value"])["status"] == "有效"
            and json.loads(log["new_value"])["status"] == "失效"
            for log in (first_invalid, second_invalid)))
    workspace = c.get("/workspace").get_data(as_text=True)
    check("工作台展示最近操作及已删除目标", "最近操作" in workspace
          and f"selected_item #{sid}" in workspace and "管理员删除中选记录" in workspace)

    # 在测试库中模拟日志写入失败，检查业务操作也会回滚。
    with closing(sqlite3.connect(os.environ["DB_PATH"])) as cx:
        cx.execute("CREATE TRIGGER reject_test_audit BEFORE INSERT ON audit_log "
                   "BEGIN SELECT RAISE(ABORT, 'test audit failure'); END")
    new_data = {
        "seq_no": 902, "product_name": "审计回滚测试", "dosage_form": "片剂",
        "specification": "1mg", "price": "5", "pack_qty": 1, "pack_unit": "盒",
        "manufacturer_id": 1, "remark": "中选药品", "provinces": ["北京"],
        "csrf_token": csrf_token,
    }
    r = c.post("/admin/selected/new", data=new_data)
    with closing(sqlite3.connect(os.environ["DB_PATH"])) as cx:
        item = cx.execute("SELECT 1 FROM selected_item WHERE seq_no=902").fetchone()
        cx.execute("DROP TRIGGER reject_test_audit")
    check("审计写入失败时业务回滚", "新增失败".encode() in r.data
          and item is None and len(audit_rows()) == audit_start + 5)
    r = c.post("/admin/selected/new", data=new_data)
    check("新增不复用已删除记录的编号", r.status_code == 302
          and int(r.headers["Location"].rsplit("/", 1)[-1]) > sid)

    with closing(sqlite3.connect(os.environ["DB_PATH"])) as cx, cx:
        cx.executemany(
            "INSERT INTO audit_log(operator,action,target_table,target_id,reason,created_at) "
            "VALUES('admin','update','selected_item',?,?,'2099-01-01 00:00:00')",
            [(sid, f"最近操作测试-{i:02d}") for i in range(21)])
    workspace = c.get("/workspace").get_data(as_text=True)
    check("工作台同一秒按编号倒序且只取20条", "最近操作测试-00" not in workspace
          and workspace.count("最近操作测试-") == 20
          and workspace.index("最近操作测试-20") < workspace.index("最近操作测试-01"))

    print("== Text2SQL 安全与页面（不依赖外部 API） ==")
    check("/ask=200", c.get("/ask").status_code == 200)
    check("/settings=200", c.get("/settings").status_code == 200)
    import llm as llmmod
    ok, _ = llmmod.validate_sql("SELECT * FROM selected_item", "researcher")
    check("SELECT 放行", ok)
    ok, _ = llmmod.validate_sql("DROP TABLE selected_item", "admin")
    check("DROP 拦截", not ok)
    ok, _ = llmmod.validate_sql("SELECT * FROM user_account", "admin")
    check("敏感表拦截", not ok)
    audit_blocked = False
    with closing(sqlite3.connect(os.environ["DB_PATH"])) as cx:
        try:
            llmmod.execute_safe_query(cx, "SELECT * FROM audit_log", "admin")
        except llmmod.UnsafeQueryError:
            audit_blocked = True
    check("审计表不开放给智能查询", audit_blocked)
    ok, _ = llmmod.validate_sql("SELECT * FROM v_violation_conflict", None)
    check("公众查视图拦截", not ok)
    ok, _ = llmmod.validate_sql("SELECT * FROM v_violation_conflict", "researcher")
    check("角色可查视图", ok)
    ok, msg = llmmod.validate_sql("SELECT * FROM selected_item", "admin")
    check("无LIMIT自动补200", ok and "limit 200" in msg.lower())
    for table in ["approval_evidence", "national_price", "regional_price",
                  "province_award", "national_supply_pack"]:
        ok, _ = llmmod.validate_sql(f"SELECT COUNT(*) FROM {table}", None)
        check(f"新来源表 {table} 可只读查询", ok)

    ai = app.test_client()
    key = "test-secret-not-in-cookie-462b6c"
    r = ai.post("/settings", data={"llm_key": key, "llm_base_url": "", "llm_model": ""})
    check("API 设置保存后跳智能查询", r.status_code == 302 and r.headers["Location"].endswith("/ask"))
    cookie = SimpleCookie()
    cookie.load(r.headers.get("Set-Cookie", ""))
    cookie_name = app.config.get("SESSION_COOKIE_NAME", "session")
    signed_cookie = cookie[cookie_name].value
    cookie_data = app.session_interface.get_signing_serializer(app).loads(signed_cookie)
    check("Cookie 不含 API key", bool(cookie_data.get("llm_session_id"))
          and "llm_key" not in cookie_data and key not in str(cookie_data)
          and key not in signed_cookie)
    check("设置页不回填 API key", key.encode() not in ai.get("/settings").data)

    sql = "SELECT COUNT(*) AS n FROM national_price"
    r = ai.post("/ask", data={"edited_sql": sql})
    check("手动 SQL 可端到端查询新来源表", r.status_code == 200
          and "查询结果".encode() in r.data and sql.encode() in r.data)
    r = ai.post("/ask", data={"edited_sql": "SELECT * FROM user_account"})
    check("手动 SQL 拦截敏感表", "禁止访问敏感表".encode() in r.data)

    calls = []
    original_generate_sql = llmmod.generate_sql
    try:
        def fake_generate_sql(question, role, cfg, error_hint=None):
            calls.append((question, role, cfg["key"]))
            return "SELECT COUNT(*) AS n FROM national_price"
        llmmod.generate_sql = fake_generate_sql
        r = ai.post("/ask", data={"question": "全国价有多少条？"})
        check("自然语言生成按钮完成查询和渲染", r.status_code == 200
              and "查询结果".encode() in r.data and calls == [("全国价有多少条？", None, key)])
    finally:
        llmmod.generate_sql = original_generate_sql

    ai.post("/settings", data={"llm_key": "", "llm_model": "local-test-model"})
    check("空输入保留已配置 key", "查询结果".encode() in ai.post(
        "/ask", data={"edited_sql": sql}).data)
    with ai.session_transaction() as sess:
        sess["llm_key"] = "legacy-cookie-secret"
    ai.get("/settings")
    with ai.session_transaction() as sess:
        check("旧 Cookie 中的 key 被清除", "llm_key" not in sess)
    ai.post("/settings", data={"clear_key": "1"})
    r = ai.post("/ask", data={"edited_sql": sql})
    check("清除 key 后手写 SQL 仍可查询", r.status_code == 200
          and "查询结果".encode() in r.data)
    r = ai.post("/ask", data={"question": "全国价有多少条？"})
    check("清除 key 后自然语言生成跳设置页", r.status_code == 302
          and r.headers["Location"].endswith("/settings"))
    r = ai.post("/ask", data={"edited_sql": "SELECT price FROM province_award LIMIT -1"})
    check("手写 SQL 负数 LIMIT 仍只返回 200 行", r.status_code == 200
          and "查询结果（200 行".encode() in r.data and "结果已截取".encode() in r.data)
    r = ai.post("/ask", data={"edited_sql": 'SELECT * FROM "v_violation_conflict"'})
    check("手写 SQL 公众不可查鉴权视图", r.status_code == 200
          and "不在当前角色可查询范围".encode() in r.data)
    r = ai.post("/ask", data={"edited_sql": 'SELECT * FROM "sqlite_master"'})
    check("手写 SQL 不可查系统表", r.status_code == 200
          and "禁止访问 SQLite 系统对象".encode() in r.data)
    r = ai.post("/ask", data={"edited_sql": "WITH p AS (SELECT * FROM selected_item) SELECT COUNT(*) n FROM p"})
    check("手写 SQL 支持合法 CTE", r.status_code == 200 and "查询结果".encode() in r.data)

    print(f"\n结果：{passed}/{passed+failed} 通过")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
