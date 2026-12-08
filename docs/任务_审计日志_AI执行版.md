# 任务：操作审计日志与状态变更历史 · AI 执行版（可直接作为 prompt）

> 用法：把本文件全文作为任务指令发给 AI，并确保 AI 能访问本项目目录。

---

## 角色与上下文

你是后端/数据库工程师。项目：药品集采与医保目录交叉核验数据库（Flask + SQLite + Jinja，SQL 手写无 ORM）。

**动手前必须先读这些文件**：
- `src/schema.sql`（表结构与约束写法）
- `src/app.py` 中管理员相关路由：`/admin/selected/new`、`/admin/selected/<id>/edit`、`/admin/selected/<id>/delete`、`/admin/selected/<id>/invalidate`（写操作都在这）
- `src/db.py`（连接与事务）
- `src/templates/selected_detail.html`、`src/templates/ws_admin.html`（要加历史展示的页面）

## 任务目标

新增 `audit_log` 审计表，记录所有写操作（谁、何时、改了哪条、旧值→新值、原因），并在详情页显示"变更历史"、管理员工作台显示"最近操作"。

## 执行步骤

1. 读上述项目文件，理解写操作的位置与事务用法。
2. 在 `src/schema.sql` 建表：
   ```sql
   CREATE TABLE audit_log(
     log_id INTEGER PRIMARY KEY,
     operator TEXT,            -- 操作人 username
     action TEXT,              -- insert/update/delete/invalidate
     target_table TEXT,        -- 如 selected_item
     target_id INTEGER,        -- 记录主键
     old_value TEXT,           -- 旧值（JSON 或文本）
     new_value TEXT,           -- 新值
     reason TEXT,              -- 原因/说明
     created_at TEXT DEFAULT (datetime('now','localtime'))
   );
   ```
3. 在管理员 CRUD / 标记失效处写入审计记录——**触发器**或**事务内应用层记录**二选一，并在代码注释说明取舍（触发器更数据库化、应用层更直观）。
4. `selected_detail.html` 加"变更历史"区：查该记录的 audit_log，按时间倒序展示。
5. `ws_admin.html` 加"最近操作"列表：最近 20 条 audit_log。

## 输出契约（改/产出哪些文件）

- `src/schema.sql`：新增 audit_log 表。
- `src/build_db.py`：建表（重建库时生效）。
- `src/app.py`：写操作处记录审计；详情页/工作台传入历史数据。
- `src/templates/selected_detail.html`、`ws_admin.html`：历史展示。
- `src/test_backend.py`：补充审计相关断言（写操作后 audit_log 有记录）。

## 验收标准（全部满足才算完成）

- 每次写操作（新增/编辑/删除/标记失效）都在 audit_log 留下记录，含旧值与新值。
- 中选记录详情页能看到该记录的变更历史。
- 管理员工作台能看到最近操作列表。
- `python src/build_db.py` 重建库无报错；`python src/test_backend.py` 全部通过。

## 边界

- 不改动现有功能逻辑（只加审计，不改变原有 CRUD 行为）。
- 写操作仍在事务中，审计记录与业务写入保持一致。
- 不提交任何 API key。
- 真实/模拟标注不变。
