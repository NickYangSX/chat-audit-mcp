# Stage 4 Gate B — preparation: independent-implementer task package & Pydantic consumer simulation

**Date:** 2026-12-14 · **Version:** evidence-mcp 0.1.0, chat-audit-mcp 0.5.0
**Environment:** Python 3.15.2, pytest 9.2.0, hypothesis 6.173.2, pydantic 2.14.4,
jsonschema 4.26.0, ruff 0.14.x, Windows

## What was validated

Gate A was committed as a stable checkpoint (`f81c6ab`) before this work began,
so any regression can be attributed to one side of the boundary. Gate B has two
distinct deliverables, verified separately per the frozen tech-stack decision.

1. **Independent-implementer task package** (`validation/gate-b/
   INDEPENDENT_IMPLEMENTER_TASK.md`). Specifications only — public doc links
   (`contract.md`, `conformance.md`, `evidence-bundle.schema.json`, README), an
   acceptance checklist (report.ok / protocol / serialization / no
   `chat_audit_mcp` import / basis_refs rule / zero-hit ≠ ABSENT), and a report
   format that explicitly asks implementers to record doc ambiguities. Contains
   **no adapter source and no conformance answer key**. Its own status section
   states plainly that it is a prepared invitation, not proof of independent
   implementation.
2. **Pydantic consumer simulation** (`validation/gate-b/`). A downstream
   consumer defined from the public wire contract only: `pydantic_consumer.py`
   imports just `__future__`, `re`, `typing`, `pydantic` — AST-verified zero
   `evidence_mcp` dependency. The test module uses the public API as *producer*
   (`to_dict()`) and the Pydantic models as *independent consumer*, then
   cross-checks both against the public JSON Schema.

## Results

| Check | Result |
| --- | --- |
| `validation/gate-b/test_pydantic_consumer.py` | **10 passed in 1.48s** |
| `validation/` (Gate A + Gate B together) | **22 passed in 2.39s** |
| Public `run_standard_suite` | PASS 32/32 (unchanged) |
| `packages/evidence-mcp/tests/` regression | **163 passed + 55 subtests** |
| Consumer AST dependency audit | zero `evidence_mcp` import; cold-start process parse keeps `sys.modules` clean |
| Ruff on `validation/gate-b/` | clean after 4 safe fixes; 2 unsafe suggestions kept (same timestamp/dict idiom as `evidence_mcp.contract`) |

## Three-state and ambiguity handling

- Two initial failures were classified **before** any contract change: one was
  a test-fixture mistake (asking the producer to construct `record_errors=-1`,
  which its constructor correctly rejects — fixed by hand-writing the illegal
  wire); one was a string-match false positive (docstring mention of
  `evidence_mcp` — fixed by switching the independence check to AST). Both were
  simulation defects. **The frozen contract was not modified.**
- The Hypothesis property test covers `2 × 51 × 2 × 2` gate-fact combinations
  and asserts the consumer preserves `None` / `False` / `0` distinctions — the
  classic third-party collapse bug (`null → false/0`) is locked out.
- Both sides reject the same illegal wires: coverage claim without
  `basis_refs`, unknown extra field, malformed timestamp, negative error count,
  missing required gate. Schema and Pydantic verdicts agree in every case.

## What this does NOT establish

- **Pydantic consumer simulation is not Gate B.** It proves a third-party
  *toolchain* can consume the wire contract with its own model stack. It does
  not prove an external human developer implemented an adapter from the docs.
- No external developer has taken the task package. Real Gate B completion
  requires an external implementer to finish sections 3–5 of the task document
  and pass the public suite.
- Gate C (external PR / independent review / third-party integration) is a
  separate, later signal and remains open.
- Pydantic is confined to this consumer simulation. It is not a core runtime
  dependency and is not part of the portable contract.

## Reproduce

```bash
pip install pytest hypothesis pydantic jsonschema
pip install -e ./packages/evidence-mcp
python -m pytest validation/gate-b/test_pydantic_consumer.py -q
# 10 passed
python -m pytest validation/ -q
# 22 passed
```
