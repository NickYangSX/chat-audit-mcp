# Adapter conformance and JSONL index record

Date: 2026-11-30 (Asia/Shanghai)

## Environment

- Python: 3.15.2
- Platform: Windows
- Test and benchmark inputs: synthetic records only; no real chat export was used.

## Verification

```powershell
python -W error::ResourceWarning -m unittest discover tests
```

```text
Ran 43 tests in 1.493s
OK
```

```powershell
python -m compileall -q src tests benchmarks
python -m json.tool docs/tool-schemas.json
```

```text
compileall and JSON schema syntax: OK
```

## 100,000-row JSONL benchmark

Command:

```powershell
python benchmarks/benchmark_jsonl_index.py --rows 100000
```

Observed output:

| Measurement | Result |
| --- | ---: |
| Synthetic source | 100,000 rows / 13,677,780 bytes |
| Index build plus first 25-message page | 4.1589 s |
| Cached query in a different time window, including SHA-256 | 0.0126 s |
| Python allocations peak reported by `tracemalloc` | 11,062,371 bytes |
| SQLite in-memory index pages | 2,850 × 4,096 bytes = 11,673,600 bytes |
| Records scanned while building the index | 100,000 |
| Source records reread for each requested 25-message page | 25 |
| Records reparsed on the cache-hit query | 0 |
| Message-body column in index | No |
| Full-source hash passes per query | 1 |

The 100,000 `records_scanned_this_call` value on the first call represents the
full source scan used to build the index; it does not mean the query returned
100,000 messages. The page reread count is reported separately.

`tracemalloc` reports Python-tracked allocations; the SQLite page count is
reported separately. This benchmark demonstrates the current JSONL path only.
CSV, JSON arrays, and Telegram JSON continue to use parsed-source snapshots.

## Coverage added

- Adapter identity, extension declarations, and streaming/indexing capability
  consistency.
- Import-time registry rejection of adapters with inconsistent or missing
  declared capability methods.
- Normalized contract validation for each bundled parser.
- JSONL streaming, indexed single-row and batch-page rereads, duplicate native
  IDs, malformed/truncated tail rows, and bounded parse-error metadata.
- JSONL time-window filtering, continuation pages, cache reuse across windows,
  and confirmation that indexed storage has no message-body column.
- The full suite also covers strict time boundaries, insufficient file time
  coverage, malformed records, and result limits using synthetic fixtures.
