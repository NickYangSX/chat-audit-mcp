"""Synthetic email export adapter (CSV / JSONL).

A different data organization from chat: headerless CSV rows with a date
column plus heterogeneous extra fields. Proves the five gates are independent
of chat message shape. Standard library only; no message bodies enter basis
refs — only snapshot id, declared window, observed bounds and record ordinals.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timezone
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


class EmailCsvAdapter:
    """EvidenceAdapter for a CSV email export with a ``date`` column.

    ``date_column`` selects the timestamp field; other columns are ignored for
    completeness. Malformed dates / rows count as scope-unknown parse errors.
    """

    def __init__(
        self,
        path: Path,
        *,
        date_column: str = "date",
        declared_coverage: tuple[str, str] | None = None,
    ) -> None:
        self._path = path
        self._date_column = date_column
        self._declared = declared_coverage

    @staticmethod
    def _parse(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        raw = self._path.read_bytes()
        snapshot_id = hashlib.sha256(raw).hexdigest()[:16]
        start, end = request.start, request.end

        error_ts: list[str | None] = []
        first_dt: datetime | None = None
        last_dt: datetime | None = None
        matched_count = 0
        record_ordinal = 0

        reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
        if reader.fieldnames is None or self._date_column not in reader.fieldnames:
            # Without the date column nothing can be scoped: all rows unknown.
            for _row in reader:
                record_ordinal += 1
                error_ts.append(None)
        else:
            for row in reader:
                record_ordinal += 1
                try:
                    dt = self._parse(row[self._date_column])
                except (ValueError, TypeError, KeyError):
                    error_ts.append(None)
                    continue
                if first_dt is None or dt < first_dt:
                    first_dt = dt
                if last_dt is None or dt > last_dt:
                    last_dt = dt
                if start <= dt < end:
                    matched_count += 1

        in_scope, _out, unknown = classification_counts(
            error_ts, [], [], start, end
        )
        # Bound strings must be canonical RFC3339 Z so lexicographic comparison
        # in scope_bounds_cover agrees with chronological order.
        first_s = first_dt.isoformat().replace("+00:00", "Z") if first_dt else None
        last_s = last_dt.isoformat().replace("+00:00", "Z") if last_dt else None
        covered = declared_range_covers(self._declared, start, end) and (
            scope_bounds_cover(first_s, last_s, start, end)
        )
        results_exhausted, cap_has_more = result_facts(
            matched_count=matched_count,
            offset=request.offset,
            page_size=request.page_size,
            max_messages=request.max_messages,
        )
        refs = [f"snapshot:{snapshot_id}", f"records:{record_ordinal}"]
        if self._declared:
            refs.append(f"declared:{self._declared[0]}/{self._declared[1]}")
        if first_s and last_s:
            refs.append(f"observed:{first_s}/{last_s}")

        return EvidenceBundle(
            source_exhausted=True,
            record_errors=in_scope + unknown,
            scope_coverage_proven=covered,
            results_exhausted=results_exhausted,
            cap_has_more=cap_has_more,
            basis_refs=tuple(refs),
            declared_start=parse_instant(self._declared[0]) if self._declared else None,
            declared_end=parse_instant(self._declared[1]) if self._declared else None,
            observed_first=parse_instant(first_s) if first_s else None,
            observed_last=parse_instant(last_s) if last_s else None,
        )
