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

## How to run

```bash
python -m pip install pytest hypothesis pydantic jsonschema
python -m pip install -e ./packages/evidence-mcp
python -m pytest validation/ -q
```

## Ground rules for every experiment recorded here

1. **Question first.** State what the experiment is trying to find out.
2. **Reproducible procedure.** Record the command, environment and inputs.
3. **Actual results.** Report what happened, not what was expected.
4. **Explicit limitations.** Say what the experiment does not prove.
5. **No status upgrades without an artifact.** A gate is only "complete" when
   the artifact that proves it is in this directory. Planned work is listed as
   "Not started" and gets no placeholder directory before results exist.
