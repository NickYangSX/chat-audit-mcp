from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .base import ParserError
from .qq_base import QQExportParserBase


class QQCSVParser(QQExportParserBase):
    """Parse both simple QQ CSV exports and the Agent-oriented QQ export CSV."""

    parser_id = "qq_csv"
    parser_version = "2"
    supported_extensions = (".csv",)

    def __init__(
        self,
        *,
        source_id: str,
        chat_id: str,
        source_timezone: str = "Asia/Shanghai",
        timestamp_column: str = "时间",
        sender_column: str = "发送人",
        text_column: str = "内容",
        encoding: str = "utf-8-sig",
        delimiter: str = ",",
    ) -> None:
        super().__init__(
            source_id=source_id,
            chat_id=chat_id,
            source_timezone=source_timezone,
            column_overrides={
                "timestamp": timestamp_column,
                "sender": sender_column,
                "text": text_column,
            },
        )
        self.encoding = encoding
        self.delimiter = delimiter

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        self._reset()
        output: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        try:
            stream = file_path.open(
                "r",
                encoding=self.encoding,
                newline="",
            )
        except OSError:
            raise

        try:
            with stream:
                reader = csv.DictReader(stream, delimiter=self.delimiter)
                headers = {
                    str(header).strip()
                    for header in (reader.fieldnames or [])
                    if header is not None
                }
                has_timestamp = any(
                    name in headers for name in self._column_names["timestamp"]
                )
                has_sender = any(
                    name in headers
                    for name in (*self._column_names["sender"], *self._column_names["sender_id"])
                )
                has_content = any(
                    name in headers
                    for name in (*self._column_names["text"], *self._column_names["attachments"])
                )
                if not (has_timestamp and has_sender and has_content):
                    raise ParserError("required QQ CSV columns are missing")

                for row in reader:
                    clean = {
                        # Normalize header spelling only. Preserve message text
                        # bytes-as-decoded, including intentional edge spaces.
                        str(key).strip(): (value if value is not None else "")
                        for key, value in row.items()
                        if key is not None
                    }
                    record_index = self.scan_report.records_scanned + 1
                    normalized = self._accept_record(
                        clean,
                        record_index=record_index,
                        line_number=reader.line_num,
                        seen_ids=seen_ids,
                    )
                    if normalized is not None:
                        output.append(normalized)
        except UnicodeDecodeError as exc:
            raise ParserError("CSV file encoding is invalid") from exc

        self.scan_report.eof_reached = True
        return output
