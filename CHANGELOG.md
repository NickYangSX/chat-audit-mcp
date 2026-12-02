# Changelog

## 0.1.2 — 2026-12-02

- Declare all four MCP tool-annotation hints on both tools: read-only,
  non-destructive, idempotent, and open-world.
- Add name-based tool discovery tests covering both registered tools.

## 0.1.1 — 2026-11-30

- Validate parser declarations while building the registry; invalid streaming or
  byte-offset capabilities now fail during import/registration.
- Use one computed page boundary for SQLite offset-index selection and response
  paging.
- Clarify that `records_scanned_this_call` on a cache miss describes the full
  index-building scan, while `indexed_records_read_this_call` describes page
  rereads.
- Include QQ JSONL/NDJSON streaming and metadata-only byte-offset indexing, the
  adapter conformance suite, and its synthetic benchmark.
