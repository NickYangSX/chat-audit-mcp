# Issue #4 test record

Date: 2026-11-30 (Asia/Shanghai)

## Environment and data

- Python: 3.15.2
- Platform: Windows
- Unit-test fixtures and benchmark data are synthetic. No real chat export or
  message content was used.

## Commands and results

```powershell
python -m unittest discover tests
```

```text
Ran 31 tests in 1.201s
OK
```

```powershell
python -m compileall -q src tests benchmarks
```

```text
passed
```

```powershell
python -m json.tool docs/tool-schemas.json > $null
```

```text
valid JSON
```

## Source-cache benchmark

Reproduce with:

```powershell
python benchmarks/benchmark_source_cache.py --rows 20000
```

Measured on a generated 20,000-row, 2,257,794-byte JSON export:

| Measurement | Result |
| --- | ---: |
| First query, including file hash and parse | 0.7672 s |
| Query against a different time window | 0.0037 s |
| Parser invocations across both queries | 1 |
| Python allocations retained after first query | 27,942,834 bytes |
| Peak Python allocations during first query | 33,406,616 bytes |

The second query reported `parsed_cache_hit: true`; it still re-hashed the
source file. These timings are a local synthetic smoke benchmark, not a
performance guarantee. The retained-memory measurement makes the tradeoff
explicit: source-level reuse avoids re-parsing and copying full result sets,
but the normalized source snapshot remains in process memory for up to 120
seconds. A disk-backed offset index or streaming parser remains a separate
future optimization for exports that exceed available memory.

## Issue #4 coverage

- Repeated queries against different time windows reuse the same parsed source
  snapshot and per-chat timestamp index.
- File-content changes and parser-version changes invalidate the snapshot.
- Returned message pages and observed-coverage metadata cannot mutate the
  cached source state.
- Pagination still binds to the original query, and only the requested page is
  deep-copied for each response.
