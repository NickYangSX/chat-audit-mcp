from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import ParserError
from .qq_base import QQExportParserBase


class QQJSONParser(QQExportParserBase):
    """Parse user-exported QQ JSON arrays/objects and JSONL, without decryption."""

    parser_id = "qq_json"
    parser_version = "1"

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        self._reset()
        output: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        try:
            with file_path.open("r", encoding="utf-8-sig") as stream:
                if file_path.suffix.lower() in {".jsonl", ".ndjson"}:
                    for line_number, line in enumerate(stream, start=1):
                        if not line.strip():
                            continue
                        record_index = self.scan_report.records_scanned + 1
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            self.scan_report.records_scanned += 1
                            self.scan_report.record_parse_error(chat_id=self.chat_id)
                            self._warn(
                                line_number,
                                "malformed JSONL record",
                                record_index=record_index,
                            )
                            continue
                        normalized = self._accept_record(
                            record,
                            record_index=record_index,
                            line_number=line_number,
                            seen_ids=seen_ids,
                        )
                        if normalized is not None:
                            output.append(normalized)
                    self.scan_report.eof_reached = True
                    return output

                document = json.load(stream)
        except OSError:
            raise
        except UnicodeDecodeError as exc:
            raise ParserError("JSON file encoding is invalid") from exc
        except json.JSONDecodeError as exc:
            raise ParserError("invalid JSON document") from exc

        records: Any
        if isinstance(document, list):
            records = document
        elif isinstance(document, dict):
            for key in ("messages", "records", "items", "data"):
                candidate = document.get(key)
                if isinstance(candidate, list):
                    records = candidate
                    break
            else:
                # A single exported message object is also a valid input.
                if any(key in document for key in ("timestamp", "time", "发送时间")):
                    records = [document]
                else:
                    raise ParserError("JSON document has no message list")
        else:
            raise ParserError("JSON document must be an object or array")

        for index, record in enumerate(records, start=1):
            normalized = self._accept_record(
                record,
                record_index=index,
                line_number=None,
                seen_ids=seen_ids,
            )
            if normalized is not None:
                output.append(normalized)

        self.scan_report.eof_reached = True
        return output

