from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

from .base import IndexedMessage, ParserError, SourceRecordIndex
from .qq_base import QQExportParserBase


class QQJSONParser(QQExportParserBase):
    """Parse user-exported QQ JSON arrays/objects and JSONL, without decryption."""

    parser_id = "qq_json"
    parser_version = "1"
    supported_extensions = (".json", ".jsonl", ".ndjson")
    streaming_extensions = (".jsonl", ".ndjson")
    byte_offset_index_extensions = (".jsonl", ".ndjson")
    whole_document_extensions = (".json",)

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        if file_path.suffix.lower() in {".jsonl", ".ndjson"}:
            return [
                item.message for item in self.iter_indexed_messages(file_path)
            ]

        self._reset()
        output: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        try:
            with file_path.open("r", encoding="utf-8-sig") as stream:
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

    def iter_messages(self, file_path: Path) -> Iterator[dict[str, Any]]:
        if file_path.suffix.lower() in {".jsonl", ".ndjson"}:
            for indexed in self.iter_indexed_messages(file_path):
                yield indexed.message
            return
        yield from self.parse(file_path)

    def iter_indexed_messages(self, file_path: Path) -> Iterator[IndexedMessage]:
        if file_path.suffix.lower() not in {".jsonl", ".ndjson"}:
            raise ParserError("byte-offset indexing requires a JSONL or NDJSON file")

        self._reset()
        seen_ids: set[str] = set()
        line_number = 0
        try:
            with file_path.open("rb") as stream:
                while True:
                    byte_offset = stream.tell()
                    raw_line = stream.readline()
                    if not raw_line:
                        break
                    line_number += 1
                    if not raw_line.strip():
                        continue

                    record_index = self.scan_report.records_scanned + 1
                    try:
                        encoding = "utf-8-sig" if byte_offset == 0 else "utf-8"
                        line = raw_line.decode(encoding)
                    except UnicodeDecodeError as exc:
                        raise ParserError("JSONL file encoding is invalid") from exc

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
                    if normalized is None:
                        continue
                    index = SourceRecordIndex(
                        byte_offset=byte_offset,
                        record_index=record_index,
                        chat_id=normalized["chat_id"],
                        timestamp=normalized["timestamp"],
                        message_id=normalized["message_id"],
                        id_kind=normalized["source"]["id_kind"],
                    )
                    yield IndexedMessage(index=index, message=normalized)
        except OSError:
            raise

        self.scan_report.eof_reached = True

    def parse_indexed_message(
        self,
        file_path: Path,
        index: SourceRecordIndex,
    ) -> dict[str, Any]:
        return self.parse_indexed_messages(file_path, [index])[0]

    def parse_indexed_messages(
        self,
        file_path: Path,
        indexes: list[SourceRecordIndex],
    ) -> list[dict[str, Any]]:
        if file_path.suffix.lower() not in {".jsonl", ".ndjson"}:
            raise ParserError("indexed record reads require a JSONL or NDJSON file")
        if not indexes:
            return []
        messages: list[dict[str, Any]] = []
        try:
            with file_path.open("rb") as stream:
                for index in indexes:
                    stream.seek(index.byte_offset)
                    raw_line = stream.readline()
                    messages.append(self._parse_indexed_line(raw_line, index))
        except OSError:
            raise

        return messages

    def _parse_indexed_line(
        self,
        raw_line: bytes,
        index: SourceRecordIndex,
    ) -> dict[str, Any]:
        if not raw_line:
            raise ParserError("indexed source record is no longer present")

        try:
            encoding = "utf-8-sig" if index.byte_offset == 0 else "utf-8"
            record = json.loads(raw_line.decode(encoding))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ParserError("indexed source record could not be parsed") from exc

        normalized = self._accept_record(
            record,
            record_index=index.record_index,
            line_number=None,
            seen_ids=set(),
        )
        if normalized is None:
            raise ParserError("indexed source record is not a valid message")

        # Duplicate-native-ID status depends on the full scan. Reapply the
        # stable identity captured in the metadata index, without storing text.
        normalized["chat_id"] = index.chat_id
        normalized["timestamp"] = index.timestamp
        normalized["message_id"] = index.message_id
        normalized["source"]["record_index"] = index.record_index
        normalized["source"]["id_kind"] = index.id_kind
        return normalized
