"""Gate A validation: EBC holds on a non-chat retrieval domain.

Three things this suite proves (and one it explicitly does not):

1. A Top-K retrieval that "succeeded" is NOT complete when matches were
   truncated -- the cap gate catches it.
2. A zero-hit retrieval in a scope that was declared but never indexed must
   NOT licence an ABSENT conclusion: ERC judges it INDETERMINATE, not
   SATISFIED. This is "no hits != absent", on real judgment code paths.
3. Unknown is never upgraded: a property test over all gate combinations,
   plus metamorphic weakening, keep ``complete=False`` whenever evidence is
   missing.

Contrast control: when every gate is genuinely satisfied, the same ERC judge
DOES permit ABSENT -- so EBC is not a "always say no" device.

This is a THIRD-PARTY-style test module: it imports only the public
``evidence_mcp`` API and the local adapter. It never imports chat_audit_mcp.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(HERE))

from evidence_mcp import (
    CompletenessCategory,
    EvidenceBundle,
    EvidenceRequest,
)
from evidence_mcp.conformance import (
    passing_bundle,
    run_standard_suite,
)
from evidence_mcp.erc import (
    EvidenceRequirement,
    OverallStatus,
    TimeRange,
    adapt_completeness,
    run_judgment,
)
from rag_fts5_adapter import RagFts5Adapter, build_knowledge_base

START_S = "2026-01-01T00:00:00Z"
END_S = "2026-02-01T00:00:00Z"
QUERY_RANGE = TimeRange(START_S, END_S)
SNAP = "fts5-snap-gate-a"


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _request(*, top_k: int | None = None, query: str = "budget AND decision",
             namespace: str | None = None, start_s: str = START_S,
             end_s: str = END_S) -> EvidenceRequest:
    filters: tuple[str, ...] = (f"q:{query}",)
    if namespace is not None:
        filters += (f"namespace:{namespace}",)
    return EvidenceRequest(
        start=_utc(start_s), end=_utc(end_s),
        query_filters=filters, max_messages=top_k,
    )


@pytest.fixture()
def kb(tmp_path: Path):
    """10 'decision' docs in two indexed namespaces; 'archive' is declared
    but never built -- the retrieval analogue of an un-scanned partition."""
    path = tmp_path / "kb.sqlite3"
    docs = []
    for i in range(10):
        ns = "general" if i < 7 else "eng"
        ts = f"2026-01-{10 + i:02d}T00:00:00Z"
        docs.append((f"doc-{i}", ts, ns, f"budget decision approved item {i}"))
    build_knowledge_base(path, docs)
    return path


def _full_adapter(kb: Path, **overrides) -> RagFts5Adapter:
    opts = {
        "snapshot_id": SNAP,
        "indexed_namespaces": ("general", "eng"),
        "declared_namespaces": ("general", "eng"),
        "declared_range": (START_S, END_S),
    }
    opts.update(overrides)
    return RagFts5Adapter(kb, **opts)


_ALL_DOCS = tuple(f"doc-{i}" for i in range(10))


def _absent_requirement(value: str = "decision about salary") -> EvidenceRequirement:
    return EvidenceRequirement.from_dict({
        "proposition": {
            "type": "ABSENT",
            "match": {"kind": "exact_field", "field": "text", "value": value},
            "range": {"start": START_S, "end": END_S},
        }
    })


def _judge_absent(adapter: RagFts5Adapter, request: EvidenceRequest,
                  *, pagination, parse_errors) -> tuple[OverallStatus, EvidenceBundle]:
    bundle = adapter.collect_evidence(request)
    assessment = bundle.assess()
    adapted = adapt_completeness(
        assessment,
        snapshot_id=SNAP,
        query_range=QUERY_RANGE,
        query_filters=request.query_filters,
        pagination_exhausted=pagination,
        parse_errors=parse_errors,
        basis_refs=bundle.basis_refs,
        verified_range=QUERY_RANGE,
    )
    overall, _ = run_judgment(_absent_requirement(), adapted.declaration, (), SNAP)
    return overall, bundle


# --- 1. Public conformance suite -------------------------------------------

def test_adapter_passes_public_conformance_suite(kb: Path):
    adapter = _full_adapter(kb, source_manifest=_ALL_DOCS)
    report = run_standard_suite(adapter, _request())
    assert report.ok, report.summary()
    assert len(report.failures) == 0


# --- 2. Top-K truncation is NOT completeness -------------------------------

def test_topk_truncation_is_not_complete(kb: Path):
    """10 matches but Top-K=3: the cap gate must fire, verdict not complete."""
    adapter = _full_adapter(kb, source_manifest=_ALL_DOCS)
    bundle = adapter.collect_evidence(_request(top_k=3))
    verdict = bundle.assess()

    assert bundle.results_exhausted is False
    assert bundle.cap_has_more is True
    assert verdict.complete_for_requested_scope is False
    assert verdict.completeness_category is CompletenessCategory.RESULT_LIMIT_REACHED
    assert verdict.is_truncated is True
    # basis refs carry the observable count, so the truncation is checkable
    assert any(ref.startswith("matched:") for ref in bundle.basis_refs)
    assert "matched:10" in bundle.basis_refs


def test_topk_within_match_count_can_be_complete(kb: Path):
    """Top-K >= matches with full coverage is allowed to be complete."""
    adapter = _full_adapter(kb, source_manifest=_ALL_DOCS)
    bundle = adapter.collect_evidence(_request(top_k=50))
    verdict = bundle.assess()
    assert bundle.results_exhausted is True
    assert bundle.cap_has_more is False
    assert verdict.complete_for_requested_scope is True
    assert verdict.completeness_category is CompletenessCategory.COMPLETE


# --- 3. Zero-hit != ABSENT --------------------------------------------------

def test_zero_hit_in_declared_but_unindexed_scope_is_indeterminate(kb: Path):
    """No hits in 'archive' (declared, never indexed) cannot prove ABSENT."""
    adapter = RagFts5Adapter(
        kb,
        snapshot_id=SNAP,
        indexed_namespaces=("general", "eng"),
        declared_namespaces=("general", "eng", "archive"),
        declared_range=(START_S, END_S),
    )
    overall, bundle = _judge_absent(
        adapter, _request(namespace="archive"),
        pagination=True, parse_errors=0,
    )
    assert bundle.assess().complete_for_requested_scope is False
    assert bundle.scope_coverage_proven is False
    assert bundle.source_exhausted is False
    assert overall is OverallStatus.INDETERMINATE, (
        "a miss in an un-scanned scope must never be SATISFIED/ABSENT"
    )


def test_zero_hit_in_proven_scope_can_be_absent(kb: Path):
    """Contrast control: fully indexed, exact, zero hits -> ABSENT permitted."""
    adapter = _full_adapter(kb, source_manifest=_ALL_DOCS)
    overall, bundle = _judge_absent(
        adapter, _request(query="salary AND bonus AND nonexistenttoken"),
        pagination=True, parse_errors=0,
    )
    assert bundle.assess().complete_for_requested_scope is True
    assert bundle.cap_has_more is False
    assert overall is OverallStatus.SATISFIED, (
        "when evidence is genuinely sufficient, EBC permits the ABSENT claim"
    )


def test_zero_hit_outside_declared_range_is_indeterminate(kb: Path):
    """An indexed namespace cannot prove a miss outside its declared window."""
    adapter = _full_adapter(
        kb,
        declared_range=("2026-01-10T00:00:00Z", "2026-01-20T00:00:00Z"),
        source_manifest=_ALL_DOCS,
    )
    overall, bundle = _judge_absent(
        adapter,
        _request(
            query="salary AND bonus AND nonexistenttoken",
            start_s="2026-03-01T00:00:00Z",
            end_s="2026-04-01T00:00:00Z",
        ),
        pagination=True,
        parse_errors=0,
    )
    assert bundle.scope_coverage_proven is False
    assert bundle.assess().complete_for_requested_scope is False
    assert overall is OverallStatus.INDETERMINATE


def test_declared_range_must_cover_entire_request(kb: Path):
    """Partial overlap and a request starting at the exclusive end both fail."""
    adapter = _full_adapter(
        kb,
        declared_range=("2026-01-10T00:00:00Z", "2026-01-20T00:00:00Z"),
        source_manifest=_ALL_DOCS,
    )
    for start, end in (
        ("2026-01-01T00:00:00Z", "2026-01-11T00:00:00Z"),
        ("2026-01-20T00:00:00Z", "2026-01-21T00:00:00Z"),
    ):
        bundle = adapter.collect_evidence(_request(start_s=start, end_s=end))
        assert bundle.scope_coverage_proven is False


def test_missing_declared_range_leaves_scope_unknown(kb: Path):
    """Namespace membership alone does not prove timestamp scope coverage."""
    adapter = _full_adapter(kb, declared_range=None, source_manifest=_ALL_DOCS)
    bundle = adapter.collect_evidence(_request(top_k=50))
    assert bundle.scope_coverage_proven is None
    assert bundle.assess().complete_for_requested_scope is False


# --- 3b. Document-level index lag & unknown manifest -----------------------

def test_doc_level_index_lag_blocks_complete(kb: Path):
    """Source declares 12 docs, index holds 10: namespace coverage is NOT
    proof. The lag must fail the source gate and block the ABSENT verdict."""
    lagging_manifest = tuple(f"doc-{i}" for i in range(12))
    adapter = _full_adapter(kb, source_manifest=lagging_manifest)
    overall, bundle = _judge_absent(
        adapter,
        _request(query="salary AND bonus AND nonexistenttoken"),
        pagination=True, parse_errors=0,
    )
    assert bundle.source_exhausted is False
    assert "manifest-missing:2" in bundle.basis_refs
    assert bundle.assess().complete_for_requested_scope is False
    assert overall is OverallStatus.INDETERMINATE, (
        "a miss while the index lags the source must never be SATISFIED"
    )


def test_no_manifest_means_source_unknown(kb: Path):
    """No manifest to reconcile: namespace coverage alone cannot prove the
    source gate, so it stays unknown -- and unknown never passes."""
    adapter = _full_adapter(kb)  # deliberately no source_manifest
    bundle = adapter.collect_evidence(_request(top_k=50))
    verdict = bundle.assess()
    assert bundle.source_exhausted is None
    assert verdict.complete_for_requested_scope is False
    assert verdict.completeness_category is CompletenessCategory.SOURCE_SCAN_INCOMPLETE


def test_ingestion_errors_block_satisfied_verdict(kb: Path):
    """record_errors > 0 is a semantic block, not a number: even when the
    ERC layer is fed beautified inputs, the un-complete assessment itself
    keeps coverage declared_only and the ABSENT verdict indeterminate."""
    from evidence_mcp.erc import VerificationStatus

    adapter = _full_adapter(kb, record_errors=2, source_manifest=_ALL_DOCS)
    bundle = adapter.collect_evidence(_request(top_k=50))
    verdict = bundle.assess()
    assert verdict.completeness_category is CompletenessCategory.RECORD_ERRORS
    assert verdict.complete_for_requested_scope is False

    # Deliberately inconsistent input: parse_errors=0 at the ERC layer while
    # the adapter observed 2 ingestion failures. The five-gate assessment,
    # not the caller's honesty, is what blocks the upgrade.
    adapted = adapt_completeness(
        verdict,
        snapshot_id=SNAP,
        query_range=QUERY_RANGE,
        query_filters=(),
        pagination_exhausted=True,
        parse_errors=0,
        basis_refs=bundle.basis_refs,
        verified_range=QUERY_RANGE,
    )
    assert adapted.declaration.coverage_verification.status is (
        VerificationStatus.DECLARED_ONLY
    )
    overall, _ = run_judgment(_absent_requirement(), adapted.declaration, (), SNAP)
    assert overall is OverallStatus.INDETERMINATE, (
        "ingestion errors must prevent a SATISFIED absent verdict"
    )


# --- 4. Approximate retrieval: unknown cap ---------------------------------

def test_ann_mode_cap_unknown_is_not_complete(kb: Path):
    """Approximate retriever with no exact count: cap stays unknown (None)."""
    adapter = _full_adapter(kb, ann_mode=True, source_manifest=_ALL_DOCS)
    bundle = adapter.collect_evidence(_request(top_k=3))
    verdict = bundle.assess()
    assert bundle.cap_has_more is None
    assert bundle.results_exhausted is None
    assert verdict.complete_for_requested_scope is False
    assert verdict.completeness_basis == "result_limit_unknown"


# --- 5. Hypothesis: unknown never upgraded, weakening never strengthens ----

@given(
    source=st.sampled_from([True, False, None]),
    scope=st.sampled_from([True, False, None]),
    results=st.sampled_from([True, False, None]),
    cap=st.sampled_from([True, False, None]),
    errors=st.one_of(st.just(None), st.integers(min_value=0, max_value=5)),
)
@settings(max_examples=300, deadline=None)
def test_any_unknown_or_failed_gate_forbids_complete(
    source, scope, results, cap, errors
):
    """For all 4^4*7 gate combos, complete=True only if every gate passes."""
    refs = ("conformance://ref",) if scope is True else ()
    bundle = EvidenceBundle(
        source_exhausted=source,
        record_errors=errors,
        scope_coverage_proven=scope,
        results_exhausted=results,
        cap_has_more=cap,
        basis_refs=refs,
    )
    verdict = bundle.assess()
    all_pass = (
        source is True and scope is True and results is True
        and cap is False and errors == 0
    )
    assert verdict.complete_for_requested_scope is all_pass


@given(field=st.sampled_from([
    "source_exhausted", "record_errors", "scope_coverage_proven",
    "results_exhausted", "cap_has_more",
]))
@settings(max_examples=50, deadline=None)
def test_weakening_any_gate_never_strengthens(field):
    """Dropping a passing gate to unknown can only weaken, never strengthen."""
    from dataclasses import replace

    base = passing_bundle()
    weakened = replace(base, **{field: None})
    assert weakened.assess().complete_for_requested_scope is False
    assert base.assess().complete_for_requested_scope is True


# --- 6. Top-K monotonicity property ----------------------------------------

@given(top_k=st.integers(min_value=1, max_value=20))
@settings(max_examples=60, deadline=None)
def test_topk_monotonic_wrt_match_count(top_k: int):
    """Exact counting: exhausted iff top_k >= matches, cap iff top_k < matches."""
    from rag_fts5_adapter import _result_facts

    matches = 10
    exhausted, cap = _result_facts(matches, offset=0, page_size=None, top_k=top_k)
    assert exhausted is (top_k >= matches)
    assert cap is (top_k < matches)
