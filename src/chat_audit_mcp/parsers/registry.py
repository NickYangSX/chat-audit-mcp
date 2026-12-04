from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Type

from .base import BaseChatParser, ParserError
from .conformance import validate_parser_declaration
from .mock_csv import MockCSVParser
from .qq_csv import QQCSVParser
from .qq_json import QQJSONParser
from .telegram_json import TelegramJSONParser


class AmbiguousFormatError(ParserError):
    """The file signature matches more than one parser family."""


class UnsupportedFormatError(ParserError):
    """No bundled parser recognizes the local export signature."""


def _build_parser_registry(
    parser_classes: tuple[Type[BaseChatParser], ...],
) -> dict[str, Type[BaseChatParser]]:
    """Validate adapters at import/registration time before exposing tools."""
    registry: dict[str, Type[BaseChatParser]] = {}
    for parser_class in parser_classes:
        issues = validate_parser_declaration(parser_class)
        if issues:
            detail = "; ".join(issues)
            raise RuntimeError(
                f"invalid parser declaration for {parser_class.__name__}: {detail}"
            )
        parser_id = parser_class.parser_id
        if parser_id in registry:
            raise RuntimeError(f"duplicate parser_id registered: {parser_id}")
        registry[parser_id] = parser_class
    return registry


PARSER_REGISTRY = _build_parser_registry(
    (MockCSVParser, QQCSVParser, QQJSONParser, TelegramJSONParser)
)

# Cursor bindings include this registry version when CHAT_PARSER=auto. Bump it
# if signature selection changes independently of an individual parser version.
AUTO_DETECTOR_VERSION = "1"


def configured_parser(name: str) -> Type[BaseChatParser] | None:
    normalized = name.strip().lower()
    if normalized == "auto":
        return None
    try:
        return PARSER_REGISTRY[normalized]
    except KeyError as exc:
        raise RuntimeError(
            f"unsupported CHAT_PARSER {name!r}; choose auto or one of {sorted(PARSER_REGISTRY)}"
        ) from exc


def _json_signatures(sample: str, *, jsonl: bool) -> set[str]:
    telegram_markers = (
        '"chats"', '"from_id"', '"date_unixtime"',
        '"reply_to_message_id"', '"actor_id"', '"private_group"',
        '"personal_chat"', '"private_channel"',
    )
    qq_markers = (
        '"timestamp"', '"time"', '"sender"', '"sender_id"',
        '"sender_uid"', '"sender_uin"', '"发送时间"', '"发送人"',
        '"发送者ID"',
    )
    telegram = any(marker in sample for marker in telegram_markers)
    qq = any(marker in sample for marker in qq_markers)

    if jsonl:
        first_record = next((line for line in sample.splitlines() if line.strip()), "")
        try:
            item = json.loads(first_record)
        except json.JSONDecodeError:
            item = {}
        if isinstance(item, dict):
            telegram = telegram or any(key in item for key in (
                "from_id", "date_unixtime", "reply_to_message_id", "actor_id",
            ))
            qq = qq or any(key in item for key in (
                "timestamp", "time", "sender_id", "sender_uid", "sender_uin",
                "发送时间", "发送人", "发送者ID",
            ))

    candidates: set[str] = set()
    if telegram:
        candidates.add(TelegramJSONParser.parser_id)
    if qq:
        candidates.add(QQJSONParser.parser_id)
    return candidates


def detect_parser(file_path: Path) -> Type[BaseChatParser]:
    """Select a parser from a small local signature sample; never guesses ties."""
    suffix = file_path.suffix.lower()
    try:
        with file_path.open("r", encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(128 * 1024)
    except UnicodeDecodeError as exc:
        raise UnsupportedFormatError("file encoding is not recognized as UTF-8") from exc

    if suffix == ".csv":
        try:
            headers = {
                str(value).strip().lower()
                for value in next(csv.reader(sample.splitlines()[:2]), [])
            }
        except csv.Error as exc:
            raise UnsupportedFormatError("CSV header could not be detected") from exc
        timestamp_headers = {"timestamp", "time", "时间戳", "发送时间戳", "时间", "发送时间"}
        sender_headers = {"sender", "发送人", "发送者", "sender_name", "发送者id"}
        content_headers = {"text", "content", "内容", "消息内容", "attachments", "附件"}
        if (
            headers & timestamp_headers
            and headers & sender_headers
            and headers & content_headers
        ):
            return QQCSVParser
        raise UnsupportedFormatError("CSV header does not match a supported chat export")

    if suffix in {".json", ".jsonl", ".ndjson"}:
        candidates = _json_signatures(sample, jsonl=suffix in {".jsonl", ".ndjson"})
        if len(candidates) > 1:
            raise AmbiguousFormatError(
                "The JSON file matches both QQ and Telegram signatures. Set CHAT_PARSER explicitly."
            )
        if candidates == {TelegramJSONParser.parser_id}:
            return TelegramJSONParser
        if candidates == {QQJSONParser.parser_id}:
            return QQJSONParser
        raise UnsupportedFormatError(
            "No parser recognized this JSON export. Set CHAT_PARSER explicitly if its format is known."
        )

    raise UnsupportedFormatError(
        "Unsupported file extension; auto detection supports CSV, JSON, JSONL, and NDJSON."
    )
