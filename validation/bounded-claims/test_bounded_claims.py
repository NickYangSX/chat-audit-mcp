from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from bounded_claims import (  # noqa: E402
    BoundedClaimsInputError,
    evaluate_case,
    judge_interval,
)

FIXTURE = json.loads((HERE / "fixtures" / "cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["input"]["case_id"])
def test_fixed_cases(case: dict) -> None:
    report = evaluate_case(case["input"])
    expected = case["expected"]
    assert report["bounds"]["lower_bound"] == expected["lower_bound"]
    assert report["bounds"]["upper_bound"] == expected["upper_bound"]
    actual = {item["claim_id"]: item["status"] for item in report["judgments"]}
    assert actual == expected["judgments"]
    assert report["source_materials_opened"] is False


def test_lower_and_upper_basis_references_are_exposed_without_verification_claim() -> None:
    case = FIXTURE["cases"][0]["input"]
    report = evaluate_case(case)
    assert report["bounds"]["lower_basis_refs"] == ["record:1", "record:2", "record:3"]
    assert report["bounds"]["upper_basis_refs"] == [
        "manifest:cohort-a",
        "record:1",
        "record:2",
        "record:3",
        "record:4",
        "record:5",
    ]


@pytest.mark.parametrize(
    ("lower", "upper", "operator", "threshold", "status"),
    [
        (3, 4, "at_least", 3, "supported"),
        (3, 4, "at_least", 5, "refuted"),
        (3, 4, "exactly", 3, "indeterminate"),
        (3, 3, "exactly", 3, "supported"),
        (3, 4, "exactly", 5, "refuted"),
        (3, 4, "at_most", 4, "supported"),
        (3, 4, "at_most", 2, "refuted"),
        (3, None, "at_least", 3, "supported"),
        (3, None, "at_least", 4, "indeterminate"),
        (3, None, "exactly", 2, "refuted"),
        (3, None, "exactly", 3, "indeterminate"),
        (3, None, "at_most", 2, "refuted"),
        (3, None, "at_most", 3, "indeterminate"),
    ],
)
def test_interval_truth_table(
    lower: int,
    upper: int | None,
    operator: str,
    threshold: int,
    status: str,
) -> None:
    assert judge_interval(lower, upper, operator, threshold)["status"] == status


def test_at_least_judgment_is_monotone_as_lower_bound_rises() -> None:
    rank = {"refuted": 0, "indeterminate": 1, "supported": 2}
    for upper in range(6):
        for threshold in range(7):
            statuses = [
                rank[judge_interval(lower, upper, "at_least", threshold)["status"]]
                for lower in range(upper + 1)
            ]
            assert statuses == sorted(statuses)


def test_at_most_judgment_is_monotone_as_upper_bound_falls() -> None:
    rank = {"refuted": 0, "indeterminate": 1, "supported": 2}
    for lower in range(6):
        for threshold in range(7):
            statuses = [
                rank[judge_interval(lower, upper, "at_most", threshold)["status"]]
                for upper in range(6, lower - 1, -1)
            ]
            assert statuses == sorted(statuses)


def test_verified_ruled_out_entity_is_the_only_kind_removed_from_upper_bound() -> None:
    case = FIXTURE["cases"][5]["input"]
    report = evaluate_case(case)
    assert report["bounds"]["lower_bound"] == 0
    assert report["bounds"]["upper_bound"] == 2


def test_same_entity_with_conflicting_assessments_is_rejected() -> None:
    case = deepcopy(FIXTURE["cases"][4]["input"])
    case["entities"][1]["match_status"] = "possible"
    with pytest.raises(BoundedClaimsInputError, match="conflicting duplicate entity_id"):
        evaluate_case(case)


@pytest.mark.parametrize("threshold", [True, -1, 1.0])
def test_threshold_rejects_bool_negative_and_float(threshold: object) -> None:
    with pytest.raises(BoundedClaimsInputError, match="non-negative integer"):
        judge_interval(0, None, "at_least", threshold)  # type: ignore[arg-type]


def test_complete_universe_requires_a_basis_reference() -> None:
    case = deepcopy(FIXTURE["cases"][2]["input"])
    case["universe"]["basis_refs"] = []
    with pytest.raises(BoundedClaimsInputError, match="required for verified_complete"):
        evaluate_case(case)


def test_verified_entity_requires_a_basis_reference() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["entities"][0]["basis_refs"] = []
    with pytest.raises(BoundedClaimsInputError, match="required for verified assessment"):
        evaluate_case(case)


def test_unknown_input_fields_fail_closed() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["upper_bound"] = 10
    with pytest.raises(BoundedClaimsInputError, match="unknown fields"):
        evaluate_case(case)


def test_finite_interval_never_has_upper_below_lower() -> None:
    with pytest.raises(BoundedClaimsInputError, match="upper_bound: must be >= lower_bound"):
        judge_interval(3, 2, "exactly", 3)


def test_operator_rejects_non_string_inputs() -> None:
    with pytest.raises(BoundedClaimsInputError, match="operator: expected one of"):
        judge_interval(0, None, [], 0)  # type: ignore[arg-type]
