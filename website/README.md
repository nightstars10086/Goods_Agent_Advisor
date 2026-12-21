# Goods Agent Advisor 官网

Vercel 独立项目。项目根目录为 website，框架选择 Other，静态目录 public，无需构建。仅部署 public、api 与 vercel.json。桌面版目录和环境变量不参与部署。

## 本地检查

在此目录运行 `node --test`。可在 public 下启动静态文件服务预览官网。使用 Vercel 的开发服务器时可一起验证 Node 函数。

## 多多进宝

注册时填写生产域名的 HTTPS 根地址和同域的 `/api/pdd/callback`。不要使用预览域名。无参数 GET 或 HEAD 可检查入口。接口接收浏览器授权回跳，不接收订单推送。

应用申请阶段不用设置密钥。获得应用 ID 后，核实推手授权类型与平台文档。在 Vercel 的生产环境设置 PDD_SITE_ORIGIN（HTTPS 域名，不含末尾斜线）和 PDD_CLIENT_ID，再重新部署。在同一浏览器访问 `/api/pdd/start`，发起带随机 state 的请求。未配置时此入口返回 503。

回调校验 state 和十分钟有效的浏览器 Cookie，拒绝缺少或重复的参数。成功仅表示收到与授权会话匹配的回跳，无法代替平台验证授权码。当前不交换令牌，不持久化授权码，不连接桌面账号。真实授权前需按获批权限确认是否需要令牌，再实现相应的服务端交换与安全交付。不要将 Client Secret 放进 HTML、URL、仓库或浏览器。平台日志可能包含请求 URL，避免分享真实回调链接。
