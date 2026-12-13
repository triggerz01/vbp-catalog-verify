# 把下面的提示词发给能操作本机终端的 AI

已收到老师或组员发来的 ZIP 时，把 ZIP 一起交给 AI 即可。没有压缩包时，AI 可以从 GitHub 直接下载。

~~~text
请在我的电脑上安装并启动“药品集采与医保目录交叉核验数据库”。请实际执行安装、启动和验收，最后把可打开的地址发给我。只在本机运行，保留已有文件和数据库。

1. 获取正确版本
优先使用我提供的完整项目 ZIP 或已解压目录。如果没有，在新的可写目录执行
git clone --depth 1 --single-branch --branch codex/reproduce https://github.com/triggerz01/vbp-catalog-verify.git vbp-demo
没有 Git 时可下载并完整解压
https://github.com/triggerz01/vbp-catalog-verify/archive/refs/heads/codex/reproduce.zip
不要直接下载 main。找到同时包含 start.cmd、requirements.txt、src/app.py 和 med_stat.sqlite 的目录。目标目录已存在时先检查，勿强制覆盖或重置。

2. 准备环境
检查操作系统和 Python 版本。建议用标准 64 位 CPython 3.12 或 3.14，包含 venv、pip 和 sqlite3。缺少 Python 时，按系统选择官方安装方式，优先用户级安装。只在项目 .venv 内安装依赖。使用项目根目录中的 med_stat.sqlite。不要运行 build_db.py 或迁移脚本，不要重置数据库、修改样本或占用别的项目的 DB_PATH。

3. 启动
只监听 127.0.0.1。优先用 5000，若被占用，在本次启动进程中将 PORT 设为可用端口，如 5001。不要关闭其他进程。清除本次启动继承的 APP_DEBUG 和 DB_PATH。
Windows 进入项目根目录后运行 .\start.cmd。它会创建 .venv，安装依赖并启动服务。带 wheelhouse 的 Windows x64 提交包可离线安装运行依赖。保持启动进程运行，用另一终端检查页面。
macOS 或 Linux 进入项目根目录，使用符合要求的 python3 执行
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/app.py
GitHub 源码版首次安装需要访问 PyPI。下载失败时区分网络、代理、Python 版本和缺少依赖，勿修改全局代理或关闭证书验证。

4. 验收
检查首页和 /ask 返回 HTTP 200。进入“中选记录”，药品名填“吡拉西坦注射液”，供应省份选“天津”，其余留空。初始库应有 3 条，价格从低到高为 1.93、3.29、7.62 元。使用 researcher01 和口令 meddemo 登录，应看到研究员工作台。
在“智能查询”的“手动输入 SQL”中执行 SELECT COUNT(*) AS total FROM selected_item，初始结果应为 121。可用浏览器或 HTTP 客户端完成。若数据有差异，报告实测值，保留现场。
自然语言生成 SQL 是选配。没有 API Key 也要先完成上述验收。无需向我索取密钥，不要读取或输出已有密钥。若需开通，告诉我在“智能查询 → API 设置”中自行填写。

5. 交付
保留可访问的服务，告诉我安装目录、实际地址、Python 版本、各项验收结果、账号、下次启动与停止方法。未执行的项目请明确说明。若有阻塞，给出具体失败步骤和去除敏感信息后的错误摘要。
~~~
