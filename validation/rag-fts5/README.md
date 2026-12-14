# Stage 4 / Gate A — RAG retrieval completeness validation

**Status: technical feasibility demonstrated. This is NOT Gate B/C.**

This directory asks one question of the EBC contract, on a domain that is not
chat logs:

> Can a retrieval system silently turn an incomplete retrieval into a
> certainty? Specifically: does finishing a Top-K search, or getting zero
> hits, licence a claim that a record is absent?

The answer this validation demonstrates: **no — when the adapter reports its
gate facts honestly, EBC blocks the over-claim.**

## What is here

- `rag_fts5_adapter.py` — an `EvidenceAdapter` over a SQLite FTS5 index.
  It imports **only** the public `evidence_mcp` API plus the Python standard
  library. It does not import `chat_audit_mcp`, does not touch
  `evidence_mcp` internals, and required no changes to either package.
- `test_rag_fts5.py` — the Gate A validation suite (pytest + Hypothesis).

## The five gates, mapped to retrieval facts

| EBC gate | Retrieval fact | Honest-when-unknown rule |
| --- | --- | --- |
| `source_exhausted` | namespace level: every declared namespace indexed; document level: source-declared manifest (doc ids) reconciles with ids the index actually holds | namespace coverage alone proves nothing — no manifest ⇒ `None`; manifest lags index ⇒ `False` |
| `record_errors` | document/chunk parse failures during ingestion | unknown stays `None`, never `0` |
| `scope_coverage_proven` | requested namespace is indexed and the declared timestamp range contains the full `[start, end)` request; basis refs name the snapshot and range | an out-of-range request is `False`; a missing declared range is `None` |
| `results_exhausted` | matched count fits within Top-K | no exact count (ANN) ⇒ `None` |
| `cap_has_more` | Top-K truncated a larger match set | no count ⇒ `None` (`result_limit_unknown`), not `False` |

`EvidenceRequest.max_messages` carries Top-K; `query_filters` carries the FTS5
query (`q:`) and optional namespace (`namespace:`). No new public type was
needed — the cross-domain reuse is real, not a special case.

## What the tests prove

1. **Public conformance:** the adapter passes `run_standard_suite` — 32/32
   checks, suite 0.1.0. Third parties can validate against the same standard.
2. **Top-K truncation ≠ complete:** 10 matches with Top-K=3 yields
   `results_exhausted=False`, `cap_has_more=True`, category
   `result_limit_reached`, `complete=False`. The truncation is checkable
   (`matched:10` in `basis_refs`).
3. **Zero hits ≠ absent (the core claim):** a miss in a namespace that is
   declared but never indexed is judged `INDETERMINATE` by the real ERC
   judgment path — never `SATISFIED`. The system cannot say "absent" about a
   scope it never scanned.
4. **Contrast control:** when every gate is genuinely satisfied (fully
   indexed, exact count, zero hits in a proven scope), the *same* judge returns
   `SATISFIED`. EBC is not an "always say no" device — it permits the ABSENT
   claim exactly when evidence supports it.
5. **Unknown is never upgraded:** a Hypothesis property test covers all
   `4^4 × 7` gate combinations and asserts `complete=True` only when all five
   gates pass; a metamorphic test confirms weakening any gate never
   strengthens the verdict; a monotonicity test confirms Top-K arithmetic.
6. **Approximate retrieval:** `ann_mode` (no exact match count) keeps the cap
   gate `None` → basis `result_limit_unknown` → not complete.
7. **Document-level index lag:** a source manifest declaring 12 docs against
   an index of 10 fails the source gate (`manifest-missing:2` in basis refs)
   and blocks the ABSENT verdict, even though every declared namespace is
   indexed. A missing manifest leaves `source_exhausted=None`: namespace
   coverage alone never proves the source.
8. **Ingestion errors are a semantic block:** with `record_errors>0` the
   assessment is `RECORD_ERRORS` and the ABSENT verdict stays INDETERMINATE —
   even when the ERC layer is deliberately fed beautified inputs
   (`parse_errors=0`). The guard lives in the five-gate assessment, not in
   the caller's honesty.
9. **Declared time range gates scope:** partial or out-of-range requests fail
   the scope gate, and a missing declared range leaves it unknown. A zero-hit
   request outside the index's declared range is judged `INDETERMINATE`.

## What this does NOT prove

- It does not prove EBC works for **real** vector search (pgvector/ANN) — that
  is `ann_mode`'s simplified stand-in, and pgvector is deliberately deferred.
- It does not prove anything about embedding quality, relevance ranking, or
  whether the query is semantically adequate.
- It is a **first-party** implementation by the project owner. It demonstrates
  the contract is *usable* cross-domain, not that an independent developer can
  implement it from the docs alone. **That is Gate B**, and it is the stage-4
  final acceptance target.
- No PR, external review, or third-party integration exists yet — that is
  Gate C.

## Reproduce

```bash
pip install pytest hypothesis ruff
pip install -e ./packages/evidence-mcp
python -m pytest validation/rag-fts5/test_rag_fts5.py -q
# 15 passed
python -m ruff check validation/rag-fts5/
```

Environment used for the recorded run: Python 3.15.2, pytest 9.2.0,
hypothesis 6.173.2, ruff (latest), evidence-mcp 0.1.0 (local source).
