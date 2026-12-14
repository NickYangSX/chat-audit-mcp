"""SQLite FTS5 retrieval adapter for stage-4 cross-domain validation.

This is a THIRD-PARTY-STYLE adapter: it imports only the public ``evidence_mcp``
API plus the Python standard library. It does not import ``chat_audit_mcp``,
does not touch ``evidence_mcp`` internals, and needs no changes to either
published package.

The point of this module is semantic, not productional: it shows that a
retrieval system must not turn a Top-K miss into an ABSENT conclusion, and must
not confuse "the Top-K search finished" with "the knowledge base was
exhausted". Every gate fact below is derived from an observable retrieval
fact; unknown facts stay ``None`` and are never coerced to ``False``/``0``.

Query contract (carried in ``EvidenceRequest.query_filters``):
  * ``"q:<fts5 expression>"`` -- the retrieval query (default ``budget AND decision``)
  * ``"namespace:<name>"``   -- an optional namespace/partition filter
  ``EvidenceRequest.max_messages`` is the Top-K cap; ``start``/``end`` bound
  document timestamps. This mapping reuses the request's existing fields
  rather than inventing a new public type.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evidence_mcp import EvidenceBundle, EvidenceRequest

DEFAULT_QUERY = "budget AND decision"


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return parsed.astimezone(UTC)


def _fmt_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _result_facts(
    matched_count: int | None,
    offset: int,
    page_size: int | None,
    top_k: int | None,
) -> tuple[bool | None, bool | None]:
    """Mirror ``server.py`` page/cap arithmetic without importing the main pkg.

    ``results_exhausted`` and ``cap_has_more`` have opposite polarities. A
    streaming/approximate retriever that cannot count all matches passes
    ``matched_count=None`` and gets ``(None, None)`` -- unknown, never zero.
    """
    if matched_count is None:
        return None, None
    if page_size is None:
        page_size = matched_count
    if top_k is None:
        top_k = matched_count
    page_end = min(offset + page_size, top_k, matched_count)
    has_more = page_end < matched_count
    cap_reached = has_more and page_end >= top_k
    return (not has_more, cap_reached)


def _decode_filters(query_filters: tuple[Any, ...]) -> tuple[str, str | None]:
    query = DEFAULT_QUERY
    namespace: str | None = None
    for item in query_filters:
        if not isinstance(item, str):
            continue
        if item.startswith("namespace:"):
            namespace = item.split(":", 1)[1] or None
        elif item.startswith("q:"):
            query = item.split(":", 1)[1] or DEFAULT_QUERY
    return query, namespace


def build_knowledge_base(path: Path, documents: Iterable[tuple[str, str, str, str]]) -> None:
    """Create a reproducible FTS5 knowledge base.

    ``documents`` yields ``(doc_id, timestamp_z, namespace, text)``. Timestamps
    are stored as fixed-width UTC ``Z`` strings so lexical order equals time
    order, and namespace/doc_id are UNINDEXED columns retained for filtering
    and basis references.
    """
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("DROP TABLE IF EXISTS docs")
        conn.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "text, doc_id UNINDEXED, timestamp UNINDEXED, namespace UNINDEXED)"
        )
        conn.executemany(
            "INSERT INTO docs(text, doc_id, timestamp, namespace) VALUES (?,?,?,?)",
            [(text, doc_id, ts, ns) for doc_id, ts, ns, text in documents],
        )
        conn.commit()
    finally:
        conn.close()


class RagFts5Adapter:
    """An EvidenceAdapter over an FTS5 index with honest completeness gates.

    ``indexed_namespaces`` is what the index actually covers;
    ``declared_namespaces`` is what the knowledge base claims to own. Their
    difference is the retrieval analogue of an un-scanned source: if a
    declared namespace was never indexed, a miss there is not evidence of
    absence. ``ann_mode`` simulates approximate retrieval that cannot return
    an exact total match count (the cap state then stays unknown).

    ``declared_range`` is the half-open timestamp interval the index declares
    it covers. It must contain the full requested interval before the scope
    gate can pass; a missing range leaves that gate unknown.

    ``source_manifest`` is the set of document ids the SOURCE side declares
    (an ingestion manifest; a watermark is the same idea with different
    units). It is compared against the ids actually present in the index, so
    document-level lag — new documents in the source that never made it into
    the index — is caught even when every declared namespace is indexed.
    Crucially, a ``None`` manifest means the comparison cannot be made, and
    namespace coverage alone must NOT be read as proof: ``source_exhausted``
    stays unknown rather than silently passing.
    """

    def __init__(
        self,
        db_path: Path,
        *,
        snapshot_id: str,
        indexed_namespaces: Iterable[str],
        declared_namespaces: Iterable[str],
        record_errors: int = 0,
        ann_mode: bool = False,
        declared_range: tuple[str, str] | None = None,
        source_manifest: Iterable[str] | None = None,
    ) -> None:
        self._db_path = Path(db_path)
        self._snapshot_id = snapshot_id
        self._indexed = frozenset(indexed_namespaces)
        self._declared = frozenset(declared_namespaces)
        self._record_errors = record_errors
        self._ann_mode = ann_mode
        self._declared_range = declared_range
        self._source_manifest = (
            frozenset(source_manifest) if source_manifest is not None else None
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        query, namespace = _decode_filters(request.query_filters)
        start, end = request.start, request.end
        top_k = request.max_messages
        declared_start = (
            _parse_utc(self._declared_range[0]) if self._declared_range else None
        )
        declared_end = (
            _parse_utc(self._declared_range[1]) if self._declared_range else None
        )

        where = ["docs MATCH ?"]
        params: list[Any] = [query]
        if namespace is not None:
            where.append("namespace = ?")
            params.append(namespace)
        where.append("timestamp >= ?")
        where.append("timestamp < ?")
        params.extend([_fmt_utc(start), _fmt_utc(end)])
        clause = " AND ".join(where)

        conn = sqlite3.connect(str(self._db_path))
        try:
            rows = conn.execute(
                f"SELECT doc_id, timestamp, namespace FROM docs WHERE {clause} "
                "ORDER BY rowid",
                params,
            ).fetchall()
            matched_count: int | None
            if self._ann_mode:
                matched_count = None
            else:
                matched_count = conn.execute(
                    f"SELECT COUNT(*) FROM docs WHERE {clause}", params
                ).fetchone()[0]
            indexed_doc_ids = {
                row[0] for row in conn.execute("SELECT doc_id FROM docs")
            }
        finally:
            conn.close()

        # Gate 1, namespace level: a declared-but-unindexed namespace is a
        # confirmed un-scanned source and fails outright.
        namespace_ok = self._declared.issubset(self._indexed)
        # Gate 1, document level: compare the source-declared manifest with
        # the ids the index actually holds. No manifest means the comparison
        # cannot be made -- namespace coverage alone must not pass the gate.
        manifest_missing: frozenset[str] | None = None
        if not namespace_ok:
            source_exhausted: bool | None = False
        elif self._source_manifest is None:
            source_exhausted = None
        else:
            manifest_missing = self._source_manifest - indexed_doc_ids
            source_exhausted = not manifest_missing

        # Gate 3: require both namespace coverage and a declared time range
        # containing the entire half-open request. A known range mismatch is
        # false; without a range, coverage is unknown rather than assumed.
        if namespace is None:
            namespace_ok = self._declared.issubset(self._indexed)
        else:
            namespace_ok = namespace in self._indexed
        if not namespace_ok:
            scope_ok: bool | None = False
        elif declared_start is None or declared_end is None:
            scope_ok = None
        else:
            scope_ok = declared_start <= start and end <= declared_end

        # Gates 4 & 5: Top-K truncation arithmetic from an observable count.
        results_exhausted, cap_has_more = _result_facts(
            matched_count=matched_count,
            offset=request.offset,
            page_size=request.page_size,
            top_k=top_k,
        )

        refs = [
            f"fts5-snapshot:{self._snapshot_id}",
            f"indexed:{','.join(sorted(self._indexed)) or 'none'}",
        ]
        if self._declared:
            refs.append(f"declared:{','.join(sorted(self._declared))}")
        if declared_start is not None and declared_end is not None:
            refs.append(
                "declared-range:"
                f"{_fmt_utc(declared_start)}..{_fmt_utc(declared_end)}"
            )
        if matched_count is not None:
            refs.append(f"matched:{matched_count}")
        if namespace is not None:
            refs.append(f"namespace:{namespace}")
        # Manifest reconciliation is checkable: counts, plus the exact number
        # of source-declared documents the index is missing.
        if self._source_manifest is not None:
            refs.append(f"manifest:{len(self._source_manifest)}")
            refs.append(f"indexed-docs:{len(indexed_doc_ids)}")
            if manifest_missing:
                refs.append(f"manifest-missing:{len(manifest_missing)}")

        stamps = [row[1] for row in rows]
        observed_first = min(stamps) if stamps else None
        observed_last = max(stamps) if stamps else None

        return EvidenceBundle(
            source_exhausted=source_exhausted,
            record_errors=self._record_errors,
            scope_coverage_proven=scope_ok,
            results_exhausted=results_exhausted,
            cap_has_more=cap_has_more,
            basis_refs=tuple(refs),
            declared_start=declared_start,
            declared_end=declared_end,
            observed_first=_parse_utc(observed_first) if observed_first else None,
            observed_last=_parse_utc(observed_last) if observed_last else None,
        )


__all__ = ["DEFAULT_QUERY", "RagFts5Adapter", "build_knowledge_base"]
