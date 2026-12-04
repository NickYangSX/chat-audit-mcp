from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.parsers.qq_csv import QQCSVParser
from chat_audit_mcp.parsers.qq_json import QQJSONParser
from chat_audit_mcp.parsers.telegram_json import TelegramJSONParser

FIXTURES = ROOT / "tests" / "fixtures"


class QQParserTests(unittest.TestCase):
    def test_empty_thread_ids_are_normalized_to_none(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty-thread-fields.json"
            path.write_text(json.dumps({
                "timestamp": "2026-11-27T09:00:00Z",
                "sender": "synthetic sender",
                "text": "synthetic message",
                "thread_id": "",
                "root_message_id": "",
                "parent_message_id": "",
            }), encoding="utf-8")
            parser = QQJSONParser(
                source_id="synthetic-source",
                chat_id="synthetic-chat",
                source_timezone="UTC",
            )
            message = parser.parse(path)[0]

        self.assertEqual(message["thread"], {
            "thread_id": None,
            "root_message_id": None,
            "parent_message_id": None,
        })

    def test_telegram_parser_is_in_package_exports(self) -> None:
        from chat_audit_mcp import parsers

        self.assertIn("TelegramJSONParser", parsers.__all__)
        self.assertIs(parsers.TelegramJSONParser, TelegramJSONParser)

    def test_real_exporter_csv_layout_normalizes_and_reports_bad_duplicate_rows(self) -> None:
        parser = QQCSVParser(
            source_id="synthetic-source",
            chat_id="synthetic-chat",
            source_timezone="UTC",
        )
        messages = parser.parse(FIXTURES / "qq_export.synthetic.csv")

        self.assertEqual(parser.scan_report.records_scanned, 7)
        self.assertEqual(parser.scan_report.parse_errors, 1)
        self.assertEqual(parser.scan_report.records_skipped, 1)
        self.assertTrue(parser.scan_report.eof_reached)
        self.assertEqual(messages[0]["timestamp"], "2026-11-27T08:00:00Z")
        self.assertEqual(messages[1]["message_id"], "msg-002")
        self.assertEqual(messages[1]["source"]["id_kind"], "native")
        duplicate = messages[3]
        self.assertTrue(duplicate["message_id"].startswith("derived_qq_synthetic-source_row_"))
        self.assertEqual(duplicate["source"]["id_kind"], "derived")
        self.assertNotIn("重复 ID 的合成行", duplicate["message_id"])
        self.assertIsNone(duplicate["state"]["is_edited"])
        self.assertIsNone(duplicate["state"]["is_deleted"])
        self.assertIsNone(duplicate["thread"]["thread_id"])
        self.assertTrue(any("timestamp could not be parsed" in item for item in parser.scan_report.warnings))
        self.assertTrue(any("duplicate native message ID" in item for item in parser.scan_report.warnings))
        duplicate_warning = next(
            item for item in parser.scan_report.warning_details
            if "duplicate native message ID" in item["reason"]
        )
        self.assertEqual(duplicate_warning["record_index"], 4)
        self.assertEqual(duplicate_warning["physical_line"], 5)
        self.assertEqual(duplicate_warning["message_id"], duplicate["message_id"])
        duplicate_warning_text = next(
            item for item in parser.scan_report.warnings
            if "duplicate native message ID" in item
        )
        self.assertIn("record_index=4", duplicate_warning_text)
        self.assertIn("physical_line=5", duplicate_warning_text)

    def test_json_export_envelope_and_attachment_path_redaction(self) -> None:
        parser = QQJSONParser(
            source_id="synthetic-source",
            chat_id="synthetic-chat",
            source_timezone="UTC",
        )
        messages = parser.parse(FIXTURES / "qq_export.synthetic.json")

        self.assertEqual(len(messages), 7)
        self.assertEqual(messages[1]["timestamp"], "2026-11-27T09:05:00Z")
        self.assertEqual(messages[1]["message_id"], "json-002")
        self.assertEqual(messages[1]["source"]["id_kind"], "native")
        attachment = messages[2]["attachments"][0]
        self.assertEqual(attachment, {"file_name": "synthetic.txt", "size": 12})
        self.assertNotIn("file_path", attachment)
        self.assertTrue(parser.scan_report.eof_reached)
        self.assertEqual(parser.scan_report.parse_errors, 0)

    def test_jsonl_bad_line_is_skipped_and_later_rows_are_read(self) -> None:
        parser = QQJSONParser(
            source_id="synthetic-source",
            chat_id="synthetic-chat",
            source_timezone="UTC",
        )
        messages = parser.parse(FIXTURES / "qq_export.synthetic.jsonl")

        self.assertEqual([item["message_id"] for item in messages], ["line-001", "line-002", "line-003"])
        self.assertEqual(parser.scan_report.records_scanned, 4)
        self.assertEqual(parser.scan_report.records_skipped, 1)
        self.assertEqual(parser.scan_report.parse_errors, 1)
        self.assertTrue(parser.scan_report.eof_reached)
        self.assertTrue(any("malformed JSONL record" in item for item in parser.scan_report.warnings))

    def test_missing_id_uses_source_and_record_ordinal_not_message_body(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "one.json"
            path.write_text(
                json.dumps({
                    "timestamp": "2026-11-27T09:00:00+08:00",
                    "sender": "合成发言人",
                    "text": "这是合成正文，不能进入 ID",
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            parser = QQJSONParser(
                source_id="source-A",
                chat_id="synthetic-chat",
                source_timezone="UTC",
            )
            message = parser.parse(path)[0]

        self.assertEqual(message["timestamp"], "2026-11-27T01:00:00Z")
        self.assertEqual(message["message_id"], "derived_qq_source-A_row_1")
        self.assertEqual(message["source"]["id_kind"], "derived")
        self.assertNotIn("正文", message["message_id"])

    def test_csv_preserves_message_text_whitespace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spaces.csv"
            path.write_text(
                'timestamp,sender,text,msg_id\n'
                '2026-11-27T09:00:00Z,合成发言人,"  原样正文  ",space-id\n',
                encoding="utf-8",
            )
            parser = QQCSVParser(
                source_id="source-A",
                chat_id="synthetic-chat",
                source_timezone="UTC",
            )
            message = parser.parse(path)[0]

        self.assertEqual(message["text"], "  原样正文  ")


if __name__ == "__main__":
    unittest.main()
