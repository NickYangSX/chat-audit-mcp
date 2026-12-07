"""命题编译：EXISTS / ABSENT → 固定义务集合（含 fatality 分配）。

Contract: docs/erc-p0-plan.md §3.2, §3.3, §4.3.

Pure function. No network, storage, LLM, or receipt side effects.
``fatality`` is decided here from the proposition type -- never accepted from
the caller. The compiler must always emit a non-empty, expected obligation set.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    ERCValidationError,
    EvidenceRequirement,
    Fatality,
    PropositionType,
)

EXISTENCE_WITNESS = "EXISTENCE_WITNESS"
COVERAGE_VERIFIED = "COVERAGE_VERIFIED"
QUERY_COMPLETE = "QUERY_COMPLETE"
COUNTEREXAMPLE_ABSENT = "COUNTEREXAMPLE_ABSENT"

EXISTS_OBLIGATIONS = (EXISTENCE_WITNESS,)
ABSENT_OBLIGATIONS = (COVERAGE_VERIFIED, QUERY_COMPLETE, COUNTEREXAMPLE_ABSENT)


@dataclass(frozen=True)
class ObligationSpec:
    """Compiler output: an obligation id with its compiler-assigned fatality."""

    id: str
    fatality: Fatality


def compile_requirement(requirement: EvidenceRequirement) -> tuple[ObligationSpec, ...]:
    """Compile a proposition into its fixed, non-empty obligation set.

    * EXISTS: ``EXISTENCE_WITNESS`` = fatal.
    * ABSENT: ``COVERAGE_VERIFIED``, ``QUERY_COMPLETE``,
      ``COUNTEREXAMPLE_ABSENT`` = fatal.
    """
    if not isinstance(requirement, EvidenceRequirement):
        raise ERCValidationError("requirement: expected EvidenceRequirement")
    prop_type = requirement.proposition.type
    if prop_type is PropositionType.EXISTS:
        ids = EXISTS_OBLIGATIONS
    elif prop_type is PropositionType.ABSENT:
        ids = ABSENT_OBLIGATIONS
    else:  # guarded by Enum, but keep the invariant explicit
        raise ERCValidationError(f"proposition.type: unsupported {prop_type!r}")
    specs = tuple(ObligationSpec(obligation_id, Fatality.FATAL) for obligation_id in ids)
    if not specs:
        raise ERCValidationError("compiler produced an empty obligation set")
    return specs
