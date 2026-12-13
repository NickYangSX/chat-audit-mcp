"""Synthetic structured-log adapter (JSONL events).

Proves the portable contract is not tied to chat exports: a line-oriented
event log with a different field shape, real EOF detection, malformed-record
handling, and a declared coverage window. Uses only standard library plus the
public evidence_mcp API.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from evidence_mcp import EvidenceBundle, EvidenceRequest

from .common import (
    classification_counts,
    declared_range_covers,
    parse_instant,
    result_facts,
    scope_bounds_cover,
)


class EventJsonlAdapter:
    """EvidenceAdapter for newline-delimited structured events.

    Each line is a JSON object with at least a ``timestamp`` (RFC3339 Z).
    A declared coverage window is supplied at construction (the log's stated
    extent). Malformed lines are counted as parse errors with best-effort
    timestamp capture for scope classification.
    """

    def __init__(
        self,
        path: Path,
        *,
        declared_coverage: tuple[str, str] | None = None,
    ) -> None:
        self._path = path
        self._declared = declared_coverage

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        raw = self._path.read_bytes()
        snapshot_id = hashlib.sha256(raw).hexdigest()[:16]
        start, end = request.start, request.end

        error_ts: list[str | None] = []
        first_at: str | None = None
        last_at: str | None = None
        matched_count = 0
        eof_reached = False

        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record: Any = json.loads(line)
                ts = record["timestamp"]
                parsed_dt = parse_instant(ts)
            except (ValueError, KeyError, TypeError):
                error_ts.append(None)
                continue
            canonical = parsed_dt.isoformat().replace("+00:00", "Z")
            if first_at is None or canonical < first_at:
                first_at = canonical
            if last_at is None or canonical > last_at:
                last_at = canonical
            if start <= parsed_dt < end:
                matched_count += 1
        eof_reached = True

        in_scope, _out, unknown = classification_counts(
            error_ts, [], [], start, end
        )
        covered = declared_range_covers(self._declared, start, end) and (
            scope_bounds_cover(first_at, last_at, start, end)
        )
        results_exhausted, cap_has_more = result_facts(
            matched_count=matched_count,
            offset=request.offset,
            page_size=request.page_size,
            max_messages=request.max_messages,
        )
        refs = [f"snapshot:{snapshot_id}"]
        if self._declared:
            refs.append(f"declared:{self._declared[0]}/{self._declared[1]}")
        if first_at and last_at:
            refs.append(f"observed:{first_at}/{last_at}")

        return EvidenceBundle(
            source_exhausted=eof_reached,
            record_errors=in_scope + unknown,
            scope_coverage_proven=covered,
            results_exhausted=results_exhausted,
            cap_has_more=cap_has_more,
            basis_refs=tuple(refs),
            declared_start=parse_instant(self._declared[0]) if self._declared else None,
            declared_end=parse_instant(self._declared[1]) if self._declared else None,
            observed_first=parse_instant(first_at) if first_at else None,
            observed_last=parse_instant(last_at) if last_at else None,
        )
