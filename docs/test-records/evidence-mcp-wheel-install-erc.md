# evidence-mcp wheel build & clean-install verification (ERC public API)

- **Date**: 2026-12-07
- **Scope**: build `packages/evidence-mcp` into wheel + sdist, install the wheel
  into a clean venv, verify `evidence_mcp.erc` public imports and runnable
  examples. Triggered by the README ERC on-boarding task.
- **Python**: 3.13.12 (`~\.workbuddy\binaries\python\versions\3.13.12\python.exe`)
- **Build tooling** (isolated build venv only): `build`, `hatchling==1.33.0`

## Results

| Step | Result |
| --- | --- |
| sdist build | OK — `evidence_mcp-0.1.0.tar.gz` (23,223 bytes) |
| wheel build | OK — `evidence_mcp-0.1.0-py3-none-any.whl` (25,764 bytes) |
| clean venv install (wheel only) | OK — `installed successfully` |
| no build-tool leakage into clean venv | OK — `build present: False`, `hatchling present: False` |
| installed deps | `evidence-mcp==0.1.0`, `pip==26.1.2` only (library stays dependency-free) |
| public import from arbitrary cwd | OK — `from evidence_mcp.erc import EvidenceRequirement, ..., replay_judgment` |
| `evidence_mcp.erc.__all__` complete | OK — 56 symbols, `missing: []` |
| `examples/erc_minimal.py` on installed wheel | OK — `overall: satisfied` / `EXISTENCE_WITNESS pass witness_found`, exit 0 |
| `examples/erc_vertical_slice.py` on installed wheel | OK — `EXISTS satisfied` (verify=True, replay=match), `ABSENT indeterminate` (verify=True, replay=match), exit 0 |

## Key output (vertical slice, installed wheel)

```
five-gate  : scope_coverage_unproven / fetch_status=partial / is_truncated=True
adapted    : coverage=declared_only, query=truncated
downgrades : PAGINATION_EXHAUSTION_UNKNOWN, PARSE_ERROR_COUNT_UNKNOWN, QUERY_TRUNCATED, COVERAGE_NOT_PROVEN
EXISTS overall=satisfied     verify=True  replay=match
ABSENT overall=indeterminate verify=True  replay=match
```

## Honest notes

- **PyPI name not published**: `https://pypi.org/pypi/evidence-mcp/json` returns
  **404** as of this date. The README's `pip install evidence-mcp` is therefore
  conditional ("after ... publishing the distribution"), not a live instruction.
  This verification used a locally built wheel only — no PyPI upload occurred.
- The wheel version is `0.1.0` (the evidence-mcp subpackage's own version,
  independent of chat-audit-mcp `0.4.0`). No version bump was made.
- Artifacts live under the WorkBuddy workspace `erc-wheelcheck/dist/`, not in
  the project tree; the project working tree gained only source changes
  (`docs/erc-p0-plan.md`, `packages/evidence-mcp/README.md`,
  `packages/evidence-mcp/examples/erc_minimal.py`).
- Verification proves packaging and import correctness; it does **not** prove
  source authenticity, data integrity, or human approval — the same boundaries
  the ERC contract itself states.

## Regression check on the working tree

- ERC package tests: `python -m unittest discover -s tests/erc -t . -p "test_*.py"`
  → **Ran 95 tests / OK** (exit 0). The `-t .` top-level is required because
  `tests/erc` is a package (`__init__.py`); using `-s tests/erc` alone breaks
  relative imports.
- Full suite via this WorkBuddy Python 3.13 was **not** a valid baseline:
  `mcp` (a chat-audit-mcp dependency) is not installed in that interpreter, so
  server/handshake/CLI tests fail with `ModuleNotFoundError: No module named
  'mcp'`. This is an environment gap, not a regression — the authoritative
  full-suite baseline remains the owner's **390 passed** on their Python 3.15
  environment. The changes in this task touched only docs and a standalone
  example, no source or existing tests.
