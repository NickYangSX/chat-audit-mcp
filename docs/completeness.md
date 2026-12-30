# 完整性与实现说明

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
- `is_truncated`：广义的不完整信号，取值与 `fetch_status` 严格对应：

  | `fetch_status` | `is_truncated` | `complete_for_requested_scope` | 含义 |
  | --- | --- | --- | --- |
  | `complete` | `false` | `true` | 五闸门全部通过 |
  | `partial` | `true` | `false` | 至少一项闸门未通过，存在已知或可能缺失的记录 |
  | `failed` / `denied` | `false` | `false` | 终态短路：没有产出可用结果，五闸门未评估 |

  `is_truncated = true` 不表示已确认某条消息被结果上限删除；覆盖范围未证明或存在解析错误同样会进入 `partial`。
- `complete_for_requested_scope`：当前响应是否有足够证据覆盖请求范围。
- `completeness_category`：来源无关的完整性主因分类。
- `completeness_basis`：本地文件适配器的具体原因，例如 `file_time_coverage_partial`。
- `deficiencies`（可选，additive）：按固定门序列出全部未满足的门；终态路径只列终态失败本身（`failed` / `denied`），因为五闸门未评估。读取时应以它为准了解并发缺口，`completeness_category` 只是兼容用的单一主因摘要。
- `source_history_completeness`：保持为 `unknown_export_coverage`。文件级检查不能证明平台导出的历史记录没有缺失。

### 大型 JSONL / NDJSON 文件

QQ JSONL/NDJSON 使用逐行解析和纯 Python 内存字节偏移索引。构建索引时只保留
会话、时间、记录序号、消息 ID 和文件偏移，不缓存消息正文，也不创建索引文件；
查询分页时只重新读取所选消息行。CSV、JSON 数组和 Telegram JSON 当前仍走完整
解析快照路径。为检测文件变更并安全复用索引，每次工具调用仍会顺序计算一次整份
文件的 SHA-256，因此缓存命中可省去重新解析，但不会省去这次 O(文件大小) 的校验读取。

`source_scan.cache_mode`、`records_scanned_this_call`、
`indexed_records_read_this_call` 和 `file_hash_passes_this_call` 会显示本次调用采用的
路径与读取量。更完整的适配器要求见 [`adapter-spec.md`](adapter-spec.md)。
注意：首次 `records_scanned_this_call` 是建索引时的全文件扫描行数，不是当前查询页返回数；
页回读量由 `indexed_records_read_this_call` 表示。
观测到首末时间只能作为必要边界检查，不能证明两者之间没有缺行。EOF 说明文件扫描结束，不说明请求时间窗已被覆盖。详细枚举和返回结构见 [contract.md](contract.md) 与 [tool-schemas.json](tool-schemas.json)。

合成基准（100,000 行 / 13.7 MB JSONL，Windows，Python 3.15）：

| 指标 | 结果 |
| --- | ---: |
| 构建索引 + 首个 25 条页 | 4.16 s |
| 缓存命中（换时间窗，含全文件 SHA-256） | 0.0126 s |
| 每页重读的源记录 | 25 条（而非全量） |
| 索引是否含消息正文列 | 否 |

基准命令见 `benchmarks/benchmark_jsonl_index.py`；完整记录见 [test-records/adapter-and-jsonl-index.md](test-records/adapter-and-jsonl-index.md)。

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

新增解析器需声明支持的扩展名和能力，遵循统一消息与扫描报告契约，并通过无第三方依赖的一致性校验。详见[适配器规范](adapter-spec.md)和 `tests/test_parser_conformance.py`。

### 游标、缓存与审计

分页游标绑定来源指纹、解析器 ID/版本、会话、时间边界、页大小和结果上限；游标签名用于发现被修改的续读参数。标准化来源缓存最多保留 120 秒：JSONL/NDJSON 仅缓存纯 Python 内存元数据索引，其他格式缓存完整解析快照。JSONL 时间筛选通过内存字节偏移索引（二分查找）定位，返回时按偏移重读当前页；其他格式使用会话 UTC 时间索引定位。每次调用仍会重新计算本地文件哈希以检测文件变化，因此缓存命中仍有 O(文件大小) 的哈希读取成本。插件不将正文写入磁盘。

审计日志输出到 stderr，记录查询边界、结果数量、状态和处理模式，不记录聊天正文或绝对源文件路径。哈希仅在本机用于文件变化检测，不会写入日志或返回给 Agent。

### 通用完整性库

`evidence-mcp` 已独立发布到 PyPI（0.1.2），把完整性判定提取为零运行时依赖的 Python 包：

```bash
python -m pip install evidence-mcp
```

它包含三层能力，聊天、邮件、会议记录、发票、日志等 MCP 适配器均可复用：

- **五闸门完整性判定**：`assess_completeness()` 对来源耗尽、记录错误、范围覆盖、结果分页与结果上限做保守判定；未知一律视为未证明。
- **ERC P0 判断引擎**（`evidence_mcp.erc`）：`EXISTS` / `ABSENT` 不对称、unknown 永不被升级为 verified、三摘要收据（输入 / 执行指纹 / 收据）以及 `verify_receipt()` 与 `replay_judgment()` 分离。
- **便携适配器契约与一致性标准**：`EvidenceRequest` / `EvidenceBundle` / `EvidenceAdapter` 协议，加上 `evidence_mcp.conformance`（11 场景矩阵、三态不变式与适配器校验），可由第三方在不依赖 `chat-audit-mcp` 的前提下实现。

协议与文档见 [SPEC.md](../packages/evidence-mcp/docs/SPEC.md)、[便携契约](../packages/evidence-mcp/docs/contract.md)、[一致性标准](../packages/evidence-mcp/docs/conformance.md)、[接口说明](../packages/evidence-mcp/docs/evidence-mcp-protocol.md)；JSON Schema 见 [evidence-mcp.schema.json](../packages/evidence-mcp/docs/evidence-mcp.schema.json) 与 [evidence-bundle.schema.json](../packages/evidence-mcp/docs/evidence-bundle.schema.json)。已通过一致性标准的三个参考适配器位于主包 `chat_audit_mcp.evidence_adapters`（聊天导出 / 合成 JSONL / 合成邮件 CSV）。

#### 参与协议验证（Stage 4 Gate B）

协议目前仍在公开验证期：邀请**从未看过本仓库**的第三方，仅凭公开文档实现一个 `EvidenceAdapter`，再用 `run_standard_suite` 检验契约是否自洽。任务说明与验收清单见[独立实现者任务包](../validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md)（只给规格、不给答案）；所需公开文档为[便携契约](../packages/evidence-mcp/docs/contract.md)、[一致性标准](../packages/evidence-mcp/docs/conformance.md)、[evidence-bundle.schema.json](../packages/evidence-mcp/docs/evidence-bundle.schema.json) 与 [evidence-mcp README](../packages/evidence-mcp/README.md)。文档中的任何歧义都是有效发现，欢迎据此提出 issue。`../validation/` 不属于任何发布包。

### 当前范围

- 当前服务进程使用一个配置文件；Telegram Desktop 全量导出可以发现并查询其中多个会话。QQ 导出仍按配置的单个本地会话 ID 处理。
- 当前没有平台 API、实时消息推送或后台同步功能。
- Prompt 提供 Agent 使用工具和标注证据的明确指引；MCP 服务端不能强制模型遵循 Prompt。
- **聊天解析路径**不发起网络请求，也不包含解密、客户端进程注入或内存读取逻辑。唯一可选出站是 `trust_gate`：需显式 `allow_network=true`（仅本次调用），只连白名单端点，只发目标标识符。
- 缓存索引或解析快照只在内存中暂存，最多 120 秒；插件不把解析结果写入磁盘。JSONL/NDJSON 缓存不保存正文；CSV、JSON 数组和 Telegram JSON 仍缓存完整的标准化消息。
- MCP 主机可能将工具返回的消息文本发送给其配置的模型；这取决于 Agent 和客户端设置。
- 若要独立验证无网络出口，可在系统防火墙或沙箱中运行。
