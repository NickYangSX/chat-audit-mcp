"""Tests for the standalone CLI and the HTML report renderer.

The renderer tests are pure and need no third-party packages. The end-to-end
tests drive `report_cli.main` against the real server module, so they run only
when the `mcp` package is importable (the server imports it at module load).
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.report_render import render_report, _esc, _human_size  # noqa: E402
from chat_audit_mcp.report_cli import (  # noqa: E402
    _bump_second,
    _default_source_id,
    _file_sha256,
)

_MCP_AVAILABLE = importlib.util.find_spec("mcp") is not None

START = "2023-11-27T01:51:42Z"
END = "2023-11-27T02:05:30Z"


def _chat(**overrides) -> dict:
    chat = {
        "chat_id": "local:export",
        "chat_name": "测试群",
        "receipt_id": "r_q1",
        "query_id": "q1",
        "fetch_status": "complete",
        "is_truncated": False,
        "complete_for_requested_scope": True,
        "completeness_category": "complete",
        "completeness_basis": "parsed_from_file_end",
        "start_time": START,
        "end_time": END,
        "time_semantics": "[start_time, end_time)",
        "source_scan": {
            "eof_reached": True,
            "in_scope_parse_errors": 0,
            "scope_unknown_parse_errors": 0,
            "out_of_scope_parse_errors": 0,
            "parse_errors": 0,
            "records_scanned": 4,
            "records_skipped": 0,
            "observed_message_time_range": {"first": START, "last": END},
            "declared_coverage_range": {"start_time": START, "end_time": END},
            "observed_bounds_cover_request": True,
            "declared_range_covers_request": True,
        },
        "has_more": False,
        "stop_reason": None,
        "warnings": [],
        "failure_reasons": [],
        "total_returned": 3,
        "page_count": 1,
        "probe_derived_interval": False,
    }
    chat.update(overrides)
    return chat


def _render(chats, **report_overrides) -> str:
    kwargs = dict(
        report_id="rep_test0001",
        generated_at="2026-12-03T00:00:00Z",
        tool_version="0.1.4",
        source_file_name="messages.csv",
        source_file_size_bytes=303,
        source_sha256="ab" * 32,
        parser_id="mock_csv",
        parser_version="1",
        network_requests=0,
        discovery_warnings=[],
        chats=chats,
    )
    kwargs.update(report_overrides)
    return render_report(**kwargs)


class RendererTests(unittest.TestCase):
    def test_esc(self):
        self.assertEqual(_esc(None), "")
        self.assertEqual(_esc("<a>&"), "&lt;a&gt;&amp;")

    def test_human_size(self):
        self.assertEqual(_human_size(0), "0 B")
        self.assertEqual(_human_size(1536), "1.5 KB")

    def test_complete_badge_and_all_gates(self):
        html = _render([_chat()])
        self.assertIn("完整 · COMPLETE", html)
        for mark in ("①", "②", "③", "④", "⑤", "⑥"):
            self.assertIn(mark, html)
        self.assertIn("✅", html)
        # The honesty fine-print carries its own ⚠️ even on complete reports;
        # the assertion that matters is that no GATE is flagged.
        self.assertNotIn('<li class="gate warn">', html)
        self.assertIn("network = 0", html)
        self.assertIn("ab" * 32, html)

    def test_partial_badge_with_failure_reason(self):
        chat = _chat(
            fetch_status="partial",
            is_truncated=True,
            complete_for_requested_scope=False,
            completeness_category="scope_coverage_unproven",
            completeness_basis="file_time_coverage_partial",
            source_scan={
                **_chat()["source_scan"],
                "declared_coverage_range": None,
                "declared_range_covers_request": False,
            },
            failure_reasons=[
                {"code": "FILE_TIME_COVERAGE_PARTIAL", "message": "no proof"}
            ],
            warnings=["EOF was reached but coverage is unproven."],
        )
        html = _render([chat])
        self.assertIn("部分 · PARTIAL", html)
        self.assertIn("⚠️", html)
        self.assertIn("FILE_TIME_COVERAGE_PARTIAL", html)

    def test_html_escapes_chat_name(self):
        chat = _chat(chat_name="<script>alert(1)</script>")
        html = _render([chat])
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_probe_derived_interval_note(self):
        chat = _chat(probe_derived_interval=True)
        html = _render([chat])
        self.assertIn("区间由文件观测首末推导", html)


class CliHelperTests(unittest.TestCase):
    def test_bump_second(self):
        self.assertEqual(_bump_second("2023-11-27T02:05:30Z"), "2023-11-27T02:05:31Z")
        self.assertEqual(_bump_second("garbage"), "garbage")

    def test_default_source_id(self):
        self.assertEqual(_default_source_id(Path("qq-group.csv")), "qq-group")
        self.assertEqual(_default_source_id(Path("my chat! v2.csv")), "my-chat-v2")

    def test_file_sha256(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.txt"
            path.write_text("hello", encoding="utf-8")
            self.assertEqual(_file_sha256(path), hashlib.sha256(b"hello").hexdigest())


@unittest.skipUnless(_MCP_AVAILABLE, "mcp package not available")
class CliEndToEndTests(unittest.TestCase):
    """Drive report_cli.main against the real server module.

    The server reads its configuration at import time, so these tests patch
    the server's module attributes directly (the same pattern
    test_local_query uses) instead of relying on environment variables.
    """

    def setUp(self) -> None:
        from chat_audit_mcp import server
        from chat_audit_mcp.parsers.mock_csv import MockCSVParser

        self.server = server
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.csv_path = Path(self.temp_dir.name) / "messages.csv"
        self.csv_path.write_text(
            "发送时间,发送人,消息内容,消息ID\n"
            "2023/11/27 09:51:42,高祥瑞,消息一,\n"
            "2023/11/27 09:52:10,张敏,消息二,\n"
            "2023/11/27 10:05:30,王杰,消息三,\n",
            encoding="utf-8",
        )
        self.original = {
            name: getattr(server, name)
            for name in (
                "SOURCE_PATH", "SOURCE_COVERAGE_RANGE", "SOURCE_ID", "CHAT_ID",
                "PLATFORM", "PARSER_CLASS", "PARSER_ID", "PARSER_VERSION",
                "SOURCE_TIMEZONE",
            )
        }
        server.SOURCE_PATH = self.csv_path
        server.SOURCE_COVERAGE_RANGE = None
        server.SOURCE_ID = "cli-test"
        server.CHAT_ID = "local:export"
        server.PLATFORM = "mock"
        server.PARSER_CLASS = MockCSVParser
        server.PARSER_ID = MockCSVParser.parser_id
        server.PARSER_VERSION = MockCSVParser.parser_version
        server.SOURCE_TIMEZONE = "Asia/Shanghai"
        self._clear_cache()

    def tearDown(self) -> None:
        for name, value in self.original.items():
            setattr(self.server, name, value)
        self._clear_cache()

    def _clear_cache(self) -> None:
        with self.server._CACHE_LOCK:
            if self.server._CACHE_TIMER is not None:
                self.server._CACHE_TIMER.cancel()
            self.server._CACHE_TIMER = None
            self.server._PARSED_SOURCE_CACHE = None

    def test_main_probe_mode_writes_partial_report(self):
        from chat_audit_mcp.report_cli import main

        out = Path(self.temp_dir.name) / "report.html"
        with mock.patch.dict(os.environ, {}, clear=False):
            code = main(
                [str(self.csv_path), "--parser", "mock_csv", "--out", str(out)]
            )
        self.assertEqual(code, 0)
        self.assertTrue(out.is_file())
        html = out.read_text(encoding="utf-8")
        self.assertIn("聊天记录审计报告", html)
        self.assertIn("部分 · PARTIAL", html)
        self.assertIn("network = 0", html)

    def test_main_complete_scenario(self):
        from chat_audit_mcp.report_cli import main

        self.server.SOURCE_COVERAGE_RANGE = {"start_time": START, "end_time": END}
        out = Path(self.temp_dir.name) / "report.html"
        with mock.patch.dict(os.environ, {}, clear=False):
            code = main(
                [
                    str(self.csv_path), "--parser", "mock_csv", "--out", str(out),
                    "--coverage-start", START, "--coverage-end", END,
                    "--start", START, "--end", END,
                ]
            )
        self.assertEqual(code, 0)
        html = out.read_text(encoding="utf-8")
        self.assertIn("完整 · COMPLETE", html)


if __name__ == "__main__":
    unittest.main()
