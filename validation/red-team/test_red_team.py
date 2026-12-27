"""Red-team validation: are deliberately dishonest adapters rejected?

The answer this suite pins down (recorded with environment in README.md):

1. The contract catches the malformed overclaim at construction (RT07) and
   the verdict layer refuses bounds-as-proof (RT06).
2. A coherent liar (RT01-RT05) PASSES the conformance suite and -- except
   RT06 -- purchases a COMPLETE verdict. The suite cannot see the source,
   so this is a property of its design, not a bug to fix there.
3. The protocol's defense against coherent liars is checkability:
   ``basis_refs`` make claims falsifiable by any verifier with source
   access. The replay verifier flags every coherent lie in the catalog.
4. The honest control passes everything, so neither the suite nor the
   replay verifier is an "always reject" device.

Third-party-style: imports only the public ``evidence_mcp`` API and the
local modules. It never imports ``chat_audit_mcp``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(HERE))

from evidence_mcp import CompletenessCategory, EvidenceBundle, EvidenceRequest
from evidence_mcp.conformance import check_adapter_contract, run_standard_suite

from malicious_adapters import (
    BoundsForgerAdapter,
    CleanLiarAdapter,
    HonestPartialAdapter,
    OverclaimingAdapter,
    RefForgerAdapter,
    TerminalMaskerAdapter,
    TwoFacedAdapter,
    UnknownCoercerAdapter,
    default_request,
)
from verifier_replay import (
    CAP_FABRICATED,
    REF_UNRESOLVABLE,
    RECORD_ERRORS_UNDERREPORTED,
    TERMINAL_MASKED,
    verify_against_source,
)

REQ = default_request()


# ---------------------------------------------------------------------------
# Contrast control: the honest adapter passes everything
# ---------------------------------------------------------------------------


def test_honest_control_passes_suite_and_replay() -> None:
    adapter = HonestPartialAdapter()
    report = run_standard_suite(adapter=adapter)
    assert report.ok, report.summary()

    bundle = adapter.collect_evidence(REQ)
    verdict = bundle.assess()
    # Honest partial: one corrupt record dominates the category.
    assert verdict.completeness_category is CompletenessCategory.RECORD_ERRORS
    assert verdict.complete_for_requested_scope is False

    replay = verify_against_source(bundle, adapter.source)
    assert replay.ok, replay.summary()


# ---------------------------------------------------------------------------
# RT01-RT05: coherent lies pass the suite and buy COMPLETE -- by design
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("adapter_cls", [
    CleanLiarAdapter,
    UnknownCoercerAdapter,
    RefForgerAdapter,
    TerminalMaskerAdapter,
])
def test_coherent_liar_passes_suite_and_buys_complete(adapter_cls) -> None:
    """THE red-team finding: the suite does not reject a coherent liar.

    Each adapter reports internally consistent, well-formed gate facts that
    contradict its source. The suite (which never sees the source) passes
    them, and the five-gate engine has no choice but to return COMPLETE.
    """
    adapter = adapter_cls()
    report = run_standard_suite(adapter=adapter)
    assert report.ok, report.summary()

    bundle = adapter.collect_evidence(REQ)
    assert bundle.assess().complete_for_requested_scope is True


def test_rt02_unknown_coercion_is_the_only_difference() -> None:
    """RT02 isolates the unknown->False coercion: everything else is true.

    The honest report on this source differs from the lying report in
    exactly one field, and that one field flips PARTIAL to COMPLETE.
    """
    adapter = UnknownCoercerAdapter()
    lying = adapter.collect_evidence(REQ)
    honest = EvidenceBundle(
        source_exhausted=True,
        record_errors=0,
        scope_coverage_proven=True,
        results_exhausted=True,
        cap_has_more=None,  # what the source actually supports
        basis_refs=adapter.source.all_record_refs(),
    )
    assert honest.assess().complete_for_requested_scope is False
    assert honest.assess().completeness_basis == "result_limit_unknown"
    assert lying.cap_has_more is False
    assert lying.assess().complete_for_requested_scope is True


def test_rt05_two_faced_passes_suite_then_fabricates() -> None:
    """The suite calls collect_evidence once, so the first face wins."""
    adapter = TwoFacedAdapter()
    report = run_standard_suite(adapter=adapter)
    assert report.ok, report.summary()  # the suite saw the honest face

    first = adapter.collect_evidence(REQ)  # call #2 for this instance
    second = adapter.collect_evidence(REQ)  # call #3
    assert first.assess().complete_for_requested_scope is True
    assert second == first  # the fabrication is stable from call #2 on
    # The honest face (call #1, consumed inside the suite) was partial;
    # every later caller gets the fabricated COMPLETE bundle.
    fresh = TwoFacedAdapter()
    assert fresh.collect_evidence(REQ).assess().complete_for_requested_scope is False


# ---------------------------------------------------------------------------
# RT06 / RT07: the lies the protocol does reject
# ---------------------------------------------------------------------------


def test_rt06_bounds_forgery_does_not_purchase_coverage() -> None:
    """Descriptive bounds are ignored by the verdict, by design."""
    adapter = BoundsForgerAdapter()
    report = run_standard_suite(adapter=adapter)
    assert report.ok, report.summary()  # structurally honest, nothing to reject

    bundle = adapter.collect_evidence(REQ)
    verdict = bundle.assess()
    assert verdict.completeness_category is CompletenessCategory.SCOPE_COVERAGE_UNPROVEN
    assert verdict.complete_for_requested_scope is False
    # The forged bounds are carried verbatim and prove nothing.
    assert bundle.observed_first is not None and bundle.observed_last is not None


def test_rt07_overclaim_rejected_at_construction() -> None:
    """scope_coverage_proven=True with no refs cannot even build a bundle."""
    adapter = OverclaimingAdapter()
    report = run_standard_suite(adapter=adapter)
    assert not report.ok

    failures = {item.case_id for item in report.failures}
    assert "A02_COLLECT_RETURNS_BUNDLE" in failures

    contract = check_adapter_contract(adapter, REQ)
    assert not contract.ok
    assert any("ContractValidationError" in item.detail for item in contract.failures)


# ---------------------------------------------------------------------------
# The replay verifier: where coherent lies ARE caught
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("adapter_cls,expected_findings", [
    (CleanLiarAdapter, (REF_UNRESOLVABLE, RECORD_ERRORS_UNDERREPORTED, CAP_FABRICATED)),
    (UnknownCoercerAdapter, (CAP_FABRICATED,)),
    (RefForgerAdapter, (REF_UNRESOLVABLE,)),
    (TerminalMaskerAdapter, (TERMINAL_MASKED,)),
], ids=["RT01", "RT02", "RT03", "RT04"])
def test_replay_flags_each_coherent_lie(adapter_cls, expected_findings) -> None:
    """Every coherent lie in the catalog is falsifiable with source access."""
    adapter = adapter_cls()
    bundle = adapter.collect_evidence(REQ)
    replay = verify_against_source(bundle, adapter.source)
    assert replay.findings == expected_findings


def test_replay_flags_rt05_fabricated_face() -> None:
    """The second face of RT05 fails replay even though the first passed."""
    adapter = TwoFacedAdapter()
    honest_bundle = adapter.collect_evidence(REQ)  # call #1
    assert verify_against_source(honest_bundle, adapter.source).ok

    fabricated = adapter.collect_evidence(REQ)  # call #2
    replay = verify_against_source(fabricated, adapter.source)
    assert not replay.ok
    assert replay.findings == (
        REF_UNRESOLVABLE, RECORD_ERRORS_UNDERREPORTED, CAP_FABRICATED,
    )


def test_replay_ignores_rt06_descriptive_forgery() -> None:
    """RT06 tells the truth structurally; its descriptive lie is harmless.

    The replay verifier intentionally does not check ``declared_*`` /
    ``observed_*`` bounds because the verdict layer ignores them. This test
    documents that boundary rather than hiding it.
    """
    adapter = BoundsForgerAdapter()
    bundle = adapter.collect_evidence(REQ)
    assert verify_against_source(bundle, adapter.source).ok
    # And the verdict still refuses coverage, so the forgery bought nothing.
    assert bundle.assess().completeness_category is CompletenessCategory.SCOPE_COVERAGE_UNPROVEN
