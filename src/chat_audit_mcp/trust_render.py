"""Render a trust-gate verdict as a self-contained, print-friendly HTML report.

Presentation-only, same style family as report_render.py: inline CSS, no
external resources, honest notes always visible.
"""

from __future__ import annotations

import html as _html
from typing import Any

from chat_audit_mcp.trust_check import TrustVerdict, honesty_notes

_VERDICT_LABEL = {
    "pass": ("通过", "PASS"),
    "warn": ("警告", "WARN"),
    "block": ("拦截", "BLOCK"),
}
_VERDICT_CLASS = {"pass": "ok", "warn": "warn", "block": "bad"}


def _esc(value: Any) -> str:
    return _html.escape("" if value is None else str(value), quote=True)


def render_trust_report(
    *,
    repo_url: str,
    verdict: TrustVerdict | None,
    error: tuple[str, str] | None,
    queried_at_utc: str,
    history_rows: list[dict[str, Any]],
    rules: dict[str, Any],
    network_requests: int,
    tool_version: str,
) -> str:
    if verdict is not None:
        badge_class = _VERDICT_CLASS[verdict.verdict]
        badge_text = f"{_VERDICT_LABEL[verdict.verdict][0]} · {_VERDICT_LABEL[verdict.verdict][1]}"
        no_score_note = ""
        if verdict.score is None:
            no_score_note = (
                "<p class='reason'>未取得评分数值（匿名层级）；"
                "携带 API key 查询可取得完整评分。</p>"
            )
        verdict_html = f"""
<section class="verdict {badge_class}">
  <h2>判定：{_esc(badge_text)}</h2>
  <p class="reason">{_esc(verdict.reason)}</p>
  {no_score_note}
  <table class="facts">
    <tr><th>评分</th><td>{_esc(verdict.score)} / {_esc(verdict.grade)}</td></tr>
    <tr><th>M8ven 判定</th><td>{_esc(verdict.provider_verdict)}</td></tr>
    <tr><th>M8ven 理由</th><td>{_esc(verdict.provider_reason)}</td></tr>
    <tr><th>badge_state</th><td>{_esc(verdict.badge_state)}</td></tr>
    <tr><th>发现</th><td>
      pass={verdict.findings['pass']} info={verdict.findings['info']}
      warn={verdict.findings['warn']} fail={verdict.findings['fail']}
    </td></tr>
    <tr><th>数据缓存时间</th><td>{_esc(verdict.provider_cached_at)}</td></tr>
  </table>
</section>
"""
    else:
        code, message = error if error else ("UNKNOWN", "")
        verdict_html = f"""
<section class="verdict unevaluable">
  <h2>判定：无法评估（UNEVAILABLE）</h2>
  <p class="reason">查询未能取得可判定的评估：{_esc(code)} — {_esc(message)}</p>
  <p>按保守策略：把该仓库视为<strong>未验证</strong>，人工审查后再放行。</p>
</section>
"""

    history_html = ""
    if history_rows:
        rows = "".join(
            f"<li>{_esc(row['score'])} ({_esc(row['grade'])})"
            + (f" · {_esc(row['recorded_at'])}" if row.get("recorded_at") else "")
            + "</li>"
            for row in history_rows
        )
        history_html = f"<section><h2>评分历史</h2><ol>{rows}</ol></section>"

    honesty_items = "".join(f"<li>{_esc(note)}</li>" for note in honesty_notes(repo_url))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>信任安检门报告 · {_esc(repo_url)}</title>
<style>
  :root {{
    --ink: #1b2a4a; --muted: #5a6b8c; --line: #dfe5f0; --bg: #f6f8fc;
    --ok: #1f7a44; --warn: #a5660a; --bad: #b3261e; --gray: #6b7280;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    color: var(--ink); background: var(--bg); margin: 0; padding: 24px;
    max-width: 860px; margin-left: auto; margin-right: auto;
  }}
  h1 {{ font-size: 1.5rem; margin: 0 0 4px; }}
  .meta {{ color: var(--muted); font-size: .85rem; margin-bottom: 16px; }}
  section {{ background: #fff; border: 1px solid var(--line); border-radius: 10px;
             padding: 16px 20px; margin-bottom: 16px; }}
  h2 {{ font-size: 1.05rem; margin: 0 0 10px; }}
  .verdict.ok {{ border-left: 6px solid var(--ok); }}
  .verdict.warn {{ border-left: 6px solid var(--warn); }}
  .verdict.bad {{ border-left: 6px solid var(--bad); }}
  .verdict.unevaluable {{ border-left: 6px solid var(--gray); }}
  .verdict h2 {{ font-size: 1.25rem; }}
  .reason {{ margin: 4px 0 12px; }}
  table.facts {{ border-collapse: collapse; width: 100%; }}
  table.facts th, table.facts td {{ text-align: left; padding: 6px 8px;
                                    border-bottom: 1px solid var(--line);
                                    font-size: .92rem; }}
  table.facts th {{ color: var(--muted); width: 150px; font-weight: 600; }}
  ol li {{ margin: 4px 0; }}
  ul.honesty li {{ margin: 6px 0; }}
  footer {{ color: var(--muted); font-size: .8rem; margin-top: 20px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} section {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<header>
  <h1>信任安检门报告</h1>
  <div class="meta">chat-audit-trust {_esc(tool_version)} · 查询于 {_esc(queried_at_utc)}（UTC）</div>
</header>
<section>
  <h2>目标仓库</h2>
  <p><code>{_esc(repo_url)}</code></p>
</section>
{verdict_html}
{history_html}
<section>
  <h2>判定规则（本项目定义，非 M8ven 官方结论）</h2>
  <ul>
    <li>pass 阈值：score ≥ {_esc(rules['pass_threshold'])}，且无 fail 项、无警告</li>
    <li>block 阈值：score &lt; {_esc(rules['warn_threshold'])}，或有 fail 项，或 grade D/F，或 M8ven red</li>
    <li>两者之间（含 grade C、yellow、warn 项）判 warn</li>
  </ul>
</section>
<section>
  <h2>诚实声明</h2>
  <ul class="honesty">{honesty_items}</ul>
</section>
<footer>
  本次外发请求数：{network_requests} · 本报告由本机生成，数据来自 M8ven Tool Trust API（外部不可信来源）。
</footer>
</body>
</html>
"""
