from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .base import BaseChatParser, ParserError, ScanReport


class MockCSVParser(BaseChatParser):
    parser_id = "mock_csv"
    parser_version = "1"
    supported_extensions = (".csv",)
    REQUIRED_HEADERS = {"发送时间", "发送人", "消息内容", "消息ID"}

    def _parse_timestamp(self, raw: str) -> str:
        value = raw.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.strptime(value, "%Y/%m/%d %H:%M:%S")
            except ValueError as exc:
                raise ParserError("invalid timestamp") from exc

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(self.source_timezone))
        return self.to_utc_iso(parsed)

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        self.scan_report = ScanReport()
        messages: list[dict[str, Any]] = []

        try:
            stream = file_path.open("r", encoding="utf-8-sig", newline="")
        except OSError:
            # Keep filesystem failures distinct from malformed CSV so the MCP
            # layer can return SOURCE_READ_FAILED instead of PARSE_FAILED.
            raise

        with stream:
            reader = csv.DictReader(stream)
            headers = {str(name).strip() for name in (reader.fieldnames or [])}
            if not self.REQUIRED_HEADERS.issubset(headers):
                raise ParserError("required CSV headers are missing")

            for row in reader:
                self.scan_report.records_scanned += 1
                record_index = self.scan_report.records_scanned
                clean = {
                    str(key).strip(): (value or "").strip()
                    for key, value in row.items()
                    if key is not None
                }

                try:
                    timestamp = self._parse_timestamp(clean["发送时间"])
                    sender = clean["发送人"] or None
                    text = clean["消息内容"]
                    native_id = clean["消息ID"] or None
                except (KeyError, ParserError, TypeError):
                    # Do not log or echo the raw row; it may contain chat text.
                    self.scan_report.record_parse_error(chat_id=self.chat_id)
                    continue

                self.scan_report.observe(timestamp, chat_id=self.chat_id)
                message_id = native_id or f"local:{self.source_id}:row:{record_index}"
                messages.append({
                    "message_id": message_id,
                    "chat_id": self.chat_id,
                    "timestamp": timestamp,
                    "sender": {
                        "id": None,
                        "display_name": sender,
                    },
                    "message_type": "text",
                    "text": text,
                    "thread": {
                        "thread_id": None,
                        "root_message_id": None,
                        "parent_message_id": None,
                    },
                    "state": {
                        # Unknown is null, never silently represented as false.
                        "is_edited": None,
                        "is_deleted": None,
                    },
                    "attachments": [],
                    "source": {
                        "source_id": self.source_id,
                        "record_index": record_index,
                        "id_kind": "native" if native_id else "derived",
                        "parser_id": self.parser_id,
                        "parser_version": self.parser_version,
                    },
                })

        self.scan_report.eof_reached = True
        return messages
