# -*- coding: utf-8 -*-
"""Text2SQL：调用大模型（OpenAI 兼容接口）生成 SQL + 安全校验。

原则：
- 只读 SELECT，白名单表，角色收窄，强制 LIMIT；
- API key 由设置页写入进程内存储或从环境变量读取，Cookie 仅保存随机标识。
"""
import json
import os
import re
import secrets
import threading
import urllib.request

# 默认服务商（DeepSeek，OpenAI 兼容），设置页可改
DEFAULT_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")

# Flask 默认 session 是签名 Cookie，不可在其中保存 API key。
# 空字符串表示用户明确清除 key，并覆盖 LLM_API_KEY 环境变量。
_SESSION_KEYS = {}
_SESSION_KEYS_LOCK = threading.Lock()


def _session_id(session, create=False):
    # 清理旧版本写进 Cookie 的明文 key；绝不迁移它。
    session.pop("llm_key", None)
    sid = session.get("llm_session_id")
    if not isinstance(sid, str) or len(sid) != 43:
        session.pop("llm_session_id", None)
        sid = None
    if sid is None and create:
        sid = secrets.token_urlsafe(32)
        session["llm_session_id"] = sid
    return sid


def set_session_key(session, key):
    """将 key 保存在本机进程内；Cookie 只保存随机会话标识。"""
    sid = _session_id(session, create=True)
    with _SESSION_KEYS_LOCK:
        _SESSION_KEYS[sid] = key


def clear_session_key(session):
    """清除已保存的 key，并关闭此会话的环境变量回退。"""
    set_session_key(session, "")

# 公共可查表 / 视图（白名单）
PUBLIC_TABLES = {
    "selected_item", "manufacturer", "drug", "vbp_batch",
    "catalog_entry", "violation", "announcement", "supply_province",
    "approval_evidence", "national_price", "regional_price",
    "province_award", "national_supply_pack",
}
VERIFY_VIEWS = {"v_selected_full", "v_violation_conflict", "v_catalog_no_approval"}
FORBIDDEN = {"user_account"}

SCHEMA_DOC = """
selected_item(中选记录): selected_id, batch_id, drug_id, seq_no, product_name(药品名), dosage_form(剂型), specification(规格), pack_desc, pack_qty, pack_unit, manufacturer_id, price(中选价), remark(中选药品/备供药品), status(有效/失效), source_announcement_id, data_kind
manufacturer(企业): manufacturer_id, name(企业名), uscc, type(中资/外资/待核实), data_kind
drug(药品): drug_id, approval_no(批准文号), generic_name(通用名含盐基), core_name(核心名去盐基), dosage_form, specification, manufacturer_id, status(在产/注销/待核实), data_kind
approval_evidence(批文历史来源证据): approval_no, source_type(nmpa_2020/tianjin_2024), source_locator, product_name, dosage_form, specification, manufacturer, source_url, data_kind
vbp_batch(集采批次): batch_id, batch_no(如第九批), tender_date, exec_date, notice_no, data_kind
catalog_entry(医保目录条目): entry_id, catalog_version(2023), catalog_no(目录编号), product_name(通用名), norm_name(归一化名), dosage_form, category(甲/乙), section(西药/中成药/谈判/饮片), note(限制条件), source_announcement_id, data_kind
violation(违规公告): violation_id, notice_no, manufacturer(企业名), product_name(药品名), viol_type(断供/取消资格), decision_date, action(处理措施), source_announcement_id, data_kind
announcement(公告): announcement_id, notice_no, title, publisher, pub_date, url, ann_type, data_kind
supply_province(供应省份): selected_id, province, data_kind
national_price(全国中选价原表): national_price_id, batch_no, group_no, product_name, form, specification_or_pack, unit, enterprise, price(原文), price_cents(分), provinces(原文), source, locator, data_kind
regional_price(区域价格原表): regional_price_id, batch_no, region, product_name, form, specification_or_pack, pack_qty, unit, manufacturer, applicant, price(原文), price_cents(分), role, source, locator, price_basis, packaging_description, medical_code, note, data_kind
province_award(省份中选原表): province_award_id, batch_no, province, role, local_seq, product_name, dosage_form, specification_or_pack, unit, enterprise, price(原文), price_cents(分), source, locator, check_status, data_kind
national_supply_pack(全国供应包装原表): national_supply_pack_id, batch_no, group_no, product_name, dosage_form, specification_or_pack, packaging_description, unit, enterprise, price(原文), price_cents(分), source, locator, data_kind
上述四种公告明细保留各自原表口径，不与天津供应清单 selected_item 建推断关系；金额比较优先使用 price_cents。
视图 v_selected_full(中选全字段含企业批文公告), v_violation_conflict(已取消资格但中选仍有效), v_catalog_no_approval(本库目录样本未匹配到标注在产的批文记录，历史数据不能证明当前批准状态)
drug.status 是收录时的数据集标注或演示值，不代表当前监管状态；supply_province 仅为已收录省份样本。涉及真实性时按 data_kind 区分。
"""

BAD_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|pragma|grant|revoke)\b",
    re.I,
)


def get_config(session):
    """优先进程内的当前会话设置，其次环境变量。"""
    sid = _session_id(session)
    with _SESSION_KEYS_LOCK:
        key = _SESSION_KEYS.get(sid) if sid is not None else None
    return {
        "key": os.environ.get("LLM_API_KEY", "") if key is None else key,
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
