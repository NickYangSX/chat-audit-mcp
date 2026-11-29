from __future__ import annotations

import sys
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.parsers.base import ParserError
from chat_audit_mcp.parsers.registry import (
    AmbiguousFormatError,
    detect_parser,
)
from chat_audit_mcp.parsers.qq_csv import QQCSVParser
from chat_audit_mcp.parsers.telegram_json import TelegramJSONParser
from chat_audit_mcp.parsers.qq_json import QQJSONParser

FIXTURES = ROOT / "tests" / "fixtures"


class TelegramJSONParserTests(unittest.TestCase):
    def make_parser(self) -> TelegramJSONParser:
        return TelegramJSONParser(
            source_id="synthetic-telegram-source",
            chat_id="unused-fallback",
            source_timezone="UTC",
        )

    def test_auto_detection_and_multi_chat_normalization(self) -> None:
        path = FIXTURES / "telegram_export.synthetic.json"
        self.assertIs(detect_parser(path), TelegramJSONParser)

        parser = self.make_parser()
        messages = parser.parse(path)

        self.assertEqual(
            [item["chat_id"] for item in parser.chat_descriptors],
            [
                "telegram:private_group:101",
                "telegram:private_group:202",
                "telegram:private_group:303",
            ],
        )
        self.assertEqual(parser.chat_descriptors[0]["chat_name"], "合成测试群 Alpha")
        self.assertEqual(parser.scan_report.records_scanned, 8)
        self.assertEqual(parser.scan_report.parse_errors, 1)
        self.assertEqual(parser.scan_report.parse_error_chat_ids, ["telegram:private_group:303"])
        self.assertEqual(parser.scan_report.observed_time_ranges_by_chat["telegram:private_group:101"], {
            "first": "2026-11-27T08:00:00Z",
            "last": "2026-11-27T10:00:00Z",
        })
        alpha = [item for item in messages if item["chat_id"] == "telegram:private_group:101"]
        self.assertEqual(len(alpha), 5)
        self.assertEqual(alpha[1]["message_id"], "2")
        self.assertEqual(alpha[1]["source"]["id_kind"], "native")
        self.assertEqual(alpha[2]["text"], "Alpha 第二条")
        self.assertTrue(alpha[3]["message_id"].startswith("derived_telegram_synthetic-telegram-source_row_"))
        self.assertEqual(alpha[3]["source"]["id_kind"], "derived")
        self.assertNotIn("正文", alpha[3]["message_id"])
        self.assertTrue(parser.scan_report.eof_reached)

    def test_auto_detection_recognizes_qq_csv_headers(self) -> None:
        self.assertIs(detect_parser(FIXTURES / "qq_export.synthetic.csv"), QQCSVParser)
        self.assertIs(detect_parser(FIXTURES / "qq_export.synthetic.json"), QQJSONParser)
        self.assertIs(detect_parser(FIXTURES / "qq_export.synthetic.jsonl"), QQJSONParser)

    def test_telegram_epoch_timestamp_takes_precedence_over_naive_display_time(self) -> None:
        expected_epoch = int(datetime(2026, 11, 27, 9, 10, tzinfo=timezone.utc).timestamp())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "telegram.json"
            path.write_text(json.dumps({
                "name": "Epoch test",
                "type": "personal_chat",
                "id": 10,
                "messages": [{
                    "id": 1,
                    "date": "2026-11-27T08:10:00Z",
                    "date_unixtime": str(expected_epoch),
                    "from": "甲",
                    "text": "合成正文",
                }],
            }), encoding="utf-8")
            self.assertIs(detect_parser(path), TelegramJSONParser)
            parser = TelegramJSONParser(
                source_id="synthetic",
                chat_id="unused",
                source_timezone="UTC",
            )
            message = parser.parse(path)[0]
        self.assertEqual(message["timestamp"], "2026-11-27T09:10:00Z")

    def test_truncated_json_is_not_reported_as_eof(self) -> None:
        path = FIXTURES / "telegram_export.truncated.synthetic.json"
        self.assertIs(detect_parser(path), TelegramJSONParser)
        parser = self.make_parser()
        with self.assertRaisesRegex(ParserError, "malformed or truncated"):
            parser.parse(path)
        self.assertFalse(parser.scan_report.eof_reached)

    def test_ambiguous_json_requires_explicit_parser_selection(self) -> None:
        with self.assertRaises(AmbiguousFormatError):
            detect_parser(FIXTURES / "ambiguous_export.synthetic.json")


if __name__ == "__main__":
    unittest.main()

