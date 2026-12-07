"""Receipt digests, structural verification and controlled replay.

Contract: docs/erc-p0-plan.md §7.1-§7.3.

Three digests answer three different questions:

* ``input_digest`` -- did the data change?
* ``execution_fingerprint`` -- did the rules/versions change?
* ``receipt_digest`` -- did the receipt output change?

``verify_receipt`` checks internal consistency only. ``replay_judgment``
re-runs the judgment against an injected fixed snapshot and version-matched
judge. The two are deliberately separate operations.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .adapter import ADAPTER_VERSION
from .judge import JUDGE_VERSION, RULES_VERSION, derive_overall, run_judgment
from .models import (
    NORMALIZATION_VERSION,
    PROTOCOL_VERSION,
    ERCValidationError,
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    JudgmentReceipt,
    Obligation,
    OverallStatus,
)

JudgeFn = Callable[
    [EvidenceRequirement, EvidenceDeclaration, tuple[EvidenceObject, ...], str],
    tuple[OverallStatus, tuple[Obligation, ...]],
]
JudgeProvider = Callable[[str, str], JudgeFn | None]
SnapshotLoader = Callable[[], Mapping[str, Any]]


class ReceiptCheckCode(str, Enum):
    RECEIPT_DIGEST_MISMATCH = "receipt_digest_mismatch"
    EXECUTION_FINGERPRINT_MISMATCH = "execution_fingerprint_mismatch"
    TRACE_MISMATCH = "trace_mismatch"
    OVERALL_MISMATCH = "overall_mismatch"


class ReplayStatus(str, Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    NOT_REPLAYABLE = "not_replayable"


class ReplayReasonCode(str, Enum):
    RECEIPT_INVALID = "receipt_invalid"
    SNAPSHOT_LOADER_MISSING = "snapshot_loader_missing"
    SNAPSHOT_LOAD_FAILED = "snapshot_load_failed"
    SNAPSHOT_INVALID = "snapshot_invalid"
    INPUT_DIGEST_MISMATCH = "input_digest_mismatch"
    JUDGE_VERSION_UNAVAILABLE = "judge_version_unavailable"
    JUDGE_EXECUTION_FAILED = "judge_execution_failed"


@dataclass(frozen=True)
class ReceiptVerification:
    valid: bool
    reason_codes: tuple[ReceiptCheckCode, ...]


@dataclass(frozen=True)
class ReplayResult:
    status: ReplayStatus
    reason_codes: tuple[ReplayReasonCode, ...]
    rebuilt_receipt: JudgmentReceipt | None = None


def _canonical(value: Any) -> str:
    """P0 canonical JSON over protocol dictionaries. Not a cross-language spec."""
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ERCValidationError(f"receipt: value is not canonical JSON: {exc}") from exc


def _digest(payload: Any) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def input_digest_payload(
    requirement: EvidenceRequirement,
    declaration: EvidenceDeclaration,
    evidence: Iterable[EvidenceObject],
    snapshot_id: str,
) -> dict[str, Any]:
    """Protocol-facing input payload. Evidence order does not affect the digest."""
    if not isinstance(requirement, EvidenceRequirement):
        raise ERCValidationError("requirement: expected EvidenceRequirement")
    if not isinstance(declaration, EvidenceDeclaration):
        raise ERCValidationError("declaration: expected EvidenceDeclaration")
    if isinstance(evidence, (str, bytes, dict)):
        raise ERCValidationError("evidence: expected an iterable of EvidenceObject")
    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise ERCValidationError("snapshot_id: expected non-empty str")
    items: list[dict[str, Any]] = []
    for index, item in enumerate(evidence):
        if not isinstance(item, EvidenceObject):
            raise ERCValidationError(f"evidence[{index}]: expected EvidenceObject")
        items.append(item.to_dict())
    items.sort(key=_canonical)
    return {
        "snapshot_id": snapshot_id,
        "requirement": requirement.to_dict(),
        "declaration": declaration.to_dict(),
        "evidence": items,
    }


def snapshot_payload(
    requirement: EvidenceRequirement,
    declaration: EvidenceDeclaration,
    evidence: Iterable[EvidenceObject],
) -> dict[str, Any]:
    """Build the fixed-input object a snapshot loader should return."""
    return {
        "requirement": requirement.to_dict(),
        "declaration": declaration.to_dict(),
        "evidence": [item.to_dict() for item in evidence],
    }


def _execution_payload(
    input_digest: str,
    protocol_version: str,
    normalization_version: str,
    rules_version: str,
    judge_version: str,
    adapter_version: str,
) -> dict[str, str]:
    return {
        "input_digest": input_digest,
        "protocol_version": protocol_version,
        "normalization_version": normalization_version,
        "rules_version": rules_version,
        "judge_version": judge_version,
        "adapter_version": adapter_version,
    }


def _trace(results: tuple[Obligation, ...]) -> tuple[dict[str, str], ...]:
    """Stable reason codes only; free-text display reasons stay in obligations."""
    return tuple(
        {
            "obligation_id": item.id,
            "status": item.status.value,
            "fatality": item.fatality.value,
            "reason_code": item.reason_code.value,
        }
        for item in results
    )


def build_receipt(
    requirement: EvidenceRequirement,
    declaration: EvidenceDeclaration,
    evidence: Iterable[EvidenceObject],
    results: tuple[Obligation, ...],
    overall: OverallStatus,
    *,
    snapshot_id: str,
    input_snapshot_ref: str,
    protocol_version: str = PROTOCOL_VERSION,
    normalization_version: str = NORMALIZATION_VERSION,
    rules_version: str = RULES_VERSION,
    judge_version: str = JUDGE_VERSION,
    adapter_version: str = ADAPTER_VERSION,
) -> JudgmentReceipt:
    """Build a self-describing receipt from judgment results."""
    if not isinstance(results, tuple) or not results:
        raise ERCValidationError("results: expected a non-empty tuple of Obligation")
    if not isinstance(overall, OverallStatus):
        raise ERCValidationError("overall: expected OverallStatus")
    input_payload = input_digest_payload(requirement, declaration, evidence, snapshot_id)
    input_digest = _digest(input_payload)
    execution_fingerprint = _digest(
        _execution_payload(
            input_digest,
            protocol_version,
            normalization_version,
            rules_version,
            judge_version,
            adapter_version,
        )
    )
    body: dict[str, Any] = {
        "overall": overall.value,
        "obligations": [item.to_dict() for item in results],
        "protocol_version": protocol_version,
        "normalization_version": normalization_version,
        "rules_version": rules_version,
        "judge_version": judge_version,
        "adapter_version": adapter_version,
        "input_digest": input_digest,
        "execution_fingerprint": execution_fingerprint,
        "snapshot_id": snapshot_id,
        "input_snapshot_ref": input_snapshot_ref,
        "trace": [dict(item) for item in _trace(results)],
    }
    body["receipt_digest"] = _digest(body)
    return JudgmentReceipt.from_dict(body)


def verify_receipt(receipt: JudgmentReceipt) -> ReceiptVerification:
    """Check internal consistency. This never re-runs the judgment."""
    if not isinstance(receipt, JudgmentReceipt):
        raise ERCValidationError("receipt: expected JudgmentReceipt")
    body = receipt.to_dict()
    supplied = body.pop("receipt_digest")
    reasons: list[ReceiptCheckCode] = []
    if _digest(body) != supplied:
        reasons.append(ReceiptCheckCode.RECEIPT_DIGEST_MISMATCH)

    expected_execution = _digest(
        _execution_payload(
            receipt.input_digest,
            receipt.protocol_version,
            receipt.normalization_version,
            receipt.rules_version,
            receipt.judge_version,
            receipt.adapter_version,
        )
    )
    if expected_execution != receipt.execution_fingerprint:
        reasons.append(ReceiptCheckCode.EXECUTION_FINGERPRINT_MISMATCH)

    trace = receipt.trace
    if len(trace) != len(receipt.obligations):
        reasons.append(ReceiptCheckCode.TRACE_MISMATCH)
    else:
        for index, (item, entry) in enumerate(zip(receipt.obligations, trace)):
            expected = {
                "obligation_id": item.id,
                "status": item.status.value,
                "fatality": item.fatality.value,
                "reason_code": item.reason_code.value,
            }
            if entry != expected:
                reasons.append(ReceiptCheckCode.TRACE_MISMATCH)
                break

    # Internal consistency, not a re-judgment: the fixed ordered rules must
    # derive the same overall from the obligations the receipt carries.
    if derive_overall(receipt.obligations) is not receipt.overall:
        reasons.append(ReceiptCheckCode.OVERALL_MISMATCH)
    return ReceiptVerification(not reasons, tuple(reasons))


def _default_judge_provider(judge_version: str, rules_version: str) -> JudgeFn | None:
    if judge_version == JUDGE_VERSION and rules_version == RULES_VERSION:
        return run_judgment
    return None


def replay_judgment(
    receipt: JudgmentReceipt,
    snapshot_loader: SnapshotLoader | None = None,
    judge_provider: JudgeProvider | None = None,
) -> ReplayResult:
    """Verify, reload fixed input, re-run a version-matched judge, compare."""
    if not isinstance(receipt, JudgmentReceipt):
        raise ERCValidationError("receipt: expected JudgmentReceipt")
    if not verify_receipt(receipt).valid:
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE, (ReplayReasonCode.RECEIPT_INVALID,)
        )
    if snapshot_loader is None:
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.SNAPSHOT_LOADER_MISSING,),
        )
    try:
        raw = snapshot_loader()
    except Exception:
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.SNAPSHOT_LOAD_FAILED,),
        )
    try:
        if not isinstance(raw, Mapping):
            raise ERCValidationError("snapshot: expected mapping")
        required = {"requirement", "declaration", "evidence"}
        if set(raw) != required:
            raise ERCValidationError(
                "snapshot: expected exactly requirement/declaration/evidence"
            )
        evidence_raw = raw["evidence"]
        if not isinstance(evidence_raw, list):
            raise ERCValidationError("snapshot.evidence: expected list")
        requirement = EvidenceRequirement.from_dict(raw["requirement"])
        declaration = EvidenceDeclaration.from_dict(raw["declaration"])
        evidence = tuple(EvidenceObject.from_dict(item) for item in evidence_raw)
    except (ERCValidationError, TypeError, ValueError):
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.SNAPSHOT_INVALID,),
        )

    input_digest = _digest(
        input_digest_payload(requirement, declaration, evidence, receipt.snapshot_id)
    )
    if input_digest != receipt.input_digest:
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.INPUT_DIGEST_MISMATCH,),
        )

    provider = judge_provider or _default_judge_provider
    judge_fn = provider(receipt.judge_version, receipt.rules_version)
    if judge_fn is None:
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.JUDGE_VERSION_UNAVAILABLE,),
        )
    try:
        overall, results = judge_fn(requirement, declaration, evidence, receipt.snapshot_id)
        rebuilt = build_receipt(
            requirement,
            declaration,
            evidence,
            results,
            overall,
            snapshot_id=receipt.snapshot_id,
            input_snapshot_ref=receipt.input_snapshot_ref,
            protocol_version=receipt.protocol_version,
            normalization_version=receipt.normalization_version,
            rules_version=receipt.rules_version,
            judge_version=receipt.judge_version,
            adapter_version=receipt.adapter_version,
        )
    except (ERCValidationError, TypeError, ValueError):
        return ReplayResult(
            ReplayStatus.NOT_REPLAYABLE,
            (ReplayReasonCode.JUDGE_EXECUTION_FAILED,),
        )
    status = (
        ReplayStatus.MATCH
        if rebuilt.receipt_digest == receipt.receipt_digest
        else ReplayStatus.MISMATCH
    )
    return ReplayResult(status, (), rebuilt if status is ReplayStatus.MATCH else None)
