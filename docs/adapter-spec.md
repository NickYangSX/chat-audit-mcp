# Parser adapter specification

This document defines the contract for adapters registered by
`chat_audit_mcp.parsers.registry`. An adapter converts one supported local
export format into the shared message shape without network access, source-file
writes, decryption, or client-process access.

## Required adapter metadata

Every adapter must define:

- `parser_id`: a unique, stable identifier used in every normalized message.
- `parser_version`: a string version. Bump it when parsing or normalization
  semantics change; cached results and continuation cursors bind to it.
- `platform`: a source label, not a claim of official API access.
- `supports_multiple_chats`: whether a single export can contain separately
  addressable conversations.
- `supported_extensions`: lower-case suffixes the adapter can parse.
- `streaming_extensions`: suffixes for which records can be consumed
  incrementally, without retaining the complete normalized message list.
- `byte_offset_index_extensions`: suffixes for which a local record can be
  revisited by byte offset. This is an optional capability and must only be
  declared when `iter_indexed_messages` and `parse_indexed_message` satisfy the
  indexed-read contract below.

`capabilities_for(path)` reports whether the selected file suffix is supported,
whether records can be streamed, and whether byte-offset indexing is available.
Do not infer a capability from the file extension alone; the selected adapter
must declare it.

## Normalized message contract

`parse(path)` returns a list of normalized message objects. Each object must
contain:

| Field | Requirement |
| --- | --- |
| `message_id` | Non-empty string. Preserve a native ID when unique; otherwise derive an ID from source identity and a 1-based record ordinal. Never use message body text or a body hash. |
| `chat_id` | Non-empty, stable string identifying the conversation within this source. |
| `timestamp` | Timezone-aware UTC RFC 3339 string with a `Z` suffix. |
| `sender` | Object with `id` and non-empty `display_name`; `id` may be `null`. |
| `message_type` | Non-empty string describing the source record type. |
| `text` | String or `null`; preserve intentional message whitespace. |
| `thread` | Object containing `thread_id`, `root_message_id`, and `parent_message_id`; each is a non-empty string or `null`. |
| `state` | Object containing `is_edited` and `is_deleted`; each is a boolean or `null`. Use `null` when the export does not provide the value. |
| `attachments` | Array of metadata objects. Do not return local absolute paths. |
| `source` | Object containing `source_id`, positive 1-based `record_index`, `id_kind` (`native` or `derived`), `parser_id`, and `parser_version`. |

Unknown fields are not guessed. Empty optional IDs normalize to `null`; numeric
IDs normalize to strings. Parser-specific values must not weaken the shared
types above.

## Scan report and failures

Each parser instance exposes a `scan_report` after parsing:

- `records_scanned` counts source records examined; blank JSONL lines do not
  count as records.
- `records_skipped` and `parse_errors` count records that could not be
  normalized. Do not silently discard a malformed record.
- `parse_error_timestamps` and `parse_error_chat_ids` preserve any reliable
  scope information for completeness checks. Use `None` when it is unknown.
- `parse_error_details_truncated` is true if the adapter has capped the
  per-record error metadata it retains. Keep aggregate counters exact; any
  untracked error must be treated as scope-unknown by completeness checks.
- `observed_time_ranges_by_chat` records the first and last valid message time
  per conversation, comparing timestamps chronologically.
- `eof_reached` is true only after the parser has consumed the entire source.
- `warnings` and `warning_details` explain problems without copying raw rows,
  message bodies, absolute source paths, or secrets.

Raise `ParserError` for invalid or truncated content that makes parsing
impossible. Let filesystem `OSError` exceptions propagate so the server can
distinguish source-read failures from parse failures. Recoverable bad records
should increment the scan report and allow later records to be parsed.

## Optional indexed-read contract

An adapter that declares byte-offset indexing must provide:

1. `iter_indexed_messages(path)`, which scans the full source incrementally,
   updates the scan report, and yields `IndexedMessage` objects. Each contains
   the normalized message plus a `SourceRecordIndex` with the byte offset,
   record ordinal, conversation ID, UTC timestamp, message ID, and ID kind.
2. `parse_indexed_message(path, index)`, which rereads one indexed source
   record and returns the same normalized message, including the same
   `message_id`, `id_kind`, `record_index`, and timestamp. It may also override
   `parse_indexed_messages(path, indexes)` to read a whole result page with one
   open file handle and repeated seeks.
3. Stable byte offsets for the unchanged source file. The server checks the
   file fingerprint before reusing an index and binds it to parser ID/version.

The index may retain record location and completeness metadata in memory. It
must not retain message bodies or create sidecar files. An adapter that cannot
reconstruct the same normalized row from the indexed record must not advertise
this capability.

The bundled QQ JSON adapter currently advertises this capability for JSONL and
NDJSON only. It scans one line at a time, stores index metadata in an in-memory
SQLite database, and rereads only the selected page. JSON arrays, CSV, and
Telegram JSON still use the parsed-source snapshot path.

The server recomputes the source SHA-256 on each tool call before reusing an
index, so cache-hit calls still make one sequential O(file size) read for
change detection. Building the index adds one parse pass; returning a page
reopens the file once and seeks to only the selected records. This trades
predictable bounded Python message memory for index memory and an integrity
hash pass. The SQLite index lives only in RAM and its columns must not include
message text or body hashes.

`records_scanned_this_call` describes records parsed while building a source
snapshot or index during this call. On an index cache miss it can equal the
whole file's record count; it is not the number of messages returned in the
requested page. `indexed_records_read_this_call` is the page reread count.

## Conformance checks

Use the dependency-free validators in
`chat_audit_mcp.parsers.conformance` when registering an adapter and for every
adapter fixture:

```python
assert validate_parser_declaration(type(parser)) == []
messages = parser.parse(fixture_path)
assert validate_parser_run(parser, messages) == []
```

The repository's `tests/test_parser_conformance.py` applies the same validators
to every bundled parser and checks declared file capabilities. Add synthetic
fixtures for native IDs, derived IDs, missing optional values, malformed rows,
duplicate IDs, timestamp boundaries, local-path redaction, and multi-chat
behavior as applicable. Never add real chat exports to the repository.
