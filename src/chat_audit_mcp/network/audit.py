"""JSON audit log: one structured line per outbound decision, on stderr.

Deliberately excludes: API keys (never in the event), message bodies, and
absolute local paths. Target URLs are reduced to host + path so a query
string carrying credentials or fingerprints never lands in the log.

Output goes to stderr so it is machine-collectable without mixing into
stdout content. Each event is one line of JSON (ensure_ascii=False).
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import sys
import urllib.parse
from typing import TextIO


@dataclasses.dataclass(frozen=True)
class AuditEvent:
    action: str               # e.g. "m8ven.score", "gate_check"
    endpoint_key: str         # allowlist key or ""
    target: str               # host + path only, query stripped
    consent_by: str | None    # provenance from the gate
    result: str               # ok / gate_closed / rate_limited / circuit_open
                              # / egress_blocked / outbound_error / http_error
                              # / provider_denied / http_status
    http_status: int | None
    bytes_received: int
    duration_ms: int
    detail: str

    def as_dict(self, *, occurred_at_utc: str) -> dict[str, object]:
        return {
            "timestamp": occurred_at_utc,
            "action": self.action,
            "endpoint_key": self.endpoint_key,
            "target": self.target,
            "consent_by": self.consent_by,
            "result": self.result,
            "http_status": self.http_status,
            "bytes_received": self.bytes_received,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
        }


def redact_url(url: str) -> str:
    """Reduce a URL to host + path; drop scheme-independent secrets."""
    parsed = urllib.parse.urlsplit(url)
    return f"{parsed.netloc}{parsed.path or '/'}"


def utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class AuditLogger:
    """Writes AuditEvents as JSON lines to a stream (stderr by default)."""

    def __init__(self, stream: TextIO | None = None):
        self._stream = stream if stream is not None else sys.stderr

    def log(self, event: AuditEvent) -> None:
        try:
            self._stream.write(
                json.dumps(event.as_dict(occurred_at_utc=utc_now_iso()),
                           ensure_ascii=False)
                + "\n"
            )
            self._stream.flush()
        except Exception:  # noqa: BLE001 — logging must never break the tool
            pass


_default_logger: AuditLogger | None = None


def default_logger() -> AuditLogger:
    """Process-wide default logger writing to stderr."""
    global _default_logger
    if _default_logger is None:
        _default_logger = AuditLogger()
    return _default_logger
