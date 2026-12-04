# Test record — 0.1.7 trust gate: approval semantics and consent provenance

- Date: 2026-12-03
- Environment: Python 3.13.14 (WorkBuddy runtime), Windows 11 (Git Bash),
  `mcp==2.3.0`, `tzdata` installed. Test runner: stdlib `unittest`.
- Command: `python -m unittest discover tests`
- Result: **176 passed** (3.012s) — 162 from 0.1.6, no regressions, 14 new.
- Trust-gate subset: `python -m unittest tests.test_trust_gate` → **47 passed** (1.513s)
- Raw output: [`raw/0.1.7-unittest.txt`](raw/0.1.7-unittest.txt)

## Why this version exists

0.1.6 shipped the gate, and an external review then found that two of its
claims were stronger than the code could support. Both were "the product says
more than it can prove" defects — the exact failure mode this project exists to
prevent. 0.1.7 fixes the behaviour and, where behaviour cannot be fixed,
corrects the claim.

## The five findings and what changed

### 1. Degraded path cannot constrain the Agent (fixed by honest labelling, not by code)

`resolve_decision` is an MCP tool. Only an Agent can call an MCP tool; a human
cannot. So on the degraded path the Agent can approve its own block: the token
enforces *sequence* and *auditability*, not *human authorship*.

0.1.6 wrote `consent_provenance: "mcp:resolve_decision"`, which reads as "a
human approved through MCP". That string is gone. Results now carry:

| Path | `consent_provenance` | `consent_verifiable_by_gate` |
| --- | --- | --- |
| elicitation (handler injected) | `host_elicitation_handler` | `false` |
| degraded relay | `agent_callable_tool` | `false` |

`resolve_decision` additionally returns a `consent_note` stating in plain words
that the token does not prove a human pressed anything. The contract, README and
MCP `instructions` all say the same thing, because this is a property of the MCP
tool surface, not a bug to be patched away.

### 2. Resume silently replaced the approved verdict (real bug, fixed)

Resume re-queried the source and returned a **fresh** verdict. If the source was
re-scored from F to A between approval and resume, the gate handed back `pass`
with `human_approved=true` — a looser verdict quietly substituted for the one the
human actually approved.

Fix: `_Decision.verdict_obj` stores the verdict that was shown. Resume replays
that snapshot, returns `verdict_source: "decision_snapshot"`, and issues **no
second outbound request** (the first call already held the data; resume only
releases it). A missing snapshot fails closed with `DECISION_NOT_FOUND`.

### 3. Silent fallback into the soft path (fixed)

`mode=auto` with no handler dropped into the relay path with nothing in the
audit log explaining why. `ELICITATION_UNSUPPORTED` had been defined but never
emitted — a dead code. Both modes now emit `elicitation_degraded` with the
reason:

| code | reason |
| --- | --- |
| `ELICITATION_UNSUPPORTED` | `handler_not_injected` |
| `ELICITATION_DISABLED` | `mode_off` |

### 4. Bad action reported as human denial (fixed)

`resolve_decision(..., "maybe")` raised `HUMAN_DENIED`, blaming a human for a
caller error. Now `INVALID_DECISION_ACTION`.

### 5. `params` could shadow the real target (fixed)

`extra = {"target": target}; extra.update(params)` let a `target` key inside
`params` overwrite the real target after the hash had been framed — so the brief
could display one source while `params_hash` covered another. Reserved keys
(`target`, `operation`) are now rejected with `PARAMS_RESERVED_KEY` before any
outbound call.

## New tests (14)

| Suite | Tests | What it locks in |
| --- | --- | --- |
| `ResumeReplaysTheApprovedVerdictTests` | 3 | **I8** a source that got looser cannot overwrite the approved verdict; resume makes no second outbound call; a missing snapshot fails closed |
| `ConsentProvenanceHonestyTests` | 5 | **I9** degraded block and approval both report `agent_callable_tool`; approval carries a `consent_note`; elicitation reports `host_elicitation_handler`; `mcp:resolve_decision` appears nowhere in results or audit |
| `DegradedFallbackIsAuditedTests` | 3 | `handler_not_injected` and `mode_off` are each recorded with their own code; a successful elicitation logs no degraded event |
| `DecisionInputValidationTests` | 3 | unknown action is `INVALID_DECISION_ACTION`; `params` cannot shadow `target` or `operation`, and the client is never called |

## Full coverage matrix (invariants I1–I9)

| Suite | Tests | Invariant |
| --- | --- | --- |
| `NoCredentialBeforeApprovalTests` | 3 | I1 |
| `TokenBindingTests` | 8 | I2 / I7 |
| `FailClosedTests` | 3 | I7 |
| `ProxyAndCredentialIsolationTests` | 5 | I3 |
| `HumanBriefHonestyTests` | 5 | I4 / I5 |
| `TrustLabelTests` | 4 | I6 |
| `WarnPolicyTests` | 3 | configurable warn policy |
| `ServerSurfaceTests` | 3 | tools reachable on the MCP surface |
| `ResumeReplaysTheApprovedVerdictTests` | 3 | I8 |
| `ConsentProvenanceHonestyTests` | 5 | I9 |
| `DegradedFallbackIsAuditedTests` | 3 | downgrade is never silent |
| `DecisionInputValidationTests` | 3 | caller errors are not human decisions |
| `test_tool_annotations` | 4 | mutating tools never claim read-only |

## What this record can and cannot prove

- It proves the 14 new assertions fail if the fixes are reverted. It does not
  prove the gate is secure — only that these specific defects do not recur.
- It does **not** prove a human approved anything at runtime. That limitation is
  now a field (`consent_verifiable_by_gate: false`), not a footnote.
- No real network traffic: the M8ven client is a fake and the process network
  gate is force-closed in `setUp`.
- MCP `instructions` and both tool docstrings were updated in the same commit;
  the wording is part of the contract, testable by reading, not by assertion.
