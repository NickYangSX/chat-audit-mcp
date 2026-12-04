# M8ven False-Positive Report: In-Memory SQLite Index Flagged as a "Write Side Effect"

> Project: chat-audit-mcp (https://github.com/NickYangSX/chat-audit-mcp)
> Versions: 0.1.2 (before fix) → 0.1.3 (after fix)
> Commits: `da4d5ed3` (SQLite version) → `6b4962c` (pure-Python version)
> Re-scan: commit `60e956f`, 2026-12-03, analyzer 113

---

## 1. Background

chat-audit-mcp is a **local, read-only** chat-audit tool: it reads a user's locally exported chat file (CSV / JSON / JSONL), returns messages filtered by time range, and attaches integrity and evidence metadata.

It exposes two MCP tools, both annotated as read-only:

| Tool | Behavior |
| --- | --- |
| `list_allowed_chats` | Lists the conversations in the file; writes nothing |
| `get_messages_by_range` | Reads and returns messages; writes nothing |

Neither tool **ever writes to disk, ever makes a network request, or ever mutates any external state**.

## 2. The Code That Was Flagged

To efficiently query by `(chat_id, timestamp)` range, an early version used a **SQLite `:memory:` database** to build a metadata-only byte-offset index — storing only `record_index / chat_id / timestamp / byte_offset / message_id / id_kind`, and **never retaining message text**.

```python
def _build_offset_index_cache_entry(*, binding, source_hash, parser, path):
    """Build a metadata-only SQLite index in RAM; never retain message text."""
    connection = sqlite3.connect(":memory:", check_same_thread=False)   # in-memory, not on disk
    try:
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute(
            """CREATE TABLE source_records (          # ← line 609, the flagged statement
                record_index INTEGER PRIMARY KEY,
                chat_id TEXT NOT NULL,
                timestamp_us INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                byte_offset INTEGER NOT NULL,
                message_id TEXT NOT NULL,
                id_kind TEXT NOT NULL
            )"""
        )
        ...
        connection.executemany("INSERT INTO source_records VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
        connection.execute(
            "CREATE INDEX source_records_by_scope "
            "ON source_records(chat_id, timestamp_us, record_index)"
        )
        connection.commit()
    ...
    return _put_cached_source(..., indexed_db=connection)
```

The key detail is on the second line: `sqlite3.connect(":memory:")` — this is a **process-local in-memory database that is never written to disk and disappears when the process exits**.

## 3. The False Positive

M8ven's Tool declarations / annotations static check traced the tool handler call chain:

```
list_allowed_chats / get_messages_by_range
  → _load_parsed_source
    → _build_offset_index_cache_entry
      → connection.execute("CREATE TABLE source_records ...")
```

It statically classified the DDL/DML inside `connection.execute()` (`CREATE TABLE` / `INSERT` / `CREATE INDEX`) as a **"write/delete/exec" side effect**, and therefore reported:

1. **Tool annotations do not match behavior** — the tool declares `read_only_hint=true`, but a "write" was detected in its handler.
2. **Tool description does not match what the handler does** — the description claims read-only, but a write was detected.

Along with the suggestion:

> Either remove the `readOnlyHint: true` annotation, or remove the write/delete call from the tool handler.

## 4. Why This Is a False Positive

1. **It is a `:memory:` database** (`sqlite3.connect(":memory:")`), not external persistent storage; it writes no disk files.
2. **Zero external side effects**: the entire flow is "read the source file → build a temporary in-RAM index → query", with no filesystem writes, no network traffic, and no external state mutation.
3. **Semantically read-only**: the `CREATE TABLE` / `INSERT` statements merely stage parsed results in RAM to serve as an index — the equivalent of building a `dict` / `list` data structure, not a business-level "write".
4. **`read_only_hint=true` is the correct and necessary annotation** and should not be removed.

## 5. The Paradox of the Suggested Fix

Both options M8ven suggested are unacceptable:

- **Removing `readOnlyHint: true`** would mislead MCP clients — a tool that reads a local file and returns messages, if marked as "writing", would be treated as destructive and refused for automatic execution, producing an **even worse mislabeling**.
- **Removing the write calls** — the SQLite DDL is the necessary mechanism for building the in-memory index, not an optional business write.

## 6. What We Changed to Work Around the False Positive (0.1.3)

We did not remove the feature, and we did not change the annotations. Instead, we **replaced the SQLite index entirely with a pure-Python structure**, eliminating the static pattern of `execute() / executemany() / commit()`:

```python
@dataclass(frozen=True)
class OffsetIndex:
    """Read-only in-memory index over one chat's source records."""
    timestamps_us: tuple[int, ...]
    records: tuple[SourceRecordIndex, ...]


def _build_offset_index_cache_entry(*, binding, source_hash, parser, path):
    """Build a metadata-only, read-only index in RAM; never retain message text."""
    grouped: dict[str, list[tuple[int, SourceRecordIndex]]] = {}
    for indexed in parser.iter_indexed_messages(path):
        record = indexed.index
        timestamp_us = _epoch_microseconds(parse_utc(record.timestamp))
        grouped.setdefault(record.chat_id, []).append((timestamp_us, record))

    offset_index_by_chat: dict[str, OffsetIndex] = {}
    for chat_id, dated in grouped.items():
        dated.sort(key=lambda item: (item[0], item[1].record_index))
        offset_index_by_chat[chat_id] = OffsetIndex(
            timestamps_us=tuple(i[0] for i in dated),
            records=tuple(i[1] for i in dated),
        )

    return _put_cached_source(..., offset_index_by_chat=offset_index_by_chat)
```

Queries were changed to use `bisect` binary search:

```python
matched_start = bisect_left(index.timestamps_us, start_us)
matched_end   = bisect_left(index.timestamps_us, end_us)
page = list(index.records[matched_start + offset : matched_start + page_end])
```

We also removed `import sqlite3`, `import weakref`, the `index_lock` lock, and `except sqlite3.Error`.

**Cost**: we gave up SQLite's composite index and SQL expressiveness, replacing them with manual sorting + binary search. Functionally equivalent and comparable in performance, but this was a **workaround forced by the false positive, not the original optimal design**.

## 7. Verification

- Functional correctness: 46 tests passing, full suite 128 passed + 24 subtests, zero regressions.
- M8ven re-scan (commit `60e956f`, analyzer 113, 2026-12-03): `code = 100`, findings `17 pass / 0 warn / 0 fail`, Tool declarations check passed.

## 8. Request

We ask M8ven to correct its static-analysis rule:

**DDL/DML on `sqlite3.connect(":memory:")` (or other in-memory databases such as DuckDB in-memory or pandas DataFrames) should not be classified as a "write/delete/exec" side effect; such operations have zero persistent side effects and remain semantically read-only.**

More generally: classifying a "write side effect" should distinguish between **persistent writes (disk / network / external state)** and **in-process memory operations**; only the former violates a read-only annotation.
