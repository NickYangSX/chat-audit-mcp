# chat-audit-mcp

<!-- mcp-name: io.github.NickYangSX/chat-audit-mcp -->

[![chat-audit-mcp](https://img.shields.io/pypi/v/chat-audit-mcp?label=chat-audit-mcp)](https://pypi.org/project/chat-audit-mcp/) [![evidence-mcp](https://img.shields.io/pypi/v/evidence-mcp?label=evidence-mcp)](https://pypi.org/project/evidence-mcp/) [![M8ven Score](https://m8ven.ai/badge/mcp/nickyangsx/chat-audit-mcp)](https://m8ven.ai/mcp/nickyangsx/chat-audit-mcp?s=readme?v=2) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)
[![mcptry](https://mcptry.com/badge/io.github.NickYangSX/chat-audit-mcp)](https://mcptry.com/servers/io.github.NickYangSX/chat-audit-mcp)
[![MCP Toplist](https://mcptoplist.com/badge/io.github.NickYangSX%2Fchat-audit-mcp.svg)](https://mcptoplist.com/server/io.github.NickYangSX%2Fchat-audit-mcp)
[![chat-audit-mcp — listed on Serverdex](https://serverdex.io/brand/badge.svg)](https://serverdex.io/server/io-github-nickyangsx-chat-audit-mcp?utm_source=badge)

<a href="https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp">
  <img width="380" height="200" src="https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp/badge" alt="chat-audit-mcp MCP server" />
</a>

[![Chat Audit MCP server](https://mcprush.com/badge/chat-audit-mcp/card.svg)](https://mcprush.com/to/chat-audit-mcp?ref=badge) <a href="https://serverdex.io/server/io-github-nickyangsx-chat-audit-mcp?utm_source=report-badge"><img src="https://serverdex.io/server/io-github-nickyangsx-chat-audit-mcp/report-badge.svg" alt="chat-audit-mcp — Serverdex Report Card A" height="22"></a>

**本仓库的核心是可独立采用的证据约束协议 `evidence-mcp`；`chat-audit-mcp` 是该协议的第一个参考适配器——本地、只读的聊天审计与检索 MCP 服务器。**

**evidence-mcp 0.1.3** · **chat-audit-mcp 0.5.4** · 维护模式

[English version](#english-version) · [完整配置教程](docs/quickstart.md) · [隐私说明](PRIVACY.md) · [变更记录](CHANGELOG.md)

## 本仓库包含两个包

| 包 | 角色 | 当前版本 |
| --- | --- | --- |
| `evidence-mcp` | **核心**：源中立的证据完整性与断言边界协议库，零运行时依赖，可独立安装 | 0.1.3（PyPI） |
| `chat-audit-mcp` | 参考适配器：读取本地导出的聊天记录，按时间检索并返回来源与完整性状态 | 0.5.4（PyPI） |

`evidence-mcp` 是 `chat-audit-mcp` 的运行时依赖，但不限聊天场景。上面的 Glama 大图、mcprush、Serverdex 与 M8ven 徽章**只评级 `chat-audit-mcp` 这个 MCP 服务器**，不代表对 `evidence-mcp` 库的评级；`evidence-mcp` 的徽章是 PyPI 那一枚。协议阅读路径见[协议导航](PROTOCOL.md)。

## 核心：evidence-mcp（独立于聊天场景）

evidence-mcp 0.1.3 是独立于聊天场景的证据约束协议，分两层：**下层**按「预期应收 vs 实际收到」过五闸门，要求适配器留下别人能复核的痕迹（`basis_refs`、快照 ID、声明范围）；**上层 `erc/`** 回答「凭这份证据，最多有资格断言什么」，以 `EXISTS` / `ABSENT` 不对称义务、`unknown` 不升级为 `verified`、可复核收据把结论边界写死，LLM 不参与最终判定。它适合「错报没有」比「多查一遍」代价更高的场景；无清单的开放检索、要证明来源真实、要授权放行的场景不适用。另定义第三方可实现的 EvidenceAdapter 便携契约与 11 场景一致性标准，三个参考适配器已通过。详见[架构与接口设计说明](docs/ARCHITECTURE.md)与[完整性与实现说明](docs/completeness.md)。配套的 Agent Skill [`evidence-bounded-claims`](skills/evidence-bounded-claims/SKILL.md) 把这套结论纪律打包成可安装的操作手册（纯文档资产，不进入发布包）。

## 5 分钟跑通

下面安装和配置的是参考适配器 `chat-audit-mcp`；若只想采用协议库，直接 `python -m pip install evidence-mcp` 即可。需要 Python 3.11+、支持 MCP stdio 的客户端，以及一份本地聊天导出文件。

### 1. 安装

    python -m pip install chat-audit-mcp

### 2. 配置 MCP 客户端

把下面配置加入客户端的 MCP 设置。将路径和会话信息替换成自己的值：

    {
      "mcpServers": {
        "chat-audit-mcp": {
          "command": "chat-audit-mcp",
          "args": [],
          "env": {
            "CHAT_IMPORT_ROOT": "/absolute/path/to/imports",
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

如果 MCP 客户端找不到 chat-audit-mcp 命令，把 command 改为当前 Python 环境中该可执行文件的绝对路径；Windows、虚拟环境和客户端设置细节见[完整配置教程](docs/quickstart.md)。

### 3. 发起查询

重启 MCP 客户端后，可以直接问：

> 总结 local:qq-group-01 在 2026-11-27 09:00 到 10:00 UTC 的讨论。区分事实和推断，每条结论附消息 ID、时间和发言人；若数据不完整，先说明缺少什么证据。

Windows JSON 反斜杠、各客户端配置位置、覆盖范围填写方法及常见错误，见[完整配置教程](docs/quickstart.md)。

## 支持范围

| 输入 | 当前支持 |
| --- | --- |
| QQ 导出 | CSV、JSON、JSONL / NDJSON |
| Telegram Desktop 导出 | JSON；全量导出可发现并查询多个会话 |

本项目读取你主动准备的本地导出文件。它**不**连接 QQ、微信、钉钉或企业微信官方 API，不读取客户端数据库、进程或内存，不解密数据，也不处理 .bak 文件。

它适合核对原话、整理对话时间线和生成带引用的摘要。它能定位原话、保留引用锚点并报告处理完整性；**不能证明导出文件没有漏项、被改动或来自某个真实账号**。正式判断请回到原始导出和平台记录核验。

## 常见用途

- 核对交易、拼团、物业沟通和售后中的承诺与时间点。
- 整理项目变更、事故复盘或家庭照护沟通的时间线。
- 从家长群通知、技术答疑和会议讨论中提取安排、出处与任务分工。
- 定位骚扰或争议对话中的原话和上下文；工具报告来源线索，但不替代原始记录核验。

## 结果能证明什么

查询结果包含标准化消息及来源信息，例如消息 ID、时间、发言人、来源 ID 和记录序号。缺少原生消息 ID 时，服务用来源 ID 与记录序号生成派生 ID，不用消息正文或正文哈希。

较长结果可能分页返回。续读要带回同一个 query_id 和 next_page_token；只有所有页面都读完，分页这一项才算完成。

重点看三个字段：

| 字段 | 含义 |
| --- | --- |
| fetch_status | 本次读取状态，例如 complete、partial、failed 或 denied |
| is_truncated | 广义不完整信号：complete 为 false、partial 为 true、failed/denied 终态为 false（五闸门未评估）；true 不等于已确认被上限截断 |
| complete_for_requested_scope | 对这次请求的范围，现有证据是否足以支持完整覆盖 |

**EOF 只证明读到了文件尾。source_history_completeness 目前只能是 unknown_export_coverage**：扫描完导出文件无法证明平台导出的历史本身没有缺漏。完整性字段及判定依据见[完整性说明](docs/completeness-article.md)和[数据契约](docs/contract.md)。

### MCP 查询流程

| 工具或能力 | 用途 |
| --- | --- |
| list_allowed_chats | 列出当前配置可查询的会话 |
| get_messages_by_range | 按会话和时间边界取消息；较长结果通过 continuation token 分页 |
| summarize_chat_range | MCP Prompt，指导 Agent 区分事实和推断并引用来源 |
| trust_gate / resolve_decision | 可选的外部工具信任检查与决策流；只有显式授权的调用才可能联网 |
| profile_repository | 可选的仓库画像；只返回有来源依据的事实和推断 |

一次常见查询是先确认会话，再请求时间范围，最后让 Agent 依据返回的消息生成摘要。续读必须保持相同查询边界和 query_id，不能把部分页面当成完整结果。

**两层状态语义**：MCP 的 `isError` 只反映传输/调用层是否成功；可预期的业务失败（如本地数据源不存在时 `discovery.status="failed"`、等待人工审批时 `status="awaiting_human"`）以结构化正常返回表达，`isError` 仍为 `false`，以便 Agent 读取 `warnings` 与 `failure_reasons` 并如实转述。不能把 `isError=false` 当作业务成功，须先读 `discovery.status`、`failure_reasons`、`warnings` 与完整性字段。

## 隐私边界：两条独立路径

| 路径 | 默认行为 | 网络边界 |
| --- | --- | --- |
| 聊天解析与检索 | 默认启用，只读配置的本地导出文件 | 不发起网络请求 |
| 可选信任检查与仓库画像（trust_gate / profile_repository） | 默认关闭 | 本 server 仅有的两条对外路径，均默认拒绝；只有显式调用并设置 allow_network=true 才可能联网，请求只发送受格式约束的目标标识符，并受端点白名单限制 |

聊天解析不联网与信任检查联网是两项独立能力，不共用一个开关。MCP 主机仍会收到工具返回的消息文本，也可能按客户端和模型配置将其发送给模型。详细的数据流、日志和网络元数据说明见[隐私说明](PRIVACY.md)。

## 项目状态

- 当前版本为 chat-audit-mcp 0.5.4；通用完整性协议包 evidence-mcp 0.1.3 已发布。
- 项目由个人维护，处于维护模式：以关键 bug 修复和协议升级为主，不承诺新功能、响应时间或 SLA。
- 协议已于 2026-12-29 通过 Stage 4 Gate B 公开验证：一位未接触本仓库的外部实现者仅凭公开文档实现合规适配器（PASS 32/32 + 5/5）；通道继续开放，欢迎更多独立实现者。[运行记录](validation/gate-b/RUNS.md) · [参与任务](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md)。
- **计划中（尚未开始）**：`IntegrityAssessment.deficiencies` 目前是可选字段。计划在后续版本中通过**新增 wire URN**（`urn:evidence-mcp:integrity:0.2.0`）把它升为必需，同时保持 `urn:evidence-mcp:integrity:0.1.0` 下的历史载荷继续有效、**不追溯作废**。协议冻结期内不做此变更；届时会另发通知。

### 协议层价值

见上文「核心：evidence-mcp」一节。

## 进阶文档

- [安装、配置和排错](docs/quickstart.md)
- [隐私说明](PRIVACY.md)
- [完整性模型说明](docs/completeness-article.md) · [实现与性能细节](docs/completeness.md) · [MCP 数据契约](docs/contract.md)
- [evidence-mcp 包与完整性协议](packages/evidence-mcp/README.md) · [协议规范](packages/evidence-mcp/docs/SPEC.md) · [适配器契约](packages/evidence-mcp/docs/contract.md)
- [信任闸门概览](docs/trust-gate.md) · [信任闸门完整契约](docs/trust-gate-contract.md)
- [CLI 报告](docs/cli.md)
- [适配器开发规范](docs/adapter-spec.md)
- [开发与测试](docs/development.md) · [测试记录索引](docs/test-records/README.md)
- [协议导航](PROTOCOL.md) · [验证材料索引](validation/README.md)
- [Glama 目录条目](https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp)

## 致谢

- **[Ken (@ftlprogramming)](https://github.com/ftlprogramming)** — 对 Gate B 文档的非技术可读性反馈（经本人同意列出；not a technical endorsement，可应要求移除）。
- **[@286197767](https://github.com/286197767)** — 首位完成 Gate B 的外部独立实现者：仅凭公开文档实现合规适配器（PASS 32/32 + 5/5），并提交 9 条文档歧义记录（RT-2-1…RT-2-9）。贡献内容已公开于其 [Gist](https://gist.github.com/286197767/e0b5ccfd420fca15685e4fb808e5ac23) 与 [issue #14](https://github.com/NickYangSX/chat-audit-mcp/issues/14)；not a technical endorsement，可应要求移除。
- **王静（[@wj136](https://github.com/wj136)）** — 参与 Gate B 前半部分的概念可读性调查并反馈（经本人同意列出；不构成技术背书，可应要求移除）。

## License

MIT，见 [LICENSE](LICENSE)。

---

## English version

[![chat-audit-mcp](https://img.shields.io/pypi/v/chat-audit-mcp?label=chat-audit-mcp)](https://pypi.org/project/chat-audit-mcp/) [![evidence-mcp](https://img.shields.io/pypi/v/evidence-mcp?label=evidence-mcp)](https://pypi.org/project/evidence-mcp/) [![M8ven Score](https://m8ven.ai/badge/mcp/nickyangsx/chat-audit-mcp)](https://m8ven.ai/mcp/nickyangsx/chat-audit-mcp?s=readme?v=2) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)

<a href="https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp">
  <img width="380" height="200" src="https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp/badge" alt="chat-audit-mcp MCP server" />
</a>

[![Chat Audit MCP server](https://mcprush.com/badge/chat-audit-mcp/card.svg)](https://mcprush.com/to/chat-audit-mcp?ref=badge) <a href="https://serverdex.io/server/io-github-nickyangsx-chat-audit-mcp?utm_source=report-badge"><img src="https://serverdex.io/server/io-github-nickyangsx-chat-audit-mcp/report-badge.svg" alt="chat-audit-mcp — Serverdex Report Card A" height="22"></a>

**The core of this repository is `evidence-mcp`, a standalone evidence-bounded claims protocol. `chat-audit-mcp` is its first reference adapter — a local, read-only MCP server for chat audit and time-range retrieval.**

**evidence-mcp 0.1.3** · **chat-audit-mcp 0.5.4** · Maintenance mode

[中文](#chat-audit-mcp) · [Full setup guide](docs/quickstart.en.md) · [Privacy](PRIVACY.md) · [Changelog](CHANGELOG.md)

### What this repository contains

| Package | Role | Version |
| --- | --- | --- |
| `evidence-mcp` | **Core**: source-neutral evidence-integrity and claim-boundary library, zero runtime dependencies, independently installable | 0.1.3 (PyPI) |
| `chat-audit-mcp` | Reference adapter: reads local chat exports and returns messages with provenance and completeness status | 0.5.4 (PyPI) |

`evidence-mcp` is a runtime dependency of `chat-audit-mcp`, but it is not limited to chat. The Glama, mcprush, Serverdex, and M8ven badges at the top of this README **grade the `chat-audit-mcp` MCP server only**, not the `evidence-mcp` library; the library's badge is the PyPI `evidence-mcp` one. See [protocol navigation](PROTOCOL.md) for the reading path.

### Core: evidence-mcp (independent of chat)

evidence-mcp 0.1.3 is a chat-independent, evidence-bounded protocol in two layers: the **lower layer** checks "expected vs received" across five gates and requires checkable trace references (`basis_refs`, snapshot IDs, declared ranges); the **upper `erc/` layer** answers "what is the strongest claim this evidence permits?" with asymmetric `EXISTS` / `ABSENT` obligations, `unknown` never upgraded to `verified`, and replayable receipts, with no LLM in the final verdict. It fits cases where a false "absent" costs more than an extra lookup; it is not for unmanifested open retrieval, source-authenticity proofs, or authorization tokens. It also defines a portable EvidenceAdapter contract and an 11-scenario conformance standard for third-party implementations; three reference adapters pass the standard. See [architecture and interface rationale](docs/ARCHITECTURE.md) and [completeness and implementation notes](docs/completeness.en.md). The companion Agent Skill [`evidence-bounded-claims`](skills/evidence-bounded-claims/SKILL.md) packages this claim-discipline as an installable handbook (documentation asset only; not included in the wheel).

### Get running in 5 minutes

The steps below install and configure the reference adapter `chat-audit-mcp`; to adopt the protocol library alone, run `python -m pip install evidence-mcp`. You need Python 3.11+, an MCP client that supports stdio, and a local chat export.

#### 1. Install

    python -m pip install chat-audit-mcp

#### 2. Configure your MCP client

Add this configuration to your client's MCP settings. Replace the paths and conversation details with your own:

    {
      "mcpServers": {
        "chat-audit-mcp": {
          "command": "chat-audit-mcp",
          "args": [],
          "env": {
            "CHAT_IMPORT_ROOT": "/absolute/path/to/imports",
            "CHAT_FILE_NAME": "qq-group.csv",
            "CHAT_PARSER": "auto",
            "CHAT_SOURCE_ID": "qq-export-2026-11",
            "CHAT_PLATFORM": "qq-export",
            "CHAT_ID": "local:qq-group-01",
            "CHAT_NAME": "Project discussion",
            "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai",
            "SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
            "SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
          }
        }
      }
    }

If your MCP client cannot find the chat-audit-mcp command, set command to the executable's absolute path in the Python environment you installed into. See the [full setup guide](docs/quickstart.en.md) for Windows, virtual environments, and client settings.

#### 3. Ask a question

Restart your MCP client and try:

> Summarize the discussion in local:qq-group-01 from 2026-11-27 09:00 to 10:00 UTC. Separate facts from inferences and cite the message ID, time, and speaker for each conclusion. If the data is incomplete, explain what evidence is missing first.

For Windows JSON escaping, client-specific setup locations, coverage declarations, and troubleshooting, see the [full setup guide](docs/quickstart.en.md).

### Supported scope

| Input | Supported |
| --- | --- |
| QQ exports | CSV, JSON, JSONL / NDJSON |
| Telegram Desktop exports | JSON; full exports can discover and query multiple conversations |

This project reads local export files that you provide. It does **not** connect to official QQ, WeChat, DingTalk, or WeCom APIs; read client databases, processes, or memory; decrypt data; or process .bak files.

Use it to check original wording, build a conversation timeline, and create cited summaries. It can locate original messages, preserve citation anchors, and report processing completeness. **It cannot prove that an export has no omissions, was not altered, or came from a particular real account.** Verify important conclusions against the original export and platform records.

### Common uses

- Check promises and timestamps in purchase, group-buying, property, and after-sales conversations.
- Organize timelines for project changes, incident reviews, or family-care discussions.
- Extract schedules, sources, and action items from school notices, technical chats, and meeting discussions.
- Locate original wording and context in harassment or dispute conversations; the tool reports provenance clues but does not replace verification against original records.

### What the results can establish

A result includes normalized messages and provenance such as message ID, time, speaker, source ID, and record ordinal. If a native message ID is missing, the server derives one from the source ID and record ordinal; it does not use the message body or a body hash.

Long results may be paginated. Continue with the same query_id and next_page_token; pagination is complete only after every page has been read.

Check these three fields:

| Field | Meaning |
| --- | --- |
| fetch_status | Read status, such as complete, partial, failed, or denied |
| is_truncated | Broad incompleteness signal: `false` for `complete`, `true` for `partial`, `false` for terminal `failed`/`denied` (five gates not evaluated); `true` does not confirm cap truncation |
| complete_for_requested_scope | Whether available evidence supports full coverage of this request's scope |

**EOF proves only that the file scan reached the end. source_history_completeness is currently unknown_export_coverage**: scanning an export cannot prove that the platform export itself contains complete history. See the [completeness model](docs/completeness.en.md) and [data contract](docs/contract.md) for the full rules.

#### MCP query flow

| Tool or capability | Purpose |
| --- | --- |
| list_allowed_chats | List the conversations available in the current configuration |
| get_messages_by_range | Retrieve messages by conversation and time bounds; longer results use continuation tokens |
| summarize_chat_range | MCP Prompt that guides the agent to separate facts from inferences and cite sources |
| trust_gate / resolve_decision | Optional external tool-trust check and decision flow; only explicitly authorized calls may use the network |
| profile_repository | Optional repository profile; returns facts and inferences with source references |

A common query confirms the conversation, requests a time range, then asks the agent to summarize the returned messages. Continuation must keep the same query bounds and query_id; partial pages are not a complete result.

**Two layers of status**: MCP `isError` reflects only the transport/call layer. Expected business failures (for example `discovery.status="failed"` when the local source file is missing, or `status="awaiting_human"` while waiting for approval) are returned as structured normal results with `isError=false`, so the agent can read `warnings` and `failure_reasons` and report them faithfully. Do not treat `isError=false` as business success; inspect `discovery.status`, `failure_reasons`, `warnings`, and completeness fields first.

### Privacy boundary: two independent paths

| Path | Default behavior | Network boundary |
| --- | --- | --- |
| Chat parsing and retrieval | Enabled by default; reads configured local exports | Makes no network requests |
| Optional trust checks and repository profiling (`trust_gate` / `profile_repository`) | Disabled by default | The server's only two outbound paths, both default-deny; network access is possible only when explicitly called with `allow_network=true`, sends format-constrained target identifiers only, and is subject to an endpoint allowlist |

Offline chat parsing and networked trust checks are separate capabilities with independent switches. The MCP host still receives message text returned by the tool, and it may send that text to a model depending on client and model settings. See the [privacy policy](PRIVACY.md) for data flows, logs, and network metadata.

### Project status

- Current versions: chat-audit-mcp 0.5.4; the general completeness protocol package evidence-mcp 0.1.3 is published.
- This is a solo-maintained project in maintenance mode: critical bug fixes and protocol updates are the focus; there is no feature, response-time, or SLA commitment.
- The protocol passed public Stage 4 Gate B validation on 2026-12-29: an external implementer who had never seen this repository built a conformant adapter from the public documents alone (PASS 32/32 + 5/5). The channel stays open for additional implementers. See the [run ledger](validation/gate-b/RUNS.md) and the [participation task](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md).
- **Planned (not started)**: `IntegrityAssessment.deficiencies` is currently an optional field. The plan is to make it required in a later version under a **new wire URN** (`urn:evidence-mcp:integrity:0.2.0`), while payloads under `urn:evidence-mcp:integrity:0.1.0` stay valid and are **not retroactively invalidated**. No such change during the protocol freeze; a separate notice will follow.

#### Protocol-level value

See "Core: evidence-mcp (independent of chat)" above.

### Further documentation

- [Setup and troubleshooting](docs/quickstart.en.md)
- [Privacy policy](PRIVACY.md)
- [Completeness and implementation notes](docs/completeness.en.md) · [MCP data contract](docs/contract.md)
- [evidence-mcp package and protocol](packages/evidence-mcp/README.md) · [Protocol specification](packages/evidence-mcp/docs/SPEC.md) · [Adapter contract](packages/evidence-mcp/docs/contract.md)
- [Trust gate overview](docs/trust-gate.en.md) · [Full trust gate contract](docs/trust-gate-contract.md)
- [CLI report](docs/cli.en.md)
- [Adapter development specification](docs/adapter-spec.md)
- [Development and tests](docs/development.en.md) · [Test record index](docs/test-records/README.md)
- [Protocol navigation](PROTOCOL.md) · [Validation index](validation/README.md)
- [Glama listing](https://glama.ai/mcp/servers/NickYangSX/chat-audit-mcp)

### Acknowledgements

- **[Ken (@ftlprogramming)](https://github.com/ftlprogramming)** — Non-technical readability feedback on the Gate B documentation (listed with permission; not a technical endorsement, can be removed upon request).
- **[@286197767](https://github.com/286197767)** — First external independent implementer to complete Gate B: built a conformant adapter from the public documents alone (PASS 32/32 + 5/5) and reported 9 documentation ambiguities (RT-2-1…RT-2-9). The contribution is public in their [gist](https://gist.github.com/286197767/e0b5ccfd420fca15685e4fb808e5ac23) and [issue #14](https://github.com/NickYangSX/chat-audit-mcp/issues/14); not a technical endorsement, can be removed upon request.
- **Wang Jing ([@wj136](https://github.com/wj136))** — Participated in the concept-readability survey for the first half of Gate B (listed with permission; participation only, not a technical endorsement, can be removed upon request).

### License

MIT. See [LICENSE](LICENSE).
