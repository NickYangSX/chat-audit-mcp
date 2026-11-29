from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .base import BaseChatParser, ParserError, ScanReport

logger = logging.getLogger(__name__)
MAX_RECORDED_WARNINGS = 97
# QQ exports are modern chat archives; reject epoch values that clearly came
# from malformed numerics such as 0 or YYYYMMDD interpreted as seconds.
MIN_SUPPORTED_MESSAGE_TIME = datetime(1990, 1, 1, tzinfo=timezone.utc)
MAX_SUPPORTED_MESSAGE_TIME = datetime(2100, 1, 1, tzinfo=timezone.utc)
_LOCAL_FILE_PATH_RE = re.compile(
    r"(?ix)(?<![\w])"
    r"(?:[A-Z]:[\\/]|\\\\(?:\?\\)?[^\\/\r\n]+[\\/][^\\/\r\n]+[\\/]"
    r"|/(?:Users|home|private|var/folders)/)"
    r"[^\r\n\]\)\}<>\"']*?\.[A-Z0-9]{1,12}"
    r"(?=$|[\s\]\),;.!?\"'])"
)


DEFAULT_COLUMNS: dict[str, tuple[str, ...]] = {
    "timestamp": ("timestamp", "time", "时间戳", "发送时间戳", "时间", "发送时间"),
    "sender": ("sender", "发送人", "发送者", "sender_name"),
    "sender_id": ("sender_uin", "sender_uid", "sender_id", "发送者ID"),
    "text": ("text", "content", "内容", "消息内容"),
    "native_id": ("msg_id", "message_id", "消息ID", "id"),
    "message_type": ("msg_type_name", "message_type", "type", "消息类型"),
    "attachments": ("attachments", "附件"),
    "is_edited": ("is_edited", "edited"),
    "is_deleted": ("is_deleted", "deleted"),
    "thread_id": ("thread_id",),
    "root_message_id": ("root_message_id",),
    "parent_message_id": ("parent_message_id", "reply_to"),
}


class QQExportParserBase(BaseChatParser):
    """Shared record mapping for user-exported QQ JSON, JSONL and CSV."""

    platform = "qq-export"

    def __init__(
        self,
        *,
        source_id: str,
        chat_id: str,
        source_timezone: str = "Asia/Shanghai",
        column_overrides: Mapping[str, str] | None = None,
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
        self._column_names = dict(DEFAULT_COLUMNS)
        for key, value in (column_overrides or {}).items():
            if key in self._column_names:
                self._column_names[key] = (value.strip(), *self._column_names[key])
        self.warnings: list[str] = []

    def _reset(self) -> None:
        self.scan_report = ScanReport()
        self.warnings = []

    def _warn(
        self,
        line_number: int | None,
        reason: str,
        *,
        record_index: int,
        message_id: str | None = None,
    ) -> None:
        # record_index is the stable one-based source-record ordinal;
        # line_number is a physical line only when the format exposes one.
        location = [f"record_index={record_index}"]
        if line_number is not None:
            location.append(f"physical_line={line_number}")
        if message_id is not None:
            location.append(f"message_id={message_id}")
        warning = f"{'; '.join(location)}: {reason}"
        # Bound memory and stderr output for pathological files; never retain
        # row text. The server can add up to three query-level warnings later.
        if len(self.warnings) < MAX_RECORDED_WARNINGS:
            self.warnings.append(warning)
            self.scan_report.warnings.append(warning)
            self.scan_report.warning_details.append({
                "record_index": record_index,
                "physical_line": line_number,
                "message_id": message_id,
                "reason": reason,
            })
            logger.warning("%s %s", self.parser_id, warning)

    def _value(self, record: Mapping[str, Any], field: str) -> Any:
        for name in self._column_names[field]:
            value = record.get(name)
            if value is not None and value != "":
                return value
        return None

    def _timestamp_candidate(self, value: Any) -> str:
        if isinstance(value, bool):
            raise ValueError("boolean is not a timestamp")
        if isinstance(value, (int, float)):
            epoch = float(value)
            magnitude = abs(epoch)
            if magnitude >= 100_000_000_000_000:
                epoch /= 1_000_000
            elif magnitude >= 100_000_000_000:
                epoch /= 1_000
            parsed = datetime.fromtimestamp(epoch, tz=timezone.utc)
        else:
            raw = str(value).strip()
            if not raw:
                raise ValueError("empty timestamp")
            if raw.lstrip("+-").replace(".", "", 1).isdigit():
                return self._timestamp_candidate(float(raw))
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                parsed = datetime.strptime(raw, "%Y/%m/%d %H:%M:%S")
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=self._source_zone)
        parsed = parsed.astimezone(timezone.utc)
        if not MIN_SUPPORTED_MESSAGE_TIME <= parsed < MAX_SUPPORTED_MESSAGE_TIME:
            raise ValueError("timestamp outside supported range")
        return self.to_utc_iso(parsed)

    def _timestamp(self, record: Mapping[str, Any]) -> tuple[str, str | None]:
        candidates: list[tuple[str, str]] = []
        invalid_fields: list[str] = []
        for name in self._column_names["timestamp"]:
            value = record.get(name)
            if value is None or value == "":
                continue
            try:
                candidates.append((name, self._timestamp_candidate(value)))
            except (ValueError, TypeError, OverflowError, OSError):
                invalid_fields.append(name)

        if not candidates:
            raise ParserError("invalid timestamp")

        # The first valid field is authoritative. When an epoch timestamp and
        # a display-time field are both available, verify that they agree so a
        # timezone/configuration mistake cannot silently move a message.
        chosen_name, chosen = candidates[0]
        chosen_dt = datetime.fromisoformat(chosen.replace("Z", "+00:00"))
        for other_name, other in candidates[1:]:
            other_dt = datetime.fromisoformat(other.replace("Z", "+00:00"))
            if abs((chosen_dt - other_dt).total_seconds()) > 1:
                raise ParserError("timestamp fields disagree")

        warning = None
        if invalid_fields:
            invalid_names = ", ".join(repr(name) for name in invalid_fields)
            warning = f"invalid timestamp candidate(s) {invalid_names}; used {chosen_name!r}"
        return chosen, warning

    @staticmethod
    def _as_optional_bool(value: Any) -> bool | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
        return None

    @staticmethod
    def _attachments(value: Any) -> list[dict[str, Any]]:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise ParserError("invalid attachments JSON") from exc
        if isinstance(value, dict):
            value = [value]
        if not isinstance(value, list):
            raise ParserError("attachments must be a list")

        safe_keys = {
            "element_type", "file_name", "size", "size_text", "mime_type",
            "kind", "type", "description",
        }
        normalized: list[dict[str, Any]] = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"description": item})
            elif isinstance(item, dict):
                # Do not send local filesystem paths from exporter metadata to
                # the Agent. Preserve only descriptive, non-path fields.
                safe = {key: item[key] for key in safe_keys if key in item}
                normalized.append(safe)
            else:
                raise ParserError("attachment entries must be objects or strings")
        return normalized

    @staticmethod
    def _redact_local_paths(
        text: str,
        raw_attachments: Any,
    ) -> tuple[str, bool]:
        """Remove local paths that exporters may embed in rendered message text."""
        paths: set[str] = set()
        attachment_items = raw_attachments
        if isinstance(attachment_items, str):
            # _attachments validates this JSON before this helper is called.
            attachment_items = json.loads(attachment_items)
        if isinstance(attachment_items, dict):
            attachment_items = [attachment_items]
        if isinstance(attachment_items, list):
            for item in attachment_items:
                if not isinstance(item, dict):
                    continue
                for key in ("file_path", "thumb_path", "path", "local_path"):
                    value = item.get(key)
                    if isinstance(value, str) and value:
                        paths.add(value)

        cleaned = text
        replacement = "[local path omitted]"
        # Replace known exporter paths exactly first; this also handles paths
        # without a file extension and paths containing spaces.
        variants: set[str] = set()
        for path in paths:
            variants.update({path, path.replace("\\", "/"), path.replace("/", "\\")})
        for path in sorted(variants, key=len, reverse=True):
            cleaned = cleaned.replace(path, replacement)

        # Catch common absolute paths rendered in text when attachment metadata
        # is absent. The extension boundary avoids consuming following prose.
        cleaned, redacted = _LOCAL_FILE_PATH_RE.subn(replacement, cleaned)
        return cleaned, bool(variants and cleaned != text) or redacted > 0

    def _derived_message_id(self, record_index: int) -> str:
        source_key = quote(self.source_id or "source", safe="-_.")
        return f"derived_qq_{source_key}_row_{record_index}"

    def _normalize_record(
        self,
        record: Mapping[str, Any],
        *,
        record_index: int,
        line_number: int | None,
        seen_ids: set[str],
    ) -> dict[str, Any] | None:
        timestamp: str | None = None
        try:
            timestamp, timestamp_warning = self._timestamp(record)
            sender_value = self._value(record, "sender")
            sender_id_value = self._value(record, "sender_id")
            sender = str(sender_value or sender_id_value or "").strip()
            if not sender:
                raise ParserError("missing sender")

            raw_text = self._value(record, "text")
            text = "" if raw_text is None else str(raw_text)
            raw_attachments = self._value(record, "attachments")
            attachments = self._attachments(raw_attachments)
            if not text.strip() and not attachments:
                raise ParserError("missing content and attachments")
        except ParserError as exc:
            self.scan_report.record_parse_error(timestamp, chat_id=self.chat_id)
            reason = {
                "invalid timestamp": "timestamp could not be parsed",
                "timestamp fields disagree": "timestamp fields disagree",
            }.get(str(exc), str(exc))
            self._warn(
                line_number,
                reason,
                record_index=record_index,
            )
            return None

        if timestamp_warning:
            self._warn(
                line_number,
                timestamp_warning,
                record_index=record_index,
            )
        text, path_redacted = self._redact_local_paths(text, raw_attachments)
        if path_redacted:
            self._warn(
                line_number,
                "local attachment path redacted from message text",
                record_index=record_index,
            )

        native_value = self._value(record, "native_id")
        native_id = str(native_value).strip() if native_value is not None else ""
        duplicate_native_id = bool(native_id and native_id in seen_ids)
        if native_id and not duplicate_native_id:
            message_id = native_id
            id_kind = "native"
        else:
            message_id = self._derived_message_id(record_index)
            id_kind = "derived"
            while message_id in seen_ids:
                message_id += "_duplicate"
        if duplicate_native_id:
            self._warn(
                line_number,
                "duplicate native message ID; using a row-scoped ID",
                record_index=record_index,
                message_id=message_id,
            )
        seen_ids.add(message_id)

        raw_type = self._value(record, "message_type")
        message_type = str(raw_type).strip().lower() if raw_type is not None else ""
        if not message_type:
            message_type = "attachment" if attachments else "text"

        self.scan_report.observe(timestamp, chat_id=self.chat_id)
        return {
            "message_id": message_id,
            "chat_id": self.chat_id,
            "timestamp": timestamp,
            "sender": {
                "id": str(sender_id_value) if sender_id_value is not None else None,
                "display_name": sender,
            },
            "message_type": message_type,
            "text": text,
            "thread": {
                "thread_id": self._value(record, "thread_id"),
                "root_message_id": record.get("root_message_id"),
                "parent_message_id": self._value(record, "parent_message_id"),
            },
            "state": {
                "is_edited": self._as_optional_bool(self._value(record, "is_edited")),
                "is_deleted": self._as_optional_bool(self._value(record, "is_deleted")),
            },
            "attachments": attachments,
            "source": {
                "source_id": self.source_id,
                "record_index": record_index,
                "id_kind": id_kind,
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
            },
        }

    def _accept_record(
        self,
        value: Any,
        *,
        record_index: int,
        line_number: int | None,
        seen_ids: set[str],
    ) -> dict[str, Any] | None:
        self.scan_report.records_scanned += 1
        if not isinstance(value, Mapping):
            self.scan_report.record_parse_error(chat_id=self.chat_id)
            self._warn(
                line_number,
                "record is not a JSON object",
                record_index=record_index,
            )
            return None
        return self._normalize_record(
            value,
            record_index=record_index,
            line_number=line_number,
            seen_ids=seen_ids,
        )

