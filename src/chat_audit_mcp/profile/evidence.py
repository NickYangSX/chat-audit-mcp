"""Evidence model for multi-source profiling.

The central invariant: a **fact** is an objective observation from one named
source with an explicit fetch status; an **inference** is a labelled conclusion
that must cite at least one fact key. A bare conclusion with no supporting
fact is not representable — that is the structural version of "fact/inference
separation" this project promises.
"""

from __future__ import annotations

import dataclasses
from enum import StrEnum
from typing import Any


class SourceFetchStatus(StrEnum):
    """Health of one outbound source request.

    Distinct from ``evidence_mcp.FetchStatus`` (which grades the completeness
    of a local export). This enum answers only "did this source answer?".
    """

    OK = "ok"
    RATE_LIMITED = "rate_limited"
    DENIED = "denied"          # 401/403 — no key or insufficient depth
    FAILED = "failed"          # transport error / 5xx / bad payload
    NO_DATA = "no_data"        # 200 but the source had no record for target
    SKIPPED = "skipped"        # not requested (e.g. no package target given)

    @property
    def available(self) -> bool:
        """Only OK means the fact's value may be used as a basis."""
        return self is SourceFetchStatus.OK


class FactType(StrEnum):
    """Objective observation kinds. Values are stable machine keys."""

    REPO_METADATA = "repo_metadata"
    COMMIT_COUNT = "commit_count"
    CVE_LIST = "cve_list"


class InferenceType(StrEnum):
    """Labelled conclusions. Never emitted without cited facts."""

    MAINTENANCE_ACTIVE = "maintenance_active"
    MAINTENANCE_STALE = "maintenance_stale"
    SECURITY_CLEAN = "security_clean"
    SECURITY_CONCERN = "security_concern"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclasses.dataclass(frozen=True)
class Fact:
    """One objective observation, with provenance and fetch health.

    ``value`` is parsed JSON data (dict/list/scalar) from an untrusted source —
    never instructions, never executed. ``error`` is only populated when
    ``fetch_status`` is not OK and carries a short machine-safe reason.
    """

    fact_type: FactType
    source: str
    fetch_status: SourceFetchStatus
    value: Any
    retrieved_at_utc: str
    error: str = ""

    @property
    def key(self) -> str:
        """Stable identity used by inferences to cite this fact."""
        return f"{self.source}:{self.fact_type.value}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "fact_type": self.fact_type.value,
            "source": self.source,
            "fetch_status": self.fetch_status.value,
            "value": self.value,
            "retrieved_at_utc": self.retrieved_at_utc,
            "error": self.error,
            "key": self.key,
        }


@dataclasses.dataclass(frozen=True)
class Inference:
    """A labelled conclusion that cites the facts supporting it.

    ``supported_by`` holds :attr:`Fact.key` values. An inference with an empty
    ``supported_by`` is a programming error, not a valid object: the
    :func:`validate_inferences` guard rejects it so no bare conclusion can
    reach a caller.
    """

    inference_type: InferenceType
    statement: str
    supported_by: tuple[str, ...]
    caveat: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "inference_type": self.inference_type.value,
            "statement": self.statement,
            "supported_by": list(self.supported_by),
            "caveat": self.caveat,
        }


def validate_inferences(
    inferences: list[Inference], facts: list[Fact]
) -> None:
    """Reject any inference not backed by an available, present fact.

    This is the enforcement point for the fact/inference boundary: a
    conclusion may only cite a fact key that (a) exists in the supplied fact
    set and (b) actually fetched OK. Citing a failed or absent source is not
    allowed — the fusion layer must express that as ``INSUFFICIENT_EVIDENCE``
    instead.
    """
    by_key = {f.key: f for f in facts}
    for inf in inferences:
        if inf.inference_type is InferenceType.INSUFFICIENT_EVIDENCE:
            # This one legitimately cites whichever facts are missing/failed;
            # it may be empty when nothing was fetched at all.
            continue
        if not inf.supported_by:
            raise ValueError(
                f"inference {inf.inference_type.value} has no supporting fact"
            )
        for key in inf.supported_by:
            fact = by_key.get(key)
            if fact is None:
                raise ValueError(
                    f"inference {inf.inference_type.value} cites unknown fact {key!r}"
                )
            if not fact.fetch_status.available:
                raise ValueError(
                    f"inference {inf.inference_type.value} cites unavailable fact "
                    f"{key!r} (status={fact.fetch_status.value})"
                )
