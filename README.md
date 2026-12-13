# 药品集采与医保目录交叉核验数据库

《数据库系统概论》课程大作业 · 自选主题。把**国家联采办公告、国家医保药品目录、药品批文、违规名单**四个来源围绕同一批药品统一组织，让使用者核对价格、供应、资格与官方记录之间的一致性与矛盾。

实现方式：**选项 1 · 传统动态网站**（Flask + SQLite + Jinja 服务端渲染），SQL 全部手写并在服务端执行，不用 ORM 隐藏。

## 一、快速开始

**[下载课程提交版 ZIP](https://github.com/triggerz01/vbp-catalog-verify/archive/refs/heads/main.zip)** · [交给本机 AI 安装的完整提示词](INSTALL_AI.md)

课程提交版位于默认分支 `main`。点击上方链接或仓库首页的 **Code → Download ZIP** 即可下载。项目已附完整的 `med_stat.sqlite`，包含 15 张表和 4 个视图，可直接使用。先将项目完整解压到有写权限的新目录。安装标准 64 位 Python 3.12 或 3.14（Windows 安装时勾选加入 PATH）。Python 自带 SQLite，无需单独安装数据库服务器。

### Windows 启动

双击根目录的 **start.cmd**。脚本在项目内创建或复用 `.venv`、安装固定版本依赖，使用根目录的数据库启动网站。GitHub 源码版首次安装需联网访问 PyPI。另发的 Windows x64 课程提交包附有 `wheelhouse`，可在已安装标准 Python 的电脑上离线启动。

看到 `Running on` 后打开 [http://127.0.0.1:5000/](http://127.0.0.1:5000/)。保持窗口运行，按 Ctrl+C 停止。下次仍双击同一脚本，已有数据会保留。如果 5000 被占用，在项目目录打开 PowerShell 运行以下两行，再访问 [5001 端口](http://127.0.0.1:5001/)。

```powershell
$env:PORT = '5001'
.\start.cmd
```

### 手动启动

以下命令从项目根目录执行，适合自行指定解释器。确保当前终端未设置指向其他数据库的 `DB_PATH`。

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\app.py
```

```bash
# macOS / Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/app.py
```

### 核对初始数据和功能

1. 打开“中选记录”，只填药品名“吡拉西坦注射液”和供应省份“天津”。共 3 条，价格从低到高为 1.93、3.29、7.62 元。
2. 用 `researcher01` 和口令 `meddemo` 登录，应打开“研究员工作台”。
3. 打开“智能查询 → 手动输入 SQL”，运行 `SELECT COUNT(*) AS total FROM selected_item`，应返回 121。以上操作无需配置模型密钥。

### 测试与重建（可选）

下面的 `python` 指项目虚拟环境里的解释器。Windows 可替换为 `.\.venv\Scripts\python.exe`，macOS / Linux 可替换为 `.venv/bin/python`。

```bash
python src/test_backend.py       # 在数据库副本上测试登录、检索、核验和管理操作
python src/test_ai_security.py   # 模型连接模拟、SQL 权限与资源限制
python src/test_source_data.py   # 全国和地方公告明细入库
# 以下两行仅用于从 PDF、HTML、Excel 等原始资料独立核对数据，安装额外依赖需要联网
python -m pip install -r requirements-verify.txt
python src/test_verified_data.py
```

**仅在单独解压的测试副本中重建。** 确认 `DB_PATH` 未设置，运行 `python src/build_db.py`。该脚本会删除并替换目标库，读取随项目附带的 `data/raw` 和 `data/processed`，无需重新下载或解析附件。日常启动请跳过。若需升级旧库，先备份，再按需使用 `src/migrate_catalog_evidence.py` 和 `src/migrate_audit.py`。

### 配置自然语言查询（可选）

测试智能查询时访问 `/ask`：手写 SQL 无需 API key；自然语言生成 SQL 需先在 `/settings` 填写 DeepSeek 或其他 OpenAI 兼容服务的 key、接口地址与模型。通过页面输入的 key 仅暂存于本机服务进程内，服务重启即清除；浏览器 Cookie 只保存随机会话标识。查询只开放业务表和来源证据表；登录用户还可访问四个核验视图。执行时使用 SQLite 授权器、只读设置、最多 200 行结果和执行预算。

DeepSeek 官方接口默认使用 `https://api.deepseek.com` 和 `deepseek-flash`。若代理拒绝建立连接（Windows 错误 10061），后端仅对 DeepSeek 官方 HTTPS 接口直连重试一次，其他模型网关沿用原代理配置。收到 HTTP 401 时请检查密钥和接口是否匹配，收到 HTTP 402 时请检查模型账户余额。

## 二、演示账号（口令统一 `meddemo`）

| 账号 | 角色 | 权限 |
|---|---|---|
| admin | 管理员 | 检索与核验；模拟中选记录增删改；真实记录可标记失效；查看操作审计 |
| hospital01 | 医院采购 | 只读：检索、核验、统计 |
| pharma01 | 药企合规 | 只读：检索、核验、统计 |
| researcher01 | 研究员 | 只读：检索、核验、统计 |
| （未登录） | 公众 | 只读公开页面 |

> SQLite 不支持 GRANT；管理路由由 `admin_required` 限制角色，并校验会话 CSRF token。真实清单原文不提供编辑、删除入口，后端也拒绝对应请求。

## 三、数据来源与真实性（data_kind 区分）

| 数据 | 来源 | 性质 |
|---|---|---|
| 第九批集采中选/备供清单（121 条） | 联采办公告 PDF（天津医保局转载） | **真实** |
| 企业（458 个名称） | 清单列名企业、违规案例和 2020 注册快照生产企业；资本类型待核实 | **真实** |
| 医保目录条目（76 条，西药/星号条目） | 国家医保局 2023 版目录 PDF（187 页） | **真实** |
| 违规公告（珠海和凡取消资格、华北制药断供） | 联采办/省医保局公告 | **真实** |
| 公告（5 条，含来源 URL） | 联采办/国家医保局；原文未给出可核验文号时 `notice_no` 留空，`announcement_id` 是内部键 | **真实** |
| 药品批准文号 approval_no | 2020 年国产、进口注册快照及天津 2024 年医保附件；匹配 105 条清单记录，其余 16 条使用 DEMO-B9 前缀 | **真实／模拟分别标注** |
| 批文来源证据 approval_evidence（1,230 条） | 2020 第三方历史快照与 2024 天津附件摘录分开保存；同证号 5 处属性差异可回查 | **真实历史证据** |
| 供应省份 supply_province | 地方清单、全国中选和备供分配，共 161 对去重历史关系，涉及 25 个地区 | **真实（历史）** |
| 全国及地方原表明细（4,278 条） | `national_price`、`regional_price`、`province_award`、`national_supply_pack` 四表，保留原价、口径、来源和页行 | **真实（历史）** |
| 用户账号 | 课程演示 | **模拟** |

真实核验点（无需编造）：
- **珠海和凡医药 · 吡拉西坦注射液**：第九批序号 16/17 仍"有效"，但 2024-11 已被取消中选资格 → 核验①检出矛盾。
- **西地那非、地夸磷索钠**：集采中选，但在本库已收录的 2023 版医保目录子集中未匹配到 → 核验③提示复核。

目录与批文核验区分“匹配到历史批文证据”和“本库未收录历史证据”。当前 76 个目录样本条目均匹配到至少一条历史证据；这种名称匹配不能确认现行在产、注册有效或法律上的同一产品。

## 四、目录结构

```
med_stat.sqlite            数据库（15 表 + 4 视图）
src/
  schema.sql               核心业务及批文来源证据 DDL
  source_data.sql          四类全国/地方原表明细 DDL
  import_source_data.py    原表明细导入，保留价格及来源口径
  reconcile_approvals.py   同证号历史/天津证据对照与关联
  parse_supply.py          供应清单文本解析（跨行清洗 + 序号校验）
  parse_catalog.py         目录解析 + 品种匹配（通用名/核心名归一化）
  build_db.py              建库 + 导入 + 核验自检
  migrate_catalog_evidence.py  旧版库视图与公告文号迁移（自动备份原库）
  migrate_audit.py         旧版库操作审计表迁移
  db.py                    连接与查询助手
  app.py                   全部路由 / 登录 / 角色装饰器 / 事务
  test_backend.py          端到端测试（在库副本上运行）
  test_ai_security.py      AI SQL 权限、结果上限与资源预算测试
  test_verified_data.py    原始文件、批文及供应关系核对
  test_source_data.py      全国/地方明细导入与回归测试
  templates/  static/      Jinja 模板与样式
docs/
  build_er.py              教材式 ER 图生成器（纯标准库）
  00_总览.svg 01_集采域.svg 02_核验域.svg
  ER图预览.html            三图预览（可打印 PDF）
  范式分析.md
data/
  raw/                     原始 PDF + 文本快照
  processed/               解析后的 CSV
```

## 五、功能拆解与实现位置

| 需求 | 功能 | 路由 / 函数 | 关键 SQL / 对象 |
|---|---|---|---|
| 检索与阅读 | 中选记录组合检索与分页（每页 25 条） | `GET /selected` `selected()` | 动态 WHERE + 省份 EXISTS 子查询 + LIMIT/OFFSET |
| 检索与阅读 | 中选详情（来源追溯+同品规价格对比+目录匹配+违规命中） | `/selected/<id>` | v_selected_full + 多表；价格对比限定同批次、品名、剂型、规格、包装与数据性质 |
| 检索与阅读 | 医保目录检索 | `/catalog` | 药名 LIKE + 甲乙类 |
| 统计分析 | 企业中选数/均价及企业分页 | `/manufacturers` `/stats` | LEFT JOIN + GROUP BY + HAVING；默认只列有中选记录的企业，可切换全部 |
| 统计分析 | 分布与排行 | `/stats` | GROUP BY remark/category/province |
| 交叉核验 | 违规 vs 中选 | `/verify` 板块① | v_violation_conflict（弱关联） |
| 交叉核验 | 目录 vs 历史批文证据 | `/verify` 板块② | v_catalog_approval_status + v_catalog_no_approval（找空） |
| 交叉核验 | 集采 vs 目录 | `/verify` 板块③ | 核心名 NOT EXISTS |
| 交叉核验 | 同品规跨企业价格差 | `/verify` 板块④ | 同批次、品名、剂型、规格、包装分组 + MAX-MIN |
| 数据管理 | 模拟中选记录增删改 | `/admin/selected/*` | 事务 + CHECK/UNIQUE 约束；新增记录不挂接官方公告，真实记录编辑/删除返回 403 |
| 业务流程 | 真实或模拟中选记录标记失效（核验闭环） | `/admin/selected/<id>/invalidate` | UPDATE status + 视图联动；管理 POST 校验 CSRF token |
| 操作审计 | 记录管理员写操作及前后快照，查看最近操作与单条历史 | 管理工作台、`/selected/<id>` | `audit_log`；日志与业务写入同一事务，历史仅管理员可见 |
| 用户与权限 | 登录 / 角色 | `/login` 装饰器 | pbkdf2 哈希 + admin_required |
| 智能查询 | 自然语言生成或手写只读 SQL 并展示结果 | `/ask` `/settings` | SQLite 授权器 + 角色范围 + 200 行上限 + 执行预算；key 暂存于服务进程 |

## 六、已知边界（报告如实写）

1. **历史注册与当前状态**：1,124 条可定位到 2020 第三方快照原文，范围为本批 39 个通用名（批次清单共 41 个）。另有 73 个此前未收录的批准文号可定位到天津官方附件。当前是否在产或注销均待核实。`v_catalog_approval_status` 统计目录样本匹配到的历史真实批文证据，`v_catalog_no_approval` 只表示本库未收录历史证据；不能据此认定无批文。2020 与 2024 对同一证号有 5 处属性差异，库内保留两版来源证据，中选关联使用与天津清单逐项核对的 2024 属性。
2. **供应地区**：天津 121 行全按当地清单核对。重庆快照保留原表标题、行列和文字。地方附件与全国分配分别标明来源，均只关联至能够唯一确认的清单产品。后者的价格是公告中选价。无证据的地区不作随机补全。沿用历史清单时请结合取消资格公告，不能当成当前仍在供。
3. **医保目录为子集**：只解析了本批集采品种涉及的西药条目（76 条），非全量 3088 条。
4. **权限在应用层**：SQLite 无 GRANT，管理路由由服务端鉴权和 CSRF 校验；AI SQL 另由 SQLite 授权器限制可读对象与操作，不依赖用户提供的 WHERE 条件。
5. **名称匹配规则**：跨源匹配用"通用名去盐基/括号别名的核心名"互相包含，存在同名异物风险，已在 drug_match.csv 留台账供人工复核。
6. **演示部署**：管理写操作已校验 CSRF token；演示账号口令统一。未配置 `SECRET_KEY` 时每次启动会随机生成，重启后旧会话失效；需要稳定会话时设置自己的密钥。默认仅监听本机地址。
7. **展示范围**：公开的中选与企业列表按 25 条分页，并适配窄屏；四张全国/地方原表明细目前主要通过只读 AI 查询或 SQL 检索，没有各自的常规列表页。

## 七、AI 使用说明（大作业要求）

本项目由 WorkBuddy（AI 编程助手）辅助完成：ER 图设计、DDL、PDF 文本解析规则、Flask 路由与模板、测试用例均由 AI 生成初稿，再经人工核对真实数据来源与解析正确性（如盐基剥离误伤"硫酸镁"、目录星号条目同编号不同盐基等问题均为人工核对原文后修正）。

## 本次数据交接与复核

- 批文来源：[shi-yuan/nmpa-data 固定版本](https://github.com/shi-yuan/nmpa-data/tree/3fb36739a06400b0300224833a4bff7c9a689694/药品/2020)。这是第三方保存的历史注册信息。国产包保留原 ZIP，进口包为原 JSON 无损压缩。国产 1,037 条、进口 87 条；进口沿用原注册证号。每一条的 ZIP、成员名、从 1 开始的数组位置见 `nmpa_subset.csv`。
- [天津第九批供应清单](https://ylbz.tj.gov.cn/xwzx/tzgg/202402/W020240227639820302438.pdf)、[重庆第九批执行公告](https://ylbzj.cq.gov.cn/zwgk_535/gstz/202403/t20240305_12997497_wap.html)、[江苏医保局公开的全国第九批中选表](https://ybj.jiangsu.gov.cn/module/download/downfile.jsp?classid=0&filename=4ef4a28f5e2545e5b7914d6d0509c8e5.pdf)。178 行证据去重为 161 对品规—省份；地方附件与全国分配的口径及页行索引见 `supply_real.csv`。
- `approval_match.csv` 覆盖 121 个原序号。清单全品名、主企业全称、剂型、规格一致且只有一个证号才关联。核心名只用于限定品种范围。同名异企、浓度或剂型不同、复方成分不清、仅同属一个企业集团均不足以关联。未匹配的逐条保留模拟标记；不会借用同通用名另一厂家的证号。
- 原天津 PDF 部分表格文字跨行，原 CSV 序号 86 的规格为“1ml:100μ”，单位不完整。未补猜单位，也未为该条关联真实批文。省份关系仅采信其原清单序号、地区、角色与报价。
- 复核样例：序号 2、23、25、27、31 的批文依次为国药准字 H20058153、H20063822、H20044450、H20163024、H20080683；用上述 CSV 的成员名和数组位置可核对原始药名、企业、规格和剂型。


### 本轮增补数据及使用口径

| 文件 | 条数 | 查阅方法 |
|---|---:|---|
| national_prices.csv | 270 | 全国中选代表品原表第 1–17 页全部数据行。按 provinces 拆分可查询 31 个省级地区的公告分配。price 为该行计价单位的中选价。来源、页行随记录保存。 |
| regional_prices.csv | 1,099 | 含北京、湖南、陕西、青海、重庆、广东、西藏、福建、湖北及江苏，按 role 区分主供、备供、第二备供等。每行附原附件链接和表格行或 PDF 页、序号。计价单位、转换比和申报企业按原表提供情况填写。北京附件另含备注，分析个别规格时请对照原表。 |
| regional_approvals.csv | 73 | 与 1,124 条注册快照合计 1,197 个不同证号。manufacturer 沿用项目的列首企业，涉及受托生产时，完整企业组合可在天津原文摘录与 supply_batch9.csv 中核对。 |
| approval_match.csv | 121 | 105 条有真实批文关联，16 条仍为模拟。tianjin_source_lines 指向 data/raw/tianjin_register_extract.json 中的文字摘录，含原表序号及本地目录编码，可回查官方 PDF。该 JSON 仅保留本次核对相关行。 |
| supply_real.csv | 178 | 按 seq 与 province 去重后，SQLite 收录 161 对历史关系。其中天津 121 对，其他 24 个地区共 40 对。地方清单及全国分配可能同时证明同一对关系。 |

地方报价与全国代表品全集既保留 CSV，也导入 SQLite 中按原表口径分开的四张明细表；`price` 保存原文，`price_cents` 便于精确比较，`source` 和 `locator` 可定位出处。只有药名、剂型、规格、企业、包装、单位、价格和清单角色都支持唯一对应的记录才进入 `supply_province`。比如陕西的 136 行可在 `regional_price` 查询原价，但没有据此推断它们对应天津的哪一个清单序号。各地实际供货量、现行批文状态及当前执行价须另查同期公告。

```sql
SELECT region, product_name, price, unit, price_basis, source, locator
FROM regional_price WHERE batch_no='第九批' AND region='青海';

SELECT approval_no, source_type, source_locator, manufacturer, source_url
FROM approval_evidence WHERE approval_no='国药准字H20203001'
ORDER BY source_type;
```

来源附件：

- [北京主供](https://ybj.beijing.gov.cn/tzgg2022/202403/P020240326422387080968.xlsx)、[北京备供](https://ybj.beijing.gov.cn/tzgg2022/202403/P020240326422387252696.xlsx)。
- [湖南主供](https://ybj.hunan.gov.cn/ybj/first113541/firstF/f3113607/202403/33250782/files/ecaa865385a64b26bcaab65b6ec3a3c0.xlsx)、[湖南备供](https://ybj.hunan.gov.cn/ybj/first113541/firstF/f3113607/202403/33250782/files/fc31131c71444ea096c1e7dfd36a239f.xlsx)。
- [陕西附件 1](https://ybj.shaanxi.gov.cn/zfxxgk/fdzdgknr/zcwj/202503/P020250314554768675370.pdf)、[天津医保注册字段与批准文号原表](https://ylbz.tj.gov.cn/xwzx/tzgg/202403/W020240301587606682356.pdf)。

### 全国与地方的供应来源

| 表 | 行数 | 适用问题 |
|---|---:|---|
| `province_award` | 2,542 | 来自 `province_awards.csv`：全国公告的 31 张中选分省表、31 张备供分省表，各 1,271 行。按 province、role 查某个地区在该次公告中分配给谁。含兵团计入新疆。 |
| `regional_price` | 1,099 | 来自 `regional_prices.csv`：十个地区的地方清单。天津 121 行另见 supply_batch9。price_basis 区分中选价、企业申报价与挂网价，role 保留备供顺位。医保代码只在抄录了原表明确代码时填写。 |
| `national_price` | 270 | 来自 `national_prices.csv`：全国中选代表品价格及公告分配省份，不能视为地方成交价。 |
| `national_supply_pack` | 367 | 全国供应清单的品规、企业、包装方式和报价。与 270 行全国中选代表品的口径不同。 |
| province_coverage.csv | 31 | 每个省级地区的全国中选数、备供数、地方结构化数、地方来源及采集状态。地方明细同时计入天津原清单，各表之间不能直接相加计算唯一产品数。 |

**数据出处与差异。** 全国中选原件取自江苏省医保局。全国备供与包装供应清单取自湖南药事服务网保存的联采办附件；这两份下载件未取得与发布站原件的哈希比对。分省表每一行都保留页行。同一附件内按省份、药名、剂型、包装、单位、企业、价格与全国汇总表核对，共 2,480 行相符、62 行未完全吻合；check_status 标出差异。两张表同属一份公告。全国备供新增入库关联只使用两处相符的行。全国分配不能证明实际配送、某家医院实际成交或今天仍有效。

[联采办发布页](https://www.smpaa.cn/gjsdcg/2023/11/16/13034.shtml) · [官方备供附件](https://www.smpaa.cn/gjsdcg/files/file10626.pdf) · [官方包装供应附件](https://www.smpaa.cn/gjsdcg/files/file10743.pdf) · [备供下载件](https://www.hnysfww.com/data/article/1700548240218047213.pdf) · [包装下载件](https://www.hnysfww.com/data/article/1700548286797474029.pdf)

**地方附件。** 福建取省采购中心的供应清单，西藏、广东、青海分别保留主供、备供及第二备供。青海的第二备供价格为企业申报价，广东的第二备供价格为挂网价格。重庆保留原表的三个供应角色。江苏只收残缺规格公告全部 3 条；湖北只收扫描附件 1、2 中药名、剂型、包装规格、计价单位、企业及价格有另一条同品规记录佐证的 105 行，回查用附件号和序号。湖北附件 3 起涉及其他采购项目。甘肃与吉林的执行文件已归档，可供查阅。地方附件直链另见 local_source_urls.json 与各 CSV。

[广东供应公告](https://www.gdmede.com.cn/announcement/collect/detail?id=1768203908116647936) · [福建](https://ybj.fujian.gov.cn/ztzl/yxcg/ggtz/202402/t20240227_6406174.htm) · [青海](https://ybj.qinghai.gov.cn/2024-03/14/c_1130089379.htm) · [西藏](https://ggfw.ylbzj.xizang.gov.cn/webPortal/detail.html?CatalogId=2&infoId=418549) · [江苏](https://ybj.jiangsu.gov.cn/art/2024/3/18/art_73935_11180453.html) · [湖北原件](https://ybj.hubei.gov.cn/hbsyyjghzbcgglfww/tzgg_zcw/202403/P020240315384015040369.pdf) · [甘肃](https://www.zhangye.gov.cn/zyszfxxgk/fdzdgknr_5657/zdmsxx/ylbz/202403/t20240314_1199276.html) · [吉林](https://xxgk.jl.gov.cn/zsjg/fgw/xxgkmlqy/202403/t20240328_8887809.html)
