"""F7 characterization tests — lock current multi-gate failure behavior.

Origin: validation/blind-llm/AMBIGUITY_LOG.md RT-2-7 (F7) and
validation/gate-b/run1/FEEDBACK.md. With ``source_exhausted=False`` and
``record_errors=None`` (unknown), ``EvidenceBundle.assess()`` reports
``partial / record_errors`` rather than ``source_scan_incomplete``. Unknown
gate facts are downgraded to failing values before the five-gate decision,
and the single ``completeness_category`` uses ``record_errors``-first
priority.

THESE TESTS ARE CHARACTERIZATION ONLY. They assert what the code currently
does so a later semantic fix cannot silently change observable behavior
while the wire contract is frozen. They are NOT a normative endorsement of
the priority order or of collapsing unknown into a confirmed failure label.
The semantic fix is tracked separately (F7 issue); ``deficiencies`` is the
additive P0 field that already preserves every unsatisfied gate in fixed
gate order.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp import EvidenceBundle  # noqa: E402
from evidence_mcp.completeness import (  # noqa: E402
    CompletenessCategory,
    FetchStatus,
    assess_completeness,
)


def bundle(**overrides: object) -> EvidenceBundle:
    values: dict[str, object] = {
        "source_exhausted": True,
        "record_errors": 0,
        "scope_coverage_proven": True,
        "results_exhausted": True,
        "cap_has_more": False,
        "basis_refs": ("snap-1:0:99",),
    }
    values.update(overrides)
    return EvidenceBundle(**values)  # type: ignore[arg-type]


class TestF7OriginalReproduction:
    def test_original_f7_expression_reports_record_errors(self):
        # Verbatim reproduction from validation/gate-b/run1/FEEDBACK.md F7.
        result = EvidenceBundle(False, None, None, None, None, ("r",)).assess()

        assert result.fetch_status is FetchStatus.PARTIAL
        assert result.is_truncated is True
        assert result.complete_for_requested_scope is False
        assert result.completeness_category is CompletenessCategory.RECORD_ERRORS
        assert result.completeness_basis == "record_errors"
        # The additive P0 field still lists the earlier gate first.
        assert result.deficiencies == (
            "source_scan_incomplete",
            "record_errors",
            "scope_coverage_unproven",
            "result_page_not_exhausted",
            "result_limit_unknown",
        )


class TestUnknownCollapsesIntoConfirmedFailure:
    @pytest.mark.parametrize(
        ("overrides", "expected_category", "expected_basis"),
        [
            ({"record_errors": 1}, CompletenessCategory.RECORD_ERRORS, "record_errors"),
            ({"record_errors": None}, CompletenessCategory.RECORD_ERRORS, "record_errors"),
            (
                {"source_exhausted": False},
                CompletenessCategory.SOURCE_SCAN_INCOMPLETE,
                "source_scan_incomplete",
            ),
            (
                {"source_exhausted": None},
                CompletenessCategory.SOURCE_SCAN_INCOMPLETE,
                "source_scan_incomplete",
            ),
            (
                {"scope_coverage_proven": None},
                CompletenessCategory.SCOPE_COVERAGE_UNPROVEN,
                "scope_coverage_unproven",
            ),
            (
                {"results_exhausted": None},
                CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED,
                "result_page_not_exhausted",
            ),
        ],
    )
    def test_single_unknown_gate_matches_confirmed_failure_label(
        self, overrides, expected_category, expected_basis
    ):
        # Root cause of F7: only the cap gate has an unknown-specific basis
        # ("result_limit_unknown"); the other four gates share one label for
        # both "confirmed failed" and "unknown".
        result = bundle(**overrides).assess()
        assert result.completeness_category is expected_category
        assert result.completeness_basis == expected_basis
        assert result.complete_for_requested_scope is False

    def test_cap_unknown_is_the_only_gate_with_distinct_basis(self):
        confirmed = bundle(cap_has_more=True).assess()
        unknown = bundle(cap_has_more=None).assess()
        assert confirmed.completeness_category is unknown.completeness_category
        assert confirmed.completeness_basis == "result_limit_reached"
        assert unknown.completeness_basis == "result_limit_unknown"


class TestMultiGatePriority:
    @pytest.mark.parametrize(
        ("overrides", "expected_category", "expected_basis"),
        [
            (
                {
                    "source_exhausted": False,
                    "record_errors": 3,
                    "scope_coverage_proven": False,
                    "results_exhausted": False,
                    "cap_has_more": None,
                },
                CompletenessCategory.RECORD_ERRORS,
                "record_errors",
            ),
            (
                {
                    "source_exhausted": False,
                    "record_errors": 0,
                    "scope_coverage_proven": False,
                    "results_exhausted": False,
                    "cap_has_more": None,
                },
                CompletenessCategory.SOURCE_SCAN_INCOMPLETE,
                "source_scan_incomplete",
            ),
            (
                {
                    "source_exhausted": True,
                    "record_errors": 0,
                    "scope_coverage_proven": False,
                    "results_exhausted": False,
                    "cap_has_more": None,
                },
                CompletenessCategory.SCOPE_COVERAGE_UNPROVEN,
                "scope_coverage_unproven",
            ),
            (
                {
                    "source_exhausted": True,
                    "record_errors": 0,
                    "scope_coverage_proven": True,
                    "results_exhausted": True,
                    "cap_has_more": None,
                },
                CompletenessCategory.RESULT_LIMIT_REACHED,
                "result_limit_unknown",
            ),
            # Cap outranks result pagination in the category priority chain.
            (
                {
                    "source_exhausted": True,
                    "record_errors": 0,
                    "scope_coverage_proven": True,
                    "results_exhausted": False,
                    "cap_has_more": True,
                },
                CompletenessCategory.RESULT_LIMIT_REACHED,
                "result_limit_reached",
            ),
            (
                {
                    "source_exhausted": True,
                    "record_errors": 0,
                    "scope_coverage_proven": True,
                    "results_exhausted": False,
                    "cap_has_more": False,
                },
                CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED,
                "result_page_not_exhausted",
            ),
        ],
    )
    def test_category_priority_order(
        self, overrides, expected_category, expected_basis
    ):
        result = bundle(**overrides).assess()
        assert result.completeness_category is expected_category
        assert result.completeness_basis == expected_basis

    def test_deficiencies_keep_gate_order_even_when_category_is_record_errors(self):
        result = bundle(
            source_exhausted=False,
            record_errors=2,
            scope_coverage_proven=False,
            results_exhausted=False,
            cap_has_more=True,
        ).assess()
        assert result.completeness_category is CompletenessCategory.RECORD_ERRORS
        assert result.deficiencies == (
            "source_scan_incomplete",
            "record_errors",
            "scope_coverage_unproven",
            "result_page_not_exhausted",
            "result_limit_reached",
        )


class TestTerminalStatusShortCircuit:
    @pytest.mark.parametrize(
        ("terminal", "expected_category"),
        [
            (FetchStatus.FAILED, CompletenessCategory.FAILED),
            (FetchStatus.DENIED, CompletenessCategory.DENIED),
        ],
    )
    def test_failed_and_denied_ignore_five_gates(self, terminal, expected_category):
        result = assess_completeness(
            source_exhausted=True,
            record_errors=99,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
            terminal_status=terminal,
        )
        assert result.fetch_status is terminal
        assert result.completeness_category is expected_category
        assert result.deficiencies == (expected_category.value,)

    @pytest.mark.parametrize(
        ("cap", "expected_category", "expected_basis", "expected_deficiency"),
        [
            (None, CompletenessCategory.RESULT_LIMIT_REACHED, "result_limit_unknown", "result_limit_unknown"),
            (True, CompletenessCategory.RESULT_LIMIT_REACHED, "result_limit_reached", "result_limit_reached"),
            (False, CompletenessCategory.SOURCE_SCAN_INCOMPLETE, "source_scan_incomplete", "source_scan_incomplete"),
        ],
    )
    def test_partial_terminal_uses_cap_state(
        self, cap, expected_category, expected_basis, expected_deficiency
    ):
        result = assess_completeness(
            source_exhausted=False,
            record_errors=0,
            scope_coverage_proven=False,
            results_exhausted=False,
            result_limit_reached=cap,
            terminal_status=FetchStatus.PARTIAL,
        )
        assert result.fetch_status is FetchStatus.PARTIAL
        assert result.is_truncated is True
        assert result.complete_for_requested_scope is False
        assert result.completeness_category is expected_category
        assert result.completeness_basis == expected_basis
        assert result.deficiencies == (expected_deficiency,)


class TestFrozenWireShape:
    def test_to_dict_keeps_current_integrity_fields(self):
        payload = EvidenceBundle(False, None, None, None, None, ("r",)).assess().to_dict()
        assert set(payload) == {
            "fetch_status",
            "is_truncated",
            "complete_for_requested_scope",
            "completeness_category",
            "completeness_basis",
            "deficiencies",
        }
        assert payload["fetch_status"] == "partial"
        assert payload["completeness_category"] == "record_errors"
        assert payload["completeness_basis"] == "record_errors"
        assert payload["deficiencies"] == [
            "source_scan_incomplete",
            "record_errors",
            "scope_coverage_unproven",
            "result_page_not_exhausted",
            "result_limit_unknown",
        ]

    def test_custom_basis_labels_are_respected_by_priority(self):
        from evidence_mcp.completeness import BasisLabels

        result = EvidenceBundle(False, None, None, None, None, ("r",)).assess(
            basis_labels=BasisLabels(record_errors="parser:line-3-corrupt")
        )
        assert result.completeness_category is CompletenessCategory.RECORD_ERRORS
        assert result.completeness_basis == "parser:line-3-corrupt"
