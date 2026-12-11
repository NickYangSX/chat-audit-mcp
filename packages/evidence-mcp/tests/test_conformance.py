"""Stage 3.3: public conformance suite tests and independent-path proof."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# Everything below imports from the PUBLIC namespace only. No chat_audit_mcp,
# no private module paths -- this is the third-party acceptance path.
from evidence_mcp import (  # noqa: E402
    CompletenessCategory,
    ContractValidationError,
    EvidenceBundle,
    EvidenceRequest,
)
from evidence_mcp import conformance as cf  # noqa: E402


class TestSuiteSelfConsistency:
    """The reference implementation must satisfy its own public standard."""

    def test_all_standard_tracks_pass(self):
        report = cf.run_standard_suite()
        assert report.ok, report.summary()
        assert len(report.failures) == 0

    def test_report_predicates_and_summary(self):
        report = cf.run_standard_suite()
        assert report.ok is True
        assert report.failures == ()
        assert report.summary().startswith("PASS")
        assert cf.SUITE_VERSION in report.summary()

    def test_report_add_combines_tracks(self):
        combined = cf.assess_gate_matrix() + cf.terminal_matrix()
        assert combined.ok
        assert {item.track for item in combined.results} == {
            cf.TRACK_GATE,
            cf.TRACK_TERMINAL,
        }


class TestGateMatrix:
    def test_matrix_covers_eleven_scenarios_across_tracks(self):
        gate_ids = {case.id for case in cf.gate_matrix()}
        coverage_ids = {item.case_id for item in cf.coverage_semantics().results}
        terminal_ids = {item.case_id for item in cf.terminal_matrix().results}
        all_ids = gate_ids | coverage_ids | terminal_ids
        for expected in (
            cf.G01_ALL_GATES_PASS, cf.G02_EOF_NOT_REACHED, cf.G03_RECORD_ERRORS,
            cf.G04_SCOPE_UNPROVEN, cf.G05_PAGINATION_OPEN, cf.G06_CAP_CONFIRMED,
            cf.G07_CAP_UNKNOWN, cf.G08_BOUNDS_ALONE, cf.G09_CAP_AT_LIMIT_NO_EXTRA,
            cf.G10_FETCH_FAILED, cf.G11_ACCESS_DENIED,
        ):
            assert expected in all_ids, f"scenario {expected} missing from matrix"

    def test_each_gate_case_maps_to_expected_category(self):
        for case in cf.gate_matrix():
            actual = case.bundle.assess()
            assert actual.completeness_category is case.expected_category, case.id
            assert actual.complete_for_requested_scope is case.expected_complete, case.id
            if case.expected_basis is not None:
                assert actual.completeness_basis == case.expected_basis, case.id

    @pytest.mark.parametrize(
        ("field", "value", "category"),
        [
            ("source_exhausted", False, CompletenessCategory.SOURCE_SCAN_INCOMPLETE),
            ("record_errors", 2, CompletenessCategory.RECORD_ERRORS),
            ("scope_coverage_proven", False, CompletenessCategory.SCOPE_COVERAGE_UNPROVEN),
            ("results_exhausted", False, CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED),
            ("cap_has_more", True, CompletenessCategory.RESULT_LIMIT_REACHED),
            ("cap_has_more", None, CompletenessCategory.RESULT_LIMIT_REACHED),
        ],
    )
    def test_single_failed_gate_downgrades(self, field, value, category):
        bundle = cf.passing_bundle(**{field: value})
        assert bundle.assess().completeness_category is category


class TestCoverageSemanticsTracks:
    """Prove structural validation is not mistaken for semantic verification."""

    def test_bundle_assess_ignores_verified_range(self):
        # Documenting the boundary: assess has no notion of verified_range.
        bundle = cf.passing_bundle(
            declared_start=cf.QUERY_START,
            declared_end=cf.QUERY_END,
        )
        assert bundle.assess().completeness_category is CompletenessCategory.COMPLETE
        assert not hasattr(bundle, "verified_range")

    def test_empty_basis_refs_coverage_claim_rejected(self):
        with pytest.raises(ContractValidationError, match="basis_refs"):
            cf.passing_bundle(scope_coverage_proven=True, basis_refs=())

    def test_coverage_semantics_track_passes(self):
        report = cf.coverage_semantics()
        assert report.ok, report.summary()

    def test_terminal_track_passes(self):
        report = cf.terminal_matrix()
        assert report.ok, report.summary()


class TestMetamorphicRules:
    """Three hard promises: unknown, monotonicity, irrelevant evidence."""

    def test_metamorphic_track_passes(self):
        report = cf.metamorphic_checks()
        assert report.ok, report.summary()

    def test_unknown_cap_not_treated_as_confirmed(self):
        confirmed = cf.passing_bundle(cap_has_more=True).assess()
        unknown = cf.passing_bundle(cap_has_more=None).assess()
        assert confirmed.completeness_category == unknown.completeness_category
        assert confirmed.completeness_basis != unknown.completeness_basis
        assert unknown.completeness_basis == "result_limit_unknown"

    def test_removing_evidence_never_strengthens(self):
        strong = cf.passing_bundle().assess()
        for field in (
            "source_exhausted", "record_errors", "scope_coverage_proven",
            "results_exhausted", "cap_has_more",
        ):
            from dataclasses import replace

            weak = replace(cf.passing_bundle(), **{field: None}).assess()
            assert weak.complete_for_requested_scope is False, field
            assert cf._strength(weak) <= cf._strength(strong), field

    def test_irrelevant_bounds_do_not_change_verdict(self):
        base = cf.passing_bundle().assess()
        enriched = cf.passing_bundle(
            declared_start=cf.QUERY_START,
            declared_end=cf.QUERY_END,
            observed_first=cf.QUERY_START,
            observed_last=cf.QUERY_END,
        ).assess()
        assert enriched.completeness_category is base.completeness_category


# ---------------------------------------------------------------------------
# Independent implementation: an adapter that imports ONLY evidence_mcp.
# It never sees chat_audit_mcp internals, yet passes the public suite.
# ---------------------------------------------------------------------------


class IndependentJsonlAdapter:
    """Third-party adapter built purely on the public contract."""

    def __init__(self, bundle: EvidenceBundle):
        self._bundle = bundle

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        # A real adapter would parse a JSONL file here. The contract only asks
        # that it returns a source-neutral EvidenceBundle for the request.
        return self._bundle


class TestIndependentImplementation:
    def test_public_only_adapter_passes_contract(self):
        adapter = IndependentJsonlAdapter(cf.passing_bundle())
        report = cf.check_adapter_contract(adapter, cf.default_request())
        assert report.ok, report.summary()
        assert {item.track for item in report.results} == {cf.TRACK_ADAPTER}

    def test_standard_suite_with_adapter(self):
        adapter = IndependentJsonlAdapter(cf.passing_bundle())
        report = cf.run_standard_suite(adapter, cf.default_request())
        assert report.ok, report.summary()
        assert cf.TRACK_ADAPTER in {item.track for item in report.results}

    def test_adapter_with_unknowns_passes(self):
        bundle = cf.passing_bundle(cap_has_more=None, record_errors=None)
        adapter = IndependentJsonlAdapter(bundle)
        report = cf.check_adapter_contract(adapter)
        assert report.ok, report.summary()

    def test_third_party_can_build_bundle_from_public_api(self):
        # Construct without passing_bundle helper: pure public dataclass.
        bundle = EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=("my-snapshot:0:10",),
        )
        assert bundle.assess().complete_for_requested_scope is True


class TestSuiteCatchesBadAdapters:
    """Negative proof: a broken adapter must fail, not rubber-stamp."""

    def test_missing_collect_method_fails(self):
        class NotAnAdapter:
            pass

        report = cf.check_adapter_contract(NotAnAdapter())
        assert not report.ok
        assert any(r.case_id == "A01_PROTOCOL_SHAPE" for r in report.failures)

    def test_raising_adapter_fails_gracefully(self):
        class BrokenAdapter:
            def collect_evidence(self, request):
                raise RuntimeError("disk read failed")

        report = cf.check_adapter_contract(BrokenAdapter())
        assert not report.ok
        assert any(r.case_id == "A02_COLLECT_RETURNS_BUNDLE" for r in report.failures)

    def test_wrong_return_type_fails(self):
        class WrongTypeAdapter:
            def collect_evidence(self, request):
                return {"source_exhausted": True}

        report = cf.check_adapter_contract(WrongTypeAdapter())
        assert not report.ok
        assert any(r.case_id == "A02_COLLECT_RETURNS_BUNDLE" for r in report.failures)
