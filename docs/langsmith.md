# LangSmith 配置与调用路径

本系统已实现可关闭的 LangSmith 追踪。它记录应用执行边界：本轮请求、需求提取、状态合并、回复生成、模型调用和目录保存。它不包含模型内部思维链。

最后核对：2026-12-11。本机已完成 goods-advisor / local 的真实远端接收验收。配置文件不随 Git 分发，新设备仍需填写自己的密钥。

## 1. 准备追踪目的地

在自己的 LangSmith 工作区创建一个外部 agent，选择 Local 环境，复制实际 agent identifier。identifier 不是展示名称，不能根据名字猜测。

准备同一工作区的 API key，确认账户区域与 API endpoint；多工作区凭据按需配置 workspace ID。无需把本地后端部署到 LangSmith。

参考：[创建 agent](https://docs.langchain.com/langsmith/create-an-agent)、[配置目的地](https://docs.langchain.com/langsmith/log-traces-to-agent)。

## 2. 编辑本机配置

在 backend/.env 中增加或修改以下项，保存后重启后端：

~~~dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=在本机填入真实密钥
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_AGENT_ID=goods-advisor
LANGSMITH_AGENT_ENVIRONMENT=local
~~~

endpoint 必须匹配工作区区域。需要时增加 LANGSMITH_WORKSPACE_ID。示例中的中文说明是占位值，不能原样作为凭据。

如使用已有旧项目目的地，可改用 LANGSMITH_PROJECT，清空 LANGSMITH_AGENT_ID。两种目的地只能选一种；当前 SDK 兼容项目方式，优先采用账户界面提供的 agent/environment 配置。

本系统通过 Pydantic Settings 读取配置，再显式创建 Client 和 tracing_context；不依赖 SDK 恰好读取到 .env。

## 3. 在 LangSmith 核对一轮调用

启动系统，发送一条测试消息，查看对应 agent 的 Local 环境。可使用页面“本轮诊断编号”搜索根 run ID；若界面没有直接搜索入口，通过最近执行时间和会话 metadata 查找。

预期调用结构：

~~~text
chat_request
├── load_session
├── shopping_conversation
│   ├── extract_requirements
│   │   └── ChatDeepSeek：结构化提取
│   ├── merge_requirements
│   └── respond_or_clarify
│       └── ChatDeepSeek：流式回复
├── read_saved_state
└── save_session_index
~~~

具体模型节点的展示名称随集成版本变化。外层加载的是会话存在性检查；图内部还会读取检查点，不承诺为每条 SQL 建单独节点。

核对以下内容：

- 根追踪 ID 与本轮 run_id 一致，图、节点和模型具有正确父子关系。
- 同一会话的不同执行使用不同 run_id，metadata 中 session_id/thread_id 相同。
- 能看到用户输入、需求变化、模型输入输出、耗时，以及出现异常的节点。
- 页面显示“已配置”或响应 trace_id 有值，只说明代码启用了上报；必须在远端看到记录才算真实验收通过。

## 页面右下角的 Trace 入口

本地界面右下角可查看当前会话最近记录的一轮。后端先使用当前凭据读取对应运行，再由 SDK 解析私有详情 URL；确认后显示“查看本轮 Trace”，在新标签中打开，不创建公开分享。

开启配置后应发送一条新消息。旧会话未记录追踪编号时无法补出历史链接。后台批量上报可能有延迟，pending 状态可稍后重新获取。详情查询独立等待最多 12 秒，成功链接在后端缓存；该查询不阻塞聊天生成。密钥需要有读取该运行的权限；仅能写入而无法读取的凭据可能不能确认链接。

追踪未启用、配置不齐、远端尚不可见或网络失败时，页面显示对应状态，不提供猜测链接。执行编号保存到检查点，切换历史不会串到其他会话。接口为 GET /sessions/{session_id}/trace。

## 4. 开关和数据范围

完整追踪会上报消息、模型输入输出、需求状态、结果及耗时。Settings、密钥、Request 和连接对象不作为业务追踪入参。

关闭方式：

~~~dotenv
LANGSMITH_TRACING=false
~~~

保存后重启。关闭时 trace_id 为 null，不向 LangSmith 发送本轮追踪；本地历史与 DeepSeek 调用继续工作。远端暂不可用不应阻断聊天，但追踪可能缺失或延迟。

删除本地会话不会删除远端追踪。终端日志也独立保留。本系统当前不提供远端记录清理界面。

## 5. 排查没有调用树

| 现象 | 检查 |
| --- | --- |
| /status 显示追踪未启用 | 开关、密钥和目的地是否齐备，是否已重启 |
| 页面显示已配置但远端无记录 | 工作区、endpoint 区域、凭据权限、agent identifier 和 environment |
| 只有零散模型记录 | 是否在本系统聊天入口发起请求，是否使用了旧后端进程 |
| 多轮没有聚合 | 查子节点 metadata 中 session_id/thread_id，不能只看本地检查点编号 |
| 程序退出后仍缺最后一轮 | 看终端追踪提交提示，核对网络与远端；退出时只做有限等待 |

当前自动测试用离线记录客户端验证根、图、节点和实际 LangChain 模型调用的父子关系及关闭开关，不会向 LangSmith 发请求。这与真实上报验收是两项独立结果。

实现位置：backend/app/core/tracing.py、backend/app/services/chat.py、backend/app/agent/graph.py。参考：[程序化配置](https://docs.langchain.com/langsmith/trace-without-env-vars)、[自定义追踪](https://docs.langchain.com/langsmith/annotate-code)。

## 真实接入验收

2026-12-11 使用本机配置连接 https://api.smith.langchain.com，复用已注册的 goods-advisor / local，并明确工作区。安装的 langsmith-trace 已由官方迁移为 langchain-agent-tracing，本机同时保留旧入口和继任技能；按继任指引保留 LangGraph 原生追踪、根请求上下文及 thread_id。

验证分为两个独立部分：35 项离线回归全部通过；另用临时数据库发送两轮真实 DeepSeek 消息，第二轮正确回忆 6000 元预算与编程用途。读取第二轮远端记录，确认 14 个节点、1 个根、2 次模型调用，无孤立子节点、无执行错误；所有节点 thread_id 一致，根与模型的输入输出完整，配置中的 API 密钥未出现在测试追踪中。浏览器的流式路径另创建一条名称以“LangSmith 接入验证”开头的咨询。

查看自己的调试记录时，请从应用内打开当前会话的 LangSmith 链接。

当前 SDK 的 read_run/get_run_url 已出现弃用提示，计划在 2027-01-31 后移除。升级 SDK 前需按 [官方迁移指南](https://docs.langchain.com/langsmith/smithdb-sdk-migration-runs) 改用 runs.retrieve 与 runs.get_url，并继续验证目的地、权限与私有链接。


## 京东取证链路（V2）

本轮加入 research_products 节点。节点内模型以结构化决策选择是否检索，工具边界为 jd_search_products、jd_product_detail；模型调用仍使用原生 LangChain 追踪。工具输入只包含查询词或SKU，输出为筛选后的商品证据，浏览器Cookie、签名和原始响应不会进入追踪。

真实自主检索验收已核实完整30节点、无错误、各节点thread_id一致；节点数随决策和查询次数变化，不固定为旧版14个。一次搜索加两次详情不等于所有候选都读取了详情，需查看工具输入与输出中的SKU和detail_verified。

遇到问题先看：research_products 中是否作出 search／detail 决策；工具status是否登录／验证／访问受限；SKU与配置是否对应；price.condition是否被保留；最后看 respond_or_clarify 是否准确使用证据。初始模型生成超时的失败追踪单独保留，不能混为采集失败。
