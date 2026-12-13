"""Pure, source-neutral helpers shared by the reference adapters.

No parsing, no I/O, no chat-domain concepts. These mirror the arithmetic in
``server.py`` so an adapter can turn observed counts into the two result gate
facts without inventing data. A streaming adapter that lacks a full match count
must pass ``matched_count=None`` and get unknown, never zero.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def parse_instant(value: str) -> datetime:
    """Parse an RFC3339 timestamp to an aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def result_facts(
    *,
    matched_count: int | None,
    offset: int,
    page_size: int | None,
    max_messages: int | None,
) -> tuple[bool | None, bool | None]:
    """Return ``(results_exhausted, cap_has_more)`` from observed counts.

    Mirrors ``server.py``::

        page_end = min(offset + page_size, max_messages, matched_count)
        has_more = page_end < matched_count
        cap_reached = has_more and page_end >= max_messages

    ``results_exhausted = not has_more``. If the source cannot provide a full
    ``matched_count`` (e.g. a stream), both facts are unknown: the adapter must
    not fabricate a count to satisfy the type.
    """
    if matched_count is None:
        return None, None
    if page_size is None:
        page_size = matched_count
    if max_messages is None:
        max_messages = matched_count
    page_end = min(offset + page_size, max_messages, matched_count)
    has_more = page_end < matched_count
    cap_reached = has_more and page_end >= max_messages
    return (not has_more, cap_reached)


def within_request(instant: str, start: datetime, end: datetime) -> bool:
    """Half-open membership test on RFC3339 strings."""
    parsed = parse_instant(instant)
    return start <= parsed < end


def scope_bounds_cover(
    first: str | None,
    last: str | None,
    start: datetime,
    end: datetime,
) -> bool:
    """Observed first/last bound the whole request interval.

    This is boundary evidence only; an adapter must NOT set
    ``scope_coverage_proven=True`` from bounds alone. Use it as one input to a
    coverage decision that also has a checkable basis (declared range + scan).
    """
    if first is None or last is None:
        return False
    return parse_instant(first) <= start and parse_instant(last) >= end


def declared_range_covers(
    declared: tuple[str, str] | None,
    start: datetime,
    end: datetime,
) -> bool:
    if declared is None:
        return False
    return parse_instant(declared[0]) <= start and parse_instant(declared[1]) >= end


def classification_counts(
    error_timestamps: list[str | None],
    in_scope_errors: list[str],
    scope_unknown_errors: list[str],
    start: datetime,
    end: datetime,
) -> tuple[int, int, int]:
    """Classify parse errors into in-scope / out-of-scope / scope-unknown.

    Mirrors ``server._classify_parse_errors``. A timestamp that cannot be
    placed in the request is scope-unknown and must still block completeness.
    """
    in_scope = len(in_scope_errors)
    unknown = len(scope_unknown_errors)
    out_of_scope = 0
    for ts in error_timestamps:
        if ts is None:
            unknown += 1
        elif within_request(ts, start, end):
            in_scope += 1
        else:
            out_of_scope += 1
    return in_scope, out_of_scope, unknown


def as_utc(value: str) -> datetime:
    return parse_instant(value)


def jsonable(value: Any) -> Any:
    """Return a value safe to embed in a basis-ref string (no raw bodies)."""
    return str(value)
