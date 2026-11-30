# Local-file contract update

This document preserves the agreed MCP architecture and records the local-file
adapter additions. Time bounds are UTC RFC 3339 and use the half-open interval
[start_time, end_time).

## get_messages_by_range input

    {
      "chat_id": "local:chat-01",
      "start_time": "2026-11-27T09:00:00Z",
      "end_time": "2026-11-27T10:00:00Z",
      "page_size": 50,
      "max_messages": 500,
      "query_id": null,
      "continuation_token": null
    }

- page_size is the maximum returned by one call; valid range: 1..100.
- max_messages caps total returned by one logical query; valid range: 1..5000.
- continuation requires both the same query_id and continuation_token.
- The cursor binds source fingerprint, parser id/version, chat, bounds,
  page_size, and max_messages. It expires when the process restarts or after
  120 seconds, whichever comes first. Its expiry is part of the signed cursor
  and does not slide forward when the Agent requests another page. The server
  hashes the file once per call to detect changes. The complete normalized
  source snapshot is cached in memory for up to 120 seconds under a content
  fingerprint and parser-configuration binding. A different time window over
  that same source reuses the parsed snapshot and per-chat UTC timestamp index;
  only the requested page is deep-copied for the response. Cache hits still
  have O(file size) hashing cost. The raw file digest stays local; the
  client-visible cursor contains only a process-keyed binding.
- If max_messages is reached while more matching rows exist, fetch_status is
  partial, has_more is true, can_continue is false, next_page_token is null,
  and completeness_basis is stopped_at_message_limit.

## Message shape

    {
      "message_id": "local:local-import-01:row:12",
      "chat_id": "local:chat-01",
      "timestamp": "2026-11-27T09:04:12Z",
      "sender": {"id": null, "display_name": "张敏"},
      "message_type": "text",
      "text": "示例正文",
      "thread": {
        "thread_id": null,
        "root_message_id": null,
        "parent_message_id": null
      },
      "state": {"is_edited": null, "is_deleted": null},
      "attachments": [],
      "source": {
        "source_id": "local-import-01",
        "record_index": 12,
        "id_kind": "derived",
        "parser_id": "mock_csv",
        "parser_version": "1"
      }
    }

- state flags are tri-state: true, false, or null when the export does not say.
- A native id is preserved. A missing id receives a deterministic local row id;
  id_kind distinguishes the two.
- The source object is provenance metadata, not a claim about platform history.

## Export adapters and automatic detection

`QQCSVParser` supports both the simple headers 时间, 发送人, 内容 and the
Agent-oriented exporter columns `time`, `timestamp`, `sender`, `msg_id`,
`text`, and `attachments`. `QQJSONParser` supports JSON arrays, message-list
objects, single-message objects, and JSONL. Numeric `timestamp` values are
interpreted as Unix seconds (or milliseconds/microseconds by magnitude); other
naive timestamps use `Asia/Shanghai`, and explicit offsets are normalized to
UTC. A unique native `msg_id` is preserved. Missing or duplicate native IDs
fall back to `source_id` plus 1-based record index; IDs are never derived from
message text or a body hash. IDs are stable for the same unchanged import
snapshot and row order. Assign a new opaque `source_id` when replacing an
imported file; do not use a filename or filesystem path because source IDs
appear in returned message IDs. Malformed rows are skipped and reported by row
number/reason without logging message text. Local attachment paths from exports
are dropped. Unavailable edit/delete/thread metadata remains null. The parsers
do not read `.bak` files, decrypt data, inspect client memory, or make network
requests.

`CHAT_PARSER=auto` detects QQ CSV/JSON/JSONL and Telegram Desktop JSON from a
bounded local signature sample. If a JSON sample matches both QQ and Telegram,
the tool returns `FORMAT_AMBIGUOUS`; set `CHAT_PARSER` to `qq_json` or
`telegram_json` explicitly. Unknown signatures return `FORMAT_UNSUPPORTED`.
Automatic detection never silently chooses between competing JSON formats.

`TelegramJSONParser` accepts Telegram Desktop exports with either a
`chats.list[]` collection or a single chat's `messages[]`. It keeps each
conversation separate, returning chat IDs in the form
`telegram:<exported-type>:<exported-id>`. If an export omits a native chat ID,
the fallback contains the chat name and its 1-based order in that file.
`list_allowed_chats` scans the local file and exposes every discovered
conversation and its display name. Message
IDs are taken from Telegram's `id` when unique within that conversation;
missing or duplicate IDs use `source_id` plus the 1-based file record ordinal.
`date_unixtime` is authoritative when present; otherwise the `date` field is
parsed, using UTC when it lacks an offset. `CHAT_SOURCE_TIMEZONE` applies to
QQ timestamps, not Telegram Desktop timestamps. Text entity
arrays are flattened in source order. Known media fields become
path-redacted attachment metadata; unsupported content-only records are
skipped and counted as parse errors. Telegram service events retain their
source type and do not receive invented text.

`list_allowed_chats` includes a `discovery` object (`status`, parser ID/version,
and warnings). A malformed/ambiguous file produces no chat items and a
structured discovery warning. `get_messages_by_range` uses the same auto
detector and returns `FORMAT_AMBIGUOUS` or `FORMAT_UNSUPPORTED` as structured
failure codes when selection cannot be made safely.

Synthetic fixtures under `tests/fixtures/` model exporter record fields only;
they contain no real chat data. The JSONL parser skips a malformed line and
continues scanning. Duplicate native IDs retain the first native ID and
receive a deterministic source/row ID on subsequent rows. These conditions
are exposed in scan counts and warnings. An ID is never computed from message
text.

The successful-query completeness fields are assessed by the domain-neutral
`evidence_mcp` package. `completeness_category` is the portable reason class;
`completeness_basis` retains the chat/file-specific detail code required by
this contract.

## Completeness basis enum

    parsed_from_file_end
    file_time_coverage_partial
    source_scan_incomplete
    parse_error_before_file_end
    result_page_not_exhausted
    stopped_at_message_limit
    parse_failed
    source_file_not_found
    source_read_failed
    file_changed_during_query
    invalid_argument
    invalid_continuation_token
    query_id_required
    format_ambiguous
    format_unsupported
    access_denied
    internal_error
    request_failed

complete_for_requested_scope is true only when all conditions hold:

1. parser reached EOF;
2. no records known to be in the requested interval, or whose scope is unknown,
   were skipped due to parse errors. `source_scan.parse_errors` remains the
   whole-file quality count; `in_scope_parse_errors` and
   `scope_unknown_parse_errors` determine whether this request is complete;
3. all matching result pages were returned and max_messages was not exceeded;
4. the declared export coverage interval contains [start_time, end_time);
5. the requested chat's observed first message is at or before start_time;
6. the requested chat's observed last message is at or after end_time.

The observed-first/last check is conservative, but it is not proof that no
internal records are missing. The declared export coverage range is also
required. source_history_completeness remains unknown_export_coverage even
after this file-level check succeeds.

`source_scan.parse_errors` is the total whole-file parse-error count. The
adapter also returns `in_scope_parse_errors`, `out_of_scope_parse_errors`,
and `scope_unknown_parse_errors`. Errors with a valid timestamp and chat
identity can be assigned to the requested chat and half-open interval. Errors
known to belong to another chat or outside the requested time interval count as
out of scope. Errors without a
trustworthy chat identity or time remain scope-unknown and block completeness.
`parse_error_details_truncated` states whether the adapter capped its retained
per-record error locations; aggregate parse counts remain exact, and
untracked errors are classified as scope-unknown. On a successful query,
`cache_mode` identifies `byte_offset_index` or `parsed_source_snapshot`,
`records_scanned_this_call` reports records parsed during this call (on an
index cache miss this is the full-file index scan, not the returned page size),
`indexed_records_read_this_call` reports page records reread from an offset
index, and `file_hash_passes_this_call` reports full-source fingerprint
passes. Indexed cache hits still hash the whole source before reuse.
`warning_details` identifies each warning by its one-based `record_index`, optional `physical_line`, optional
`message_id`, and reason; a JSON array may not provide a reliable physical line.

If no messages exist to establish observed bounds, the current implementation
returns file_time_coverage_partial. A future import manifest may add an
explicit, trustworthy empty-interval attestation.

## Fetch status enum

    complete
    partial
    failed
    denied

## Failure code enum

    INVALID_ARGUMENT
    QUERY_ID_REQUIRED
    FORMAT_AMBIGUOUS
    FORMAT_UNSUPPORTED
    CHAT_NOT_ALLOWED
    SOURCE_FILE_NOT_FOUND
    SOURCE_READ_FAILED
    PARSE_FAILED
    FILE_CHANGED_DURING_QUERY
    INVALID_CONTINUATION_TOKEN
    MALFORMED_RECORD
    FILE_TIME_COVERAGE_PARTIAL
    MAX_MESSAGES_REACHED
    INTERNAL_ERROR

Failure codes use uppercase snake case. completeness_basis is a separate,
lowercase snake-case enum; it is never generated by lowercasing a failure code.
MALFORMED_RECORD and FILE_TIME_COVERAGE_PARTIAL can appear in failure_reasons
alongside partial results; they describe data-quality/coverage conditions and
are not necessarily fatal tool-call failures.

## Audit fields

The response and stderr metadata log record processing mode, timestamps,
plugin_network_requests, source_file_copied, source_file_path_logged,
temporary_files_created, message_bodies_persisted, transient_message_cache_in_memory,
and receipt_retention_days. Chat bodies and absolute source paths are not logged.
The complete normalized source snapshot is cached in process memory for up to
120 seconds; this reduces repeated parsing but can use substantial memory for
very large exports. No message body or source file is persisted to disk by this
scaffold.

The response's audit object is a client-visible declaration about this code
path, not proof against a compromised runtime or host. To independently verify
the no-egress property, run the process under an OS firewall/sandbox and inspect
the deployment environment. The MCP host may separately send returned text to
its configured model.

`receipt_id` is a correlation identifier in this scaffold. It is not backed by
a durable receipt database, and no receipt is retained after the query process
ends. The separate `get_query_receipt` tool remains part of the future design.

## Machine-readable schemas

`docs/tool-schemas.json` defines the implemented tool inputs and output shapes,
including nullable edit/delete state, derived message IDs, the `source` object,
completeness/failure enums, pagination parameters, and audit metadata. The
reserved `get_thread_replies` and `get_query_receipt` architecture tools are
not implemented by this first local CSV scaffold. The `summarize_chat_range`
MCP Prompt is registered by the server and accepts chat_id, start_time, and
end_time as string arguments; its policy is also kept in
`prompts/summarize_chat_range.md` for review and reuse.
