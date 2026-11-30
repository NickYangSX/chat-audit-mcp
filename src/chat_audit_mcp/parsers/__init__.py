"""Format-specific chat export parsers and local format detection."""

from .base import (
    BaseChatParser,
    IndexedMessage,
    ParserCapabilities,
    ParserError,
    ScanReport,
    SourceRecordIndex,
)
from .conformance import (
    validate_normalized_message,
    validate_parser_declaration,
    validate_parser_run,
    validate_scan_report,
)
from .mock_csv import MockCSVParser
from .qq_csv import QQCSVParser
from .qq_json import QQJSONParser
from .telegram_json import TelegramJSONParser

__all__ = [
    "BaseChatParser",
    "IndexedMessage",
    "MockCSVParser",
    "ParserCapabilities",
    "ParserError",
    "QQCSVParser",
    "QQJSONParser",
    "ScanReport",
    "SourceRecordIndex",
    "TelegramJSONParser",
    "validate_normalized_message",
    "validate_parser_declaration",
    "validate_parser_run",
    "validate_scan_report",
]
