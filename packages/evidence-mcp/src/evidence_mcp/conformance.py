"""Public conformance suite for third-party evidence adapters.

This is the portable acceptance standard for ``evidence_mcp``. It is a library
module, not a pytest module: a developer who implements an adapter against the
public API can import these checks from their own test suite and prove their
adapter behaves to contract, without importing chat-audit-mcp or reading its
source.

The suite deliberately separates two kinds of verification that must not be
confused:

* **Gate verdicts** (``bundle.assess()``) -- structural: do the five gate
  facts map to the correct ``CompletenessCategory``?
* **Coverage semantics** (``adapt_completeness()`` + bundle construction) --
  semantic: is a coverage claim actually *backed*, or merely declared?
  ``bundle.assess()`` does **not** validate ``verified_range``, pagination
  exhaustion for verification, or parse-error counts, so those checks live
  here and on the ERC path, never on the structural path.

Design rules:

* Zero runtime dependencies (standard library + this package only).
* No ``pytest`` import -- the caller owns the test runner.
* Deterministic: every check is a pure function of its input.
* Unknown is never coerced to ``False``/``0``; this suite fails an adapter
  that does so.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from .completeness import (
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
    assess_completeness,
)
from .contract import (
    ContractValidationError,
    EvidenceAdapter,
    EvidenceBundle,
    EvidenceRequest,
)
from .erc.adapter import adapt_completeness
from .erc.models import TimeRange, VerificationStatus

SUITE_VERSION = "0.1.0"

TRACK_GATE = "gate"
TRACK_TERMINAL = "terminal"
TRACK_COVERAGE = "coverage"
TRACK_METAMORPHIC = "metamorphic"
TRACK_ADAPTER = "adapter"


# ---------------------------------------------------------------------------
# Report types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConformanceResult:
    """One check outcome. ``detail`` explains a failure in plain language."""

    case_id: str
    track: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class ConformanceReport:
    """Immutable collection of check outcomes."""

    results: tuple[ConformanceResult, ...]

    @property
    def ok(self) -> bool:
        return all(item.passed for item in self.results)

    @property
    def failures(self) -> tuple[ConformanceResult, ...]:
        return tuple(item for item in self.results if not item.passed)

    def summary(self) -> str:
        passed = len(self.results) - len(self.failures)
        verdict = "PASS" if self.ok else "FAIL"
        return (
            f"{verdict} {passed}/{len(self.results)} checks "
            f"(suite {SUITE_VERSION})"
        )

    def __add__(self, other: ConformanceReport) -> ConformanceReport:
        return ConformanceReport(self.results + other.results)


def _result(case_id: str, track: str, passed: bool, detail: str) -> ConformanceResult:
    return ConformanceResult(case_id, track, passed, detail)


# ---------------------------------------------------------------------------
# Shared fixtures (public so third parties can build comparable bundles)
# ---------------------------------------------------------------------------


def passing_bundle(**overrides: Any) -> EvidenceBundle:
    """A bundle that satisfies all five gates; override any fact for a case."""
    values: dict[str, Any] = {
        "source_exhausted": True,
        "record_errors": 0,
        "scope_coverage_proven": True,
        "results_exhausted": True,
        "cap_has_more": False,
        "basis_refs": ("conformance://ref-1",),
    }
    values.update(overrides)
    return EvidenceBundle(**values)  # type: ignore[arg-type]


def default_request() -> EvidenceRequest:
    return EvidenceRequest(start=QUERY_START, end=QUERY_END)


QUERY_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
QUERY_END = datetime(2026, 2, 1, tzinfo=timezone.utc)
DEFAULT_QUERY_RANGE = TimeRange("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


# ---------------------------------------------------------------------------
# Track 1: the 11-scenario matrix, mapped onto real evidence paths
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GateCase:
    id: str
    description: str
    bundle: EvidenceBundle
    expected_category: CompletenessCategory
    expected_complete: bool
    expected_basis: str | None = None


G01_ALL_GATES_PASS = "G01"
G02_EOF_NOT_REACHED = "G02"
G03_RECORD_ERRORS = "G03"
G04_SCOPE_UNPROVEN = "G04"
G05_PAGINATION_OPEN = "G05"
G06_CAP_CONFIRMED = "G06"
G07_CAP_UNKNOWN = "G07"
G08_BOUNDS_ALONE = "G08"
G09_CAP_AT_LIMIT_NO_EXTRA = "G09"
G10_FETCH_FAILED = "G10"
G11_ACCESS_DENIED = "G11"


def gate_matrix() -> tuple[GateCase, ...]:
    """Scenarios 1-7 of the review matrix as gate-verdict cases.

    Scenarios 8/10/11 are not expressible as ``EvidenceBundle`` gate facts;
    they are covered by ``coverage_semantics()`` and ``terminal_matrix()``.
    Scenario 9 is both a polarity case here (cap=False passes) and a
    metamorphic case below.
    """
    return (
        GateCase(
            G01_ALL_GATES_PASS,
            "source exhausted + zero errors + coverage proven + "
            "pagination exhausted + no cap omission -> complete",
            passing_bundle(),
            CompletenessCategory.COMPLETE,
            True,
        ),
        GateCase(
            G02_EOF_NOT_REACHED,
            "source scan not exhausted -> partial",
            passing_bundle(source_exhausted=False),
            CompletenessCategory.SOURCE_SCAN_INCOMPLETE,
            False,
        ),
        GateCase(
            G03_RECORD_ERRORS,
            "in-scope parse errors present -> partial",
            passing_bundle(record_errors=2),
            CompletenessCategory.RECORD_ERRORS,
            False,
        ),
        GateCase(
            G04_SCOPE_UNPROVEN,
            "requested scope not proven -> partial",
            passing_bundle(scope_coverage_proven=False, basis_refs=()),
            CompletenessCategory.SCOPE_COVERAGE_UNPROVEN,
            False,
        ),
        GateCase(
            G05_PAGINATION_OPEN,
            "pagination still has a next page -> partial",
            passing_bundle(results_exhausted=False),
            CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED,
            False,
        ),
        GateCase(
            G06_CAP_CONFIRMED,
            "confirmed cap omission -> partial",
            passing_bundle(cap_has_more=True),
            CompletenessCategory.RESULT_LIMIT_REACHED,
            False,
            "result_limit_reached",
        ),
        GateCase(
            G07_CAP_UNKNOWN,
            "cap state unknown -> partial, distinct from confirmed",
            passing_bundle(cap_has_more=None),
            CompletenessCategory.RESULT_LIMIT_REACHED,
            False,
            "result_limit_unknown",
        ),
        GateCase(
            G09_CAP_AT_LIMIT_NO_EXTRA,
            "result cap false -> no automatic omission assumption; "
            "reaching a limit without extra matches must not fail",
            passing_bundle(cap_has_more=False),
            CompletenessCategory.COMPLETE,
            True,
        ),
    )


def assess_gate_matrix() -> ConformanceReport:
    """Verify the five-gate verdict mapping (structural, not semantic)."""
    outcomes: list[ConformanceResult] = []
    for case in gate_matrix():
        actual = case.bundle.assess()
        problems: list[str] = []
        if actual.completeness_category is not case.expected_category:
            problems.append(
                f"category {actual.completeness_category.value!r} != "
                f"{case.expected_category.value!r}"
            )
        if actual.complete_for_requested_scope is not case.expected_complete:
            problems.append(
                f"complete_for_requested_scope "
                f"{actual.complete_for_requested_scope!r} != "
                f"{case.expected_complete!r}"
            )
        if case.expected_basis is not None and actual.completeness_basis != case.expected_basis:
            problems.append(
                f"basis {actual.completeness_basis!r} != {case.expected_basis!r}"
            )
        outcomes.append(
            _result(case.id, TRACK_GATE, not problems, "; ".join(problems) or case.description)
        )
    return ConformanceReport(tuple(outcomes))


def terminal_matrix() -> ConformanceReport:
    """Scenarios 10/11: terminal fetch states bypass the five gates entirely.

    ``EvidenceBundle`` intentionally has no terminal-status field. An adapter
    that reads a file or hits permissions reports these through the core
    ``assess_completeness(terminal_status=...)`` path, not by faking gate facts.
    """
    outcomes: list[ConformanceResult] = []
    for case_id, status, expected in (
        (G10_FETCH_FAILED, FetchStatus.FAILED, CompletenessCategory.FAILED),
        (G11_ACCESS_DENIED, FetchStatus.DENIED, CompletenessCategory.DENIED),
    ):
        actual = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
            terminal_status=status,
        )
        passed = (
            actual.fetch_status is status
            and actual.completeness_category is expected
            and actual.complete_for_requested_scope is False
        )
        detail = (
            f"{status.value} -> {actual.completeness_category.value}; "
            "terminal state must not be reported complete"
        )
        outcomes.append(_result(case_id, TRACK_TERMINAL, passed, detail))
    return ConformanceReport(tuple(outcomes))


# ---------------------------------------------------------------------------
# Track 2: coverage semantics -- declaration vs. proof
# ---------------------------------------------------------------------------


def coverage_semantics() -> ConformanceReport:
    """The reviewer's must-verify items, on the paths that actually enforce them.

    These checks guard against treating structural validation as semantic
    verification. ``bundle.assess()`` does not inspect ``verified_range``,
    pagination-for-verification or parse-error counts; those live on the ERC
    ``adapt_completeness()`` path and are checked here separately.
    """
    outcomes: list[ConformanceResult] = []

    # C01: a coverage claim with no checkable refs must be refused at
    # construction -- non-empty refs are necessary but not sufficient.
    try:
        passing_bundle(scope_coverage_proven=True, basis_refs=())
    except ContractValidationError:
        outcomes.append(_result("C01_NO_BASIS_REFS", TRACK_COVERAGE, True,
                                "empty basis_refs with coverage=True rejected"))
    else:
        outcomes.append(_result("C01_NO_BASIS_REFS", TRACK_COVERAGE, False,
                                "coverage=True was accepted with empty basis_refs"))

    assessment = passing_bundle().assess()

    # C02: verified_range outside query_range must downgrade to declared_only.
    # All other can_verify inputs must pass so the range check is the sole
    # reason for downgrade -- otherwise PAGINATION/ERRORS_UNKNOWN short-circuits
    # and the range-specific reason is never produced.
    adapted = adapt_completeness(
        assessment,
        snapshot_id="conformance-snap",
        query_range=DEFAULT_QUERY_RANGE,
        query_filters=(),
        pagination_exhausted=True,
        parse_errors=0,
        basis_refs=("conformance://ref-1",),
        verified_range=TimeRange("2026-03-01T00:00:00Z", "2026-04-01T00:00:00Z"),
    )
    passed = (
        adapted.declaration.coverage_verification.status is VerificationStatus.DECLARED_ONLY
        and "VERIFIED_RANGE_OUTSIDE_QUERY_RANGE" in adapted.downgrade_reasons
    )
    outcomes.append(_result(
        "C02_RANGE_OUTSIDE_QUERY", TRACK_COVERAGE, passed,
        "verified_range outside query_range must stay declared_only",
    ))

    # C03/C04: pagination unknown or parse errors present cannot upgrade
    # coverage to verified, even when the gate verdict is complete.
    for case_id, kwargs, reason in (
        ("C03_PAGINATION_UNKNOWN",
         {"pagination_exhausted": None, "parse_errors": 0},
         "PAGINATION_EXHAUSTION_UNKNOWN"),
        ("C04_PARSE_ERRORS",
         {"pagination_exhausted": True, "parse_errors": 2},
         None),
    ):
        adapted = adapt_completeness(
            assessment,
            snapshot_id="conformance-snap",
            query_range=DEFAULT_QUERY_RANGE,
            query_filters=(),
            basis_refs=("conformance://ref-1",),
            verified_range=DEFAULT_QUERY_RANGE,
            **kwargs,
        )
        status = adapted.declaration.coverage_verification.status
        ok = status is VerificationStatus.DECLARED_ONLY
        if reason is not None and reason not in adapted.downgrade_reasons:
            ok = False
        outcomes.append(_result(
            case_id, TRACK_COVERAGE, ok,
            f"{kwargs} must keep coverage declared_only, got {status.value}",
        ))

    # C05: equal boundary timestamps alone are descriptive, not proof of an
    # absence of internal gaps. A bundle carrying only bounds cannot claim
    # coverage and cannot be complete.
    bounds_only = passing_bundle(
        scope_coverage_proven=False,
        basis_refs=(),
        declared_start=QUERY_START,
        declared_end=QUERY_END,
        observed_first=QUERY_START,
        observed_last=QUERY_END,
    )
    ok = (
        bounds_only.assess().completeness_category
        is CompletenessCategory.SCOPE_COVERAGE_UNPROVEN
        and bounds_only.to_dict()["observed_last"] == "2026-02-01T00:00:00Z"
    )
    outcomes.append(_result(
        G08_BOUNDS_ALONE, TRACK_COVERAGE, ok,
        "equal declared/observed bounds must not prove coverage",
    ))

    return ConformanceReport(tuple(outcomes))


# ---------------------------------------------------------------------------
# Track 3: metamorphic rules -- the three hard promises
# ---------------------------------------------------------------------------


def _strength(assessment: IntegrityAssessment) -> int:
    """Monotonic strength used by the evidence-reduction rule."""
    if assessment.fetch_status in (FetchStatus.FAILED, FetchStatus.DENIED):
        return 0
    return 1 if assessment.complete_for_requested_scope else 0


def metamorphic_checks() -> ConformanceReport:
    """Change one fact and require the verdict move only in the allowed direction.

    Three promises:

    * an unknown gate fact is never converted to ``False``/``0`` and passed;
    * removing evidence never makes the conclusion stronger;
    * adding irrelevant (descriptive) evidence never makes it weaker.
    """
    outcomes: list[ConformanceResult] = []
    base = passing_bundle()
    base_assessment = base.assess()

    # Promise 1: every unknown gate fails; cap-unknown keeps its own basis.
    for case_id, field in (
        ("M01_SOURCE_UNKNOWN", "source_exhausted"),
        ("M01_RECORD_UNKNOWN", "record_errors"),
        ("M01_SCOPE_UNKNOWN", "scope_coverage_proven"),
        ("M01_PAGINATION_UNKNOWN", "results_exhausted"),
        ("M01_CAP_UNKNOWN", "cap_has_more"),
    ):
        degraded = replace(base, **{field: None})
        actual = degraded.assess()
        ok = actual.complete_for_requested_scope is False
        if field == "cap_has_more":
            ok = ok and actual.completeness_basis == "result_limit_unknown"
        outcomes.append(_result(
            case_id, TRACK_METAMORPHIC, ok,
            f"{field}=None must fail; unknown is not false",
        ))

    # Promise 2: degrading any gate from passing to unknown cannot increase
    # strength; it must actually drop the complete verdict.
    for case_id, field, weaker in (
        ("M02_SOURCE_REDUCED", "source_exhausted", None),
        ("M02_RECORD_REDUCED", "record_errors", None),
        ("M02_SCOPE_REDUCED", "scope_coverage_proven", None),
        ("M02_PAGINATION_REDUCED", "results_exhausted", None),
        ("M02_CAP_REDUCED", "cap_has_more", None),
        ("M02_CAP_CONFIRMED", "cap_has_more", True),
    ):
        reduced = replace(base, **{field: weaker}).assess()
        ok = _strength(reduced) <= _strength(base_assessment)
        if weaker is None or weaker is True:
            ok = ok and reduced.complete_for_requested_scope is False
        outcomes.append(_result(
            case_id, TRACK_METAMORPHIC, ok,
            f"weakening {field} must not strengthen the verdict",
        ))

    # Promise 3: descriptive bounds are irrelevant to the gate verdict; adding
    # them must leave the category unchanged.
    enriched = passing_bundle(
        declared_start=QUERY_START,
        declared_end=QUERY_END,
        observed_first=QUERY_START,
        observed_last=QUERY_END,
    )
    ok = (
        enriched.assess().completeness_category
        is base_assessment.completeness_category
    )
    outcomes.append(_result(
        "M03_IRRELEVANT_BOUNDS", TRACK_METAMORPHIC, ok,
        "adding descriptive timestamp bounds must not change the verdict",
    ))

    return ConformanceReport(tuple(outcomes))


# ---------------------------------------------------------------------------
# Track 4: third-party adapter contract
# ---------------------------------------------------------------------------


def check_adapter_contract(adapter: Any, request: EvidenceRequest | None = None) -> ConformanceReport:
    """Validate an adapter built only against the public ``evidence_mcp`` API.

    A third party can call this from their own tests::

        from evidence_mcp.conformance import check_adapter_contract

        def test_my_adapter():
            report = check_adapter_contract(MyAdapter(), my_request)
            assert report.ok, report.summary()

    It checks structural conformance (Protocol shape, return type, serialization
    round-trip, unknown preservation). Semantic acceptance is defined by the
    other tracks, which a verifier applies to the returned bundle.
    """
    outcomes: list[ConformanceResult] = []
    req = request if request is not None else default_request()

    outcomes.append(_result(
        "A01_PROTOCOL_SHAPE", TRACK_ADAPTER, isinstance(adapter, EvidenceAdapter),
        "adapter must satisfy the runtime-checkable EvidenceAdapter protocol",
    ))

    try:
        bundle = adapter.collect_evidence(req)
    except Exception as exc:  # noqa: BLE001 - surface any adapter failure
        outcomes.append(_result(
            "A02_COLLECT_RETURNS_BUNDLE", TRACK_ADAPTER, False,
            f"collect_evidence raised {type(exc).__name__}: {exc}",
        ))
        return ConformanceReport(tuple(outcomes))

    outcomes.append(_result(
        "A02_COLLECT_RETURNS_BUNDLE", TRACK_ADAPTER,
        isinstance(bundle, EvidenceBundle),
        f"collect_evidence returned {type(bundle).__name__}, expected EvidenceBundle",
    ))
    if not isinstance(bundle, EvidenceBundle):
        return ConformanceReport(tuple(outcomes))

    try:
        roundtrip = EvidenceBundle.from_dict(bundle.to_dict())
        ok = roundtrip == bundle
        detail = "to_dict/from_dict round-trip must preserve the bundle"
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"serialization failed: {type(exc).__name__}: {exc}"
    outcomes.append(_result("A03_SERIALIZATION_ROUNDTRIP", TRACK_ADAPTER, ok, detail))

    wire = bundle.to_dict()
    unknown_fields = ("source_exhausted", "record_errors", "scope_coverage_proven",
                      "results_exhausted", "cap_has_more")
    fabricated = [field for field in unknown_fields
                  if getattr(bundle, field) is None and wire[field] is not None]
    outcomes.append(_result(
        "A04_UNKNOWN_PRESERVED", TRACK_ADAPTER, not fabricated,
        f"unknown facts must serialize to null; fabricated: {fabricated}",
    ))

    try:
        verdict = bundle.assess()
        ok = isinstance(verdict, IntegrityAssessment)
        detail = "bundle.assess() must return a valid IntegrityAssessment"
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"assess() failed: {type(exc).__name__}: {exc}"
    outcomes.append(_result("A05_ASSESS_VALID", TRACK_ADAPTER, ok, detail))

    return ConformanceReport(tuple(outcomes))


# ---------------------------------------------------------------------------
# Aggregate entry point
# ---------------------------------------------------------------------------


def run_standard_suite(
    adapter: Any | None = None,
    request: EvidenceRequest | None = None,
) -> ConformanceReport:
    """Run every standard track; adapter checks are optional.

    A verifier can use this as the single public acceptance entry point, then
    assert ``report.ok``. The suite never imports chat-audit-mcp.
    """
    report = (
        assess_gate_matrix()
        + terminal_matrix()
        + coverage_semantics()
        + metamorphic_checks()
    )
    if adapter is not None:
        report = report + check_adapter_contract(adapter, request)
    return report


__all__ = [
    "SUITE_VERSION",
    "TRACK_GATE",
    "TRACK_TERMINAL",
    "TRACK_COVERAGE",
    "TRACK_METAMORPHIC",
    "TRACK_ADAPTER",
    "ConformanceResult",
    "ConformanceReport",
    "GateCase",
    "passing_bundle",
    "default_request",
    "QUERY_START",
    "QUERY_END",
    "DEFAULT_QUERY_RANGE",
    "gate_matrix",
    "assess_gate_matrix",
    "terminal_matrix",
    "coverage_semantics",
    "metamorphic_checks",
    "check_adapter_contract",
    "run_standard_suite",
]
