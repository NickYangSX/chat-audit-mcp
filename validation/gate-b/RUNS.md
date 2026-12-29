# Gate B — run ledger

Gate B's threshold is met when **an actual external implementer** finishes
sections 3–5 of [`INDEPENDENT_IMPLEMENTER_TASK.md`](INDEPENDENT_IMPLEMENTER_TASK.md).
Crossing that threshold does **not** close the channel: every additional
independent run is recorded here as further evidence that the public docs
are portable for more than one person. There is no deadline — reports
submitted over winter break (or later) simply become the next run number.

| Run | Implementer | Date | Result | Findings | Report |
|-----|-------------|------|--------|----------|--------|
| 1 | [286197767](https://github.com/286197767) (external, via Help Wanted) | 2026-12-29 | PASS 32/32 + 5/5 (suite 0.1.0) | 9 → RT-2-1…RT-2-9 in [`../blind-llm/AMBIGUITY_LOG.md`](../blind-llm/AMBIGUITY_LOG.md) | [gist](https://gist.github.com/286197767/e0b5ccfd420fca15685e4fb808e5ac23); archived verbatim in [`run1/`](run1/) |

## Verification reproductions (not additional runs)

Maintainer-side reproductions are recorded for transparency but never count
as additional independent runs — they re-execute the author's code and only
add environment diversity.

| Verified | Verifier | Environment | Result |
|----------|----------|-------------|--------|
| Run 1 | maintainer | Python 3.15.2 · evidence-mcp 0.1.0 · Windows 11 | PASS 32/32 + 5/5; six-scenario behavior identical to the report; exit 0 |

## Notes on Run 1

- Independence is **attested**, not proven: the implementer reports having
  read only the public handout documents and never this repository's source.
  The nine genuine "had to guess" findings are themselves the strongest
  evidence of a docs-only implementation — they are exactly the output §5
  asks for.
- The implementer's conclusion wording respected the structural-conformance
  boundary (see RT-2-6): "passed the structural conformance suite (32/32);
  gate-mapping honesty self-attested by the accompanying report." No
  overclaim was made, including for the zero-result power-outage window
  (correctly reported as `scope_coverage_unproven`, not ABSENT support).
- The run was conducted against the standalone handout gist (entry card,
  bilingual task statement, verbatim public-docs mirror, clarifications,
  reproduction record); the snapshot as distributed is archived in
  [`handout/`](handout/). The handout's `REPRODUCTION_RECORD.md` already
  documents three earlier AI-only blind implementations (Codex ×2,
  DeepSeek); AI runs do not count toward Gate B's human-implementer
  threshold, so Run 1 above is the first qualifying pass.

## For future implementers

Gate B has passed its threshold with the first external implementer, but
the channel stays open with no deadline. If you run sections 3–5 over the
break, submit per §5: your report is recorded here as Run 2, 3, … and your
ambiguity notes feed the AMBIGUITY_LOG with their own run ids.
