# Test record — evidence-mcp 0.1.3: additive one-step wire-dict entry points

- Date: 2027-01-01
- Environment: Python 3.15.2 (local), Windows 11 (Git Bash), repository at
  `e944fc0` + working tree (this change). Test runner: `pytest 9.2.0`.
- Package suite command: `cd packages/evidence-mcp && python -m pytest tests -q`
- Result: **215 passed, 99 subtests passed** (1.00s).
- New-file subset: `python -m pytest tests/erc/test_one_step_entry.py -q`
  → **18 passed, 44 subtests passed** (0.55s).
- Full repository suite: `python -m pytest tests packages/evidence-mcp/tests validation -q`
  → **747 passed, 170 subtests passed** (48.32s) — identical to the pre-change
  baseline, no regression.

## Why this change exists

Using the ERC layer from wire dicts required assembling four steps by hand:
`compile_requirement` → `validate_evidence` → `evaluate_obligations` →
`derive_overall` (or `build_receipt` on top). That is the documented path and
it stays the documented path; nothing about it changed.

The 0.1.3 release adds two module-level functions in `evidence_mcp.erc.models`
that compose those existing pure functions with the existing strict `from_dict`
parsers, so a caller holding wire dicts does not have to hand-assemble the
chain. This is an ergonomic addition, not a defect fix: the external Gate B
implementer ran the full protocol from the public documents alone (PASS 32/32
+ 5/5) and none of their nine findings raised calling-convention friction.

## What the entry points do and do not do

`judge_from_dict(requirement, declaration, evidence, snapshot_id)`
→ `(OverallStatus, tuple[Obligation, ...])`

`receipt_from_dict(requirement, declaration, evidence, snapshot_id, input_snapshot_ref)`
→ `JudgmentReceipt` (judgment + `build_receipt` in one call)

Deliberate constraints, each locked by a test:

- **No defaults are filled in.** A missing `basis_refs`, a missing `gaps`, or an
  unknown field still raises `ERCValidationError` exactly as the segmented path
  does. The entry point removes hand-assembly, not the declaration obligation.
- **`None` is never downgraded.** `pagination_exhausted=None` / `parse_errors=None`
  are preserved; an ABSENT proposition with zero results and unproven coverage
  still yields `INDETERMINATE`.
- **Not in `erc.__all__`.** The frozen public surface is unchanged; import from
  `evidence_mcp.erc.models`. A test asserts the symbol is absent from
  `erc.__all__`.
- **Wire dicts only.** Model instances still go through `run_judgment`.
  `evidence` must be a list — a bare dict, `str`, or `bytes` raises rather than
  being iterated as a fallback, and a non-dict item raises.
- **No circular import.** `judge` / `receipt` are imported inside the function
  body, so `models.py` keeps its standard-library-only dependency profile.

## Equivalence with the segmented path

The new tests assert, for the same inputs:

- identical output to the manual `compile → validate → evaluate → derive` chain;
- identical output to `run_judgment`;
- `receipt_from_dict` produces the **same `receipt_digest`** as a manual
  `build_receipt`, `verify_receipt` passes, and `replay_judgment` over
  `snapshot_payload` returns `MATCH`;
- eleven semantic scenarios hold their expected verdicts, including "zero
  results do not automatically support ABSENT".

## Scope of the 0.1.3 release

`git diff evidence-mcp-v0.1.2..HEAD -- packages/evidence-mcp` is **539
insertions, 0 deletions** across four files: `erc/models.py` (+114),
`tests/erc/test_one_step_entry.py` (+404, new), `docs/contract.md` (+19,
non-normative PARTIAL note), `README.md` (+2, PyPI badge).

`RULES_VERSION` and `JUDGE_VERSION` stay `0.1.1`; wire schema URNs stay
`urn:evidence-mcp:*:0.1.0`. No judgment outcome, gate semantic, or schema
changed.

## What this record does not prove

- It does not prove the entry points are the right ergonomics — only that they
  are equivalent to the existing path and add no defaulting. Whether they should
  be promoted into the formal public API is still open.
- It does not extend the cross-language cross-check: `validation/crosslang/`
  does not cover `evidence_mcp.erc/` at all, so no non-Python implementation has
  exercised these functions.
