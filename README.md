# chat-audit-mcp

**面向通用 Agent 的本地聊天导出检索 MCP。**它读取用户已经导出的 QQ CSV、JSON 或 JSONL 文件，按时间范围返回标准化消息，并用明确的完整性状态说明哪些内容可见、哪些范围无法证明。

> **当前状态：实验性脚手架。**没有 QQ、微信、钉钉或企业微信官方 API 接入。插件只解析用户选择的本地导出文件；不解密、不读取客户端数据库或内存，也不处理 `.bak` 文件。

[English summary](#english-summary) · [MIT License](LICENSE)

## 能做什么

- 通过 MCP stdio 向通用 Agent 提供 `list_allowed_chats` 和 `get_messages_by_range`。
- 使用 `summarize_chat_range` Prompt 指导 Agent 按证据总结，并将结论标为事实或推断。
- 为每条消息保留来源信息；无原生消息 ID 时用来源 ID 和记录序号生成派生 ID，不使用消息正文或正文哈希。
- 明确报告扫描是否结束、请求时间范围是否有覆盖证明、是否还有分页，以及是否触及结果上限。
- 将通用完整性判定作为独立的 `evidence-mcp` Python 发行包提供。

完整工具契约见 [docs/contract.md](docs/contract.md)，Agent Prompt 见 [prompts/summarize_chat_range.md](prompts/summarize_chat_range.md)。

## 5 分钟开始

### 1. 准备导出文件

使用你信任的外部工具导出所需群聊记录，再将导出文件放到本机目录，例如：

```text
chat-audit-mcp/
└── imports/
    └── qq-group.csv
```

仓库不会附带真实聊天数据；`imports/` 下的文件已加入 Git 忽略规则。

### 2. 安装插件

需要 Python 3.11 或更新版本：

```bash
python -m venv .venv
```

在 macOS/Linux 上：

```bash
.venv/bin/python -m pip install -e .
```

在 Windows PowerShell 上：

```powershell
./.venv/Scripts/python.exe -m pip install -e .
```

Windows 上使用 `Asia/Shanghai` 等 IANA 时区时，项目会安装 `tzdata` 依赖。

### 3. 选择文件格式并配置 MCP 客户端

CSV 使用 `qq_csv`；JSON、JSONL 和 NDJSON 使用 `qq_json`。JSONL/NDJSON 会根据文件扩展名逐行读取。设置以下环境变量：

| 变量 | 示例 | 说明 |
| --- | --- | --- |
| `CHAT_IMPORT_ROOT` | `/absolute/path/to/imports` | 导出文件所在目录 |
| `CHAT_FILE_NAME` | `qq-group.csv` | 相对于导入目录的文件名 |
| `CHAT_PARSER` | `qq_csv` | `mock_csv`、`qq_csv` 或 `qq_json` |
| `CHAT_SOURCE_ID` | `qq-export-2026-11` | 这个导入快照的稳定标识；更换文件时建议换新值 |
| `CHAT_PLATFORM` | `qq-export` | 来源标签，不代表官方 API 接入 |
| `CHAT_ID` | `local:qq-group-01` | 这个导出会话的本地标识 |
| `CHAT_NAME` | `项目讨论群` | Agent 展示用名称 |
| `CHAT_SOURCE_TIMEZONE` | `Asia/Shanghai` | 无时区时间文本所使用的时区 |

将下列配置加入支持 MCP stdio 的客户端。把命令、目录和会话信息替换成你自己的路径：

```json
{
  "mcpServers": {
    "chat-audit-mcp": {
      "command": "/absolute/path/to/chat-audit-mcp/.venv/bin/chat-audit-mcp",
      "args": [],
      "env": {
        "CHAT_IMPORT_ROOT": "/absolute/path/to/chat-audit-mcp/imports",
        "CHAT_FILE_NAME": "qq-group.csv",
        "CHAT_PARSER": "qq_csv",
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

Windows 上将 `command` 改为虚拟环境中的 `Scripts/chat-audit-mcp.exe` 完整路径。MCP 客户端会启动这个命令并通过 stdio 通信；如果你在终端里手动启动，进程会等待 MCP 客户端连接。

### 4. 让 Agent 查询和总结

连接成功后，可以向 Agent 提出类似请求：

> 请总结 `local:qq-group-01` 在 2026-11-27 09:00 到 10:00 UTC 的讨论。区分事实和推断，每条结论附消息 ID、时间和发言人；如果数据不完整，请先在摘要顶部警告。

Agent 可以先调用 `list_allowed_chats` 确认会话，再调用 `get_messages_by_range` 查询。若返回 `next_page_token`，续读时必须沿用同一个 `query_id` 和查询边界。支持 MCP Prompt 的客户端也可以使用 `summarize_chat_range` 获取完整的摘要指引。

### 5. 已知导出覆盖范围时填写它

`SOURCE_COVERAGE_START` 和 `SOURCE_COVERAGE_END` 应描述导出文件实际覆盖的时间范围，并使用带时区的 RFC 3339 时间。查询边界采用半开区间 `[start_time, end_time)`：包含起点，不包含终点。

例如，请求 09:00–10:00 UTC 时，文件覆盖范围可以填写更大的已知区间，如 00:00–24:00 UTC。没有可靠的导出覆盖说明时不要猜测；工具会将完整性标为未能证明。

## 支持的导出格式

| 选择 | 支持格式 | 说明 |
| --- | --- | --- |
| `qq_csv` | CSV | 支持 `时间,发送人,内容` 简表头及包含 `timestamp`、`sender`、`msg_id`、`text`、`attachments` 的导出表头 |
| `qq_json` | JSON | 支持消息数组、含 `messages` / `records` / `items` / `data` 列表的对象，以及单条消息对象 |
| `qq_json` | JSONL / NDJSON | 每行一条消息对象；格式错误的行会跳过并计入解析错误 |
| `mock_csv` | CSV | 项目原有的简单示例格式 |

QQ 字段映射参考公开的 [qq-bak-chat-history-export README](https://github.com/zywstudy123/qq-bak-chat-history-export) 和[导出脚本](https://github.com/zywstudy123/qq-bak-chat-history-export/blob/main/skills/qq-bak-chat-history-export/scripts/export_ntqq_chat.py)。本项目只读取导出结果，不会运行该工具。

## 如何理解完整性状态

完整结果要求以下条件同时成立：文件扫描到 EOF、没有解析错误、声明和观测到的时间边界都覆盖请求范围、所有结果分页已取完，并且没有触及 `max_messages` 上限。

- `fetch_status` 表示读取操作状态；`is_truncated` 表示返回结果是否已知或可能缺少请求范围内的记录。
- `complete_for_requested_scope` 只有在所有完整性门槛通过时才为 `true`。
- `completeness_category` 给出稳定的通用原因分类；`completeness_basis` 给出本地文件适配器的具体原因，例如 `file_time_coverage_partial`。
- 文件读到 EOF **不代表**文件覆盖了请求的整个时间窗。若已知覆盖范围或文件内观测到的首末消息时间不足以覆盖请求，工具会返回 `partial`。
- 即使导出文件覆盖了请求范围，也无法由此证明平台导出的历史记录没有缺失；`source_history_completeness` 会保持 `unknown_export_coverage`。
- Agent Prompt 指导模型在不完整时先给出警告，并要求结论附消息证据；Prompt 是指导内容，MCP 服务端不会强制模型遵循。

通用五门槛实现可单独安装和复用：

```bash
python -m pip install ./packages/evidence-mcp
```

这个包不依赖 MCP 或第三方库；邮件、会议记录、发票、日志等其他 MCP 适配器也可以将其作为完整性判定模块。独立协议说明和 JSON Schema 位于 [docs/evidence-mcp-protocol.md](docs/evidence-mcp-protocol.md) 与 [docs/evidence-mcp.schema.json](docs/evidence-mcp.schema.json)。发布到 PyPI 前需先确认包名可用。

## 隐私与安全边界

- 插件读取配置的本地文件，不接受工具参数传入任意路径。
- 插件代码路径不发起网络请求，也不包含解密、客户端进程注入或内存读取逻辑。
- 文件正文只在进程内存中暂存，供分页续读使用，最长约 120 秒；审计日志只记录元数据，不记录聊天正文或绝对文件路径。
- 导出附件中的本地文件路径不会返回给 Agent。
- 这是代码路径的隐私声明。若要独立验证无网络出口，可在系统防火墙或沙箱中运行。
- MCP 主机可能将工具返回的消息文本发送给其配置的模型；这由 Agent 和客户端的设置决定。

## 开发与测试

运行标准库测试，无需安装 pytest：

```bash
python -m unittest discover tests
```

测试夹具全部是虚构消息，覆盖 CSV/JSON/JSONL 解析、坏行、重复 ID、时间覆盖不足、分页续读和结果截断。

## English summary

A local-only MCP server for reading user-exported QQ CSV, JSON, and JSONL files. It exposes range-based message retrieval with explicit completeness metadata and evidence-oriented Agent guidance. It does not connect to platform APIs, decrypt client data, or make runtime network requests. See the Chinese quick start above for setup.

## License

MIT. See [LICENSE](LICENSE).
