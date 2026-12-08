# -*- coding: utf-8 -*-
"""Text2SQL：调用大模型（OpenAI 兼容接口）生成 SQL + 安全校验。

原则：
- 只读 SELECT，白名单表，角色收窄，强制 LIMIT；
- API key 由设置页写入 session 或环境变量，绝不硬编码进代码 / 入库 / 进 git。
"""
import json
import os
import re
import urllib.request

# 默认服务商（DeepSeek，OpenAI 兼容），设置页可改
DEFAULT_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")

# 公共可查表 / 视图（白名单）
PUBLIC_TABLES = {
    "selected_item", "manufacturer", "drug", "vbp_batch",
    "catalog_entry", "violation", "announcement", "supply_province",
}
VERIFY_VIEWS = {"v_selected_full", "v_violation_conflict", "v_catalog_no_approval"}
FORBIDDEN = {"user_account"}

SCHEMA_DOC = """
selected_item(中选记录): selected_id, batch_id, drug_id, seq_no, product_name(药品名), dosage_form(剂型), specification(规格), pack_desc, pack_qty, pack_unit, manufacturer_id, price(中选价), remark(中选药品/备供药品), status(有效/失效), source_announcement_id, data_kind
manufacturer(企业): manufacturer_id, name(企业名), uscc, type(中资/外资), data_kind
drug(药品): drug_id, approval_no(批准文号), generic_name(通用名含盐基), core_name(核心名去盐基), dosage_form, specification, manufacturer_id, status(在产/注销), data_kind
vbp_batch(集采批次): batch_id, batch_no(如第九批), tender_date, exec_date, notice_no, data_kind
catalog_entry(医保目录条目): entry_id, catalog_version(2023), catalog_no(目录编号), product_name(通用名), norm_name(归一化名), dosage_form, category(甲/乙), section(西药/中成药/谈判/饮片), note(限制条件), source_announcement_id, data_kind
violation(违规公告): violation_id, notice_no, manufacturer(企业名), product_name(药品名), viol_type(断供/取消资格), decision_date, action(处理措施), source_announcement_id, data_kind
announcement(公告): announcement_id, notice_no, title, publisher, pub_date, url, ann_type, data_kind
supply_province(供应省份): selected_id, province, data_kind
视图 v_selected_full(中选全字段含企业批文公告), v_violation_conflict(已取消资格但中选仍有效), v_catalog_no_approval(本库目录样本未匹配到标注在产的批文记录，历史数据不能证明当前批准状态)
drug.status 是收录时的数据集标注或演示值，不代表当前监管状态；supply_province 仅为已收录省份样本。涉及真实性时按 data_kind 区分。
"""

BAD_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|pragma|grant|revoke)\b",
    re.I,
)


def get_config(session):
    """优先 session（设置页写入），其次环境变量。"""
    return {
        "key": session.get("llm_key") or os.environ.get("LLM_API_KEY", ""),
        "base_url": session.get("llm_base_url") or DEFAULT_BASE_URL,
        "model": session.get("llm_model") or DEFAULT_MODEL,
    }


def call_llm(messages, cfg):
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    body = {"model": cfg["model"], "messages": messages,
            "temperature": 0.1, "max_tokens": 800, "stream": False}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + cfg["key"]})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def generate_sql(question, role, cfg, error_hint=None):
    sys = ("你是 SQL 助手。基于以下 SQLite schema 生成**一条只读 SELECT** 查询。"
           "只输出 SQL 本身，不要解释、不要 markdown 代码块、不要分号结尾。"
           "禁止写操作。优先使用简洁 JOIN。涉及核验时可用已有视图。\n" + SCHEMA_DOC)
    user = f"用户角色：{role or '公众'}。\n问题：{question}"
    if error_hint:
        user += f"\n上次 SQL 执行报错：{error_hint}，请修正后重新生成。"
    content = call_llm([{"role": "system", "content": sys},
                        {"role": "user", "content": user}], cfg)
    return clean_sql(content)


def clean_sql(text):
    t = text.strip()
    t = re.sub(r"^```[a-zA-Z]*", "", t).strip()
    t = re.sub(r"```$", "", t).strip()
    t = t.strip().strip(";").strip()
    return t


def validate_sql(sql, role):
    """返回 (ok, message)。role 为空表示公众（未登录）。"""
    if not sql:
        return False, "未生成 SQL"
    if not re.match(r"^\s*(select|with)\b", sql, re.I):
        return False, "只允许 SELECT 查询"
    if BAD_WORDS.search(sql):
        return False, "检测到写操作或危险关键字，已拦截"
    if ";" in sql:
        return False, "不允许多条语句"
    low = sql.lower()
    for bad in FORBIDDEN:
        if bad in low:
            return False, f"禁止访问敏感表 {bad}"
    # 表名白名单校验（from / join 后的标识符）
    tables = set(re.findall(r"(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", low))
    allowed = PUBLIC_TABLES | (VERIFY_VIEWS if role else set())
    for t in tables:
        if t not in allowed:
            return False, f"表 {t} 不在当前角色可查询范围内"
    # 强制 LIMIT
    if "limit" not in low:
        sql = sql + " LIMIT 200"
    else:
        m = re.search(r"limit\s+(\d+)", low)
        if m and int(m.group(1)) > 200:
            return False, "结果行数超过上限"
    return True, sql
