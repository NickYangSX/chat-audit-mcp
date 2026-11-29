# Issue #8 test record

Date: 2026-11-29 (Asia/Shanghai)

## Environment

- Python: 3.15.2
- Platform: Windows
- Fixtures: synthetic only; no real chat export or message content was used.

## Commands and results

```powershell
python -m unittest discover tests
```

```text
Ran 26 tests in 1.304s
OK
```

```powershell
python -m compileall -q src tests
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

## Issue #8 coverage

- Auto detection selects the QQ CSV/JSON/JSONL and Telegram JSON adapters. Ambiguous and unsupported formats return structured errors instead of silently selecting a parser.
- Telegram Desktop multi-chat fixtures verify discovery, per-chat filtering and coverage, half-open time bounds, continuation pages, duplicate IDs, and parser-derived IDs without body hashing.
- Truncated Telegram JSON is not reported as EOF. A malformed row in another chat does not block a complete query for the selected chat.
- The no-network regression test exercises auto detection and multi-chat discovery while monitoring network and local write audit events.

The full local test output includes audit metadata and warning lines from synthetic fixtures; those dynamic values are intentionally omitted here. The test runner exit code was 0.

