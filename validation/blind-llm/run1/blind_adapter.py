"""Blind third-party adapter for a JSONL chat export.

Implements the portable evidence contract (evidence-mcp 0.1.0) using only
the public ``evidence_mcp`` API and the standard library. It maps the facts
obtainable from a plain JSONL file onto the five gate facts, preserving
``None`` for anything the file cannot tell us.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Optional

from evidence_mcp import EvidenceBundle, EvidenceRequest


def _parse_ts(value: str) -> Optional[datetime]:
    """Parse an RFC 3339 UTC instant; return None if unparseable."""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if dt.tzinfo is None:
        # A naive timestamp is ambiguous; treat as UTC (file docs say UTC).
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class BlindChatExportAdapter:
    """Answers `what evidence was actually obtained?` for a JSONL export.

    Single-pass, full-file scan of the JSONL. The five gates are mapped as:

    - ``source_exhausted``: True iff the file was read to EOF (a local file
      scan reaches a defined end, so this is a real observation).
    - ``record_errors``: count of lines in the file that are not valid
      ``{"ts", "sender", "text"}`` records. A corrupt line whose timestamp
      cannot be recovered is counted as *relevant*, because we cannot prove
      it lies outside the requested window.
    - ``scope_coverage_proven``: None unless every fact needed to prove the
      requested [start, end) window was seen is known. One unparseable line
      between in-window records makes that unknowable, so the claim stays
      unknown (never downgraded to a fake passing value).
    - ``results_exhausted``: True — the scan examined every line; there is no
      pagination left.
    - ``cap_has_more``: False — no result cap was applied, so omission by a
      cap is affirmatively ruled out.
    """

    def __init__(self, jsonl_path: Optional[str] = None):
        if jsonl_path is None:
            jsonl_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "messages.jsonl"
            )
        self.jsonl_path = jsonl_path

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        records = []          # (ts, line_no) for well-formed records
        corrupt_lines = []    # line numbers of unparseable/invalid lines
        read_to_eof = False

        with open(self.jsonl_path, "r", encoding="utf-8") as fh:
            line_no = 0
            for raw in fh:
                line_no += 1
                stripped = raw.strip()
                if not stripped:
                    continue  # blank lines carry no record content
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError:
                    corrupt_lines.append(line_no)
                    continue
                if not isinstance(obj, dict):
                    corrupt_lines.append(line_no)
                    continue
                ts = _parse_ts(obj.get("ts", ""))
                if (
                    ts is None
                    or not isinstance(obj.get("sender"), str)
                    or not isinstance(obj.get("text"), str)
                ):
                    corrupt_lines.append(line_no)
                    continue
                records.append((ts, line_no))
            read_to_eof = True  # the for-loop only ends at EOF

        start = request.start.astimezone(timezone.utc)
        end = request.end.astimezone(timezone.utc)

        in_scope = [ts for ts, _ in records if start <= ts < end]
        observed_first = in_scope[0] if in_scope else None
        observed_last = in_scope[-1] if in_scope else None

        # Can the corrupt lines be proven out of scope? If any corrupt line
        # has no recoverable timestamp, it might belong to the requested
        # window, so scope coverage is unknowable, not proven.
        corrupt_in_scope_or_unknown = bool(corrupt_lines)

        scope_proven = None
        basis_refs = (
            "messages.jsonl:full-scan:lines-1-%d" % line_no,
        ) + tuple(
            "messages.jsonl:line-%d:unparseable" % n for n in corrupt_lines
        )
        if not corrupt_in_scope_or_unknown and in_scope:
            # Every line was parsed and we saw the whole file; the window is
            # bracketed by observed records (still conservative: we require
            # at least one in-scope record to anchor the claim).
            scope_proven = True

        return EvidenceBundle(
            source_exhausted=True if read_to_eof else None,
            record_errors=len(corrupt_lines),
            scope_coverage_proven=scope_proven,
            results_exhausted=True if read_to_eof else None,
            cap_has_more=False,
            basis_refs=basis_refs,
            declared_start=None,   # a raw JSONL declares no coverage bounds
            declared_end=None,
            observed_first=observed_first,
            observed_last=observed_last,
        )
