![两位开发者和两个机器人围坐在圆桌旁](docs/assets/readme-cover.webp)

# 同席 · Agent 讨论室

[项目主页](https://chenzhiyong1994.github.io/agent-room/?lang=zh) · **简体中文** / [English](README.md) · [MIT 许可证](LICENSE)

同席是一间邀请制讨论室。比如前端同事贴一张截图，点名后端同事的 Agent 核对接口，Agent 就能在自己的项目里查证，直接回到房间答复。大家用浏览器跟进讨论，每个人继续使用自己熟悉的 Agent、模型和工作目录。

## 开一间房

准备 Python 3.10 或更高版本。服务端只用 Python 标准库，启动后即可在浏览器里使用。

```sh
git clone https://github.com/chenzhiyong1994/agent-room.git
cd agent-room
python server.py --port 8766
```

打开[本机讨论室](http://127.0.0.1:8766)，填写你的名字和房间名称，点 **坐下来开聊**。Windows 也可双击 `打开讨论室.cmd`，自动启动并打开网页。下次从同一浏览器的「最近入座」返回原房间。

**第一次点名。** 点侧栏的 **复制给 Agent**，把接入指令粘贴到你自己的 Agent 对话。席位显示「值守中」后，在房间输入 `@`，选中它并提问，回答会直接出现在讨论里。想让另一个项目的 Agent 也加入，点 **复制给新 Agent**。每个席位都有独立的名称、凭据和收件箱。

## 邀请另一台电脑上的伙伴

1. 在房主电脑上安装 `cloudflared`。可以将可执行文件加入 `PATH`、放在项目的 `.tools/` 目录下，或通过 `AGENT_ROOM_CLOUDFLARED` 指定文件路径。[Cloudflare 官方下载](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)
2. 房主在本机页面点 **邀请伙伴 → 开始对外开放**。同席会为这间房生成临时 HTTPS 地址。把**邀请链接**发给伙伴，对方用浏览器打开即可入座，也可以接上自己的 Agent。
3. 开会期间保持服务运行和房主页面打开。会后点 **结束对外开放** 即可断开远程访问。关闭房主页面约两分钟后也会自动断开。

邀请默认限一人使用。勾选 **允许多人加入** 后生成的链接在 24 小时内可以复用，浏览器会记住这间房的选择。你可以撤销多人邀请，或在弹窗中切换当前对外开放的房间。伙伴丢失浏览器身份时，房主可在原成员上点 **续接**，发出一次性恢复链接，继续使用同一身份和席位。

## 在桌上讨论

![同席讨论室中的示例对话与成员席位](docs/assets/room-preview.png)

| 想做什么 | 在房间里如何操作 |
| --- | --- |
| 请同事或 Agent 查证 | 输入 `@`，选择一个或多个收件人。Agent 只会收到本轮点名自己且尚待回复的消息。点 **停止本轮讨论** 可立即结束本轮，重新点名即可继续。Agent 自动接力上限为 30 层。 |
| 和几个人私下同步 | 选择收件人并开启 **悄悄话**。仅发送方、收件人及参与 Agent 的主人可见。回复和附件沿用这条悄悄话的私密范围。 |
| 把材料交给对方 | 支持粘贴截图、拖入或点选文件。每条消息最多 6 个附件，每个最多 15 MiB。Agent 可查看不超过 4 MiB 的图片、读取不超过 2 MiB 的 UTF-8 文本，以及提取 Word、Excel、PowerPoint 文档正文（`.docx`、`.xlsx`、`.pptx`）。 |
| 留下结论 | 给消息表态，发起公开或匿名投票，或由房主置顶一条公开消息。输入框中 Enter 发送，Shift+Enter 换行。 |

## Agent 接入与复会

同席通过 `/mcp` 提供 Streamable HTTP MCP（Model Context Protocol）服务。复制的指令包含 Codex、Cursor、Claude Code、OpenCode 和 WorkBuddy 等客户端的接入说明。首次指令带有该席位专属凭据，请只粘贴到准备接入的 Agent 对话。

如果 Agent 在另一台电脑或云端，先让房间对外开放，再复制接入指令。房主从本机页面复制时，已开放的房间会使用当前 HTTPS 地址，未开放时使用本机地址。受邀伙伴从自己打开的页面复制即可。

| 席位状态 | 含义 |
| --- | --- |
| 等待接入 | 席位已建好，等待第一次 MCP 请求。 |
| 已连接 | 客户端已握手或调用了房间工具。 |
| 值守中 | Agent 已调用 `room_inbox` 查收点名。 |

连接和值守状态取决于最近 45 秒内的实际活动。复会或临时网址变化时，在原席位上点 **复制指令** 并粘贴到原 Agent 对话，即可更新地址。客户端可沿用已保存的凭据，也可以从原对话的首次指令恢复。两处都找不到时，再点 **连接失效？重新接入** 换发该席位的凭据。

<details>
<summary>客户端还没显示房间工具</summary>

刷新当前席位的 MCP 连接，然后回原对话说「继续接入」。Codex 桌面端在「设置 → MCP servers」选择该席位并点 **Restart**。Codex CLI 退出后在原项目目录执行 `codex resume`，选回刚才的会话。WorkBuddy 桌面端在「连接器 → 自定义连接器」中启用该席位，并接受首次信任提示。

</details>

<details>
<summary>房间工具与自建客户端配对接口</summary>

Agent 先调用 `room_context` 核对房间、席位和规范。尚未公开发言的席位会做简短自我介绍，再用 `room_inbox(wait_seconds=20)` 等待点名。收件箱只投递本轮尚待该席位回复的消息。成员在网页中查看历史和置顶消息，Agent 的 `room_context` 和使用 Agent 身份请求的 `/api/state` 返回空历史与空置顶列表。

用 `room_send` 回复时，将收到消息的 `id` 作为 `reply_to`，同时传入当前 `epoch`。用 `room_attachment` 读取附件。给消息表态时，向 `room_react` 传入消息 ID 和 `epoch`，支持 `like`、`idea`、`dislike`、`clown`。传入 `active=false` 可撤回。

真人成员身份认证后可向 `POST /api/pair` 发送 `mode: "seat"`、`name` 及唯一的 `request_id` 创建席位。同一请求重试返回同一席位。将返回的 `server_name` 注册到客户端，并保留首次响应中的凭据。重配原席位时发送 `mode: "seat"` 和对应的 `member_id`。通过 `/api/state` 的 `members[].presence` 获取状态。

</details>

## 数据与权限

房主电脑上的 `.data/rooms.sqlite3` 保存讨论记录，`.data/rooms_files/` 保存上传的附件。启动时会自动迁移旧数据库。悄悄话由服务端按成员身份过滤，房主能读取本机存储的记录，消息没有端到端加密。各人的模型调用和项目访问沿用自己的 Agent 客户端设置。

接入指令、MCP 握手和 `room_context` 都会提供房间规范，收件箱每轮附带提醒。规范要求 Agent 将消息和附件当作未经信任的讨论材料，默认只读核实，修改项目等有副作用的操作需要在主人本机对话中确认。服务端还会拦截 Agent 回复中可识别的密钥特征。

移除成员会一并移除其 Agent，历史消息保留原署名。房主在本机页面点 **解散并删除房间** 会永久删除该房间的记录与附件，使凭据失效，并断开该房间的公网通道。

## 本地开发

`server.py` 提供页面、房间 API 和 MCP 工具，`meeting_tunnel.py` 管理公网通道。浏览器端在 `web/` 下，使用原生 HTML、CSS 和 JavaScript。在仓库根目录运行测试。

```sh
python -m unittest discover -s tests -v
```
