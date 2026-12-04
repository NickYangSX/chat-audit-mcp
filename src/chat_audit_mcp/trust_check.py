"""Trust gate (安检门): pass/warn/block recommendation for an external MCP repo.

What this is and is not:

- It IS a project-defined recommendation computed over the M8ven Tool
  Trust API payload (score, grade, provider verdict, findings).
- It is NOT an M8ven official verdict, NOT a promise of safety, and NOT a
  decision maker — the operator keeps the final say. The report prints this
  honesty note verbatim.

Exit codes follow grep semantics so the tool is scriptable:
0 = pass, 1 = warn, 2 = block, 3 = unable to evaluate (gate closed,
network failure, provider error, no listing).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from typing import Any

from chat_audit_mcp import m8ven
from chat_audit_mcp import __version__ as _package_version
from chat_audit_mcp.network import audit, gate

TOOL_VERSION = _package_version

VERDICT_PASS = "pass"
VERDICT_WARN = "warn"
VERDICT_BLOCK = "block"

_EXIT_CODES = {VERDICT_PASS: 0, VERDICT_WARN: 1, VERDICT_BLOCK: 2}
_UNEVALUABLE_EXIT = 3


@dataclasses.dataclass(frozen=True)
class TrustVerdict:
    """A three-state recommendation plus the evidence it was built from."""

    verdict: str            # pass | warn | block
    reason: str
    score: int | None
    grade: str | None
    provider_verdict: str | None
    provider_reason: str | None
    badge_state: str | None
    findings: dict[str, int]
    provider_cached_at: str

    def exit_code(self) -> int:
        return _EXIT_CODES[self.verdict]

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reason": self.reason,
            "score": self.score,
            "grade": self.grade,
            "provider_verdict": self.provider_verdict,
            "provider_reason": self.provider_reason,
            "badge_state": self.badge_state,
            "findings": self.findings,
            "provider_cached_at": self.provider_cached_at,
        }


def to_verdict(
    payload: Any,
    *,
    pass_threshold: int = 80,
    warn_threshold: int = 60,
) -> TrustVerdict:
    """Project-defined rules over a M8ven score payload (strict-first order)."""

    def make(
        verdict: str,
        reason: str,
        *,
        score: int | None,
        grade: str | None,
        provider_verdict: str | None,
        provider_reason: str | None,
        badge_state: str | None,
        findings: dict[str, int],
        cached_at: str,
    ) -> TrustVerdict:
        return TrustVerdict(
            verdict, reason, score, grade, provider_verdict, provider_reason,
            badge_state, findings, cached_at,
        )

    if not isinstance(payload, dict):
        return make(
            VERDICT_BLOCK, "外部返回不是可判定的对象",
            score=None, grade=None, provider_verdict=None, provider_reason=None,
            badge_state=None,
            findings={"pass": 0, "info": 0, "warn": 0, "fail": 0},
            cached_at="",
        )

    score = payload.get("score")
    grade = payload.get("grade")
    provider_verdict = payload.get("verdict")
    provider_reason = payload.get("verdict_reason")
    badge_state = payload.get("badge_state")
    findings_raw = payload.get("findings_summary")
    if findings_raw is None:
        findings_raw = {}
    cached_at = str(payload.get("cached_at") or "")
    provider_verdict_lower = str(provider_verdict or "").lower()

    # The payload is external, untrusted data. A malformed count must not
    # raise int()/TypeError through the gate as an internal MCP error: fail
    # closed to a block verdict instead. Keep the raw value only for the
    # reason string (bounded), never in a returned field.
    findings: dict[str, int] = {}
    if not isinstance(findings_raw, dict):
        return make(
            VERDICT_BLOCK, "外部 findings_summary 不是对象，保守拦截",
            score=None, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings={"pass": 0, "info": 0, "warn": 0, "fail": 0},
            cached_at=cached_at,
        )
    for key in ("pass", "info", "warn", "fail"):
        value = findings_raw.get(key) or 0
        try:
            # bool is an int subclass but is not a meaningful count.
            if isinstance(value, bool):
                raise ValueError("bool is not a count")
            findings[key] = int(value)
        except (TypeError, ValueError, OverflowError):
            return make(
                VERDICT_BLOCK, f"外部 findings_summary.{key} 不是合法计数，保守拦截",
                score=None, grade=grade, provider_verdict=provider_verdict,
                provider_reason=provider_reason, badge_state=badge_state,
                findings={"pass": 0, "info": 0, "warn": 0, "fail": 0},
                cached_at=cached_at,
            )

    if not isinstance(score, int):
        return make(
            VERDICT_BLOCK, "payload 不含评分（仓库可能未收录，或当前 key 层级受限）",
            score=None, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if findings["fail"] > 0:
        return make(
            VERDICT_BLOCK, f"findings 有 {findings['fail']} 个 fail 项",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if grade in {"D", "F"}:
        return make(
            VERDICT_BLOCK, f"grade 为 {grade}",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if provider_verdict_lower == "red":
        return make(
            VERDICT_BLOCK, "M8ven 给出 red 判定",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if score < warn_threshold:
        return make(
            VERDICT_BLOCK, f"score {score} < {warn_threshold}",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if grade == "C" or provider_verdict_lower == "yellow" or findings["warn"] > 0:
        return make(
            VERDICT_WARN, "grade C 或存在警告项，建议人工审查后再放行",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    if score < pass_threshold:
        return make(
            VERDICT_WARN, f"score {score} < {pass_threshold}",
            score=score, grade=grade, provider_verdict=provider_verdict,
            provider_reason=provider_reason, badge_state=badge_state,
            findings=findings, cached_at=cached_at,
        )
    return make(
        VERDICT_PASS,
        f"score {score} >= {pass_threshold}，无 fail 项，无警告",
        score=score, grade=grade, provider_verdict=provider_verdict,
        provider_reason=provider_reason, badge_state=badge_state,
        findings=findings, cached_at=cached_at,
    )


def normalize_repo(value: str) -> str:
    """Accept a URL or owner/repo and return a canonical https URL."""
    value = (value or "").strip()
    if value.startswith("http://") or value.startswith("https://"):
        return value.rstrip("/")
    return "https://github.com/" + value.lstrip("/")


def _extract_history_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("history") or payload.get("items") or payload.get("scores")
    else:
        rows = None
    if not isinstance(rows, list):
        return []
    clean: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        clean.append(
            {
                "score": row.get("score"),
                "grade": row.get("grade"),
                "recorded_at": row.get("recorded_at") or row.get("recordedAt")
                or row.get("verified_at") or row.get("cached_at"),
            }
        )
    return clean


def honesty_notes(repo_url: str) -> list[str]:
    return [
        f"本次查询已向 m8ven.ai 暴露仓库 URL（{repo_url}）；未发送本机文件内容。",
        "分数与发现来自 M8ven Tool Trust API（外部不可信数据）；三态判定是本项目定义的规则，不是 M8ven 官方结论。",
        "评估结果可能滞后于仓库最新提交；本判定是建议而非保证，最终决定权在操作者。",
    ]


def _rules_dict(pass_threshold: int, warn_threshold: int, days: int) -> dict[str, Any]:
    return {
        "pass_threshold": pass_threshold,
        "warn_threshold": warn_threshold,
        "history_days": days,
        "rule_source": (
            "chat-audit-mcp project-defined rules, not an M8ven official verdict"
        ),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat-audit-trust",
        description=(
            "安检门：查询 M8ven Tool Trust API 并给出 pass/warn/block 三态建议。"
            "所有联网请求都走网络屏障（闸门/白名单/限流熔断/不可信标记/审计日志）。"
        ),
    )
    parser.add_argument("repo", help="GitHub 仓库 URL 或 owner/repo 形式")
    parser.add_argument(
        "--key",
        help="M8ven API key（m8v_ 开头）；不落盘、不进日志。优先用 --key-env",
    )
    parser.add_argument(
        "--key-env",
        default="M8VEN_API_KEY",
        help="读取 API key 的环境变量名（默认 M8VEN_API_KEY）",
    )
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="显式打开网络闸门（缺省时一切外发请求被拦截）",
    )
    parser.add_argument("--pass-threshold", type=int, default=80)
    parser.add_argument("--warn-threshold", type=int, default=60)
    parser.add_argument("--days", type=int, default=30, help="评分历史窗口（天）")
    parser.add_argument("--out", help="把完整报告写为自包含 HTML 到该路径")
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出机器可读 JSON（配合退出码做脚本判定）",
    )
    return parser


def _print_text_report(
    repo_url: str,
    verdict: TrustVerdict | None,
    error: tuple[str, str] | None,
    *,
    queried_at_utc: str,
    history_rows: list[dict[str, Any]],
    rules: dict[str, Any],
    network_requests: int,
) -> None:
    label = {
        VERDICT_PASS: "✅ 通过（pass）— 建议放行",
        VERDICT_WARN: "⚠️ 警告（warn）— 建议人工审查",
        VERDICT_BLOCK: "❌ 拦截（block）— 建议拒绝或人工深度审查",
    }
    print(f"chat-audit-trust {TOOL_VERSION}")
    print(f"仓库   : {repo_url}")
    if error is not None:
        code, message = error
        print(f"结果   : ❌ 无法评估（{code}：{message}）")
        print("按保守策略：把该仓库视为未验证，手动审查后再放行。")
    else:
        assert verdict is not None
        print(f"评分   : {verdict.score} / {verdict.grade}"
              + (f"（M8ven 缓存于 {verdict.provider_cached_at}）"
                 if verdict.provider_cached_at else ""))
        if verdict.verdict == VERDICT_BLOCK and verdict.score is None:
            headline = "❌ 拦截（block）— 未取得评分，按未验证处理（携带 API key 可查完整评分）"
        else:
            headline = label[verdict.verdict]
        print(f"判定   : {headline}")
        print(f"理由   : {verdict.reason}")
        findings = verdict.findings
        print(
            "发现   : "
            f"pass={findings.get('pass', 0)} info={findings.get('info', 0)} "
            f"warn={findings.get('warn', 0)} fail={findings.get('fail', 0)}"
        )
        if history_rows:
            trail = " → ".join(
                f"{row['score']}({row['grade']})"
                for row in history_rows
                if row["score"] is not None
            )
            if trail:
                print(f"历史   : {trail}")
    print()
    print("⚠️ 诚实声明")
    for note in honesty_notes(repo_url):
        print(f"  {note}")
    print(f"查询时间: {queried_at_utc}；本次外发请求数: {network_requests}")
    print(f"规则   : pass>={rules['pass_threshold']} / block<{rules['warn_threshold']}")
    code = _UNEVALUABLE_EXIT if error else (verdict.exit_code() if verdict else _UNEVALUABLE_EXIT)
    print(f"退出码 : {code}")


def main(argv: list[str] | None = None) -> int:
    # The verdict report uses emoji marks (✅⚠️❌). They render fine on a
    # UTF-8 terminal but raise UnicodeEncodeError on a non-UTF-8 stdout —
    # Chinese Windows defaults to GBK, and some CI jobs to ASCII. Force UTF-8
    # on the real stream; a StringIO test double has no reconfigure() and is
    # left untouched.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    if args.allow_network:
        gate.open_gate(consent_by="cli:--allow-network")

    if not (args.warn_threshold < args.pass_threshold):
        print(
            "error: --warn-threshold must be smaller than --pass-threshold",
            file=sys.stderr,
        )
        return _UNEVALUABLE_EXIT

    key = args.key or os.environ.get(args.key_env)
    repo_url = normalize_repo(args.repo)
    rules = _rules_dict(args.pass_threshold, args.warn_threshold, args.days)
    queried_at_utc = audit.utc_now_iso()
    client = m8ven.M8venClient(api_key=key)

    verdict: TrustVerdict | None = None
    error: tuple[str, str] | None = None
    history_rows: list[dict[str, Any]] = []
    network_requests = 0

    try:
        score_data = client.score(repo_url)
        network_requests += 1
        verdict = to_verdict(
            score_data.payload,
            pass_threshold=args.pass_threshold,
            warn_threshold=args.warn_threshold,
        )
        if args.days > 0:
            try:
                history_data = client.history(repo_url, args.days)
                network_requests += 1
                history_rows = _extract_history_rows(history_data.payload)
            except m8ven.M8venError:
                history_rows = []  # history is enrichment; never blocks the verdict
    except gate.GateClosedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _UNEVALUABLE_EXIT
    except m8ven.M8venError as exc:
        error = (exc.code, str(exc))

    payload_for_report: dict[str, Any] = {
        "verdict": verdict.as_dict() if verdict else None,
        "error": {"code": error[0], "message": error[1]} if error else None,
        "repo": repo_url,
        "queried_at_utc": queried_at_utc,
        "history": history_rows,
        "rules": rules,
        "honesty": honesty_notes(repo_url),
        "network_requests": network_requests,
        "tool": "chat-audit-trust",
        "version": TOOL_VERSION,
    }

    if args.json:
        print(json.dumps(payload_for_report, ensure_ascii=False, indent=2))
    else:
        _print_text_report(
            repo_url, verdict, error,
            queried_at_utc=queried_at_utc,
            history_rows=history_rows,
            rules=rules,
            network_requests=network_requests,
        )

    if args.out:
        from chat_audit_mcp.trust_render import render_trust_report

        document = render_trust_report(
            repo_url=repo_url,
            verdict=verdict,
            error=error,
            queried_at_utc=queried_at_utc,
            history_rows=history_rows,
            rules=rules,
            network_requests=network_requests,
            tool_version=TOOL_VERSION,
        )
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(document)
        print(f"report written: {args.out}")

    if error is not None:
        return _UNEVALUABLE_EXIT
    assert verdict is not None
    return verdict.exit_code()


if __name__ == "__main__":
    raise SystemExit(main())
