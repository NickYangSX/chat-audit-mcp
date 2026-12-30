"""Strict, protocol-facing models for the Evidence Requirement Contract.

Contract: docs/erc-p0-plan.md §4.5.

Rules enforced here:

* structures are frozen dataclasses; fixed value sets are ``Enum`` members;
* constructors validate and never coerce types silently (a caller passing a
  raw string where an enum is required is an error -- use ``from_dict``);
* ``from_dict`` / ``to_dict`` are the stable wire format. Dataclass internals
  (tuple fields, enum instances, ``Span``) are not part of the protocol;
* timestamps are normalized to UTC RFC3339 (``Z``), intervals are half-open
  ``[start, end)`` with ``start < end``;
* invalid input raises :class:`ERCValidationError`. Insufficient evidence is
  *not* an input error: it is representable with ``UNKNOWN`` / ``INDETERMINATE``
  and is produced by the judge step, not by these models.

Dependency-free: standard library only.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TypeVar

# Independent version lines. Neither is derived from the package version.
PROTOCOL_VERSION = "0.1.0"
NORMALIZATION_VERSION = "0.1.0"


class ERCValidationError(ValueError):
    """Raised for structurally invalid input. Never used for missing evidence."""


class PropositionType(str, Enum):
    EXISTS = "EXISTS"
    ABSENT = "ABSENT"


class MatchKind(str, Enum):
    EXACT_FIELD = "exact_field"


class ObligationStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class ReasonCode(str, Enum):
    """Stable machine-readable reasons. Display text lives in ``reason``."""

    WITNESS_FOUND = "witness_found"
    CANDIDATE_UNVERIFIED = "candidate_unverified"
    SCOPE_UNPROVEN = "scope_unproven"
    NO_WITNESS_IN_COMPLETE_SCOPE = "no_witness_in_complete_scope"
    COVERAGE_OK = "coverage_verified"
    QUERY_OK = "query_complete"
    QUERY_UNPROVEN = "query_incomplete_or_unknown"
    COUNTEREXAMPLE_FOUND = "counterexample_found"
    NO_COUNTEREXAMPLE = "no_counterexample"


class Fatality(str, Enum):
    FATAL = "fatal"
    NON_FATAL = "non_fatal"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    DECLARED_ONLY = "declared_only"
    CONFLICTING = "conflicting"


class QueryVerificationStatus(str, Enum):
    COMPLETE = "complete"
    TRUNCATED = "truncated"
    FILTERED = "filtered"
    UNKNOWN = "unknown"


class Repairability(str, Enum):
    REPAIRABLE = "repairable"
    UNREPAIRABLE = "unrepairable"
    UNKNOWN = "unknown"


class OverallStatus(str, Enum):
    SATISFIED = "satisfied"
    PARTIALLY_SATISFIED = "partially_satisfied"
    UNSATISFIED = "unsatisfied"
    INDETERMINATE = "indeterminate"


_E = TypeVar("_E", bound=Enum)
_T = TypeVar("_T")

# ---------------------------------------------------------------------------
# Strict input helpers. Every failure names the field that failed.
# ---------------------------------------------------------------------------


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ERCValidationError(f"{label}: expected object, got {type(value).__name__}")
    return value


def _keys(raw: Mapping[str, Any], required: set[str], label: str) -> None:
    keys = set(raw)
    missing = sorted(required - keys)
    unknown = sorted(keys - required)
    if missing:
        raise ERCValidationError(f"{label}: missing field(s): {', '.join(missing)}")
    if unknown:
        raise ERCValidationError(f"{label}: unknown field(s): {', '.join(unknown)}")


def _str(value: Any, label: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise ERCValidationError(f"{label}: expected str, got {type(value).__name__}")
    if not allow_empty and not value:
        raise ERCValidationError(f"{label}: must not be empty")
    return value


def _bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise ERCValidationError(f"{label}: expected bool, got {type(value).__name__}")
    return value


def _int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ERCValidationError(f"{label}: expected int, got {type(value).__name__}")
    return value


def _optional_bool(value: Any, label: str) -> bool | None:
    """``None`` means genuinely unknown; never collapse it to ``False``."""
    if value is None:
        return None
    return _bool(value, label)


def _optional_nonnegative_int(value: Any, label: str) -> int | None:
    """``None`` means the count is unknown; bools are rejected by ``_int``."""
    if value is None:
        return None
    result = _int(value, label)
    if result < 0:
        raise ERCValidationError(f"{label}: must be >= 0")
    return result


def _enum(value: Any, enum_cls: type[_E], label: str) -> _E:
    """Constructors accept enum members only; from_dict parses strings."""
    if not isinstance(value, enum_cls):
        raise ERCValidationError(
            f"{label}: expected {enum_cls.__name__}, got {type(value).__name__}"
        )
    return value


def _enum_from(raw: Any, enum_cls: type[_E], label: str) -> _E:
    text = _str(raw, label)
    try:
        return enum_cls(text)
    except ValueError as exc:
        allowed = ", ".join(member.value for member in enum_cls)
        raise ERCValidationError(
            f"{label}: unknown {enum_cls.__name__} {text!r}; expected one of: {allowed}"
        ) from exc


_RFC3339 = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})T(?P<time>\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<frac>\d{1,6}))?"
    r"(?P<tz>Z|[+-]\d{2}:\d{2})$"
)


def _parse_utc(value: Any, label: str) -> datetime:
    text = _str(value, label)
    match = _RFC3339.fullmatch(text)
    if match is None:
        raise ERCValidationError(
            f"{label}: expected RFC3339 timestamp with explicit timezone "
            f"(e.g. 2026-12-06T12:00:00Z), got {text!r}"
        )
    offset = "+00:00" if match.group("tz") == "Z" else match.group("tz")
    fraction = f".{match.group('frac')}" if match.group("frac") else ""
    iso = f"{match.group('date')}T{match.group('time')}{fraction}{offset}"
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ERCValidationError(f"{label}: invalid RFC3339 timestamp {text!r}") from exc
    return parsed.astimezone(timezone.utc)


def _format_utc(value: datetime) -> str:
    fraction = f".{value.microsecond:06d}".rstrip("0") if value.microsecond else ""
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}{fraction}Z"
    )


def _json_value(value: Any, label: str) -> Any:
    """Validate a JSON value and freeze lists into tuples for immutability.

    P0 note: mappings stay plain ``dict`` -- ``frozen=True`` binds fields, it
    does not deep-freeze nested values. Callers must not mutate a mapping after
    handing it to a constructor; deep immutability is a P1 decision.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ERCValidationError(f"{label}: NaN and infinity are not JSON values")
        return value
    if isinstance(value, (list, tuple)):
        return tuple(_json_value(item, f"{label}[{i}]") for i, item in enumerate(value))
    if isinstance(value, Mapping):
        frozen: dict[str, Any] = {}
        for key, item in value.items():
            name = _str(key, f"{label} key")
            frozen[name] = _json_value(item, f"{label}.{name}")
        return frozen
    raise ERCValidationError(f"{label}: not a JSON value: {type(value).__name__}")


def _thaw(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    if isinstance(value, dict):
        return {key: _thaw(item) for key, item in value.items()}
    return value


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TimeRange:
    """UTC RFC3339 half-open interval ``[start, end)``."""

    start: str
    end: str

    def __post_init__(self) -> None:
        start = _parse_utc(self.start, "range.start")
        end = _parse_utc(self.end, "range.end")
        if start >= end:
            raise ERCValidationError(
                f"range: half-open interval requires start < end, got "
                f"{_format_utc(start)} .. {_format_utc(end)}"
            )
        object.__setattr__(self, "start", _format_utc(start))
        object.__setattr__(self, "end", _format_utc(end))

    @classmethod
    def from_dict(cls, raw: Any) -> TimeRange:
        data = _mapping(raw, "range")
        _keys(data, {"start", "end"}, "range")
        return cls(data["start"], data["end"])

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start, "end": self.end}


@dataclass(frozen=True)
class Span:
    """Half-open character span ``[start, end)``; internal only."""

    start: int
    end: int

    def __post_init__(self) -> None:
        start = _int(self.start, "span.start")
        end = _int(self.end, "span.end")
        if start < 0 or end <= start:
            raise ERCValidationError(
                f"span: requires integers 0 <= start < end, got [{start}, {end}]"
            )

    @classmethod
    def from_dict(cls, raw: Any) -> Span:
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            raise ERCValidationError("span: expected [start, end]")
        return cls(_int(raw[0], "span.start"), _int(raw[1], "span.end"))

    def to_dict(self) -> list[int]:
        return [self.start, self.end]


@dataclass(frozen=True)
class Match:
    kind: MatchKind
    field: str
    value: str

    def __post_init__(self) -> None:
        _enum(self.kind, MatchKind, "match.kind")
        _str(self.field, "match.field", allow_empty=False)
        _str(self.value, "match.value")

    @classmethod
    def from_dict(cls, raw: Any) -> Match:
        data = _mapping(raw, "match")
        _keys(data, {"kind", "field", "value"}, "match")
        return cls(
            _enum_from(data["kind"], MatchKind, "match.kind"),
            _str(data["field"], "match.field", allow_empty=False),
            _str(data["value"], "match.value"),
        )

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind.value, "field": self.field, "value": self.value}


@dataclass(frozen=True)
class Claim:
    field: str
    value: str

    def __post_init__(self) -> None:
        _str(self.field, "claim.field", allow_empty=False)
        _str(self.value, "claim.value")

    @classmethod
    def from_dict(cls, raw: Any) -> Claim:
        data = _mapping(raw, "claim")
        _keys(data, {"field", "value"}, "claim")
        return cls(
            _str(data["field"], "claim.field", allow_empty=False),
            _str(data["value"], "claim.value"),
        )

    def to_dict(self) -> dict[str, str]:
        return {"field": self.field, "value": self.value}


@dataclass(frozen=True)
class ClaimSource:
    snapshot_id: str
    field_path: str

    def __post_init__(self) -> None:
        _str(self.snapshot_id, "claim_source.snapshot_id", allow_empty=False)
        _str(self.field_path, "claim_source.field_path", allow_empty=False)

    @classmethod
    def from_dict(cls, raw: Any) -> ClaimSource:
        data = _mapping(raw, "claim_source")
        _keys(data, {"snapshot_id", "field_path"}, "claim_source")
        return cls(
            _str(data["snapshot_id"], "claim_source.snapshot_id", allow_empty=False),
            _str(data["field_path"], "claim_source.field_path", allow_empty=False),
        )

    def to_dict(self) -> dict[str, str]:
        return {"snapshot_id": self.snapshot_id, "field_path": self.field_path}


@dataclass(frozen=True)
class Gap:
    kind: str
    repairability: Repairability

    def __post_init__(self) -> None:
        _str(self.kind, "gap.kind", allow_empty=False)
        _enum(self.repairability, Repairability, "gap.repairability")

    @classmethod
    def from_dict(cls, raw: Any) -> Gap:
        data = _mapping(raw, "gap")
        _keys(data, {"kind", "repairability"}, "gap")
        return cls(
            _str(data["kind"], "gap.kind", allow_empty=False),
            _enum_from(data["repairability"], Repairability, "gap.repairability"),
        )

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "repairability": self.repairability.value}


@dataclass(frozen=True)
class CoverageBasis:
    """Structured, checkable material behind a coverage verification claim."""

    source_snapshot_id: str
    query_range: TimeRange
    query_filters: tuple[Any, ...]
    pagination_exhausted: bool | None
    parse_errors: int | None
    adapter_version: str
    verifier_version: str
    basis_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        _str(self.source_snapshot_id, "basis.source_snapshot_id", allow_empty=False)
        if not isinstance(self.query_range, TimeRange):
            raise ERCValidationError("basis.query_range: expected TimeRange")
        if not isinstance(self.query_filters, tuple):
            raise ERCValidationError("basis.query_filters: expected tuple (use from_dict)")
        _json_value(self.query_filters, "basis.query_filters")
        _optional_bool(self.pagination_exhausted, "basis.pagination_exhausted")
        _optional_nonnegative_int(self.parse_errors, "basis.parse_errors")
        _str(self.adapter_version, "basis.adapter_version", allow_empty=False)
        _str(self.verifier_version, "basis.verifier_version", allow_empty=False)
        if not isinstance(self.basis_refs, tuple):
            raise ERCValidationError("basis.basis_refs: expected tuple (use from_dict)")
        for i, ref in enumerate(self.basis_refs):
            _str(ref, f"basis.basis_refs[{i}]", allow_empty=False)

    @classmethod
    def from_dict(cls, raw: Any) -> CoverageBasis:
        data = _mapping(raw, "basis")
        _keys(
            data,
            {
                "source_snapshot_id",
                "query_range",
                "query_filters",
                "pagination_exhausted",
                "parse_errors",
                "adapter_version",
                "verifier_version",
                "basis_refs",
            },
            "basis",
        )
        refs = data["basis_refs"]
        if not isinstance(refs, list):
            raise ERCValidationError("basis.basis_refs: expected list")
        return cls(
            _str(data["source_snapshot_id"], "basis.source_snapshot_id", allow_empty=False),
            TimeRange.from_dict(data["query_range"]),
            _json_value(data["query_filters"], "basis.query_filters"),
            _optional_bool(data["pagination_exhausted"], "basis.pagination_exhausted"),
            _optional_nonnegative_int(data["parse_errors"], "basis.parse_errors"),
            _str(data["adapter_version"], "basis.adapter_version", allow_empty=False),
            _str(data["verifier_version"], "basis.verifier_version", allow_empty=False),
            tuple(
                _str(ref, f"basis.basis_refs[{i}]", allow_empty=False)
                for i, ref in enumerate(refs)
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_snapshot_id": self.source_snapshot_id,
            "query_range": self.query_range.to_dict(),
            "query_filters": _thaw(self.query_filters),
            "pagination_exhausted": self.pagination_exhausted,
            "parse_errors": self.parse_errors,
            "adapter_version": self.adapter_version,
            "verifier_version": self.verifier_version,
            "basis_refs": list(self.basis_refs),
        }


@dataclass(frozen=True)
class CoverageVerification:
    """Source-side claim. ``verified`` requires a verifier-produced basis.

    ``verified`` means the supplied basis satisfies the checkable-input
    rules; it does not independently confirm the upstream source itself.
    """

    status: VerificationStatus
    verified_range: TimeRange | None
    basis: CoverageBasis

    def __post_init__(self) -> None:
        _enum(self.status, VerificationStatus, "coverage_verification.status")
        if self.verified_range is not None and not isinstance(self.verified_range, TimeRange):
            raise ERCValidationError("coverage_verification.verified_range: expected TimeRange or null")
        if self.status is VerificationStatus.VERIFIED and self.verified_range is None:
            raise ERCValidationError(
                "coverage_verification.verified_range: required when status is verified"
            )
        if self.status is not VerificationStatus.VERIFIED and self.verified_range is not None:
            raise ERCValidationError(
                "coverage_verification.verified_range: must be null unless status is verified"
            )
        if not isinstance(self.basis, CoverageBasis):
            raise ERCValidationError("coverage_verification.basis: expected CoverageBasis")

    @classmethod
    def from_dict(cls, raw: Any) -> CoverageVerification:
        data = _mapping(raw, "coverage_verification")
        _keys(data, {"status", "verified_range", "basis"}, "coverage_verification")
        status = _enum_from(data["status"], VerificationStatus, "coverage_verification.status")
        verified_range = (
            None
            if data["verified_range"] is None
            else TimeRange.from_dict(data["verified_range"])
        )
        return cls(status, verified_range, CoverageBasis.from_dict(data["basis"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verified_range": (
                None if self.verified_range is None else self.verified_range.to_dict()
            ),
            "basis": self.basis.to_dict(),
        }


@dataclass(frozen=True)
class QueryVerification:
    status: QueryVerificationStatus
    reason: str

    def __post_init__(self) -> None:
        _enum(self.status, QueryVerificationStatus, "query_verification.status")
        _str(self.reason, "query_verification.reason")

    @classmethod
    def from_dict(cls, raw: Any) -> QueryVerification:
        data = _mapping(raw, "query_verification")
        _keys(data, {"status", "reason"}, "query_verification")
        return cls(
            _enum_from(data["status"], QueryVerificationStatus, "query_verification.status"),
            _str(data["reason"], "query_verification.reason"),
        )

    def to_dict(self) -> dict[str, str]:
        return {"status": self.status.value, "reason": self.reason}


# ---------------------------------------------------------------------------
# Top-level protocol objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Proposition:
    type: PropositionType
    match: Match
    range: TimeRange

    def __post_init__(self) -> None:
        _enum(self.type, PropositionType, "proposition.type")
        if not isinstance(self.match, Match):
            raise ERCValidationError("proposition.match: expected Match")
        if not isinstance(self.range, TimeRange):
            raise ERCValidationError("proposition.range: expected TimeRange")

    @classmethod
    def from_dict(cls, raw: Any) -> Proposition:
        data = _mapping(raw, "proposition")
        _keys(data, {"type", "match", "range"}, "proposition")
        return cls(
            _enum_from(data["type"], PropositionType, "proposition.type"),
            Match.from_dict(data["match"]),
            TimeRange.from_dict(data["range"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "match": self.match.to_dict(),
            "range": self.range.to_dict(),
        }


@dataclass(frozen=True)
class EvidenceRequirement:
    """Agent-side declaration. No ``coverage`` / ``tolerance`` in v3."""

    proposition: Proposition

    def __post_init__(self) -> None:
        if not isinstance(self.proposition, Proposition):
            raise ERCValidationError("requirement.proposition: expected Proposition")

    @classmethod
    def from_dict(cls, raw: Any) -> EvidenceRequirement:
        data = _mapping(raw, "requirement")
        _keys(data, {"proposition"}, "requirement")
        return cls(Proposition.from_dict(data["proposition"]))

    def to_dict(self) -> dict[str, Any]:
        return {"proposition": self.proposition.to_dict()}


@dataclass(frozen=True)
class EvidenceObject:
    source_id: str
    snapshot_id: str
    quote: str
    span: Span
    claim: Claim
    claim_source: ClaimSource
    match: Match
    extractor_version: str
    quote_verified: bool
    claim_verified: bool

    def __post_init__(self) -> None:
        _str(self.source_id, "evidence.source_id", allow_empty=False)
        _str(self.snapshot_id, "evidence.snapshot_id", allow_empty=False)
        _str(self.quote, "evidence.quote")
        if not isinstance(self.span, Span):
            raise ERCValidationError("evidence.span: expected Span (use from_dict)")
        if not isinstance(self.claim, Claim):
            raise ERCValidationError("evidence.claim: expected Claim")
        if not isinstance(self.claim_source, ClaimSource):
            raise ERCValidationError("evidence.claim_source: expected ClaimSource")
        if not isinstance(self.match, Match):
            raise ERCValidationError("evidence.match: expected Match")
        _str(self.extractor_version, "evidence.extractor_version", allow_empty=False)
        _bool(self.quote_verified, "evidence.quote_verified")
        _bool(self.claim_verified, "evidence.claim_verified")

    @classmethod
    def from_dict(cls, raw: Any) -> EvidenceObject:
        data = _mapping(raw, "evidence")
        _keys(
            data,
            {
                "source_id",
                "snapshot_id",
                "quote",
                "span",
                "claim",
                "claim_source",
                "match",
                "extractor_version",
                "quote_verified",
                "claim_verified",
            },
            "evidence",
        )
        return cls(
            _str(data["source_id"], "evidence.source_id", allow_empty=False),
            _str(data["snapshot_id"], "evidence.snapshot_id", allow_empty=False),
            _str(data["quote"], "evidence.quote"),
            Span.from_dict(data["span"]),
            Claim.from_dict(data["claim"]),
            ClaimSource.from_dict(data["claim_source"]),
            Match.from_dict(data["match"]),
            _str(data["extractor_version"], "evidence.extractor_version", allow_empty=False),
            _bool(data["quote_verified"], "evidence.quote_verified"),
            _bool(data["claim_verified"], "evidence.claim_verified"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "snapshot_id": self.snapshot_id,
            "quote": self.quote,
            "span": self.span.to_dict(),
            "claim": self.claim.to_dict(),
            "claim_source": self.claim_source.to_dict(),
            "match": self.match.to_dict(),
            "extractor_version": self.extractor_version,
            "quote_verified": self.quote_verified,
            "claim_verified": self.claim_verified,
        }


@dataclass(frozen=True)
class EvidenceDeclaration:
    """Source-side declaration: claims, not facts."""

    coverage_verification: CoverageVerification
    query_verification: QueryVerification
    gaps: tuple[Gap, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.coverage_verification, CoverageVerification):
            raise ERCValidationError("declaration.coverage_verification: expected CoverageVerification")
        if not isinstance(self.query_verification, QueryVerification):
            raise ERCValidationError("declaration.query_verification: expected QueryVerification")
        if not isinstance(self.gaps, tuple):
            raise ERCValidationError("declaration.gaps: expected tuple (use from_dict)")
        for i, gap in enumerate(self.gaps):
            if not isinstance(gap, Gap):
                raise ERCValidationError(f"declaration.gaps[{i}]: expected Gap")

    @classmethod
    def from_dict(cls, raw: Any) -> EvidenceDeclaration:
        data = _mapping(raw, "declaration")
        _keys(
            data,
            {"coverage_verification", "query_verification", "gaps"},
            "declaration",
        )
        gaps = data["gaps"]
        if not isinstance(gaps, list):
            raise ERCValidationError("declaration.gaps: expected list")
        return cls(
            CoverageVerification.from_dict(data["coverage_verification"]),
            QueryVerification.from_dict(data["query_verification"]),
            tuple(Gap.from_dict(gap) for gap in gaps),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "coverage_verification": self.coverage_verification.to_dict(),
            "query_verification": self.query_verification.to_dict(),
            "gaps": [gap.to_dict() for gap in self.gaps],
        }


@dataclass(frozen=True)
class Obligation:
    id: str
    status: ObligationStatus
    fatality: Fatality
    reason_code: ReasonCode
    reason: str

    def __post_init__(self) -> None:
        _str(self.id, "obligation.id", allow_empty=False)
        _enum(self.status, ObligationStatus, "obligation.status")
        _enum(self.fatality, Fatality, "obligation.fatality")
        _enum(self.reason_code, ReasonCode, "obligation.reason_code")
        _str(self.reason, "obligation.reason")

    @classmethod
    def from_dict(cls, raw: Any) -> Obligation:
        data = _mapping(raw, "obligation")
        _keys(
            data,
            {"id", "status", "fatality", "reason_code", "reason"},
            "obligation",
        )
        return cls(
            _str(data["id"], "obligation.id", allow_empty=False),
            _enum_from(data["status"], ObligationStatus, "obligation.status"),
            _enum_from(data["fatality"], Fatality, "obligation.fatality"),
            _enum_from(data["reason_code"], ReasonCode, "obligation.reason_code"),
            _str(data["reason"], "obligation.reason"),
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "status": self.status.value,
            "fatality": self.fatality.value,
            "reason_code": self.reason_code.value,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class JudgmentReceipt:
    """Self-describing receipt. Three digests answer three different questions."""

    overall: OverallStatus
    obligations: tuple[Obligation, ...]
    protocol_version: str
    normalization_version: str
    rules_version: str
    judge_version: str
    adapter_version: str
    input_digest: str
    execution_fingerprint: str
    receipt_digest: str
    snapshot_id: str
    input_snapshot_ref: str
    trace: tuple[Any, ...]

    def __post_init__(self) -> None:
        _enum(self.overall, OverallStatus, "receipt.overall")
        if not isinstance(self.obligations, tuple):
            raise ERCValidationError("receipt.obligations: expected tuple (use from_dict)")
        for i, obligation in enumerate(self.obligations):
            if not isinstance(obligation, Obligation):
                raise ERCValidationError(f"receipt.obligations[{i}]: expected Obligation")
        for label, value in (
            ("protocol_version", self.protocol_version),
            ("normalization_version", self.normalization_version),
            ("rules_version", self.rules_version),
            ("judge_version", self.judge_version),
            ("adapter_version", self.adapter_version),
            ("input_digest", self.input_digest),
            ("execution_fingerprint", self.execution_fingerprint),
            ("receipt_digest", self.receipt_digest),
            ("snapshot_id", self.snapshot_id),
            ("input_snapshot_ref", self.input_snapshot_ref),
        ):
            _str(value, f"receipt.{label}", allow_empty=False)
        if not isinstance(self.trace, tuple):
            raise ERCValidationError("receipt.trace: expected tuple (use from_dict)")
        _json_value(self.trace, "receipt.trace")

    @classmethod
    def from_dict(cls, raw: Any) -> JudgmentReceipt:
        data = _mapping(raw, "receipt")
        _keys(
            data,
            {
                "overall",
                "obligations",
                "protocol_version",
                "normalization_version",
                "rules_version",
                "judge_version",
                "adapter_version",
                "input_digest",
                "execution_fingerprint",
                "receipt_digest",
                "snapshot_id",
                "input_snapshot_ref",
                "trace",
            },
            "receipt",
        )
        obligations = data["obligations"]
        trace = data["trace"]
        if not isinstance(obligations, list):
            raise ERCValidationError("receipt.obligations: expected list")
        if not isinstance(trace, list):
            raise ERCValidationError("receipt.trace: expected list")
        return cls(
            _enum_from(data["overall"], OverallStatus, "receipt.overall"),
            tuple(Obligation.from_dict(item) for item in obligations),
            _str(data["protocol_version"], "receipt.protocol_version", allow_empty=False),
            _str(
                data["normalization_version"],
                "receipt.normalization_version",
                allow_empty=False,
            ),
            _str(data["rules_version"], "receipt.rules_version", allow_empty=False),
            _str(data["judge_version"], "receipt.judge_version", allow_empty=False),
            _str(data["adapter_version"], "receipt.adapter_version", allow_empty=False),
            _str(data["input_digest"], "receipt.input_digest", allow_empty=False),
            _str(
                data["execution_fingerprint"],
                "receipt.execution_fingerprint",
                allow_empty=False,
            ),
            _str(data["receipt_digest"], "receipt.receipt_digest", allow_empty=False),
            _str(data["snapshot_id"], "receipt.snapshot_id", allow_empty=False),
            _str(data["input_snapshot_ref"], "receipt.input_snapshot_ref", allow_empty=False),
            _json_value(trace, "receipt.trace"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall.value,
            "obligations": [item.to_dict() for item in self.obligations],
            "protocol_version": self.protocol_version,
            "normalization_version": self.normalization_version,
            "rules_version": self.rules_version,
            "judge_version": self.judge_version,
            "adapter_version": self.adapter_version,
            "input_digest": self.input_digest,
            "execution_fingerprint": self.execution_fingerprint,
            "receipt_digest": self.receipt_digest,
            "snapshot_id": self.snapshot_id,
            "input_snapshot_ref": self.input_snapshot_ref,
            "trace": _thaw(self.trace),
        }


# ---------------------------------------------------------------------------
# One-step entry (P1 convenience layer: additive, no protocol change)
# ---------------------------------------------------------------------------
#
# ``judge_from_dict`` / ``receipt_from_dict`` let a caller that already holds
# *wire* dictionaries (a JSON fixture, another implementation's output, a
# snapshot payload) reach a verdict in one call instead of rebuilding every
# model by hand. They are composition only:
#
# * nothing is defaulted, guessed or coerced -- every input still goes through
#   the same strict ``from_dict`` parsers, so a missing ``basis_refs`` or an
#   unknown key raises :class:`ERCValidationError` instead of being filled in;
# * ``None`` stays ``None``: an unknown gate is never collapsed to ``False``,
#   and insufficient evidence still comes back as ``UNKNOWN`` /
#   ``INDETERMINATE`` rather than as an input error;
# * no new rule, no new wire field, no version bump. The result is required to
#   be identical to the staged composition, and tests lock that.
#
# They are deliberately *not* re-exported from ``evidence_mcp.erc.__all__``:
# the frozen public surface is unchanged. Import them from this module.
# The judge / receipt imports are function-local so this module keeps its
# standard-library-only, cycle-free import graph.


def _wire_evidence(raw: Any) -> tuple[EvidenceObject, ...]:
    """Parse a wire list of evidence objects. A non-list is never iterated."""
    if isinstance(raw, (str, bytes, Mapping)) or not isinstance(raw, (list, tuple)):
        raise ERCValidationError(
            f"evidence: expected a list of evidence objects, got {type(raw).__name__}"
        )
    items: list[EvidenceObject] = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise ERCValidationError(
                f"evidence[{index}]: expected object, got {type(item).__name__}"
            )
        # Field-level failures keep their canonical ``evidence.*`` labels.
        items.append(EvidenceObject.from_dict(item))
    return tuple(items)


def judge_from_dict(
    requirement: Any,
    declaration: Any,
    evidence: Any,
    snapshot_id: str,
) -> tuple[OverallStatus, tuple[Obligation, ...]]:
    """One call from wire dictionaries to ``(overall, obligations)``.

    ``requirement`` / ``declaration`` / ``evidence`` are the frozen wire forms
    (see ``docs/erc.schema.json``); ``snapshot_id`` is the snapshot this
    judgment is bound to. Equivalent to::

        run_judgment(
            EvidenceRequirement.from_dict(requirement),
            EvidenceDeclaration.from_dict(declaration),
            tuple(EvidenceObject.from_dict(item) for item in evidence),
            snapshot_id,
        )

    Callers that already hold model instances should keep using
    ``run_judgment``; this entry does not accept models in place of wire input.
    """
    from .judge import run_judgment  # local: keeps this module cycle-free

    parsed_requirement = EvidenceRequirement.from_dict(requirement)
    parsed_declaration = EvidenceDeclaration.from_dict(declaration)
    parsed_evidence = _wire_evidence(evidence)
    return run_judgment(
        parsed_requirement,
        parsed_declaration,
        parsed_evidence,
        _str(snapshot_id, "snapshot_id", allow_empty=False),
    )


def receipt_from_dict(
    requirement: Any,
    declaration: Any,
    evidence: Any,
    snapshot_id: str,
    input_snapshot_ref: str,
) -> JudgmentReceipt:
    """One call from wire dictionaries to a self-describing receipt.

    Equivalent to :func:`judge_from_dict` followed by ``build_receipt`` with
    the current version lines. The receipt is still only internally
    consistent: ``verify_receipt`` checks the receipt, ``replay_judgment``
    re-runs it, and neither one confirms the upstream source.
    """
    from .judge import run_judgment  # local: keeps this module cycle-free
    from .receipt import build_receipt

    parsed_requirement = EvidenceRequirement.from_dict(requirement)
    parsed_declaration = EvidenceDeclaration.from_dict(declaration)
    parsed_evidence = _wire_evidence(evidence)
    parsed_snapshot_id = _str(snapshot_id, "snapshot_id", allow_empty=False)
    parsed_snapshot_ref = _str(
        input_snapshot_ref, "input_snapshot_ref", allow_empty=False
    )
    overall, results = run_judgment(
        parsed_requirement, parsed_declaration, parsed_evidence, parsed_snapshot_id
    )
    return build_receipt(
        parsed_requirement,
        parsed_declaration,
        parsed_evidence,
        results,
        overall,
        snapshot_id=parsed_snapshot_id,
        input_snapshot_ref=parsed_snapshot_ref,
    )
