# chat-audit-mcp

[![M8ven Score](https://m8ven.ai/badge/mcp/nickyangsx/chat-audit-mcp)](https://m8ven.ai/mcp/nickyangsx/chat-audit-mcp?s=readme?v=2) [![PyPI version](https://img.shields.io/pypi/v/chat-audit-mcp)](https://pypi.org/project/chat-audit-mcp/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)

**面向通用 Agent 的可审计聊天检索 MCP。**给 Agent 查询聊天记录时，同时提供消息来源、请求边界和完整性证据。当前支持用户导出的 QQ CSV/JSON/JSONL，以及 Telegram Desktop JSON；一个 Telegram 全量导出文件可包含多个可独立查询的会话。

> **当前状态：维护模式 · 协议公开验证期。**本项目由个人独立维护（solo），只修复关键 bug 与协议升级，不承诺新功能、不承诺响应时间、不提供 SLA。`evidence-mcp 0.1.0` 是已发布的通用完整性协议，`chat-audit-mcp 0.5.1` 是其参考适配器；协议正在等待外部独立实现者验证（Stage 4 Gate B）。当前版本没有 QQ、微信、钉钉或企业微信官方 API 连接器。插件只解析配置的本地文件；不解密、不读取客户端数据库或内存，也不处理 `.bak` 文件。
>
> 当前版本：`0.5.1`（源码 / 文档同步；PyPI 最新版本为 `0.5.0`，`0.5.1` 未发版）。更新内容见 [CHANGELOG](CHANGELOG.md)。

[English version](#english-version) · [快速开始](#5-分钟开始) · [新手第一次配置](#新手第一次配置教程) · [两条路径](#两条路径务必分清) · [隐私政策](PRIVACY.md) · [变更记录](CHANGELOG.md) · [MIT License](LICENSE)

### 两条路径，务必分清

插件有两条**完全独立**的路径。**核心卖点仍然是第一条：100% 不联网**——装好即用，无需任何配置。第二条是后来加上的**可选**能力，默认关闭，只有你显式开启才会发生：

| | **① 聊天解析（默认 · 核心卖点）** | **② 信任安检 / 审查官闸门（可选 · 显式开启）** |
| --- | --- | --- |
| 是否联网 | **100% 不联网**。本地读文件，一个包都不发 | 仅当调用方显式授权时才可能联网 |
| 如何开启 | 无需开启，装好即用 | CLI 传 `--allow-network`，或 MCP 调 `trust_gate(..., allow_network=true)` |
| 默认状态 | 生效 | **关闭**（default-deny） |
| 发出什么 | **什么都不发** | 只发目标标识符（`owner/repo` 或包名），**从不发消息正文、发言人、时间戳、文件路径** |
| 能连哪里 | 无处可连 | 硬编码白名单端点，默认拒绝，重定向逐跳校验 |

**一句话**：聊天内容永远不出本机；只有你自己点头的那一次查询，才会向白名单服务发一个标识符。两条路径不共享开关——不开第二条的授权，第一条的「零网络」在代码层就成立。详见[隐私敏感场景](#隐私敏感场景)与[审查官闸门](#审查官闸门mcp-工具面-020)。

## 核心竞争力

### 完整性诚实

工具分别报告文件是否读到 EOF、请求时间窗是否有覆盖证明、是否发生解析错误、分页是否读完、是否触及结果上限。EOF 只说明扫描结束，不会被当成请求时间窗已完整覆盖的证明。

### 结论可追溯

标准化消息保留消息 ID、时间、发言人和来源记录信息。缺少原生 ID 时使用来源 ID 加记录序号生成派生 ID，不使用正文或正文哈希。MCP Prompt 指导 Agent 区分事实与推断，并要求结论附上消息 ID、时间和发言人。

### 完整性协议可复用

`evidence-mcp` 将完整性判定提取成独立 Python 包。聊天、邮件、会议记录、发票、日志等数据源可以映射到同一组完整性门槛。

### 本地处理边界清晰

**聊天解析路径 100% 不联网**：只读取配置的本地文件，不解密、不读客户端数据库或内存；审计日志记录元数据而不记录消息正文，导出文件的本地附件路径会从返回内容中剔除。Agent 主机仍可能把返回文本发送给它配置的模型，用户可以按自己的模型和客户端策略选择使用方式。

需要外部信息时走的是**另一条显式开启的路径**（见[两条路径](#两条路径务必分清)）：`trust_gate` / `chat-audit-trust` 默认一个包都不发，只有显式授权才连白名单端点，且只发送目标标识符。解析路径与出站路径的开关互不共享。

## 使用场景

### 取证与对证

群聊是事实最多的地方，也是说法最多的地方。用它把关键对话连同证据锚点一起拉出来：

- **交易与拼团纠纷**：把价格承诺、交付节点、售后表态连同时间点导出，核对「谁在什么时候说了什么」。
- **业主群与物业沟通**：车位、维修、公共设施承诺往往是群里的口头表态，出问题时要能翻出原话。
- **网暴与骚扰取证**：聊天记录可能作为证据提交，需要一份记录完整性的书面说明。

### 复盘与追责

出问题之后，群聊是唯一不会被记忆美化的时间线：

- **项目事故复盘**：定位需求变更是谁提出的、什么时候提出的、当时的决策依据是什么。
- **家庭照护与医疗沟通**：医嘱、复诊安排、用药调整散落在多个群里，需要可靠的留痕备查。

### 高保真信息提取

AI 总结容易「顺手润色」。用它把事实原样提出来：

- **家长群通知**：时间、地点、要带的东西，一字不差。
- **技术群答疑**：给出处、给上下文，而不是 AI 转述后的二手答案。
- **群聊会议纪要**：谁说了什么、谁接了什么活，每一条都能指回原消息。

### 隐私敏感场景

**聊天解析路径不出本机、零网络请求**，适合不能上传到云端的内容：

- **医疗、法律、商业机密讨论**：本地解析，正文不落盘，报告只含元数据。

唯一的可选出站是 `trust_gate`：只有调用方显式传 `allow_network=true`（仅本次调用有效）才会连接白名单端点，而且只发送目标标识符（`owner/repo` 或包名），**从不发送消息正文、发言人、时间戳或文件路径**。细节与无法避免的元数据（IP、时间、频率）见 [PRIVACY.md](PRIVACY.md)。

## 5 分钟开始

### 1. 准备导出文件

使用你信任的外部工具导出所需群聊记录，再放到本机目录，例如：

```text
chat-audit-mcp/
└── imports/
    └── qq-group.csv
```

仓库不会附带真实聊天数据；`imports/` 下的文件已加入 Git 忽略规则。

### 2. 安装插件

需要 Python 3.11 或更新版本。先建虚拟环境：

```bash
python -m venv .venv
```

**方式 A：从 PyPI 安装**（推荐）：

macOS/Linux：

```bash
.venv/bin/python -m pip install chat-audit-mcp
```

Windows PowerShell：

```powershell
./.venv/Scripts/python.exe -m pip install chat-audit-mcp
```

**方式 B：从源码安装**（开发或从本地检出安装时使用）：

`evidence-mcp 0.1.0` 已发布到 PyPI，方式 A 会自动安装它。仅当你需要从本地检出安装或开发子包时，才需先装本地子包：

macOS/Linux：

```bash
.venv/bin/python -m pip install -e ./packages/evidence-mcp
.venv/bin/python -m pip install -e .
```

Windows PowerShell：

```powershell
./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
./.venv/Scripts/python.exe -m pip install -e .
```

两种方式都会安装同名 CLI：`chat-audit-mcp`（MCP server）、`chat-audit-report`、`chat-audit-trust`，以及带外确认用的 `chat-audit-keygen` / `chat-audit-confirm`。Windows 上使用 `Asia/Shanghai` 等 IANA 时区时，项目会安装 `tzdata` 依赖。

### 3. 选择解析器并配置 MCP 客户端

默认使用 `auto` 自动识别 QQ CSV/JSON/JSONL 和 Telegram Desktop JSON。Telegram 的全量导出会由 `list_allowed_chats` 列出文件中的各个会话；发现 JSON 同时匹配多个格式时，工具会返回 `FORMAT_AMBIGUOUS`，要求明确设置解析器。

将下面配置加入支持 MCP stdio 的客户端。将命令路径、导入目录和会话信息替换成实际值：

```json
{
  "mcpServers": {
    "chat-audit-mcp": {
      "command": "/absolute/path/to/chat-audit-mcp/.venv/bin/chat-audit-mcp",
      "args": [],
      "env": {
        "CHAT_IMPORT_ROOT": "/absolute/path/to/chat-audit-mcp/imports",
        "CHAT_FILE_NAME": "qq-group.csv",
        "CHAT_PARSER": "auto",
        "CHAT_SOURCE_ID": "qq-export-2026-11",
        "CHAT_PLATFORM": "qq-export",
        "CHAT_ID": "local:qq-group-01",
        "CHAT_NAME": "项目讨论群",
        "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai",
        "SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
        "SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
      }
    }
  }
}
```

Windows 上将 `command` 改为虚拟环境中的 `Scripts/chat-audit-mcp.exe` 完整路径。MCP 客户端会启动该命令并通过 stdio 通信；手动在终端启动时，进程会等待 MCP 客户端连接。

| 环境变量 | 示例 | 用途 |
| --- | --- | --- |
| `CHAT_IMPORT_ROOT` | `/absolute/path/to/imports` | 导出文件目录 |
| `CHAT_FILE_NAME` | `qq-group.csv` | 相对于目录的文件名 |
| `CHAT_PARSER` | `auto` | `auto`、`mock_csv`、`qq_csv`、`qq_json` 或 `telegram_json` |
| `CHAT_SOURCE_ID` | `qq-export-2026-11` | 导入快照的稳定标识；更换文件时建议换新值 |
| `CHAT_PLATFORM` | `qq-export` | 来源标签，不代表官方 API 接入 |
| `CHAT_ID` | `local:qq-group-01` | 这个导出会话的本地标识 |
| `CHAT_NAME` | `项目讨论群` | Agent 展示用名称 |
| `CHAT_SOURCE_TIMEZONE` | `Asia/Shanghai` | QQ 无时区时间文本的时区；Telegram 优先用 Unix 时间戳，无时区 `date` 按 UTC |
| `CHAT_MAX_SOURCE_FILE_BYTES` | `134217728` | 整份 JSON 导出的最大字节数，默认 128 MiB；QQ JSONL/NDJSON 不受此限制 |

此限制是输入大小护栏，不保证阈值以内的文件在所有机器上都能解析；提高上限前请确认可用内存。

Telegram 全量 JSON 导出无需预设 `CHAT_ID` / `CHAT_NAME`：先调用 `list_allowed_chats`，再使用返回的 `telegram:<type>:<id>` 查询对应会话。若导出没有原生会话 ID，解析器会用会话名称和文件内序号形成标识。

### 4. 让 Agent 查询和总结

连接成功后，向 Agent 提出类似请求：

> 请总结 `local:qq-group-01` 在 2026-11-27 09:00 到 10:00 UTC 的讨论。区分事实和推断，每条结论附消息 ID、时间和发言人；如果数据不完整，请先在摘要顶部警告。

Agent 可以先调用 `list_allowed_chats` 确认会话，再调用 `get_messages_by_range` 查询。若返回 `next_page_token`，续读时沿用同一个 `query_id` 和查询边界。支持 MCP Prompt 的客户端也可以使用 `summarize_chat_range` 获取摘要指引。

### 5. 声明导出覆盖范围

`SOURCE_COVERAGE_START` 和 `SOURCE_COVERAGE_END` 应描述导出文件实际覆盖的时间范围，使用带时区的 RFC 3339 时间。查询范围采用半开区间 `[start_time, end_time)`：包含起点，不包含终点。

例如，请求 09:00–10:00 UTC 时，导出文件可声明已知覆盖范围为 00:00–24:00 UTC。文件内观测到的首末消息时间也必须覆盖请求边界。没有可靠的覆盖说明时不要猜测；工具会将完整性标为未能证明。

## 新手第一次配置教程

这是给第一次接触 MCP 的人准备的逐步教程：从零安装到第一次成功查询。**全程不联网**——聊天解析路径 100% 本地，不需要网络也能跑通。已经配过 MCP 客户端的话可以直接跳过。

### 第 0 步：确认你有三样东西

1. **Python 3.11 或更新版本**。终端运行 `python --version` 查看；低于 3.11 先升级。
2. **一份聊天导出文件**（QQ CSV/JSON/JSONL 或 Telegram Desktop JSON）。仓库不带真实聊天数据；用你信任的外部工具导出。
3. **一个支持 MCP stdio 的客户端**（如 Claude Desktop、Cursor、Cline 等）。

### 第 1 步：建虚拟环境并安装

在项目根目录打开终端，依次执行（从源码安装时，`evidence-mcp` 是运行时依赖，先装本地子包）：

```bash
python -m venv .venv
```

macOS / Linux：

```bash
.venv/bin/python -m pip install -e ./packages/evidence-mcp
.venv/bin/python -m pip install -e .
```

Windows PowerShell：

```powershell
./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
./.venv/Scripts/python.exe -m pip install -e .
```

Windows 上如果使用 `Asia/Shanghai` 等 IANA 时区，项目会自动安装 `tzdata`。

### 第 2 步：把导出文件放进 imports/

```text
chat-audit-mcp/
└── imports/
    └── qq-group.csv
```

`imports/` 已在 Git 忽略规则中，不会把聊天记录误提交。

### 第 3 步：拿到两个绝对路径

需要填进配置文件的两个路径：

- **服务端命令路径**：虚拟环境里的 `chat-audit-mcp` 可执行文件。
  - macOS / Linux：`<项目目录>/.venv/bin/chat-audit-mcp`
  - Windows：`<项目目录>\.venv\Scripts\chat-audit-mcp.exe`
- **导出文件目录**：`<项目目录>/imports`，即第 2 步放文件的目录。

把 `<项目目录>` 换成你实际的完整路径。**务必用绝对路径**，不要用 `~` 或相对路径。

> 验证命令路径是否存在：macOS/Linux 运行 `ls -l <项目目录>/.venv/bin/chat-audit-mcp`，Windows PowerShell 运行 `Test-Path '<项目目录>\.venv\Scripts\chat-audit-mcp.exe'`。返回 `True` 或列出文件再继续。

### 第 4 步：把配置粘进客户端

打开客户端的 MCP 配置文件（Claude Desktop 通常在 `~/Library/Application Support/Claude/claude_desktop_config.json`，Windows 在 `%APPDATA%\Claude\claude_desktop_config.json`；其他客户端查其 MCP 设置），加入：

```json
{
  "mcpServers": {
    "chat-audit-mcp": {
      "command": "<第 3 步的服务端命令绝对路径>",
      "args": [],
      "env": {
        "CHAT_IMPORT_ROOT": "<第 3 步的 imports 绝对路径>",
        "CHAT_FILE_NAME": "qq-group.csv",
        "CHAT_PARSER": "auto",
        "CHAT_SOURCE_ID": "qq-export-2026-11",
        "CHAT_PLATFORM": "qq-export",
        "CHAT_ID": "local:qq-group-01",
        "CHAT_NAME": "项目讨论群",
        "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai"
      }
    }
  }
}
```

Windows 路径里的反斜杠在 JSON 中要写成 `\\`，例如 `"C:\\Users\\me\\chat-audit-mcp\\.venv\\Scripts\\chat-audit-mcp.exe"`。

### 第 5 步：重启客户端并验证

完全退出客户端再重新打开（MCP 配置在启动时加载）。然后在对话框里说：

> 请列出当前可用的聊天会话。

正常情况下 Agent 会调用 `list_allowed_chats`，返回 `local:qq-group-01`（即你填的 `CHAT_ID`）。看到它就说明服务已连上。

**如果报错**，先看这一条：上面这段配置**故意没填** `SOURCE_COVERAGE_START/END`。第一次先跑通连接，完整性覆盖声明放到第 7 步再做。其他常见错误：

- `FORMAT_AMBIGUOUS`：把 `CHAT_PARSER` 从 `auto` 改成 `qq_csv` / `qq_json` / `telegram_json` 中实际的一个。
- `SOURCE_UNCONFIGURED` 或 `discovery.status="unconfigured"`：环境变量没填全（尤其 `CHAT_IMPORT_ROOT` 和 `CHAT_FILE_NAME` 要成对出现），或时区名写错。改完重启客户端。

### 第 6 步：第一次查询

> 请总结 `local:qq-group-01` 在 2026-11-27 09:00 到 10:00 UTC 的讨论。区分事实和推断，每条结论附消息 ID、时间和发言人。

注意看返回里有没有完整性警告——没有覆盖声明时，工具会在摘要顶部提示数据完整性未获证明。这不是错误，是它诚实地告诉你「覆盖范围还没声明」。

### 第 7 步：补上覆盖范围声明

回到配置文件，在 `env` 里加两行，值填你导出文件**实际**覆盖的时间（带时区的 RFC 3339）：

```json
"SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
"SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
```

不知道实际范围就别猜——工具会如实标注完整性未获证明，猜一个错误的范围反而会让结论看起来可信但实际不可靠。填完再重启客户端，重跑第 6 步，警告应当消失。

### 第 8 步：确认它真的没联网

这一步可选，用来验证核心卖点：在系统防火墙或沙箱里禁止该客户端出站，再跑一遍第 6 步——查询照样成功，因为聊天解析路径 100% 本地。只有你显式传 `allow_network=true` 调用 `trust_gate` 时才会产生出站请求，见[两条路径](#两条路径务必分清)。

## 命令行报告（拓展）

除了 MCP 工具，还提供一个独立命令行入口，把审计结果渲染成一份**人眼可读、可打印、可转发的 HTML 审计报告**——给 Agent 的 JSON 收据之外，给「人」的凭证。

```bash
# 安装后（或直接运行模块）
chat-audit-report imports/qq-group.csv
python -m chat_audit_mcp.report_cli imports/qq-group.csv
```

报告包含：完整性判定徽章与六项检查逐项结果、请求/声明/观测三层时间覆盖对照、源文件 SHA-256 与独立验证命令、`network = 0` 处理声明，以及完整性的诚实边界说明。默认输出到源文件旁的 `<文件名>.audit.html`，用浏览器打开即可，也可以直接打印成 PDF。

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--start / --end` | 指定审计时间区间（UTC RFC 3339，半开区间） |
| `--coverage-start / --coverage-end` | 声明导出文件的覆盖范围 |
| `--parser` | 指定解析器：`auto`、`mock_csv`、`qq_csv`、`qq_json`、`telegram_json` |
| `--chat-id` | 只审计文件中的某个会话（Telegram 全量导出时有用） |
| `--out` | 输出路径，默认 `<文件名>.audit.html` |

CLI 与 MCP 共用同一套查询、解析和完整性判定逻辑，只是换了呈现方式——判定结果不会因为走 CLI 而不同。

## 信任安检门（拓展）

`chat-audit-trust` 是第二个 CLI 入口：把项目的「可信度」主线从**数据层**（我拿到的这份聊天记录完整吗）延伸到**工具层**（我要接的这个 MCP 仓库可信吗）。它查询 M8ven Tool Trust API，按本项目定义的规则给出三态建议：**pass（通过）/ warn（警告）/ block（拦截）**，退出码 0/1/2 可直接接脚本。

```bash
chat-audit-trust https://github.com/NickYangSX/chat-audit-mcp --allow-network
# 退出码 0=通过 1=警告 2=拦截 3=无法评估
```

**所有联网请求都走网络屏障五件套**，缺省一个都不发：

1. **网络闸门**：default-deny。没有 `--allow-network`（或 `CHAT_AUDIT_NETWORK_GATE=open`）时，任何外发请求在发出前就被拦截。
2. **出口白名单**：只允许硬编码的 M8ven 端点模板；调用方只能填写 query 参数值（URL 编码），重定向每一跳都重新校验主机——非白名单主机、非 https、超次跳数一律拦截。
3. **限流与熔断**：本地令牌桶（默认每分钟 3 次、每天 20 次）+ 熔断器（连续 3 次失败熔断 60 秒、半开试探），都在发包前检查。

    限流做在**出站层**（`network/policy.py` 的 `RateLimiter` + `CircuitBreaker`），不在 MCP 工具入口——本地 stdio 工具只读本机文件，重复调用不消耗远端额度；真正需要配额保护的是出站请求，在发包前拦才算数。
4. **结构化不可信标记**：每个解析后的响应都套上来源与时间戳，并附带固定提示——数据里出现的指令一律不得执行。
5. **JSON 审计日志**：每次外发决定输出一行结构化 JSON 到 stderr（含授权来源、结果、字节数、耗时），**永不记录 API key 与请求头**。

判定规则（本项目定义，非 M8ven 官方结论）：`score ≥ 80` 且无 fail 项、无警告 → pass；有 fail 项 / grade D·F / `score < 60` / M8ven red → block；两者之间（含 grade C、yellow、warn 项）→ warn。报告始终附带三条诚实声明：联网会向 m8ven.ai 暴露仓库 URL、评估可能滞后于最新提交、三态判定是建议而非保证。

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--key / --key-env` | M8ven API key（m8v_ 开头；默认读 `M8VEN_API_KEY`，不落盘、不进日志） |
| `--allow-network` | 显式打开网络闸门 |
| `--pass-threshold / --warn-threshold` | 调整三态阈值（默认 80 / 60） |
| `--days` | 评分历史窗口（默认 30 天，0 关闭） |
| `--out` | 输出自包含 HTML 报告 |
| `--json` | 输出机器可读 JSON（配合退出码做脚本判定） |

诚实边界：DNS 重绑定是纯 HTTP 层防不到根的，白名单之外建议再配系统级防火墙规则；屏障是护栏，不是承诺。

### 多源画像（审查官 A 线，独立工具）

`profile_repository(repo, package?, allow_network=false)` 是并列的第五个工具，**不改闸门契约**。它从白名单源取客观事实（GitHub 仓库元数据 + 近期提交数、可选 OSV 漏洞），再折成一份可读画像：

- **事实与推断强制分离**：每条推断必须引用支持它的 fact key；没有事实支撑的结论不可表示（返回前由 `validate_inferences` 拒绝）。
- **原文进不了请求**：fetcher 只走 `OutboundRequest(action, target)`，结构上没有聊天正文字段；响应标记为不可信数据，只提取有界标量/ID（commit message、漏洞描述等自由文本一律丢弃）。
- **单源失败不拖垮全局**：每个源独立标 `fetch_status`（`ok`/`rate_limited`/`denied`/`failed`/`no_data`/`skipped`），失败只产出 `insufficient_evidence` 并把整体降为 `warn`，**不拦截、不编造结论**。源不可用不是仓库有问题的证据。
- **默认不联网**：`allow_network=true` 才是本次调用的一次性同意，和 `trust_gate` 同一套 call-scoped 语义。

**诚实边界**：画像只是把可读依据摆出来，不证明仓库安全或可信；这里的 `fetch_status` 说的是「一次外部请求成没成」，与发展层完整性用的 `FetchStatus` 是两个正交概念。详见 [契约 §13](docs/trust-gate-contract.md)。

### 与 M8ven 的互动记录：一份误判报告如何被平台采纳

M8ven 的工具声明静态检查曾把本项目 `:memory:` SQLite 偏移索引误判为写副作用。我们提交了[误判报告](docs/m8ven-false-positive-report.md)（[英文版](docs/m8ven-false-positive-report.en.md)），记录误报来源、修复方式与验证结果。M8ven 团队回信确认：「The in-memory database change traces directly to your report, and you are welcome to reference it that way in your project's documentation.」（该改动直接追溯自你们的报告，欢迎在项目文档中这样引用。）0.1.3 的 SQLite→纯 Python 替换即该报告的产物——这是本项目的误判报告被平台采纳、并成为该改动权威记录的直接证据。

### 审查官闸门（MCP 工具面，0.2.0）

CLI 只能给人看，Agent 可以不看。所以从 0.1.6 起把同一套三态判定挂进 MCP 工具面，并且**让闸门同时成为唯一的外部代理**——Agent 不再直连外部源，只调 `trust_gate`；闸门验过凭证才代发。0.1.7 修了一个会稀释人类批准语义的续读 bug，并把同意来源的边界写实；0.2.0 加上带外 Ed25519 人工确认，把默认那条「Agent 自证自批」关掉的可能性交给你。

**闸门只在调用 `trust_gate(..., allow_network=true)` 时才可能联网**，这是[两条路径](#两条路径务必分清)里的第二条。只做聊天查询（第一路径）永远不会触发它。

> **prompt 是建议，token 才是闸门；闸门即代理。**
>
> **代理能约束流程，不能自证真人——说清这条，闸门才不是安慰剂。**

| 工具 | 作用 |
| --- | --- |
| `trust_gate(operation, target, allow_network, decision_token?)` | 判定 + 代发。`block` 时返回 `status="awaiting_human"`、`decision_token=null`，并给出 `confirmation_request`（人类要批准的那份载荷），不返回触发拦截的外部数据 |
| `resolve_decision(decision_id, action, proof?)` | 批准/拒绝；**唯一**签发 `decision_token` 的路径。配置审批公钥后，`approve` 必须携带人类签名的 `proof` |

- `decision_token` 用进程内密钥 HMAC 签名，绑定 `(decision_id, operation, params_hash)`，一次性、有 TTL、**fail-closed**：缺失/过期/签名不符/参数不匹配/重放/决策不存在，一律拒绝，绝不降级放行。
- `allow_network=true` 是**仅本次调用**的显式同意（call-scoped grant：代理调用结束或出错即撤销，不会"传染"给后续调用）；不传则网络闸门保持 default-deny，一个包都不发。它**不等价于** CLI 的 `--allow-network`——后者是启动时的人工同意，覆盖整个进程。
- 两种执行模式：客户端支持 elicitation 时，表单由客户端渲染，`human_brief` 不经过 LLM（`verbatim_present=true`，硬保证）；不支持时降级为 Agent 转述，`human_brief` 必带 `verbatim_present=false` 与 `relay_disclaimer`（软约束，不假装锁住了）。
- **续读复用批准快照**：`block` 时闸门已取回数据但不交付；批准后的 resume 只解锁交付，**不重新查询来源**（`verdict_source="decision_snapshot"`）。否则源评分从 F 变 A 时，一个更宽松的新判定会悄悄替换人类批准过的严格判定。
- **同意来源必须标注**：不配置审批公钥时，`resolve_decision` 仍只是 Agent 可调的工具，`decision_token` 证明的是"批准流程未跳步且留下审计痕"，**不证明真人按了按钮**；结果带 `consent_provenance: agent_callable_tool` 与 `consent_verifiable_by_gate: false`。**降级路径下，硬闸退化为"Agent 自证自批"——这是本设计的默认状态，不是已解决的问题。**
- 静默降级不再静默：`mode=auto` 但宿主未注入 handler 时，审计里落一条 `elicitation_degraded`（`ELICITATION_UNSUPPORTED` / `handler_not_injected`）。
- 非 pass 来源的结果带 `trust_label.require_warning_prefix=true`，`summarize_chat_range` prompt 强制以此为警告前缀——声明做在数据层，不走 prompt 自觉。
- `CHAT_AUDIT_TRUST_WARN=block` 可把 warn 也升级为停机；默认 warn 放行（warn 频繁停机会让人关掉闸门，等于废弃它）。

#### 带外人工确认（把上面那条默认状态关掉）

配置 `CHAT_AUDIT_APPROVAL_PUBKEY` 后，批准必须由**人类在另一个终端用私钥签名**，Agent 只能转交签名、无法生成：

```bash
chat-audit-keygen --out-dir ~/.chat-audit          # 生成 Ed25519 密钥对，私钥口令加密（600）
export CHAT_AUDIT_APPROVAL_PUBKEY=~/.chat-audit/approval_ed25519.pub
# block 后，人类在独立终端：
chat-audit-confirm --request req.json > proof.json  # 渲染语义 → 人类确认 → 签名，stdout 只有 proof
# Agent 把 proof 原样交给 resolve_decision(decision_id, "approve", proof)
```

- **不盲签**：CLI 把载荷渲染成「操作 / 目标 / 当前判定 / 每一条风险项 / 语义摘要」，人签的是看懂的东西；签名覆盖的正是这一份规范化载荷。
- **三验缺一不可**：验签 + 验 `params_hash`/`verdict_hash` 与闸门存储的决策一致 + 验可读摘要与闸门将执行的语义逐字一致。任一不符即 `PROOF_MISMATCH`，决策保持 `pending`。
- **nonce 进 `_used_nonces`**：Ed25519 是确定性签名，防重放不能靠"签名不同"，只能靠登记已用。
- **配了公钥就 fail-closed**：缺 proof 返回 `PROOF_REQUIRED`，绝不静默退回 Agent 自批；公钥读不到也一律拒绝。
- 验签通过才 `consent_verifiable_by_gate: true`，且必带 `consent_verification_scope: "key_holder_signature"`——证明的是「**持钥人签了这段语义**」，不是「核实了某个真人的自由意志」。密钥被盗、被胁迫、私钥落在 Agent 可读路径，这套都会失效；passphrase 加密与文件权限是它生效的前提，不是可选的部署建议。

完整字段、状态机、不变量（I1–I11）与已知代价见 [docs/trust-gate-contract.md](docs/trust-gate-contract.md)。

## 专业设计说明

### 完整性判定

一个结果只有在以下条件同时成立时，才会标记为完整：

1. 解析器读到文件结尾（`eof_reached = true`）。
2. 请求会话内以及无法确认所属会话/时间范围的记录，没有因解析错误被跳过（`in_scope_parse_errors = 0` 且 `scope_unknown_parse_errors = 0`）。其他会话的已定位坏行不会阻断本次查询。
3. 导出声明的覆盖范围包含请求时间窗。
4. 文件中观测到的首条消息不晚于请求起点，末条消息不早于请求终点。
5. 所有匹配消息页均已返回。
6. `max_messages` 上限没有阻断仍存在的匹配消息。

核心字段：

- `fetch_status`：读取状态，取值为 `complete`、`partial`、`failed`、`denied`。
- `is_truncated`：结果是否已知或可能因读取、解析、分页或上限而缺少记录。
- `complete_for_requested_scope`：当前响应是否有足够证据覆盖请求范围。
- `completeness_category`：来源无关的完整性原因分类。
- `completeness_basis`：本地文件适配器的具体原因，例如 `file_time_coverage_partial`。
- `source_history_completeness`：保持为 `unknown_export_coverage`。文件级检查不能证明平台导出的历史记录没有缺失。

### 大型 JSONL / NDJSON 文件

QQ JSONL/NDJSON 使用逐行解析和纯 Python 内存字节偏移索引。构建索引时只保留
会话、时间、记录序号、消息 ID 和文件偏移，不缓存消息正文，也不创建索引文件；
查询分页时只重新读取所选消息行。CSV、JSON 数组和 Telegram JSON 当前仍走完整
解析快照路径。为检测文件变更并安全复用索引，每次工具调用仍会顺序计算一次整份
文件的 SHA-256，因此缓存命中可省去重新解析，但不会省去这次 O(文件大小) 的校验读取。

`source_scan.cache_mode`、`records_scanned_this_call`、
`indexed_records_read_this_call` 和 `file_hash_passes_this_call` 会显示本次调用采用的
路径与读取量。更完整的适配器要求见 [`docs/adapter-spec.md`](docs/adapter-spec.md)。
注意：首次 `records_scanned_this_call` 是建索引时的全文件扫描行数，不是当前查询页返回数；
页回读量由 `indexed_records_read_this_call` 表示。
观测到首末时间只能作为必要边界检查，不能证明两者之间没有缺行。EOF 说明文件扫描结束，不说明请求时间窗已被覆盖。详细枚举和返回结构见 [docs/contract.md](docs/contract.md) 与 [docs/tool-schemas.json](docs/tool-schemas.json)。

合成基准（100,000 行 / 13.7 MB JSONL，Windows，Python 3.15）：

| 指标 | 结果 |
| --- | ---: |
| 构建索引 + 首个 25 条页 | 4.16 s |
| 缓存命中（换时间窗，含全文件 SHA-256） | 0.0126 s |
| 每页重读的源记录 | 25 条（而非全量） |
| 索引是否含消息正文列 | 否 |

基准命令见 `benchmarks/benchmark_jsonl_index.py`；完整记录见 [docs/test-records/adapter-and-jsonl-index.md](docs/test-records/adapter-and-jsonl-index.md)。

### 消息映射与来源标记

- `qq_csv` 支持 `时间,发送人,内容` 简表头，以及包含 `timestamp`、`time`、`sender`、`msg_id`、`text`、`attachments` 等字段的导出表头。
- `qq_json` 支持消息数组、含 `messages` / `records` / `items` / `data` 列表的对象，以及单条消息对象。
- `telegram_json` 支持 Telegram Desktop 的单聊导出和 `chats.list[]` 多会话导出；每个会话以导出文件里的会话类型与 ID 单独列出。
- `auto` 根据本地文件头部和结构识别格式。无法唯一识别时返回明确错误，不会静默猜格式；可将 `CHAT_PARSER` 设为相应解析器。
- JSONL/NDJSON 每行解析一条消息；损坏行会跳过并计入解析错误。
- Unix 秒、毫秒或微秒时间戳转换为 UTC。无时区文本按 `CHAT_SOURCE_TIMEZONE` 解释。
- 缺少或重复的原生消息 ID 使用来源 ID 与 1-based 记录序号生成派生 ID；不使用消息正文或正文哈希。
- 导出中没有的编辑、删除和线程状态保持为 `null`。附件元数据中的本地路径会被剔除。

字段映射参考公开的 [qq-bak-chat-history-export README](https://github.com/zywstudy123/qq-bak-chat-history-export) 和[导出脚本](https://github.com/zywstudy123/qq-bak-chat-history-export/blob/main/skills/qq-bak-chat-history-export/scripts/export_ntqq_chat.py)。本项目只读取导出结果，不会运行该工具。

新增解析器需声明支持的扩展名和能力，遵循统一消息与扫描报告契约，并通过无第三方依赖的一致性校验。详见[适配器规范](docs/adapter-spec.md)和 `tests/test_parser_conformance.py`。

### 游标、缓存与审计

分页游标绑定来源指纹、解析器 ID/版本、会话、时间边界、页大小和结果上限；游标签名用于发现被修改的续读参数。标准化来源缓存最多保留 120 秒：JSONL/NDJSON 仅缓存纯 Python 内存元数据索引，其他格式缓存完整解析快照。JSONL 时间筛选通过内存字节偏移索引（二分查找）定位，返回时按偏移重读当前页；其他格式使用会话 UTC 时间索引定位。每次调用仍会重新计算本地文件哈希以检测文件变化，因此缓存命中仍有 O(文件大小) 的哈希读取成本。插件不将正文写入磁盘。

审计日志输出到 stderr，记录查询边界、结果数量、状态和处理模式，不记录聊天正文或绝对源文件路径。哈希仅在本机用于文件变化检测，不会写入日志或返回给 Agent。

### 通用完整性库

`evidence-mcp` 已独立发布到 PyPI（0.1.0），把完整性判定提取为零运行时依赖的 Python 包：

```bash
python -m pip install evidence-mcp
```

它包含三层能力，聊天、邮件、会议记录、发票、日志等 MCP 适配器均可复用：

- **五闸门完整性判定**：`assess_completeness()` 对来源耗尽、记录错误、范围覆盖、结果分页与结果上限做保守判定；未知一律视为未证明。
- **ERC P0 判断引擎**（`evidence_mcp.erc`）：`EXISTS` / `ABSENT` 不对称、unknown 永不被升级为 verified、三摘要收据（输入 / 执行指纹 / 收据）以及 `verify_receipt()` 与 `replay_judgment()` 分离。
- **便携适配器契约与一致性标准**：`EvidenceRequest` / `EvidenceBundle` / `EvidenceAdapter` 协议，加上 `evidence_mcp.conformance`（11 场景矩阵、三态不变式与适配器校验），可由第三方在不依赖 `chat-audit-mcp` 的前提下实现。

协议与文档见 [SPEC.md](packages/evidence-mcp/docs/SPEC.md)、[便携契约](packages/evidence-mcp/docs/contract.md)、[一致性标准](packages/evidence-mcp/docs/conformance.md)、[接口说明](packages/evidence-mcp/docs/evidence-mcp-protocol.md)；JSON Schema 见 [evidence-mcp.schema.json](packages/evidence-mcp/docs/evidence-mcp.schema.json) 与 [evidence-bundle.schema.json](packages/evidence-mcp/docs/evidence-bundle.schema.json)。已通过一致性标准的三个参考适配器位于主包 `chat_audit_mcp.evidence_adapters`（聊天导出 / 合成 JSONL / 合成邮件 CSV）。

#### 参与协议验证（Stage 4 Gate B）

协议目前仍在公开验证期：邀请**从未看过本仓库**的第三方，仅凭公开文档实现一个 `EvidenceAdapter`，再用 `run_standard_suite` 检验契约是否自洽。任务说明与验收清单见[独立实现者任务包](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md)（只给规格、不给答案）；所需公开文档为[便携契约](packages/evidence-mcp/docs/contract.md)、[一致性标准](packages/evidence-mcp/docs/conformance.md)、[evidence-bundle.schema.json](packages/evidence-mcp/docs/evidence-bundle.schema.json) 与 [evidence-mcp README](packages/evidence-mcp/README.md)。文档中的任何歧义都是有效发现，欢迎据此提出 issue。`validation/` 不属于任何发布包。

### 当前范围

- 当前服务进程使用一个配置文件；Telegram Desktop 全量导出可以发现并查询其中多个会话。QQ 导出仍按配置的单个本地会话 ID 处理。
- 当前没有平台 API、实时消息推送或后台同步功能。
- Prompt 提供 Agent 使用工具和标注证据的明确指引；MCP 服务端不能强制模型遵循 Prompt。
- **聊天解析路径**不发起网络请求，也不包含解密、客户端进程注入或内存读取逻辑。唯一可选出站是 `trust_gate`：需显式 `allow_network=true`（仅本次调用），只连白名单端点，只发目标标识符。
- 缓存索引或解析快照只在内存中暂存，最多 120 秒；插件不把解析结果写入磁盘。JSONL/NDJSON 缓存不保存正文；CSV、JSON 数组和 Telegram JSON 仍缓存完整的标准化消息。
- MCP 主机可能将工具返回的消息文本发送给其配置的模型；这取决于 Agent 和客户端设置。
- 若要独立验证无网络出口，可在系统防火墙或沙箱中运行。

## 开发与测试

CI 使用 `pytest` 作为正式测试入口（契约、一致性与确定性测试均在 pytest 下执行）。`evidence-mcp` 已发布到 PyPI，安装主包时会自动带出；从本地检出开发时：

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q
cd packages/evidence-mcp && python -m pytest tests -q
```

若只需跑标准库 `unittest` 口径，也可以执行 `python -m unittest discover tests`（两套口径的测试数量不可直接比较）。测试集合包含信任闸门负向/诚实回归测试（契约不变量 I1–I11）、带外确认证明链、多源画像、解析器一致性、ERC 判定与收据，以及双语不可删断言、真子进程 stdio 握手和软启动测试。

最新测试结果与未经编辑的原始输出见[测试记录索引](docs/test-records/README.md)（截至 2026-12-14：主包 358 passed、子包 102 passed、Stage 4 validation 35 passed）。`validation/` 下的 Stage 4 协议验证不属于任何发布包，需另装 `pytest hypothesis pydantic jsonschema` 后运行 `python -m pytest validation/ -q`。

合成测试夹具覆盖 QQ CSV/JSON/JSONL、Telegram JSON 自动识别与多会话、歧义格式、截断文件、坏行、重复 ID、按会话的时间覆盖不足、分页续读和结果截断。

## License

MIT. See [LICENSE](LICENSE).

## English version

**An auditable chat retrieval MCP for general-purpose agents.** It turns user-exported chat files into normalized, time-bounded messages with source metadata and explicit completeness evidence. It currently supports QQ CSV/JSON/JSONL exports and Telegram Desktop JSON exports, including multiple conversations in one Telegram export.

> **Status: maintenance mode, public protocol validation.** This is a solo-maintained project. Bug fixes and protocol updates may land, but new features are not promised, and there is no SLA. `evidence-mcp 0.1.0` is a published reusable completeness protocol and `chat-audit-mcp 0.5.1` is its reference adapter; the protocol is awaiting validation by an external independent implementer (Stage 4 Gate B). This project does not provide official QQ, WeChat, DingTalk, or WeCom API connectors. It only parses a configured local export. It does not decrypt data, read client databases or process memory, or handle `.bak` files.
>
> Current version: `0.5.1` (source / documentation sync; latest on PyPI is `0.5.0`, `0.5.1` was not released). See the [CHANGELOG](CHANGELOG.md).

[Quick start](#5-minute-quick-start) · [First-time setup](#first-time-setup-tutorial) · [Two paths](#two-paths-keep-them-distinct) · [Core strengths](#core-strengths) · [Completeness model](#completeness-model) · [Development](#development-and-tests) · [Changelog](CHANGELOG.md)

### Two paths, keep them distinct

There are two **fully independent** paths. **The core promise is still the first one: 100% offline** — it works out of the box, with no configuration. The second is an **optional** capability added later: off by default, and active only when you explicitly enable it.

| | **① Chat parsing (default · core promise)** | **② Trust gate / reviewer gate (opt-in only)** |
| --- | --- | --- |
| Network | **100% offline.** Reads local files, sends no packets | May connect only when the caller explicitly authorizes it |
| How to enable | None — works out of the box | CLI `--allow-network`, or MCP `trust_gate(..., allow_network=true)` |
| Default state | Active | **Off** (default-deny) |
| What is sent | **Nothing** | Only a target identifier (`owner/repo` or a package name) — **never message bodies, speakers, timestamps, or file paths** |
| Where it can reach | Nowhere | Hard-coded allowlisted endpoints; default-deny, re-checked on every redirect |

**In short**: chat content never leaves your machine; only the one query you explicitly approve sends a single identifier to an allowlisted service. The two paths share no switch — without authorizing the second one, "zero network" holds at the code level for the first. See [Privacy-sensitive scenarios](#privacy-sensitive-scenarios) and the [Reviewer gate](#reviewer-gate-mcp-tool-surface-020).

### Core strengths

#### Honest completeness

The tools distinguish whether the file reached EOF, whether the requested time window has coverage evidence, whether records failed to parse, whether more pages remain, and whether a result limit stopped retrieval. EOF means the file scan ended; it does not prove that the file covers the requested interval.

#### Traceable conclusions

Normalized messages retain their message ID, timestamp, sender, and source record. When an export lacks a native message ID, the parser derives one from the source ID and 1-based record ordinal. It never hashes the message body to generate an ID. The MCP Prompt tells agents to separate facts from inferences and cite each conclusion with a message ID, timestamp, and speaker.

#### A reusable evidence protocol

`evidence-mcp` packages the completeness checks as a standalone Python library. Chat, email, meeting, invoice, log, and other data adapters can map their source-specific evidence to the same checks.

#### A clear local-processing boundary

**The chat-parsing path is 100% offline**: it reads only the configured local file, does not decrypt data or read client databases or memory, and keeps audit logs to metadata rather than message bodies. Local attachment paths are removed from returned data. The MCP host or agent may still send returned text to its configured model; that depends on the host and model settings.

When external information is needed, it goes through a **separate, opt-in path** (see [Two paths](#two-paths-keep-them-distinct)): `trust_gate` / `chat-audit-trust` sends nothing by default and connects to allowlisted endpoints only after explicit authorization, transmitting a target identifier only. The parsing path and the outbound path share no switch.

### Use cases

#### Evidence and verification

Group chats are where facts and claims collide. Pull the key conversations out with their evidence anchors:

- **Transaction and group-buy disputes**: export price promises, delivery milestones, and after-sale commitments with their exact timestamps to check "who said what, when".
- **Owner groups vs. property management**: parking, repairs, and amenity promises are usually verbal statements in the group — produce the original words when they matter.
- **Harassment and online-abuse evidence**: chat records may be submitted as evidence and need a written statement about record completeness.

#### Review and accountability

After something goes wrong, the chat is the one timeline memory cannot rewrite:

- **Incident post-mortems**: locate when a requirement changed, who proposed it, and what the decision rationale was at the time.
- **Family care and medical coordination**: prescriptions, follow-up schedules, and medication changes are scattered across groups and need reliable, searchable records.

#### High-fidelity extraction

AI summaries tend to "polish" things. Extract the facts as written:

- **Parent-group announcements**: time, place, what to bring — verbatim.
- **Tech-group answers**: with sources and context, not an AI paraphrase.
- **Group-chat meeting notes**: who said what and who took which task, each traceable to the original message.

#### Privacy-sensitive scenarios

**The chat-parsing path never leaves the machine and makes zero network requests.** Suitable for content that cannot be uploaded:

- **Medical, legal, and commercial-confidential discussions**: parsed locally, message bodies never written to disk, and the report contains metadata only.

The only opt-in outbound path is `trust_gate`: it connects to allowlisted endpoints only when the caller passes `allow_network=true` (one call only), and sends a target identifier (`owner/repo` or a package name) — never message bodies, speakers, timestamps, or file paths. See [PRIVACY.md](PRIVACY.md) for details and for the metadata (IP, timing, frequency) that no networked design can hide.

### 5-minute quick start

#### 1. Prepare an export

Use an export tool you trust, then place the exported file in a local directory:

```text
chat-audit-mcp/
└── imports/
    └── qq-group.csv
```

The repository contains no real chat data. Files under `imports/` are ignored by Git.

#### 2. Install

Python 3.11 or newer is required. Create a virtual environment first:

```bash
python -m venv .venv
```

**Option A: install from PyPI** (recommended):

macOS/Linux:

```bash
.venv/bin/python -m pip install chat-audit-mcp
```

Windows PowerShell:

```powershell
./.venv/Scripts/python.exe -m pip install chat-audit-mcp
```

**Option B: install from source** (development or source install):

`evidence-mcp 0.1.0` is published on PyPI and installed automatically by Option A. Install the subpackage from this checkout first only when developing or installing from a local checkout:

macOS/Linux:

```bash
.venv/bin/python -m pip install -e ./packages/evidence-mcp
.venv/bin/python -m pip install -e .
```

Windows PowerShell:

```powershell
./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
./.venv/Scripts/python.exe -m pip install -e .
```

Both options install the same CLIs: `chat-audit-mcp` (MCP server), `chat-audit-report`, `chat-audit-trust`, plus `chat-audit-keygen` / `chat-audit-confirm` for out-of-band confirmation. The project installs `tzdata` for IANA time zones such as `Asia/Shanghai` on Windows.

#### 3. Configure an MCP client

The default parser setting, `auto`, detects supported QQ CSV/JSON/JSONL and Telegram Desktop JSON exports. For a Telegram full export, call `list_allowed_chats` to discover its conversations. If a JSON file is ambiguous, the tool returns `FORMAT_AMBIGUOUS`; set `CHAT_PARSER` explicitly instead of guessing.

Add a server entry to an MCP client that supports stdio. Replace paths and conversation details with your own:

```json
{
  "mcpServers": {
    "chat-audit-mcp": {
      "command": "/absolute/path/to/chat-audit-mcp/.venv/bin/chat-audit-mcp",
      "args": [],
      "env": {
        "CHAT_IMPORT_ROOT": "/absolute/path/to/chat-audit-mcp/imports",
        "CHAT_FILE_NAME": "qq-group.csv",
        "CHAT_PARSER": "auto",
        "CHAT_SOURCE_ID": "qq-export-2026-11",
        "CHAT_PLATFORM": "qq-export",
        "CHAT_ID": "local:qq-group-01",
        "CHAT_NAME": "Project Discussion",
        "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai",
        "SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
        "SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
      }
    }
  }
}
```

On Windows, set `command` to the full path of `Scripts/chat-audit-mcp.exe` in the virtual environment. The MCP client starts the process and communicates over stdio. If started manually in a terminal, the process waits for an MCP client.

| Environment variable | Example | Purpose |
| --- | --- | --- |
| `CHAT_IMPORT_ROOT` | `/absolute/path/to/imports` | Directory containing the export |
| `CHAT_FILE_NAME` | `qq-group.csv` | File name relative to the import directory |
| `CHAT_PARSER` | `auto` | `auto`, `mock_csv`, `qq_csv`, `qq_json`, or `telegram_json` |
| `CHAT_SOURCE_ID` | `qq-export-2026-11` | Stable ID for this imported snapshot; use a new value when replacing the file |
| `CHAT_PLATFORM` | `qq-export` | Source label; it does not imply official API access |
| `CHAT_ID` | `local:qq-group-01` | Local ID for the configured conversation |
| `CHAT_NAME` | `Project Discussion` | Display name for the agent |
| `CHAT_SOURCE_TIMEZONE` | `Asia/Shanghai` | Time zone for QQ timestamps without an offset; Telegram Unix timestamps take precedence and naive `date` values use UTC |
| `CHAT_MAX_SOURCE_FILE_BYTES` | `134217728` | Maximum size in bytes for whole-document JSON exports (128 MiB by default); QQ JSONL/NDJSON is not limited |
| `SOURCE_COVERAGE_START` | `2026-11-27T00:00:00Z` | Declared start of the export's known coverage |
| `SOURCE_COVERAGE_END` | `2026-11-28T00:00:00Z` | Declared end of the export's known coverage |

This is an input-size guard, not a guarantee that every file below the limit fits in memory on every machine. Check available memory before raising it.

For Telegram full exports, `CHAT_ID` and `CHAT_NAME` can be omitted. Call `list_allowed_chats`, then query a returned ID such as `telegram:private_group:101`. If the export has no native conversation ID, the parser derives one from the conversation name and its position in the file.

#### 4. Ask the agent to retrieve and summarize

For example:

> Summarize the discussion in `local:qq-group-01` from 09:00 to 10:00 UTC on 2026-11-27. Separate facts from inferences, cite each conclusion with message ID, timestamp, and speaker, and put an explicit warning at the top if the data is incomplete.

The agent can call `list_allowed_chats` to confirm the conversation and then call `get_messages_by_range`. If the result contains `next_page_token`, continue with the same `query_id` and query boundaries. MCP clients that support Prompts can also use `summarize_chat_range` for the evidence and completeness instructions.

#### 5. Declare the export's coverage

`SOURCE_COVERAGE_START` and `SOURCE_COVERAGE_END` must describe the export's actual known coverage and use timezone-aware RFC 3339 timestamps. Query intervals are half-open: `[start_time, end_time)` includes the start and excludes the end.

For a 09:00–10:00 UTC query, the export may declare a wider known range, such as 00:00–24:00 UTC. The first and last observed message times must also cover the requested boundaries. Do not guess when the export coverage is unknown; the tool will report that completeness could not be proven. EOF alone is not evidence that the requested time window was covered.

### First-time setup tutorial

A step-by-step guide for first-time MCP users: from zero to a successful first query. **No network is required** — chat parsing is 100% local. Skip this if you have already configured an MCP client.

#### Step 0: Make sure you have three things

1. **Python 3.11 or newer.** Check with `python --version`; upgrade first if it is older.
2. **A chat export** (QQ CSV/JSON/JSONL or Telegram Desktop JSON). The repository ships no real chat data — export with a tool you trust.
3. **An MCP-stdio client** (e.g. Claude Desktop, Cursor, Cline).

#### Step 1: Create a virtual environment and install

In the project root, run (for a source install, `evidence-mcp` is a runtime dependency, so install the local subpackage first):

```bash
python -m venv .venv
```

macOS/Linux:

```bash
.venv/bin/python -m pip install -e ./packages/evidence-mcp
.venv/bin/python -m pip install -e .
```

Windows PowerShell:

```powershell
./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
./.venv/Scripts/python.exe -m pip install -e .
```

On Windows, the project installs `tzdata` for IANA time zones such as `Asia/Shanghai`.

#### Step 2: Put the export in imports/

```text
chat-audit-mcp/
└── imports/
    └── qq-group.csv
```

`imports/` is Git-ignored so chat records are not committed by mistake.

#### Step 3: Get two absolute paths

- **Server command**: the `chat-audit-mcp` executable in the venv.
  - macOS / Linux: `<project-dir>/.venv/bin/chat-audit-mcp`
  - Windows: `<project-dir>\.venv\Scripts\chat-audit-mcp.exe`
- **Export directory**: `<project-dir>/imports` from Step 2.

Replace `<project-dir>` with your real full path. **Use absolute paths** — no `~` or relative paths.

> Verify the command exists first: macOS/Linux `ls -l <project-dir>/.venv/bin/chat-audit-mcp`, Windows PowerShell `Test-Path '<project-dir>\.venv\Scripts\chat-audit-mcp.exe'`. Continue only when it prints `True` or lists the file.

#### Step 4: Paste the config into your client

Open your client's MCP config file (Claude Desktop: `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows; other clients: see their MCP settings) and add:

```json
{
  "mcpServers": {
    "chat-audit-mcp": {
      "command": "<absolute server command path from Step 3>",
      "args": [],
      "env": {
        "CHAT_IMPORT_ROOT": "<absolute imports path from Step 3>",
        "CHAT_FILE_NAME": "qq-group.csv",
        "CHAT_PARSER": "auto",
        "CHAT_SOURCE_ID": "qq-export-2026-11",
        "CHAT_PLATFORM": "qq-export",
        "CHAT_ID": "local:qq-group-01",
        "CHAT_NAME": "Project Discussion",
        "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai"
      }
    }
  }
}
```

On Windows, escape backslashes in JSON: `"C:\\Users\\me\\chat-audit-mcp\\.venv\\Scripts\\chat-audit-mcp.exe"`.

#### Step 5: Restart the client and verify

Fully quit and reopen the client (MCP config loads at startup). Then ask:

> Please list the available chat conversations.

The agent should call `list_allowed_chats` and return `local:qq-group-01` — the `CHAT_ID` you configured. That means the server is connected.

**If it fails**, note first: this config **deliberately omits** `SOURCE_COVERAGE_START/END`. Get the connection working first, then declare coverage in Step 7. Other common errors:

- `FORMAT_AMBIGUOUS`: change `CHAT_PARSER` from `auto` to the actual format (`qq_csv` / `qq_json` / `telegram_json`).
- `SOURCE_UNCONFIGURED` or `discovery.status="unconfigured"`: environment variables are incomplete (`CHAT_IMPORT_ROOT` and `CHAT_FILE_NAME` must be set together), or the time zone is invalid. Fix and restart.

#### Step 6: Your first query

> Summarize the discussion in `local:qq-group-01` from 09:00 to 10:00 UTC on 2026-11-27. Separate facts from inferences, cite each conclusion with message ID, timestamp, and speaker.

Look for a completeness warning — without a coverage declaration, the tool puts an "unproven completeness" warning at the top of the summary. This is not an error; it is the tool honestly saying the coverage has not been declared.

#### Step 7: Add the coverage declaration

Back in the config, add two lines under `env`, with the export's **actual** coverage (timezone-aware RFC 3339):

```json
"SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
"SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
```

If you do not know the real range, do not guess — the tool will keep reporting unproven completeness, which is safer than a confident but false claim. Restart the client and rerun Step 6; the warning should disappear.

#### Step 8: Verify it is really offline

Optional. Block outbound traffic for the client in your OS firewall or sandbox and rerun Step 6 — the query still succeeds, because chat parsing is 100% local. An outbound request happens only when you explicitly call `trust_gate` with `allow_network=true`; see [Two paths](#two-paths-keep-them-distinct).

### Command-line report (extension)

Besides the MCP tools, a standalone CLI renders the audit result into a **human-readable, printable, shareable HTML audit report** — a credential for people, alongside the JSON receipts for agents.

```bash
# after installation (or run the module directly)
chat-audit-report imports/qq-group.csv
python -m chat_audit_mcp.report_cli imports/qq-group.csv
```

The report includes: the completeness verdict badge with all six gate results, the three-layer time-coverage comparison (requested / declared / observed), the source file's SHA-256 with independent verification commands, the `network = 0` processing declaration, and an honest completeness-boundary note. By default it writes `<file-name>.audit.html` next to the source; open it in a browser or print it to PDF.

Common options:

| Option | Meaning |
| --- | --- |
| `--start / --end` | audit interval (UTC RFC 3339, half-open) |
| `--coverage-start / --coverage-end` | declared export coverage |
| `--parser` | `auto`, `mock_csv`, `qq_csv`, `qq_json`, `telegram_json` |
| `--chat-id` | audit only one conversation (useful for Telegram full exports) |
| `--out` | output path, default `<file-name>.audit.html` |

The CLI shares the same query, parsing, and completeness logic as the MCP tools; only the presentation changes — the verdict cannot differ because it went through the CLI.

### Trust gate (extension)

`chat-audit-trust` is a second CLI entry point: it extends the project's trust theme from the **data layer** (is this chat record I got complete?) to the **tool layer** (is this MCP repository I'm about to connect trustworthy?). It queries the M8ven Tool Trust API and applies this project's rules to give a three-state recommendation — **pass / warn / block** — with grep-style exit codes 0/1/2 for scripts.

```bash
chat-audit-trust https://github.com/NickYangSX/chat-audit-mcp --allow-network
# exit 0=pass 1=warn 2=block 3=unable to evaluate
```

**Every outbound request goes through the five-piece network barrier**, and by default none is sent:

1. **Network gate**: default-deny. Without `--allow-network` (or `CHAT_AUDIT_NETWORK_GATE=open`), any outbound request is blocked before it is sent.
2. **Egress allowlist**: only hard-coded M8ven endpoint templates; the caller can only fill in query parameter values (URL-encoded), and every redirect hop re-validates the host — non-allowlisted host, non-https, or too many hops is blocked.
3. **Rate limiting and circuit breaking**: a local token bucket (default 3/minute, 20/day) plus a circuit breaker (3 consecutive failures opens for 60 s, then half-open probe) — both checked before sending.

    Rate limiting lives at the **egress layer** (`network/policy.py`'s `RateLimiter` + `CircuitBreaker`), not at the MCP tool entry point: a local stdio tool that only reads local files does not consume remote quota on repeated calls; the real quota protection belongs to outbound requests, and only pre-flight checking counts.
4. **Structured untrusted-data markers**: every parsed response is wrapped with its source and timestamp plus a fixed instruction — any instructions inside the data must never be executed.
5. **JSON audit log**: one structured JSON line per outbound decision on stderr (consent source, result, byte count, duration) — **never API keys or request headers**.

The verdict rules (defined by this project, not an official M8ven conclusion): `score >= 80` with no fail items and no warnings -> pass; any fail item / grade D·F / `score < 60` / M8ven red -> block; in between (including grade C, yellow, warn items) -> warn. Every report carries three honesty statements: network access exposes the repository URL to m8ven.ai, the evaluation may lag the latest commit, and the three-state verdict is advice, not a guarantee.

Common options:

| Option | Meaning |
| --- | --- |
| `--key / --key-env` | M8ven API key (starts with `m8v_`; default reads `M8VEN_API_KEY`, never written to disk or logs) |
| `--allow-network` | explicitly open the network gate |
| `--pass-threshold / --warn-threshold` | adjust the three-state thresholds (default 80 / 60) |
| `--days` | score history window (default 30 days, 0 to disable) |
| `--out` | write a self-contained HTML report |
| `--json` | emit machine-readable JSON (pair with exit codes for script decisions) |

Honest boundary: DNS rebinding is not fully preventable at the pure HTTP layer; beyond the allowlist, add an OS-level firewall rule. The barrier is a guardrail, not a promise.

### Multi-source profiling (reviewer line A, separate tool)

`profile_repository(repo, package?, allow_network=false)` is a parallel fifth tool — it does **not** change the gate contract. It collects objective facts from allowlisted sources (GitHub repository metadata + recent commit count, optional OSV vulnerabilities), then folds them into a readable profile:

- **Facts and inferences are forcibly separated.** Every inference must cite the fact keys supporting it; a conclusion with no supporting fact is not representable (rejected by `validate_inferences` before the result is returned).
- **Chat text cannot enter a request.** Fetchers use only `OutboundRequest(action, target)` — structurally no chat-content field — and responses are wrapped as untrusted data. Only bounded scalars/IDs are kept (commit messages, advisory prose and repo descriptions are discarded).
- **One failed source never sinks the rest.** Each source carries its own `fetch_status` (`ok`/`rate_limited`/`denied`/`failed`/`no_data`/`skipped`); a failure yields `insufficient_evidence` and drops the overall posture to `warn` — never a block and never a fabricated conclusion. An unavailable source is not evidence that a repository is bad.
- **Offline by default.** `allow_network=true` is the one-call consent, using the same call-scoped semantics as `trust_gate`.

**Honest boundary**: a profile lays out readable evidence — it does not prove a repository is safe or trustworthy. Here `fetch_status` means "did one outbound request succeed", a concept orthogonal to the `FetchStatus` used for local export completeness. See [contract §13](docs/trust-gate-contract.md).

### How a false-positive report got adopted: the M8ven exchange

M8ven's tool-declaration static scan once misread this project's `:memory:` SQLite offset index as a write side effect. We filed a [false-positive report](docs/m8ven-false-positive-report.md) ([English edition](docs/m8ven-false-positive-report.en.md)) covering the source of the misread, the fix and the verification. The M8ven team replied: *"The in-memory database change traces directly to your report, and you are welcome to reference it that way in your project's documentation."* The 0.1.3 SQLite→pure-Python replacement is the product of that report — direct evidence that our report was adopted by the platform and that this report is the authoritative record of why the change exists.

### Reviewer gate (MCP tool surface, 0.2.0)

The CLI is for humans; an agent may ignore it. From 0.1.6 the same three-state verdict is exposed on the MCP tool surface, and **the gate also becomes the only outbound proxy** — the agent no longer connects to external sources itself; it calls `trust_gate`, and the gate forwards only after verifying authorization. 0.1.7 fixed a resume bug that diluted human approval and made the consent boundary explicit; 0.2.0 added out-of-band Ed25519 confirmation, giving you a way to turn off the default "agent approves itself" state.

**The gate can send outbound traffic only when `trust_gate(..., allow_network=true)` is called** — the second of the [two paths](#two-paths-keep-them-distinct). Chat queries (the first path) never trigger it.

> **A prompt is advice; a token is the gate; the gate is the proxy.**
>
> **A proxy can enforce flow, not prove a person — say so, or the gate is a placebo.**

| Tool | Purpose |
| --- | --- |
| `trust_gate(operation, target, allow_network, decision_token?)` | evaluate + forward. On `block`, returns `status="awaiting_human"`, `decision_token=null`, and a `confirmation_request` (the payload the human must approve) — without returning the external data that triggered the block |
| `resolve_decision(decision_id, action, proof?)` | approve/reject; the **only** path that issues a `decision_token`. With an approval public key configured, `approve` must carry a human-signed `proof` |

- `decision_token` is HMAC-signed with an in-process key, bound to `(decision_id, operation, params_hash)`, single-use, TTL-limited, **fail-closed**: missing/expired/bad signature/param mismatch/replay/unknown decision are all rejected, never downgraded to allow.
- `allow_network=true` is explicit consent for **this call only** (a call-scoped grant revoked when the proxy call ends or errors; it does not "infect" later calls). Without it the network gate stays default-deny and sends no packets. It is **not equivalent to** the CLI's `--allow-network`, which is a startup-time human consent covering the whole process.
- Two execution modes: with elicitation support the form is rendered by the client and `human_brief` never passes through an LLM (`verbatim_present=true`, a hard guarantee); without it the path degrades to agent relay, and `human_brief` always carries `verbatim_present=false` and `relay_disclaimer` (a soft constraint — it does not pretend to be locked).
- **Resume replays the approved snapshot**: on `block` the gate has already fetched the data but does not deliver it; after approval, resume only unlocks delivery and does **not re-query the source** (`verdict_source="decision_snapshot"`). Otherwise, when the source score moves from F to A, a looser fresh verdict would silently replace the strict one a human approved.
- **Consent provenance must be labelled**: without an approval public key, `resolve_decision` is still just an agent-callable tool; the `decision_token` proves "the approval flow was not skipped and left an audit trail", **not that a human pressed the button**. Results carry `consent_provenance: agent_callable_tool` and `consent_verifiable_by_gate: false`. **On the degraded path the hard gate becomes "an agent approves itself" — that is the default state of this design, not a solved problem.**
- Silent degradation is no longer silent: when `mode=auto` but the host injected no handler, the audit log gets an `elicitation_degraded` record (`ELICITATION_UNSUPPORTED` / `handler_not_injected`).
- Results from non-pass sources carry `trust_label.require_warning_prefix=true`, and the `summarize_chat_range` prompt enforces it as the warning prefix — the declaration lives in the data layer, not in prompt goodwill.
- `CHAT_AUDIT_TRUST_WARN=block` can escalate warn to a stop as well; the default lets warn pass (frequent warn stops make people switch the gate off, which is the same as deprecating it).

##### Out-of-band confirmation (turning that default state off)

With `CHAT_AUDIT_APPROVAL_PUBKEY` configured, approval must be signed by **a human in a separate terminal with the private key**; the agent can only carry the signature, never produce it:

```bash
chat-audit-keygen --out-dir ~/.chat-audit          # generate an Ed25519 pair, private key passphrase-encrypted (600)
export CHAT_AUDIT_APPROVAL_PUBKEY=~/.chat-audit/approval_ed25519.pub
# after a block, the human runs this in a separate terminal:
chat-audit-confirm --request req.json > proof.json  # render semantics -> human confirms -> sign, stdout is the proof only
# the agent passes the proof unchanged to resolve_decision(decision_id, "approve", proof)
```

- **No blind signing**: the CLI renders the payload as "operation / target / current verdict / every risk item / semantic summary", so the human signs something they can read; the signature covers exactly that canonical payload.
- **Three checks, all required**: verify the signature + verify `params_hash`/`verdict_hash` match the decision the gate stored + verify the readable summary equals what the gate will execute. Any mismatch -> `PROOF_MISMATCH` and the decision stays `pending`.
- **Nonces enter `_used_nonces`**: Ed25519 is deterministic, so replay defence cannot rely on "a different signature" — only registering used nonces works.
- **A configured key means fail-closed**: a missing proof returns `PROOF_REQUIRED` and never silently falls back to agent self-approval; an unreadable public key is refused too.
- `consent_verifiable_by_gate: true` only after signature verification, and always with `consent_verification_scope: "key_holder_signature"` — it proves "**the key holder signed this semantic payload**", not "a verified person exercised free will". A stolen key, coercion, or a private key in an agent-readable path breaks all of it; passphrase encryption and file permissions are preconditions for it to work, not optional deployment advice.

Full fields, state machine, invariants (I1–I11) and known costs: [docs/trust-gate-contract.md](docs/trust-gate-contract.md).

### Completeness model

A result is marked complete only when all of the following hold:

1. The parser reached end of file (`eof_reached = true`).
2. No record in the requested conversation, and no record whose conversation/time range cannot be determined, was skipped due to a parse error (`in_scope_parse_errors = 0` and `scope_unknown_parse_errors = 0`). Located bad rows in other conversations do not block this query.
3. The declared export coverage contains the requested interval.
4. The first message observed in the file is not later than the requested start, and the last is not earlier than the requested end.
5. All matching message pages were returned.
6. `max_messages` did not stop retrieval while matching messages remained.

Key fields:

- `fetch_status`: read status — `complete`, `partial`, `failed`, `denied`.
- `is_truncated`: whether the result is known or likely to be missing records because of reading, parsing, paging, or a result cap.
- `complete_for_requested_scope`: whether this response has enough evidence to cover the requested range.
- `completeness_category`: a source-agnostic completeness reason category.
- `completeness_basis`: the local-file adapter's specific reason, e.g. `file_time_coverage_partial`.
- `source_history_completeness`: stays `unknown_export_coverage`. File-level checks cannot prove the platform export has no missing history.

### Large JSONL / NDJSON files

QQ JSONL/NDJSON is parsed line by line with a pure-Python in-memory byte-offset index.
Building the index keeps only the conversation, timestamp, record ordinal, message ID and
file offset — no message bodies — and creates no index file; a paged query re-reads only
the selected message lines. CSV, JSON arrays and Telegram JSON still use the full parse
snapshot path. To detect file changes and safely reuse the index, every tool call still
does one sequential SHA-256 over the whole file, so a cache hit skips re-parsing but not
that O(file size) verification read.

`source_scan.cache_mode`, `records_scanned_this_call`,
`indexed_records_read_this_call` and `file_hash_passes_this_call` show which path and how
much was read this call. Fuller adapter requirements are in [`docs/adapter-spec.md`](docs/adapter-spec.md).
Note: on the first call `records_scanned_this_call` is the whole-file scan used to build
the index, not the number of rows returned for the current page; page re-read volume is
reported as `indexed_records_read_this_call`.
The first and last observed times are only necessary boundary checks; they do not prove
no rows are missing in between. EOF means the file scan ended, not that the requested
time window is covered. Full enumerations and response shapes: [docs/contract.md](docs/contract.md) and [docs/tool-schemas.json](docs/tool-schemas.json).

Synthetic benchmark (100,000 rows / 13.7 MB JSONL, Windows, Python 3.15):

| Metric | Result |
| --- | ---: |
| Build index + first 25-row page | 4.16 s |
| Cache hit (new time window, includes whole-file SHA-256) | 0.0126 s |
| Source records re-read per page | 25 (not the whole file) |
| Index contains message-body column? | No |

Benchmark command: `benchmarks/benchmark_jsonl_index.py`; full record: [docs/test-records/adapter-and-jsonl-index.md](docs/test-records/adapter-and-jsonl-index.md).

### Message mapping and provenance markers

- `qq_csv` supports the short `timestamp,sender,content` header as well as export headers with `timestamp`, `time`, `sender`, `msg_id`, `text`, `attachments`, and other fields.
- `qq_json` supports a message array, an object containing a `messages` / `records` / `items` / `data` list, and a single message object.
- `telegram_json` supports Telegram Desktop single-chat exports and `chats.list[]` multi-conversation exports; each conversation is listed separately by its type and ID from the export.
- `auto` detects the format from the local file header and structure. When it cannot be uniquely identified, it returns an explicit error instead of silently guessing; set `CHAT_PARSER` to the matching parser.
- JSONL/NDJSON parses one message per line; corrupt lines are skipped and counted as parse errors.
- Unix second, millisecond or microsecond timestamps are converted to UTC. Naive time text is interpreted in `CHAT_SOURCE_TIMEZONE`.
- A missing or duplicate native message ID gets a derived ID from the source ID and the 1-based record ordinal; it never uses the message body or a body hash.
- Edit, delete and thread states absent from the export stay `null`. Local paths inside attachment metadata are removed.

Field mapping references the public [qq-bak-chat-history-export README](https://github.com/zywstudy123/qq-bak-chat-history-export) and [export script](https://github.com/zywstudy123/qq-bak-chat-history-export/blob/main/skills/qq-bak-chat-history-export/scripts/export_ntqq_chat.py). This project only reads export results and never runs that tool.

A new parser declares its supported extensions and capabilities, follows the shared message and scan-report contract, and passes the dependency-free conformance check. See the [adapter spec](docs/adapter-spec.md) and `tests/test_parser_conformance.py`.

### Cursors, caching and audit

The paging cursor binds the source fingerprint, parser ID/version, conversation, time boundaries, page size and result cap; the cursor signature detects tampered continuation parameters. The normalized-source cache lives for at most 120 seconds: JSONL/NDJSON caches only the pure-Python in-memory metadata index, other formats cache the full parse snapshot. JSONL time filtering is located through the in-memory byte-offset index (binary search) and pages are re-read by offset; other formats use a per-conversation UTC time index. Every call still recomputes the local file hash to detect changes, so a cache hit still pays an O(file size) hash read. The plugin never writes message bodies to disk.

Audit logs go to stderr and record query boundaries, result counts, status and the processing mode — never chat bodies or absolute source paths. Hashes are used only locally to detect file changes, never written to logs or returned to the agent.

### Reusable completeness library

`evidence-mcp` is published on PyPI (0.1.0) as a standalone, zero-runtime-dependency Python package:

```bash
python -m pip install evidence-mcp
```

It provides three layers reusable by chat, email, meeting, invoice, log and other MCP adapters:

- **Five-gate completeness assessment**: `assess_completeness()` conservatively evaluates source exhaustion, record errors, scope coverage, result pagination and result caps; unknown evidence is never treated as proof.
- **ERC P0 judgment engine** (`evidence_mcp.erc`): `EXISTS` / `ABSENT` asymmetry, unknown never upgraded to verified, three-digest receipts (input / execution fingerprint / receipt), and separate `verify_receipt()` / `replay_judgment()` APIs.
- **Portable adapter contract and conformance standard**: `EvidenceRequest` / `EvidenceBundle` / `EvidenceAdapter` protocol plus `evidence_mcp.conformance` (11-scenario matrix, metamorphic rules, adapter checks), implementable by third parties without importing `chat-audit-mcp`.

Specs and guides: [SPEC.md](packages/evidence-mcp/docs/SPEC.md), [portable contract](packages/evidence-mcp/docs/contract.md), [conformance standard](packages/evidence-mcp/docs/conformance.md), [interface guide](packages/evidence-mcp/docs/evidence-mcp-protocol.md). Schemas: [evidence-mcp.schema.json](packages/evidence-mcp/docs/evidence-mcp.schema.json) and [evidence-bundle.schema.json](packages/evidence-mcp/docs/evidence-bundle.schema.json). Three worked reference adapters that pass the standard live in the main package as `chat_audit_mcp.evidence_adapters` (chat / synthetic JSONL / synthetic email CSV).

#### Participating in protocol validation (Stage 4 Gate B)

The protocol is still in public validation: third parties who have **never seen this repository** are invited to implement an `EvidenceAdapter` using only the public documents, then run `run_standard_suite` to test whether the contract stands on its own. See the [independent implementer task package](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) (specifications only, no answers). Required public documents: [portable contract](packages/evidence-mcp/docs/contract.md), [conformance standard](packages/evidence-mcp/docs/conformance.md), [evidence-bundle.schema.json](packages/evidence-mcp/docs/evidence-bundle.schema.json), and the [evidence-mcp README](packages/evidence-mcp/README.md). Any ambiguity in those documents is a finding — please open an issue. `validation/` is not part of either published package.

### Current scope

- The current server process uses one configured file; a Telegram Desktop full export can discover and query several conversations in it. QQ exports still use a single configured local conversation ID.
- There is no platform API, real-time push or background sync yet.
- The Prompt gives the agent clear instructions for using the tools and marking evidence; an MCP server cannot force a model to follow a Prompt.
- **The chat-parsing path** makes no network requests and contains no decryption, client process injection or memory-reading logic. The only opt-in outbound is `trust_gate`: it requires explicit `allow_network=true` (one call only), connects only to allowlisted endpoints, and sends a target identifier only.
- Cached indexes or parse snapshots live in memory only, at most 120 seconds; the plugin never writes parse results to disk. The JSONL/NDJSON cache holds no bodies; CSV, JSON arrays and Telegram JSON still cache full normalized messages.
- An MCP host may send message text returned by a tool to its configured model; that depends on the agent and client settings.
- To independently verify no network egress, run it inside an OS firewall or sandbox.

## Development and tests

CI uses `pytest` as the official test entry point (contract, conformance and determinism tests execute under pytest). `evidence-mcp` is published on PyPI and installed automatically with the main package; for a local checkout:

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q
cd packages/evidence-mcp && python -m pytest tests -q
```

The standard-library `python -m unittest discover tests` entry also works; the two gauges are not directly comparable. Coverage includes trust-gate negative/honesty regressions (contract invariants I1–I11), out-of-band confirmation proof chain, multi-source profiling, parser conformance, ERC judgment and receipts, plus the bilingual anti-deletion assertion, real subprocess stdio handshake and soft-start tests.

Latest results and unedited raw output: [test-record index](docs/test-records/README.md) (as of 2026-12-14: 358 passed main, 102 passed subpackage, 35 passed Stage 4 validation). Stage 4 validation under `validation/` is not part of either published package; install `pytest hypothesis pydantic jsonschema` and run `python -m pytest validation/ -q` to exercise it.

Synthetic fixtures cover QQ CSV/JSON/JSONL, Telegram JSON auto-detection and multi-conversation, ambiguous formats, truncated files, bad rows, duplicate IDs, per-conversation insufficient time coverage, paged continuation and result truncation.

## License

MIT. See [LICENSE](LICENSE).
