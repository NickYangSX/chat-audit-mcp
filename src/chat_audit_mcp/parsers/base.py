from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar, Iterator

MAX_TRACKED_PARSE_ERRORS = 10_000


class ParserError(Exception):
    """Raised when the file format cannot be parsed safely."""


class SourceFileTooLargeError(ParserError):
    """Raised when a fully materialized source exceeds its configured limit."""

    def __init__(self, size_bytes: int, limit_bytes: int) -> None:
        self.size_bytes = size_bytes
        self.limit_bytes = limit_bytes
        super().__init__(
            f"source file is {size_bytes} bytes, exceeding the configured limit "
            f"of {limit_bytes} bytes; split the export or increase "
            "CHAT_MAX_SOURCE_FILE_BYTES"
        )


@dataclass(frozen=True)
class ParserCapabilities:
    """File and access features declared by a parser for one file suffix."""

    supported: bool
    supports_multiple_chats: bool
    streams_records: bool
    supports_byte_offset_index: bool


@dataclass(frozen=True)
class SourceRecordIndex:
    """Metadata needed to seek back to one normalized source record."""

    byte_offset: int
    record_index: int
    chat_id: str
    timestamp: str
    message_id: str
    id_kind: str


@dataclass(frozen=True)
class IndexedMessage:
    index: SourceRecordIndex
    message: dict[str, Any]


@dataclass
class ScanReport:
    records_scanned: int = 0
    records_skipped: int = 0
    parse_errors: int = 0
    parse_error_timestamps: list[str | None] = field(default_factory=list)
    parse_error_chat_ids: list[str | None] = field(default_factory=list)
    parse_error_details_truncated: bool = False
    observed_time_ranges_by_chat: dict[str, dict[str, str]] = field(default_factory=dict)
    eof_reached: bool = False
    first_observed_at: str | None = None
    last_observed_at: str | None = None
    warnings: list[str] = field(default_factory=list)
    warning_details: list[dict[str, Any]] = field(default_factory=list)

    def record_parse_error(
        self,
        timestamp: str | None = None,
        *,
        chat_id: str | None = None,
    ) -> None:
        self.records_skipped += 1
        self.parse_errors += 1
        if len(self.parse_error_timestamps) < MAX_TRACKED_PARSE_ERRORS:
            self.parse_error_timestamps.append(timestamp)
            self.parse_error_chat_ids.append(chat_id)
        else:
            # Untracked errors are treated as scope-unknown by completeness
            # checks, so this cap cannot turn an incomplete result complete.
            self.parse_error_details_truncated = True

    def observe(self, timestamp: str, *, chat_id: str | None = None) -> None:
        observed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        observed = observed.astimezone(timezone.utc)
        first = (
            datetime.fromisoformat(self.first_observed_at.replace("Z", "+00:00"))
            if self.first_observed_at is not None
            else None
        )
        last = (
            datetime.fromisoformat(self.last_observed_at.replace("Z", "+00:00"))
            if self.last_observed_at is not None
            else None
        )
        if first is None or observed < first:
            self.first_observed_at = timestamp
        if last is None or observed > last:
            self.last_observed_at = timestamp

        if chat_id is not None:
            current = self.observed_time_ranges_by_chat.get(chat_id)
            if current is None:
                self.observed_time_ranges_by_chat[chat_id] = {
                    "first": timestamp,
                    "last": timestamp,
                }
            else:
                current_first = datetime.fromisoformat(current["first"].replace("Z", "+00:00"))
                current_last = datetime.fromisoformat(current["last"].replace("Z", "+00:00"))
                if observed < current_first:
                    current["first"] = timestamp
                if observed > current_last:
                    current["last"] = timestamp


class BaseChatParser(ABC):
    """Normalize a user-provided export into the shared message contract.

    Adapters declare supported file suffixes and optional read capabilities.
    Those declarations are observable through ``capabilities_for`` and are
    checked by the parser conformance suite.
    """

    parser_id: str
    parser_version: str
    platform: str = "unknown"
    supports_multiple_chats: bool = False
    supported_extensions: ClassVar[tuple[str, ...]] = ()
    streaming_extensions: ClassVar[tuple[str, ...]] = ()
    byte_offset_index_extensions: ClassVar[tuple[str, ...]] = ()
    whole_document_extensions: ClassVar[tuple[str, ...]] = ()

    def __init__(
        self,
        *,
        source_id: str,
        chat_id: str,
        source_timezone: str,
    ) -> None:
        self.source_id = source_id
        self.chat_id = chat_id
        self.source_timezone = source_timezone
        self.scan_report = ScanReport()
        self.chat_descriptors: list[dict[str, str]] = []

    @abstractmethod
    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        """Return normalized messages; keep scan metadata in scan_report."""
        raise NotImplementedError

    def capabilities_for(self, file_path: Path) -> ParserCapabilities:
        suffix = file_path.suffix.lower()
        return ParserCapabilities(
            supported=suffix in self.supported_extensions,
            supports_multiple_chats=self.supports_multiple_chats,
            streams_records=suffix in self.streaming_extensions,
            supports_byte_offset_index=(
                suffix in self.byte_offset_index_extensions
            ),
        )

    def iter_messages(self, file_path: Path) -> Iterator[dict[str, Any]]:
        """Yield normalized messages; override for genuinely streaming input."""
        yield from self.parse(file_path)

    def iter_indexed_messages(self, file_path: Path) -> Iterator[IndexedMessage]:
        """Stream records with stable byte offsets when the adapter supports it."""
        raise ParserError("adapter does not support byte-offset indexing")

    def parse_indexed_message(
        self,
        file_path: Path,
        index: SourceRecordIndex,
    ) -> dict[str, Any]:
        """Reread one indexed source record without relying on prior parser state."""
        raise ParserError("adapter does not support indexed record reads")

    def parse_indexed_messages(
        self,
        file_path: Path,
        indexes: list[SourceRecordIndex],
    ) -> list[dict[str, Any]]:
        """Reread a page of indexed records; adapters may batch file access."""
        return [self.parse_indexed_message(file_path, index) for index in indexes]

    @staticmethod
    def to_utc_iso(value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
