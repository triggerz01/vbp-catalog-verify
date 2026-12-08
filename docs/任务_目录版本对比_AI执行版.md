# 任务：医保目录版本对比 · AI 执行版（可直接作为 prompt）

> 用法：把本文件全文作为任务指令发给 AI，并确保 AI 能访问本项目目录。

---

## 角色与上下文

你是全栈工程师。项目：药品集采与医保目录交叉核验数据库（Flask + SQLite + Jinja，SQL 手写无 ORM）。

**动手前必须先读这些文件**：
- `src/schema.sql`（重点看 `catalog_entry` 表结构与 `catalog_version` 字段）
- `src/parse_catalog.py`（目录解析逻辑，复用）
- `src/build_db.py`（建库导入逻辑）
- `src/app.py` 中 `/catalog` 路由与 `templates/catalog.html`（页面写法参考）
- `data/processed/catalog_subset.csv`（现有目录数据格式）

## 任务目标

新增"医保目录版本对比"功能：解析新版目录入库，按版本对比品种的进出、甲乙类变化、支付标准变化。

## 输入

- 新版医保目录 PDF：从国家医保局官网通知公告栏获取最新版（https://www.nhsa.gov.cn/ ）。
- 2023 版（已验证，作格式参考）：https://www.nhsa.gov.cn/art/2023/12/13/art_104_11673.html ，PDF https://www.nhsa.gov.cn/module/download/downfile.jsp?classid=0&filename=2c4edb60b9cb4fd7874488adeeaddf78.pdf
- 现有解析器 `src/parse_catalog.py`、现有数据 `catalog_subset.csv`。

## 执行步骤

1. 读上述项目文件，理解 catalog_entry 结构与解析逻辑。
2. 下载新版目录 PDF 存 `data/raw/`，提取文本（如环境无 PDF 库，用工具提取后存快照，保持可离线复现）。
3. 复用/扩展 `parse_catalog.py` 解析新版，导入 `catalog_entry`，`catalog_version` 标为新版年份（如 2024）；2023 版数据保留。
4. 写版本对比 SQL：
   - 两版差集：新版新增品种、旧版删除品种（按归一化通用名 norm_name 比较）；
   - 同品种甲乙类变化；
   - 支付标准 / 限制条件（note）变化。
5. 新增 `/catalog/compare` 路由 + `catalog_compare.html`：选两个版本，展示"进出品种 / 类别变化 / 支付标准变化"三块，用表格呈现。

## 输出契约（改/产出哪些文件）

- `data/raw/`：新版目录 PDF + 文本快照。
- `data/processed/`：新版解析后的 CSV。
- `src/parse_catalog.py`：支持解析新版。
- `src/build_db.py`：导入新版目录（catalog_version 区分）。
- `src/app.py`：新增 `/catalog/compare` 路由。
- `src/templates/catalog_compare.html`：对比页。
- `src/schema.sql`：如需调整 catalog_entry 约束以容纳多版本，说明改动。

## 验收标准（全部满足才算完成）

- `python src/build_db.py` 重建库无报错，两个版本的目录数据都在。
- `/catalog/compare` 能展示两版的进出品种、类别变化、支付标准变化。
- 抽查若干品种的版本差异与官方目录一致。
- `python src/test_backend.py` 全部通过（基线 53/53，可补充新测试）。

## 边界

- 不改动现有功能（原 /catalog、核验、角色权限不动）。
- 真实/模拟用 data_kind 区分，不冒充真实。
- 不提交任何 API key。
- 名称匹配用核心名归一化，同名异物要保留匹配备忘。
