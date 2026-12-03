"""Render an audit receipt as a self-contained, print-friendly HTML report.

The renderer is presentation-only: it reads the receipt produced by the
shared query/parsing/completeness logic and never recomputes a completeness
verdict. All completeness facts shown here come from the receipt fields.
"""

from __future__ import annotations

import html as _html
from typing import Any


def _esc(value: Any) -> str:
    return _html.escape("" if value is None else str(value), quote=True)


def _human_size(size_bytes: int) -> str:
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


_STATUS_LABEL: dict[str, tuple[str, str]] = {
    "complete": ("完整", "COMPLETE"),
    "partial": ("部分", "PARTIAL"),
    "failed": ("失败", "FAILED"),
    "denied": ("拒绝", "DENIED"),
}
_STATUS_CLASS = {"complete": "ok", "partial": "warn", "failed": "bad", "denied": "bad"}


def _gate_icon(state: str) -> str:
    return {"ok": "✅", "warn": "⚠️", "bad": "❌"}[state]


def _render_gates(chat: dict[str, Any]) -> str:
    scan = chat.get("source_scan") or {}
    declared = scan.get("declared_coverage_range")
    observed = scan.get("observed_message_time_range")
    in_scope = int(scan.get("in_scope_parse_errors") or 0)
    unknown_scope = int(scan.get("scope_unknown_parse_errors") or 0)
    out_scope = int(scan.get("out_of_scope_parse_errors") or 0)

    gates: list[tuple[str, str, str]] = []

    if scan.get("eof_reached"):
        gates.append(("ok", "文件扫描到结尾（EOF）", "解析器完整读取了文件。"))
    else:
        gates.append(("bad", "文件扫描到结尾（EOF）", "解析未到达文件结尾，数据可能不完整。"))

    if in_scope + unknown_scope == 0:
        detail = "请求范围内没有解析错误" + (
            f"（范围外另有 {out_scope} 个）" if out_scope else ""
        )
        gates.append(("ok", "范围内解析错误", detail))
    else:
        gates.append(
            ("warn", "范围内解析错误", f"{in_scope + unknown_scope} 条记录解析失败，可能缺失消息。")
        )

    if declared is None:
        gates.append(("warn", "声明覆盖包含请求区间", "导出未声明覆盖范围，无法证明请求区间被完整覆盖。"))
    elif scan.get("declared_range_covers_request"):
        gates.append(
            ("ok", "声明覆盖包含请求区间", f"{declared.get('start_time')} ~ {declared.get('end_time')}。")
        )
    else:
        gates.append(
            ("bad", "声明覆盖包含请求区间",
             f"声明覆盖 {declared.get('start_time')} ~ {declared.get('end_time')} 未包含请求区间。")
        )

    if observed is None:
        gates.append(("warn", "观测首末消息覆盖请求区间", "文件内没有观测到消息。"))
    elif scan.get("observed_bounds_cover_request"):
        gates.append(
            ("ok", "观测首末消息覆盖请求区间",
             f"首条 {observed.get('first')}，末条 {observed.get('last')}。")
        )
    else:
        gates.append(
            ("bad", "观测首末消息覆盖请求区间",
             f"首条 {observed.get('first')}，末条 {observed.get('last')}，未覆盖请求区间。")
        )

    if chat.get("has_more"):
        gates.append(("warn", "所有匹配消息已返回", "仍有未读取的后续分页。"))
    else:
        gates.append(("ok", "所有匹配消息已返回", "已返回全部匹配消息。"))

    if chat.get("stop_reason") == "max_messages":
        gates.append(("warn", "结果上限未截断", "触及 max_messages 上限，仍有匹配消息被省略。"))
    else:
        gates.append(("ok", "结果上限未截断", "未触及结果上限。"))

    rows = []
    for index, (state, label, detail) in enumerate(gates, start=1):
        rows.append(
            f'<li class="gate {state}">'
            f'<span class="gate-icon">{_gate_icon(state)}</span>'
            f'<span class="gate-label">{"①②③④⑤⑥"[index - 1]} {_esc(label)}</span>'
            f'<span class="gate-detail">{_esc(detail)}</span>'
            f"</li>"
        )
    return "\n".join(rows)


def _render_chat_section(chat: dict[str, Any]) -> str:
    status_key = chat.get("fetch_status") or "failed"
    label_zh, label_en = _STATUS_LABEL.get(status_key, (status_key, status_key))
    status_class = _STATUS_CLASS.get(status_key, "warn")
    scan = chat.get("source_scan") or {}
    declared = scan.get("declared_coverage_range")
    observed = scan.get("observed_message_time_range")
    complete = chat.get("complete_for_requested_scope")
    interval_note = (
        " <span class='muted'>（区间由文件观测首末推导，终点 +1 秒以包含末条消息；未指定查询范围）</span>"
        if chat.get("probe_derived_interval")
        else ""
    )

    failure_html = ""
    reasons = chat.get("failure_reasons") or []
    if reasons:
        items = "".join(
            f"<li>{_esc(item.get('message'))} <span class='code'>[{_esc(item.get('code'))}]</span></li>"
            for item in reasons
        )
        failure_html = f"<h3>不完整原因</h3><ul class='failures'>{items}</ul>"

    warnings_html = ""
    warnings = chat.get("warnings") or []
    if warnings:
        items = "".join(f"<li>{_esc(warning)}</li>" for warning in warnings[:20])
        warnings_html = f"<h3>警告</h3><ul class='warnings'>{items}</ul>"

    return f"""
<section class="card chat">
  <h2>{_esc(chat.get('chat_name'))} <span class="code chat-id">{_esc(chat.get('chat_id'))}</span></h2>
  <div class="verdict {status_class}">
    <span class="badge">{_esc(label_zh)} · {_esc(label_en)}</span>
    <div class="verdict-lines">
      <div class="verdict-line">
        请求范围完整：<strong>{'是' if complete else '否'}</strong>
        <span class="muted">（complete_for_requested_scope）</span>
      </div>
      <div class="verdict-line muted">
        分类：{_esc(chat.get('completeness_category'))} ·
        依据：{_esc(chat.get('completeness_basis'))} ·
        截断：{'是' if chat.get('is_truncated') else '否'}
      </div>
    </div>
  </div>

  <h3>六项完整性检查</h3>
  <ul class="gates">
    {_render_gates(chat)}
  </ul>

  <h3>时间覆盖</h3>
  <table class="kv">
    <tr><th>请求区间</th><td><span class="code">[{_esc(chat.get('start_time'))}, {_esc(chat.get('end_time'))})</span> 半开区间{interval_note}</td></tr>
    <tr><th>声明覆盖</th><td>{_esc(f"{declared.get('start_time')} ~ {declared.get('end_time')}") if declared else '未声明 ⚠️'}</td></tr>
    <tr><th>观测首条</th><td>{_esc(observed.get('first')) if observed else '无'}</td></tr>
    <tr><th>观测末条</th><td>{_esc(observed.get('last')) if observed else '无'}</td></tr>
  </table>

  <h3>扫描统计</h3>
  <table class="kv">
    <tr><th>扫描记录</th><td>{_esc(scan.get('records_scanned'))}</td></tr>
    <tr><th>跳过记录</th><td>{_esc(scan.get('records_skipped'))}</td></tr>
    <tr><th>解析错误（总）</th><td>{_esc(scan.get('parse_errors'))}</td></tr>
    <tr><th>本报告消息数</th><td>{_esc(chat.get('total_returned'))}（{_esc(chat.get('page_count'))} 页）</td></tr>
    <tr><th>查询收据</th><td><span class="code">{_esc(chat.get('receipt_id'))}</span> · query <span class="code">{_esc(chat.get('query_id'))}</span></td></tr>
  </table>

  {failure_html}
  {warnings_html}
</section>"""


def render_report(
    *,
    report_id: str,
    generated_at: str,
    tool_version: str,
    source_file_name: str,
    source_file_size_bytes: int,
    source_sha256: str,
    parser_id: str | None,
    parser_version: str | None,
    network_requests: int,
    discovery_warnings: list[str],
    chats: list[dict[str, Any]],
) -> str:
    """Render a complete, self-contained HTML audit report (no external assets)."""
    discovery_html = ""
    if discovery_warnings:
        items = "".join(f"<li>{_esc(item)}</li>" for item in discovery_warnings[:20])
        discovery_html = (
            "<section class=\"card\"><h2>文件发现警告</h2>"
            f"<ul class='warnings'>{items}</ul></section>"
        )

    chat_sections = "\n".join(_render_chat_section(chat) for chat in chats)
    verify_windows = f"Get-FileHash -Algorithm SHA256 \"{source_file_name}\""
    verify_unix = f"sha256sum {source_file_name}"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="chat-audit-mcp {_esc(tool_version)}">
<title>聊天记录审计报告 · {_esc(source_file_name)}</title>
<style>
  :root {{
    --ink: #1f2328; --muted: #59636e; --line: #d8dee4;
    --brand: #0e2a47; --brand-2: #1f4e79;
    --ok: #1a7f37; --ok-bg: #dafbe1;
    --warn: #9a6700; --warn-bg: #fff8c5;
    --bad: #cf222e; --bad-bg: #ffebe9;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    color: var(--ink); background: #f6f8fa; margin: 0; padding: 24px 12px 48px;
    line-height: 1.6;
  }}
  .page {{ max-width: 860px; margin: 0 auto; }}
  header.hero {{
    background: linear-gradient(135deg, var(--brand), var(--brand-2));
    color: #fff; border-radius: 12px; padding: 26px 28px 20px; margin-bottom: 18px;
  }}
  header.hero h1 {{ margin: 0 0 6px; font-size: 26px; letter-spacing: .5px; }}
  header.hero .sub {{ opacity: .85; font-size: 13px; }}
  .card {{
    background: #fff; border: 1px solid var(--line); border-radius: 12px;
    padding: 18px 24px; margin-bottom: 18px;
  }}
  .card h2 {{
    margin: 0 0 12px; font-size: 18px;
    border-bottom: 1px solid var(--line); padding-bottom: 8px;
  }}
  .card h3 {{ margin: 18px 0 8px; font-size: 14px; color: var(--brand-2); }}
  .code {{
    font-family: ui-monospace, Consolas, "Courier New", monospace;
    font-size: 12.5px; word-break: break-all;
  }}
  .chat-id {{ color: var(--muted); font-size: 11.5px; margin-left: 6px; }}
  table.kv {{ width: 100%; border-collapse: collapse; }}
  table.kv th {{
    text-align: left; color: var(--muted); font-weight: 500; font-size: 13px;
    padding: 5px 12px 5px 0; width: 168px; vertical-align: top; white-space: nowrap;
  }}
  table.kv td {{ padding: 5px 0; font-size: 13.5px; word-break: break-all; }}
  .hash {{ background: #f0f2f5; border-radius: 6px; padding: 2px 8px; user-select: all; }}
  .verdict {{
    border-radius: 10px; padding: 14px 16px; display: flex; gap: 16px;
    align-items: center; flex-wrap: wrap;
  }}
  .verdict.ok {{ background: var(--ok-bg); border: 1px solid #aceebb; }}
  .verdict.warn {{ background: var(--warn-bg); border: 1px solid #d4a72c66; }}
  .verdict.bad {{ background: var(--bad-bg); border: 1px solid #ff818266; }}
  .verdict .badge {{
    font-size: 18px; font-weight: 700; letter-spacing: 1px; padding: 6px 14px;
    border-radius: 8px; color: #fff; flex: none;
  }}
  .verdict.ok .badge {{ background: var(--ok); }}
  .verdict.warn .badge {{ background: var(--warn); }}
  .verdict.bad .badge {{ background: var(--bad); }}
  .verdict-line {{ font-size: 14px; }}
  .muted {{ color: var(--muted); }}
  ul.gates {{ list-style: none; margin: 8px 0 0; padding: 0; }}
  li.gate {{
    display: flex; gap: 10px; align-items: baseline; padding: 7px 10px;
    border-radius: 8px; margin-bottom: 4px; font-size: 13.5px;
  }}
  li.gate.ok {{ background: #f4fbf6; }}
  li.gate.warn {{ background: #fffdf0; }}
  li.gate.bad {{ background: #fff8f8; }}
  .gate-icon {{ flex: none; }}
  .gate-label {{ flex: none; font-weight: 600; }}
  .gate-detail {{ color: var(--muted); }}
  ul.warnings, ul.failures {{ margin: 6px 0 0; padding-left: 20px; font-size: 13px; }}
  ul.failures {{ color: var(--bad); }}
  ul.warnings {{ color: var(--warn); }}
  .fine {{
    font-size: 12px; color: var(--muted);
    border-top: 1px dashed var(--line); padding-top: 8px; margin-top: 12px;
  }}
  footer {{ text-align: center; color: var(--muted); font-size: 12px; margin-top: 10px; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .card, header.hero {{ border-radius: 0; border-left: 0; border-right: 0; }}
    header.hero {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  }}
</style>
</head>
<body>
<div class="page">
  <header class="hero">
    <h1>聊天记录审计报告</h1>
    <div class="sub">chat-audit-mcp · 由本地导出文件生成 · 零网络请求 · 未上传任何数据</div>
  </header>

  <section class="card">
    <h2>报告标识</h2>
    <table class="kv">
      <tr><th>报告编号</th><td><span class="code">{_esc(report_id)}</span></td></tr>
      <tr><th>生成时间</th><td>{_esc(generated_at)}（UTC）</td></tr>
      <tr><th>工具版本</th><td>chat-audit-mcp {_esc(tool_version)}</td></tr>
    </table>
  </section>

  <section class="card">
    <h2>源文件</h2>
    <table class="kv">
      <tr><th>文件名</th><td>{_esc(source_file_name)}</td></tr>
      <tr><th>大小</th><td>{_esc(_human_size(source_file_size_bytes))}</td></tr>
      <tr><th>SHA-256</th><td><span class="code hash">{_esc(source_sha256)}</span></td></tr>
      <tr><th>独立验证</th><td>
        <div class="code">{_esc(verify_windows)}</div>
        <div class="code">{_esc(verify_unix)}</div>
        <div class="muted">将命令输出与上方哈希比对，即可确认这份报告对应的源文件。</div>
      </td></tr>
      <tr><th>解析器</th><td>{_esc(parser_id or '未识别')} v{_esc(parser_version or '-')}</td></tr>
    </table>
  </section>

  {chat_sections}

  {discovery_html}

  <section class="card">
    <h2>处理声明</h2>
    <table class="kv">
      <tr><th>网络请求</th><td><strong>network = {_esc(network_requests)}</strong> — 代码路径未发起任何网络请求。</td></tr>
      <tr><th>消息正文</th><td>仅在内存中处理，不写入磁盘。</td></tr>
      <tr><th>源文件</th><td>未复制、未上传；绝对路径未记录。</td></tr>
    </table>
    <p class="fine">⚠️ <strong>完整性边界：</strong>本报告只证明「这份导出文件」的内部一致性（是否读到结尾、解析是否出错、时间覆盖是否被声明）。它不能证明导出文件包含平台上的全部历史消息——平台本身可能未保留、导出工具可能遗漏。network = 0 是本代码路径的自报声明；如需独立证明，请在防火墙或沙箱中运行并抓包验证。</p>
  </section>

  <footer>本报告由 chat-audit-mcp {_esc(tool_version)} 在本地生成 · {_esc(generated_at)} UTC · 可凭文件哈希独立复核</footer>
</div>
</body>
</html>
"""
