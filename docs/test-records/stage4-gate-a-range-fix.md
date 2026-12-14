# 2026-12-14 — Gate A declared-range scope fix

Follow-up to the open Gate A finding recorded in
[stage4-gate-b-preparation.md](stage4-gate-b-preparation.md):
`RagFts5Adapter` previously ignored its declared timestamp range when setting
`scope_coverage_proven`.

## Fix

The adapter now proves timestamp scope only when both conditions hold:

- the requested namespace is indexed (or every declared namespace is indexed
  for an all-namespace request); and
- the declared half-open range fully contains the request's `[start, end)`.

A declared range that does not contain the full request produces
`scope_coverage_proven=False`. If no range is declared, the gate stays `None`.
The declared range is also included in `basis_refs` when supplied.

Regression coverage includes zero hits outside the declared range (ERC verdict
`INDETERMINATE`), partially overlapping requests, a request beginning at the
exclusive end, and a missing declared range.

## Verification

| Check | Result |
| --- | --- |
| `python -m pytest validation/rag-fts5/test_rag_fts5.py -q` | **15 passed** |
| `python -m pytest validation/ -q` | **35 passed** |
| `python -m ruff check validation/rag-fts5/` | **All checks passed** |
| `python -m unittest discover tests` | **358 tests passed** |
| `python -m unittest discover tests` from `packages/evidence-mcp/` | **102 tests passed** |

The portable `evidence-mcp` package and its contract were not changed.
