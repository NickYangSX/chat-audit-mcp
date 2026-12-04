"""Reusable validators for normalized parser output and scan reports."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping

from .base import BaseChatParser, ScanReport


def _is_optional_string(value: Any) -> bool:
    return value is None or (isinstance(value, str) and bool(value))


def _contains_local_path(value: Any) -> bool:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if key in {"file_path", "absolute_path"}:
                return True
            if key == "path" and isinstance(child, str):
                normalized = child.replace("\\", "/")
                if (
                    normalized.startswith("/")
                    or (len(normalized) >= 3 and normalized[1:3] == ":/")
                ):
                    return True
            if _contains_local_path(child):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_contains_local_path(item) for item in value)
    return False


def validate_normalized_message(message: Any) -> list[str]:
    """Return contract violations for one normalized message."""
    issues: list[str] = []
    if not isinstance(message, Mapping):
        return ["message must be an object"]

    for field in (
        "message_id", "chat_id", "timestamp", "sender", "message_type",
        "text", "thread", "state", "attachments", "source",
    ):
        if field not in message:
            issues.append(f"missing required field: {field}")

    for field in ("message_id", "chat_id", "message_type"):
        if field in message and (
            not isinstance(message[field], str) or not message[field]
        ):
            issues.append(f"{field} must be a non-empty string")

    timestamp = message.get("timestamp")
    if isinstance(timestamp, str):
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            issues.append("timestamp must be RFC 3339")
        else:
            if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
                issues.append("timestamp must be timezone-aware UTC")
            if not timestamp.endswith("Z"):
                issues.append("timestamp must use the canonical UTC Z suffix")

    sender = message.get("sender")
    if isinstance(sender, Mapping):
        for field in ("id", "display_name"):
            if field not in sender:
                issues.append(f"sender is missing {field}")
            elif not _is_optional_string(sender[field]):
                issues.append(f"sender.{field} must be a string or null")
        if not isinstance(sender.get("display_name"), str) or not sender.get("display_name"):
            issues.append("sender.display_name must be a non-empty string")
    elif sender is not None:
        issues.append("sender must be an object")

    if "text" in message and message["text"] is not None and not isinstance(message["text"], str):
        issues.append("text must be a string or null")

    thread = message.get("thread")
    if isinstance(thread, Mapping):
        for field in ("thread_id", "root_message_id", "parent_message_id"):
            if field not in thread:
                issues.append(f"thread is missing {field}")
            elif not _is_optional_string(thread[field]):
                issues.append(f"thread.{field} must be a non-empty string or null")
    elif thread is not None:
        issues.append("thread must be an object")

    state = message.get("state")
    if isinstance(state, Mapping):
        for field in ("is_edited", "is_deleted"):
            if field not in state:
                issues.append(f"state is missing {field}")
            elif state[field] is not None and type(state[field]) is not bool:
                issues.append(f"state.{field} must be a boolean or null")
    elif state is not None:
        issues.append("state must be an object")

    attachments = message.get("attachments")
    if not isinstance(attachments, list):
        issues.append("attachments must be an array")
    elif any(not isinstance(item, Mapping) for item in attachments):
        issues.append("each attachment must be an object")
    elif _contains_local_path(attachments):
        issues.append("attachments must not expose local file paths")

    source = message.get("source")
    if isinstance(source, Mapping):
        for field in ("source_id", "parser_id", "parser_version"):
            if not isinstance(source.get(field), str) or not source.get(field):
                issues.append(f"source.{field} must be a non-empty string")
        record_index = source.get("record_index")
        if type(record_index) is not int or record_index < 1:
            issues.append("source.record_index must be a positive 1-based integer")
        id_kind = source.get("id_kind")
        if not isinstance(id_kind, str) or id_kind not in {"native", "derived"}:
            issues.append("source.id_kind must be native or derived")
    elif source is not None:
        issues.append("source must be an object")

    return issues


def validate_scan_report(report: Any) -> list[str]:
    """Return contract violations for parser scan metadata."""
    if not isinstance(report, ScanReport):
        return ["scan_report must be a ScanReport"]
    issues: list[str] = []
    counts: dict[str, int] = {}
    for field in ("records_scanned", "records_skipped", "parse_errors"):
        value = getattr(report, field)
        if type(value) is not int or value < 0:
            issues.append(f"{field} must be a non-negative integer")
        else:
            counts[field] = value
    if (
        "parse_errors" in counts
        and "records_scanned" in counts
        and counts["parse_errors"] > counts["records_scanned"]
    ):
        issues.append("parse_errors cannot exceed records_scanned")
    if (
        "records_skipped" in counts
        and "parse_errors" in counts
        and counts["records_skipped"] < counts["parse_errors"]
    ):
        issues.append("records_skipped cannot be less than parse_errors")
    if type(report.eof_reached) is not bool:
        issues.append("eof_reached must be a boolean")
    if type(report.parse_error_details_truncated) is not bool:
        issues.append("parse_error_details_truncated must be a boolean")
    if not isinstance(report.warnings, list) or any(
        not isinstance(item, str) for item in report.warnings
    ):
        issues.append("warnings must be an array of strings")
    if not isinstance(report.warning_details, list) or any(
        not isinstance(item, Mapping) for item in report.warning_details
    ):
        issues.append("warning_details must be an array of objects")
    return issues


def validate_parser_declaration(parser_class: type[BaseChatParser]) -> list[str]:
    """Check adapter identity and capability declarations before registration."""
    issues: list[str] = []
    for field in ("parser_id", "parser_version", "platform"):
        value = getattr(parser_class, field, None)
        if not isinstance(value, str) or not value.strip():
            issues.append(f"{field} must be a non-empty string")
    if type(getattr(parser_class, "supports_multiple_chats", None)) is not bool:
        issues.append("supports_multiple_chats must be a boolean")

    extension_fields = (
        "supported_extensions", "streaming_extensions",
        "byte_offset_index_extensions",
    )
    normalized: dict[str, tuple[str, ...]] = {}
    for field in extension_fields:
        value = getattr(parser_class, field, None)
        if not isinstance(value, tuple) or any(
            not isinstance(suffix, str)
            or not suffix.startswith(".")
            or suffix != suffix.lower()
            for suffix in value
        ):
            issues.append(f"{field} must be a tuple of lower-case file suffixes")
            continue
        if len(value) != len(set(value)):
            issues.append(f"{field} must not contain duplicate suffixes")
        normalized[field] = value

    supported = set(normalized.get("supported_extensions", ()))
    streaming = set(normalized.get("streaming_extensions", ()))
    indexed = set(normalized.get("byte_offset_index_extensions", ()))
    if not supported:
        issues.append("supported_extensions must declare at least one suffix")
    if streaming - supported:
        issues.append("streaming_extensions must be a subset of supported_extensions")
    if streaming and parser_class.iter_messages is BaseChatParser.iter_messages:
        issues.append("streaming adapters must implement iter_messages")
    if indexed - streaming:
        issues.append("byte_offset_index_extensions must be a subset of streaming_extensions")
    if indexed and parser_class.iter_indexed_messages is BaseChatParser.iter_indexed_messages:
        issues.append("byte-offset adapters must implement iter_indexed_messages")
    if indexed and parser_class.parse_indexed_message is BaseChatParser.parse_indexed_message:
        issues.append("byte-offset adapters must implement parse_indexed_message")
    return issues


def validate_parser_run(
    parser: BaseChatParser,
    messages: Iterable[Mapping[str, Any]],
) -> list[str]:
    """Validate message output and scan metadata after a completed parse."""
    message_list = list(messages)
    issues = [
        f"messages[{index}].{issue}"
        for index, message in enumerate(message_list)
        for issue in validate_normalized_message(message)
    ]
    issues.extend(validate_scan_report(parser.scan_report))
    if parser.scan_report.eof_reached is not True:
        issues.append("a successfully completed parse must set eof_reached")

    indexes = [
        message.get("source", {}).get("record_index")
        for message in message_list
        if isinstance(message, Mapping) and isinstance(message.get("source"), Mapping)
        and type(message.get("source", {}).get("record_index")) is int
    ]
    if len(indexes) != len(set(indexes)):
        issues.append("source.record_index values must be unique within one parse")
    if parser.scan_report.records_scanned < len(message_list):
        issues.append("records_scanned cannot be less than the returned message count")
    for index, message in enumerate(message_list):
        if not isinstance(message, Mapping):
            continue
        source = message.get("source")
        if isinstance(source, Mapping):
            if source.get("parser_id") != parser.parser_id:
                issues.append(f"messages[{index}].source.parser_id does not match adapter")
            if source.get("parser_version") != parser.parser_version:
                issues.append(f"messages[{index}].source.parser_version does not match adapter")
    return issues


__all__ = [
    "validate_parser_declaration",
    "validate_normalized_message",
    "validate_parser_run",
    "validate_scan_report",
]
