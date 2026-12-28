from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("CHAT_SOURCE_TIMEZONE", "UTC")

from chat_audit_mcp import server  # noqa: E402
from chat_audit_mcp.parsers.qq_json import QQJSONParser  # noqa: E402
from citation_audit import audit_payload  # noqa: E402

SOURCE_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "qq-tool-integration.json"
FULL_COVERAGE = {
    "start_time": "2026-11-27T08:00:00Z",
    "end_time": "2026-11-27T11:00:00Z",
}


def _clear_parsed_source_cache() -> None:
    with server._CACHE_LOCK:
        if server._CACHE_TIMER is not None:
            server._CACHE_TIMER.cancel()
        server._CACHE_TIMER = None
        server._PARSED_SOURCE_CACHE = None


def test_real_get_messages_by_range_pages_feed_citation_audit(monkeypatch) -> None:
    _clear_parsed_source_cache()
    monkeypatch.setattr(server, "SOURCE_PATH", SOURCE_FIXTURE)
    monkeypatch.setattr(server, "SOURCE_COVERAGE_RANGE", dict(FULL_COVERAGE))
    monkeypatch.setattr(server, "SOURCE_ID", "synthetic-citation-audit")
    monkeypatch.setattr(server, "CHAT_ID", "synthetic-chat")
    monkeypatch.setattr(server, "PLATFORM", "qq")
    monkeypatch.setattr(server, "PARSER_CLASS", QQJSONParser)
    monkeypatch.setattr(server, "PARSER_ID", QQJSONParser.parser_id)
    monkeypatch.setattr(server, "PARSER_VERSION", QQJSONParser.parser_version)
    monkeypatch.setattr(server, "SOURCE_TIMEZONE", "UTC")

    try:
        first = server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time="2026-11-27T09:00:00Z",
            end_time="2026-11-27T10:00:00Z",
            page_size=2,
            max_messages=10,
        )
        assert first["integrity"]["fetch_status"] == "partial"
        assert first["integrity"]["source_scan"]["time_coverage_proven"] is True
        assert len(first["messages"]) == 2

        request_token = first["integrity"]["next_page_token"]
        second = server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time="2026-11-27T09:00:00Z",
            end_time="2026-11-27T10:00:00Z",
            page_size=2,
            max_messages=10,
            query_id=first["query_id"],
            continuation_token=request_token,
        )
        assert second["query_id"] == first["query_id"]
        assert second["integrity"]["fetch_status"] == "complete"
        assert second["integrity"]["complete_for_requested_scope"] is True
        assert len(second["messages"]) == 2
        assert first["failure_reasons"] == []
        assert second["failure_reasons"] == []

        # Keep each response in the tool's wire shape. The request cursor is
        # recorded as a companion field so the checker can verify page order.
        second_for_audit = {**second, "request_continuation_token": request_token}
        all_messages = first["messages"] + second["messages"]
        answer = "\n".join(
            f"- [FACT] {message['text']} Evidence: {message['message_id']}; "
            f"{message['timestamp']}; {message['sender']['display_name']}."
            for message in all_messages
        )
        report = audit_payload({"answer": answer, "pages": [first, second_for_audit]})

        assert report["status"] == "pass", report["findings"]
        assert report["claims_parsed"] == 4
        assert report["query_id"] == first["query_id"]
        assert report["scope_status"]["complete_for_requested_scope"] is True
        assert report["scope_status"]["relevant_parse_errors"] == 0
        assert report["scope_status"]["failure_reasons"] == []
        assert report["findings"] == []
    finally:
        _clear_parsed_source_cache()
