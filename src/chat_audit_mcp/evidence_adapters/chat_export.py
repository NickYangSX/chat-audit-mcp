"""Reference adapter for the existing chat export link.

Thin mapping from a normalized chat export (the message shape already produced
by the bundled parsers) onto the public EvidenceBundle. Parsing logic is NOT
reimplemented: a caller supplies already-normalized records plus the existing
scan report facts. This adapter only turns those facts into a portable bundle.
"""

from __future__ import annotations

from dataclasses import dataclass

from evidence_mcp import EvidenceBundle, EvidenceRequest

from .common import (
    classification_counts,
    declared_range_covers,
    result_facts,
    scope_bounds_cover,
)


@dataclass(frozen=True)
class ChatScanFacts:
    """Facts already computed by a bundled chat parser's scan report."""

    snapshot_id: str
    eof_reached: bool
    parse_error_timestamps: tuple[str | None, ...]
    parse_error_chat_ids: tuple[str | None, ...]
    declared_coverage: tuple[str, str] | None
    first_observed_at: str | None
    last_observed_at: str | None = None


@dataclass(frozen=True)
class ChatQueryFacts:
    """Facts from one query page over the parsed source."""

    matched_count: int | None
    chat_id: str
    offset: int = 0
    page_size: int | None = None
    max_messages: int | None = None
    first_in_page: int = 0
    last_in_page: int = 0


class ChatExportAdapter:
    """EvidenceAdapter over normalized chat records + existing scan facts.

    Constructed from facts already computed by the chat pipeline (scan report
    plus one query page). ``collect_evidence`` maps them to a portable bundle;
    it never parses a file and imports no chat-audit-mcp internals beyond the
    shared pure helpers in this package. An adapter that lacks a full match
    count passes ``matched_count=None`` and gets unknown result gates.
    """

    def __init__(self, scan: ChatScanFacts, query: ChatQueryFacts) -> None:
        self._scan = scan
        self._query = query

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        scan, query = self._scan, self._query
        start, end = request.start, request.end

        in_scope, _out, unknown = classification_counts(
            list(scan.parse_error_timestamps),
            [],
            [],
            start,
            end,
        )
        results_exhausted, cap_has_more = result_facts(
            matched_count=query.matched_count,
            offset=query.offset,
            page_size=query.page_size,
            max_messages=query.max_messages,
        )
        covered = (
            declared_range_covers(scan.declared_coverage, start, end)
            and scope_bounds_cover(
                scan.first_observed_at, scan.last_observed_at, start, end
            )
        )
        basis_refs = [
            f"snapshot:{scan.snapshot_id}",
            f"chat:{query.chat_id}",
        ]
        if query.matched_count is not None:
            basis_refs.append(f"matched:{query.matched_count}")
            basis_refs.append(f"page:{query.first_in_page}:{query.last_in_page}")
        if scan.declared_coverage is not None:
            basis_refs.append(
                f"declared:{scan.declared_coverage[0]}/{scan.declared_coverage[1]}"
            )
        return EvidenceBundle(
            source_exhausted=scan.eof_reached,
            record_errors=in_scope + unknown,
            scope_coverage_proven=covered,
            results_exhausted=results_exhausted,
            cap_has_more=cap_has_more,
            basis_refs=tuple(basis_refs),
        )
