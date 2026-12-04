# Review fixes: POST redirect, name/version bounds, ecosystem whitelist, test harness

| Field | Value |
| --- | --- |
| Date | 2026-12-03 |
| Version | 0.1.7 (unchanged — bump pending owner) |
| Theme | Four review notes on the step-0/1 egress + intent-abstraction layer |
| Result | **220 passed** in 1.998s |
| Environment | Python 3.13.14 (WorkBuddy-bundled `C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe`) |
| Raw output | [raw/0.1.7-review-fixes-unittest.txt](raw/0.1.7-review-fixes-unittest.txt) |

This is the follow-up to [egress-intent-0.1.7.md](egress-intent-0.1.7.md) (212 passed).
The prior record's 212 is not rewritten; this file records the state after the
four fixes below.

## The four fixes

### 1. POST redirect behavior pinned to "refuse" (the only one with runtime impact)
`_GuardedRedirectHandler.redirect_request` now checks `req.get_method()` and
**raises `EGRESS_BLOCKED` for any non-GET redirect**. Rationale: 301/302/303
silently downgrade POST→GET and drop the body; 307/308 preserve method+body
but older Python versions did not honor that. Rather than risk silent body
loss (which would make an OSV query come back empty/405 with no signal), refuse
outright. OSV's fixed URL does not redirect in practice, so the normal path is
unaffected — only the silent-failure path is closed.

### 2. name / version length + charset bounds
`_validate_package_target` now enforces:
- name: 1–128 chars of `[A-Za-z0-9._/@-]` (covers npm `@scope/name`, PyPI names);
- version: 1–64 chars of `[A-Za-z0-9.+~-]` (covers semver pre-release/build metadata).

This is an outbound-quota and request-shape guard, not an injection defense
(OSV is a read-only POST whose body never enters the URL) — but a 100KB "name"
would waste an outbound slot and could produce a malformed request. Bounded up
front with `EGRESS_BLOCKED`.

### 3. ecosystem whitelist asserted as a finite explicit set
The whitelist (`_OSV_ECOSYSTEMS`) was already a fixed `frozenset` enumeration.
Added a test (`test_ecosystem_whitelist_is_finite_explicit_set`) that asserts
it is a non-empty `frozenset` of non-empty strings — so the "whitelist" claim
is verifiable, not "any non-empty string passes" (which would let the
ecosystem field encode arbitrary data into the outbound body under a
whitelisted name).

### 4. Test harness口径 (gauge) unified to `unittest discover`
The project's official test entry point is `python -m unittest discover tests`
— `pyproject.toml` declares no pytest dependency. The `*-pytest-*.pyc` files
in `tests/__pycache__` are bytecode caches left by an external pytest run; they
are **not** part of the baseline. Every "N passed" in these records means the
unittest discover result; it is not comparable to pytest's "N passed + M
subtests". See the updated note in [README.md](README.md).

## New coverage

| Concern | Test |
| --- | --- |
| POST redirect refused | `test_post_redirect_blocked` (egress) |
| npm scoped name accepted | `test_npm_scoped_name_accepted` |
| semver version accepted | `test_valid_semver_version_accepted` |
| name too long | `test_package_name_too_long_rejected` |
| name invalid charset | `test_package_name_with_invalid_chars_rejected` |
| version too long | `test_package_version_too_long_rejected` |
| version invalid charset (control char) | `test_package_version_with_invalid_chars_rejected` |
| ecosystem whitelist is finite/explicit | `test_ecosystem_whitelist_is_finite_explicit_set` |

## What this run does and does not prove

- **Proves**: a POST can never silently lose its body on a redirect (refused,
  not downgraded); name/version are bounded before any request exists; the
  ecosystem whitelist is a real enumerated set, not a pass-through.
- **Does not prove**: live network behavior (the POST dispatch test still
  mocks the opener); that a real OSV/GitHub call returns well-formed data
  (integration test deferred); that the target was human-authorized (still the
  authorization-source boundary, deferred to step C).
- **No regression**: the 212-passed step-0/1 baseline still holds; the 8 new
  tests are additive.

## Reproduce

```bash
cd C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp
C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe -m unittest discover tests
```
Expected: `Ran 220 tests ... OK`.
