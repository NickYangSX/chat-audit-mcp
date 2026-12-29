from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from freshness import FreshnessInputError, evaluate_case  # noqa: E402

FIXTURE = json.loads((HERE / "fixtures" / "cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "case", FIXTURE["cases"], ids=lambda case: case["input"]["case_id"]
)
def test_fixed_cases(case: dict) -> None:
    report = evaluate_case(case["input"])
    for field, expected in case["expected"].items():
        assert report[field] == expected
    assert report["source_materials_opened"] is False


def test_equivalent_offset_timestamps_normalize_to_same_utc_instant() -> None:
    report = evaluate_case(FIXTURE["cases"][0]["input"])
    assert report["requested_as_of"] == "2026-12-29T10:00:00Z"
    assert report["coverage_status"] == "covered"


def test_basis_references_are_copied_but_not_opened() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["basis_refs"].append("snapshot:alpha")
    report = evaluate_case(case)
    assert report["basis_refs"] == ["snapshot:alpha"]
    assert report["source_materials_opened"] is False


@pytest.mark.parametrize(
    "timestamp",
    ["2026-12-29T10:00:00", "2026-02-30T10:00:00Z", "not-a-time"],
)
def test_timestamps_require_valid_rfc3339_with_explicit_timezone(timestamp: str) -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["requested_as_of"] = timestamp
    with pytest.raises(FreshnessInputError, match="RFC3339"):
        evaluate_case(case)


@pytest.mark.parametrize("max_age", [True, -1, 1.5])
def test_max_age_rejects_bool_negative_and_float(max_age: object) -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["max_age_seconds"] = max_age
    with pytest.raises(FreshnessInputError, match="non-negative integer or null"):
        evaluate_case(case)


def test_unknown_input_fields_fail_closed() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    case["ttl"] = 3600
    with pytest.raises(FreshnessInputError, match="unknown fields"):
        evaluate_case(case)


def test_missing_requested_as_of_is_invalid_not_unknown() -> None:
    case = deepcopy(FIXTURE["cases"][0]["input"])
    del case["requested_as_of"]
    with pytest.raises(FreshnessInputError, match="missing fields"):
        evaluate_case(case)


def test_freshness_never_worsens_when_max_age_policy_is_relaxed() -> None:
    case = deepcopy(FIXTURE["cases"][1]["input"])
    rank = {"stale": 0, "unknown": 1, "fresh": 2}
    statuses = []
    for max_age in range(3600, 3602):
        case["max_age_seconds"] = max_age
        statuses.append(rank[evaluate_case(case)["freshness_status"]])
    assert statuses == sorted(statuses)
