# Test record — evidence-mcp P0 refinements: reason code and deficiency list

- Date: 2026-12-29
- Environment: Python 3.15.0 (local), Windows 11 (Git Bash), repository at
  `198781f` + working tree (this change). Test runner: `pytest 9.2.0`.
- Command: `python -m pytest tests packages/evidence-mcp/tests validation -q`
- Result: **629 passed, 126 subtests passed** (126.87s) — 617 from before, no
  regressions, 12 new in `packages/evidence-mcp/tests/erc/test_p0_refinements.py`.
- New-file subset: `python -m pytest tests/erc/test_p0_refinements.py -q`
  → **12 passed**.
- JSON Schema cross-check (`jsonschema`, Draft 2020-12,
  `docs/evidence-mcp.schema.json`): multi-gap output **valid**, complete output
  **valid**, legacy 5-key output without `deficiencies` **valid** (backward
  compatible).

## Why this change exists

An internal review (2026-12-29) found three places where the code said less
than it should, or said it with the wrong word. All three are
"explain precisely what was proven" defects, not judgment defects: the
48-combination enumeration of the five gates and the judge vectors were
re-confirmed unchanged.

## The three P0 changes

### 1. Dedicated reason code for "no witness in a proven-complete scope"

`evaluate_obligations()` used `scope_unproven` for the EXISTENCE_WITNESS
branch where coverage WAS verified and the query WAS complete — the strongest
negative evidence the system can produce, labelled with the code that means
"we could not prove the scope". Machines routing on `reason_code` would
re-query pointlessly.

- `ReasonCode.NO_WITNESS_IN_COMPLETE_SCOPE = "no_witness_in_complete_scope"`
  added to `erc/models.py`, `erc.schema.json` enum, and the reason-code table
  in `docs/erc-p0-plan.md` (8 → 9 values).
- Per `erc-p0-plan.md` §ReasonCode, `RULES_VERSION` / `JUDGE_VERSION` bumped
  `0.1.0` → `0.1.1` (receipts carry them; `_default_judge_provider` only
  replays version-matched receipts, so 0.1.0 receipts now return
  `JUDGE_VERSION_UNAVAILABLE` by design instead of replaying under new rules).
- `scope_unproven` is unchanged for the branches that actually mean it
  (unverified coverage, narrower verified range, unknown query).
- Package version stays 0.1.0 (version bump is a maintainer decision).

### 2. `deficiencies`: all unsatisfied gates, not just the first

`completeness_category` keeps exactly one label (first-deficiency priority,
stable, portable) and could not express "record errors AND unproven scope AND
cap unknown" simultaneously. `IntegrityAssessment` gains an additive field:

- `deficiencies: tuple[str, ...] = ()` — every unsatisfied gate in fixed gate
  order (source scan, record errors, scope coverage, result pagination,
  result cap; cap splits into `result_limit_reached` / `result_limit_unknown`).
- Empty exactly when `complete` on the five-gate path; terminal-status paths
  list the terminal failure (`failed` / `denied` / partial's known cause).
- `to_dict()` includes `deficiencies`; `evidence-mcp.schema.json` declares it
  optional (old 5-key payloads remain valid); `chat-audit-mcp` `server.py`
  exposes it in both the success and failure envelopes and the
  `get_messages_by_range` docstring.
- Direct 5-positional-arg construction still works (locked by test).

### 3. `verified` boundary stated explicitly (prose only)

`adapt_completeness()` can mark coverage `VERIFIED` from checkable caller
inputs without reading what `basis_refs` point at. That is rule-level
verification, not an independent audit of the source — but nothing said so.
Clarified (no behaviour change) in the `adapt_completeness()` docstring, the
`CoverageVerification` docstring, and `docs/contract.md` §Coverage proof rule.

## Problems found during testing and how they were resolved

| # | Problem | Resolution |
|---|---|---|
| 1 | First run of the new test file: 4 failed with `AttributeError: 'OverallStatus' object has no attribute 'id'` — the test author unpacked `judge()`'s `(overall, results)` return as a plain results tuple. | Fixed the four call sites to `_, results = judge(...)`; 12/12 pass. |
| 2 | Full run: `test_adapter.py::test_old_api_shape_unchanged` failed — it pins the exact `to_dict()` key set, and `deficiencies` is intentionally new. | Updated the guard to the six-key set with a comment pointing at the dedicated `DeficienciesTests`; this is the additive change working as intended, not a regression. |

## Verification matrix

| Check | Result |
|---|---|
| Full suite (main + subpackage + validation) | 629 passed, 126 subtests |
| New lock-in tests (reason code ×6, deficiencies ×6) | 12 passed |
| Schema: new output / complete output / legacy 5-key output | all valid |
| 48-combination gate enumeration (re-run from the review) | unchanged, complete in exactly 1 |
| `RULES_VERSION` = `JUDGE_VERSION` = `0.1.1`, package version | 0.1.0 (unchanged) |
