# 数据收集任务 · AI 执行版（可直接作为 prompt 喂给 AI）

> 用法：把本文件全文作为任务指令发给 AI（WorkBuddy / 其他编程 AI），并确保 AI 能访问本项目目录。
> 本版在《数据收集任务.md》基础上补齐了上下文、输入清单、输出契约与验收标准。

---

## 角色与上下文

你是数据工程师。项目：药品集采与医保目录交叉核验数据库（Flask + SQLite + Jinja，SQL 手写无 ORM）。

**动手前必须先读这些文件，理解现状再改**：
- `src/schema.sql`（表结构与约束）
- `src/parse_supply.py`、`src/parse_catalog.py`（现有解析器，复用其清洗与匹配思路）
- `src/build_db.py`（建库导入逻辑，理解 data_kind 如何写入）
- `data/processed/drug_match.csv`（本批集采品种清单：generic_name / core_name，筛选品种的依据）

## 任务目标

把数据库中的**模拟数据替换为官方真实数据**，优先级从高到低：

1. **药品批准文号**：替换 `drug` 表的模拟 `approval_no`（现为"国药准字H2023XXXX"占位）。
2. **供应省份**：替换 `supply_province` 表的模拟抽样数据。

有余力再扩展更多集采批次、医保目录新版（非必需）。

## 输入（已验证可访问的来源）

- **批准文号**：GitHub 数据集 https://github.com/shi-yuan/nmpa-data
  路径 `药品 → 2020 → 国产药品 → 国产药品.json.zip`（进口药品同理）。下载解压得 JSON，含批准文号、药品名、企业等字段。
- **供应省份**：各省医保局集采执行公告，例如
  - 海南 https://ybj.hainan.gov.cn/xxgk/tzgg/202607/t20260716_4112116.html
  - 浙江 http://ybj.zj.gov.cn/col/col1229739922/art/2026/art_76e0f46b5b584d4d871542dd615a9a8f.html
  - 广东 https://hsa.gd.gov.cn/gkmlpt/content/4/4875/post_4875637.html
- **品种清单**：`data/processed/drug_match.csv`（generic_name、core_name 两列，筛选品种的依据）。

## 执行步骤

1. 读上述项目文件，理解现有 schema、解析器、建库逻辑。
2. 下载 nmpa-data 数据，存 `data/raw/`；解析 JSON，**只保留 drug_match.csv 中涉及的品种**（按通用名/核心名匹配）。
3. 从省公告抽样收集"品种+省份+执行价"，存 `data/raw/`，解析为 CSV。
4. 清洗与匹配：通用名去盐基得核心名再匹配；同名异物要人工核对，匹配备忘保留。
5. 改 `src/build_db.py`：导入真实批准文号、供应省份，把这些记录的 `data_kind` 标为 `真实`；未覆盖的保留模拟并标注。
6. 验证（见下）。

## 输出契约（要改/产出哪些文件）

- `data/raw/`：新增原始文件（json.zip、PDF、公告快照）。
- `data/processed/`：解析后的 CSV（如 `nmpa_subset.csv`、`supply_real.csv`）。
- `src/parse_*.py`、`src/build_db.py`：更新解析与导入逻辑。
- `med_stat.sqlite`：重新生成的库。
- 在 README 或本文件追加一段"数据来源与条数"说明。

## 验收标准（必须全部满足才算完成）

- `python src/build_db.py` 能重建库，无报错。
- `python src/test_backend.py` 全部通过（当前基线 53/53）。
- 替换后的品种能查出真实批准文号；抽查 5 条与公告/数据集原文一致。
- 真实/模拟标注正确：换为真实的记录 `data_kind='真实'`，仍模拟的保留 `'模拟'`。
- 不破坏现有功能（原查询、核验、角色权限均正常）。

## 边界（禁止事项）

- 不要改动现有功能逻辑（只做数据替换与必要的导入/解析代码）。
- 不要提交任何 API key 或敏感信息。
- 不要把模拟数据冒充真实数据。
- 不要扩大任务范围（不重构、不换框架、不改 UI）。
