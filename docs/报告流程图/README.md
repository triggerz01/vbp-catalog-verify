# 第 3 节　用户使用流程图

系统以公共首页为入口。用户可查询中选记录、医保目录、生产企业、违规名单和公告来源；登录后，系统按角色进入对应工作台，并提供交叉核验与统计分析。管理员还可维护模拟中选记录、处理记录状态和查看操作审计。以下按实际操作划分为 19 项功能，每项用一张流程图展示用户操作、系统处理和结果判断。

本目录提供 19 张按网站当前功能绘制的独立流程图。每张图均有 **PNG** 和 **SVG** 两种格式：在 Word 中直接插入 PNG 即可；需要放大印刷时可插入 SVG。图内已采用报告章节编号“图 3-1”至“图 3-19”。

| 图号 | 功能 | PNG | SVG |
|---|---|---|---|
| 图 3-1 | 登录与角色工作台 | [PNG](01_login_workspace.png) | [SVG](01_login_workspace.svg) |
| 图 3-2 | 中选记录查询与详情 | [PNG](02_selected_search.png) | [SVG](02_selected_search.svg) |
| 图 3-3 | 医保目录查询 | [PNG](03_catalog_search.png) | [SVG](03_catalog_search.svg) |
| 图 3-4 | 生产企业查询 | [PNG](04_manufacturer_search.png) | [SVG](04_manufacturer_search.svg) |
| 图 3-5 | 违规名单查看 | [PNG](05_violations.png) | [SVG](05_violations.svg) |
| 图 3-6 | 公告来源追溯 | [PNG](06_announcements.png) | [SVG](06_announcements.svg) |
| 图 3-7 | 违规与中选冲突核验 | [PNG](07_verify_violation.png) | [SVG](07_verify_violation.svg) |
| 图 3-8 | 目录与历史批文证据核验 | [PNG](08_verify_approval.png) | [SVG](08_verify_approval.svg) |
| 图 3-9 | 集采与医保目录核验 | [PNG](09_verify_catalog.png) | [SVG](09_verify_catalog.svg) |
| 图 3-10 | 同品规中选价差核验 | [PNG](10_verify_price_gap.png) | [SVG](10_verify_price_gap.svg) |
| 图 3-11 | 统计分析 | [PNG](11_statistics.png) | [SVG](11_statistics.svg) |
| 图 3-12 | 自然语言智能查询 | [PNG](12_natural_language_query.png) | [SVG](12_natural_language_query.svg) |
| 图 3-13 | 手动 SQL 查询 | [PNG](13_manual_sql.png) | [SVG](13_manual_sql.svg) |
| 图 3-14 | 大模型 API 设置 | [PNG](14_api_settings.png) | [SVG](14_api_settings.svg) |
| 图 3-15 | 管理员新增模拟中选记录 | [PNG](15_admin_add.png) | [SVG](15_admin_add.svg) |
| 图 3-16 | 管理员编辑模拟中选记录 | [PNG](16_admin_edit.png) | [SVG](16_admin_edit.svg) |
| 图 3-17 | 管理员删除模拟中选记录 | [PNG](17_admin_delete.png) | [SVG](17_admin_delete.svg) |
| 图 3-18 | 管理员标记中选记录失效 | [PNG](18_admin_invalidate.png) | [SVG](18_admin_invalidate.svg) |
| 图 3-19 | 管理员查看操作审计 | [PNG](19_audit_history.png) | [SVG](19_audit_history.svg) |

**图示说明：**椭圆表示开始、结束或分支出口；矩形表示用户或系统操作；菱形表示判断；箭头表示行为走向。四项核验在网站的同一个“核验中心”页面同时计算和展示，这里按核验功能拆成四张图。违规名单、公告列表没有搜索框；自然语言生成 SQL 后系统会自动执行查询，用户可编辑生成的 SQL 后重跑；管理员只能编辑或删除模拟中选记录。

**重新生成：**在仓库根目录运行 `python docs/报告流程图/make_flowcharts.py`。脚本使用 Matplotlib 和系统字体 Microsoft YaHei，只会覆盖本目录中的 19 对 PNG/SVG 文件，不修改网站代码或数据库。
