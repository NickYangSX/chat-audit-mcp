# [F7] Unknown gate facts collapse into confirmed-failure labels in multi-gate assessment

**Status:** open for discussion — **no behavior change requested during the current protocol freeze**.
**Origin:** `validation/blind-llm/AMBIGUITY_LOG.md` RT-2-7 (F7); `validation/gate-b/run1/FEEDBACK.md` F7.
**Characterization test:** `packages/evidence-mcp/tests/test_f7_characterization.py` (22 tests, locked current behavior).

## Observed behavior

Verbatim reproduction from the Gate B run-1 feedback:

```python
from evidence_mcp import EvidenceBundle

result = EvidenceBundle(False, None, None, None, None, ("r",)).assess()
# fetch_status            = "partial"
# completeness_category   = "record_errors"
# completeness_basis      = "record_errors"
# deficiencies            = (
#     "source_scan_incomplete",
#     "record_errors",
#     "scope_coverage_unproven",
#     "result_page_not_exhausted",
#     "result_limit_unknown",
# )
```

Intuition says `source_scan_incomplete` (the first gate fails); the code reports `record_errors`. The reason is the order of operations: `EvidenceBundle.assess()` first downgrades every `None` gate fact to its failing value (`source_exhausted is True`, `record_errors if not None else 1`, `scope_coverage_proven is True`, `results_exhausted is True`), while `cap_has_more` stays tri-state. `assess_completeness()` then picks a single `completeness_category` with `record_errors`-first priority.

## Why this matters

The project's core rule is that unknown evidence stays `None` and is never silently treated as a determined `False`/`0`. Here, four of the five gates lose that distinction at the assessment boundary:

| Gate fact | Unknown (`None`) | Confirmed failure | Resulting `completeness_basis` |
| --- | --- | --- | --- |
| `source_exhausted` | `None` | `False` | `source_scan_incomplete` (both) |
| `record_errors` | `None` | `1` | `record_errors` (both) |
| `scope_coverage_proven` | `None` | `False` | `scope_coverage_unproven` (both) |
| `results_exhausted` | `None` | `False` | `result_page_not_exhausted` (both) |
| `cap_has_more` | `None` | `True` | `result_limit_unknown` vs `result_limit_reached` |

Only the cap gate has an unknown-specific basis label (`BasisLabels.result_limit_unknown`). This is a **vocabulary asymmetry**, not a wire-format defect. A downstream consumer reading `completeness_basis == "record_errors"` cannot tell "we did not measure the error count" from "we found corrupt rows", and therefore cannot decide whether to ask for a re-scan or fix a parser.

Note that the P0 additive field `deficiencies` already preserves every unsatisfied gate in fixed gate order, including `result_limit_unknown`. It does not change the single `completeness_category` or `completeness_basis`, which stay on the existing first-deficiency priority path.

## Scope boundary (important)

- **No code change, wire schema change, or version bump is proposed while the protocol is frozen.**
- `packages/evidence-mcp/tests/test_f7_characterization.py` locks the current observable behavior, including the exact F7 reproduction, the single-gate unknown/confirmed collapse, the multi-gate category priority chain, terminal-status short circuits, and the `IntegrityAssessment.to_dict()` shape. It explicitly documents that these tests are characterization only, not a normative endorsement.
- This issue is a **semantic decision record**, not a bug fix PR.

## Options to decide after the freeze

1. **Vocabulary symmetry**: add unknown-specific basis labels for the other four gates (e.g. `source_scan_unknown`, `record_errors_unknown`, `scope_coverage_unknown`, `result_page_unknown`), keeping `completeness_category` stable.
2. **Document the priority**: treat the current `record_errors`-first priority and `None`-downgrade as normative, document it explicitly in `packages/evidence-mcp/docs/contract.md` and the completeness docs, and state that `deficiencies` is the only field that preserves multi-gate detail.
3. **Promote `deficiencies`**: make the ordered deficiency list the canonical multi-gate signal for downstream consumers, with `completeness_category` as a compatibility summary.

## Acceptance criteria for closing

- [ ] A chosen option is recorded here with its rationale.
- [ ] Corresponding normative prose lands in `packages/evidence-mcp/docs/` (and `validation/blind-llm/AMBIGUITY_LOG.md` RT-2-7 disposition is updated to `fixed` with the commit hash, per the log's maintenance rule).
- [ ] If observable behavior changes, the characterization test is updated in the same commit with the reason recorded; if not, it stays green unchanged.
