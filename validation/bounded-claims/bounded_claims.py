"""Deterministic interval judgments for the local bounded-claims experiment.

This module consumes caller-provided entity assessments. It does not open or
verify source material, and it does not change the evidence-mcp protocol.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

OPERATORS = frozenset({"at_least", "exactly", "at_most"})
UNIVERSE_STATUSES = frozenset(
    {"verified_complete", "declared_only", "unknown", "conflicting"}
)
MATCH_STATUSES = frozenset({"confirmed", "possible", "ruled_out", "unknown"})
ASSESSMENT_STATUSES = frozenset({"verified", "declared_only", "conflicting"})


class BoundedClaimsInputError(ValueError):
    """Raised when a case is malformed or contains conflicting entity rows."""


def _object(value: Any, label: str, required: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise BoundedClaimsInputError(f"{label}: expected object")
    if any(not isinstance(key, str) for key in value):
        raise BoundedClaimsInputError(f"{label}: field names must be strings")
    missing = required - set(value)
    extra = set(value) - required
    if missing:
        raise BoundedClaimsInputError(
            f"{label}: missing fields: {', '.join(sorted(missing))}"
        )
    if extra:
        raise BoundedClaimsInputError(
            f"{label}: unknown fields: {', '.join(sorted(extra))}"
        )
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BoundedClaimsInputError(f"{label}: expected non-empty string")
    return value


def _nonnegative_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise BoundedClaimsInputError(f"{label}: expected non-negative integer")
    return value


def _refs(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise BoundedClaimsInputError(f"{label}: expected array of strings")
    result: set[str] = set()
    for index, item in enumerate(value):
        ref = _text(item, f"{label}[{index}]")
        result.add(ref)
    return tuple(sorted(result))


def judge_interval(
    lower_bound: int,
    upper_bound: int | None,
    operator: str,
    threshold: int,
) -> dict[str, str]:
    """Judge one count claim against the inclusive interval ``[L, U]``.

    ``upper_bound=None`` means no finite upper bound has been established.
    """
    lower = _nonnegative_int(lower_bound, "lower_bound")
    if upper_bound is not None:
        upper = _nonnegative_int(upper_bound, "upper_bound")
        if upper < lower:
            raise BoundedClaimsInputError("upper_bound: must be >= lower_bound")
    else:
        upper = None
    if not isinstance(operator, str) or operator not in OPERATORS:
        raise BoundedClaimsInputError(
            f"operator: expected one of {', '.join(sorted(OPERATORS))}"
        )
    count = _nonnegative_int(threshold, "threshold")

    if operator == "at_least":
        if lower >= count:
            return {"status": "supported", "reason": "lower_bound_meets_threshold"}
        if upper is not None and upper < count:
            return {"status": "refuted", "reason": "upper_bound_below_threshold"}
        reason = "upper_bound_unknown" if upper is None else "interval_crosses_threshold"
        return {"status": "indeterminate", "reason": reason}

    if operator == "exactly":
        if lower == upper == count:
            return {"status": "supported", "reason": "singleton_interval_matches_threshold"}
        if count < lower or (upper is not None and count > upper):
            return {"status": "refuted", "reason": "threshold_outside_interval"}
        reason = "upper_bound_unknown" if upper is None else "interval_contains_other_counts"
        return {"status": "indeterminate", "reason": reason}

    if upper is not None and upper <= count:
        return {"status": "supported", "reason": "upper_bound_at_or_below_threshold"}
    if lower > count:
        return {"status": "refuted", "reason": "lower_bound_above_threshold"}
    reason = "upper_bound_unknown" if upper is None else "interval_crosses_threshold"
    return {"status": "indeterminate", "reason": reason}


def evaluate_case(case: Any) -> dict[str, Any]:
    """Validate and evaluate one JSON-compatible bounded-claims case."""
    raw = _object(case, "case", {"case_id", "universe", "entities", "claims"})
    case_id = _text(raw["case_id"], "case.case_id")

    universe = _object(
        raw["universe"], "case.universe", {"coverage_status", "basis_refs"}
    )
    coverage_status = _text(universe["coverage_status"], "universe.coverage_status")
    if coverage_status not in UNIVERSE_STATUSES:
        raise BoundedClaimsInputError("universe.coverage_status: unsupported value")
    universe_refs = _refs(universe["basis_refs"], "universe.basis_refs")
    if coverage_status == "verified_complete" and not universe_refs:
        raise BoundedClaimsInputError(
            "universe.basis_refs: required for verified_complete coverage"
        )

    if not isinstance(raw["entities"], list):
        raise BoundedClaimsInputError("case.entities: expected array")
    entities: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(raw["entities"]):
        label = f"case.entities[{index}]"
        entity = _object(
            item,
            label,
            {"entity_id", "match_status", "assessment_status", "basis_refs"},
        )
        entity_id = _text(entity["entity_id"], f"{label}.entity_id")
        match_status = _text(entity["match_status"], f"{label}.match_status")
        if match_status not in MATCH_STATUSES:
            raise BoundedClaimsInputError(f"{label}.match_status: unsupported value")
        assessment_status = _text(
            entity["assessment_status"], f"{label}.assessment_status"
        )
        if assessment_status not in ASSESSMENT_STATUSES:
            raise BoundedClaimsInputError(
                f"{label}.assessment_status: unsupported value"
            )
        basis_refs = _refs(entity["basis_refs"], f"{label}.basis_refs")
        if assessment_status == "verified" and not basis_refs:
            raise BoundedClaimsInputError(
                f"{label}.basis_refs: required for verified assessment"
            )

        existing = entities.get(entity_id)
        if existing is None:
            entities[entity_id] = {
                "match_status": match_status,
                "assessment_status": assessment_status,
                "basis_refs": basis_refs,
            }
            continue
        if (
            existing["match_status"] != match_status
            or existing["assessment_status"] != assessment_status
        ):
            raise BoundedClaimsInputError(
                f"case.entities: conflicting duplicate entity_id {entity_id!r}"
            )
        existing["basis_refs"] = tuple(
            sorted(set(existing["basis_refs"]) | set(basis_refs))
        )

    lower_entities = [
        (entity_id, entity)
        for entity_id, entity in entities.items()
        if entity["match_status"] == "confirmed"
        and entity["assessment_status"] == "verified"
    ]
    lower_bound = len(lower_entities)
    lower_refs = tuple(
        sorted(
            {
                ref
                for _, entity in lower_entities
                for ref in entity["basis_refs"]
            }
        )
    )

    upper_bound: int | None = None
    upper_refs: tuple[str, ...] = ()
    if coverage_status == "verified_complete":
        upper_bound = sum(
            not (
                entity["assessment_status"] == "verified"
                and entity["match_status"] == "ruled_out"
            )
            for entity in entities.values()
        )
        upper_refs = tuple(
            sorted(
                set(universe_refs)
                | {
                    ref
                    for entity in entities.values()
                    for ref in entity["basis_refs"]
                }
            )
        )
        if upper_bound < lower_bound:
            raise BoundedClaimsInputError(
                "case.entities: derived upper bound is below lower bound"
            )

    if not isinstance(raw["claims"], list) or not raw["claims"]:
        raise BoundedClaimsInputError("case.claims: expected non-empty array")
    claims: list[dict[str, Any]] = []
    seen_claim_ids: set[str] = set()
    for index, item in enumerate(raw["claims"]):
        label = f"case.claims[{index}]"
        claim = _object(item, label, {"claim_id", "operator", "threshold"})
        claim_id = _text(claim["claim_id"], f"{label}.claim_id")
        if claim_id in seen_claim_ids:
            raise BoundedClaimsInputError(f"case.claims: duplicate claim_id {claim_id!r}")
        seen_claim_ids.add(claim_id)
        operator = _text(claim["operator"], f"{label}.operator")
        threshold = _nonnegative_int(claim["threshold"], f"{label}.threshold")
        judgment = judge_interval(lower_bound, upper_bound, operator, threshold)
        claims.append(
            {
                "claim_id": claim_id,
                "operator": operator,
                "threshold": threshold,
                **judgment,
            }
        )

    return {
        "case_id": case_id,
        "bounds": {
            "lower_bound": lower_bound,
            "upper_bound": upper_bound,
            "unique_entities": len(entities),
            "coverage_status": coverage_status,
            "lower_basis_refs": list(lower_refs),
            "upper_basis_refs": list(upper_refs),
        },
        "source_materials_opened": False,
        "judgments": claims,
    }
