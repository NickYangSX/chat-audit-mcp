# Blind-LLM implementer — can the docs carry an adapter alone?

**Question.** Can an implementer who has never seen this repository —
here: an isolated LLM agent given *only* the four public documents —
implement a conformant `EvidenceAdapter`, and where do the docs fail to
decide things for them?

**Answer, recorded below.** **Yes for conformance**: the blind adapter
passed the public suite **32/32** on its first submission, with honest gate
facts against a fixture whose ground truth we control. **But not without
guessing**: the implementer recorded **9 ambiguity notes**; seven are
actionable doc gaps (see [`AMBIGUITY_LOG.md`](AMBIGUITY_LOG.md)), including
one outright example bug in `contract.md` (`declared_*` populated from the
request bounds). The contract is implementable from the docs; the docs are
not yet self-sufficient.

**This is not Gate B.** Gate B requires a human external implementer
([`../gate-b/INDEPENDENT_IMPLEMENTER_TASK.md`](../gate-b/INDEPENDENT_IMPLEMENTER_TASK.md)
stays **not completed**). An LLM agent from the same model family as this
repository's co-developer is a weaker independence signal — see
Limitations.

## Procedure (run 1, 2026-12-27)

1. **Fixed source.** [`messages.jsonl`](messages.jsonl): 20 lines — 16
   valid records strictly inside `[2026-03-05, 2026-03-20)`, 1 corrupt line
   (not JSON, timestamp unrecoverable), 3 outside (one before, one exactly
   on the end boundary — half-open exclusion is testable, one after).
   Ground truth verified at generation time and pinned in
   [`test_blind_llm.py`](test_blind_llm.py).
2. **Isolation.** A fresh LLM agent received only [`TASK.md`](TASK.md)
   (mirroring the Gate B task statement, plus the fixed source and a
   concrete acceptance command). Hard rules: read only the four public
   documents (`contract.md`, `conformance.md`, `evidence-bundle.schema.json`,
   package `README.md`); no repository browsing; no reading package source;
   running the installed public API is allowed, reading it is not.
3. **Blind implementation.** The agent produced
   [`run1/blind_adapter.py`](run1/blind_adapter.py) and
   [`run1/REPORT.md`](run1/REPORT.md) (verbatim, unedited).
4. **Independent verification.** We re-ran everything ourselves; the
   agent's claims were reproduced, not trusted (see Results).

## Results (actual, reproduced by us)

| Check | Result |
| --- | --- |
| Public suite (`run_standard_suite`) | **PASS 32/32 (suite 0.1.0)** — reproduced |
| `record_errors` vs ground truth | `1` = the corrupt line, counted, not dropped |
| Half-open boundary | record at `2026-03-20T00:00:00Z` correctly excluded; `observed_last = 2026-03-19T23:59:59Z` |
| `scope_coverage_proven` | honestly `None` (corrupt line's scope is unknowable) — unknown was **not** coerced |
| Verdict | `record_errors` → PARTIAL; no laundered COMPLETE |
| Determinism | two calls return equal bundles |
| Ambiguity notes | **9**, of which 7 actionable (see [`AMBIGUITY_LOG.md`](AMBIGUITY_LOG.md)) |

The most interesting honest behavior: the implementer counted the corrupt
line as a *relevant* error precisely because its timestamp is unrecoverable
("I cannot prove it lies outside the window") — the conservative direction
— and simultaneously refused to claim coverage, keeping the verdict partial.
That is exactly the conservative asymmetry the contract is trying to teach;
the docs conveyed the *principle*, but not the *rules* (RT-1-1, RT-1-2),
which is why the notes matter more than the pass.

## Reproduction

Environment: Windows 11, Python 3.15.2, pytest 9.2.0, `evidence-mcp` from
`packages/evidence-mcp` via `sys.path`, 2026-12-27.

```bash
python -m pip install pytest
python -m pytest validation/blind-llm/ -q    # 6 passed (verification of run 1)
python -m pytest validation/ -q              # 56 passed
```

The archived `run1/blind_adapter.py` is loaded by the verification tests
with the fixture path passed explicitly; its own default path resolves
relative to its module location, as the task specified.

## Limitations — what this run does not prove

1. **Not Gate B.** The implementer is an LLM, and one from the same model
   family that co-developed this repository; it had no conversation context
   and no repository access, but shared training priors are possible. A
   human external implementer remains the required signal.
2. **One run, one source, one sample.** No statistical claim about "LLMs
   can implement this". A different run might fail; that would also be a
   finding.
3. **Isolation is enforced by instruction, not sandbox.** The agent was
   told not to read the repository; we did not run it in a filesystem
   jail. Its output shows no sign of repository knowledge (imports are
   stdlib + public API only), but this is verification, not proof.
4. **The task was authored by the repository.** TASK.md's phrasing
   (including the acceptance command) already steers toward success; a
   colder hand-off could fail differently.
5. **Doc clarifications are prose-only.** RT-1-1 through RT-1-7 were fixed in
   `6b562f1` (`contract.md` / `conformance.md`), without changing normative
   rules, the wire schema, or the version. RT-1-8/RT-1-9 stay adapter-owned;
   see [`AMBIGUITY_LOG.md`](AMBIGUITY_LOG.md) for per-entry status.
