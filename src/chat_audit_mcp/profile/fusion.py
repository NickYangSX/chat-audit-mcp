"""Readable fusion table for multi-source profiling (reviewer line A).

The fusion layer turns objective facts into *labelled* inferences under a
fixed, inspectable rule table. Three properties are non-negotiable:

1. No source failure blocks. A failed source yields ``INSUFFICIENT_EVIDENCE``
   and a ``warn`` overall posture — never a bare conclusion, never a hard
   block caused by a source simply being down.
2. Every inference cites the facts that support it (enforced by
   :func:`validate_inferences`).
3. The rule table is data, not hidden heuristics — callers can read the exact
   thresholds that produced a result.
"""

from __future__ import annotations

from typing import Any

from .evidence import (
    Fact,
    FactType,
    Inference,
    InferenceType,
    SourceFetchStatus,
    validate_inferences,
)

# Readable rule table. Thresholds are deliberately conservative and public.
STALE_AFTER_DAYS = 90
MIN_COMMITS_FOR_ACTIVE = 1
HIGH_SEVERITY_TOKENS = ("CRITICAL", "HIGH")


def _payload(fact: Fact) -> dict[str, Any]:
    """Get the inner value of a fact that was wrapped as untrusted data."""
    value = fact.value
    if isinstance(value, dict) and isinstance(value.get("payload"), dict):
        return value["payload"]
    return value if isinstance(value, dict) else {}


def _days_since(iso: str) -> int | None:
    from datetime import datetime, timezone
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max((datetime.now(timezone.utc) - dt).days, 0)


def fuse(facts: list[Fact]) -> dict[str, Any]:
    """Fold a fact list into a readable, fully-cited profile result.

    Returns a dict with: ``posture`` (pass/warn), ``facts``, ``inferences``,
    ``rule_table`` (the thresholds used), and ``honesty_notes``. There is no
    ``block`` outcome from fusion itself: a source being unavailable is not
    evidence of a bad repository.
    """
    # First fact of a type wins; a later same-type fact must not silently
    # shadow an earlier one (shadowing would hide cited evidence).
    by_type: dict[FactType, Fact] = {}
    for f in facts:
        by_type.setdefault(f.fact_type, f)
    inferences: list[Inference] = []
    missing: list[str] = []
    skipped: list[str] = []

    # --- maintenance: from repo_metadata.pushed_at + commit_count ----------
    meta = by_type.get(FactType.REPO_METADATA)
    commits = by_type.get(FactType.COMMIT_COUNT)
    meta_recent: bool | None = None  # None = unknown (absent or unusable)
    if meta is not None and meta.fetch_status.available:
        days = _days_since(_payload(meta).get("pushed_at", ""))
        if days is not None:
            meta_recent = days <= STALE_AFTER_DAYS
            if meta_recent:
                inferences.append(Inference(
                    inference_type=InferenceType.MAINTENANCE_ACTIVE,
                    statement=f"仓库在 {days} 天前有推送，未超过 {STALE_AFTER_DAYS} 天阈值。",
                    supported_by=(meta.key,),
                ))
            else:
                inferences.append(Inference(
                    inference_type=InferenceType.MAINTENANCE_STALE,
                    statement=f"仓库距上次推送已 {days} 天，超过 {STALE_AFTER_DAYS} 天阈值。",
                    supported_by=(meta.key,),
                ))
        else:
            # Available fact with an unusable pushed_at must not be a silent
            # gap: degrade honestly instead of quietly skipping the conclusion.
            missing.append("repo_metadata:unparseable_pushed_at")
    if (
        commits is not None and commits.fetch_status.available
        and meta_recent is True
    ):
        # Commit-count alone cannot establish recency (an abandoned repo with
        # >100 commits still fills its most recent page). It may only
        # corroborate a metadata-proven recent push, never contradict STALE.
        count = _payload(commits).get("count_in_last_page", 0)
        if isinstance(count, int) and count >= MIN_COMMITS_FOR_ACTIVE:
            inferences.append(Inference(
                inference_type=InferenceType.MAINTENANCE_ACTIVE,
                statement=(
                    f"最近提交页取到 {count} 条（>= {MIN_COMMITS_FOR_ACTIVE}），"
                    f"与 {STALE_AFTER_DAYS} 天内的推送相互印证。"
                ),
                supported_by=(commits.key, meta.key),
            ))
    for label, fact in ((FactType.REPO_METADATA, meta), (FactType.COMMIT_COUNT, commits)):
        if fact is None or not fact.fetch_status.available:
            missing.append(f"{label.value}:{fact.fetch_status.value if fact else 'absent'}")

    # --- security: from cve_list ------------------------------------------
    cve = by_type.get(FactType.CVE_LIST)
    if cve is not None and cve.fetch_status.available:
        inner = _payload(cve)
        vulns = inner.get("vulns", [])
        count = inner.get("count", 0)
        severe = [
            v for v in vulns if isinstance(v, dict)
            and any(tok in s.upper() for s in v.get("severity", []) for tok in HIGH_SEVERITY_TOKENS)
        ]
        if severe:
            inferences.append(Inference(
                inference_type=InferenceType.SECURITY_CONCERN,
                statement=f"OSV 报告 {count} 个漏洞，其中 {len(severe)} 个含 CRITICAL/HIGH 严重度标记。",
                supported_by=(cve.key,),
            ))
        else:
            inferences.append(Inference(
                inference_type=InferenceType.SECURITY_CLEAN,
                statement=f"OSV 报告 {count} 个漏洞，无 CRITICAL/HIGH 严重度标记（不等于无漏洞）。",
                supported_by=(cve.key,),
                caveat="仅代表本次查询的目标版本与 OSV 当前收录范围。",
            ))
    elif cve is not None and cve.fetch_status is SourceFetchStatus.SKIPPED:
        # "Not requested" is not "unavailable": a deliberately skipped source
        # must not degrade the posture or be reported as a source failure.
        skipped.append("cve_list")
    else:
        missing.append(f"cve_list:{cve.fetch_status.value if cve else 'absent'}")

    if missing:
        inferences.append(Inference(
            inference_type=InferenceType.INSUFFICIENT_EVIDENCE,
            statement="以下证据源不可用，相关结论未生成：" + ", ".join(missing) + "。",
            supported_by=(),
            caveat="源不可用不是仓库有问题的证据。",
        ))

    # Enforce the fact/inference boundary before anything reaches a caller.
    validate_inferences(inferences, facts)

    posture = "warn" if missing else "pass"
    return {
        "posture": posture,
        "facts": [f.as_dict() for f in facts],
        "inferences": [i.as_dict() for i in inferences],
        "skipped_sources": skipped,
        "rule_table": {
            "stale_after_days": STALE_AFTER_DAYS,
            "min_commits_for_active": MIN_COMMITS_FOR_ACTIVE,
            "high_severity_tokens": list(HIGH_SEVERITY_TOKENS),
            "on_source_failure": "warn_with_insufficient_evidence",
        },
        "honesty_notes": [
            "所有 fact 来自外部网络，标记为不可信数据；只提取客观标量，未采纳自由文本。",
            "inference 是依据公开阈值作出的推断，不是事实，也不是 M8ven 官方结论。",
            "单源失败只降级为 warn 并说明缺了什么，不因此判定仓库有问题。",
            "本画像不证明仓库安全或可信；它只是把可读依据摆出来。",
        ],
    }
