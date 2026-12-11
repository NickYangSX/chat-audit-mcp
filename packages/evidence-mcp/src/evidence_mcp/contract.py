"""Source-neutral evidence contract for third-party adapters.

This module is the public, portable surface of ``evidence_mcp``. It defines
what a caller asks for (``EvidenceRequest``), what an adapter observed
(``EvidenceBundle``), and how an adapter is structured (``EvidenceAdapter``).

Design rules fixed in stage 3.2:

- No runtime dependencies, no I/O, no LLM, no source-specific fields.
- Unknown evidence stays ``None``. It is never coerced to ``False`` or ``0``
  just to satisfy a type.
- Internal values use ``datetime``; the wire format uses UTC RFC 3339 ``Z``
  strings with an explicit serializer. Python's default JSON encoder is not
  the protocol.
- A coverage claim of ``True`` must be backed by non-empty ``basis_refs``;
  this is validated at construction so a bare boolean cannot overclaim.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from .completeness import (
    BasisLabels,
    IntegrityAssessment,
    assess_completeness,
)


class ContractValidationError(ValueError):
    """Raised when a contract value is malformed or overclaims its evidence."""


def _parse_utc(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ContractValidationError(f"{label}: expected non-empty RFC 3339 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractValidationError(f"{label}: invalid RFC 3339 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ContractValidationError(f"{label}: timestamp must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _fmt_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _opt_bool(value: Any, label: str) -> bool | None:
    if value is not None and type(value) is not bool:
        raise ContractValidationError(f"{label}: expected bool or None")
    return value


def _opt_int(value: Any, label: str) -> int | None:
    if value is not None and (type(value) is not int or value < 0):
        raise ContractValidationError(f"{label}: expected non-negative int or None")
    return value


def _ref_tuple(value: Any, label: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise ContractValidationError(f"{label}: expected a list/tuple of strings")
    refs = tuple(value)
    for index, ref in enumerate(refs):
        if not isinstance(ref, str) or not ref:
            raise ContractValidationError(f"{label}[{index}]: expected non-empty str")
    if len(refs) != len(set(refs)):
        raise ContractValidationError(f"{label}: duplicate basis refs")
    return refs


@dataclass(frozen=True)
class EvidenceRequest:
    """What the caller asks for. Never carries an adapter's conclusion.

    The interval is half-open ``[start, end)``. ``max_messages`` is a request
    cap, not observed evidence; a stream adapter may leave it ``None``.
    """

    start: datetime
    end: datetime
    query_filters: tuple[Any, ...] = ()
    max_messages: int | None = None
    page_size: int | None = None
    offset: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.start, datetime) or not isinstance(self.end, datetime):
            raise ContractValidationError("EvidenceRequest: start/end must be datetime")
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ContractValidationError("EvidenceRequest: start/end must be timezone-aware")
        if self.end <= self.start:
            raise ContractValidationError("EvidenceRequest: end must be after start")
        if not isinstance(self.query_filters, tuple):
            raise ContractValidationError("EvidenceRequest: query_filters must be a tuple")
        _opt_int(self.max_messages, "max_messages")
        _opt_int(self.page_size, "page_size")
        if type(self.offset) is not int or self.offset < 0:
            raise ContractValidationError("offset: expected non-negative int")

    @classmethod
    def from_dict(cls, data: Any) -> EvidenceRequest:
        if not isinstance(data, dict):
            raise ContractValidationError("EvidenceRequest.from_dict: expected object")
        missing = {"start", "end"} - data.keys()
        if missing:
            raise ContractValidationError(
                f"EvidenceRequest.from_dict: missing {sorted(missing)}"
            )
        return cls(
            start=_parse_utc(data["start"], "start"),
            end=_parse_utc(data["end"], "end"),
            query_filters=tuple(data.get("query_filters", ())),
            max_messages=_opt_int(data.get("max_messages"), "max_messages"),
            page_size=_opt_int(data.get("page_size"), "page_size"),
            offset=data.get("offset", 0),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": _fmt_utc(self.start),
            "end": _fmt_utc(self.end),
            "query_filters": list(self.query_filters),
            "max_messages": self.max_messages,
            "page_size": self.page_size,
            "offset": self.offset,
        }


@dataclass(frozen=True)
class EvidenceBundle:
    """What an adapter actually observed, in source-neutral terms.

    Field groups mirror the five gates but stay flat (no nested dataclasses).
    Each gate fact is ``bool | None`` / ``int | None``; ``None`` means the
    adapter could not determine it and is never read as ``False`` or ``0``.

    ``results_exhausted`` and ``cap_has_more`` have opposite polarities:
    ``results_exhausted=True`` means pagination is done (pass), while
    ``cap_has_more=True`` means a confirmed omission by the cap (fail).
    ``cap_has_more=None`` means the cap state is unknown (fail).

    ``basis_refs`` are checkable references (snapshot id, offsets, ranges,
    record ids) that let a downstream verifier inspect a coverage claim.
    ``coverage_proven=True`` requires at least one ref; declared/observed
    bounds alone never prove absence of internal gaps.
    """

    source_exhausted: bool | None
    record_errors: int | None
    scope_coverage_proven: bool | None
    results_exhausted: bool | None
    cap_has_more: bool | None
    basis_refs: tuple[str, ...] = ()
    declared_start: datetime | None = None
    declared_end: datetime | None = None
    observed_first: datetime | None = None
    observed_last: datetime | None = None

    def __post_init__(self) -> None:
        _opt_bool(self.source_exhausted, "source_exhausted")
        _opt_int(self.record_errors, "record_errors")
        _opt_bool(self.scope_coverage_proven, "scope_coverage_proven")
        _opt_bool(self.results_exhausted, "results_exhausted")
        _opt_bool(self.cap_has_more, "cap_has_more")
        if not isinstance(self.basis_refs, tuple):
            raise ContractValidationError("basis_refs: expected tuple (use from_dict)")
        _ref_tuple(self.basis_refs, "basis_refs")
        for label in ("declared_start", "declared_end", "observed_first", "observed_last"):
            value = getattr(self, label)
            if value is not None and not isinstance(value, datetime):
                raise ContractValidationError(f"{label}: expected datetime or None")
        if self.declared_start and self.declared_end and self.declared_end <= self.declared_start:
            raise ContractValidationError("declared_end must be after declared_start")
        if self.observed_first and self.observed_last and self.observed_last < self.observed_first:
            raise ContractValidationError("observed_last must not precede observed_first")
        if self.scope_coverage_proven is True and not self.basis_refs:
            raise ContractValidationError(
                "scope_coverage_proven=True requires non-empty basis_refs; "
                "bounds alone cannot prove coverage"
            )

    @classmethod
    def from_dict(cls, data: Any) -> EvidenceBundle:
        if not isinstance(data, dict):
            raise ContractValidationError("EvidenceBundle.from_dict: expected object")
        required = {
            "source_exhausted",
            "record_errors",
            "scope_coverage_proven",
            "results_exhausted",
            "cap_has_more",
        }
        missing = required - data.keys()
        if missing:
            raise ContractValidationError(
                f"EvidenceBundle.from_dict: missing {sorted(missing)}"
            )

        def instant(key: str) -> datetime | None:
            value = data.get(key)
            return None if value is None else _parse_utc(value, key)

        return cls(
            source_exhausted=_opt_bool(data["source_exhausted"], "source_exhausted"),
            record_errors=_opt_int(data["record_errors"], "record_errors"),
            scope_coverage_proven=_opt_bool(
                data["scope_coverage_proven"], "scope_coverage_proven"
            ),
            results_exhausted=_opt_bool(data["results_exhausted"], "results_exhausted"),
            cap_has_more=_opt_bool(data["cap_has_more"], "cap_has_more"),
            basis_refs=_ref_tuple(data.get("basis_refs", ()), "basis_refs"),
            declared_start=instant("declared_start"),
            declared_end=instant("declared_end"),
            observed_first=instant("observed_first"),
            observed_last=instant("observed_last"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_exhausted": self.source_exhausted,
            "record_errors": self.record_errors,
            "scope_coverage_proven": self.scope_coverage_proven,
            "results_exhausted": self.results_exhausted,
            "cap_has_more": self.cap_has_more,
            "basis_refs": list(self.basis_refs),
            "declared_start": _fmt_utc(self.declared_start) if self.declared_start else None,
            "declared_end": _fmt_utc(self.declared_end) if self.declared_end else None,
            "observed_first": _fmt_utc(self.observed_first) if self.observed_first else None,
            "observed_last": _fmt_utc(self.observed_last) if self.observed_last else None,
        }

    def assess(
        self,
        *,
        basis_labels: BasisLabels | None = None,
    ) -> IntegrityAssessment:
        """Map observed gate facts through the unchanged five-gate decision.

        ``None`` is downgraded to the failing value for that gate; this is the
        adapter's own choice of "unknown cannot prove completeness", not a
        claim that the underlying state was determined. The permanent cap
        state is passed through as tri-state so ``None`` keeps its distinct
        ``result_limit_unknown`` basis.
        """
        return assess_completeness(
            source_exhausted=self.source_exhausted is True,
            record_errors=self.record_errors if self.record_errors is not None else 1,
            scope_coverage_proven=self.scope_coverage_proven is True,
            results_exhausted=self.results_exhausted is True,
            result_limit_reached=self.cap_has_more,
            basis_labels=basis_labels,
        )


@runtime_checkable
class EvidenceAdapter(Protocol):
    """Structural interface; adapters need not import or subclass anything.

    ``isinstance`` with a runtime-checkable protocol only checks that the
    method exists. It does not validate signatures or return types; use the
    conformance suite for behavioral verification.
    """

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        ...


__all__ = [
    "ContractValidationError",
    "EvidenceRequest",
    "EvidenceBundle",
    "EvidenceAdapter",
]
