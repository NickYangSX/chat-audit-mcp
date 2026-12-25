# Development and tests

CI uses `pytest` as the official test entry point (contract, conformance and determinism tests execute under pytest). `evidence-mcp` is published on PyPI and installed automatically with the main package; for a local checkout:

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q
cd packages/evidence-mcp && python -m pytest tests -q
```

The standard-library `python -m unittest discover tests` entry also works; the two gauges are not directly comparable. Coverage includes trust-gate negative/honesty regressions (contract invariants I1–I11), out-of-band confirmation proof chain, multi-source profiling, parser conformance, ERC judgment and receipts, plus the bilingual anti-deletion assertion, real subprocess stdio handshake and soft-start tests.

Latest results and unedited raw output: [test-record index](test-records/README.md) (as of 2026-12-14: 358 passed main, 102 passed subpackage, 35 passed Stage 4 validation). Stage 4 validation under `validation/` is not part of either published package; install `pytest hypothesis pydantic jsonschema` and run `python -m pytest validation/ -q` to exercise it.

Synthetic fixtures cover QQ CSV/JSON/JSONL, Telegram JSON auto-detection and multi-conversation, ambiguous formats, truncated files, bad rows, duplicate IDs, per-conversation insufficient time coverage, paged continuation and result truncation.
