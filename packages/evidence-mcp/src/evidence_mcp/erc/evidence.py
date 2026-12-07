"""有效证据筛选：把"找到"定义成一条机械可核实的五条件 conjunction。

Contract: docs/erc-p0-plan.md §3.5, §6.

Pure function. A witness is only a witness if all five conditions hold:

1. ``quote_verified`` is true
2. ``claim_verified`` is true
3. ``evidence.match.kind`` equals ``proposition.match.kind``
4. mechanical match passes (P0 ``exact_field``: proposition, ``match`` and
   ``claim`` agree on both ``field`` and ``value``)
5. ``claim_source.snapshot_id`` equals the snapshot used for this judgment

Additionally, ``span.end <= len(quote)`` must hold: a span reaching past the
quoted text is insufficient evidence (not an input error) and is downgraded --
neither a witness nor a candidate.

Anything else is not a witness. Evidence is untrusted input: a malformed item
is an input error (raises), while a well-formed but unverifiable item simply
does not count as found (feeds the ``unknown`` path in the judge).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .models import (
    ERCValidationError,
    EvidenceObject,
    MatchKind,
    Proposition,
)


def _span_within_quote(evidence: EvidenceObject) -> bool:
    """A span reaching past the quote cannot be a verified citation."""
    return evidence.span.end <= len(evidence.quote)


def _matches(evidence: EvidenceObject, proposition: Proposition) -> bool:
    """Condition 3 + 4: same kind, field and value on all three sides.

    P0 only supports ``exact_field``. The proposition's ``match`` must
    participate: otherwise any self-consistent but unrelated evidence would
    count as "found" (a silent false witness). ``field`` must participate too:
    "status = X" is not witnessed by "name = X", even when the values match.
    """
    if evidence.match.kind is not proposition.match.kind:
        return False
    if evidence.match.kind is MatchKind.EXACT_FIELD:
        expected = (proposition.match.field, proposition.match.value)
        return (
            (evidence.match.field, evidence.match.value) == expected
            and (evidence.claim.field, evidence.claim.value) == expected
        )
    # Unknown kinds cannot exist (Enum), but never guess a match rule.
    return False


def is_valid_witness(
    evidence: EvidenceObject,
    proposition: Proposition,
    snapshot_id: str,
) -> bool:
    """All five §3.5 conditions must hold."""
    if not isinstance(evidence, EvidenceObject):
        raise ERCValidationError("evidence: expected EvidenceObject")
    if not isinstance(proposition, Proposition):
        raise ERCValidationError("proposition: expected Proposition")
    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise ERCValidationError("snapshot_id: expected non-empty str")
    return (
        _span_within_quote(evidence)
        and evidence.quote_verified
        and evidence.claim_verified
        and _matches(evidence, proposition)
        and evidence.claim_source.snapshot_id == snapshot_id
    )


@dataclass(frozen=True)
class EvidenceScreen:
    """筛选结果：有效见证与未核实候选分开。

    ``witnesses`` 满足 §3.5 全部五条件；``candidates`` 与命题机械匹配
    （kind / field / value 三方一致），但五条件中至少有一条不成立（例如 claim
    无法回溯）。候选**不是**
    见证，但它阻止 ABSENT 得出"已证明不存在"的确定结论（向量 #11）。
    """

    witnesses: tuple[EvidenceObject, ...]
    candidates: tuple[EvidenceObject, ...]


def _is_relevant_candidate(
    evidence: EvidenceObject,
    proposition: Proposition,
    snapshot_id: str,
) -> bool:
    """机械匹配命题但有核实条件未通过（不相关证据不算候选）。"""
    if not _span_within_quote(evidence):
        return False
    if not _matches(evidence, proposition):
        return False
    return not is_valid_witness(evidence, proposition, snapshot_id)


def validate_evidence(
    evidence: Iterable[EvidenceObject],
    proposition: Proposition,
    snapshot_id: str,
) -> EvidenceScreen:
    """按五条件筛选，返回 ``EvidenceScreen``。

    输入不可信：非 ``EvidenceObject`` 项抛 ``ERCValidationError``（输入无效）；
    合法但未核实的项分别进入候选列表（证据不足），由判定器决定其含义。
    """
    if isinstance(evidence, (str, bytes, dict)):
        raise ERCValidationError("evidence: expected an iterable of EvidenceObject")
    witnesses: list[EvidenceObject] = []
    candidates: list[EvidenceObject] = []
    for index, item in enumerate(evidence):
        if not isinstance(item, EvidenceObject):
            raise ERCValidationError(f"evidence[{index}]: expected EvidenceObject")
        if is_valid_witness(item, proposition, snapshot_id):
            witnesses.append(item)
        elif _is_relevant_candidate(item, proposition, snapshot_id):
            candidates.append(item)
    return EvidenceScreen(tuple(witnesses), tuple(candidates))
