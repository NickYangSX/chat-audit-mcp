# evidence-mcp standalone decoupling — 2026-12-11

Status: local verification before the owner commits and publishes. Nothing in
this record was run in GitHub Actions; CI results are pending the push.

## What changed

`evidence-mcp` was a separately buildable package inside the monorepo but was
still vendored into the main wheel and tested from the main repository's
`tests/` tree. This verification event covers the decoupling:

1. `pyproject.toml` wheel packages reduced to `src/chat_audit_mcp` only.
   Runtime dependencies now declare `evidence-mcp>=0.1.0`.
2. `packages/evidence-mcp/pyproject.toml` switched to a dynamic version read
   from `evidence_mcp/__init__.py` (`__version__ = "0.1.0"`), plus `project.urls`
   and a `dev` extra. ERC schema `$id` moved from the `chat-audit-mcp` namespace
   to `urn:evidence-mcp:erc:0.1.0` — done before publication, where it would be
   a breaking change.
3. Eleven test modules (`tests/erc/*` and `tests/test_evidence_mcp.py`) moved to
   `packages/evidence-mcp/tests/`. Each module's `sys.path` insertion changed
   from `ROOT/packages/evidence-mcp/src` to `ROOT/src`, because `ROOT` is now
   the subpackage directory. `tests/test_erc_real_data_slice.py` deliberately
   stayed in the main repository: its own docstring identifies it as a
   cross-package integration test (parser + ERC), and ERC layer tests must stay
   parser-free.
4. Protocol documents (`evidence-mcp-protocol.md`, `evidence-mcp.schema.json`,
   `erc.schema.json`) moved to `packages/evidence-mcp/docs/`; README links on
   both sides were updated.
5. CI split: new `evidence-mcp-tests.yml` and `evidence-mcp-publish.yml` (tag
   `evidence-mcp-v*`). Main-repo `tests.yml` and `publish.yml` now install the
   subpackage from the checkout first — `pip install -e .` cannot resolve
   `evidence-mcp>=0.1.0` from PyPI until it is actually published.
6. README status line now says maintenance mode: solo, bug fixes only, no
   feature promise, no SLA.

## Environment

- Python 3.13.12 (WorkBuddy managed interpreter on Windows).
- Runtime deps installed from PyPI: `mcp==2.3.0`, `cryptography==51.0.1`,
  `tzdata==2026.6` (resolved from the project's declared ranges).
- Both distributions installed editable: `pip install -e ./packages/evidence-mcp`
  then `pip install -e .`.

## Results

| Check | Result |
| --- | --- |
| `python -m unittest discover tests` in `packages/evidence-mcp/` | **99 passed in 0.009s** |
| `python -m unittest discover tests` at repo root | **358 passed in 25.908s** |
| `pip wheel . --no-deps` in `packages/evidence-mcp/` | `evidence_mcp-0.1.0-py3-none-any.whl`, wheel contains only `evidence_mcp/` plus dist-info |
| `tomllib` read of root `pyproject.toml` | `packages == ['src/chat_audit_mcp']`, dependency present |

A first main-suite run produced 17 failures and 27 errors because the install
used `--no-deps`, leaving `mcp` and `cryptography` missing. After installing the
declared runtime dependencies the same suite is green; the failures were not
caused by the decoupling.

## What this proves and what it does not

- It proves both packages can be tested independently from one checkout, and
  that the subpackage wheel no longer carries main-package code.
- It does **not** prove PyPI publication. The name `evidence-mcp` is still
  unpublished as of this record. Trusted Publishing must be registered with
  workflow filename `evidence-mcp-publish.yml` before the tag is pushed.
- It does **not** prove the published main wheel installs cleanly. Until
  `evidence-mcp` exists on PyPI, `pip install chat-audit-mcp` from the index
  will fail to resolve the new runtime dependency. Publish order is
  subpackage first, main package second.
- Test counts use the `unittest discover` gauge described in the index; they
  are not comparable to pytest subtest counts.
