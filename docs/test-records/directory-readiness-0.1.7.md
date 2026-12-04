# Directory readiness: make the published snapshot describe the real code

| Field | Value |
| --- | --- |
| Date | 2026-12-04 |
| Version | 0.1.7 (unchanged — bump pending owner) |
| Theme | Honest metadata (B4/B3/A1/C1) + soft start (B1) + rate-limit scope (B5) |
| Result | **229 passed** in 22.547s |
| Environment | Python 3.13.14 (WorkBuddy-bundled `C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe`) |
| Raw output | [raw/0.1.7-directory-readiness-unittest.txt](raw/0.1.7-directory-readiness-unittest.txt) |

## Why this pass exists

A directory audit graded the listing **B** at commit `fdae832` with 21 findings
(17 pass / 4 info / 0 fail) — but it graded a **stale snapshot**:

- it saw **2 tools**; the code has had 4 since 0.1.6;
- it reported "`Live connection` — We tried to run this server and could not.
  The grade rests on the code we read";
- so every "2 read-only tools verified" pass described tooling that no longer
  matches the package.

Fixing findings one at a time would have produced four separate re-reviews of a
snapshot that was still wrong. The root cause was one thing — **the published
metadata and the startup path did not describe the real code** — so this pass
fixes that root cause in one place.

## What changed

### B4 — the "zero network requests" claim was false

`server.py` declared `PLUGIN_NETWORK_REQUESTS = 0` under the comment "contains
no API/HTTP calls". Since 0.1.6 `trust_gate` has had an opt-in outbound path, so
that sentence was a lie of exactly the kind this project exists to catch.

- Split into `CHAT_PARSING_NETWORK_REQUESTS = 0` (the parsing path, still
  enforced by `tests/test_no_network.py`'s audit hook) and
  `TRUST_GATE_OUTBOUND_POLICY` (`opt_in: allow_network=true (call-scoped
  consent), allowlisted endpoints only`).
- `PLUGIN_NETWORK_REQUESTS` is kept as an alias so the existing audit schema
  and its regression test keep their meaning, but the comment now says which
  path it counts.
- MCP `instructions`, README (zh + en), and `PRIVACY.md` all state the split.

### B3 — annotations must describe behaviour, not flatter the review

`trust_gate` / `resolve_decision` stay `read_only=false`, `idempotent=false`.
The fix is disclosure, not cosmetics:

- `trust_gate` keeps `open_world=true` (it really does reach external hosts)
  and its description now names `allow_network` and says it is the only
  outbound tool, forwarding a **target identifier, never chat content**.
- `resolve_decision` keeps `open_world=false` because it only changes
  process-local state, and its description now says so explicitly.

Marking either one read-only to look better in a listing would repeat the
SQLite misjudgement this project already corrected once.

### B1 — soft start: configuration failures move from import time to call time

Previously `server.py` validated configuration at module import:

| Misconfiguration | Before | After |
| --- | --- | --- |
| only one of `SOURCE_COVERAGE_START` / `_END` | `RuntimeError` at import | `discovery.status="unconfigured"` / `SOURCE_UNCONFIGURED` |
| unsupported `CHAT_PARSER` | `RuntimeError` at import | same |
| invalid `CHAT_SOURCE_TIMEZONE` | `RuntimeError` at import | same |
| `CHAT_FILE_NAME` escaping `CHAT_IMPORT_ROOT` | `RuntimeError` at import | same |

`_read_config()` now returns `(config, error)` and never raises. The process
always reaches `initialize` / `tools/list`; a data tool call returns the reason
instead.

**This is not a weakening of fail-closed.** `tests/test_soft_start.py` asserts
that on every invalid-config path **no source file is opened at all** (it
patches `Path.open` in the child process and expects an empty list). The
failure moved from "the process dies" to "the call says why and still reads
nothing".

A missing file is deliberately *not* an unconfigured state: the config is valid
and discovery reports `status="failed"` with `SOURCE_FILE_NOT_FOUND`. Conflating
the two would hide a real read failure behind "you haven't set it up yet".

### B1b — the handshake now advertises name, version and homepage

`MCPServer(...)` was constructed without `version` or `website_url`, so
`serverInfo.version` came back empty and the "domain consistency" check had no
cross-reference to follow. Both are now supplied (`version` from
`__init__.__version__`, the single source of truth).

### A1 — `PRIVACY.md`

Required by the Claude and OpenAI directories, and the only finding marked
`required`. Written to be checkable against the code: what is processed, where
it stays, the one opt-in outbound path and exactly what it sends, the metadata
(IP/timing/frequency) **no networked design can hide**, retention, credentials,
third parties, and user controls.

### C1 — `[project.urls]`

`Homepage` / `Repository` / `Issues` / `Changelog` / `Privacy`, so directory
checks can cross-reference the project instead of reporting "no cross-reference
available".

### B5 — rate limiting is an egress control, not a tool-entry control

Rate limiting exists (`network/policy.py`: `RateLimiter` + `CircuitBreaker`),
but at the **egress** layer, so a tool-layer scan does not see it. Rather than
bolt a decorative limiter onto local stdio tools, README now states the
reasoning: local tools read local files and spend no remote quota; the request
that needs a quota is the outbound one, and it is only a real limit if it runs
before the socket does.

### B2 root cause — the repository's own schema listed 2 tools

`docs/tool-schemas.json` (`$id: urn:chat-audit-mcp:tool-schemas:0.1.1`) declared
`x-mcp-tools` with only `list_allowed_chats` and `get_messages_by_range`, while
README and `docs/contract.md` both point at that file as the complete tool
contract. So "the directory saw 2 tools" was not only a stale commit — the
repository shipped a document that said there were two. A static auditor
reading today's tree would reach the same conclusion as one reading `fdae832`.

Added `trustGateInput` / `trustGateOutput` / `resolveDecisionInput` /
`resolveDecisionOutput`, bumped `$id` to `...:0.1.7`, added
`SOURCE_UNCONFIGURED` to `failureReason.code` and `source_unconfigured` to
`completeness_basis`, and `unconfigured` to `discovery.status`. The output
schemas are deliberately permissive where the real payload varies by status, and
point at `docs/trust-gate-contract.md` as normative rather than pretending to
enumerate every branch.

### Incidental honesty fix

README's header said the current version was `0.1.4` while the package was
`0.1.7`. Corrected.

## Coverage matrix

| Concern | Test | Assertion |
| --- | --- | --- |
| Handshake from an empty host | `test_stdio_handshake.py::test_unconfigured_host_still_reaches_the_handshake` | real subprocess answers `initialize`, lists all 4 tools, advertises `serverInfo.version == __version__` |
| Config error does not block startup | `test_stdio_handshake.py::test_invalid_config_does_not_block_the_handshake` | 3 invalid envs each still reach `initialize` + 4 tools |
| Annotations tell the truth in the listing | `test_stdio_handshake.py::test_handshake_exposes_honest_annotations` | `trust_gate` open-world true / read-only false; `resolve_decision` open-world false |
| Unconfigured result shape | `test_soft_start.py` (5 sub-cases) | `discovery.status="unconfigured"`, `SOURCE_UNCONFIGURED`, stage `configuration` |
| Fail-closed on unconfigured | `test_soft_start.py::test_unconfigured_calls_never_read_a_source_file` | `Path.open` never called; zero messages returned |
| Missing file ≠ unconfigured | `test_soft_start.py::test_every_invalid_config_still_imports_and_reports_unconfigured` | `discovery.status="failed"`, `SOURCE_FILE_NOT_FOUND` |
| Parsing path still zero-egress | `test_no_network.py` (unchanged) | audit hook sees no socket/write across all parsing calls |
| Counters distinguish the two paths | `test_tool_annotations.py::test_network_counters_separate_parsing_from_outbound` | `CHAT_PARSING_NETWORK_REQUESTS == 0`, policy string contains `opt_in` |
| Outbound conditions disclosed | `test_tool_annotations.py::test_descriptions_disclose_the_outbound_condition` | descriptions mention `allow_network`, `outbound`, and "no outbound request" on the decision tool |
| Shipped schema lists every tool | `python -m json.tool docs/tool-schemas.json` + `$ref` closure check | 4 tools declared, 0 undefined `$ref`, 0 unused defs |

## Manual end-to-end evidence (wheel, not source tree)

Built `chat_audit_mcp-0.1.7-py3-none-any.whl`, installed it with `--target`, and
ran the entry point from an **empty working directory** with every `CHAT_*` and
`SOURCE_COVERAGE_*` variable removed — the validator's exact starting point:

```text
A  clean env           → initialize OK — server chat-audit-mcp 0.1.7
                         tools: list_allowed_chats, get_messages_by_range,
                                trust_gate, resolve_decision
B  half coverage env   → initialize OK — server chat-audit-mcp 0.1.7   (crashed before this pass)
C  CHAT_PARSER=bogus   → initialize OK — server chat-audit-mcp 0.1.7   (crashed before this pass)
```

Annotation values observed over the wire:

```text
list_allowed_chats    read_only=True  destructive=False idempotent=True  open_world=True
get_messages_by_range read_only=True  destructive=False idempotent=True  open_world=True
trust_gate            read_only=False destructive=False idempotent=False open_world=True
resolve_decision      read_only=False destructive=False idempotent=False open_world=False
```

## What this proves, and what it does not

**Proves**: the shipped entry point reaches `initialize` and lists all four
tools from an empty, unconfigured host; invalid configuration no longer kills
startup and still reads no file; the listing's annotations match the handlers'
behaviour; `version` and homepage are advertised.

**Does not prove**: that the directory will grade higher. The re-review has not
run, rate-limit and live-connection findings are decided by the auditor's own
harness, and `fdae832` is not a commit this workspace can inspect — **this
checkout has no `.git` directory**, so "push then re-review" is a step the owner
must perform through their publication channel.

## Reproduction

```bash
python -m unittest discover tests
# expected: 229 passed (Python 3.13, ~23 s)
```
