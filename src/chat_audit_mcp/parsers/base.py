from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ParserError(Exception):
    """Raised when the file format cannot be parsed safely."""


@dataclass
class ScanReport:
    records_scanned: int = 0
    records_skipped: int = 0
    parse_errors: int = 0
    parse_error_timestamps: list[str | None] = field(default_factory=list)
    eof_reached: bool = False
    first_observed_at: str | None = None
    last_observed_at: str | None = None
    warnings: list[str] = field(default_factory=list)
    warning_details: list[dict[str, Any]] = field(default_factory=list)

    def record_parse_error(self, timestamp: str | None = None) -> None:
        self.records_skipped += 1
        self.parse_errors += 1
        self.parse_error_timestamps.append(timestamp)

    def observe(self, timestamp: str) -> None:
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


class BaseChatParser(ABC):
    """Normalize an export file into the agreed message contract."""

    parser_id: str
    parser_version: str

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

    @abstractmethod
    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        """Return normalized messages; keep scan metadata in scan_report."""
        raise NotImplementedError

    @staticmethod
    def to_utc_iso(value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

