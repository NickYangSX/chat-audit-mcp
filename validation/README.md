# validation/ — protocol validation and experiments

Development and validation material for `evidence-mcp`. **Not part of either
published package** (`chat-audit-mcp`, `evidence-mcp`): it is not installed from
PyPI, adds no runtime dependency, and is not required to use the protocol.

## Status

| Gate | Directory | Question | Status |
| --- | --- | --- | --- |
| Gate A | [`rag-fts5/`](rag-fts5/README.md) | Can a non-chat retrieval system (SQLite FTS5, Top-K) honestly report incomplete retrieval instead of turning it into certainty? | **Complete** — technical feasibility demonstrated; not Gate B/C |
| Gate B | [`gate-b/`](gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) | Can someone who has never seen this repository implement `EvidenceAdapter` from the public docs alone? | **Waiting for a real external implementer** — not completed |
| Red team | [`red-team/`](red-team/README.md) | Do deliberately dishonest adapters get rejected by the conformance suite? | **Complete** — malformed overclaims rejected (RT07) and bounds-as-proof refused (RT06); a coherent liar (RT01–RT05) passes the suite by design and is falsifiable via `basis_refs` by a source-access verifier |
| Blind-LLM implementer | [`blind-llm/`](blind-llm/README.md) | Can an implementer given only the public docs build a conformant adapter, and where do the docs fail to decide? | **Run 1 complete** — 32/32 pass with honest gate facts; 9 ambiguity notes (7 actionable) in [`blind-llm/AMBIGUITY_LOG.md`](blind-llm/AMBIGUITY_LOG.md); **not Gate B** (that needs a human external implementer) |
| Citation & scope-status audit (C-lite) | [`citation-audit/README.md`](citation-audit/README.md) | Can existing `[FACT]` / `[INFERENCE]` citation rules be checked by a deterministic structural checker over a complete paginated query? | **Implemented** — 26/26 focused tests pass (fixed fixtures, adversarial red team, and real `get_messages_by_range` integration); local structural checker, no protocol or package change |

### What exists in `gate-b/`

- [`INDEPENDENT_IMPLEMENTER_TASK.md`](gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) —
  the task statement handed to an external implementer. It gives
  specifications, not solutions.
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

## How to run

```bash
python -m pip install pytest hypothesis pydantic jsonschema
python -m pip install -e ./packages/evidence-mcp
python -m pytest validation/ -q
python -m pytest validation/citation-audit -q
```

## Ground rules for every experiment recorded here

1. **Question first.** State what the experiment is trying to find out.
2. **Reproducible procedure.** Record the command, environment and inputs.
3. **Actual results.** Report what happened, not what was expected.
4. **Explicit limitations.** Say what the experiment does not prove.
5. **No status upgrades without an artifact.** A gate is only "complete" when
   the artifact that proves it is in this directory. Planned work is listed as
   "Not started" and gets no placeholder directory before results exist.
