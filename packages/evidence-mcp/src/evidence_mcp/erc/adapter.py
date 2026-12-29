"""Conservative adapter from the existing five-gate completeness report to ERC.

Contract: docs/erc-p0-plan.md §7.4.

The old report is a fact about a fetch, not a proof of an ERC proposition.
Every ERC field must name the old field that supports it; anything the old
report cannot support becomes ``declared_only`` / ``unknown``. The adapter
never mutates the old API and never guesses repairability.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..completeness import (
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
)
from .models import (
    CoverageBasis,
    CoverageVerification,
    ERCValidationError,
    EvidenceDeclaration,
    Gap,
    QueryVerification,
    QueryVerificationStatus,
    Repairability,
    TimeRange,
    VerificationStatus,
)

ADAPTER_VERSION = "0.1.0"
VERIFIER_VERSION = "0.1.0"


@dataclass(frozen=True)
class AdaptationResult:
    """ERC declaration plus the untouched source report and downgrade trail."""

    declaration: EvidenceDeclaration
    source_report: IntegrityAssessment
    downgrade_reasons: tuple[str, ...]


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _within(inner: TimeRange, outer: TimeRange) -> bool:
    """True when ``inner`` is fully inside ``outer`` (both half-open)."""
    return _instant(outer.start) <= _instant(inner.start) and _instant(
        inner.end
    ) <= _instant(outer.end)


def _check_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ERCValidationError(f"{label}: expected non-empty str")
    return value


def adapt_completeness(
    assessment: IntegrityAssessment,
    *,
    snapshot_id: str,
    query_range: TimeRange,
    query_filters: tuple[Any, ...],
    pagination_exhausted: bool | None = None,
    parse_errors: int | None = None,
    adapter_version: str = ADAPTER_VERSION,
    verifier_version: str = VERIFIER_VERSION,
    basis_refs: tuple[str, ...] = (),
    verified_range: TimeRange | None = None,
) -> AdaptationResult:
    """Map one five-gate report into a conservative ERC declaration.

    ``verified`` is produced only when the caller supplies checkable gate
    inputs (pagination exhausted, zero parse errors, non-empty basis refs and
    a verified range inside the query range). A bare ``completeness_basis``
    string from the old report is deliberately ignored.

    ``verified`` here means rule-level verification: the supplied gate inputs
    check out under the rules above. It is NOT an independent audit of the
    upstream source — this function performs no I/O and never reads what
    ``basis_refs`` point at. Independently confirming the source itself (for
    example, reconciling a manifest against what was actually observed) is a
    separate verification step outside this function's scope.
    """
    if not isinstance(assessment, IntegrityAssessment):
        raise ERCValidationError("assessment: expected IntegrityAssessment")
    _check_str(snapshot_id, "snapshot_id")
    if not isinstance(query_range, TimeRange):
        raise ERCValidationError("query_range: expected TimeRange")
    if not isinstance(query_filters, tuple):
        raise ERCValidationError("query_filters: expected tuple (use from_dict)")
    if pagination_exhausted is not None and type(pagination_exhausted) is not bool:
        raise ERCValidationError("pagination_exhausted: expected bool or None")
    if parse_errors is not None and (
        type(parse_errors) is not int or parse_errors < 0
    ):
        raise ERCValidationError("parse_errors: expected non-negative int or None")
    if not isinstance(basis_refs, tuple):
        raise ERCValidationError("basis_refs: expected tuple")
    for index, ref in enumerate(basis_refs):
        _check_str(ref, f"basis_refs[{index}]")
    if verified_range is not None and not isinstance(verified_range, TimeRange):
        raise ERCValidationError("verified_range: expected TimeRange or None")
    _check_str(adapter_version, "adapter_version")
    _check_str(verifier_version, "verifier_version")

    reasons: list[str] = []
    # Keep the unknown state verbatim. Unknown is NOT false and NOT zero.
    pagination = pagination_exhausted
    errors = parse_errors
    if pagination_exhausted is None:
        reasons.append("PAGINATION_EXHAUSTION_UNKNOWN")
    if parse_errors is None:
        reasons.append("PARSE_ERROR_COUNT_UNKNOWN")
    if not basis_refs:
        reasons.append("NO_CHECKABLE_BASIS_REFS")

    query_status: QueryVerificationStatus
    if (
        assessment.fetch_status is FetchStatus.COMPLETE
        and assessment.complete_for_requested_scope
        and not assessment.is_truncated
    ):
        query_status = QueryVerificationStatus.COMPLETE
    elif assessment.fetch_status is FetchStatus.PARTIAL:
        query_status = QueryVerificationStatus.TRUNCATED
        reasons.append("QUERY_TRUNCATED")
    else:
        query_status = QueryVerificationStatus.UNKNOWN
        reasons.append("QUERY_STATUS_NOT_PROVEN")

    can_verify = (
        assessment.fetch_status is FetchStatus.COMPLETE
        and assessment.complete_for_requested_scope
        and not assessment.is_truncated
        and assessment.completeness_category is CompletenessCategory.COMPLETE
        and pagination_exhausted is True
        and type(parse_errors) is int
        and parse_errors == 0
        and bool(basis_refs)
        and verified_range is not None
    )
    if can_verify and verified_range is not None:
        if not _within(verified_range, query_range):
            can_verify = False
            reasons.append("VERIFIED_RANGE_OUTSIDE_QUERY_RANGE")
    if not can_verify and "COVERAGE_NOT_PROVEN" not in reasons:
        reasons.append("COVERAGE_NOT_PROVEN")

    basis = CoverageBasis(
        snapshot_id,
        query_range,
        query_filters,
        pagination,
        errors,
        adapter_version,
        verifier_version,
        basis_refs,
    )
    coverage = CoverageVerification(
        VerificationStatus.VERIFIED if can_verify else VerificationStatus.DECLARED_ONLY,
        verified_range if can_verify else None,
        basis,
    )
    gaps = (
        ()
        if assessment.completeness_category is CompletenessCategory.COMPLETE
        else (
            Gap(
                assessment.completeness_category.value,
                Repairability.UNKNOWN,
            ),
        )
    )
    declaration = EvidenceDeclaration(
        coverage,
        QueryVerification(query_status, assessment.completeness_basis),
        gaps,
    )
    return AdaptationResult(declaration, assessment, tuple(reasons))
