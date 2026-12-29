"""Validation-only multi-source reconciliation, with no protocol side effects."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import product
from typing import Any

from evidence_mcp.erc.models import VerificationStatus

_RFC3339 = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})T(?P<time>\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<fraction>\d{1,6}))?(?P<zone>Z|[+-]\d{2}:\d{2})$"
)
_SOURCE_COVERAGE = frozenset({"complete", "partial", "unknown", "conflicting"})
_CLAIM_KINDS = ("exists", "absent")
_WITNESS_STATES = ("none", "verified", "candidate")
_DEDUP_STATES = ("resolved", "unknown", "collision")
_AUTHORITY_STATES = ("not_applicable", "unique", "not_unique", "lineage_unknown")


class MultiSourceInputError(ValueError):
    """Raised when a multi-source case is structurally invalid."""


def _object(value: Any, label: str, fields: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise MultiSourceInputError(f"{label}: expected object")
    if any(not isinstance(key, str) for key in value):
        raise MultiSourceInputError(f"{label}: keys must be strings")
    missing = fields - set(value)
    extra = set(value) - fields
    if missing:
        raise MultiSourceInputError(f"{label}: missing {', '.join(sorted(missing))}")
    if extra:
        raise MultiSourceInputError(f"{label}: unknown {', '.join(sorted(extra))}")
    return value


def _text(value: Any, label: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise MultiSourceInputError(f"{label}: expected non-empty string")
    return value


def _integer(value: Any, label: str, *, optional: bool = False) -> int | None:
    if value is None and optional:
        return None
    if type(value) is not int or value < 0:
        raise MultiSourceInputError(f"{label}: expected non-negative integer")
    return value


def _timestamp(value: Any, label: str) -> datetime:
    text = _text(value, label)
    match = _RFC3339.fullmatch(text)
    if match is None:
        raise MultiSourceInputError(f"{label}: expected RFC3339 with timezone")
    zone = "+00:00" if match.group("zone") == "Z" else match.group("zone")
    fraction = f".{match.group('fraction')}" if match.group("fraction") else ""
    try:
        value_dt = datetime.fromisoformat(
            f"{match.group('date')}T{match.group('time')}{fraction}{zone}"
        )
    except ValueError as exc:
        raise MultiSourceInputError(f"{label}: invalid RFC3339 timestamp") from exc
    return value_dt.astimezone(timezone.utc)


def _format_time(value: datetime) -> str:
    fraction = f".{value.microsecond:06d}".rstrip("0") if value.microsecond else ""
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}{fraction}Z"
    )


def _interval(raw: Any, label: str) -> tuple[datetime, datetime]:
    value = _object(raw, label, {"start", "end"})
    start = _timestamp(value["start"], f"{label}.start")
    end = _timestamp(value["end"], f"{label}.end")
    if start >= end:
        raise MultiSourceInputError(f"{label}: expected non-empty half-open interval")
    return start, end


def coverage_merge(intervals: list[Any]) -> list[dict[str, str]]:
    """Return a sorted half-open union; gaps remain gaps, touching spans merge."""
    if not isinstance(intervals, list):
        raise MultiSourceInputError("intervals: expected array")
    parsed = [_interval(item, f"intervals[{i}]") for i, item in enumerate(intervals)]
    parsed.sort()
    merged: list[list[datetime]] = []
    for start, end in parsed:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [{"start": _format_time(start), "end": _format_time(end)} for start, end in merged]


def _canonical(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise MultiSourceInputError("observation.value: expected a finite JSON value") from exc


def dedup(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge only verified keys under the same explicit key scheme.

    A key marked declared-only/unknown never causes a merge. A verified-key
    collision between different assertions is returned as a conflict and the
    rows remain separate so an over-dedup cannot silently erase evidence.
    """
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    passthrough: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    for observation in observations:
        key = observation["dedup_key"]
        scheme = observation["dedup_key_scheme"]
        if (
            observation["dedup_key_status"] == "verified"
            and isinstance(key, str)
            and isinstance(scheme, str)
        ):
            buckets[(scheme, key)].append(observation)
        else:
            passthrough.append(observation)
            if key is None or observation["dedup_key_status"] != "verified":
                uncertainties.append(
                    {
                        "observation_id": observation["observation_id"],
                        "reason": "identity_not_verified",
                    }
                )

    merged = list(passthrough)
    collisions: list[dict[str, Any]] = []
    for (scheme, key), rows in sorted(buckets.items()):
        signatures = {
            (
                row["subject_id"],
                row["match_status"],
                row["verification_status"],
                row["field"],
                _canonical(row["value"]),
            )
            for row in rows
        }
        if len(signatures) != 1:
            collisions.append(
                {
                    "kind": "dedup_collision",
                    "field": "dedup_key",
                    "dedup_key_scheme": scheme,
                    "dedup_key": key,
                    "source_ids": sorted({row["source_id"] for row in rows}),
                    "observation_ids": sorted(row["observation_id"] for row in rows),
                    "assertions": [
                        {
                            "source_id": row["source_id"],
                            "observation_id": row["observation_id"],
                            "subject_id": row["subject_id"],
                            "field": row["field"],
                            "value": row["value"],
                            "basis_refs": row["basis_refs"],
                        }
                        for row in sorted(rows, key=lambda item: item["observation_id"])
                    ],
                    "verification_status": VerificationStatus.CONFLICTING.value,
                }
            )
            merged.extend(rows)
            continue
        first = min(rows, key=lambda row: row["observation_id"])
        merged.append(
            {
                **first,
                "observation_id": sorted(row["observation_id"] for row in rows)[0],
                "observation_ids": sorted(row["observation_id"] for row in rows),
                "source_ids": sorted({row["source_id"] for row in rows}),
                "basis_refs": sorted(
                    {ref for row in rows for ref in row["basis_refs"]}
                ),
                "basis_refs_by_source": {
                    source_id: sorted(
                        {
                            ref
                            for row in rows
                            if row["source_id"] == source_id
                            for ref in row["basis_refs"]
                        }
                    )
                    for source_id in sorted({row["source_id"] for row in rows})
                },
            }
        )
    merged.sort(key=lambda row: (row["subject_id"], row["observation_id"]))
    return {
        "observations": merged,
        "uncertainties": sorted(uncertainties, key=lambda row: row["observation_id"]),
        "conflicts": collisions,
    }


@dataclass(frozen=True)
class DecisionRule:
    claim_kind: str | None
    all_required_complete: bool | None
    witness_state: str | None
    has_conflict: bool | None
    dedup_state: str | None
    authority_state: str | None
    judgment: str
    reason: str

    def matches(self, state: tuple[Any, ...]) -> bool:
        conditions = (
            self.claim_kind,
            self.all_required_complete,
            self.witness_state,
            self.has_conflict,
            self.dedup_state,
            self.authority_state,
        )
        return all(expected is None or expected == actual for expected, actual in zip(conditions, state))


DECISION_RULES = (
    DecisionRule(None, None, None, True, None, "unique", "INDETERMINATE", "conflict_authority_preference_is_qualified_only"),
    DecisionRule(None, None, None, True, None, "not_unique", "INDETERMINATE", "conflicting_sources"),
    DecisionRule(None, None, None, True, None, "lineage_unknown", "INDETERMINATE", "conflicting_sources"),
    DecisionRule(None, None, None, True, None, "not_applicable", "INDETERMINATE", "conflicting_sources"),
    DecisionRule("exists", None, "verified", False, None, None, "SATISFIED", "verified_witness"),
    DecisionRule("absent", None, "verified", False, None, None, "UNSATISFIED", "counterexample_found"),
    DecisionRule(None, None, "candidate", False, None, None, "INDETERMINATE", "unverified_candidate"),
    DecisionRule("exists", True, "none", False, None, None, "UNSATISFIED", "no_witness_in_complete_scope"),
    DecisionRule("absent", True, "none", False, None, None, "SATISFIED", "no_witness_in_complete_scope"),
    DecisionRule(None, False, "none", False, None, None, "INDETERMINATE", "required_sources_incomplete_or_unknown"),
)


def _state_key(
    claim_kind: str,
    complete: bool,
    witness_state: str,
    conflict: bool,
    dedup_state: str,
    authority_state: str,
) -> tuple[Any, ...]:
    return claim_kind, complete, witness_state, conflict, dedup_state, authority_state


def decision_table() -> dict[tuple[Any, ...], dict[str, str]]:
    """Expand declarative rules to every normalized state; reject overlap/gaps."""
    table: dict[tuple[Any, ...], dict[str, str]] = {}
    for state in product(
        _CLAIM_KINDS,
        (False, True),
        _WITNESS_STATES,
        (False, True),
        _DEDUP_STATES,
        _AUTHORITY_STATES,
    ):
        matches = [rule for rule in DECISION_RULES if rule.matches(state)]
        if len(matches) != 1:
            raise RuntimeError(f"decision rules must match exactly once: {state!r}")
        rule = matches[0]
        table[state] = {"judgment": rule.judgment, "reason": rule.reason}
    return table


def conflict_detect(
    sources: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    requested_scope: tuple[datetime, datetime],
    dedup_conflicts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Locate value, dedup-key, and coverage-declaration conflicts."""
    findings = list(dedup_conflicts)
    scope_start, scope_end = requested_scope

    def covers_scope(source: dict[str, Any]) -> bool:
        union = coverage_merge(source["coverage_intervals"])
        return any(
            _timestamp(interval["start"], "union.start") <= scope_start
            and _timestamp(interval["end"], "union.end") >= scope_end
            for interval in union
        )

    for source in sources:
        if source["coverage_status"] == "conflicting" or source["coverage_verification_status"] == VerificationStatus.CONFLICTING.value:
            findings.append(
                {
                    "kind": "coverage_declaration_conflict",
                    "field": "coverage_status",
                    "source_ids": [source["source_id"]],
                    "observed_status": source["coverage_status"],
                    "requested_interval": {
                        "start": _format_time(scope_start),
                        "end": _format_time(scope_end),
                    },
                    "observed_intervals": coverage_merge(source["coverage_intervals"]),
                    "verification_status": VerificationStatus.CONFLICTING.value,
                }
            )
        elif source["coverage_status"] == "complete" and not covers_scope(source):
            findings.append(
                {
                    "kind": "coverage_declaration_conflict",
                    "field": "coverage_intervals",
                    "source_ids": [source["source_id"]],
                    "observed_status": "complete_but_scope_has_gap",
                    "requested_interval": {
                        "start": _format_time(scope_start),
                        "end": _format_time(scope_end),
                    },
                    "observed_intervals": coverage_merge(source["coverage_intervals"]),
                    "verification_status": VerificationStatus.CONFLICTING.value,
                }
            )

    for index, left in enumerate(sources):
        lineage = left["shared_underlying_source"]
        if lineage is None:
            continue
        for right in sources[index + 1 :]:
            if right["shared_underlying_source"] != lineage:
                continue
            if {left["coverage_status"], right["coverage_status"]} == {
                "complete",
                "partial",
            }:
                findings.append(
                    {
                        "kind": "coverage_declaration_conflict",
                        "field": "coverage_status",
                        "source_ids": sorted([left["source_id"], right["source_id"]]),
                        "values": sorted([left["coverage_status"], right["coverage_status"]]),
                        "requested_interval": {
                            "start": _format_time(scope_start),
                            "end": _format_time(scope_end),
                        },
                        "source_coverage": [
                            {
                                "source_id": source["source_id"],
                                "coverage_status": source["coverage_status"],
                                "coverage_intervals": coverage_merge(source["coverage_intervals"]),
                            }
                            for source in (left, right)
                        ],
                        "shared_underlying_source": lineage,
                        "verification_status": VerificationStatus.CONFLICTING.value,
                    }
                )

    by_field: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for observation in observations:
        if (
            observation["verification_status"] == VerificationStatus.VERIFIED.value
            and observation["field"] is not None
        ):
            by_field[(observation["subject_id"], observation["field"])].append(observation)
        if observation["verification_status"] == VerificationStatus.CONFLICTING.value:
            findings.append(
                {
                    "kind": "value_conflict",
                    "field": observation["field"] or "observation",
                    "source_ids": [observation["source_id"]],
                    "observation_ids": observation.get("observation_ids", [observation["observation_id"]]),
                    "verification_status": VerificationStatus.CONFLICTING.value,
                }
            )

    for (subject_id, field), rows in sorted(by_field.items()):
        values: dict[str, Any] = {}
        for row in rows:
            values.setdefault(_canonical(row["value"]), row["value"])
        if len(values) > 1:
            assertions = []
            for value_key, value in sorted(values.items()):
                source_ids = sorted(
                    {
                        source_id
                        for row in rows
                        if _canonical(row["value"]) == value_key
                        for source_id in row.get("source_ids", [row["source_id"]])
                    }
                )
                for source_id in source_ids:
                    assertions.append(
                        {
                            "source_id": source_id,
                            "value": value,
                            "observation_ids": sorted(
                                observation_id
                                for row in rows
                                if _canonical(row["value"]) == value_key
                                and source_id in row.get("source_ids", [row["source_id"]])
                                for observation_id in row.get(
                                    "observation_ids", [row["observation_id"]]
                                )
                            ),
                            "basis_refs": sorted(
                                {
                                    ref
                                    for row in rows
                                    if _canonical(row["value"]) == value_key
                                    and source_id in row.get("source_ids", [row["source_id"]])
                                    for ref in row.get("basis_refs_by_source", {}).get(
                                        source_id,
                                        row["basis_refs"] if row["source_id"] == source_id else [],
                                    )
                                }
                            ),
                        }
                    )
            findings.append(
                {
                    "kind": "value_conflict",
                    "field": field,
                    "subject_id": subject_id,
                    "source_ids": sorted(
                        {
                            source_id
                            for row in rows
                            for source_id in row.get("source_ids", [row["source_id"]])
                        }
                    ),
                    "values": [values[key] for key in sorted(values)],
                    "observation_ids": sorted(
                        observation_id
                        for row in rows
                        for observation_id in row.get("observation_ids", [row["observation_id"]])
                    ),
                    "assertions": assertions,
                    "verification_status": VerificationStatus.CONFLICTING.value,
                }
            )

    return sorted(
        findings,
        key=lambda finding: (
            finding["kind"],
            finding.get("field", ""),
            tuple(finding["source_ids"]),
            finding.get("subject_id", ""),
        ),
    )


def _normalize_case(case: Any) -> dict[str, Any]:
    raw = _object(
        case,
        "case",
        {"case_id", "requested_scope", "required_sources", "sources", "observations", "claim"},
    )
    case_id = _text(raw["case_id"], "case.case_id")
    requested = _interval(raw["requested_scope"], "requested_scope")
    required = raw["required_sources"]
    if not isinstance(required, list) or not required:
        raise MultiSourceInputError("required_sources: expected non-empty array")
    required_sources = [_text(item, f"required_sources[{i}]") for i, item in enumerate(required)]
    if len(set(required_sources)) != len(required_sources):
        raise MultiSourceInputError("required_sources: duplicate source_id")

    if not isinstance(raw["sources"], list):
        raise MultiSourceInputError("sources: expected array")
    sources: list[dict[str, Any]] = []
    source_ids: set[str] = set()
    for index, item in enumerate(raw["sources"]):
        label = f"sources[{index}]"
        source = _object(
            item,
            label,
            {"source_id", "shared_underlying_source", "authority_rank", "coverage_status", "coverage_verification_status", "coverage_intervals"},
        )
        source_id = _text(source["source_id"], f"{label}.source_id")
        if source_id in source_ids:
            raise MultiSourceInputError(f"{label}: duplicate source_id {source_id!r}")
        source_ids.add(source_id)
        lineage = _text(source["shared_underlying_source"], f"{label}.shared_underlying_source", optional=True)
        authority_rank = _integer(source["authority_rank"], f"{label}.authority_rank", optional=True)
        coverage_status = _text(source["coverage_status"], f"{label}.coverage_status")
        if coverage_status not in _SOURCE_COVERAGE:
            raise MultiSourceInputError(f"{label}.coverage_status: unsupported value")
        coverage_verification = _text(source["coverage_verification_status"], f"{label}.coverage_verification_status")
        if coverage_verification not in {status.value for status in VerificationStatus}:
            raise MultiSourceInputError(f"{label}.coverage_verification_status: unsupported value")
        if not isinstance(source["coverage_intervals"], list):
            raise MultiSourceInputError(f"{label}.coverage_intervals: expected array")
        coverage_intervals = [
            {"start": _format_time(start), "end": _format_time(end)}
            for start, end in (
                _interval(interval, f"{label}.coverage_intervals[{i}]")
                for i, interval in enumerate(source["coverage_intervals"])
            )
        ]
        sources.append(
            {
                "source_id": source_id,
                "shared_underlying_source": lineage,
                "authority_rank": authority_rank,
                "coverage_status": coverage_status,
                "coverage_verification_status": coverage_verification,
                "coverage_intervals": coverage_intervals,
            }
        )

    if not isinstance(raw["observations"], list):
        raise MultiSourceInputError("observations: expected array")
    observations: list[dict[str, Any]] = []
    observation_ids: set[str] = set()
    for index, item in enumerate(raw["observations"]):
        label = f"observations[{index}]"
        observation = _object(
            item,
            label,
            {"observation_id", "source_id", "subject_id", "match_status", "verification_status", "field", "value", "dedup_key", "dedup_key_scheme", "dedup_key_status", "basis_refs"},
        )
        observation_id = _text(observation["observation_id"], f"{label}.observation_id")
        source_id = _text(observation["source_id"], f"{label}.source_id")
        if source_id not in source_ids:
            raise MultiSourceInputError(f"{label}.source_id: unknown source")
        if observation_id in observation_ids:
            raise MultiSourceInputError(f"{label}: duplicate observation_id")
        observation_ids.add(observation_id)
        match_status = _text(observation["match_status"], f"{label}.match_status")
        if match_status not in {"witness", "candidate"}:
            raise MultiSourceInputError(f"{label}.match_status: unsupported value")
        verification_status = _text(observation["verification_status"], f"{label}.verification_status")
        if verification_status not in {status.value for status in VerificationStatus}:
            raise MultiSourceInputError(f"{label}.verification_status: unsupported value")
        field = _text(observation["field"], f"{label}.field", optional=True)
        dedup_key = _text(observation["dedup_key"], f"{label}.dedup_key", optional=True)
        dedup_scheme = _text(observation["dedup_key_scheme"], f"{label}.dedup_key_scheme", optional=True)
        dedup_status = _text(observation["dedup_key_status"], f"{label}.dedup_key_status")
        if dedup_status not in {"verified", "declared_only", "unknown"}:
            raise MultiSourceInputError(f"{label}.dedup_key_status: unsupported value")
        if dedup_status == "verified" and (dedup_key is None or dedup_scheme is None):
            raise MultiSourceInputError(f"{label}: verified dedup key requires key and scheme")
        if not isinstance(observation["basis_refs"], list):
            raise MultiSourceInputError(f"{label}.basis_refs: expected array")
        basis_refs = sorted({_text(ref, f"{label}.basis_refs[{i}]") for i, ref in enumerate(observation["basis_refs"])})
        _canonical(observation["value"])
        observations.append(
            {
                **observation,
                "observation_id": observation_id,
                "source_id": source_id,
                "subject_id": _text(observation["subject_id"], f"{label}.subject_id"),
                "match_status": match_status,
                "verification_status": verification_status,
                "field": field,
                "dedup_key": dedup_key,
                "dedup_key_scheme": dedup_scheme,
                "dedup_key_status": dedup_status,
                "basis_refs": basis_refs,
            }
        )

    claim = _object(raw["claim"], "claim", {"kind", "subject_id"})
    claim_kind = _text(claim["kind"], "claim.kind")
    if claim_kind not in _CLAIM_KINDS:
        raise MultiSourceInputError("claim.kind: expected exists or absent")
    subject_id = _text(claim["subject_id"], "claim.subject_id")
    if not source_ids.issubset(set(required_sources)):
        raise MultiSourceInputError("sources: every listed source must be required")
    # A required source missing from `sources` is a valid evidence gap.
    return {
        "case_id": case_id,
        "requested_scope": requested,
        "required_sources": required_sources,
        "sources": sorted(sources, key=lambda source: source["source_id"]),
        "observations": sorted(observations, key=lambda obs: obs["observation_id"]),
        "claim": {"kind": claim_kind, "subject_id": subject_id},
    }


def evaluate_case(case: Any) -> dict[str, Any]:
    normalized = _normalize_case(case)
    requested_scope = normalized["requested_scope"]
    sources = normalized["sources"]
    required_ids = normalized["required_sources"]
    source_map = {source["source_id"]: source for source in sources}
    required_sources = [source_map[sid] for sid in required_ids if sid in source_map]
    merged_coverage = coverage_merge(
        [interval for source in required_sources for interval in source["coverage_intervals"]]
    )
    all_required_complete = len(required_sources) == len(required_ids) and all(
        source["coverage_status"] == "complete"
        and source["coverage_verification_status"] == VerificationStatus.VERIFIED.value
        and any(
            _timestamp(interval["start"], "coverage.start") <= requested_scope[0]
            and _timestamp(interval["end"], "coverage.end") >= requested_scope[1]
            for interval in coverage_merge(source["coverage_intervals"])
        )
        for source in required_sources
    )

    dedup_result = dedup(normalized["observations"])
    conflicts = conflict_detect(
        sources,
        dedup_result["observations"],
        requested_scope,
        dedup_result["conflicts"],
    )
    relevant = [
        observation
        for observation in dedup_result["observations"]
        if observation["subject_id"] == normalized["claim"]["subject_id"]
        and any(source_id in required_ids for source_id in observation.get("source_ids", [observation["source_id"]]))
    ]
    has_verified_witness = any(
        observation["match_status"] == "witness"
        and observation["verification_status"] == VerificationStatus.VERIFIED.value
        for observation in relevant
    )
    has_candidate = any(
        observation["match_status"] == "candidate"
        or observation["verification_status"] != VerificationStatus.VERIFIED.value
        for observation in relevant
    )

    authority_preferences: list[dict[str, Any]] = []
    for conflict in conflicts:
        if conflict["kind"] != "value_conflict" or not conflict.get("subject_id"):
            continue
        conflict_sources = [source_map[sid] for sid in conflict["source_ids"] if sid in source_map]
        if len(conflict_sources) != len(conflict["source_ids"]) or any(
            source["shared_underlying_source"] is None or source["authority_rank"] is None
            for source in conflict_sources
        ):
            continue
        highest = max(source["authority_rank"] for source in conflict_sources)
        winners = [source for source in conflict_sources if source["authority_rank"] == highest]
        if len(winners) != 1:
            continue
        winner_id = winners[0]["source_id"]
        winner_values = [
            assertion["value"]
            for assertion in conflict.get("assertions", [])
            if assertion["source_id"] == winner_id
        ]
        if len({_canonical(value) for value in winner_values}) != 1:
            continue
        winner_assertion = next(
            assertion
            for assertion in conflict.get("assertions", [])
            if assertion["source_id"] == winner_id
        )
        authority_preferences.append(
            {
                "source_id": winner_id,
                "subject_id": conflict["subject_id"],
                "field": conflict["field"],
                "preferred_value": winner_values[0],
                "authority_rank": winners[0]["authority_rank"],
                "observation_ids": winner_assertion["observation_ids"],
                "basis_refs": winner_assertion["basis_refs"],
                "qualification": "preferred_source_report_only",
                "does_not_resolve_conflict": True,
            }
        )
    if not conflicts:
        authority_state = "not_applicable"
    elif authority_preferences:
        authority_state = "unique"
    elif any(
        source_map[source_id]["shared_underlying_source"] is None
        for conflict in conflicts
        for source_id in conflict["source_ids"]
        if source_id in source_map
    ):
        authority_state = "lineage_unknown"
    else:
        authority_state = "not_unique"

    witness_state = (
        "verified"
        if has_verified_witness
        else "candidate"
        if has_candidate
        else "none"
    )
    dedup_state = (
        "collision"
        if dedup_result["conflicts"]
        else "unknown"
        if dedup_result["uncertainties"]
        else "resolved"
    )

    state = _state_key(
        normalized["claim"]["kind"],
        all_required_complete,
        witness_state,
        bool(conflicts),
        dedup_state,
        authority_state,
    )
    judgment = decision_table()[state]
    lineages = [source["shared_underlying_source"] for source in required_sources]
    independence_known = len(required_sources) == len(required_ids) and all(
        lineage is not None for lineage in lineages
    )
    independent_lineage_count = len(set(lineages)) if independence_known else None
    return {
        "case_id": normalized["case_id"],
        "claim": normalized["claim"],
        "judgment": judgment,
        "verification_status": (
            VerificationStatus.CONFLICTING.value if conflicts else VerificationStatus.DECLARED_ONLY.value
        ),
        "verification_scope": "internal_consistency_only",
        "source_materials_opened": False,
        "coverage_union": merged_coverage,
        "all_required_sources_complete": all_required_complete,
        "independence_status": "known" if independence_known else "unknown",
        "independent_lineage_count": independent_lineage_count,
        "dedup_status": dedup_state,
        "deduped_observations": dedup_result["observations"],
        "dedup_uncertainties": dedup_result["uncertainties"],
        "conflicts": conflicts,
        "authority_preferences": authority_preferences,
    }
