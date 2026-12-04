"""Standalone CLI: parse a local chat export into a self-contained HTML audit report.

The CLI is a thin presentation entry point. It maps CLI arguments onto the
server's environment contract and reuses the exact same query, parsing, and
completeness logic as the MCP tools; it never recomputes a completeness
verdict, it only renders the receipts the shared logic already produced.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from chat_audit_mcp import __version__ as TOOL_VERSION

_PROBE_START = "1900-01-01T00:00:00Z"
_PROBE_END = "2100-01-01T00:00:00Z"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bump_second(timestamp: str) -> str:
    """Add one second to a UTC RFC 3339 timestamp.

    Used when deriving a query interval from the file's observed last message:
    the query interval is half-open, so the endpoint must sit one tick past
    the last message or that message would be excluded.
    """
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return timestamp
    return (parsed + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _default_source_id(path: Path) -> str:
    stem = re.sub(r"[^0-9a-zA-Z_-]+", "-", path.stem).strip("-")
    return stem or "export"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat-audit-report",
        description=(
            "Parse a local chat export (QQ CSV/JSON/JSONL, Telegram Desktop JSON, "
            "or mock CSV) and render a self-contained HTML audit report. "
            "No network requests; message bodies are never written to disk."
        ),
    )
    parser.add_argument("file", help="path to the exported chat file")
    parser.add_argument(
        "--chat-id", default=None,
        help="report only this conversation (default: every conversation in the file)",
    )
    parser.add_argument(
        "--start", default=None,
        help="query interval start, UTC RFC 3339 (provide together with --end)",
    )
    parser.add_argument(
        "--end", default=None,
        help="query interval end, UTC RFC 3339 (provide together with --start)",
    )
    parser.add_argument(
        "--coverage-start", default=None,
        help="declared coverage start of the export, UTC RFC 3339 (with --coverage-end)",
    )
    parser.add_argument(
        "--coverage-end", default=None,
        help="declared coverage end of the export, UTC RFC 3339 (with --coverage-start)",
    )
    parser.add_argument(
        "--timezone", default=None,
        help="IANA timezone for timestamps without an offset (default: Asia/Shanghai)",
    )
    parser.add_argument(
        "--parser", default=None,
        help="parser: auto, mock_csv, qq_csv, qq_json, telegram_json (default: auto)",
    )
    parser.add_argument(
        "--source-id", default=None,
        help="stable source id (default: derived from the file name)",
    )
    parser.add_argument(
        "--out", default=None,
        help="output HTML path (default: <file>.audit.html next to the source)",
    )
    parser.add_argument(
        "--page-size", type=int, default=100,
        help="page size for the internal query (default: 100)",
    )
    parser.add_argument(
        "--max-messages", type=int, default=5000,
        help="per-conversation result cap (default: 5000)",
    )
    return parser


def _configure_environment(args: argparse.Namespace, file_path: Path) -> None:
    """Map CLI arguments onto the server module's environment contract."""
    os.environ["CHAT_IMPORT_ROOT"] = str(file_path.parent)
    os.environ["CHAT_FILE_NAME"] = file_path.name
    if args.parser:
        os.environ["CHAT_PARSER"] = args.parser
    os.environ["CHAT_SOURCE_ID"] = args.source_id or _default_source_id(file_path)
    os.environ["CHAT_PLATFORM"] = "local-export"
    os.environ["CHAT_ID"] = "local:export"
    os.environ["CHAT_NAME"] = "本地导出会话"
    if args.timezone:
        os.environ["CHAT_SOURCE_TIMEZONE"] = args.timezone
    if args.coverage_start or args.coverage_end:
        if not (args.coverage_start and args.coverage_end):
            print(
                "error: --coverage-start and --coverage-end must be provided together",
                file=sys.stderr,
            )
            raise SystemExit(2)
        os.environ["SOURCE_COVERAGE_START"] = args.coverage_start
        os.environ["SOURCE_COVERAGE_END"] = args.coverage_end


def _fetch_all(server_module, chat_id: str, start_time: str, end_time: str,
               page_size: int, max_messages: int) -> list[dict]:
    """Run the shared query to completion and return every page's result.

    Calls the underlying tool functions (unwrapped, so CLI use does not emit
    MCP audit-log noise); the completeness verdicts inside each page still come
    from the exact same receipt logic the MCP tools expose.
    """
    query = inspect.unwrap(server_module.get_messages_by_range)
    pages = []
    result = query(
        chat_id, start_time, end_time,
        page_size=page_size, max_messages=max_messages,
    )
    pages.append(result)
    while True:
        integrity = result.get("integrity") or {}
        if not (integrity.get("can_continue") and integrity.get("next_page_token")):
            break
        result = query(
            chat_id, start_time, end_time,
            page_size=page_size, max_messages=max_messages,
            query_id=result.get("query_id"),
            continuation_token=integrity["next_page_token"],
        )
        pages.append(result)
    return pages


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    file_path = Path(args.file).expanduser().resolve()
    if not file_path.is_file():
        print(f"error: source file not found: {file_path}", file=sys.stderr)
        return 2
    out_path = (
        Path(args.out).expanduser().resolve()
        if args.out
        else file_path.with_name(file_path.stem + ".audit.html")
    )

    if (args.start is None) != (args.end is None):
        print("error: --start and --end must be provided together", file=sys.stderr)
        return 2

    _configure_environment(args, file_path)

    # Import the shared server module only after the environment contract is
    # set, so its module-level configuration picks up the CLI arguments.
    from chat_audit_mcp import server
    from chat_audit_mcp.report_render import render_report

    try:
        discovery = inspect.unwrap(server.list_allowed_chats)()
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    items = list(discovery.get("items") or [])
    discovery_warnings = list((discovery.get("discovery") or {}).get("warnings") or [])

    if args.chat_id:
        items = [item for item in items if item.get("chat_id") == args.chat_id]
        if not items:
            print(
                f"error: chat_id not present in the file: {args.chat_id}",
                file=sys.stderr,
            )
            return 2
    if not items:
        print("error: no conversations discovered in the file.", file=sys.stderr)
        for warning in discovery_warnings[:10]:
            print(f"  - {warning}", file=sys.stderr)
        return 2

    requested_start = args.start
    requested_end = args.end
    if not requested_start and args.coverage_start and args.coverage_end:
        # No explicit interval: fall back to the declared coverage of the
        # export, which the completeness logic will then verify.
        requested_start, requested_end = args.coverage_start, args.coverage_end

    chat_sections: list[dict] = []
    for item in items:
        chat_id = item.get("chat_id")
        chat_name = item.get("chat_name") or chat_id

        start_time = requested_start
        end_time = requested_end
        probe_derived_interval = False
        if not start_time:
            # No interval given at all: read the file's observed first/last
            # message times with a wide probe, then query that exact interval.
            probe = inspect.unwrap(server.get_messages_by_range)(
                chat_id, _PROBE_START, _PROBE_END,
                page_size=1, max_messages=1,
            )
            observed = (
                (probe.get("integrity") or {}).get("source_scan") or {}
            ).get("observed_message_time_range")
            if observed:
                start_time = observed["first"]
                end_time = _bump_second(observed["last"])
                probe_derived_interval = True
            else:
                start_time, end_time = _PROBE_START, _PROBE_END

        pages = _fetch_all(
            server, chat_id, start_time, end_time,
            args.page_size, args.max_messages,
        )
        final = pages[-1]
        integrity = final.get("integrity") or {}
        chat_sections.append({
            "chat_id": chat_id,
            "chat_name": chat_name,
            "receipt_id": final.get("receipt_id"),
            "query_id": final.get("query_id"),
            "fetch_status": integrity.get("fetch_status", "failed"),
            "is_truncated": integrity.get("is_truncated", True),
            "complete_for_requested_scope": integrity.get(
                "complete_for_requested_scope", False
            ),
            "completeness_category": integrity.get("completeness_category", "failed"),
            "completeness_basis": integrity.get("completeness_basis", ""),
            "start_time": start_time,
            "end_time": end_time,
            "time_semantics": "[start_time, end_time)",
            "source_scan": integrity.get("source_scan") or {},
            "has_more": integrity.get("has_more", False),
            "stop_reason": integrity.get("stop_reason"),
            "warnings": integrity.get("warnings") or [],
            "failure_reasons": final.get("failure_reasons") or [],
            "total_returned": sum(len(page.get("messages") or []) for page in pages),
            "page_count": len(pages),
            "probe_derived_interval": probe_derived_interval,
        })

    report_id = f"rep_{uuid.uuid4().hex[:8]}"
    html_document = render_report(
        report_id=report_id,
        generated_at=_utc_now(),
        tool_version=TOOL_VERSION,
        source_file_name=file_path.name,
        source_file_size_bytes=file_path.stat().st_size,
        source_sha256=_file_sha256(file_path),
        parser_id=(discovery.get("discovery") or {}).get("parser_id"),
        parser_version=(discovery.get("discovery") or {}).get("parser_version"),
        network_requests=server.PLUGIN_NETWORK_REQUESTS,
        discovery_warnings=discovery_warnings,
        chats=chat_sections,
    )
    out_path.write_text(html_document, encoding="utf-8")
    print(f"audit report written: {out_path}")
    for section in chat_sections:
        print(
            f"  {section['chat_id']}: {section['fetch_status']} · "
            f"{section['total_returned']} messages · "
            f"complete_for_requested_scope={section['complete_for_requested_scope']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
