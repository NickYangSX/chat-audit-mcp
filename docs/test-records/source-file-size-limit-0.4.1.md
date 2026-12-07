# Whole-document JSON size limit — 2026-12-07 — v0.4.1

## Purpose

Verify the pre-parse file-size guard for Telegram JSON and QQ whole-document
JSON, including its configured threshold, discovery/query errors, boundary
behavior, and the unaffected QQ JSONL/NDJSON indexed path.

## Environment

- Python: 3.15.2
- OS: Windows
- Working directory: repository root
- Local source version: 0.4.1 (`PYTHONPATH=src`)

## Results

```
python -m unittest discover tests
Ran 402 tests in 17.463s
OK
```

The suite includes assertions that over-limit inputs are rejected before the
parser runs, a file exactly at the limit is accepted, both QQ JSONL and NDJSON
remain unrestricted, and invalid or configured values are handled explicitly.

## Locked behavior and limits

- Default limit is 134217728 bytes (128 MiB), configurable with
  `CHAT_MAX_SOURCE_FILE_BYTES`.
- Only whole-document Telegram JSON and QQ JSON are limited. QQ JSONL/NDJSON
  retain their streaming/indexed path.
- Oversized queries report `SOURCE_FILE_TOO_LARGE`; discovery reports a clear
  warning and failed status.
- This caps input-file size; it does not guarantee every file below the cap can
  be processed within every machine's available memory.
