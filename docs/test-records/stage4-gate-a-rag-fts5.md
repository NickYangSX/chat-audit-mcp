# Stage 4 / Gate A — RAG retrieval completeness validation (SQLite FTS5)

**Date:** 2026-12-14 · **Version:** evidence-mcp 0.1.0, chat-audit-mcp 0.5.0
**Environment:** Python 3.15.2, pytest 9.2.0, hypothesis 6.173.2, Windows

## What was validated

Stage 4 is cross-domain independent validation. Gate A asks whether EBC's
completeness semantics hold on a non-chat domain — vector/Top-K retrieval —
and specifically whether the contract blocks the two over-claims that matter:
"Top-K finished ⇒ retrieval complete" and "zero hits ⇒ record absent".

Added under `validation/rag-fts5/` (NOT part of either published package):

1. **`rag_fts5_adapter.py`** — an `EvidenceAdapter` over a SQLite FTS5 index.
   Third-party-style: imports only the public `evidence_mcp` API + stdlib;
   no `chat_audit_mcp` import, no `evidence_mcp` internals, no changes to
   either package. Five gates mapped to observable retrieval facts:
   declared-vs-indexed namespaces → source/scope; exact match count →
   results/cap; ingestion errors → record_errors. `EvidenceRequest.max_messages`
   carries Top-K; no new public type was needed.
2. **`test_rag_fts5.py`** — 9 tests including a Hypothesis property test over
   all `4^4 × 7` gate combinations (unknown never upgraded), a metamorphic
   weakening check, a Top-K monotonicity property, and both ERC judgment
   branches through the real `run_judgment` path.

## Results

| Check | Result |
| --- | --- |
| `validation/rag-fts5/test_rag_fts5.py` | **9 passed in 1.63s** |
| Public `run_standard_suite(adapter, req)` | **PASS 32/32** (suite 0.1.0) |
| Top-K truncation (10 matches, K=3) | `result_limit_reached`, `complete=False`, `matched:10` in basis refs |
| Zero hits, declared-but-unindexed namespace | ERC **INDETERMINATE** (never SATISFIED) |
| Zero hits, fully indexed + exact count (control) | ERC **SATISFIED** (ABSENT permitted when evidence suffices) |
| `ann_mode` (no exact count) | cap `None`, basis `result_limit_unknown`, not complete |
| `sys.modules` third-party check | no `chat_audit_mcp` entry |

## What this locks in / does not lock in

- Locks in: the portable contract's gate semantics are domain-neutral and
  demonstrably prevent incomplete retrieval from being reported complete or
  absent, on real judgment code — not just on hand-written booleans.
- Does **not** lock in: real pgvector/ANN behavior (`ann_mode` is a simplified
  stand-in), embedding/relevance quality, or independent implementability.
- This is a **first-party** validation. Gate B (external developer implements
  from public docs alone) and Gate C (external feedback/PR) are not done.
  Per the stage-4 plan, **Gate B is the final acceptance target**.

## Reproduce

```bash
pip install pytest hypothesis
pip install -e ./packages/evidence-mcp
python -m pytest validation/rag-fts5/test_rag_fts5.py -q
```
