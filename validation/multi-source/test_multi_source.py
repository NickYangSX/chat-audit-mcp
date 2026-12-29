from __future__ import annotations

import json
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path

import jsonschema
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from evidence_mcp.erc.models import VerificationStatus

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from multi_source import (  # noqa: E402
    DECISION_RULES,
    MultiSourceInputError,
    coverage_merge,
    decision_table,
    dedup,
    evaluate_case,
)

FIXTURE = json.loads((HERE / "fixtures" / "cases.json").read_text(encoding="utf-8"))
SCHEMA = json.loads(
    (HERE / "fixtures" / "case.schema.json").read_text(encoding="utf-8")
)
CASE_SCHEMA = {
    "$schema": SCHEMA["$schema"],
    "$defs": SCHEMA["$defs"],
    "$ref": "#/$defs/case",
}


def test_fixture_bundle_matches_schema() -> None:
    jsonschema.validate(FIXTURE, SCHEMA)


@pytest.mark.parametrize(
    "case", FIXTURE["cases"], ids=lambda case: case["input"]["case_id"]
)
def test_fixed_cases(case: dict) -> None:
    jsonschema.validate(case["input"], CASE_SCHEMA)
    report = evaluate_case(case["input"])
    expected = case["expected"]
    assert report["judgment"]["judgment"] == expected["judgment"]
    assert len(report["conflicts"]) == expected["conflict_count"]
    assert len(report["deduped_observations"]) == expected["deduped_count"]
    assert report["independence_status"] == expected["independence_status"]
    assert report["independent_lineage_count"] == expected["independent_lineage_count"]
    if expected.get("preferred_source_id") is not None:
        assert report["authority_preferences"][0]["source_id"] == expected["preferred_source_id"]
        assert report["authority_preferences"][0]["does_not_resolve_conflict"] is True
    elif "preferred_source_id" in expected:
        assert report["authority_preferences"] == []
    if "coverage_segment_count" in expected:
        assert len(report["coverage_union"]) == expected["coverage_segment_count"]
    assert report["source_materials_opened"] is False
    assert report["verification_scope"] == "internal_consistency_only"
    assert report["verification_status"] != "verified"
    assert "source_verified" not in report


def _time(seconds: int) -> str:
    return (datetime(2026, 12, 29, tzinfo=timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


@given(st.lists(st.tuples(st.integers(0, 80), st.integers(1, 20)), max_size=12))
@settings(max_examples=100)
def test_coverage_union_is_permutation_invariant_idempotent_and_gap_preserving(
    spans: list[tuple[int, int]],
) -> None:
    intervals = [
        {"start": _time(start), "end": _time(start + duration)}
        for start, duration in spans
    ]
    merged = coverage_merge(intervals)
    assert merged == coverage_merge(list(reversed(intervals)))
    assert merged == coverage_merge(merged)
    parsed = [
        (
            datetime.fromisoformat(item["start"].replace("Z", "+00:00")),
            datetime.fromisoformat(item["end"].replace("Z", "+00:00")),
        )
        for item in merged
    ]
    assert all(parsed[index][1] < parsed[index + 1][0] for index in range(len(parsed) - 1))
    for point in range(101):
        expected = any(start <= point < start + duration for start, duration in spans)
        actual = any(start.timestamp() - datetime(2026, 12, 29, tzinfo=timezone.utc).timestamp() <= point < end.timestamp() - datetime(2026, 12, 29, tzinfo=timezone.utc).timestamp() for start, end in parsed)
        assert actual is expected


@given(st.lists(st.text(min_size=1, max_size=8), min_size=1, max_size=7, unique=True))
def test_verified_dedup_is_permutation_invariant(observation_ids: list[str]) -> None:
    observations = [
        {
            "observation_id": observation_id,
            "source_id": f"source-{index}",
            "subject_id": "subject-1",
            "match_status": "witness",
            "verification_status": "verified",
            "field": "status",
            "value": "yes",
            "dedup_key": "item-1",
            "dedup_key_scheme": "canonical-v1",
            "dedup_key_status": "verified",
            "basis_refs": [f"ref-{index}"],
        }
        for index, observation_id in enumerate(observation_ids)
    ]
    assert dedup(observations) == dedup(list(reversed(observations)))
    result = dedup(observations)
    assert len(result["observations"]) == 1
    assert result["observations"][0]["source_ids"] == sorted(
        observation["source_id"] for observation in observations
    )


def test_decision_table_covers_every_finite_state_exactly_once() -> None:
    table = decision_table()
    expected_states = set(
        product(
            ("exists", "absent"),
            (False, True),
            ("none", "verified", "candidate"),
            (False, True),
            ("resolved", "unknown", "collision"),
            ("not_applicable", "unique", "not_unique", "lineage_unknown"),
        )
    )
    assert set(table) == expected_states
    assert len(DECISION_RULES) == 10
    assert len(table) == 288


def test_incomplete_required_source_never_satisfies_absence() -> None:
    table = decision_table()
    for witness_state, conflict, dedup_state, authority_state in product(
        ("none", "verified", "candidate"),
        (False, True),
        ("resolved", "unknown", "collision"),
        ("not_applicable", "unique", "not_unique", "lineage_unknown"),
    ):
        result = table[("absent", False, witness_state, conflict, dedup_state, authority_state)]
        assert result["judgment"] != "SATISFIED"


def test_exists_without_verified_witness_is_never_satisfied() -> None:
    table = decision_table()
    for complete, witness_state, conflict, dedup_state, authority_state in product(
        (False, True),
        ("none", "candidate"),
        (False, True),
        ("resolved", "unknown", "collision"),
        ("not_applicable", "unique", "not_unique", "lineage_unknown"),
    ):
        result = table[("exists", complete, witness_state, conflict, dedup_state, authority_state)]
        assert result["judgment"] != "SATISFIED"


def test_coverage_expansion_does_not_downgrade_a_terminal_judgment_without_new_evidence() -> None:
    table = decision_table()
    for claim_kind, witness_state, dedup_state in product(
        ("exists", "absent"),
        ("none", "verified", "candidate"),
        ("resolved", "unknown", "collision"),
    ):
        before = table[(claim_kind, False, witness_state, False, dedup_state, "not_applicable")]
        after = table[(claim_kind, True, witness_state, False, dedup_state, "not_applicable")]
        if before["judgment"] in {"SATISFIED", "UNSATISFIED"}:
            assert after["judgment"] == before["judgment"]


def test_removing_one_side_clears_a_single_value_conflict_pair() -> None:
    case = deepcopy(FIXTURE["cases"][3]["input"])
    assert len(evaluate_case(case)["conflicts"]) == 1
    case["required_sources"] = ["authoritative"]
    case["sources"] = [case["sources"][0]]
    case["observations"] = [case["observations"][0]]
    report = evaluate_case(case)
    assert report["conflicts"] == []
    assert report["judgment"]["judgment"] == "SATISFIED"


def test_unknown_lineage_keeps_independent_corroboration_unknown() -> None:
    case = deepcopy(FIXTURE["cases"][4]["input"])
    report = evaluate_case(case)
    assert report["independence_status"] == "unknown"
    assert report["authority_preferences"] == []
    assert report["verification_status"] == VerificationStatus.CONFLICTING.value


def test_verified_key_collision_keeps_both_rows_and_reports_conflict() -> None:
    case = deepcopy(FIXTURE["cases"][6]["input"])
    report = evaluate_case(case)
    assert len(report["deduped_observations"]) == 2
    assert report["conflicts"][0]["kind"] == "dedup_collision"
    assert report["judgment"]["judgment"] == "INDETERMINATE"
    conflict = report["conflicts"][0]
    assert conflict["source_ids"] == ["source-a", "source-b"]
    assert conflict["field"] == "dedup_key"
    assert conflict["verification_status"] == VerificationStatus.CONFLICTING.value
    assert [item["value"] for item in conflict["assertions"]] == ["first", "second"]
    assert [item["subject_id"] for item in conflict["assertions"]] == ["event-5", "event-6"]


def test_value_conflict_is_locatable_and_authority_report_keeps_basis_refs() -> None:
    case = deepcopy(FIXTURE["cases"][3]["input"])
    report = evaluate_case(case)
    conflict = report["conflicts"][0]
    assert conflict["kind"] == "value_conflict"
    assert conflict["field"] == "decision"
    assert conflict["source_ids"] == ["authoritative", "secondary"]
    assert conflict["values"] == ["approved", "rejected"]
    assert {item["source_id"] for item in conflict["assertions"]} == {
        "authoritative",
        "secondary",
    }
    assert report["authority_preferences"][0]["basis_refs"] == ["official:1"]
    assert report["verification_status"] == VerificationStatus.CONFLICTING.value
    assert report["judgment"]["judgment"] == "INDETERMINATE"


def test_same_underlying_export_is_one_lineage_not_independent_corroboration() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    report = evaluate_case(case)
    assert report["independent_lineage_count"] == 1
    assert len(report["deduped_observations"]) == 1
    assert report["deduped_observations"][0]["source_ids"] == ["qq-csv", "qq-json"]


def test_source_and_observation_input_order_does_not_change_report() -> None:
    case = deepcopy(FIXTURE["cases"][3]["input"])
    baseline = evaluate_case(case)
    case["sources"].reverse()
    case["observations"].reverse()
    case["required_sources"].reverse()
    assert evaluate_case(case) == baseline


def test_missing_lineage_never_earns_independence_or_authority_preference() -> None:
    case = deepcopy(FIXTURE["cases"][4]["input"])
    report = evaluate_case(case)
    assert report["independence_status"] == "unknown"
    assert report["independent_lineage_count"] is None
    assert report["authority_preferences"] == []


def test_complete_claim_with_scope_gap_is_conflicting_and_not_satisfied() -> None:
    case = deepcopy(FIXTURE["cases"][2]["input"])
    source = case["sources"][1]
    source["coverage_status"] = "complete"
    report = evaluate_case(case)
    assert any(conflict["field"] == "coverage_intervals" for conflict in report["conflicts"])
    assert report["verification_status"] == VerificationStatus.CONFLICTING.value
    assert report["judgment"]["judgment"] == "INDETERMINATE"
    conflict = next(item for item in report["conflicts"] if item["field"] == "coverage_intervals")
    assert conflict["requested_interval"] == case["requested_scope"]
    assert conflict["observed_intervals"] == source["coverage_intervals"]


def test_shared_lineage_coverage_conflict_is_locatable_and_clears_if_either_side_is_removed() -> None:
    case = deepcopy(
        next(
            item["input"]
            for item in FIXTURE["cases"]
            if item["input"]["case_id"] == "shared-lineage-complete-vs-partial-is-conflict"
        )
    )
    report = evaluate_case(case)
    assert report["judgment"]["judgment"] == "INDETERMINATE"
    assert len(report["conflicts"]) == 1
    conflict = report["conflicts"][0]
    assert conflict["kind"] == "coverage_declaration_conflict"
    assert conflict["field"] == "coverage_status"
    assert conflict["source_ids"] == ["source-a", "source-b"]
    assert conflict["requested_interval"] == case["requested_scope"]
    assert [item["source_id"] for item in conflict["source_coverage"]] == [
        "source-a",
        "source-b",
    ]
    assert conflict["verification_status"] == VerificationStatus.CONFLICTING.value

    for source_id in ("source-a", "source-b"):
        reduced = deepcopy(case)
        reduced["required_sources"] = [source_id]
        reduced["sources"] = [
            source for source in reduced["sources"] if source["source_id"] == source_id
        ]
        assert evaluate_case(reduced)["conflicts"] == []


def test_unknown_field_is_rejected_by_schema_and_evaluator() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["trust_score"] = 99
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(case, CASE_SCHEMA)
    with pytest.raises(MultiSourceInputError, match="unknown"):
        evaluate_case(case)
