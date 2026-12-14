"""Gate B — Pydantic consumer simulation tests.

Producer side uses the public evidence_mcp API to emit wire JSON. Consumer side
(pydantic_consumer.py) parses it with ZERO evidence_mcp imports. We then cross-
check the consumer's verdicts against the public JSON Schema. If the two ever
disagree, that is surfaced as a failure for a human to classify — never fixed
by editing the frozen contract.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import jsonschema
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "packages/evidence-mcp/src"))
sys.path.insert(0, str(HERE))

# Producer: public API only.
from evidence_mcp import EvidenceBundle, EvidenceRequest

# Consumer: independent models; deliberately no evidence_mcp types inside.
from pydantic import ValidationError
from pydantic_consumer import ConsumerEnvelope, parse_wire

SCHEMA = json.loads(
    (REPO / "packages/evidence-mcp/docs/evidence-bundle.schema.json").read_text()
)


def utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def make_request() -> EvidenceRequest:
    return EvidenceRequest(
        start=utc("2026-01-01T00:00:00Z"),
        end=utc("2026-02-01T00:00:00Z"),
        query_filters=("q:budget AND decision",),
        max_messages=10,
    )


def make_wire(**bundle_overrides) -> dict:
    """Produce a wire envelope via the public API's to_dict()."""
    defaults = dict(
        source_exhausted=True,
        record_errors=0,
        scope_coverage_proven=True,
        results_exhausted=True,
        cap_has_more=False,
        basis_refs=("snap:0:99",),
        declared_start=utc("2026-01-01T00:00:00Z"),
        declared_end=utc("2026-02-01T00:00:00Z"),
    )
    defaults.update(bundle_overrides)
    bundle = EvidenceBundle(**defaults)
    return {"request": make_request().to_dict(), "bundle": bundle.to_dict()}


# --- 1. happy path: consumer parses a valid producer wire -------------------

def test_consumer_parses_valid_wire_and_agrees_with_schema():
    wire = make_wire()
    jsonschema.validate(wire, SCHEMA)  # producer wire is schema-valid
    env = parse_wire(wire)             # consumer parses it independently
    assert isinstance(env, ConsumerEnvelope)
    assert env.bundle.source_exhausted is True
    assert env.bundle.record_errors == 0
    assert env.bundle.cap_has_more is False
    assert list(env.bundle.basis_refs) == ["snap:0:99"]


def test_consumer_roundtrip_through_json_text():
    wire = make_wire()
    parsed = parse_wire(json.loads(json.dumps(wire)))
    assert parsed.request.start == "2026-01-01T00:00:00Z"
    assert parsed.request.max_messages == 10
    assert parsed.request.offset == 0


# --- 2. three-state preservation (the core promise) ------------------------

def test_unknown_gate_facts_stay_null_not_false_or_zero():
    """Producer emits null for unknown; consumer must not collapse it."""
    wire = make_wire(
        source_exhausted=None,
        record_errors=None,
        scope_coverage_proven=None,
        results_exhausted=None,
        cap_has_more=None,
        basis_refs=(),
        declared_start=None,
        declared_end=None,
    )
    jsonschema.validate(wire, SCHEMA)
    b = parse_wire(wire).bundle
    assert b.source_exhausted is None
    assert b.record_errors is None
    assert b.scope_coverage_proven is None
    assert b.results_exhausted is None
    assert b.cap_has_more is None
    # Explicitly guard against the classic third-party bug: null -> False/0.
    assert b.source_exhausted is not False
    assert b.record_errors != 0
    assert b.cap_has_more is not False


@settings(max_examples=120, deadline=None)
@given(
    source=st.booleans() | st.none(),
    errors=st.integers(min_value=0, max_value=50) | st.none(),
    results=st.booleans() | st.none(),
    cap=st.booleans() | st.none(),
)
def test_property_three_state_survives_consumer_parse(source, errors, results, cap):
    """Hypothesis: any gate fact combination parses without state collapse."""
    wire = make_wire(
        source_exhausted=source,
        record_errors=errors,
        scope_coverage_proven=False,  # keep coverage claim out of the property
        results_exhausted=results,
        cap_has_more=cap,
        basis_refs=(),
    )
    jsonschema.validate(wire, SCHEMA)
    b = parse_wire(wire).bundle
    assert b.source_exhausted is source
    assert b.record_errors is errors
    assert b.results_exhausted is results
    assert b.cap_has_more is cap


# --- 3. both sides reject the same illegal wires ---------------------------

def test_coverage_claim_without_basis_refs_rejected_by_both():
    bad = make_wire()
    del bad["bundle"]["basis_refs"]  # schema requires it when proven=true
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_unknown_extra_field_rejected_by_both():
    bad = make_wire()
    bad["bundle"]["chat_audit_internal_field"] = "leak"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_bad_timestamp_rejected_by_both():
    bad = make_wire()
    bad["bundle"]["declared_start"] = "2026-01-01 00:00:00"  # space, no Z
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_negative_record_errors_rejected_by_both():
    # Hand-written illegal wire: the producer's constructor itself rejects -1,
    # so we must not ask it to generate this value. Both schema and consumer
    # must still reject it when it arrives from the outside.
    bad = make_wire()
    bad["bundle"]["record_errors"] = -1
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_missing_required_gate_rejected_by_both():
    bad = make_wire()
    del bad["bundle"]["source_exhausted"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_duplicate_basis_refs_rejected_by_both():
    # scope_coverage_proven is False, so this is the schema's uniqueItems rule
    # alone -- not the coverage-claim rule -- doing the rejecting.
    bad = make_wire(scope_coverage_proven=False, basis_refs=("snap:0:99",))
    bad["bundle"]["basis_refs"] = ["snap:0:99", "snap:0:99"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


# Schema and consumer must agree on JSON *types*, not only on structure. A lax
# consumer that turns 0 or "false" into False would accept a wire the contract
# forbids and could collapse a malformed gate fact into a passing-looking value.
_TYPE_MISMATCHES = [
    ("bundle", "source_exhausted", "false"),
    ("bundle", "source_exhausted", 0),
    ("bundle", "source_exhausted", 1),
    ("bundle", "cap_has_more", "yes"),
    ("bundle", "results_exhausted", "on"),
    ("bundle", "record_errors", "5"),
    ("bundle", "record_errors", True),
    ("request", "max_messages", "10"),
]


@pytest.mark.parametrize(("section", "field", "value"), _TYPE_MISMATCHES)
def test_wrong_json_type_rejected_by_both(section, field, value):
    bad = make_wire(scope_coverage_proven=False)
    bad[section][field] = value
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)
    with pytest.raises(ValidationError):
        parse_wire(bad)


def test_known_divergence_integral_float_is_fail_closed():
    # Known, deliberate divergence: JSON Schema (draft 2020-12) treats 2.0 as an
    # integer, the strict consumer rejects any float. The consumer is therefore
    # slightly STRICTER than the schema on this one edge. It fails closed
    # (rejects) rather than accepting something unproven, and the producer's
    # to_dict() always emits integers, so real wires never carry a float here.
    # If this edge ever matters for an implementer, it is a contract question
    # ("is 2.0 a valid record_errors?") to raise -- not something to fix by
    # loosening either side silently.
    wire = make_wire(scope_coverage_proven=False, record_errors=2)
    wire["bundle"]["record_errors"] = 2.0
    jsonschema.validate(wire, SCHEMA)  # schema accepts
    with pytest.raises(ValidationError):
        parse_wire(wire)              # consumer rejects


# --- 4. consumer independence & non-mutation -------------------------------

def test_consumer_module_has_no_evidence_mcp_import():
    """The consumer must speak only wire JSON, not producer Python types.

    Uses AST so a mention in prose/docstrings does not create a false positive:
    only actual import statements count as a dependency.
    """
    import ast

    tree = ast.parse((HERE / "pydantic_consumer.py").read_text())
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    assert not [name for name in imported if name.startswith("evidence_mcp")]
