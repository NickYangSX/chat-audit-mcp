# Pure-Python offset index record

Date: 2026-12-02 (Asia/Shanghai)

## Motivation

A directory static review flagged the two read-only tools as performing
writes because the byte-offset index was built in an in-memory SQLite
database (`CREATE TABLE` / `INSERT` / `COMMIT`). The index is metadata-only
and never persisted, but the write statements tripped the read-only check.

## Change

Replaced the `:memory:` SQLite index with a pure-Python structure:

- `OffsetIndex(timestamps_us, records)` — a frozen dataclass per chat.
- `ParsedSourceCacheEntry.offset_index_by_chat: dict[str, OffsetIndex]`.
- Index build walks `parser.iter_indexed_messages()` and groups/sorts by chat.
- Page selection uses `bisect_left` over `timestamps_us`.

Removed the `sqlite3`, `weakref`, and `dataclasses.field` imports.

## Verification

```powershell
python tests/test_tool_annotations.py
python tests/test_parser_conformance.py
python tests/test_local_query.py
python tests/test_evidence_mcp.py
python tests/test_no_network.py
python tests/test_qq_parsers.py
python tests/test_telegram_json.py
```

```text
Ran 3 tests ... OK   (test_tool_annotations)
Ran 9 tests ... OK   (test_parser_conformance)
Ran 17 tests ... OK  (test_local_query)
Ran 4 tests ... OK   (test_evidence_mcp)
Ran 1 test  ... OK   (test_no_network)
Ran 7 tests ... OK   (test_qq_parsers)
Ran 5 tests ... OK   (test_telegram_json)
```

46 tests, all passing.
