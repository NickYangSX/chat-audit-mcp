"""逐项义务判定 + 整体归并（纯函数，无 receipt / 无外部副作用）。

Contract: docs/erc-p0-plan.md §3.2–§3.4, §3.6 测试向量, §4.3.

The three-stage core (receipt and adapter are separate P0 steps)::

    specs = compile_requirement(requirement)
    screen = validate_evidence(evidence, requirement.proposition, snapshot_id)
    results = evaluate_obligations(specs, requirement.proposition, declaration, screen)
    overall = derive_overall(results)

Conservative rules that make the vectors pass:

* ABSENT ``pass`` needs BOTH coverage verified-over-range AND query complete.
* A matching-but-unverified candidate blocks a hard ``fail``/``pass`` conclusion:
  it never counts as a witness, but it also never licenses "proven absent".
* Irrelevant evidence (different match kind / value) is filtered out and has
  no effect (vector #12).
"""

from __future__ import annotations

from datetime import datetime

from .evidence import EvidenceScreen, validate_evidence
from .models import (
    ERCValidationError,
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    Fatality,
    Obligation,
    ObligationStatus,
    OverallStatus,
    Proposition,
    QueryVerificationStatus,
    ReasonCode,
    TimeRange,
    VerificationStatus,
)
from .propositions import (
    COUNTEREXAMPLE_ABSENT,
    COVERAGE_VERIFIED,
    EXISTENCE_WITNESS,
    QUERY_COMPLETE,
    ObligationSpec,
    compile_requirement,
)


RULES_VERSION = "0.1.1"
JUDGE_VERSION = "0.1.1"


def _instant(value: str) -> datetime:
    """Parse a model-normalized UTC RFC3339 string for range comparison."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _covers(outer: TimeRange, inner: TimeRange) -> bool:
    """True when ``outer`` contains the whole half-open ``inner`` interval."""
    return _instant(outer.start) <= _instant(inner.start) and _instant(
        outer.end
    ) >= _instant(inner.end)


def _outcome(
    spec: ObligationSpec,
    status: ObligationStatus,
    code: ReasonCode,
    reason: str,
) -> Obligation:
    return Obligation(spec.id, status, spec.fatality, code, reason)


def evaluate_obligations(
    specs: tuple[ObligationSpec, ...],
    proposition: Proposition,
    declaration: EvidenceDeclaration,
    screen: EvidenceScreen,
) -> tuple[Obligation, ...]:
    """Judge each compiled obligation against the declaration and screen.

    ``fatality`` comes only from the compiler spec; it is never recomputed
    from declaration data here.
    """
    if not isinstance(specs, tuple) or not specs:
        raise ERCValidationError("specs: expected a non-empty tuple of ObligationSpec")
    if not isinstance(proposition, Proposition):
        raise ERCValidationError("proposition: expected Proposition")
    if not isinstance(declaration, EvidenceDeclaration):
        raise ERCValidationError("declaration: expected EvidenceDeclaration")
    if not isinstance(screen, EvidenceScreen):
        raise ERCValidationError("screen: expected EvidenceScreen")

    coverage = declaration.coverage_verification
    coverage_ok = (
        coverage.status is VerificationStatus.VERIFIED
        and coverage.verified_range is not None
        and _covers(coverage.verified_range, proposition.range)
    )
    query_ok = declaration.query_verification.status is QueryVerificationStatus.COMPLETE
    found = bool(screen.witnesses)
    candidate = bool(screen.candidates)

    results: list[Obligation] = []
    for spec in specs:
        if spec.id == EXISTENCE_WITNESS:
            if found:
                status, code, reason = (
                    ObligationStatus.PASS,
                    ReasonCode.WITNESS_FOUND,
                    "valid witness found",
                )
            elif candidate:
                status, code, reason = (
                    ObligationStatus.UNKNOWN,
                    ReasonCode.CANDIDATE_UNVERIFIED,
                    "matching but unverified candidate",
                )
            elif coverage_ok and query_ok:
                status, code, reason = (
                    ObligationStatus.FAIL,
                    ReasonCode.NO_WITNESS_IN_COMPLETE_SCOPE,
                    "no witness in verified, complete scope",
                )
            else:
                status, code, reason = (
                    ObligationStatus.UNKNOWN,
                    ReasonCode.SCOPE_UNPROVEN,
                    "scope or query not proven",
                )
        elif spec.id == COVERAGE_VERIFIED:
            if coverage_ok:
                status, code, reason = (
                    ObligationStatus.PASS,
                    ReasonCode.COVERAGE_OK,
                    "coverage verified over proposition range",
                )
            else:
                status, code, reason = (
                    ObligationStatus.UNKNOWN,
                    ReasonCode.SCOPE_UNPROVEN,
                    "coverage not verified over range",
                )
        elif spec.id == QUERY_COMPLETE:
            if query_ok:
                status, code, reason = (
                    ObligationStatus.PASS,
                    ReasonCode.QUERY_OK,
                    "query complete",
                )
            else:
                status, code, reason = (
                    ObligationStatus.UNKNOWN,
                    ReasonCode.QUERY_UNPROVEN,
                    "query incomplete or unknown",
                )
        elif spec.id == COUNTEREXAMPLE_ABSENT:
            if found:
                status, code, reason = (
                    ObligationStatus.FAIL,
                    ReasonCode.COUNTEREXAMPLE_FOUND,
                    "valid counterexample found",
                )
            elif candidate:
                status, code, reason = (
                    ObligationStatus.UNKNOWN,
                    ReasonCode.CANDIDATE_UNVERIFIED,
                    "matching but unverified candidate",
                )
            else:
                status, code, reason = (
                    ObligationStatus.PASS,
                    ReasonCode.NO_COUNTEREXAMPLE,
                    "no counterexample found",
                )
        else:
            raise ERCValidationError(f"spec.id: unknown obligation {spec.id!r}")
        results.append(_outcome(spec, status, code, reason))
    return tuple(results)


def derive_overall(results: tuple[Obligation, ...]) -> OverallStatus:
    """§3.3 fixed ordered rules. First hit wins. LLM never participates."""
    if not isinstance(results, tuple) or not results:
        raise ERCValidationError("results: expected a non-empty tuple of Obligation")
    for index, item in enumerate(results):
        if not isinstance(item, Obligation):
            raise ERCValidationError(f"results[{index}]: expected Obligation")

    if all(item.status is ObligationStatus.NOT_APPLICABLE for item in results):
        raise ERCValidationError(
            "compiler error: all obligations are not_applicable; refusing to derive satisfied"
        )
    fatal = [item for item in results if item.fatality is Fatality.FATAL]
    if any(item.status is ObligationStatus.FAIL for item in fatal):
        return OverallStatus.UNSATISFIED
    if any(item.status is ObligationStatus.UNKNOWN for item in fatal):
        return OverallStatus.INDETERMINATE
    if all(
        item.status in (ObligationStatus.PASS, ObligationStatus.NOT_APPLICABLE)
        for item in results
    ):
        return OverallStatus.SATISFIED
    return OverallStatus.PARTIALLY_SATISFIED


def run_judgment(
    requirement: "EvidenceRequirement",
    declaration: EvidenceDeclaration,
    evidence: tuple["EvidenceObject", ...],
    snapshot_id: str,
) -> tuple[OverallStatus, tuple[Obligation, ...]]:
    """Compose the three pure stages. No receipt, no I/O, no LLM."""
    if not isinstance(requirement, EvidenceRequirement):
        raise ERCValidationError("requirement: expected EvidenceRequirement")
    if not isinstance(declaration, EvidenceDeclaration):
        raise ERCValidationError("declaration: expected EvidenceDeclaration")
    if not isinstance(evidence, tuple):
        raise ERCValidationError("evidence: expected tuple (use from_dict)")
    for index, item in enumerate(evidence):
        if not isinstance(item, EvidenceObject):
            raise ERCValidationError(f"evidence[{index}]: expected EvidenceObject")
    specs = compile_requirement(requirement)
    screen = validate_evidence(evidence, requirement.proposition, snapshot_id)
    results = evaluate_obligations(specs, requirement.proposition, declaration, screen)
    return derive_overall(results), results

