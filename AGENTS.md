# Repository guide for coding agents

This is a collaboration guide for maintainers and coding agents. It is **not**
MCP Registry discovery metadata; see `server.json` and `CITATION.cff` for that.

## Two packages, one repository

| Path | Role |
|---|---|
| `packages/evidence-mcp/` | Domain-neutral completeness protocol (`EvidenceRequest`, `EvidenceBundle`, `EvidenceAdapter`, conformance suite, ERC P0 judgment engine). Installable on its own. |
| `src/chat_audit_mcp/` | Reference `EvidenceAdapter` implementation: read-only local chat export parser exposed as MCP tools, with local-boundary auditing and out-of-band Ed25519 approval. |

Do not split the repository or rename the packages. `evidence-mcp` is a
dependency library, not a second MCP server.

## Version and test commands

Each package reads its version dynamically from its own `__init__.py`
(`src/chat_audit_mcp/__init__.py`, `packages/evidence-mcp/src/evidence_mcp/__init__.py`);
`pyproject.toml` must not carry a duplicate literal version.

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q                    # CI gate (package tests)
python -m pytest validation/ -q              # local-only validation experiments
python -m pytest validation/ packages/evidence-mcp/tests/ -q
```

CI runs `tests`, `evidence-mcp tests`, and `validation/`; `validation/` is
intentionally outside the release package and is not a publish gate.

### CI dependency rule (mandatory)

Every workflow that imports or tests `chat_audit_mcp` (including any workflow
running `tests/` or `validation/`) **must** install the project and its
development dependencies before running Python:

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
```

Do not substitute `PYTHONPATH=src`, a partial list of validation packages, or a
bare `pip install -e .`: `src/chat_audit_mcp/server.py` requires runtime deps
such as `mcp`, and collection fails with `ModuleNotFoundError` if they are
missing. In workflows whose `working-directory` is `packages/evidence-mcp`,
`python -m pip install -e ".[dev]"` installs the protocol package instead.
Non-Python tool workflows (`mcp-watch.yml`, `registry-publish.yml`) are the
only exceptions.

## Which documents are authoritative

- `README.md` — bilingual project overview, status, and install instructions.
- `PROTOCOL.md` — navigation across protocol docs, validation, and test records.
- `packages/evidence-mcp/docs/contract.md` and `conformance.md` — frozen public
  contract (0.1.0, clarifications only); `evidence-bundle.schema.json` is the
  frozen wire schema.
- `validation/README.md` — Gate A / Gate B / red team / blind-LLM status and
  ground rules. `validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md` is a task
  brief, not a normative spec.
- `CHANGELOG.md` — release history; `PRIVACY.md` — local boundary statement.

## Directory publishing

- `server.json` — official MCP Registry entry (main package only); validate with
  `mcp-publisher validate`, publish via the manual `Publish to MCP Registry`
  workflow (GitHub OIDC, `.github/workflows/registry-publish.yml`).
- `.github/workflows/publish.yml` — PyPI Trusted Publishing, triggered by a `v*`
  tag whose version matches `__init__.py`. PyPI package ownership for the
  Registry is proven by the `mcp-name:` comment in `README.md`.
- `glama.json` — Glama maintainer claim file (`$schema` + `maintainers`);
  Glama's own sandbox build, introspection, and grading are directory-side
  processes, not project certifications.

## Boundaries

- Maintenance mode / public protocol validation period: do not expand the
  `evidence-mcp` protocol surface, add normative rules, or bump versions without
  an explicit decision.
- `unknown` must never be coerced to `False`; bounds and EOF are descriptive,
  not coverage proof; ERC `elicitation` cannot replace out-of-band Ed25519
  approval (I4 / I9).
- Keep everything local and read-only by default; outbound network, subprocess,
  and file writes are governed by the local-boundary audit hooks.

## Working tree

Stage files explicitly; never use `git add -A`.
