# 引用与范围状态审计（C-lite）

这是 `validation/` 下的本地验证工具。它检查 Agent 摘要中 `[FACT]` / `[INFERENCE]` 引用是否能对回同一次 MCP 查询返回的消息，并把查询范围的完整性状态放在报告里。

它不判断 claim 是否忠实概括消息正文，也不证明输入来自未篡改的原始导出。`pass` 只表示可解析的引用与返回集合、时间戳和说话人一致，分页输入已结束，且没有确定性错误；它不是语义正确证明，也不代表平台历史完整。

## 运行

需要 Python 3.11+。审计器只用标准库；固定用例使用仓库已有的 pytest 开发依赖。

```powershell
python -m pytest validation/citation-audit -q
python validation/citation-audit/citation_audit.py audit-input.json
python validation/citation-audit/citation_audit.py audit-input.json --output audit-report.json
python validation/citation-audit/citation_audit.py audit-input.json --erc-receipt judgment-receipt.json
python validation/citation-audit/citation_audit.py validation/citation-audit/fixtures/tool-shaped-multipage-input.json
```

默认报告写到 stdout。只有显式传入 `--output` 才会写报告文件；报告不包含消息正文或 claim 文本。claim 文本和消息正文都可能含聊天内容，输入文件及显式保存的报告应按敏感数据处理。

CLI 退出码：`0` 表示 `pass`；`1` 表示有 finding、输入不完整或不可审计；`2` 表示无法读取或解析输入文件。

## 输入

JSON 顶层包含 `answer` 和 `pages`。`pages` 是同一个逻辑查询的完整返回序列，每页保留工具响应里的 `query_id`、`receipt_id`、`boundary`、`messages`、`integrity` 和页顶层的 `failure_reasons`（`failure_reasons` 不在 `integrity` 内）。例如：

```json
{
  "answer": "- [FACT] 交付时间定为周五。 Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏.",
  "pages": [
    {
      "query_id": "q_example",
      "receipt_id": "r_q_example",
      "boundary": {
        "chat_id": "local:chat-01",
        "start_time": "2026-11-27T09:00:00Z",
        "end_time": "2026-11-27T10:00:00Z",
        "time_semantics": "[start_time, end_time)",
        "max_messages": 500
      },
      "messages": [
        {
          "message_id": "msg-104",
          "timestamp": "2026-11-27T09:12:00Z",
          "sender": {"display_name": "张敏"}
        }
      ],
      "integrity": {
        "fetch_status": "complete",
        "is_truncated": false,
        "complete_for_requested_scope": true,
        "completeness_basis": "parsed_from_file_end",
        "source_history_completeness": "unknown_export_coverage",
        "source_scan": {
          "in_scope_parse_errors": 0,
          "scope_unknown_parse_errors": 0
        },
        "has_more": false,
        "can_continue": false,
        "stop_reason": null,
        "next_page_token": null
      },
      "failure_reasons": []
    }
  ]
}
```

分页查询要按实际请求顺序传入所有页。每页必须有相同 `query_id` 和查询边界；中间页要有 `has_more=true` 与 `next_page_token`，末页必须结束。可选的 `request_continuation_token` 字段会与前一页的 `next_page_token` 对照。只给第一页时，审计器返回 `incomplete_input`，并抑制 `UNRESOLVED_REF`，因为引用可能在未读页。

`integrity.source_scan.in_scope_parse_errors` 和 `scope_unknown_parse_errors` 用来算请求范围内相关解析错误。全文件 `parse_errors` 不单独触发范围提示，因为范围外错误不能自动证明当前请求不完整。

## 支持的摘要格式

每条 claim 独占一行，支持 `[FACT]` / `[INFERENCE]`，可选粗体和 `-` / `*` 列表标记。引用前导支持 `Evidence:`、`Evidence：`、`证据:` 和 `证据：`；引用三元组格式为：

```text
message_id; RFC3339 timestamp; speaker
```

多条引用用英文逗号或中文逗号分开。`message_id` 可用反引号包裹。时间戳要求显式时区，按 UTC 时刻比较；说话人按 `sender.display_name` 去除首尾空格后精确比较。返回值没有说话人时只接受字面值 `unknown`。

不支持的 `[FACT]` / `[INFERENCE]` 行会给出 `SYNTAX_ERROR`，不会被静默跳过。没有可解析 claim 时，报告为 `not_auditable`，不会把“0 claims parsed”当成通过。

## Finding 与状态

| 代码 / 状态 | 含义 |
|---|---|
| `UNRESOLVED_REF` | 分页输入完整时，引用的 `message_id` 不在合并后的返回集合 |
| `FIELD_MISMATCH` | 引用时间戳或说话人与对应消息不一致 |
| `UNCITED_CLAIM` | `[FACT]` 或 `[INFERENCE]` 没有受支持的引用前导 |
| `SYNTAX_ERROR` | claim 行或引用三元组不符合支持的语法；顶层状态为 `not_auditable` |
| `INCOMPLETE_INPUT` | 分页未结束、达到 `max_messages`、continuation 链不完整或最终读取失败 / 被拒；不生成 `UNRESOLVED_REF` |
| `INPUT_METADATA_CONFLICT` | query ID、边界、消息 ID 或范围元数据冲突；顶层状态为 `not_auditable` |
| `OVERCLAIM_UNDER_PARTIAL` | 受控词表提示绝对措辞可能超出部分范围或未知的平台历史；severity 是 `hint` |

顶层状态为：

- `pass`：至少解析出一条 claim；分页输入完整；没有确定性错误。启发式 hint 不阻止 `pass`。
- `findings`：存在未解析引用、字段不符或未引用 claim。
- `incomplete_input`：分页输入未完成；引用集合不足以判定所有未解析引用。
- `not_auditable`：0 claims、语法错误或输入元数据冲突。

`source_history_completeness` 为 `unknown_export_coverage` 时，工具只知道这份导出文件中的查询范围。它无法证明平台完整历史。词表只产生提示，不是完整性证明。

## 摘要与摘要值

报告包含 `query_id`、工具的关联用 `receipt_id`、`query_input_digest`、可选 `receipt_digest`、`scope_status`、`claims_parsed` 和 `findings`。

`query_input_digest` 是对本次收到的查询边界、合并消息集合和末页范围元数据做规范 JSON 序列化后计算的 SHA-256。计算时会在内存中读取消息对象，但报告不会保留消息正文。该摘要绑定的是审计器收到的快照，不是来源签名，也不证明原始导出未被改动。

只有传入序列化的 ERC `JudgmentReceipt`（`--erc-receipt`）时才复制它的 `receipt_digest`。C-lite 不生成 ERC 回执，也不校验 ERC 回执的完整性或它与查询快照的对应关系。

## 固定用例覆盖

`fixtures/cases.json` 固定了五种合成场景；pytest 会检查各自的状态和 finding：

- 正常引用通过，含等价 UTC 时区写法；
- 多条中文引用、未解析 ID、时间戳不符、未引用 claim、坏时间戳语法与部分范围绝对措辞；
- 存在未读页时抑制 `UNRESOLVED_REF`；
- 跨页查询边界冲突；
- 没有可解析 claim。

此外，`fixtures/tool-shaped-multipage-input.json` 与真实 `get_messages_by_range` 响应同构（含 `integrity.source_scan`、`continuation_token` 链和页顶层 `failure_reasons`）；`fixtures/qq-tool-integration.json` 与 `test_server_integration.py` 在进程内直接调用真实 `get_messages_by_range` 并把两页输出喂给审计器，覆盖 `messages` 为 `tuple` 的进程内形态；`test_red_team_citation_audit.py` 覆盖伪造时间戳、正文内嵌 claim、多引用夹坏三元组、空 ID 三元组、理由前缀分号、末页 `failed` / `denied`、逆序页与失败原因报告级归属。

这些用例证明预设输入会按规则分类，不估计真实世界准确率。当前 checker 不测 claim 语义忠实度；未标记的非空正文会失败关闭为语法错误，但 checker 无法判断它原本是 claim 还是说明文字。它也不支持其他输出版式、无法消除词表误报漏报，且不能发现输入在送入 checker 前已被篡改。
