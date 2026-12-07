from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("CHAT_SOURCE_TIMEZONE", "UTC")

from chat_audit_mcp import server
from chat_audit_mcp.parsers.base import SourceFileTooLargeError
from chat_audit_mcp.parsers.qq_json import QQJSONParser
from chat_audit_mcp.parsers.telegram_json import TelegramJSONParser

FIXTURES = ROOT / "tests" / "fixtures"
START = "2026-11-27T09:00:00Z"
END = "2026-11-27T10:00:00Z"


class SourceFileSizeLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)
        self.original = {
            name: getattr(server, name)
            for name in (
                "MAX_SOURCE_FILE_BYTES",
                "SOURCE_PATH",
                "PARSER_CLASS",
                "PARSER_ID",
                "PARSER_VERSION",
            )
        }
        self.clear_cache()

    def tearDown(self) -> None:
        for name, value in self.original.items():
            setattr(server, name, value)
        self.clear_cache()

    @staticmethod
    def clear_cache() -> None:
        with server._CACHE_LOCK:
            if server._CACHE_TIMER is not None:
                server._CACHE_TIMER.cancel()
            server._CACHE_TIMER = None
            server._PARSED_SOURCE_CACHE = None

    def copy_fixture(self, fixture_name: str, target_name: str) -> Path:
        path = self.directory / target_name
        shutil.copyfile(FIXTURES / fixture_name, path)
        return path

    def test_limit_rejects_whole_document_json_before_parser_runs(self) -> None:
        cases = (
            ("telegram_export.synthetic.json", "telegram.json", TelegramJSONParser),
            ("qq_export.synthetic.json", "qq.json", QQJSONParser),
        )
        for fixture, target, parser_class in cases:
            with self.subTest(parser=parser_class.parser_id):
                path = self.copy_fixture(fixture, target)
                limit = path.stat().st_size - 1
                server.MAX_SOURCE_FILE_BYTES = limit
                with patch.object(parser_class, "parse") as parse:
                    with self.assertRaises(SourceFileTooLargeError) as caught:
                        server._load_parsed_source(path, parser_class)
                parse.assert_not_called()
                self.assertIn(str(path.stat().st_size), str(caught.exception))
                self.assertIn(str(limit), str(caught.exception))

    def test_file_exactly_at_limit_is_allowed(self) -> None:
        path = self.copy_fixture("qq_export.synthetic.json", "qq-boundary.json")
        server.MAX_SOURCE_FILE_BYTES = path.stat().st_size

        entry, cache_hit, _, _ = server._load_parsed_source(path, QQJSONParser)

        self.assertFalse(cache_hit)
        self.assertTrue(entry.messages_by_chat)

    def test_qq_jsonl_and_ndjson_are_not_subject_to_whole_document_limit(self) -> None:
        for suffix in (".jsonl", ".ndjson"):
            with self.subTest(suffix=suffix):
                path = self.copy_fixture(
                    "qq_export.synthetic.jsonl", f"qq-streamed{suffix}"
                )
                server.MAX_SOURCE_FILE_BYTES = 1

                entry, cache_hit, _, _ = server._load_parsed_source(
                    path, QQJSONParser
                )

                self.assertFalse(cache_hit)
                self.assertIsNotNone(entry.offset_index_by_chat)

    def test_query_and_discovery_report_oversized_source(self) -> None:
        path = self.copy_fixture("qq_export.synthetic.json", "qq-too-large.json")
        server.SOURCE_PATH = path
        server.PARSER_CLASS = QQJSONParser
        server.PARSER_ID = QQJSONParser.parser_id
        server.PARSER_VERSION = QQJSONParser.parser_version
        server.MAX_SOURCE_FILE_BYTES = path.stat().st_size - 1

        query = server.get_messages_by_range(
            chat_id=server.CHAT_ID,
            start_time=START,
            end_time=END,
        )
        discovery = server.list_allowed_chats()

        failure = query["failure_reasons"][0]
        self.assertEqual(failure["code"], "SOURCE_FILE_TOO_LARGE")
        self.assertIn(str(server.MAX_SOURCE_FILE_BYTES), failure["message"])
        self.assertEqual(discovery["discovery"]["status"], "failed")
        self.assertTrue(
            any("CHAT_MAX_SOURCE_FILE_BYTES" in item
                for item in discovery["discovery"]["warnings"])
        )

    def test_config_uses_128_mib_default_and_rejects_invalid_values(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(server.MAX_SOURCE_FILE_BYTES_ENV, None)
            self.assertEqual(
                server._load_max_source_file_bytes(),
                128 * 1024 * 1024,
            )

        with patch.dict(
            os.environ,
            {server.MAX_SOURCE_FILE_BYTES_ENV: "4096"},
            clear=False,
        ):
            self.assertEqual(server._load_max_source_file_bytes(), 4096)

        for invalid in ("0", "-1", "not-a-number"):
            with self.subTest(value=invalid), patch.dict(
                os.environ,
                {server.MAX_SOURCE_FILE_BYTES_ENV: invalid},
                clear=False,
            ):
                with self.assertRaisesRegex(
                    RuntimeError, server.MAX_SOURCE_FILE_BYTES_ENV
                ):
                    server._load_max_source_file_bytes()

    def test_read_config_reports_the_size_limit_setting(self) -> None:
        env = {
            "CHAT_IMPORT_ROOT": str(self.directory),
            "CHAT_FILE_NAME": "source.json",
            "CHAT_SOURCE_TIMEZONE": "UTC",
            server.MAX_SOURCE_FILE_BYTES_ENV: "4096",
        }
        with patch.dict(os.environ, env, clear=True):
            config, error = server._read_config()
        self.assertIsNone(error)
        self.assertEqual(config["max_source_file_bytes"], 4096)

        env[server.MAX_SOURCE_FILE_BYTES_ENV] = "0"
        with patch.dict(os.environ, env, clear=True):
            config, error = server._read_config()
        self.assertEqual(config, {})
        self.assertIn(server.MAX_SOURCE_FILE_BYTES_ENV, error)


if __name__ == "__main__":
    unittest.main()
