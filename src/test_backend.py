# -*- coding: utf-8 -*-
"""端到端测试：在库副本上运行，不改动样本库。运行：python test_backend.py"""
import os
import shutil
import sqlite3
import tempfile
from http.cookies import SimpleCookie
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="medtest_"))
shutil.copy(ROOT / "med_stat.sqlite", TMP / "test.sqlite")
os.environ["DB_PATH"] = str(TMP / "test.sqlite")

import app as appmod

app = appmod.app
app.config["TESTING"] = True

passed, failed = 0, 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ {name}")


def login(c, u="admin", p="meddemo"):
    return c.post("/login", data={"username": u, "password": p}, follow_redirects=True)


def count_conflict():
    cx = sqlite3.connect(os.environ["DB_PATH"])
    n = cx.execute("SELECT COUNT(*) FROM v_violation_conflict").fetchone()[0]
    cx.close()
    return n


def main():
    c = app.test_client()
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
    r = c.get("/selected/16")
    check("中选16详情=200", r.status_code == 200)
    check("中选16含珠海和凡", "珠海和凡".encode() in r.data)
    check("中选16命中违规弱关联", "违规记录".encode() in r.data)
    check("中选16含目录匹配吡拉西坦", "1132".encode() in r.data)

    print("== 角色工作台：五种身份内容不同 ==")
    check("未登录 /workspace 跳登录(302)", c.get("/workspace").status_code == 302)
    r = login(c, "hospital01")
    check("医院登录默认进工作台", "医院采购工作台".encode() in r.data)
    check("医院台含违规风险", "违规风险".encode() in r.data)
    check("医院台无数据管理术语", "数据管理工作台".encode() not in r.data and "标记失效".encode() not in r.data)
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

    print("== 管理员 CRUD ==")
    r = c.post("/admin/selected/new", data={
        "seq_no": 900, "product_name": "测试药品X", "dosage_form": "片剂",
        "specification": "10mg", "price": "9.9", "pack_qty": 1, "pack_unit": "盒",
        "manufacturer_id": 1, "remark": "中选药品", "provinces": ["北京", "山东"]}, follow_redirects=False)
    check("新增中选302", r.status_code == 302)
    sid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    check("新增后可访问详情", c.get(f"/selected/{sid}").status_code == 200)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    cx.execute("INSERT INTO supply_province(selected_id,province,data_kind) VALUES(?,?,'真实')", (sid, "青海"))
    cx.commit()
    cx.close()
    check("详情逐条标明真实省份", "青海 · 真实".encode() in c.get(f"/selected/{sid}").data)
    r = c.post(f"/admin/selected/{sid}/edit", data={
        "product_name": "测试药品X改", "dosage_form": "片剂", "specification": "20mg",
        "price": "12.5", "remark": "中选药品", "status": "有效", "manufacturer_id": 1, "provinces": ["北京"]})
    check("编辑302", r.status_code == 302)
    check("编辑后名称生效", "测试药品X改".encode() in c.get(f"/selected/{sid}").data)
    cx = sqlite3.connect(os.environ["DB_PATH"])
    real_province = cx.execute("SELECT data_kind FROM supply_province WHERE selected_id=? AND province='青海'", (sid,)).fetchone()
    cx.close()
    check("编辑模拟省份保留真实省份", real_province == ("真实",))
    r = c.post("/admin/selected/new", data={
        "seq_no": 901, "product_name": "非法价", "dosage_form": "片剂", "specification": "1mg",
        "price": "-5", "pack_qty": 1, "pack_unit": "盒", "manufacturer_id": 1, "remark": "中选药品"},
        follow_redirects=True)
    check("负价格被CHECK拒绝", "失败".encode() in r.data)
    before = count_conflict()
    c.post("/admin/selected/16/invalidate")
    c.post("/admin/selected/17/invalidate")
    after = count_conflict()
    check(f"核验闭环：标记失效后矛盾 {before}->{after}", after == before - 2)
    r = c.post(f"/admin/selected/{sid}/delete")
    check("删除302", r.status_code == 302)
    check("删除后404", c.get(f"/selected/{sid}").status_code == 404)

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
    check("清除 key 后查询重定向设置页", r.status_code == 302
          and r.headers["Location"].endswith("/settings"))

    print(f"\n结果：{passed}/{passed+failed} 通过")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
