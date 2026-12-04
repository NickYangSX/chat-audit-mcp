from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.parsers import (
    MockCSVParser,
    QQCSVParser,
    QQJSONParser,
    TelegramJSONParser,
    validate_normalized_message,
    validate_parser_declaration,
    validate_parser_run,
)
from chat_audit_mcp.parsers.base import MAX_TRACKED_PARSE_ERRORS
from chat_audit_mcp.parsers.base import BaseChatParser
from chat_audit_mcp.parsers.registry import PARSER_REGISTRY, _build_parser_registry

FIXTURES = ROOT / "tests" / "fixtures"


class ParserConformanceTests(unittest.TestCase):
    def make_parser(self, parser_class):
        return parser_class(
            source_id="synthetic-conformance-source",
            chat_id="synthetic-conformance-chat",
            source_timezone="UTC",
        )

    def test_all_bundled_parsers_emit_the_shared_message_contract(self) -> None:
        cases = (
            (QQCSVParser, FIXTURES / "qq_export.synthetic.csv"),
            (QQJSONParser, FIXTURES / "qq_export.synthetic.json"),
            (QQJSONParser, FIXTURES / "qq_export.synthetic.jsonl"),
            (TelegramJSONParser, FIXTURES / "telegram_export.synthetic.json"),
        )
        for parser_class, fixture in cases:
            with self.subTest(parser=parser_class.parser_id, fixture=fixture.name):
                parser = self.make_parser(parser_class)
                messages = parser.parse(fixture)
                self.assertEqual(validate_parser_run(parser, messages), [])

    def test_mock_csv_adapter_conforms_to_the_shared_message_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "mock.csv"
            fixture.write_text(
                "发送时间,发送人,消息内容,消息ID\n"
                "2026-11-27T09:00:00Z,合成发言人,合成正文,mock-1\n",
                encoding="utf-8",
            )
            parser = self.make_parser(MockCSVParser)
            messages = parser.parse(fixture)

        self.assertEqual(validate_parser_run(parser, messages), [])

    def test_registry_parsers_declare_file_and_optional_capabilities(self) -> None:
        parser_ids = [parser_class.parser_id for parser_class in PARSER_REGISTRY.values()]
        self.assertEqual(len(parser_ids), len(set(parser_ids)))
        for parser_class in PARSER_REGISTRY.values():
            self.assertEqual(validate_parser_declaration(parser_class), [])
            parser = self.make_parser(parser_class)
            for suffix in parser_class.supported_extensions:
                with self.subTest(parser=parser_class.parser_id, suffix=suffix):
                    capabilities = parser.capabilities_for(Path(f"export{suffix}"))
                    self.assertTrue(capabilities.supported)
                    self.assertEqual(
                        capabilities.supports_multiple_chats,
                        parser_class.supports_multiple_chats,
                    )
                    self.assertEqual(
                        capabilities.streams_records,
                        suffix in parser_class.streaming_extensions,
                    )
                    self.assertEqual(
                        capabilities.supports_byte_offset_index,
                        suffix in parser_class.byte_offset_index_extensions,
                    )
            self.assertFalse(parser.capabilities_for(Path("export.unsupported")).supported)

    def test_declaration_validator_rejects_inconsistent_index_capabilities(self) -> None:
        class InvalidIndexedParser(QQJSONParser):
            parser_id = "invalid_indexed_parser_test"
            byte_offset_index_extensions = (".csv",)

        issues = validate_parser_declaration(InvalidIndexedParser)
        self.assertIn(
            "byte_offset_index_extensions must be a subset of streaming_extensions",
            issues,
        )

    def test_registry_builder_fails_fast_for_missing_index_methods(self) -> None:
        class MissingIndexMethods(QQJSONParser):
            parser_id = "missing_index_methods_test"
            iter_indexed_messages = BaseChatParser.iter_indexed_messages
            parse_indexed_message = BaseChatParser.parse_indexed_message

        with self.assertRaisesRegex(RuntimeError, "must implement iter_indexed_messages"):
            _build_parser_registry((MissingIndexMethods,))

    def test_jsonl_stream_and_offset_reads_match_materialized_parse(self) -> None:
        import json

        rows = [
            {"timestamp": "2026-11-27T09:00:00Z", "sender": "甲", "msg_id": "dup", "text": "合成消息一"},
            {"timestamp": "2026-11-27T09:15:00Z", "sender": "乙", "msg_id": "dup", "text": "合成消息二"},
            {"timestamp": "2026-11-27T09:30:00Z", "sender": "丙", "text": "合成消息三"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.jsonl"
            path.write_text(
                json.dumps(rows[0], ensure_ascii=False) + "\n\n"
                + "\n".join(json.dumps(row, ensure_ascii=False) for row in rows[1:])
                + "\n",
                encoding="utf-8",
            )
            expected_parser = self.make_parser(QQJSONParser)
            expected = expected_parser.parse(path)

            streaming_parser = self.make_parser(QQJSONParser)
            streamed = list(streaming_parser.iter_messages(path))
            indexed_parser = self.make_parser(QQJSONParser)
            indexed = list(indexed_parser.iter_indexed_messages(path))
            reread_parser = self.make_parser(QQJSONParser)
            reread = [
                reread_parser.parse_indexed_message(path, item.index)
                for item in indexed
            ]
            batch_reread_parser = self.make_parser(QQJSONParser)
            batch_reread = batch_reread_parser.parse_indexed_messages(
                path, [item.index for item in indexed]
            )

        self.assertEqual(streamed, expected)
        self.assertEqual([item.message for item in indexed], expected)
        self.assertEqual(reread, expected)
        self.assertEqual(batch_reread, expected)
        self.assertTrue(indexed_parser.scan_report.eof_reached)
        self.assertEqual(indexed_parser.scan_report.records_scanned, 3)
        capabilities = self.make_parser(QQJSONParser).capabilities_for(path)
        self.assertTrue(capabilities.streams_records)
        self.assertTrue(capabilities.supports_byte_offset_index)

    def test_jsonl_error_metadata_is_bounded_and_completeness_stays_conservative(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "many-bad-rows.jsonl"
            path.write_text("{bad json}\n" * (MAX_TRACKED_PARSE_ERRORS + 3), encoding="utf-8")
            parser = self.make_parser(QQJSONParser)
            with self.assertLogs("chat_audit_mcp.parsers.qq_base", level="WARNING"):
                messages = list(parser.iter_messages(path))

        self.assertEqual(messages, [])
        self.assertEqual(parser.scan_report.parse_errors, MAX_TRACKED_PARSE_ERRORS + 3)
        self.assertEqual(
            len(parser.scan_report.parse_error_timestamps),
            MAX_TRACKED_PARSE_ERRORS,
        )
        self.assertTrue(parser.scan_report.parse_error_details_truncated)
        self.assertTrue(parser.scan_report.eof_reached)

    def test_truncated_jsonl_tail_is_reported_as_a_bad_record(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "truncated-tail.jsonl"
            path.write_text(
                '{"timestamp":"2026-11-27T09:00:00Z","sender":"甲","text":"合成正文"}\n'
                '{"timestamp":"2026-11-27T09:01:',
                encoding="utf-8",
            )
            parser = self.make_parser(QQJSONParser)
            messages = list(parser.iter_indexed_messages(path))

        self.assertEqual(len(messages), 1)
        self.assertTrue(parser.scan_report.eof_reached)
        self.assertEqual(parser.scan_report.records_scanned, 2)
        self.assertEqual(parser.scan_report.parse_errors, 1)
        self.assertTrue(parser.scan_report.warnings)

    def test_contract_validator_rejects_blank_optional_thread_ids(self) -> None:
        parser = self.make_parser(QQJSONParser)
        message = parser.parse(FIXTURES / "qq_export.synthetic.json")[0]
        message["thread"]["root_message_id"] = ""

        self.assertIn(
            "thread.root_message_id must be a non-empty string or null",
            validate_normalized_message(message),
        )


if __name__ == "__main__":
    unittest.main()
