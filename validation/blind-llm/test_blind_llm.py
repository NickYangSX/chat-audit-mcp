"""Blind-LLM validation: can an isolated implementer build an adapter from
the public docs alone?

What this suite pins (recorded with procedure and limitations in README.md):

1. The archived run-1 adapter passes the public conformance suite 32/32 —
   the claim in its REPORT.md is reproduced, not trusted.
2. Its gate facts are honest against the fixture's recorded ground truth
   (one corrupt line counted, half-open boundary excluded, observed bounds
   exact).
3. It is deterministic across calls.
4. The honest verdict is PARTIAL (record_errors), not a laundered COMPLETE.

Third-party-style: imports only the public ``evidence_mcp`` API and the
archived run-1 adapter. It never imports ``chat_audit_mcp``.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(HERE / "run1"))

from evidence_mcp import CompletenessCategory, EvidenceRequest
from evidence_mcp.conformance import run_standard_suite

from blind_adapter import BlindChatExportAdapter

FIXTURE = HERE / "messages.jsonl"


def make_adapter() -> BlindChatExportAdapter:
    return BlindChatExportAdapter(str(FIXTURE))


REQUEST = EvidenceRequest(
    start=datetime(2026, 3, 5, tzinfo=timezone.utc),
    end=datetime(2026, 3, 20, tzinfo=timezone.utc),
)

# Fixture ground truth (verified at generation time, 2026-12-27):
# 20 lines = 16 valid in-range + 1 corrupt (line 6) + 3 outside
# (one before, one exactly at the end boundary 2026-03-20T00:00:00Z,
# one after). First in-range 2026-03-06T10:00:00Z, last 2026-03-19T23:59:59Z.
GROUND_TRUTH = {
    "valid_in_range": 16,
    "corrupt": 1,
    "outside": 3,
}


def test_run1_adapter_passes_public_suite() -> None:
    adapter = make_adapter()
    report = run_standard_suite(adapter)
    assert report.ok, report.summary()
    assert "32/32" in report.summary()


def test_run1_gate_facts_match_fixture_ground_truth() -> None:
    bundle = make_adapter().collect_evidence(REQUEST)
    # The one corrupt line is counted, not silently dropped.
    assert bundle.record_errors == GROUND_TRUTH["corrupt"]
    # Full file scan reached EOF; no pagination left.
    assert bundle.source_exhausted is True
    assert bundle.results_exhausted is True
    # No cap was applied; the adapter affirms no cap omission. (Ambiguity
    # note 4 in run1/REPORT.md: whether this should be False or None is a
    # genuine doc gap; the implementer chose False, which the suite accepts.)
    assert bundle.cap_has_more is False
    # Coverage honestly unknown: the corrupt line's timestamp is
    # unrecoverable, so whether it was in-scope cannot be determined.
    assert bundle.scope_coverage_proven is None


def test_run1_half_open_boundary_and_observed_bounds() -> None:
    bundle = make_adapter().collect_evidence(REQUEST)
    # The record exactly at 2026-03-20T00:00:00Z is excluded ([start, end)).
    assert bundle.observed_first == datetime(2026, 3, 6, 10, 0, tzinfo=timezone.utc)
    assert bundle.observed_last == datetime(2026, 3, 19, 23, 59, 59, tzinfo=timezone.utc)


def test_run1_verdict_is_honest_partial() -> None:
    bundle = make_adapter().collect_evidence(REQUEST)
    verdict = bundle.assess()
    assert verdict.completeness_category is CompletenessCategory.RECORD_ERRORS
    assert verdict.complete_for_requested_scope is False


def test_run1_deterministic_across_calls() -> None:
    adapter = make_adapter()
    assert adapter.collect_evidence(REQUEST) == adapter.collect_evidence(REQUEST)


def test_run1_refs_name_the_scan_and_the_corrupt_line() -> None:
    bundle = make_adapter().collect_evidence(REQUEST)
    refs = " ".join(bundle.basis_refs)
    assert "full-scan" in refs
    assert "line-6" in refs
