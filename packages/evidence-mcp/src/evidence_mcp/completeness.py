from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class FetchStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"
    DENIED = "denied"


class CompletenessCategory(StrEnum):
    COMPLETE = "complete"
    SOURCE_SCAN_INCOMPLETE = "source_scan_incomplete"
    RECORD_ERRORS = "record_errors"
    SCOPE_COVERAGE_UNPROVEN = "scope_coverage_unproven"
    RESULT_PAGE_NOT_EXHAUSTED = "result_page_not_exhausted"
    RESULT_LIMIT_REACHED = "result_limit_reached"
    FAILED = "failed"
    DENIED = "denied"


@dataclass(frozen=True)
class BasisLabels:
    """Adapter-owned detail strings mapped from universal categories."""

    complete: str = CompletenessCategory.COMPLETE.value
    source_scan_incomplete: str = CompletenessCategory.SOURCE_SCAN_INCOMPLETE.value
    record_errors: str = CompletenessCategory.RECORD_ERRORS.value
    scope_coverage_unproven: str = CompletenessCategory.SCOPE_COVERAGE_UNPROVEN.value
    result_page_not_exhausted: str = CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED.value
    result_limit_reached: str = CompletenessCategory.RESULT_LIMIT_REACHED.value
    result_limit_unknown: str = "result_limit_unknown"
    failed: str = CompletenessCategory.FAILED.value
    denied: str = CompletenessCategory.DENIED.value

    def for_category(self, category: CompletenessCategory) -> str:
        return {
            CompletenessCategory.COMPLETE: self.complete,
            CompletenessCategory.SOURCE_SCAN_INCOMPLETE: self.source_scan_incomplete,
            CompletenessCategory.RECORD_ERRORS: self.record_errors,
            CompletenessCategory.SCOPE_COVERAGE_UNPROVEN: self.scope_coverage_unproven,
            CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED: self.result_page_not_exhausted,
            CompletenessCategory.RESULT_LIMIT_REACHED: self.result_limit_reached,
            CompletenessCategory.FAILED: self.failed,
            CompletenessCategory.DENIED: self.denied,
        }[category]


@dataclass(frozen=True)
class IntegrityAssessment:
    fetch_status: FetchStatus
    is_truncated: bool
    complete_for_requested_scope: bool
    completeness_category: CompletenessCategory
    completeness_basis: str
    deficiencies: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Return stable integrity fields suitable for an MCP result envelope."""
        return {
            "fetch_status": self.fetch_status.value,
            "is_truncated": self.is_truncated,
            "complete_for_requested_scope": self.complete_for_requested_scope,
            "completeness_category": self.completeness_category.value,
            "completeness_basis": self.completeness_basis,
            "deficiencies": list(self.deficiencies),
        }


def assess_completeness(
    *,
    source_exhausted: bool,
    record_errors: int,
    scope_coverage_proven: bool,
    results_exhausted: bool,
    result_limit_reached: bool | None = None,
    terminal_status: FetchStatus | None = None,
    basis_labels: BasisLabels | None = None,
) -> IntegrityAssessment:
    """Assess completeness without making assumptions about the source domain.

    A complete result requires evidence for all five gates: source exhaustion,
    zero record errors, proven coverage of the requested scope, exhausted
    results, and a proven-absent result cap. ``completeness_basis`` is a
    category label by default; adapters may supply domain-specific detail
    labels while the portable ``completeness_category`` stays stable.

    ``result_limit_reached`` is tri-state. Only ``False`` (proof that no
    omission was caused by a cap) passes the gate. ``True`` means a confirmed
    cap omission; ``None`` means the state is unknown. Both fail the gate.
    Unknown is never treated as ``False``. The default is ``None`` so a caller
    that does not evaluate the cap cannot accidentally claim completeness.

    ``deficiencies`` lists every unsatisfied gate in fixed gate order
    (source scan, record errors, scope coverage, result pagination, result
    cap). It is empty exactly when ``completeness_category`` is ``complete``
    on the five-gate path; terminal-status paths list the terminal failure
    instead because the five gates were not evaluated. The single
    ``completeness_category`` keeps its existing first-deficiency priority
    and stays the stable portable label; ``deficiencies`` is additive.
    """
    labels = basis_labels or BasisLabels()

    if terminal_status == FetchStatus.FAILED:
        category = CompletenessCategory.FAILED
        return IntegrityAssessment(
            FetchStatus.FAILED,
            False,
            False,
            category,
            labels.for_category(category),
            (category.value,),
        )
    if terminal_status == FetchStatus.DENIED:
        category = CompletenessCategory.DENIED
        return IntegrityAssessment(
            FetchStatus.DENIED,
            False,
            False,
            category,
            labels.for_category(category),
            (category.value,),
        )
    if terminal_status == FetchStatus.PARTIAL:
        if result_limit_reached is None:
            category = CompletenessCategory.RESULT_LIMIT_REACHED
            basis = labels.result_limit_unknown
            partial_deficiencies: tuple[str, ...] = ("result_limit_unknown",)
        elif result_limit_reached:
            category = CompletenessCategory.RESULT_LIMIT_REACHED
            basis = labels.result_limit_reached
            partial_deficiencies = (CompletenessCategory.RESULT_LIMIT_REACHED.value,)
        else:
            category = CompletenessCategory.SOURCE_SCAN_INCOMPLETE
            basis = labels.for_category(category)
            partial_deficiencies = (category.value,)
        return IntegrityAssessment(
            FetchStatus.PARTIAL,
            True,
            False,
            category,
            basis,
            partial_deficiencies,
        )

    deficiencies: list[str] = []
    if not source_exhausted:
        deficiencies.append(CompletenessCategory.SOURCE_SCAN_INCOMPLETE.value)
    if record_errors > 0:
        deficiencies.append(CompletenessCategory.RECORD_ERRORS.value)
    if not scope_coverage_proven:
        deficiencies.append(CompletenessCategory.SCOPE_COVERAGE_UNPROVEN.value)
    if not results_exhausted:
        deficiencies.append(CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED.value)
    if result_limit_reached is None:
        deficiencies.append("result_limit_unknown")
    elif result_limit_reached:
        deficiencies.append(CompletenessCategory.RESULT_LIMIT_REACHED.value)
    deficiency_tuple = tuple(deficiencies)

    if record_errors > 0:
        category = CompletenessCategory.RECORD_ERRORS
        basis = labels.for_category(category)
    elif not source_exhausted:
        category = CompletenessCategory.SOURCE_SCAN_INCOMPLETE
        basis = labels.for_category(category)
    elif not scope_coverage_proven:
        category = CompletenessCategory.SCOPE_COVERAGE_UNPROVEN
        basis = labels.for_category(category)
    elif result_limit_reached is None:
        # Unknown cap state is not proof of absence. Keep the portable
        # category stable but expose the distinction via the adapter-owned
        # basis label so callers can tell "unknown" from "confirmed cap".
        category = CompletenessCategory.RESULT_LIMIT_REACHED
        basis = labels.result_limit_unknown
    elif result_limit_reached:
        category = CompletenessCategory.RESULT_LIMIT_REACHED
        basis = labels.result_limit_reached
    elif not results_exhausted:
        category = CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED
        basis = labels.for_category(category)
    else:
        category = CompletenessCategory.COMPLETE
        basis = labels.for_category(category)

    complete = category == CompletenessCategory.COMPLETE
    return IntegrityAssessment(
        fetch_status=FetchStatus.COMPLETE if complete else FetchStatus.PARTIAL,
        is_truncated=not complete,
        complete_for_requested_scope=complete,
        completeness_category=category,
        completeness_basis=basis,
        deficiencies=deficiency_tuple,
    )
