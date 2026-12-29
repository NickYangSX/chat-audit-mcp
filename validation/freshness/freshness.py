"""Deterministic, policy-bound freshness checks for a validation experiment."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

_RFC3339 = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})T(?P<time>\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<fraction>\d{1,6}))?(?P<zone>Z|[+-]\d{2}:\d{2})$"
)


class FreshnessInputError(ValueError):
    """Raised when a freshness case is malformed."""


def _object(value: Any, label: str, required: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise FreshnessInputError(f"{label}: expected object")
    if any(not isinstance(key, str) for key in value):
        raise FreshnessInputError(f"{label}: field names must be strings")
    missing = required - set(value)
    extra = set(value) - required
    if missing:
        raise FreshnessInputError(
            f"{label}: missing fields: {', '.join(sorted(missing))}"
        )
    if extra:
        raise FreshnessInputError(
            f"{label}: unknown fields: {', '.join(sorted(extra))}"
        )
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FreshnessInputError(f"{label}: expected non-empty string")
    return value


def _timestamp(value: Any, label: str, *, optional: bool = False) -> datetime | None:
    if value is None and optional:
        return None
    text = _text(value, label)
    match = _RFC3339.fullmatch(text)
    if match is None:
        raise FreshnessInputError(
            f"{label}: expected RFC3339 timestamp with explicit timezone"
        )
    zone = "+00:00" if match.group("zone") == "Z" else match.group("zone")
    fraction = f".{match.group('fraction')}" if match.group("fraction") else ""
    normalized = f"{match.group('date')}T{match.group('time')}{fraction}{zone}"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise FreshnessInputError(f"{label}: invalid RFC3339 timestamp") from exc
    return parsed.astimezone(timezone.utc)


def _format_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    fraction = f".{value.microsecond:06d}".rstrip("0") if value.microsecond else ""
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}{fraction}Z"
    )


def _nonnegative_seconds(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise FreshnessInputError("max_age_seconds: expected non-negative integer or null")
    return value


def _refs(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise FreshnessInputError("basis_refs: expected array of strings")
    refs: set[str] = set()
    for index, item in enumerate(value):
        refs.add(_text(item, f"basis_refs[{index}]"))
    return sorted(refs)


def evaluate_case(case: Any) -> dict[str, Any]:
    """Evaluate temporal coverage and freshness using only explicit inputs.

    No wall clock is read. A missing max-age policy leaves freshness unknown.
    """
    raw = _object(
        case,
        "case",
        {
            "case_id",
            "observed_at",
            "coverage_end",
            "requested_as_of",
            "max_age_seconds",
            "basis_refs",
        },
    )
    case_id = _text(raw["case_id"], "case.case_id")
    observed_at = _timestamp(raw["observed_at"], "observed_at", optional=True)
    coverage_end = _timestamp(raw["coverage_end"], "coverage_end", optional=True)
    requested_as_of = _timestamp(raw["requested_as_of"], "requested_as_of")
    max_age_seconds = _nonnegative_seconds(raw["max_age_seconds"])
    basis_refs = _refs(raw["basis_refs"])

    if coverage_end is None:
        coverage_status = "unknown"
        coverage_reason = "coverage_end_missing"
    elif coverage_end < requested_as_of:
        coverage_status = "not_covered"
        coverage_reason = "coverage_end_before_requested_as_of"
    else:
        coverage_status = "covered"
        coverage_reason = "coverage_end_at_or_after_requested_as_of"

    age_microseconds: int | None = None
    if observed_at is None:
        freshness_status = "unknown"
        freshness_reason = "observation_time_missing"
    elif observed_at > requested_as_of:
        freshness_status = "unknown"
        freshness_reason = "observed_after_requested_as_of"
    else:
        age = requested_as_of - observed_at
        age_microseconds = (
            age.days * 86_400_000_000 + age.seconds * 1_000_000 + age.microseconds
        )
        if max_age_seconds is None:
            freshness_status = "unknown"
            freshness_reason = "max_age_policy_missing"
        elif age_microseconds <= max_age_seconds * 1_000_000:
            freshness_status = "fresh"
            freshness_reason = "within_max_age"
        else:
            freshness_status = "stale"
            freshness_reason = "exceeds_max_age"

    if coverage_status == "not_covered":
        applicability_status = "not_covered"
        applicability_reason = "coverage_end_before_requested_as_of"
    elif coverage_status == "unknown":
        applicability_status = "indeterminate"
        applicability_reason = "coverage_end_missing"
    elif freshness_status == "stale":
        applicability_status = "stale"
        applicability_reason = "stale_under_declared_policy"
    elif freshness_status == "fresh":
        applicability_status = "applicable"
        applicability_reason = "covered_and_within_max_age"
    else:
        applicability_status = "indeterminate"
        applicability_reason = "freshness_status_unknown"

    return {
        "case_id": case_id,
        "requested_as_of": _format_utc(requested_as_of),
        "observed_at": _format_utc(observed_at),
        "coverage_end": _format_utc(coverage_end),
        "max_age_seconds": max_age_seconds,
        "age_microseconds": age_microseconds,
        "coverage_status": coverage_status,
        "coverage_reason": coverage_reason,
        "freshness_status": freshness_status,
        "freshness_reason": freshness_reason,
        "applicability_status": applicability_status,
        "applicability_reason": applicability_reason,
        "basis_refs": basis_refs,
        "source_materials_opened": False,
    }
