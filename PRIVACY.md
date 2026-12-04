# Privacy Policy — chat-audit-mcp

Last updated: 2026-12-04

This policy describes what `chat-audit-mcp` does with data. It is written to be
checkable against the code, not to sound reassuring. Where a guarantee has a
limit, the limit is stated.

## 1. Scope

`chat-audit-mcp` is a **local MCP server**. It runs as a child process of your
MCP host, speaks stdio, and has no server-side component. There is no account,
no sign-up, no cloud sync, and no vendor-operated backend that could receive
your data.

## 2. What it processes

Only what you point it at:

- A local chat export file you choose (`CSV`, `JSON`, `JSONL`/`NDJSON`, or
  Telegram JSON), located under `CHAT_IMPORT_ROOT`.
- Optional configuration from environment variables (`CHAT_FILE_NAME`,
  `CHAT_PARSER`, `CHAT_SOURCE_TIMEZONE`, `SOURCE_COVERAGE_START` /
  `SOURCE_COVERAGE_END`, `CHAT_SOURCE_ID`, `CHAT_ID`, `CHAT_NAME`,
  `CHAT_PLATFORM`).

It does not read client memory, decrypt databases, touch `.bak` files, or scan
directories you did not configure.

## 3. Where processing happens

Entirely in the server process on your machine. Message parsing, filtering,
pagination, completeness assessment, and HTML report rendering are local
operations.

## 4. What leaves the machine

**Default: nothing.** The chat-parsing path has no network code — no sockets,
no HTTP, no telemetry, no analytics, no update checks. A regression test runs
the parsing tools under an OS-level audit hook and fails on any socket or write
event (`tests/test_no_network.py`).

**The single opt-in exception** is the `trust_gate` tool. It contacts an
external service only when the caller passes `allow_network=true`, and that
consent covers one call and is revoked when the call returns. When it does run,
what is sent is a **target identifier only**:

| Endpoint | Sent | Never sent |
| --- | --- | --- |
| `m8ven.ai` | the repo URL or `owner/repo` under check | message bodies, speaker names, timestamps, file paths |
| `api.github.com` | `owner/repo` | same |
| `api.osv.dev` | `ecosystem:name[:version]` for a package | same |

The request is built from an `OutboundRequest` value that structurally has only
two fields, `action` and `target` (see `docs/ideal-alignment-assessment.md` and
`docs/test-records/`). Chat content is not part of the request-construction
input set. This is enforced by a test that inspects the dataclass fields.

**What cannot be avoided by any networked design**: even an abstract request
reveals destination host, timing, frequency, and your IP address to that host,
and to anyone on the network path. If that metadata matters for your threat
model, do not use `trust_gate` — the parsing tools work fully offline.

## 5. Retention

- **No server-side storage.** Nothing is uploaded or stored by the project.
- **In-memory parse cache**: parsed records may be cached in process memory for
  up to 120 seconds to serve pagination. It disappears when the process exits.
- **Reports** written by `chat-audit-report` contain metadata only (boundaries,
  counts, completeness basis, verdicts). Message bodies are not written into
  the report.
- **Audit logs** go to **stderr** and contain metadata only: tool name, timing,
  query identifiers, result counts, completeness status. Message bodies and
  source file paths are not logged (`source_file_path_logged: false`). Your host
  decides where stderr goes and how long it is kept.

## 6. Credentials

- **No API key is required** and none is bundled. There are no hardcoded
  secrets in the source tree.
- `M8VEN_API_KEY` is **optional**. If set, it is read into memory to
  authenticate to `m8ven.ai`. It is never written to a result, a log line, or
  an error message.
- **Approval keys stay on your machine.** `chat-audit-keygen` writes an
  Ed25519 private key encrypted with your passphrase (mode 600); it is never
  sent anywhere, and the gate only ever receives the public key path
  (`CHAT_AUDIT_APPROVAL_PUBKEY`). A proof is a signature over a decision, not a
  secret, but the audit log still records only a short fingerprint of it.
- No cookies, no login tokens, no device identifiers, no telemetry.

## 7. Third parties

When `trust_gate` is used with `allow_network=true`, the target identifier is
sent to the endpoint named above. Those services apply their own privacy
policies to what they receive. The project does not control them and does not
send anything beyond the identifier.

## 8. Children

Not directed at children. It processes only files an operator explicitly
configures.

## 9. Your controls

- **Delete**: remove the source export file and any generated report; nothing
  else is retained.
- **Stay offline**: never call `trust_gate`, or keep the network gate closed by
  omitting `allow_network=true`. Everything except the trust check works
  without network access.
- **Limit scope**: set `SOURCE_COVERAGE_START` / `SOURCE_COVERAGE_END` to bound
  the interval the tool will claim coverage for.
- **Inspect**: every result carries `integrity` and `audit` blocks describing
  what was read and what was not proven.

## 10. Changes

Material changes to this policy are recorded in `CHANGELOG.md` together with
the version they ship in. The version is single-sourced in
`src/chat_audit_mcp/__init__.py`.

## 11. Contact

Open an issue in the project repository. Do not include chat exports, personal
data, or credentials in a report.

---

## 中文摘要

- **纯本地**：作为 MCP 宿主子进程运行，stdio 通信，无账号、无云端、无遥测。
- **默认零出站**：聊天解析路径没有任何网络代码，有审计钩子测试守护。
- **唯一可选出站**：`trust_gate`，仅当调用方传 `allow_network=true`（单次授权），且只发送目标标识符（`owner/repo` 或 `package`），**绝不发送消息正文、发言人、时间戳、文件路径**。
- **无法避免的元数据**：任何联网都会向对方暴露目标主机、时间、频率和你的 IP。若这构成风险，请不要使用 `trust_gate`，其余功能完全离线可用。
- **不留存**：无服务端存储；进程内解析缓存最长 120 秒，退出即消失；报告只含元数据；审计日志走 stderr 且不含正文和文件路径。
- **无必需凭据**：`M8VEN_API_KEY` 可选，仅驻留内存，不进结果、不进日志、不进报错。
- **你的控制**：删本地文件即删除一切；不联网即完全离线；可用 `SOURCE_COVERAGE_*` 限定区间。
