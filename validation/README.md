# validation/ — protocol validation and experiments

Development and validation material for `evidence-mcp`. **Not part of either
published package** (`chat-audit-mcp`, `evidence-mcp`): it is not installed from
PyPI, adds no runtime dependency, and is not required to use the protocol.

## Status

| Gate | Directory | Question | Status |
| --- | --- | --- | --- |
| Gate A | [`rag-fts5/`](rag-fts5/README.md) | Can a non-chat retrieval system (SQLite FTS5, Top-K) honestly report incomplete retrieval instead of turning it into certainty? | **Complete** — technical feasibility demonstrated; not Gate B/C |
| Gate B | [`gate-b/`](gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) | Can someone who has never seen this repository implement `EvidenceAdapter` from the public docs alone? | **Complete (first external pass recorded; open for additional implementers)** — Run 1: PASS 32/32 + 5/5 with 9 doc findings (RT-2-1…RT-2-9); ledger in [`gate-b/RUNS.md`](gate-b/RUNS.md) |
| Red team | [`red-team/`](red-team/README.md) | Do deliberately dishonest adapters get rejected by the conformance suite? | **Complete** — malformed overclaims rejected (RT07) and bounds-as-proof refused (RT06); a coherent liar (RT01–RT05) passes the suite by design and is falsifiable via `basis_refs` by a source-access verifier |
| Blind-LLM implementer | [`blind-llm/`](blind-llm/README.md) | Can an implementer given only the public docs build a conformant adapter, and where do the docs fail to decide? | **Run 1 complete** — 32/32 pass with honest gate facts; 9 ambiguity notes (7 actionable) in [`blind-llm/AMBIGUITY_LOG.md`](blind-llm/AMBIGUITY_LOG.md); **not Gate B** (that needs a human external implementer) |
| Citation & scope-status audit (C-lite) | [`citation-audit/README.md`](citation-audit/README.md) | Can existing `[FACT]` / `[INFERENCE]` citation rules be checked by a deterministic structural checker over a complete paginated query? | **Implemented** — 26/26 focused tests pass (fixed fixtures, adversarial red team, and real `get_messages_by_range` integration); local structural checker, no protocol or package change |
| Bounded claims | [`bounded-claims/README.md`](bounded-claims/README.md) | Which count claims follow from a conservative interval over distinct matching entities? | **Experimental prototype** — 32 focused tests pass; finite upper bounds require caller-declared verified-complete inventory; no protocol or package change |
| Evidence freshness | [`freshness/README.md`](freshness/README.md) | Is evidence temporally applicable to an explicit requested as-of time under an explicit max-age policy? | **Experimental prototype** — 19 focused tests pass; separates coverage from freshness; missing policy or timestamps stay unknown; no system clock or protocol change |
| Multi-source reconciliation | [`multi-source/README.md`](multi-source/README.md) | Can source scope, identity, and conflicting assertions be combined without overstating independence or completeness? | **Experimental prototype** — 27 focused tests pass; local schema and 288-state decision matrix; real dual-export smoke complete on authorized local NTQQ data ([`DUAL_EXPORT_SMOKE.md`](multi-source/DUAL_EXPORT_SMOKE.md)); no protocol change |
| Cross-language verification | [`crosslang/`](crosslang/README.md) | Can the wire rules be reimplemented from a language-neutral spec alone, in 8 languages, without reading the library? | **Community cross-check recorded** — 247 gate vectors × 8 languages 1976/1976, 12 adapter scenarios 96/96; **not official test vectors, not a Gate B run, `erc/` not covered** |

### What exists in `gate-b/`

- [`INDEPENDENT_IMPLEMENTER_TASK.md`](gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) —
  the task statement handed to an external implementer. It gives
  specifications, not solutions.
- [`RUNS.md`](gate-b/RUNS.md) — the run ledger: each completed external run,
  plus maintainer-side verification reproductions (which never count as
  additional independent runs). The channel stays open with no deadline.
- [`run1/`](gate-b/run1/) — the first external implementer's submission
  (2026-12-29, PASS 32/32 + 5/5, 9 findings), archived verbatim from the
  author's gist.
- [`handout/`](gate-b/handout/) — a verbatim snapshot of the standalone
  distribution gist (entry card, bilingual task statement, public-docs
  mirror, clarifications, reproduction record) as distributed to the Run-1
  implementer.
- [`pydantic_consumer.py`](gate-b/pydantic_consumer.py) and
  [`test_pydantic_consumer.py`](gate-b/test_pydantic_consumer.py) — preparation
  artifacts: a Pydantic consumer that parses the wire shape without importing
  `evidence_mcp`. They simulate a consumer; they are **not** a substitute for a
  real external implementer.

### What exists in `rag-fts5/`

- [`README.md`](rag-fts5/README.md) — the Gate A question, gate mapping, and
  recorded run.
- `rag_fts5_adapter.py`, `test_rag_fts5.py` — an `EvidenceAdapter` over a
  SQLite FTS5 index that imports only the public `evidence_mcp` API and the
  standard library.

### What exists in `red-team/`

- [`README.md`](red-team/README.md) — the attack/result matrix, reproduction
  steps, and explicit limitations.
- `malicious_adapters.py` — eight adapters (one lie each, plus an honest
  control) over in-memory sources with recorded ground truth.
- `verifier_replay.py`, `test_red_team.py` — the demonstration that
  `basis_refs` let a verifier with source access falsify every coherent lie
  in the catalog.

### What exists in `blind-llm/`

- [`README.md`](blind-llm/README.md) — the run-1 question, procedure,
  results, and limitations (explicitly **not** Gate B).
- [`TASK.md`](blind-llm/TASK.md), `messages.jsonl` — the fixed task handout
  and its ground-truthed JSONL source.
- `run1/` — the isolated LLM implementer's adapter and report, archived
  verbatim.
- `AMBIGUITY_LOG.md`, `test_blind_llm.py` — the extracted doc-ambiguity
  ledger (7 actionable gaps, including a `contract.md` example bug) and the
  independent verification suite.

### What exists in `citation-audit/`

- [`README.md`](citation-audit/README.md) — supported grammar, CLI usage,
  report statuses, privacy boundary, fixture coverage, and limitations.
- `citation_audit.py` — standard-library-only local checker and CLI.
- `fixtures/cases.json`, `test_citation_audit.py` — fixed synthetic cases and
  pytest checks for citation findings, pagination, digests, and scope hints.
- `fixtures/tool-shaped-multipage-input.json`, `test_red_team_citation_audit.py`,
  `fixtures/qq-tool-integration.json`, `test_server_integration.py` —
  tool-shaped multi-page input, adversarial fail-closed cases, and an
  in-process integration against real `get_messages_by_range` responses.
- [`SPEC.md`](citation-audit/SPEC.md) — the binding C-lite specification.

### What exists in `bounded-claims/`

- [`SPEC.md`](bounded-claims/SPEC.md) — local experiment rules for lower and
  upper bounds, count-claim judgments, and the source-verification boundary.
- `bounded_claims.py`, `fixtures/cases.json`, `test_bounded_claims.py` — pure
  interval evaluator with fixed cases for thresholds, unknown upper bounds,
  duplicate identities, and fail-closed input validation.

### What exists in `freshness/`

- [`SPEC.md`](freshness/SPEC.md) — explicit timestamp and max-age semantics,
  including the distinction between coverage and freshness.
- `freshness.py`, `fixtures/cases.json`, `test_freshness.py` — pure evaluator
  for temporal applicability with fixed boundary, missing-input, and timezone
  cases; it does not read referenced source material.

### What exists in `multi-source/`

- [`SPEC.md`](multi-source/SPEC.md) — experimental field semantics, three pure
  functions, the finite decision table, properties, and proof boundary.
- `multi_source.py`, `fixtures/case.schema.json`, `fixtures/cases.json`,
  `test_multi_source.py` — schema-checked cases, conflict reporting, and
  generated table/property tests. [`DUAL_EXPORT_SMOKE.md`](multi-source/DUAL_EXPORT_SMOKE.md)
  and `dual_export_smoke.py` record the completed real dual-export smoke.

### What exists in `crosslang/`

Archived verbatim from the external implementer's fork branch
`286197767/chat-audit-mcp@validation/crosslang-v012` (2026-12-30). It is a
**community cross-check, not official test vectors**: it does not extend the
frozen contract, and the seven non-Python implementations are LLM-written and
were not line-by-line human-audited, so this is **not** a second human
independent implementer for Gate B.

- [`README.md`](crosslang/README.md) — baseline, results table, reproduce
  command, and the contributor's own scope/disclosure section.
- `SPEC.md` — the contributor's language-neutral **Wire v0.2** spec (adds
  `deficiencies`). It is the implementer's own document, **not** a
  repo-normative specification; where it disagrees with
  `packages/evidence-mcp/docs/`, the frozen docs win.
- `FINDINGS-V012.md`, `results/` — the recorded run (per-language JSON plus
  `report.json`).
- `vectors/` (247 gate vectors + 12 serial-capture scenarios, `a-07.csv`
  intentionally absent), `adapters/<lang>/` (Python, TypeScript, Java, C#, Go,
  Rust, C, C++), `harness.py` — inputs, implementations, and the comparison
  harness.
- **Not a pytest suite**: CI does not collect this directory. Reproduce with
  `cd validation/crosslang && python harness.py`, which needs all eight
  toolchains and **rewrites `results/`**. The Python baseline resolves
  `packages/evidence-mcp/src` from this repository, so no `pip install` is
  needed for it.
- Maintainer-side reproduction (does not count as an additional run): the
  Python baseline was re-run against the current `packages/evidence-mcp/src`
  and reproduced all 259 archived results byte-for-byte.
- Open points from this run are logged as RT-3-1…RT-3-5 in
  [`blind-llm/AMBIGUITY_LOG.md`](blind-llm/AMBIGUITY_LOG.md).

## How to run

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pip install hypothesis pydantic jsonschema
python -m pytest validation/ -q
python -m pytest validation/citation-audit -q
python -m pytest validation/bounded-claims -q
python -m pytest validation/freshness -q
python -m pytest validation/multi-source -q
```

## Ground rules for every experiment recorded here

1. **Question first.** State what the experiment is trying to find out.
2. **Reproducible procedure.** Record the command, environment and inputs.
3. **Actual results.** Report what happened, not what was expected.
4. **Explicit limitations.** Say what the experiment does not prove.
5. **No status upgrades without an artifact.** A gate is only "complete" when
   the artifact that proves it is in this directory. Planned work is listed as
   "Not started" and gets no placeholder directory before results exist.
