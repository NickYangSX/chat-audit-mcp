from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .base import BaseChatParser, ParserError, ScanReport

logger = logging.getLogger(__name__)


class TelegramJSONParser(BaseChatParser):
    """Parse Telegram Desktop JSON exports, including multi-chat exports."""

    parser_id = "telegram_json"
    parser_version = "1"
    platform = "telegram"
    supports_multiple_chats = True
    supported_extensions = (".json",)
    whole_document_extensions = (".json",)

    def __init__(
        self,
        *,
        source_id: str,
        chat_id: str,
        source_timezone: str = "UTC",
    ) -> None:
        super().__init__(
            source_id=source_id,
            chat_id=chat_id,
            source_timezone=source_timezone,
        )
        self._source_zone = (
            timezone.utc
            if source_timezone in {"UTC", "Etc/UTC", "Z"}
            else ZoneInfo(source_timezone)
        )

    @staticmethod
    def _chat_identity(chat: dict[str, Any], chat_ordinal: int) -> tuple[str, str, str]:
        kind = str(chat.get("type") or "chat").strip().lower()
        raw_id = chat.get("id")
        name = str(chat.get("name") or chat.get("title") or "Unnamed Telegram chat").strip()
        identity = str(raw_id).strip() if raw_id is not None else ""
        if not identity:
            # Keep same-name chats distinct without deriving identity from
            # message content. The ordinal is stable for an unchanged export.
            identity = f"name:{quote(name, safe='-_.')}:entry:{chat_ordinal}"
        return f"telegram:{kind}:{identity}", name, kind

    def _timestamp(self, record: dict[str, Any]) -> str:
        epoch = record.get("date_unixtime")
        if isinstance(epoch, str) and epoch.strip().isdigit():
            epoch = int(epoch.strip())
        if isinstance(epoch, (int, float)) and not isinstance(epoch, bool):
            return self.to_utc_iso(datetime.fromtimestamp(float(epoch), tz=timezone.utc))
        value = record.get("date")
        if isinstance(value, str) and value.strip():
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=self._source_zone)
            return self.to_utc_iso(parsed)
        raise ValueError("message date is missing or invalid")

    @staticmethod
    def _text(value: Any) -> str | None:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            chunks: list[str] = []
            for part in value:
                if isinstance(part, str):
                    chunks.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
            return "".join(chunks) or None
        return None

    @staticmethod
    def _attachments(record: dict[str, Any]) -> list[dict[str, Any]]:
        fields = (
            ("photo", "image"),
            ("file", "file"),
            ("video_file", "video"),
            ("audio_file", "audio"),
            ("voice_message", "audio"),
            ("sticker_emoji", "sticker"),
        )
        attachments: list[dict[str, Any]] = []
        for field, kind in fields:
            value = record.get(field)
            if value in (None, "", False):
                continue
            item: dict[str, Any] = {"kind": kind}
            if isinstance(value, str):
                # Do not expose an absolute local path from the export.
                name = PurePosixPath(value.replace("\\", "/")).name
                if name:
                    item["file_name"] = name
            elif isinstance(value, dict):
                path = value.get("file") or value.get("path")
                if isinstance(path, str):
                    name = PurePosixPath(path.replace("\\", "/")).name
                    if name:
                        item["file_name"] = name
                for key in ("size", "mime_type"):
                    if value.get(key) is not None:
                        item[key] = value[key]
            attachments.append(item)
        return attachments

    def _warn(
        self,
        record_index: int,
        reason: str,
        *,
        timestamp: str | None = None,
        chat_id: str | None = None,
        message_id: str | None = None,
    ) -> None:
        warning = f"record_index={record_index}"
        if message_id:
            warning += f"; message_id={message_id}"
        warning += f": {reason}"
        if len(self.scan_report.warnings) < 97:
            self.scan_report.warnings.append(warning)
            self.scan_report.warning_details.append({
                "record_index": record_index,
                "physical_line": None,
                "message_id": message_id,
                "reason": reason,
            })
            logger.warning("%s %s", self.parser_id, warning)

    def _normalize_chat(
        self,
        chat: dict[str, Any],
        *,
        chat_ordinal: int,
        seen_ids: dict[str, set[str]],
    ) -> list[dict[str, Any]]:
        chat_id, chat_name, chat_type = self._chat_identity(chat, chat_ordinal)
        self.chat_descriptors.append({
            "chat_id": chat_id,
            "chat_name": chat_name,
            "chat_type": chat_type,
            "platform": self.platform,
        })
        records = chat.get("messages")
        if not isinstance(records, list):
            raise ParserError("Telegram chat does not contain a messages array")

        output: list[dict[str, Any]] = []
        for record in records:
            self.scan_report.records_scanned += 1
            record_index = self.scan_report.records_scanned
            if not isinstance(record, dict):
                self.scan_report.record_parse_error(chat_id=chat_id)
                self._warn(record_index, "message record is not an object", chat_id=chat_id)
                continue

            try:
                timestamp = self._timestamp(record)
            except (ValueError, TypeError, OverflowError, OSError):
                self.scan_report.record_parse_error(chat_id=chat_id)
                self._warn(record_index, "message timestamp could not be parsed", chat_id=chat_id)
                continue
            self.scan_report.observe(timestamp, chat_id=chat_id)

            text = self._text(record.get("text"))
            attachments = self._attachments(record)
            message_kind = str(record.get("media_type") or record.get("type") or "message")
            if attachments and message_kind == "message":
                message_kind = attachments[0]["kind"]

            raw_id = record.get("id")
            native_id = str(raw_id).strip() if raw_id is not None else ""
            chat_seen = seen_ids.setdefault(chat_id, set())
            if native_id and native_id not in chat_seen:
                message_id = native_id
                id_kind = "native"
            else:
                message_id = f"derived_telegram_{quote(self.source_id or 'source', safe='-_.')}_row_{record_index}"
                id_kind = "derived"
                if native_id:
                    self._warn(
                        record_index,
                        "duplicate native message ID; using a row-scoped ID",
                        timestamp=timestamp,
                        chat_id=chat_id,
                        message_id=message_id,
                    )
            chat_seen.add(message_id)

            sender_name = record.get("from", record.get("actor"))
            sender_id = record.get("from_id", record.get("actor_id"))
            if sender_name is not None and not isinstance(sender_name, str):
                sender_name = str(sender_name)
            if sender_id is not None and not isinstance(sender_id, str):
                sender_id = str(sender_id)
            if text is None and not attachments and record.get("type") != "service":
                self.scan_report.record_parse_error(timestamp, chat_id=chat_id)
                self._warn(record_index, "message has no text or known attachment", timestamp=timestamp, chat_id=chat_id, message_id=message_id)
                continue

            output.append({
                "message_id": message_id,
                "chat_id": chat_id,
                "timestamp": timestamp,
                "sender": {
                    "id": sender_id,
                    "display_name": sender_name,
                },
                "message_type": message_kind,
                "text": text,
                "thread": {
                    "thread_id": None,
                    "root_message_id": None,
                    "parent_message_id": (
                        str(record["reply_to_message_id"])
                        if record.get("reply_to_message_id") is not None
                        else None
                    ),
                },
                "state": {"is_edited": None, "is_deleted": None},
                "attachments": attachments,
                "source": {
                    "source_id": self.source_id,
                    "record_index": record_index,
                    "id_kind": id_kind,
                    "parser_id": self.parser_id,
                    "parser_version": self.parser_version,
                },
            })
        return output

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        self.scan_report = ScanReport()
        self.chat_descriptors = []
        seen_ids: dict[str, set[str]] = {}
        try:
            with file_path.open("r", encoding="utf-8-sig") as stream:
                document = json.load(stream)
        except OSError:
            raise
        except UnicodeDecodeError as exc:
            raise ParserError("Telegram JSON export encoding is invalid") from exc
        except json.JSONDecodeError as exc:
            raise ParserError("Telegram JSON export is malformed or truncated") from exc

        if not isinstance(document, dict):
            raise ParserError("Telegram JSON export must be an object")

        chats = document.get("chats")
        if isinstance(chats, dict):
            chat_list = chats.get("list")
            if not isinstance(chat_list, list):
                raise ParserError("Telegram chats object has no list array")
        elif isinstance(document.get("messages"), list):
            chat_list = [document]
        else:
            raise ParserError("Telegram JSON export has no chats or messages list")

        output: list[dict[str, Any]] = []
        for chat_ordinal, chat in enumerate(chat_list, start=1):
            if not isinstance(chat, dict):
                self.scan_report.records_scanned += 1
                self.scan_report.record_parse_error()
                self._warn(self.scan_report.records_scanned, "chat entry is not an object")
                continue
            normalized = self._normalize_chat(
                chat,
                chat_ordinal=chat_ordinal,
                seen_ids=seen_ids,
            )
            output.extend(normalized)

        self.scan_report.eof_reached = True
        return output
