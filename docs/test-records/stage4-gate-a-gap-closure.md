# Stage 4 Gate A — gap closure: manifest lag & ingestion-error semantics

**Date:** 2026-12-14 (second run) · **Version:** evidence-mcp 0.1.0, chat-audit-mcp 0.5.0
**Environment:** Python 3.15.2, pytest 9.2.0, hypothesis 6.173.2, ruff 0.14.x, Windows

## What was validated

Follow-up to `stage4-gate-a-rag-fts5.md`, closing the two honest gaps the
first run left open. Frozen tech-stack decision applied: no new runtime
dependency, no core-package change; Ruff added as a dev tool (12 style issues
auto-fixed in the validation module; 3 unsafe suggestions intentionally kept
to stay byte-consistent with `evidence_mcp.contract`'s timestamp idiom).

1. **Document-level index lag (source manifest).** `RagFts5Adapter` gained
   `source_manifest` (source-declared doc ids; a watermark is the same idea).
   The source gate is now two-level: namespace (declared ⊆ indexed) AND
   document (manifest ⊆ index contents). Three states:
   - manifest lags index (12 declared vs 10 indexed) ⇒ `source_exhausted=False`,
     `manifest-missing:2` in basis refs, ABSENT verdict INDETERMINATE;
   - **no manifest ⇒ `source_exhausted=None`** — namespace coverage alone is
     explicitly NOT proof, per the review boundary;
   - reconciled manifest ⇒ `True` (the complete/ABSENT control still passes).
2. **Ingestion-error semantics (not just non-zero).** With `record_errors=2`
   the verdict is `RECORD_ERRORS`, and the ABSENT judgment stays INDETERMINATE
   **even when `adapt_completeness` is deliberately fed `parse_errors=0`**.
   The guard is in the five-gate assessment itself (`can_verify` requires a
   COMPLETE assessment), not in the caller's honesty — existing ERC rules,
   no new standard.
3. **Ruff** introduced as dev tool for the validation module only; the two
   published packages are untouched (pyproject dev-extra declaration deferred
   to the Gate B task package).

## Results

| Check | Result |
| --- | --- |
| `validation/rag-fts5/test_rag_fts5.py` | **12 passed in 1.35s** (was 9 → +3 gap tests) |
| Public `run_standard_suite(adapter, req)` | **PASS 32/32** (unchanged) |
| Doc-level lag (12 vs 10) | `source_exhausted=False`, `manifest-missing:2` ref, ERC **INDETERMINATE** |
| No manifest | `source_exhausted=None` → `SOURCE_SCAN_INCOMPLETE`, not complete |
| Ingestion errors + beautified ERC input | `RECORD_ERRORS`, coverage stays `DECLARED_ONLY`, **INDETERMINATE** |
| Complete/ABSENT control branches | still COMPLETE / SATISFIED (with manifest now required) |
| `packages/evidence-mcp/tests/` regression | **163 passed + 55 subtests** |
| Ruff on `validation/rag-fts5/` | clean after safe fixes (3 unsafe kept by design) |

## Behavior change vs first run

`source_exhausted` is now tri-state and stricter: adapters that want a
`COMPLETE` verdict must reconcile a source manifest. The first run's control
tests were updated to pass `_ALL_DOCS` explicitly — which is itself the point:
completeness now requires document-level proof, not just namespace coverage.

## What this does not lock in

Same boundaries as the first Gate A record (first-party, no real vector
backend, Gate B/C pending). Pydantic consumer-simulation is approved for
Gate B only and was not used here.

## Reproduce

```bash
pip install pytest hypothesis ruff
pip install -e ./packages/evidence-mcp
python -m pytest validation/rag-fts5/test_rag_fts5.py -q
python -m ruff check validation/rag-fts5/
```
