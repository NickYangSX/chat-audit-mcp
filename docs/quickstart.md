# 快速配置

本页从安装到第一次成功查询，包含完整路径、环境变量、覆盖范围设置和常见错误。项目支持 Python 3.11+，MCP 服务通过 stdio 运行。

## 1. 准备导出文件

用你信任的工具导出聊天记录，再放到本机目录。例如：

    chat-audit-mcp/
    └── imports/
        └── qq-group.csv

仓库不附带真实聊天数据。仓库里的 imports/ 已加入 Git 忽略规则，适合存放本地导出，但仍请按自己的备份与访问策略保护这些文件。

支持 QQ CSV、JSON、JSONL / NDJSON 和 Telegram Desktop JSON。默认 CHAT_PARSER=auto；若 JSON 结构无法唯一识别，服务返回 FORMAT_AMBIGUOUS，应明确指定解析器。Telegram 全量导出可在后续通过 list_allowed_chats 发现多个会话。

## 2. 安装

推荐在项目或专用环境中创建虚拟环境：

    python -m venv .venv

macOS / Linux：

    .venv/bin/python -m pip install chat-audit-mcp

Windows PowerShell：

    ./.venv/Scripts/python.exe -m pip install chat-audit-mcp

这会安装 chat-audit-mcp 和 evidence-mcp，并提供 chat-audit-mcp、chat-audit-report、chat-audit-trust、chat-audit-keygen 与 chat-audit-confirm 命令。Windows 使用 Asia/Shanghai 等 IANA 时区时会安装 tzdata。

如果你从源码仓库开发，先安装本地 evidence-mcp 子包，再安装主包：

macOS / Linux：

    .venv/bin/python -m pip install -e ./packages/evidence-mcp
    .venv/bin/python -m pip install -e .

Windows PowerShell：

    ./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
    ./.venv/Scripts/python.exe -m pip install -e .

## 3. 确认两个绝对路径

MCP 客户端通常不会使用你终端的当前目录。配置里用绝对路径：

- 服务端命令：macOS / Linux 为 项目目录/.venv/bin/chat-audit-mcp；Windows 为 项目目录\.venv\Scripts\chat-audit-mcp.exe。
- 导入目录：例如 项目目录/imports。

如果安装到系统环境而非虚拟环境，先确认 chat-audit-mcp 可执行命令在 MCP 客户端的 PATH 中。无法解析命令时，填入可执行文件完整路径。

macOS / Linux 可用 ls -l 检查命令路径；Windows PowerShell 可运行：

    Test-Path '<项目目录>\.venv\Scripts\chat-audit-mcp.exe'

## 4. 配置 MCP 客户端

把配置加入支持 MCP stdio 的客户端。客户端的配置文件位置因产品而异；Claude Desktop 常见位置是 macOS 的 ~/Library/Application Support/Claude/claude_desktop_config.json 或 Windows 的 %APPDATA%\Claude\claude_desktop_config.json。Cursor、Cline 等客户端请使用其 MCP 设置页或配置文件。

    {
      "mcpServers": {
        "chat-audit-mcp": {
          "command": "<服务端命令绝对路径>",
          "args": [],
          "env": {
            "CHAT_IMPORT_ROOT": "<导出文件目录绝对路径>",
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

Windows JSON 路径中的反斜杠写成双反斜杠，例如 C:\\Users\\me\\chat-audit-mcp\\.venv\\Scripts\\chat-audit-mcp.exe。

### 环境变量

| 变量 | 用途 |
| --- | --- |
| CHAT_IMPORT_ROOT | 导出文件所在目录 |
| CHAT_FILE_NAME | 相对于导入目录的文件名 |
| CHAT_PARSER | auto、mock_csv、qq_csv、qq_json 或 telegram_json |
| CHAT_SOURCE_ID | 导入快照的稳定标识；更换文件时建议换新值 |
| CHAT_PLATFORM | 来源标签，不表示官方 API 接入 |
| CHAT_ID | 本地会话标识；Telegram 全量导出可先省略 |
| CHAT_NAME | 给 Agent 展示的会话名称；Telegram 全量导出可先省略 |
| CHAT_SOURCE_TIMEZONE | 无时区时间文本的解释时区；Unix 时间戳会按 UTC 换算 |
| SOURCE_COVERAGE_START / SOURCE_COVERAGE_END | 导出文件实际覆盖的时间范围，RFC 3339 且包含时区 |
| CHAT_MAX_SOURCE_FILE_BYTES | 整份 JSON 导出的字节数上限，默认 128 MiB；QQ JSONL / NDJSON 不受此项限制 |

文件大小限制是输入护栏，不保证阈值以内的文件在所有机器上都能解析；提高上限前请确认可用内存。

## 5. 重启并验证连接

完全退出再重启 MCP 客户端，让它重新加载配置。先问：

> 请列出当前可用的聊天会话。

正常情况下 Agent 会调用 list_allowed_chats，并返回你配置的会话 ID。

Telegram Desktop 全量导出无需预先配置 CHAT_ID 与 CHAT_NAME。先用 list_allowed_chats 查看会话，再用返回的 telegram:<type>:<id> 标识查询。导出没有原生会话 ID 时，解析器会用会话名称和文件内序号形成标识。

## 6. 查询并检查完整性

例如：

> 总结 local:qq-group-01 在 2026-11-27 09:00 到 10:00 UTC 的讨论。区分事实和推断，每条结论附消息 ID、时间和发言人；若数据不完整，先说明缺少什么证据。

查询边界采用半开区间 [start_time, end_time)：包含起点，不包含终点。SOURCE_COVERAGE_START 与 SOURCE_COVERAGE_END 应填写导出文件实际覆盖的时间，而不是想查询的时间。没有可靠范围时不要猜测，服务会将完整性标为未能证明。

遇到 next_page_token 时，续读必须沿用同一个 query_id 与查询边界。支持 MCP Prompt 的客户端也可使用 summarize_chat_range 获取摘要指引。

## 常见问题

- FORMAT_AMBIGUOUS：把 CHAT_PARSER 从 auto 改为实际格式，如 qq_csv、qq_json 或 telegram_json。
- SOURCE_UNCONFIGURED 或 discovery.status 为 unconfigured：检查 CHAT_IMPORT_ROOT 与 CHAT_FILE_NAME 是否成对配置，以及文件名、目录和时区是否正确。修改后重启客户端。
- 命令找不到：使用虚拟环境中的可执行文件完整路径；Windows 路径要在 JSON 中双写反斜杠。
- 首次查询有完整性警告：检查导出覆盖范围声明与文件内观测到的首末时间。没有可靠声明时，保留警告，不要填猜测值。

聊天解析和查询默认不发网络请求。可选信任检查是独立路径，只有显式授权时才可能联网；见[隐私说明](../PRIVACY.md)和[信任闸门](trust-gate.md)。
