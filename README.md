# 智选导购助手 · Goods Agent Advisor

面向个人用户的 Windows 导购应用。用自然语言描述选购需求，在同一段对话中补充预算、调整规格，再查看具体商品和历史报价。

[项目官网](https://goods-agent-advisor.vercel.app/) · [桌面使用指南](docs/desktop.md) · [API 参考](docs/api.md) · [开发记录](docs/development.md)

![价格中心显示家用静音落地扇近 30 天的普通报价和优惠报价，数据为内置示例](docs/fan-price.png)

## 从一句话开始

1. 输入“想买家用风扇”，助手会根据缺少的选购条件追问。
2. 补充“卧室，200 元以内，静音落地扇”，检查右侧的需求摘要。工具查询结果可在商品卡片中查看。
3. 输入“最多 150 元，其他不变”，观察预算是否更新，使用场景是否保留。
4. 收藏感兴趣的商品，或创建定时追踪任务。价格页可按时间查看普通价、优惠价和店铺。未接入模型时，可打开「价格 → 家用静音落地扇」体验内置示例。

## 本地启动

在 Windows 上准备 Python 3.12、Node.js 22 或 24、npm 和 WebView2。以下 PowerShell 命令从仓库根目录执行。

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-desktop.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe desktop.py
~~~

也可在完成构建后用下列命令启动浏览器版，访问 [本地应用](http://127.0.0.1:8000/) 或 [交互式接口文档](http://127.0.0.1:8000/docs)。桌面版与浏览器版共用端口，启动前请退出另一版本。

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

## 配置与数据来源

| 功能 | 配置方法 |
| --- | --- |
| 模型服务 | 在「设置 → 模型服务」填写自有模型名称、API 根地址和密钥，选择支持工具调用的模型，测试连接后保存。 |
| 京东 | 在 Edge 打开 edge://extensions，开启开发人员模式，加载仓库中的 extension 目录。登录京东后启用检索平台。扩展通过本地连接读取查询标签页的商品响应。遇到验证请在浏览器中处理。 |
| 拼多多 | 在「设置 → 检索平台」配置自己的多多进宝 Client ID、Client Secret 和备案 PID。依次检查备案、测试连接并保存。该渠道覆盖推广商品，无需浏览器扩展。 |
| LangSmith | 默认关闭。启用后调试内容可能包含对话与商品数据，详见 [追踪配置](docs/langsmith.md)。 |

价格序列按页面报价记录。优惠资格、运费和选中规格会影响实际成交价。源码运行时数据保存在 backend/data 下，请勿提交本地配置、数据库或浏览器凭据。

## 系统结构

~~~mermaid
flowchart TD
    UI[Vue / PyWebView] --> API[FastAPI]
    API --> State[加载会话并合并本轮需求]
    State --> Router{LangGraph 意图路由}
    Router --> Research{商品研究}
    Router --> Watch[追踪任务管理]
    Research -->|信息不足| Reply[追问或生成回复]
    Research -->|无需检索| Reply
    Research -->|需要商品证据| Tools[京东扩展 / 多多进宝 API]
    Tools --> Reply
    Watch --> DB[(SQLite)]
    Reply --> DB
    Reply --> UI
~~~

- backend/app/agent 负责需求提取和工作流，backend/app/services 负责商品查询、价格判断与追踪。
- frontend/src 包含聊天、收藏、任务、价格和设置界面。
- extension 是京东 Edge 扩展，website 是可独立部署的[项目官网](website/README.md)。
- scripts/package321.ps1 用于 Windows 打包，需要额外安装 Inno Setup 6。

## 自动化测试

在上述环境中运行以下命令。后端测试使用隔离的数据和预设的外部返回，无需提供真实平台凭据。

~~~powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest backend/tests -q
node --test scripts/test_extension.mjs scripts/test_extension_body.mjs scripts/test_extension_reputation.mjs scripts/test_extension_worker.mjs
~~~
