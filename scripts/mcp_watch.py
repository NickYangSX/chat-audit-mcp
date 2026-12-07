#!/usr/bin/env python3
"""M8ven weekly watch — read-only, explicit watchlist, Job Summary only.

What this does
--------------
* Reads a plain-text watchlist of normalized GitHub URLs / owner-repo slugs.
* Calls M8ven through the project's controlled network layer, serially:
  ``score``, ``history`` (7 days), and -- only when a prior keyed score
  supplied a signature -- ``verify``. Calls are paced at least 21s apart.
* Writes a Markdown GitHub Job Summary. Optionally writes a *draft* Issue body;
  it never creates an Issue itself.
* Persists a minimal comparison snapshot (``schema_version: 1``) for next run.

What this deliberately does NOT do
----------------------------------
* No MCP tool surface change and no new network endpoints.
* No safety verdict. ``code_changed`` is informational; a declining trend only
  suggests manual review. The words "unsafe" / "不安全" are never emitted.
* No API key, no findings, no provider prose in the state file.
* No inferred stability from a missing/stale cache: that is reported as
  "没有比较基线 / no comparison baseline".
* No claim of human approval. Nothing here authorizes anything.

The gate is process-scoped consent from an operator-authored CI workflow; it
is opened explicitly and closed in a ``finally`` block.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp import m8ven  # noqa: E402
from chat_audit_mcp.network import gate as net_gate  # noqa: E402
from chat_audit_mcp.network import policy  # noqa: E402
from chat_audit_mcp.network.untrusted import UNTRUSTED_INSTRUCTION  # noqa: E402

STATE_SCHEMA_VERSION = 1
MAX_TARGETS = 5
DEFAULT_MIN_INTERVAL = 21.0     # > 60s / 3 requests, avoids the local 3/min gate
DAILY_BUDGET = 20               # matches policy.default_guard()
BUDGET_HEADROOM = 2             # refuse work that could exceed the daily cap
HISTORY_DAYS = 7
BASELINE_MAX_AGE_DAYS = 14
MAX_TARGETS_VALUE_LENGTH = 120
MAX_CELL_LENGTH = 160

TRENDS = frozenset({"improving", "declining", "stable", "unknown"})
VERIFY_STATES = frozenset({"verified", "code_changed", "unknown"})


# ---------------------------------------------------------------------------
# Watchlist
# ---------------------------------------------------------------------------

def normalize_target(raw: str) -> str:
    """Return a canonical ``https://github.com/owner/repo`` or raise ValueError.

    Accepts a GitHub URL or a bare ``owner/repo`` slug. Display markers such as
    ``<copilot-ref ...>`` are rejected — they are not file formats.
    """
    if not isinstance(raw, str):
        raise ValueError("target must be a string")
    value = raw.strip()
    if not value or "<" in value or ">" in value:
        raise ValueError(f"invalid watchlist target: {raw!r}")
    if value.startswith(("http://", "https://")):
        parts = urllib.parse.urlsplit(value)
        if parts.netloc.lower() != "github.com":
            raise ValueError(f"only github.com targets are allowed: {raw!r}")
        segments = [p for p in parts.path.split("/") if p]
        if len(segments) < 2:
            raise ValueError(f"missing owner/repo in URL: {raw!r}")
        owner, repo = segments[0], segments[1]
    else:
        segments = [p for p in value.strip("/").split("/") if p]
        if len(segments) != 2:
            raise ValueError(f"expected owner/repo, got: {raw!r}")
        owner, repo = segments
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo or any(c.isspace() for c in owner + repo):
        raise ValueError(f"invalid owner/repo: {raw!r}")
    canonical = f"https://github.com/{owner}/{repo}"
    if len(canonical) > MAX_TARGETS_VALUE_LENGTH:
        raise ValueError("target is too long")
    return canonical


def load_watchlist(path: str | Path, max_targets: int = MAX_TARGETS) -> list[str]:
    """Read, normalize, de-duplicate and cap the explicit watchlist."""
    if max_targets < 1:
        raise ValueError("max_targets must be >= 1")
    text = Path(path).read_text(encoding="utf-8")
    targets: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        target = normalize_target(line)
        if target in seen:
            continue
        seen.add(target)
        targets.append(target)
    if not targets:
        raise ValueError(f"watchlist has no targets: {path}")
    if len(targets) > max_targets:
        raise ValueError(
            f"watchlist has {len(targets)} targets; v1 caps at {max_targets} "
            f"to stay within the {DAILY_BUDGET}/day outbound budget"
        )
    return targets


# ---------------------------------------------------------------------------
# Strict parsing of untrusted provider payloads
# ---------------------------------------------------------------------------

def _obj(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _number(value: Any) -> float | None:
    """Accept only finite numbers — NaN/Infinity must never pass a comparison."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _text(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


@dataclass(frozen=True)
class ScoreView:
    status: str
    score: float | None = None
    grade: str | None = None
    verdict: str | None = None
    signature: str | None = None


@dataclass(frozen=True)
class HistoryView:
    status: str
    trend: str = "unknown"
    point_count: int | None = None
    read_point_count: int | None = None
    note: str = ""


@dataclass(frozen=True)
class VerifyView:
    status: str
    valid: bool | None = None
    state: str = "unknown"
    note: str = ""


def parse_score(payload: Any) -> ScoreView:
    """Read only typed scalars; never copy provider prose into our report.

    A score payload without a finite numeric score is structurally invalid,
    even if other fields are present: it must not be reported as a successful
    read. signature/grade are still extracted so a failed score never destroys
    an existing baseline's verification input.
    """
    obj = _obj(payload)
    if obj is None:
        return ScoreView(status="unavailable")
    score = _number(obj.get("score"))
    return ScoreView(
        status="available" if score is not None else "unavailable",
        score=score,
        grade=_text(obj.get("trust_grade") or obj.get("grade")),
        verdict=_text(obj.get("verdict")),
        signature=_text(obj.get("signature")),
    )


def parse_history(payload: Any) -> HistoryView:
    """Lock ``points`` and ``summary.trend`` to documented shapes.

    A valid response with fewer than two code-reading points has ``unknown``
    trend (per M8ven docs). Missing/wrong fields and non-dict payloads are
    distinct statuses — none of them silently becomes "stable"/"no change".
    """
    obj = _obj(payload)
    if obj is None:
        return HistoryView(status="unavailable", note="history payload is not an object")

    summary = _obj(obj.get("summary"))
    points = obj.get("points")
    if summary is None or not isinstance(points, list):
        return HistoryView(
            status="missing_fields",
            note="history requires object summary and list points",
        )

    trend = summary.get("trend")
    point_count = summary.get("point_count")
    read_point_count = summary.get("read_point_count")

    def _count(value: Any) -> int | None:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        return value

    pc = _count(point_count)
    rpc = _count(read_point_count)
    trend_ok = isinstance(trend, str) and trend in TRENDS
    # Every point must be a dict. A list with non-dict rows is not a valid
    # points array; it must not be silently accepted as "some readings".
    points_ok = all(isinstance(point, dict) for point in points)
    if not (trend_ok and pc is not None and rpc is not None and points_ok):
        return HistoryView(
            status="missing_fields", trend="unknown",
            note="history requires valid trend, point_count, read_point_count and object points",
        )

    if not points:
        return HistoryView(
            status="available", trend="unknown", point_count=pc,
            read_point_count=rpc, note="no readings in period",
        )
    if rpc < 2:
        return HistoryView(
            status="available", trend="unknown", point_count=pc,
            read_point_count=rpc,
            note="fewer than two code-reading points; trend is unknown",
        )
    return HistoryView(
        status="available", trend=trend, point_count=pc, read_point_count=rpc,
    )


def parse_verify(payload: Any) -> VerifyView:
    """A verify response is usable only when ``valid is True``.

    ``state`` alone is not enough: ``{"valid": false, "state": "verified"}``
    is a contradiction and must be reported as unknown, never as verified.
    """
    obj = _obj(payload)
    if obj is None:
        return VerifyView(status="unknown", note="verify 响应不是对象")
    raw_state = obj.get("state")
    state = raw_state if isinstance(raw_state, str) and raw_state in VERIFY_STATES else "unknown"
    valid = obj.get("valid")
    if valid is not True:
        if valid is False and state != "unknown":
            note = f"字段矛盾：valid=false 但 state={state}，不视为已验证"
        elif valid is False:
            note = "valid=false，不视为已验证"
        else:
            note = "valid 缺失或类型错误，不视为已验证"
        return VerifyView(
            status="unknown", valid=valid if isinstance(valid, bool) else None,
            state=state, note=note,
        )
    if state == "unknown":
        return VerifyView(status="unknown", valid=True, state=state, note="state=unknown，不视为已验证")
    return VerifyView(status=state, valid=True, state=state)


# ---------------------------------------------------------------------------
# Best-effort state cache
# ---------------------------------------------------------------------------

def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Baseline:
    target: str
    updated_at_utc: str
    score: float | None
    grade: str | None
    verdict: str | None
    signature: str | None


@dataclass(frozen=True)
class State:
    schema_version: int
    generated_at_utc: str
    targets: dict[str, Baseline] = field(default_factory=dict)


def load_state(path: str | Path) -> tuple[State | None, str]:
    """Return (state, reason). A missing/invalid cache is never an error."""
    file = Path(path)
    if not file.exists():
        return None, "cache_miss"
    try:
        payload = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, "malformed"
    obj = _obj(payload)
    if obj is None or obj.get("schema_version") != STATE_SCHEMA_VERSION:
        return None, "schema_mismatch"
    raw_targets = obj.get("targets")
    if not isinstance(raw_targets, dict):
        return None, "malformed"

    targets: dict[str, Baseline] = {}
    for key, value in raw_targets.items():
        row = _obj(value)
        if not isinstance(key, str) or row is None:
            continue
        try:
            target = normalize_target(key)
        except ValueError:
            continue
        score = _number(row.get("score"))
        targets[target] = Baseline(
            target=target,
            updated_at_utc=_text(row.get("updated_at_utc")) or "",
            score=score,
            grade=_text(row.get("grade")),
            verdict=_text(row.get("verdict")),
            signature=_text(row.get("signature")),
        )
    return State(
        schema_version=STATE_SCHEMA_VERSION,
        generated_at_utc=_text(obj.get("generated_at_utc")) or "",
        targets=targets,
    ), "ok"


def fresh_baseline(
    state: State | None, target: str, now: datetime,
) -> Baseline | None:
    """A baseline is usable only if present and younger than the age limit."""
    if state is None:
        return None
    baseline = state.targets.get(target)
    if baseline is None:
        return None
    updated = parse_timestamp(baseline.updated_at_utc)
    if updated is None or updated > now + timedelta(minutes=5):
        return None
    if now - updated > timedelta(days=BASELINE_MAX_AGE_DAYS):
        return None
    return baseline


@dataclass(frozen=True)
class TargetReport:
    target: str
    score: float | None
    grade: str | None
    verdict: str | None
    signature: str | None
    baseline_score: float | None
    baseline_note: str
    change: str
    verify_status: str
    verify_valid: bool | None
    history_status: str
    history_trend: str
    history_note: str
    fetch_status: str
    notes: tuple[str, ...]
    abnormal_error: str | None = None  # unexpected exception, drives exit code


# ---------------------------------------------------------------------------
# Serial, paced calls through the existing guarded client
# ---------------------------------------------------------------------------

@dataclass
class Runtime:
    client: Any
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    min_interval: float = DEFAULT_MIN_INTERVAL


@dataclass(frozen=True)
class CallOutcome:
    payload: Any | None
    error: str | None
    abnormal: bool = False  # unexpected exception, as opposed to a known code


_KEY_PATTERN = re.compile(r"m8v_[A-Za-z0-9_-]+")


def _redact(text: str) -> str:
    """Never let an exception message leak an API key into the Summary."""
    return _KEY_PATTERN.sub("m8v_[REDACTED]", text)


def safe_call(
    runtime: Runtime, counter: dict[str, int], label: str, fn: Callable[[], Any],
) -> CallOutcome:
    """Pace a single call and contain every failure as an error code."""
    if counter["n"]:
        runtime.sleep(runtime.min_interval)
    counter["n"] += 1
    try:
        return CallOutcome(payload=fn(), error=None)
    except m8ven.M8venError as exc:
        return CallOutcome(None, exc.code)
    except policy.RateLimitExceeded as exc:
        return CallOutcome(None, f"RATE_LIMITED: {_redact(str(exc))}")
    except policy.CircuitOpenError as exc:
        return CallOutcome(None, f"CIRCUIT_OPEN: {_redact(str(exc))}")
    except net_gate.GateClosedError as exc:
        return CallOutcome(None, f"NETWORK_GATE_CLOSED: {_redact(str(exc))}")
    except Exception as exc:  # provider payload errors must not stop the run
        # Keep the full message: a bare class name hides *what* failed. It is
        # rendered through md_safe and redacted before reaching the Summary.
        return CallOutcome(None, _redact(f"{type(exc).__name__}: {exc}"), abnormal=True)


def run_watch(
    targets: list[str],
    runtime: Runtime,
    state: State | None,
    *,
    days: int = HISTORY_DAYS,
) -> list[TargetReport]:
    """Watch every target in order. No concurrency, no implicit retries."""
    now = runtime.now()
    counter = {"n": 0}
    reports: list[TargetReport] = []

    for target in targets:
        notes: list[str] = []
        abnormal_errors: list[str] = []
        baseline = fresh_baseline(state, target, now)
        if baseline is None:
            baseline_note = "没有比较基线（缓存缺失、过期或 schema 不符）"
        else:
            baseline_note = ""

        # verify only when a prior keyed score actually gave us a signature.
        verify_status = "no_baseline"
        verify_valid: bool | None = None
        if baseline is not None and baseline.signature:
            outcome = safe_call(
                runtime, counter, "verify",
                lambda t=target, s=baseline.signature: runtime.client.verify(t, s).payload,
            )
            if outcome.error:
                verify_status = "unknown"
                notes.append(f"verify 请求失败：{outcome.error}")
                if outcome.abnormal:
                    abnormal_errors.append(f"verify: {outcome.error}")
            else:
                view = parse_verify(outcome.payload)
                verify_status = view.status
                verify_valid = view.valid
                if view.note:
                    notes.append(f"verify：{view.note}")
        else:
            notes.append("无签名基线，未调用 verify（不是验证失败）")

        score_outcome = safe_call(
            runtime, counter, "score",
            lambda t=target: runtime.client.score(t).payload,
        )
        score_view = parse_score(score_outcome.payload) if not score_outcome.error else ScoreView("unavailable")
        if score_outcome.error:
            notes.append(f"score 请求失败：{score_outcome.error}")
            if score_outcome.abnormal:
                abnormal_errors.append(f"score: {score_outcome.error}")
        elif score_view.status != "available":
            notes.append("score 响应缺少有限数值评分，按取数失败处理（不是 0 分）")

        history_outcome = safe_call(
            runtime, counter, "history",
            lambda t=target: runtime.client.history(t, days=days).payload,
        )
        if history_outcome.error:
            history_view = HistoryView("unavailable", note=history_outcome.error)
            notes.append(f"history 请求失败：{history_outcome.error}")
            if history_outcome.abnormal:
                abnormal_errors.append(f"history: {history_outcome.error}")
        else:
            history_view = parse_history(history_outcome.payload)
            if history_view.note:
                notes.append(f"history：{history_view.note}")

        baseline_score = baseline.score if baseline is not None else None
        if baseline_score is None or score_view.score is None:
            change = "no_baseline"
        else:
            delta = score_view.score - baseline_score
            if delta > 0:
                change = f"up:{delta:g}"
            elif delta < 0:
                change = f"down:{abs(delta):g}"
            else:
                change = "flat"

        # A request that returned a structurally invalid payload is NOT a
        # successful fetch. Both score and history must parse as available.
        score_ok = not score_outcome.error and score_view.status == "available"
        history_ok = not history_outcome.error and history_view.status == "available"
        if score_ok and history_ok:
            fetch_status = "ok"
        elif score_ok or history_ok:
            fetch_status = "partial"
        else:
            fetch_status = "unavailable"

        reports.append(TargetReport(
            target=target,
            score=score_view.score,
            grade=score_view.grade,
            verdict=score_view.verdict,
            signature=score_view.signature,
            baseline_score=baseline_score,
            baseline_note=baseline_note,
            change=change,
            verify_status=verify_status,
            verify_valid=verify_valid,
            history_status=history_view.status,
            history_trend=history_view.trend,
            history_note=history_view.note,
            fetch_status=fetch_status,
            notes=tuple(notes),
            abnormal_error="; ".join(abnormal_errors) or None,
        ))
    return reports


def build_state(
    reports: list[TargetReport], state: State | None, now: datetime,
) -> dict[str, Any]:
    """Only the fields needed for the next comparison; no key, no findings."""
    targets: dict[str, Any] = {}
    for report in reports:
        prior = state.targets.get(report.target) if state else None
        if report.score is None and prior is not None:
            # Keep the old baseline when this run could not read a score.
            targets[report.target] = {
                "target": prior.target,
                "updated_at_utc": prior.updated_at_utc,
                "score": prior.score,
                "grade": prior.grade,
                "verdict": prior.verdict,
                "signature": prior.signature,
            }
            continue
        if report.score is None:
            continue
        signature = report.signature or (prior.signature if prior else None)
        targets[report.target] = {
            "target": report.target,
            "updated_at_utc": now.isoformat().replace("+00:00", "Z"),
            "score": report.score,
            "grade": report.grade,
            "verdict": report.verdict,
            "signature": signature,
        }
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "generated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "targets": targets,
    }


def save_state(path: str | Path, snapshot: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Untrusted-aware Markdown rendering
# ---------------------------------------------------------------------------

def md_safe(value: Any, limit: int = MAX_CELL_LENGTH) -> str:
    """Neutralize control characters and Markdown syntax from external text."""
    if value is None:
        return "（无）"
    text = str(value)
    text = "".join(ch if (ch.isprintable() or ch == " ") else " " for ch in text)
    text = re.sub(r"\s+", " ", text).strip()[:limit]
    for char in ("\\", "`", "|", "*", "_", "[", "]", "#", "(", ")", "!", "~"):
        text = text.replace(char, "\\" + char)
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    return text or "（空）"


def _change_cell(change: str) -> str:
    if change.startswith("up:"):
        return f"较上次上升 {change[3:]} 分（信息提示）"
    if change.startswith("down:"):
        return f"较上次下降 {change[5:]} 分（建议人工复核，非安全结论）"
    if change == "flat":
        return "与上次持平（仅本次比较，不推断稳定性）"
    if change == "no_baseline":
        return "没有比较基线（不推断稳定性）"
    return "不可用"


def _verify_cell(report: TargetReport) -> str:
    state = md_safe(report.verify_status, 40)
    if report.verify_status == "code_changed":
        return "code_changed（仅信息提示，不代表安全结论）"
    if report.verify_status == "verified":
        return "verified（仅信息提示）"
    if report.verify_status == "no_baseline":
        return "无基线（未调用 verify）"
    if report.verify_status == "unknown":
        return "unknown/unavailable（不可当作无变化）"
    return state


def _history_cell(report: TargetReport) -> str:
    trend = md_safe(report.history_trend, 40)
    status = md_safe(report.history_status, 40)
    if report.history_status == "unavailable":
        return "unknown/unavailable（请求失败，不可当作无变化）"
    if report.history_status == "missing_fields":
        return "unknown/unavailable（字段缺失，不可当作无变化）"
    if report.history_trend == "declining":
        return "declining（建议人工复核，非安全结论）"
    if report.history_trend == "unknown":
        return f"unknown / {status}"
    return f"{trend} / {status}"


def render_summary(
    reports: list[TargetReport],
    *,
    state_reason: str,
    generated_at_utc: str,
    dry_run: bool,
    key_present: bool,
) -> str:
    lines = [
        "## M8ven 受控网络监视（只读 / read-only）",
        "",
        f"- 生成时间（UTC）：{md_safe(generated_at_utc, 40)}",
        f"- 状态缓存：{md_safe(state_reason, 40)}"
        + ("；**没有比较基线**，不推断评分稳定" if state_reason != "ok" else ""),
        f"- API key：{'已配置（keyed depth）' if key_present else '未配置（anonymous depth，无签名、无 history points）'}",
        f"- 执行模式：{'dry-run（不写状态、不建 Issue）' if dry_run else '正常（写状态、可选 Issue 草稿）'}",
        "",
        "| 目标 | 当前 | 上次 | 变化 | verify | history | 取数 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for report in reports:
        current = "（无评分）" if report.score is None else f"{report.score:g} / {md_safe(report.grade or '无等级', 30)}"
        previous = "（无基线）" if report.baseline_score is None else f"{report.baseline_score:g}"
        lines.append(
            "| {target} | {current} | {previous} | {change} | {verify} | {history} | {fetch} |".format(
                target=md_safe(report.target, 80),
                current=current,
                previous=previous,
                change=_change_cell(report.change),
                verify=_verify_cell(report),
                history=_history_cell(report),
                fetch=md_safe(report.fetch_status, 30),
            )
        )

    lines += ["", "### 诚实披露 / honesty notes", ""]
    for note in [
        "本次请求已向 m8ven.ai 暴露上述仓库 URL；未发送本机聊天内容或文件内容。",
        "所有评分、等级、趋势都来自外部不可信数据；三态变化是本项目定义的规则，不是 M8ven 官方安全结论。",
        UNTRUSTED_INSTRUCTION,
        "`code_changed` 只表示 M8ven 缓存与上游可能不一致，是信息提示，不构成任何安全结论。",
        "趋势下降只建议人工复核；本项目不标记为危险，也不替操作者做决定。",
        "GitHub Actions Cache 是尽力而为的状态存储；缺失、过期或 schema 不符时显示“没有比较基线”，不推断评分稳定。",
        "本流程没有任何带外人类批准，也不替人做放行决定；最终决定权在操作者。",
    ]:
        lines.append(f"- {note}")

    notices = [n for report in reports for n in report.notes]
    if notices:
        lines += ["", "### 取数说明 / fetch notes", ""]
        lines += [f"- {md_safe(n)}" for n in notices]
    if state_reason != "ok":
        lines += ["", f"- 状态缓存不可用原因：`{md_safe(state_reason, 40)}`"]
    return "\n".join(lines) + "\n"


def render_issue_body(summary: str) -> str:
    """Draft only. The workflow never posts this automatically."""
    return (
        "<!-- 草稿：本流程不自动创建 Issue，由操作者人工确认后决定。 -->\n"
        "## M8ven 周检异常提示（需人工复核）\n\n"
        + summary
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-watch",
        description="Explicit-watchlist, read-only M8ven weekly watch. Writes a Job Summary only.",
    )
    parser.add_argument("--watchlist", default=str(ROOT / "docs" / "mcp-watchlist.txt"))
    parser.add_argument("--state-file", default=".mcp-watch-state.json")
    parser.add_argument("--summary-out", help="defaults to $GITHUB_STEP_SUMMARY")
    parser.add_argument("--issue-out", help="write a draft Issue body here (with --issue)")
    parser.add_argument("--issue", action="store_true", help="enable the draft Issue body")
    parser.add_argument("--dry-run", action="store_true", help="emit Summary but do not write state or Issue")
    parser.add_argument("--allow-network", action="store_true", help="explicit process-scoped gate consent")
    parser.add_argument("--key-env", default="M8VEN_API_KEY")
    parser.add_argument("--min-interval", type=float, default=DEFAULT_MIN_INTERVAL)
    parser.add_argument("--days", type=int, default=HISTORY_DAYS)
    parser.add_argument("--max-targets", type=int, default=MAX_TARGETS)
    return parser


def _write_text(path: str | None, content: str, *, append: bool = False) -> None:
    """Write a report.

    ``$GITHUB_STEP_SUMMARY`` is one file shared by every step in a job, so it
    must be appended to. An explicit ``--summary-out`` is our own file: it is
    overwritten, otherwise running the script twice would produce two
    concatenated reports.
    """
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a" if append else "w", encoding="utf-8") as handle:
        handle.write(content)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        targets = load_watchlist(args.watchlist, args.max_targets)
    except (OSError, ValueError) as exc:
        print(f"mcp-watch: invalid watchlist: {exc}", file=sys.stderr)
        return 2
    if not args.allow_network:
        print(
            "mcp-watch: network gate is closed; pass --allow-network to grant "
            "explicit process-scoped consent",
            file=sys.stderr,
        )
        return 2
    if args.min_interval <= 0:
        print("mcp-watch: --min-interval must be > 0", file=sys.stderr)
        return 2

    estimated = len(targets) * 3
    if estimated > DAILY_BUDGET - BUDGET_HEADROOM:
        print(
            f"mcp-watch: {len(targets)} targets could need {estimated} calls; "
            f"daily budget is {DAILY_BUDGET}",
            file=sys.stderr,
        )
        return 2

    api_key = os.environ.get(args.key_env)
    state, state_reason = load_state(args.state_file)
    net_gate.open_gate(consent_by="cli:--allow-network")
    try:
        guard = policy.PolicyGuard(
            policy.RateLimiter(per_minute=3, per_day=DAILY_BUDGET),
            policy.CircuitBreaker(max_failures=3, cooldown_seconds=60.0),
        )
        client = m8ven.M8venClient(api_key=api_key, guard=guard)
        runtime = Runtime(client=client, min_interval=args.min_interval)
        reports = run_watch(targets, runtime, state, days=args.days)
    finally:
        net_gate.close_gate()

    now = datetime.now(timezone.utc)
    generated = now.isoformat().replace("+00:00", "Z")
    summary = render_summary(
        reports,
        state_reason=state_reason,
        generated_at_utc=generated,
        dry_run=args.dry_run,
        key_present=bool(api_key),
    )
    summary_out = args.summary_out or os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_out:
        # Only the shared Job Summary file is appended; an operator-supplied
        # --summary-out belongs to this run and is overwritten on every run.
        _write_text(summary_out, summary, append=args.summary_out is None)
    else:
        sys.stdout.write(summary)

    if not args.dry_run:
        save_state(args.state_file, build_state(reports, state, now))
        if args.issue and args.issue_out:
            Path(args.issue_out).write_text(
                render_issue_body(summary), encoding="utf-8"
            )

    # The Summary is intentionally written BEFORE this check: a red run must
    # still leave a complete, readable report for the operator.
    abnormal = [r.abnormal_error for r in reports if r.abnormal_error]
    if abnormal:
        print("mcp-watch: unexpected failure(s): " + "; ".join(abnormal), file=sys.stderr)
    all_unavailable = bool(reports) and all(
        r.fetch_status == "unavailable" for r in reports
    )
    if all_unavailable:
        print("mcp-watch: every target was unavailable (no data collected)", file=sys.stderr)
    return 3 if abnormal or all_unavailable else 0


if __name__ == "__main__":
    raise SystemExit(main())
