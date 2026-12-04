from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("CHAT_SOURCE_TIMEZONE", "UTC")

from chat_audit_mcp import server
from chat_audit_mcp.parsers.qq_csv import QQCSVParser
from chat_audit_mcp.parsers.qq_json import QQJSONParser

FIXTURES = ROOT / "tests" / "fixtures"
START = "2026-11-27T09:00:00Z"
END = "2026-11-27T10:00:00Z"
FULL_COVERAGE = {
    "start_time": "2026-11-27T08:00:00Z",
    "end_time": "2026-11-27T11:00:00Z",
}


class CountingQQJSONParser(QQJSONParser):
    parser_id = "qq_json_counting_test"
    parser_version = "1"
    parse_calls = 0

    def parse(self, file_path: Path) -> list[dict]:
        type(self).parse_calls += 1
        return super().parse(file_path)


class CountingIndexedQQJSONParser(QQJSONParser):
    parser_id = "qq_json_indexed_counting_test"
    parser_version = "1"
    parse_calls = 0
    indexed_scan_rows = 0
    indexed_page_reads = 0
    indexed_batch_reads = 0

    def parse(self, file_path: Path) -> list[dict]:
        type(self).parse_calls += 1
        raise AssertionError("the byte-offset path must not materialize the full file")

    def iter_indexed_messages(self, file_path: Path):
        for item in super().iter_indexed_messages(file_path):
            type(self).indexed_scan_rows += 1
            yield item

    def parse_indexed_message(self, file_path: Path, index):
        type(self).indexed_page_reads += 1
        return super().parse_indexed_message(file_path, index)

    def parse_indexed_messages(self, file_path: Path, indexes):
        type(self).indexed_batch_reads += 1
        type(self).indexed_page_reads += len(indexes)
        return super().parse_indexed_messages(file_path, indexes)


class LocalQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "synthetic.json"
        self.path.write_bytes((FIXTURES / "qq_export.synthetic.json").read_bytes())
        self.original = {
            name: getattr(server, name)
            for name in (
                "SOURCE_PATH", "SOURCE_COVERAGE_RANGE", "SOURCE_ID", "CHAT_ID",
                "PLATFORM", "PARSER_CLASS", "PARSER_ID", "PARSER_VERSION",
                "SOURCE_TIMEZONE",
            )
        }
        server.SOURCE_PATH = self.path
        server.SOURCE_COVERAGE_RANGE = dict(FULL_COVERAGE)
        server.SOURCE_ID = "synthetic-source"
        server.CHAT_ID = "synthetic-chat"
        server.PLATFORM = "synthetic"
        server.PARSER_CLASS = QQJSONParser
        server.PARSER_ID = QQJSONParser.parser_id
        server.PARSER_VERSION = QQJSONParser.parser_version
        server.SOURCE_TIMEZONE = "UTC"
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
        CountingQQJSONParser.parse_calls = 0
        CountingQQJSONParser.parser_version = "1"
        CountingIndexedQQJSONParser.parse_calls = 0
        CountingIndexedQQJSONParser.indexed_scan_rows = 0
        CountingIndexedQQJSONParser.indexed_page_reads = 0
        CountingIndexedQQJSONParser.indexed_batch_reads = 0

    def query(self, **kwargs):
        return server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time=START,
            end_time=END,
            **kwargs,
        )

    def test_continuation_pages_bind_and_complete_the_same_query(self) -> None:
        first = self.query(page_size=2, max_messages=10)
        first_integrity = first["integrity"]
        self.assertEqual(first_integrity["fetch_status"], "partial")
        self.assertFalse(first_integrity["complete_for_requested_scope"])
        self.assertEqual(first_integrity["completeness_basis"], "result_page_not_exhausted")
        self.assertTrue(first_integrity["can_continue"])
        self.assertEqual(len(first["messages"]), 2)

        second = self.query(
            page_size=2,
            max_messages=10,
            query_id=first["query_id"],
            continuation_token=first_integrity["next_page_token"],
        )
        self.assertEqual([m["message_id"] for m in second["messages"]], ["json-004", "json-005"])
        self.assertEqual(second["query_id"], first["query_id"])
        self.assertEqual(second["integrity"]["fetch_status"], "complete")
        self.assertTrue(second["integrity"]["complete_for_requested_scope"])
        self.assertFalse(second["integrity"]["has_more"])
        self.assertTrue(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertNotIn("json-006", [m["message_id"] for m in first["messages"] + second["messages"]])

    def test_different_time_windows_reuse_one_parsed_source_snapshot(self) -> None:
        server.PARSER_CLASS = CountingQQJSONParser
        first = server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time="2026-11-27T09:00:00Z",
            end_time="2026-11-27T09:30:00Z",
        )
        second = server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time="2026-11-27T09:30:00Z",
            end_time="2026-11-27T10:00:00Z",
        )

        self.assertEqual(
            [item["message_id"] for item in first["messages"]],
            ["json-002", "json-003"],
        )
        self.assertEqual(
            [item["message_id"] for item in second["messages"]],
            ["json-004", "json-005"],
        )
        self.assertFalse(first["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertTrue(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(second["integrity"]["source_scan"]["records_scanned_this_call"], 0)
        self.assertEqual(CountingQQJSONParser.parse_calls, 1)

    def test_source_hash_change_invalidates_the_parsed_snapshot(self) -> None:
        import json

        server.PARSER_CLASS = CountingQQJSONParser
        first = self.query()
        document = json.loads(self.path.read_text(encoding="utf-8"))
        document["messages"][1]["text"] = "文件变更后的合成消息"
        self.path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

        second = self.query()

        self.assertFalse(first["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertFalse(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(second["messages"][0]["text"], "文件变更后的合成消息")
        self.assertEqual(CountingQQJSONParser.parse_calls, 2)

    def test_parser_version_change_invalidates_the_parsed_snapshot(self) -> None:
        server.PARSER_CLASS = CountingQQJSONParser
        self.query()
        CountingQQJSONParser.parser_version = "2"

        second = self.query()

        self.assertFalse(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(CountingQQJSONParser.parse_calls, 2)

    def test_returned_page_mutation_cannot_modify_the_cached_source(self) -> None:
        server.PARSER_CLASS = CountingQQJSONParser
        first = self.query()
        first["messages"][0]["text"] = "已由调用方修改"

        second = self.query()

        self.assertEqual(second["messages"][0]["text"], "合成消息甲")
        self.assertTrue(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(CountingQQJSONParser.parse_calls, 1)

    def test_returned_coverage_metadata_cannot_mutate_cached_scan_report(self) -> None:
        first = self.query()
        first["integrity"]["source_scan"]["observed_message_time_range"]["first"] = (
            "2026-11-27T09:59:00Z"
        )

        second = self.query()

        observed = second["integrity"]["source_scan"]["observed_message_time_range"]
        self.assertEqual(observed["first"], "2026-11-27T08:00:00Z")
        self.assertTrue(second["integrity"]["complete_for_requested_scope"])

    def test_jsonl_queries_build_metadata_index_and_only_reread_requested_pages(self) -> None:
        import json

        jsonl_path = Path(self.temp_dir.name) / "indexed.jsonl"
        rows = [
            {"timestamp": "2026-11-27T08:00:00Z", "sender": "甲", "msg_id": "before", "text": "范围前合成"},
            {"timestamp": "2026-11-27T09:05:00Z", "sender": "甲", "msg_id": "duplicate", "text": "第一条合成"},
            {"timestamp": "2026-11-27T09:25:00Z", "sender": "乙", "msg_id": "duplicate", "text": "重复 ID 合成"},
            {"timestamp": "2026-11-27T09:45:00Z", "sender": "丙", "msg_id": "last", "text": "最后一条合成"},
            {"timestamp": "2026-11-27T10:00:00Z", "sender": "甲", "msg_id": "at-end", "text": "终点合成"},
        ]
        jsonl_path.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
            encoding="utf-8",
        )
        server.SOURCE_PATH = jsonl_path
        server.PARSER_CLASS = CountingIndexedQQJSONParser
        server.PARSER_ID = CountingIndexedQQJSONParser.parser_id
        server.PARSER_VERSION = CountingIndexedQQJSONParser.parser_version
        server.SOURCE_COVERAGE_RANGE = dict(FULL_COVERAGE)

        first = self.query(page_size=1, max_messages=10)
        first_scan = first["integrity"]["source_scan"]
        self.assertEqual(first["messages"][0]["message_id"], "duplicate")
        self.assertFalse(first_scan["parsed_cache_hit"])
        self.assertEqual(first_scan["cache_mode"], "byte_offset_index")
        self.assertEqual(first_scan["records_scanned_this_call"], 5)
        self.assertEqual(first_scan["indexed_records_read_this_call"], 1)
        self.assertEqual(CountingIndexedQQJSONParser.parse_calls, 0)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_scan_rows, 5)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_page_reads, 1)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_batch_reads, 1)
        self.assertEqual(server._PARSED_SOURCE_CACHE.messages_by_chat, {})
        offset_index_by_chat = server._PARSED_SOURCE_CACHE.offset_index_by_chat
        self.assertIsNotNone(offset_index_by_chat)
        records = next(iter(offset_index_by_chat.values())).records
        self.assertGreaterEqual(len(records), 1)
        self.assertNotIn("text", vars(records[0]))

        second = self.query(
            page_size=1,
            max_messages=10,
            query_id=first["query_id"],
            continuation_token=first["integrity"]["next_page_token"],
        )
        self.assertEqual(second["messages"][0]["source"]["id_kind"], "derived")
        self.assertTrue(second["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(second["integrity"]["source_scan"]["records_scanned_this_call"], 0)
        self.assertEqual(second["integrity"]["source_scan"]["indexed_records_read_this_call"], 1)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_batch_reads, 2)

        third = self.query(
            page_size=1,
            max_messages=10,
            query_id=first["query_id"],
            continuation_token=second["integrity"]["next_page_token"],
        )
        self.assertEqual(third["messages"][0]["message_id"], "last")
        self.assertEqual(third["integrity"]["fetch_status"], "complete")
        self.assertTrue(third["integrity"]["complete_for_requested_scope"])
        self.assertEqual(CountingIndexedQQJSONParser.indexed_page_reads, 3)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_batch_reads, 3)

        other_window = server.get_messages_by_range(
            chat_id="synthetic-chat",
            start_time="2026-11-27T08:00:00Z",
            end_time="2026-11-27T09:00:00Z",
        )
        self.assertEqual(
            [item["message_id"] for item in other_window["messages"]],
            ["before"],
        )
        self.assertTrue(other_window["integrity"]["source_scan"]["parsed_cache_hit"])
        self.assertEqual(CountingIndexedQQJSONParser.indexed_scan_rows, 5)
        self.assertEqual(CountingIndexedQQJSONParser.indexed_page_reads, 4)

    def test_max_messages_cap_marks_result_truncated_and_blocks_continuation(self) -> None:
        first = self.query(page_size=2, max_messages=3)
        second = self.query(
            page_size=2,
            max_messages=3,
            query_id=first["query_id"],
            continuation_token=first["integrity"]["next_page_token"],
        )

        integrity = second["integrity"]
        self.assertEqual(integrity["fetch_status"], "partial")
        self.assertTrue(integrity["is_truncated"])
        self.assertFalse(integrity["complete_for_requested_scope"])
        self.assertEqual(integrity["completeness_basis"], "stopped_at_message_limit")
        self.assertTrue(integrity["has_more"])
        self.assertFalse(integrity["can_continue"])
        self.assertIsNone(integrity["next_page_token"])

    def test_eof_does_not_prove_requested_time_coverage(self) -> None:
        server.SOURCE_COVERAGE_RANGE = {
            "start_time": "2026-11-27T08:00:00Z",
            "end_time": "2026-11-27T09:30:00Z",
        }
        result = self.query(page_size=50, max_messages=50)
        integrity = result["integrity"]

        self.assertTrue(integrity["source_scan"]["eof_reached"])
        self.assertTrue(integrity["source_scan"]["observed_bounds_cover_request"])
        self.assertFalse(integrity["source_scan"]["declared_range_covers_request"])
        self.assertFalse(integrity["source_scan"]["time_coverage_proven"])
        self.assertEqual(integrity["fetch_status"], "partial")
        self.assertFalse(integrity["complete_for_requested_scope"])
        self.assertEqual(integrity["completeness_basis"], "file_time_coverage_partial")

    def test_file_ending_before_requested_end_is_unobservable_despite_eof(self) -> None:
        import json

        document = json.loads((FIXTURES / "qq_export.synthetic.json").read_text(encoding="utf-8"))
        document["messages"] = [
            row for row in document["messages"]
            if row["timestamp"] <= 1795771800
        ]
        self.path.write_text(json.dumps(document), encoding="utf-8")
        server.SOURCE_COVERAGE_RANGE = dict(FULL_COVERAGE)

        result = self.query(page_size=50, max_messages=50)
        integrity = result["integrity"]

        self.assertTrue(integrity["source_scan"]["eof_reached"])
        self.assertTrue(integrity["source_scan"]["declared_range_covers_request"])
        self.assertFalse(integrity["source_scan"]["observed_bounds_cover_request"])
        self.assertFalse(integrity["complete_for_requested_scope"])
        self.assertEqual(integrity["completeness_basis"], "file_time_coverage_partial")

    def test_bad_rows_surface_as_record_errors_even_at_eof(self) -> None:
        csv_path = Path(self.temp_dir.name) / "synthetic.csv"
        csv_path.write_bytes((FIXTURES / "qq_export.synthetic.csv").read_bytes())
        server.SOURCE_PATH = csv_path
        server.PARSER_CLASS = QQCSVParser
        server.PARSER_ID = QQCSVParser.parser_id
        server.PARSER_VERSION = QQCSVParser.parser_version

        result = self.query(page_size=50, max_messages=50)
        integrity = result["integrity"]

        self.assertTrue(integrity["source_scan"]["eof_reached"])
        self.assertEqual(integrity["source_scan"]["parse_errors"], 1)
        self.assertEqual(integrity["source_scan"]["in_scope_parse_errors"], 0)
        self.assertEqual(integrity["source_scan"]["out_of_scope_parse_errors"], 0)
        self.assertEqual(integrity["source_scan"]["scope_unknown_parse_errors"], 1)
        self.assertEqual(integrity["completeness_category"], "record_errors")
        self.assertFalse(integrity["complete_for_requested_scope"])
        self.assertTrue(any("timestamp could not be parsed" in warning for warning in integrity["warnings"]))

    def test_parse_error_with_timestamp_outside_scope_does_not_block_query(self) -> None:
        import json

        self.path.write_text(json.dumps({"messages": [
            {"timestamp": "2026-11-27T07:00:00Z", "sender": "合成", "text": "范围外有效消息"},
            {"timestamp": "2026-11-27T07:30:00Z", "sender": "合成", "text": ""},
            {"timestamp": "2026-11-27T08:00:00Z", "sender": "合成", "text": "左边界覆盖消息"},
            {"timestamp": "2026-11-27T09:15:00Z", "sender": "合成", "text": "窗口内消息"},
            {"timestamp": "2026-11-27T11:00:00Z", "sender": "合成", "text": "右侧覆盖消息"},
        ]}, ensure_ascii=False), encoding="utf-8")

        result = self.query(page_size=50, max_messages=50)
        integrity = result["integrity"]
        source_scan = integrity["source_scan"]

        self.assertEqual(source_scan["parse_errors"], 1)
        self.assertEqual(source_scan["in_scope_parse_errors"], 0)
        self.assertEqual(source_scan["out_of_scope_parse_errors"], 1)
        self.assertEqual(source_scan["scope_unknown_parse_errors"], 0)
        self.assertEqual(integrity["fetch_status"], "complete")
        self.assertTrue(integrity["complete_for_requested_scope"])

    def test_parse_error_with_timestamp_inside_scope_blocks_completeness(self) -> None:
        import json

        self.path.write_text(json.dumps({"messages": [
            {"timestamp": "2026-11-27T08:00:00Z", "sender": "合成", "text": "左边界覆盖消息"},
            {"timestamp": "2026-11-27T09:30:00Z", "sender": "合成", "text": ""},
            {"timestamp": "2026-11-27T11:00:00Z", "sender": "合成", "text": "右侧覆盖消息"},
        ]}, ensure_ascii=False), encoding="utf-8")

        result = self.query(page_size=50, max_messages=50)
        integrity = result["integrity"]
        source_scan = integrity["source_scan"]

        self.assertEqual(source_scan["in_scope_parse_errors"], 1)
        self.assertEqual(source_scan["out_of_scope_parse_errors"], 0)
        self.assertEqual(source_scan["scope_unknown_parse_errors"], 0)
        self.assertEqual(integrity["completeness_category"], "record_errors")
        self.assertFalse(integrity["complete_for_requested_scope"])

    def test_auto_telegram_file_discovers_chats_and_paginates_with_chat_scoped_coverage(self) -> None:
        server.SOURCE_PATH = FIXTURES / "telegram_export.synthetic.json"
        server.CHAT_ID = "configured-fallback"
        server.PLATFORM = "unknown"
        # Telegram's naive Desktop export date values are UTC. This source
        # timezone is intentionally non-UTC to ensure QQ's setting does not
        # shift Telegram messages.
        server.SOURCE_TIMEZONE = "Asia/Shanghai"
        server.PARSER_CLASS = None
        server.SOURCE_COVERAGE_RANGE = {
            "start_time": "2026-11-27T08:00:00Z",
            "end_time": "2026-11-27T11:00:00Z",
        }
        self.clear_cache()

        discovery = server.list_allowed_chats()
        self.assertEqual(discovery["discovery"]["status"], "partial")
        self.assertEqual(discovery["discovery"]["parser_id"], "telegram_json")
        self.assertEqual(
            [item["chat_id"] for item in discovery["items"]],
            [
                "telegram:private_group:101",
                "telegram:private_group:202",
                "telegram:private_group:303",
            ],
        )
        self.assertEqual(discovery["items"][0]["chat_name"], "合成测试群 Alpha")

        first = server.get_messages_by_range(
            chat_id="telegram:private_group:101",
            start_time=START,
            end_time=END,
            page_size=2,
            max_messages=10,
        )
        self.assertEqual([item["message_id"] for item in first["messages"]], ["2", "3"])
        self.assertEqual(first["boundary"]["platform"], "telegram")
        self.assertEqual(first["integrity"]["fetch_status"], "partial")
        self.assertTrue(first["integrity"]["can_continue"])

        second = server.get_messages_by_range(
            chat_id="telegram:private_group:101",
            start_time=START,
            end_time=END,
            page_size=2,
            max_messages=10,
            query_id=first["query_id"],
            continuation_token=first["integrity"]["next_page_token"],
        )
        self.assertEqual(len(second["messages"]), 1)
        self.assertEqual(second["messages"][0]["source"]["id_kind"], "derived")
        self.assertEqual(second["integrity"]["fetch_status"], "complete")
        self.assertTrue(second["integrity"]["complete_for_requested_scope"])
        self.assertEqual(second["integrity"]["source_scan"]["out_of_scope_parse_errors"], 1)
        self.assertNotIn("半开区间终点", str(first["messages"] + second["messages"]))

        beta = server.get_messages_by_range(
            chat_id="telegram:private_group:202",
            start_time=START,
            end_time=END,
            page_size=10,
            max_messages=10,
        )
        self.assertEqual(beta["integrity"]["completeness_basis"], "file_time_coverage_partial")
        self.assertFalse(beta["integrity"]["complete_for_requested_scope"])

        denied = server.get_messages_by_range(
            chat_id="telegram:private_group:999",
            start_time=START,
            end_time=END,
        )
        self.assertEqual(denied["failure_reasons"][0]["code"], "CHAT_NOT_ALLOWED")

    def test_auto_detection_returns_structured_errors_for_ambiguous_and_truncated_files(self) -> None:
        server.PARSER_CLASS = None
        server.SOURCE_COVERAGE_RANGE = None
        server.SOURCE_PATH = FIXTURES / "ambiguous_export.synthetic.json"
        ambiguous = server.get_messages_by_range(
            chat_id="synthetic-chat", start_time=START, end_time=END,
        )
        self.assertEqual(ambiguous["failure_reasons"][0]["code"], "FORMAT_AMBIGUOUS")
        self.assertIn("Set CHAT_PARSER explicitly", ambiguous["failure_reasons"][0]["message"])
        discovery = server.list_allowed_chats()
        self.assertEqual(discovery["discovery"]["status"], "failed")
        self.assertEqual(discovery["items"], [])
        self.assertTrue(any("matches both QQ and Telegram" in item for item in discovery["discovery"]["warnings"]))

        server.SOURCE_PATH = FIXTURES / "telegram_export.truncated.synthetic.json"
        truncated = server.get_messages_by_range(
            chat_id="telegram:private_group:301", start_time=START, end_time=END,
        )
        self.assertEqual(truncated["failure_reasons"][0]["code"], "PARSE_FAILED")

        with tempfile.TemporaryDirectory() as directory:
            unsupported_path = Path(directory) / "export.bin"
            unsupported_path.write_bytes(b"synthetic")
            server.SOURCE_PATH = unsupported_path
            unsupported = server.get_messages_by_range(
                chat_id="synthetic-chat", start_time=START, end_time=END,
            )
        self.assertEqual(unsupported["failure_reasons"][0]["code"], "FORMAT_UNSUPPORTED")

    def test_invalid_cursor_is_rejected_before_auto_detection_reads_file(self) -> None:
        server.PARSER_CLASS = None
        with patch.object(server, "_resolve_parser", side_effect=AssertionError("file sniff must not run")):
            result = server.get_messages_by_range(
                chat_id="synthetic-chat",
                start_time=START,
                end_time=END,
                query_id="q_invalid_cursor",
                continuation_token="not-a-valid-cursor",
            )
        self.assertEqual(result["failure_reasons"][0]["code"], "INVALID_CONTINUATION_TOKEN")

    def test_limit_failure_receipt_keeps_result_limit_classification(self) -> None:
        result = server._failure(
            code="MAX_MESSAGES_REACHED",
            message="Synthetic limit reached.",
            status="partial",
            chat_id="synthetic-chat",
            start_time=START,
            end_time=END,
            query_id="q_synthetic_limit",
            completeness_basis="stopped_at_message_limit",
        )

        integrity = result["integrity"]
        self.assertEqual(integrity["fetch_status"], "partial")
        self.assertEqual(integrity["completeness_category"], "result_limit_reached")
        self.assertEqual(integrity["completeness_basis"], "stopped_at_message_limit")
        self.assertTrue(integrity["is_truncated"])
        self.assertFalse(integrity["complete_for_requested_scope"])


if __name__ == "__main__":
    unittest.main()
