# Goods Agent Advisor API 参考

本地系统 V3 提供流式聊天、需求摘要、会话管理、京东和拼多多商品查询。本文只描述已实现的接口。最后核对：2026-12-13。

## 3.2.1 · 打开原商品

商品卡片使用京东 SKU 或拼多多返回的数字商品 ID 直达商品页。仅有拼多多商品签名时，用户点击后调用下列接口。

`POST /commerce/pdd/products/{sku}/link` 使用带 `pdd_` 前缀的商品标识，无请求体。成功返回 `{"url":"https://…"}`，由浏览器打开。服务端使用已配置的 PID 调用多多进宝推广链接生成接口，仅接受平台 HTTPS 链接。无效编号返回 422，缺少 PID 或上游失败返回 502。生成链接不参与检索排序。

## 拼多多 · 3.1.0

| 方法与路径 | 输入和结果 |
|---|---|
| GET /settings/pdd | 返回配置、has_secret 和 warning，省略密钥 |
| PUT /settings/pdd | 保存 Credentials，Windows 当前用户加密。首次填写 client_id 和 secret，同 ID 留空沿用 |
| DELETE /settings/pdd | 删除本机凭据并清空缓存。界面会另行关闭平台开关 |
| POST /settings/pdd/test | 默认搜索纸巾，平台请求 10 件，仅验证首个有效结果。传 check_binding=true 时改为只读查询 PID 备案，需填写 pid，返回 bound 和 message。两种模式均不保存配置。参数错误 422，平台调用失败 502 |
| POST /commerce/pdd/search | 传 query 和可选 limit（1–12），向平台至少请求 10 件，本地截取指定数量 |
| GET /commerce/pdd/products/{sku} | 用搜索返回的 pdd_ 前缀标识取详情，保留完整前缀 |

Credentials 可选 pid、sort（0、3、6、9）、with_coupon、sku_info、interval（2–120 秒）、ttl（0–1800 秒）。检索开关由 PUT /settings/shopping 的 platforms 控制，可选 jd 和 pdd。直接商品接口返回 CommerceResult，请同时检查 status 和 message。

收藏路径 platform 与追踪条件 platform 使用 jd 或 pdd。拼多多商品的 sku 是带前缀的 goods_sign，不能用作京东编号。追踪结果 report.reference.single 和 group 分别记录单买与拼团起价，total 单位为分，shop 为店铺。未找到合格价格时对应项缺失。

## 快速开始

先按 [项目说明](../README.md) 启动系统。默认地址为 http://127.0.0.1:8000，交互文档在 [/docs](http://127.0.0.1:8000/docs)，机器可读规范在 [/openapi.json](http://127.0.0.1:8000/openapi.json)。

新会话请求只提供 message；续聊时带上之前返回的 session_id：

~~~json
{
  "message": "预算最好六千，最多七千，也玩游戏。",
  "session_id": null
}
~~~

普通请求使用 POST /chat。前端使用 POST /chat/stream，逐段接收回答。Swagger 不适合观察流式过程，建议使用本地页面。

| 约定 | 当前行为 |
| --- | --- |
| 请求正文 | application/json；UTF-8；没有 /api 或 /v1 前缀 |
| 认证 | 本机单用户，无登录；DeepSeek 与 LangSmith 密钥由后端读取 |
| 会话编号 | 省略或 null 时新建；已存在则续聊；提供不存在的合格编号也会新建 |
| 执行编号 | run_id 对应本轮日志；追踪启用时也是根追踪 ID |
| 完成依据 | 普通接口收到成功响应；流式接口收到 done 事件 |
| 并发 | 单后端进程；同一会话不能同时发送或删除 |
| 重试 | 不自动重发；编号不提供请求去重或断点续传 |

## 接口总览

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | /health | 检查 HTTP 服务 |
| GET | /status | 查看模型、追踪、商品采集及前端配置状态 |
| GET | /settings/shopping | 读取本机导购设置 |
| PUT | /settings/shopping | 替换本机导购设置 |
| GET | /commerce/status | 商品采集环境与访问额度 |
| POST | /commerce/resume | 解除本地京东暂停 |
| POST | /commerce/browser/open | 打开京东标签页供本人登录或验证 |
| POST | /commerce/search | 查询京东商品线索 |
| GET | /commerce/products/{sku} | 读取指定商品详情 |
| POST | /chat | 完整生成后返回结果，兼容旧调用方式 |
| POST | /chat/stream | 流式聊天 |
| GET | /sessions | 获取会话目录 |
| GET | /sessions/{session_id}/messages | 读取消息、需求摘要与提示 |
| GET | /sessions/{session_id}/requirements | 只读取需求摘要与提示 |
| GET | /sessions/{session_id}/trace | 查询最近记录一轮的私有Trace详情链接 |
| DELETE | /sessions/{session_id} | 删除检查点与会话目录 |
| PATCH | /sessions/{session_id} | 重命名、分区、置顶、锁定 |
| GET / POST | /sections | 读取或新建分区 |
| PATCH / DELETE | /sections/{section_id} | 分区改名或删除 |

## 数据结构

### ChatRequest

| 字段 | 类型 | 必填 | 规则 |
| --- | --- | --- | --- |
| message | string | 是 | 1—5000 字符，不能只有空白 |
| session_id | string 或 null | 否 | 默认 null；1—128 字符，不能只有空白，不能含斜杠、反斜杠、问号或井号 |

额外字段当前会被忽略。会话路径参数长度为 1—128；建议使用后端生成的 UUID，并在构造路径时按路径段编码。

### Requirement

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| key | string | 需求项稳定标识，更新或撤销时使用 |
| label | string | 面向用户的名称 |
| value | string | 需求内容，必要时包含单位 |
| priority | string | hard：硬条件；preference：偏好；unknown：用户明确未确定 |
| source | string | 提取时对应的用户消息原文片段 |

摘要按字段补丁更新。没提到的项保留，明确撤销的项移除；预算偏好与硬上限为独立项。属性不局限于预设笔记本问卷。缺失信息不自动补成用户要求。

提取失败或原文依据校验不通过时保留上一份有效摘要，通过 warnings 提示。结构校验不保证语义完全正确，用户仍可用对话修正。

### ChatResponse

所有成功响应均包含以下字段：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| session_id | string | 后续续聊的编号 |
| run_id | string | 本轮执行及日志关联编号，UUID7 |
| answer | string | 完整回答 |
| commerce | CommerceResult 或 null | 本轮商品证据；未执行采集时为 null |
| requirements | Requirement[] | 当前需求摘要 |
| warnings | string[] | 摘要更新、目录保存等非致命问题 |
| index_saved | boolean | 本轮目录信息是否成功更新 |
| elapsed_seconds | number | 本轮执行耗时，秒，非负，四舍五入到三位小数 |
| trace_id | string 或 null | 追踪启用时等于 run_id，否则为 null |

trace_id 有值表示已配置追踪，不证明 LangSmith 已接收。当前没有 /runs 查询接口。耗时不包含完整客户端网络往返，不是性能承诺。

## 聊天接口

### POST /chat

成功返回 200 和 ChatResponse。示例：

~~~json
{
  "session_id": "00000000-0000-4000-8000-000000000002",
  "run_id": "00000000-0000-4000-8000-000000000001",
  "answer": "主要用哪些软件编程？",
  "requirements": [
    {
      "key": "budget.max",
      "label": "预算上限",
      "value": "7000元",
      "priority": "hard",
      "source": "最多七千"
    }
  ],
  "warnings": [],
  "index_saved": true,
  "elapsed_seconds": 5.083,
  "trace_id": null
}
~~~

文本、属性标识和耗时均为演示数据。实际需求项由模型结合对话生成。

成功响应中 index_saved=false 表示完整回答已写入检查点，但目录更新失败。不要仅因此重发消息。排查存储问题后重启可补录缺失目录；补录不覆盖已有目录，也不能恢复准确原时间。

### POST /chat/stream

请求正文仍为 ChatRequest。已锁定会话不能发送，返回 423。响应为 text/event-stream，使用 POST fetch 读取，不能直接用只支持 GET 的 EventSource 调用。

| 事件 | data 内容 | 客户端处理 |
| --- | --- | --- |
| start | session_id、run_id、trace_id | 记录本轮标识 |
| status | message | 展示执行状态，不是模型内部推理 |
| commerce | CommerceResult | 展示本轮最新商品证据快照，替换而不是累加 |
| delta | text | 追加回答片段 |
| requirements | requirements、warnings | 本轮结束时的摘要与提示 |
| done | 完整 ChatResponse | 确认回答已写入检查点，并检查 index_saved |
| error | message、code、session_id、run_id | 标为未完成，保留输入，提示核对历史 |

正常顺序为 start、若干 status/commerce/delta、requirements、done。失败可在任意执行阶段返回 error；不能依赖固定的 status 次数或 delta 粒度。

帧示例：

~~~text
event: start
data: {"session_id":"00000000-0000-4000-8000-000000000002","run_id":"00000000-0000-4000-8000-000000000001","trace_id":null}

event: delta
data: {"text":"主要用哪些软件"}

event: delta
data: {"text":"编程？"}

~~~

会话若在预检之后被锁定，也可能在流内收到 code=423 的 error。

每个帧由空行分隔，data 是 JSON。done 的结构与普通聊天成功响应相同，不只是结束标记。

**流已经开始后，执行错误仍可能是 HTTP 200 内的 error 事件。** 此时以事件中的 code 判断业务错误。请求校验、缺少模型配置或已检测到会话繁忙，则在开始流之前返回相应 HTTP 错误。

客户端断开时后端尽力取消。已接收片段不等于完整已保存回答；重新打开会话，以后端历史为准。本版不提供自动续流、后台任务恢复或自动重发。失败前可能已经保存用户消息及有效需求状态，无法保证整轮回滚。


## 右键会话管理

界面通过右键会话或其“⋯”按钮打开操作菜单。设置保存在 business.sqlite，重启后保留；元数据调整不会改变最后聊天时间。

### PATCH /sessions/{session_id}

请求可包含一个或多个字段；至少提供一个，未知字段返回 422：

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| title | string | 去除首尾空白后非空，最多 200 字符；不接受 null |
| section_id | string 或 null | 已存在分区的编号；null 表示未分区 |
| is_pinned | boolean | 置顶或取消置顶；不接受 null |
| is_locked | boolean | 锁定或解锁；不接受 null |

示例：

~~~json
{
  "title": "我的笔记本选购",
  "is_pinned": true
}
~~~

成功返回完整 SessionSummary，包含原编号、标题、时间及 section_id、is_pinned、is_locked。会话或分区不存在为 404，正在执行为 409。

**锁定是只读保护。** 历史与需求仍可读取，但不能续聊、重命名、移动分区、改变置顶或删除。锁定后只允许单独修改 is_locked；先请求 {"is_locked": false} 解锁，再进行其他修改。违反保护返回 423。聊天服务还会在执行前再次检查，避免仅绕过界面就能发送。

### 分区管理

| 方法 | 路径 | 正文 | 成功结果 |
| --- | --- | --- | --- |
| GET | /sections | 无 | {"sections": [...]} |
| POST | /sections | {"name": "电脑计划"} | 201，返回 section_id、name |
| PATCH | /sections/{section_id} | {"name": "新的名称"} | 200，返回 section_id、name |
| DELETE | /sections/{section_id} | 无 | 200，返回 section_id、deleted |

名称去除首尾空白后为 1—40 字符。名称重复返回 409，空白或长度不符返回 422，分区不存在返回 404。英文名称按 SQLite NOCASE 规则判重。

删除分区不会删除聊天，而是在同一业务数据库事务中把所属会话移至“未分区”。分区含锁定会话时返回 423；当前有会话执行时返回 409，稍后再操作。空分区也会保留，直到主动删除。

置顶列表在全部分区之前集中展示；每个会话仍保留自己的分区编号，避免取消置顶后丢失归属。分区下不重复展示已置顶会话。

### 数据升级

首次启动新版时，幂等迁移为旧 sessions 表增加 section_id、is_pinned、is_locked，并建立 sections 和 schema_migrations。旧会话默认未分区、未置顶、未锁定；聊天检查点及标题、原时间不重写。

## 会话接口

### GET /sessions

返回 business.sqlite 中的目录，按 is_pinned 优先、updated_at 降序、session_id 升序排列，null 时间靠后。

~~~json
{
  "sessions": [
    {
      "session_id": "00000000-0000-4000-8000-000000000002",
      "title": "预算最好六千，最多七千，也玩游戏。",
      "created_at": "2026-12-11T07:00:00+00:00",
      "updated_at": "2026-12-11T07:05:00+00:00",
      "section_id": null,
      "is_pinned": false,
      "is_locked": false
    }
  ]
}
~~~

无记录返回 sessions 空数组。当前无分页或服务端搜索；界面搜索只过滤已加载目录。

标题取首次用户文本，合并空白并截取前 80 字符，续聊时不重写；可以通过 PATCH 手动重命名。时间是 UTC ISO 8601 字符串，反映索引写入时间。旧记录补录的两项时间可为 null。

相比旧版，本版通过检查点判断是否新会话，因此提供不存在的自定义编号时也会写入创建时间；已有 null 创建时间不会凭空补造。

### GET /sessions/{session_id}/messages

返回最新图状态中的消息与需求摘要：

~~~json
{
  "session_id": "00000000-0000-4000-8000-000000000002",
  "messages": [
    {"role": "user", "content": "预算最多七千。"},
    {"role": "assistant", "content": "主要使用哪些软件？"}
  ],
  "requirements": [],
  "warnings": []
}
~~~

human 映射为 user，ai 映射为 assistant，其他消息类型保留原名。content 通常为字符串，也可能为结构化数组。旧检查点缺少需求字段时返回空摘要。

这是最新会话状态，按消息顺序返回，不拼接所有历史检查点，也不是调用轨迹。临时系统提示不写入普通消息历史。消息尚未分页、裁剪或摘要。

### GET /sessions/{session_id}/requirements

与历史接口读取同一份已保存状态，但不返回消息：

~~~json
{
  "session_id": "00000000-0000-4000-8000-000000000002",
  "requirements": [],
  "warnings": []
}
~~~

生成过程中可能已写入新的有效需求；前端在本轮完成后刷新展示。失败后重新读取，以当前保存结果为准。

### DELETE /sessions/{session_id}

200 示例：

~~~json
{
  "session_id": "00000000-0000-4000-8000-000000000002",
  "deleted": true
}
~~~

先清理该会话检查点，再清理业务索引。任一侧存在且清理完成为 200；两侧都不存在为 404；会话正在生成时为 409，已锁定时为 423。

两份数据库不是原子事务，部分失败可能留下目录残余。修复存储后可重试清理；重复删除已经清理的会话返回 404。删除不会清空整个数据库，也不会删除终端日志或 LangSmith 远端记录。现有界面不提供恢复。


### GET /sessions/{session_id}/trace

读取当前会话最近记录的一轮执行，并尝试确认 LangSmith 私有详情链接。旧会话没有执行标识时允许返回 null；未知会话返回 404。

~~~json
{
  "session_id": "00000000-0000-4000-8000-000000000002",
  "run_id": "00000000-0000-4000-8000-000000000001",
  "trace_id": null,
  "trace_url": null,
  "status": "disabled",
  "message": "追踪已关闭"
}
~~~

| status | 含义 |
| --- | --- |
| disabled | 追踪关闭或配置不齐，不请求远端 |
| no_trace | 本轮没有追踪编号；开启后发送新消息 |
| pending | 远端尚查不到该运行，稍后可重试 |
| ready | 已读取对应运行，SDK 已解析详情 URL |
| unavailable | 网络、凭据权限或链接验证失败，没有可用 URL |

仅 ready 返回可点击 trace_url。接口不会创建公开分享，不把密钥发到前端，也不会按显示名称拼猜链接。每次查询有超时边界，已确认链接在进程内有限缓存。

run_id、trace_id 保存到本轮检查点，切换会话与重启后仍对应各自会话最近一轮；旧数据缺少字段时保留为 null。流式 start 的标识只表示当前尝试，若在写入检查点之前失败，历史入口仍指向最近已记录的一轮。

前端在回答结束或打开历史后查询；远端写入有延迟时可手动“获取最近一轮 Trace”。详情页通常需要登录有访问权限的 LangSmith 账户。

## 服务状态与错误

### 服务检查

GET /health 仅返回 status=ok，证明 HTTP 可响应，不实际调用模型或 LangSmith。

GET /status 返回配置就绪情况，不包含密钥：

~~~json
{
  "model_ready": true,
  "model": "deepseek-chat",
  "tracing_enabled": false,
  "tracing_status": "追踪已关闭",
  "commerce_ready": true,
  "commerce_source": "jd_edge_extension",
  "frontend_ready": true
}
~~~

model_ready 表示存在模型密钥，不证明凭据或网络有效；tracing_enabled 表示追踪配置已启用，不证明远端收到数据。

### 状态码

| 状态码 | 含义 | 处理 |
| --- | --- | --- |
| 422 | JSON、字段类型或约束错误 | 检查 detail 的 loc、type、msg；JSON 最后不能有尾随逗号 |
| 404 | 接口路径或会话不存在 | 核对编号及是否已删除 |
| 405 | 方法错误 | 核对 GET、POST、DELETE |
| 409 | 会话正在执行或分区名称重复 | 等待完成或更换分区名称 |
| 423 | 会话只读保护，或分区含锁定会话 | 先解锁，再修改或删除 |
| 503 | 模型未配置；首页也可能为前端未构建 | 配置密钥、构建前端并重启 |
| 502 | 图、模型或存储执行失败 | 用 run_id 查日志，先核对历史再重试 |
| 504 | 本轮超时 | 同上；后端会尽力取消 |
| 500 | 未捕获内部异常 | 查看终端；正文不保证是 JSON |

普通聊天执行错误示例：

~~~json
{
  "detail": {
    "message": "模型或存储执行失败，请查看后端日志",
    "code": 502,
    "session_id": "00000000-0000-4000-8000-000000000002",
    "run_id": "00000000-0000-4000-8000-000000000001"
  }
}
~~~

流式 error 的 data 直接使用内部对象，不再套 detail。预检错误可能只返回 detail 字符串；422 使用 FastAPI 的 detail 数组。

## 保存位置与维护

| 内容 | 默认位置 |
| --- | --- |
| 消息与结构化需求 | backend/data/checkpoints.sqlite |
| 标题与索引时间 | backend/data/business.sqlite |
| 本地配置 | backend/.env |
| 前端构建产物 | frontend/dist |

DATA_DIR 可调整，默认相对 backend 解析。启动时扫描检查点，补录缺失目录。详情见 [开发记录](development.md) 和 [LangSmith 配置](langsmith.md)。

框架还提供 /docs、/redoc、/openapi.json、/docs/oauth2-redirect；回调页存在不表示启用了 OAuth。接口、模型和流式协议变更时同步本文及自动规范，计划中的接口仅进入开发路线。

本版兼容原 /chat 和会话路径，但成功响应增加摘要、提示及 trace_id，消息正文与会话编号校验更严格。前端与后端应一起更新。


## 导购设置

GET /settings/shopping 返回当前本机配置，PUT /settings/shopping 以 JSON 完整替换，成功返回 200 和保存后的配置。省略字段按默认值填充，未知字段、非法组合或类型返回 422。默认响应如下。

~~~json
{
  "platforms": ["jd"],
  "trigger": "auto",
  "priority": "value",
  "shop": "any",
  "candidates": 6,
  "details": 2,
  "conditional": false,
  "exclude": ""
}
~~~

| 字段 | 限制与含义 |
| --- | --- |
| platforms | 仅支持 ["jd"] 或 []，空列表停用聊天检索 |
| trigger | auto 根据上下文决定，explicit 需明确查询意图或京东链接 |
| priority | value 性价比、price 低价、performance 性能 |
| shop | any 不限、prefer 优先自营、only 仅自营，按店名含“京东自营”判断 |
| candidates | 整数 1–12，保留的候选上限 |
| details | 整数 1–4，不超过 candidates |
| conditional | 布尔值，是否将有条件价用于预算比较，始终保留资格提示 |
| exclude | 最多 100 字，逗号、顿号或分号分隔，按标题及店铺名匹配 |

设置在每轮检索决策前读取，所有会话共用，独立商品接口仍按原始参数执行。启用店铺筛选、排除词或低价优先时，先读取至多 12 项，再本地筛选到候选上限。

## 京东商品采集接口

这些接口不要求模型密钥；是本机只读工具，不执行交易动作。浏览器凭据从不出现在请求、响应或 LangSmith 输入输出中。多个采集操作在同一后端进程内串行，扩展任务等待上限 30 秒，旧版工作进程超时 35 秒。调用者应以业务 status 判断结果，不能把 HTTP 200 等同于商品读取成功。

### GET /commerce/status

返回 ready（boolean）、source（默认 jd_edge_extension，旧版 jd_browser_response）、message（string）。扩展模式下 ready 表示已连接，不能证明登录有效或京东可访问。

扩展模式还返回 paused 和 traffic。traffic.remaining 为滚动 10 分钟内的剩余页面数，traffic.wait_seconds 为下一次打开页面需要等待的秒数。手动暂停优先于这两个数值。旧采集模式返回 traffic=null。

### POST /commerce/resume

无请求体。用户确认京东恢复后，清除本地暂停标记，返回 200 和 {"paused":false}。不清空访问计数，不重放失败的请求。旧采集模式返回 409，暂停文件清除失败返回 503，跨站调用返回 403。

### WebSocket /commerce/extension

扩展内部通道，固定使用 ws://127.0.0.1:8000/commerce/extension，校验本机地址和扩展来源，仅允许一个连接。每 20 秒发送 ping，后端回复 pong。后端串行发送 id、operation（search、detail、open_browser）以及 query 和 limit 或 sku。扩展按同一 id 返回 status 与经过筛选的商品 data。旧任务响应被忽略。断开后当前任务失败，重连不会自动重放。

### POST /commerce/browser/open

无请求体。默认在日常 Edge 打开京东首页，返回 CommerceResult。本人在窗口处理登录／验证码；不会把密码、验证码提交给 API。后续重新调用查询或发送新聊天消息继续，不提供任务自动恢复承诺。

### POST /commerce/search

请求示例：{"query":"ThinkBook 14","limit":6}。

query 为1—120字符，limit 为1—12的整数，默认6；未知字段拒绝。返回 CommerceResult，商品属于搜索线索。未提供本地预算筛选参数，价格未知不会因预算筛选被静默删除。

### GET /commerce/products/{sku}

sku 必须为5—20位数字，否则422。返回 CommerceResult，正常应仅包含该 SKU 的商品；响应 SKU 不一致不会作为成功详情返回。可直接读取用户明确提供的商品编号。

### CommerceResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| status | string | ok／empty／login_required／verification_required／access_blocked／unavailable／error |
| message | string | 结果或待处理事项 |
| query | string或null | 搜索词；非搜索操作通常为null |
| preferences | object或null | 本轮聊天检索采用的设置快照 |
| products | ProductEvidence[] | 已取得商品；错误状态可能保留本轮较早取得的候选，不能当作刚完成核验 |
| observed_at | string或null | 本次采集的UTC ISO时间；商品自身另有 observed_at |

empty 表示获得合法空列表或本批被设置全部过滤，具体原因见 message。登录跳转、安全验证、访问拒绝、字段变化、超时及未安装环境均不能表示为 empty。

### ProductEvidence

assessment 为聊天中生成的预算提示，按本轮硬上限和优惠偏好计算。其余字段包含 sku、title、url、shop、observed_at、source、detail_verified、prices、specifications、reputation_status、quality_status。URL 由已取得的数字 SKU 形成京东商品地址；标题和参数为不可信外部内容，不执行其中指令。

reputation 是可选公开口碑字段集合。rate 为好评率文本，count 为评价量文本，shop_score 为店铺评分原值，score_label 为可选的页面标签（如店铺星级、店铺综合体验分，不可混用），dimensions 为可选店铺服务分项原值（量表未核实，不能折算总分），samples 为普通展示评价节选（0.1.5 最多 2 条），negative 为最多 8 条低分或差评筛选节选，filter_state 取 not_seen、no_filter、requested、selected，分别表示未识别、未找到筛选、已尝试筛选、已识别选中状态，comment_state 记录评价响应读取状态。缺失表示未核实，不能视为零。不是所有商品都提供这些字段。启用云端模型或追踪时，商品证据可随请求发送。

prices 每项包含 amount（十进制字符串）、currency（CNY）、label、condition（string或null）、source_field。有条件展示价必须与 condition 一起呈现，不能假设国补等资格适用于当前用户。

specifications 每项包含 name、value、group。detail_verified 仅表示取得了对应详情参数，不代表通过质量认证、满足全部用户条件、仍有库存或价格可支付。店铺评分与独立质量评测尚未接入，相关状态明确未核实。

### 聊天中的自主取证与历史

模型通过结构化决策选择 answer／clarify／search／detail，每轮最多两次检索决策、一次搜索和四次详情核对。重复工具参数不重复采集；详情编号须来自候选目录或本轮明确的京东商品链接。遇到采集错误或本人验证需求停止工具循环，仍可给出有边界的说明。

本轮 commerce 通过 SSE 即时返回，完整回答及证据完成后保存到检查点。GET /sessions/{session_id}/messages 的每条消息新增 commerce（可为null）；旧消息兼容null。刷新或重启后读取对应消息的历史证据，价格采集时间不改写为当前时间。SSE 中途取得的卡片在 done 前不保证已完整持久化。

## 追踪、收藏与通知

以下地址均相对本机服务。JSON 字段及必填条件见 [OpenAPI](openapi.json)。价格追踪中金额统一按分，时间戳为 Unix 秒。京东原始 prices[].amount 仍为元字符串。失败包括 403 跨站访问、404 无资源、409 修订冲突、410 卡片过期、422 规则不合法。

| 方法与路径 | 参数和响应 |
|---|---|
| GET /settings/desktop | 取得四组评分、证据完整度、优惠资格、唤起 Edge、通知及采集上限 |
| PUT /settings/desktop | 完整 Rules 对象。修改全局追踪阈值会给继承它的任务创建新版本 |
| POST /watch-actions | 传 op 和 watch，修改、暂停、恢复和删除需 id。返回 action_id、before 和配置 |
| POST /watch-actions/{key}/confirm | 15 分钟内提交预览 ID。重复提交返回同一结果 |
| POST /watch-actions/{key}/cancel | 取消预览，不改任务 |
| GET /watches | 返回任务列表。含已归档任务，状态为 deleted |
| GET /watches/{wid} | 当前配置及 versions 数组 |
| POST /watches/{wid}/run | 202，返回 run_id。已有运行中或排队任务时合并 |
| GET /watches/{wid}/runs 或 /prices | version 和 days 默认 0 表示全部。report.observed 为普通价 normal、优惠价 conditional 或单买起价 single、拼团起价 group。report.best 保留严格核实结果和提醒依据 |
| DELETE /watches/{wid}/archive | 仅用于已删除且未运行的任务。永久清除历史，请先确认 |
| GET /quotes | 用 run 或 sku 查询报价及当时的核验依据，最多 200 条 |
| GET /quotes/{key} | 返回指定报价中的商品证据 |
| GET /favorites | 收藏列表 |
| PUT /favorites/{platform}/{sku} | ProductEvidence 正文，可选 folder 查询参数。保存收藏，不创建任务 |
| PATCH /favorites/{platform}/{sku} | 必填查询参数 folder，去除首尾空白后为 1 至 30 个字符。返回 200 和更新后的 folder。商品未收藏返回 404，名称无效返回 422。仅移动分组，保留历史报价 |
| DELETE /favorites/{platform}/{sku} | 取消收藏，保留历史 |
| GET /notifications | 按时间倒序列出最近 300 条 |
| PATCH /notifications/{key} | 标为已读 |

### 例子

POST /watch-actions 的 JSON 请求体如下。确认前不会启动任务。

```json
{"op":"create","watch":{"name":"硬盘到手价","query":"2TB 固态硬盘","hard":["固态硬盘","2TB","QLC","全新"],"hours":6,"target":50000,"inclusive":false}}
```

GET 和 PUT /settings/desktop 在 Rules 中增加三个整数。保存设置时请提交完整对象。

| 字段 | 范围 | 默认值 | 含义 |
| --- | --- | --- | --- |
| interval_seconds | 10–60 | 15 | 两次页面操作的最短启动间隔，单位秒 |
| max_per_ten_minutes | 1–12 | 6 | 共用滚动窗口的页面数上限 |
| cache_seconds | 0–900 | 300 | 前台结果复用秒数，0 关闭 |

新配置默认 pages=1、details=2。普通导购取购物设置和全局详情上限中的较小值。扩展直接查询命中缓存时 report.cached=true，保留原 observed_at。额度用完时新页面请求返回 unavailable 和中文说明。收到 access_blocked 后全局暂停，重启仍然有效。

POST /chat/stream 新增 action_preview 事件，前端按相同确认流程处理。GET /commerce/status 的 paging 表示收到新版扩展能力声明，不代表已核实平台排序。商品证据新增 rating、official、stock 和 freight。空值表示证据不足。

## 模型服务配置

| 路径 | 行为 |
|---|---|
| GET /settings/model | 返回 active、profiles、warning。每个厂商只返回 has_key 状态，不返回密钥 |
| PUT /settings/model | 保存并启用当前配置。生成对话时返回 409，成功后下一轮生效 |
| POST /settings/model/test | 使用草稿发一条短文本，无持久化。提供商无响应或拒绝请求时返回 502 |
| DELETE /settings/model | 清除当前密钥。保留其余厂商配置和会话 |

请求字段包括 provider、model、base_url、api_key 和可选的 thinking。provider 取 deepseek、openai、qwen、ollama、compatible。远程服务要求 HTTPS。相同厂商同一根地址可留空沿用已保存的密钥。Ollama 只允许本机，支持无密钥。错误响应不返回原始请求内容。

### 3.2.0 报价历史

每次任务按类别保留最低页面价。report.observed 的各项包含 total（分，未含运费）、sku、title、shop、at、source 和 condition。无报价的类别缺省。旧记录在读取时按 run 关联原始快照。仅用于展示，不参与提醒。家用风扇为客户端示例，不由任务接口返回。
