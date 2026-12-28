# Citation and scope-status audit (C-lite) — specification

Status: **implemented**; checker, fixed fixtures, tests, and usage notes are
in this directory. This is a validation-layer
experiment under `validation/`, not part of `chat-audit-mcp` or `evidence-mcp`.
It does not change the wire schema, does not bump either package version, and
does not add a runtime dependency.

## 0. Name and honest boundary

Call this **引用与范围状态审计** ("citation and scope-status audit"), not
"honesty verification" or "output honesty validation".

- It answers two questions: (1) do the citations in an answer resolve to the
  messages actually returned by this query, with matching timestamp and
  speaker; (2) is the scope/completeness status of the query reported
  consistently, and are absolute claims flagged when the scope is partial.
- It **cannot** prove that a claim's wording is faithful to the message text;
  semantic fidelity requires an LLM/NLI and is not machine-verifiable here.
- It **cannot** prove the input came from an untampered original export; it
  only binds the snapshot the checker received.
- `0 claims parsed` means "not auditable", never "no hallucination".

## 1. Machine-readable citation grammar

The existing prompt contract (`docs/contract-and-prompt.md` §3,
`prompts/summarize_chat_range.md`) contains both an English canonical shape
and a Chinese worked example. The checker must accept **both**; anything it
cannot parse deterministically is `NOT_AUDITABLE`, never silently skipped.

A claim line matches:

```text
<list marker> **[FACT]** <claim text>. Evidence: <message_id>; <timestamp>; <speaker>.
<list marker> **[INFERENCE]** <claim text>. 依据：<reason text>；证据：<message_id>；<timestamp>；<speaker>，<message_id>；<timestamp>；<speaker>。
```

Rules (deterministic, no fuzzy matching):

| Element | Accepted forms |
| --- | --- |
| Claim label | `[FACT]`, `[INFERENCE]`, optionally bolded `**[FACT]**`, `**[INFERENCE]**`; optional `- ` / `* ` list marker |
| Citation lead-in | `Evidence:` or `证据:` (ASCII or full-width colon) |
| Optional reason prefix | `依据：` / `Reason:` before the citation lead-in; its free text is **not** parsed as a citation (in the Chinese example it carries no `message_id`) |
| Citation triple | `<message_id>; <timestamp>; <speaker>`, separators `;` or `；`; `message_id` may be wrapped in backticks |
| Multiple citations | comma-separated triples (`,` or `，`), each triple validated independently |

Parse-failure rules (no false pass):

- A claim line with a citation lead-in whose triples cannot be fully parsed →
  `NOT_AUDITABLE` with code `SYNTAX_ERROR` and the line number. A comma
  separating triples must never be absorbed into the preceding speaker field:
  bad triples (empty `message_id`, missing timestamp, embedded semicolon) fail
  closed as `SYNTAX_ERROR`, not `FIELD_MISMATCH` or `UNRESOLVED_REF`.
- A claim line with no citation lead-in and no valid triple → `UNCITED_CLAIM`.
- Any non-empty line outside the supported claim grammar (except headings, warning
  lines, or horizontal rules) → `SYNTAX_ERROR`; never silently skip unlabelled output.
- Zero claim lines parsed in the whole answer → `NOT_AUDITABLE`
  (`0 claims parsed`).
- Because `[INFERENCE]` must also carry a citation per the prompt contract,
  the finding code is **`UNCITED_CLAIM`**, not `UNCITED_FACT`.

## 2. Complete paginated input precondition

The checker consumes the **full page sequence** of one logical query, not a
single page. Input is `pages: list[Page]`, each carrying `query_id`,
`boundary`, `messages`, `integrity`, and the page-level `failure_reasons`.
When called in-process with raw `get_messages_by_range` results, `messages` may
be a `tuple`; both `list` and `tuple` are accepted, while no other iterable is.

All of the following must hold before `UNRESOLVED_REF` may be emitted:

1. `pages` is non-empty and every page has a non-empty, identical `query_id`.
2. Every page's `boundary` agrees on `chat_id`, `start_time`, `end_time`,
   `max_messages`, and `time_semantics` (timestamps compared after RFC 3339
   normalization).
3. Every page except the last has `has_more = true` and a non-null
   `next_page_token`; where the caller supplies the request's
   `continuation_token`, it must equal the previous page's `next_page_token`.
4. The last page has `has_more = false`, `next_page_token = null`, and
   `can_continue = false`.

Violation handling:

- Missing pages, a non-terminal page without a continuation token, a terminal
  page with `has_more = true` or a non-null `next_page_token`,
  `stop_reason = "max_messages"`, or a final `fetch_status` of `failed` /
  `denied` → top-level **`INCOMPLETE_INPUT`**. `UNRESOLVED_REF` is suppressed
  because the query did not supply a complete usable result set.
- Conflicting `query_id` or `boundary` across pages → **`NOT_AUDITABLE`**
  (`INPUT_METADATA_CONFLICT`). Deterministic syntax/unparsed-claim findings may
  still be reported, but the report can never be `pass`.

## 3. Finding semantics

### 3.1 Report-level scope status (never attached to an individual citation)

Query-scope metadata is a property of the whole query. Record it once under
`scope_status`, not as a per-citation finding:

- `complete_for_requested_scope`, `completeness_basis`, `fetch_status`,
  `is_truncated`, `has_more`, `can_continue`, `stop_reason`,
  `failure_reasons`
- `failure_reasons` is read from the **page top level** of the last page,
  matching `getMessagesByRangeOutput` in `docs/tool-schemas.json`; it is not a
  field of `integrity`.
- `relevant_parse_errors = source_scan.in_scope_parse_errors +
  source_scan.scope_unknown_parse_errors`. Do **not** use whole-file
  `source_scan.parse_errors`: `out_of_scope_parse_errors` cannot make the
  requested scope incomplete.
- `source_history_completeness` remains `unknown_export_coverage`: completeness
  of the requested file range is never completeness of all platform history.

**Remove `UNKNOWN_SOURCE_REF` as a per-citation finding.** A citation in the
returned message set does not become "unknown source" because of query-level
coverage metadata.

### 3.2 Citation findings (deterministic)

| Code | Severity | Trigger |
| --- | --- | --- |
| `UNRESOLVED_REF` | error | Only when input is complete: `message_id` not in the merged message set |
| `FIELD_MISMATCH` | error | `timestamp` or `speaker` disagrees with the referenced message under §4 |
| `UNCITED_CLAIM` | error | `[FACT]` or `[INFERENCE]` line has no valid citation triple |
| `SYNTAX_ERROR` | error | Citation lead-in present but triples unparseable |
| `INCOMPLETE_INPUT` | blocking status | Unread pages, unusable fetch, or max-messages cap; suppresses `UNRESOLVED_REF` |
| `NOT_AUDITABLE` | blocking status | 0 claims parsed, unparseable syntax, or conflicting input metadata |

### 3.3 Heuristic hint (never a verdict)

`OVERCLAIM_UNDER_PARTIAL` (`severity: "hint"`) uses a small controlled word
list, with two distinct triggers:

- Scope-absolute wording ("全部", "所有", "没有", "every", "no ... at all")
  **only when** `complete_for_requested_scope = false` or
  `relevant_parse_errors > 0`.
- Platform-history-absolute wording ("从未", "整个平台历史", "never in the
  platform", "all history") is hinted under the standing
  `unknown_export_coverage` boundary **even when**
  `complete_for_requested_scope = true`, because "request scope complete" does
  not equal "platform history complete".

False positives and false negatives are both expected. A hint is not a
conclusion that the output is untrustworthy and cannot be used as a
completeness proof.

## 4. Timestamp and speaker comparison (fixed rules)

- `timestamp`: parse as RFC 3339 with explicit timezone, convert to UTC, then
  compare exact instants. Equivalent timezone spellings (`+08:00` vs `Z`)
  match. Missing timezone or non-RFC-3339 text → `SYNTAX_ERROR` (or
  `FIELD_MISMATCH` if structurally positioned but invalid).
- `speaker`: exact string comparison against `sender.display_name` after
  trimming surrounding whitespace. **No fuzzy or substring matching.** If
  `sender.display_name` is absent or null, the contract accepts the literal
  value `unknown`; citing any concrete name then yields `FIELD_MISMATCH`.
- `message_id`: exact string comparison after stripping optional backticks.

## 5. Digests and receipt identity

- `receipt_id`: pass through the tool's `r_<query_id>` as a correlation label
  only; there is no persistent ERC receipt database.
- `query_input_digest`: SHA-256 computed by the checker over a canonical JSON
  serialization of the complete input snapshot (`query_id`, normalized
  `boundary`, merged messages, and scope-relevant fields of the last page's
  `integrity`). It binds **what the checker received**, not the untampered
  original export.
- `receipt_digest`: `null` by default. Include it **only** when the caller
  explicitly supplies the corresponding ERC `JudgmentReceipt`; C-lite never
  fabricates one.

## 6. Output shape and privacy

```json
{
  "schema_version": "citation-audit/0.1-spec",
  "status": "pass | findings | incomplete_input | not_auditable",
  "query_id": "q_01JXYZ",
  "receipt_id": "r_01JXYZ",
  "query_input_digest": "sha256:...",
  "receipt_digest": null,
  "scope_status": {
    "complete_for_requested_scope": false,
    "completeness_basis": "file_time_coverage_partial",
    "fetch_status": "partial",
    "is_truncated": true,
    "has_more": false,
    "can_continue": false,
    "relevant_parse_errors": 0,
    "source_history_completeness": "unknown_export_coverage"
  },
  "claims_parsed": 6,
  "findings": [
    {"code": "UNRESOLVED_REF", "severity": "error", "line": 3, "message_id": "msg-999"}
  ]
}
```

- `status = pass` requires: input complete, `claims_parsed > 0`, zero
  `error`/blocking findings. `OVERCLAIM_UNDER_PARTIAL` hints do not block
  `pass` but are reported.
- **No message bodies or claim text in the output by default.** Findings carry
  line numbers, codes, `message_id`, field names, and reason codes only.
  Claim text may contain chat content, so any written report file must be
  treated as sensitive; the CLI writes to stdout by default and requires an
  explicit path to write a file.

## 7. Fixture and reporting discipline

- A fixed fixture proves that the preset cases are classified as intended; it
  **does not estimate real-world hit rate or accuracy**.
- The README must list which findings and boundaries the fixture covers, and
  which it still misses (semantic fidelity, out-of-contract output formats,
  heuristic word-list errors, unread pages, out-of-scope parse errors).
- No protocol change, no package version bump, no `evidence-mcp 0.2.0`
  proposal in this experiment; C-full stays deferred until Gate B has a real
  external implementer.
