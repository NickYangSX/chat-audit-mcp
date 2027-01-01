# Completeness and implementation notes

A result is marked complete only when all of the following hold:

1. The parser reached end of file (`eof_reached = true`).
2. No record in the requested conversation, and no record whose conversation/time range cannot be determined, was skipped due to a parse error (`in_scope_parse_errors = 0` and `scope_unknown_parse_errors = 0`). Located bad rows in other conversations do not block this query.
3. The declared export coverage contains the requested interval.
4. The first message observed in the file is not later than the requested start, and the last is not earlier than the requested end.
5. All matching message pages were returned.
6. `max_messages` did not stop retrieval while matching messages remained.

Key fields:

- `fetch_status`: read status — `complete`, `partial`, `failed`, `denied`.
- `is_truncated`: a broad incompleteness signal whose value follows `fetch_status` strictly:

  | `fetch_status` | `is_truncated` | `complete_for_requested_scope` | Meaning |
  | --- | --- | --- | --- |
  | `complete` | `false` | `true` | All five gates passed |
  | `partial` | `true` | `false` | At least one gate failed; known or possible missing records |
  | `failed` / `denied` | `false` | `false` | Terminal short-circuit: no usable result, five gates not evaluated |

  `is_truncated = true` does not mean a record was confirmed cut by a result cap; unproven coverage or parse errors also produce `partial`.
- `complete_for_requested_scope`: whether this response has enough evidence to cover the requested range.
- `completeness_category`: a source-agnostic primary completeness failure category.
- `completeness_basis`: the local-file adapter's specific reason, e.g. `file_time_coverage_partial`.
- `deficiencies` (optional, additive): every unsatisfied gate in fixed gate order; on terminal paths it lists only the terminal failure (`failed` / `denied`), because the five gates were not evaluated. Read this field for concurrent gaps — `completeness_category` remains a compatibility summary of one primary cause.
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
much was read this call. Fuller adapter requirements are in [`adapter-spec.md`](adapter-spec.md).
Note: on the first call `records_scanned_this_call` is the whole-file scan used to build
the index, not the number of rows returned for the current page; page re-read volume is
reported as `indexed_records_read_this_call`.
The first and last observed times are only necessary boundary checks; they do not prove
no rows are missing in between. EOF means the file scan ended, not that the requested
time window is covered. Full enumerations and response shapes: [contract.md](contract.md) and [tool-schemas.json](tool-schemas.json).

Synthetic benchmark (100,000 rows / 13.7 MB JSONL, Windows, Python 3.15):

| Metric | Result |
| --- | ---: |
| Build index + first 25-row page | 4.16 s |
| Cache hit (new time window, includes whole-file SHA-256) | 0.0126 s |
| Source records re-read per page | 25 (not the whole file) |
| Index contains message-body column? | No |

Benchmark command: `benchmarks/benchmark_jsonl_index.py`; full record: [test-records/adapter-and-jsonl-index.md](test-records/adapter-and-jsonl-index.md).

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

A new parser declares its supported extensions and capabilities, follows the shared message and scan-report contract, and passes the dependency-free conformance check. See the [adapter spec](adapter-spec.md) and `tests/test_parser_conformance.py`.

### Cursors, caching and audit

The paging cursor binds the source fingerprint, parser ID/version, conversation, time boundaries, page size and result cap; the cursor signature detects tampered continuation parameters. The normalized-source cache lives for at most 120 seconds: JSONL/NDJSON caches only the pure-Python in-memory metadata index, other formats cache the full parse snapshot. JSONL time filtering is located through the in-memory byte-offset index (binary search) and pages are re-read by offset; other formats use a per-conversation UTC time index. Every call still recomputes the local file hash to detect changes, so a cache hit still pays an O(file size) hash read. The plugin never writes message bodies to disk.

Audit logs go to stderr and record query boundaries, result counts, status and the processing mode — never chat bodies or absolute source paths. Hashes are used only locally to detect file changes, never written to logs or returned to the agent.

### Reusable completeness library

`evidence-mcp` is published on PyPI (0.1.3) as a standalone, zero-runtime-dependency Python package:

```bash
python -m pip install evidence-mcp
```

It provides three layers reusable by chat, email, meeting, invoice, log and other MCP adapters:

- **Five-gate completeness assessment**: `assess_completeness()` conservatively evaluates source exhaustion, record errors, scope coverage, result pagination and result caps; unknown evidence is never treated as proof.
- **ERC P0 judgment engine** (`evidence_mcp.erc`): `EXISTS` / `ABSENT` asymmetry, unknown never upgraded to verified, three-digest receipts (input / execution fingerprint / receipt), and separate `verify_receipt()` / `replay_judgment()` APIs.
- **Portable adapter contract and conformance standard**: `EvidenceRequest` / `EvidenceBundle` / `EvidenceAdapter` protocol plus `evidence_mcp.conformance` (11-scenario matrix, metamorphic rules, adapter checks), implementable by third parties without importing `chat-audit-mcp`.

Specs and guides: [SPEC.md](../packages/evidence-mcp/docs/SPEC.md), [portable contract](../packages/evidence-mcp/docs/contract.md), [conformance standard](../packages/evidence-mcp/docs/conformance.md), [interface guide](../packages/evidence-mcp/docs/evidence-mcp-protocol.md). Schemas: [evidence-mcp.schema.json](../packages/evidence-mcp/docs/evidence-mcp.schema.json) and [evidence-bundle.schema.json](../packages/evidence-mcp/docs/evidence-bundle.schema.json). Three worked reference adapters that pass the standard live in the main package as `chat_audit_mcp.evidence_adapters` (chat / synthetic JSONL / synthetic email CSV).

#### Participating in protocol validation (Stage 4 Gate B)

The protocol is still in public validation: third parties who have **never seen this repository** are invited to implement an `EvidenceAdapter` using only the public documents, then run `run_standard_suite` to test whether the contract stands on its own. See the [independent implementer task package](../validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) (specifications only, no answers). Required public documents: [portable contract](../packages/evidence-mcp/docs/contract.md), [conformance standard](../packages/evidence-mcp/docs/conformance.md), [evidence-bundle.schema.json](../packages/evidence-mcp/docs/evidence-bundle.schema.json), and the [evidence-mcp README](../packages/evidence-mcp/README.md). Any ambiguity in those documents is a finding — please open an issue. `../validation/` is not part of either published package.

### Current scope

- The current server process uses one configured file; a Telegram Desktop full export can discover and query several conversations in it. QQ exports still use a single configured local conversation ID.
- There is no platform API, real-time push or background sync yet.
- The Prompt gives the agent clear instructions for using the tools and marking evidence; an MCP server cannot force a model to follow a Prompt.
- **The chat-parsing path** makes no network requests and contains no decryption, client process injection or memory-reading logic. The only opt-in outbound is `trust_gate`: it requires explicit `allow_network=true` (one call only), connects only to allowlisted endpoints, and sends a target identifier only.
- Cached indexes or parse snapshots live in memory only, at most 120 seconds; the plugin never writes parse results to disk. The JSONL/NDJSON cache holds no bodies; CSV, JSON arrays and Telegram JSON still cache full normalized messages.
- An MCP host may send message text returned by a tool to its configured model; that depends on the agent and client settings.
- To independently verify no network egress, run it inside an OS firewall or sandbox.
