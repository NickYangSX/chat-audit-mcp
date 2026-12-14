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
| `validation/gate-b/test_pydantic_consumer.py` | **20 passed in 1.56s** (10 before the bug review; +10 regression tests) |
| `validation/` (Gate A + Gate B together) | **32 passed in 2.29s** |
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
- The Hypothesis property test draws 120 random samples from the
  `3 × 51 × 3 × 3 = 13,812` combinations of four gate facts (`source_exhausted`,
  `record_errors`, `results_exhausted`, `cap_has_more`; `scope_coverage_proven`
  is held at `False`) and asserts the consumer preserves `None` / `False` / `0`
  distinctions. It samples; it does not enumerate all combinations.
- Both sides reject the same illegal wires: coverage claim without
  `basis_refs`, unknown extra field, malformed timestamp, negative error count,
  missing required gate, duplicate `basis_refs`, and eight wrong-JSON-type
  inputs. Schema and Pydantic verdicts agree on every one of these.

## Bug review findings (same day, after the first 10 passed)

A review pass with type probes found that the first "10 passed" overstated the
simulation's agreement with the schema. Both defects were in the simulation;
the frozen contract was not modified.

1. **Consumer was looser than the schema (real defect, fixed).** Pydantic's
   default lax mode coerced `"false"` / `0` / `1` / `"yes"` / `"on"` to booleans
   and `"5"` / `True` to integers. The schema rejects all of those, the
   consumer accepted them. That is the exact state-collapse class EBC exists to
   prevent, sitting in the consumer meant to demonstrate its absence. The
   first ten tests missed it because every illegal wire they used was
   structurally wrong rather than wrong in JSON type. Fix: all consumer models
   now use `strict=True`; eight wrong-type wires are regression tests.
2. **`uniqueItems` on `basis_refs` was not mirrored (real defect, fixed).**
   Duplicate refs passed the consumer and failed the schema. Fix: a field
   validator; regression test added.
3. **Known divergence, left open on purpose: integral floats.** JSON Schema
   (draft 2020-12) accepts `2.0` as an integer; the strict consumer rejects
   every float. The consumer is now slightly *stricter* than the schema on this
   edge. It fails closed, and the producer's `to_dict()` only emits integers,
   so real wires do not carry it. Whether `2.0` is a valid `record_errors` is a
   contract question to raise if an implementer hits it; neither side was
   changed silently. A test pins the divergence.
4. **Weak assertion and a wrong count (test hygiene, fixed).** One assertion
   accepted a tuple-or-list comparison that could never fail on the tuple arm.
   This record's earlier text also claimed the property test covered
   `2 × 51 × 2 × 2` combinations; the real figure is above.

Separately, the same review probed the Gate A adapter (committed in `f81c6ab`)
and found a semantic gap that is **not fixed** in this record:

**Open Gate A finding: `scope_coverage_proven` ignores `declared_range`.**
`RagFts5Adapter` decides scope coverage from namespace membership alone. Its
`declared_range` (the window the index says it covers) is carried into the
bundle as descriptive bounds but never compared with the requested
`[start, end)`. Probed result: an index whose declared range is 10–20 January,
asked for 1 January – 1 February, returns `scope_coverage_proven=True`,
`complete=True` for a query with zero hits; a request entirely in March returns
`complete=True` as well. A zero-hit answer over a window the source never
covered is exactly the conclusion EBC must not license. The existing 12 Gate A
tests do not catch it because every test requests a range the declared range
already covers.

This is a semantic decision for the adapter (what the gate should return when
the declared range does not cover the request, and when no declared range is
supplied at all), so it is reported rather than patched. Until it is resolved,
the Gate A record's "zero hit in proven scope may be ABSENT" result holds only
for requests inside the index's declared range.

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
# 20 passed
python -m pytest validation/ -q
# 32 passed
```
