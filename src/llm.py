# -*- coding: utf-8 -*-
"""Text2SQL：调用大模型（OpenAI 兼容接口）生成 SQL + 安全执行。

原则：
- 只读 SELECT，SQLite 授权器按角色限制数据源，并在执行时限制资源与结果行数；
- API key 由设置页写入进程内存储或从环境变量读取，Cookie 仅保存随机标识。
"""
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


def _official_deepseek(base_url):
    endpoint = urlsplit(base_url)
    return (endpoint.scheme == "https"
            and endpoint.netloc.lower() in ("api.deepseek.com", "api.deepseek.com:443")
            and endpoint.path.rstrip("/") in ("", "/v1")
            and not endpoint.query and not endpoint.fragment)


# 默认服务商（DeepSeek，OpenAI 兼容），设置页可改
DEFAULT_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get(
    "LLM_MODEL", "deepseek-flash" if _official_deepseek(DEFAULT_BASE_URL) else "deepseek-chat")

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
VERIFY_VIEWS = {
    "v_selected_full", "v_violation_conflict", "v_catalog_no_approval",
    "v_catalog_approval_status",
}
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
鉴权视图 v_selected_full(中选全字段含企业批文公告), v_violation_conflict(已取消资格但中选仍有效), v_catalog_approval_status(目录条目的历史真实批文匹配数 historical_approval_count 和证据说明 evidence_note，现行状态待核实), v_catalog_no_approval(仅列出本库未匹配到历史真实批文证据的目录条目)。公众不能查询这些视图。
drug.status 是收录时的数据集标注或演示值，不代表当前监管状态；supply_province 仅为已收录省份样本。涉及真实性时按 data_kind 区分。
"""

_DENIED_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create",
    "truncate", "attach", "detach", "pragma", "grant", "revoke",
    "vacuum", "analyze", "reindex", "begin", "commit", "rollback",
    "savepoint", "release", "explain",
}
# Only known, side-effect-free SQLite functions are available to generated SQL.
# Custom functions registered on the connection must never run through this path.
_SAFE_FUNCTIONS = {
    "abs", "avg", "char", "coalesce", "count", "date", "datetime",
    "format", "glob", "group_concat", "hex", "ifnull", "instr",
    "json", "json_array", "json_array_length", "json_extract", "json_object",
    "json_quote", "json_type", "julianday", "length", "like", "likelihood",
    "likely", "lower", "ltrim", "max", "min", "nullif", "printf",
    "random", "replace", "round", "rtrim", "sign", "strftime",
    "string_agg", "substr", "substring", "sum", "time", "total", "trim",
    "typeof", "unicode", "unixepoch", "unlikely", "upper",
}
_SAFE_COLLATIONS = {"binary", "nocase", "rtrim"}


class UnsafeQueryError(ValueError):
    """The SQL is not a permitted read-only query for this role."""


class QueryLimitError(TimeoutError):
    """SQLite stopped a query because it exceeded the execution budget."""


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


def _open_completion(url, payload, key, official):
    def make_request():
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        req.add_unredirected_header("Authorization", "Bearer " + key)
        return req

    request = make_request()
    target = request.host
    try:
        return urllib.request.urlopen(request, timeout=60)
    except urllib.error.URLError as exc:
        # urllib 选用代理时会把 request.host 改为代理地址。仅代理拒绝建连时
        # 重试一次。已经得到 HTTP 响应或发生超时时，不能重复提交生成请求。
        if (not official or request.host == target or isinstance(exc, urllib.error.HTTPError)
                or not isinstance(exc.reason, ConnectionRefusedError)):
            raise
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return direct.open(make_request(), timeout=60)


def call_llm(messages, cfg):
    base_url = cfg["base_url"].rstrip("/")
    official = _official_deepseek(base_url)
    model = cfg["model"]
    # 旧设置页可能仍保存已停用的官方别名，第三方兼容服务保持原模型名。
    if official and model == "deepseek-chat":
        model = "deepseek-flash"
    body = {"model": model, "messages": messages,
            "temperature": 0.1, "max_tokens": 800, "stream": False}
    if official and model in ("deepseek-flash", "deepseek-v4-flash"):
        body["thinking"] = {"type": "disabled"}
    try:
        with _open_completion(base_url + "/chat/completions",
                              json.dumps(body).encode("utf-8"), cfg["key"], official) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("模型没有返回 SQL，请检查模型名称或重试。")
        return content
    except urllib.error.HTTPError as exc:
        tips = {401: "API key 验证失败，请检查密钥与接口地址是否匹配。",
                402: "模型账户余额不足，请查看服务商账户。",
                404: "请检查接口地址和模型名称。",
                429: "请求过于频繁，请稍后再试。"}
        exc.close()
        raise ValueError(f"HTTP {exc.code}，{tips.get(exc.code, '请检查模型服务与请求设置。')}") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            raise ValueError("连接被拒绝，请检查接口地址、端口和网络代理。") from exc
        raise ValueError("无法连接模型服务，请检查网络、接口地址和代理设置。") from exc
    except TimeoutError as exc:
        raise ValueError("模型响应超时，请稍后重试。") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("模型响应格式异常，请确认接口兼容 Chat Completions。") from exc


def generate_sql(question, role, cfg, error_hint=None):
    sys = ("你是 SQL 助手。基于以下 SQLite schema 生成**一条只读 SELECT** 查询。"
           "只输出 SQL 本身，不要解释、不要 markdown 代码块、不要分号结尾。"
           "禁止写操作。优先使用简洁 JOIN。涉及核验时仅使用当前角色可访问的视图。"
           "查询某省的中选和备供记录时，用 selected_item 关联 supply_province、"
           "manufacturer 和 vbp_batch。包装取 pack_desc，主备供类型取 remark。\n" + SCHEMA_DOC)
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


def _sql_tokens(sql):
    """Tokenize only enough SQL to distinguish syntax from strings and comments.

    This is an early error check, not a SQL parser. SQLite's authorizer below is
    the final authority on which database objects and functions may be used.
    """
    tokens = []
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch.isspace():
            i += 1
        elif sql.startswith("--", i):
            end = sql.find("\n", i + 2)
            i = len(sql) if end < 0 else end + 1
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            if end < 0:
                raise ValueError("SQL 注释没有结束")
            i = end + 2
        elif ch == "'":
            i += 1
            while i < len(sql):
                if sql[i] == "'":
                    if i + 1 < len(sql) and sql[i + 1] == "'":
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            else:
                raise ValueError("SQL 字符串没有结束")
        elif ch in ('"', "`", "["):
            closing = "]" if ch == "[" else ch
            i += 1
            start = i
            value = ""
            while i < len(sql):
                if sql[i] == closing:
                    value += sql[start:i]
                    if ch != "[" and i + 1 < len(sql) and sql[i + 1] == closing:
                        value += closing
                        i += 2
                        start = i
                    else:
                        i += 1
                        break
                else:
                    i += 1
            else:
                raise ValueError("SQL 标识符没有结束")
            tokens.append(("identifier", value.lower()))
        elif ch.isalnum() or ch == "_":
            start = i
            i += 1
            while i < len(sql) and (sql[i].isalnum() or sql[i] == "_"):
                i += 1
            tokens.append(("word", sql[start:i].lower()))
        else:
            tokens.append(("symbol", ch))
            i += 1
    return tokens


def _capped_sql(sql, limit):
    # Newline ends a trailing -- comment before the outer cap.
    return f"SELECT * FROM (\n{sql.strip()}\n) AS __ai_result LIMIT {limit}"


def validate_sql(sql, role):
    """Return (allowed, capped SQL or reason). This check is not authorization."""
    if not isinstance(sql, str) or not sql.strip():
        return False, "未生成 SQL"
    if "\x00" in sql or len(sql.encode("utf-8")) > 20_000:
        return False, "SQL 过长或含有非法字符"
    try:
        tokens = _sql_tokens(sql)
    except ValueError as exc:
        return False, str(exc)
    if not tokens or tokens[0] not in (("word", "select"), ("word", "with")):
        return False, "只允许 SELECT 查询"
    if ("symbol", ";") in tokens:
        return False, "不允许多条语句"
    words = {value for kind, value in tokens if kind in ("word", "identifier")}
    if words & _DENIED_KEYWORDS:
        return False, "检测到写操作或危险关键字，已拦截"
    if words & FORBIDDEN:
        return False, "禁止访问敏感表 user_account"
    if any(word.startswith(("sqlite_", "pragma_")) for word in words):
        return False, "禁止访问 SQLite 系统对象"
    for index, token in enumerate(tokens):
        if token == ("word", "collate") and (
            index + 1 == len(tokens)
            or tokens[index + 1][1] not in _SAFE_COLLATIONS
        ):
            return False, "只允许 SQLite 内置排序规则"
    if role not in ("admin", "hospital", "pharma", "researcher"):
        forbidden_view = words & VERIFY_VIEWS
        if forbidden_view:
            return False, f"表 {sorted(forbidden_view)[0]} 不在当前角色可查询范围内"
    return True, _capped_sql(sql, 200)


def execute_safe_query(conn, sql, role, *, max_rows=200,
                       max_vm_steps=5_000_000, timeout_seconds=2.0,
                       max_cell_bytes=65_536):
    """Execute read-only SQL; return (rows, columns, executed_sql, truncated).

    Use a connection without concurrent users (such as Flask's request-local
    connection). Its authorizer, progress handler, query_only setting and
    length limit are restored on exit. The SQL fetches one extra row solely
    to tell whether the displayed result was truncated.
    """
    if not 1 <= max_rows <= 200 or max_vm_steps < 1 or timeout_seconds <= 0 or max_cell_bytes < 1:
        raise ValueError("查询资源限制参数无效")
    ok, reason_or_sql = validate_sql(sql, role)
    if not ok:
        raise UnsafeQueryError(reason_or_sql)
    executed_sql = _capped_sql(sql, max_rows + 1)

    allowed = PUBLIC_TABLES | (VERIFY_VIEWS if role in (
        "admin", "hospital", "pharma", "researcher") else set())
    denied = [False]
    limited = [False]
    steps = [0]
    deadline = time.monotonic() + timeout_seconds
    progress_interval = min(1000, max_vm_steps)

    def authorize(action, arg1, arg2, db_name, trigger_or_view):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            # SQLite reports CTE reads and some rowid-only scans as synthetic
            # empty-column reads with no database. Real tables carry a db name.
            if db_name is None and arg2 == "":
                return sqlite3.SQLITE_OK
            if db_name == "main" and (arg1 or "").lower() in allowed:
                return sqlite3.SQLITE_OK
        elif action == sqlite3.SQLITE_FUNCTION:
            if (arg2 or arg1 or "").lower() in _SAFE_FUNCTIONS:
                return sqlite3.SQLITE_OK
        denied[0] = True
        return sqlite3.SQLITE_DENY

    def check_budget():
        steps[0] += progress_interval
        if steps[0] >= max_vm_steps or time.monotonic() >= deadline:
            limited[0] = True
            return 1
        return 0

    old_query_only = conn.execute("PRAGMA query_only").fetchone()[0]
    old_length_limit = conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, max_cell_bytes)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(check_budget, progress_interval)
        conn.set_authorizer(authorize)
        try:
            cur = conn.execute(executed_sql)
            columns = [col[0] for col in cur.description]
            fetched = cur.fetchmany(max_rows + 1)
            return fetched[:max_rows], columns, executed_sql, len(fetched) > max_rows
        except sqlite3.Error as exc:
            if limited[0]:
                raise QueryLimitError("查询超出时间或计算量限制") from exc
            if denied[0]:
                raise UnsafeQueryError("当前角色无权访问该表或函数") from exc
            raise
    finally:
        conn.set_authorizer(None)
        conn.set_progress_handler(None, 0)
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, old_length_limit)
        conn.execute(f"PRAGMA query_only={int(old_query_only)}")
