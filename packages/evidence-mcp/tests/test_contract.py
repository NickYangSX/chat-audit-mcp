"""Stage 3.2 contract tests: types, serialization, tri-state, proof rule."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp import (
    ContractValidationError,
    EvidenceAdapter,
    EvidenceBundle,
    EvidenceRequest,
)
from evidence_mcp.completeness import CompletenessCategory


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def complete_bundle(**overrides: object) -> EvidenceBundle:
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


def request() -> EvidenceRequest:
    return EvidenceRequest(
        start=utc("2026-01-01T00:00:00Z"),
        end=utc("2026-02-01T00:00:00Z"),
    )


class TestEvidenceRequest:
    def test_half_open_range_and_timezone_required(self):
        with pytest.raises(ContractValidationError):
            EvidenceRequest(
                start=utc("2026-02-01T00:00:00Z"),
                end=utc("2026-01-01T00:00:00Z"),
            )
        with pytest.raises(ContractValidationError):
            EvidenceRequest(
                start=datetime(2026, 1, 1),  # naive
                end=utc("2026-02-01T00:00:00Z"),
            )

    def test_serialization_roundtrip_and_z_suffix(self):
        original = request()
        wire = original.to_dict()
        assert wire["start"] == "2026-01-01T00:00:00Z"
        assert wire["end"] == "2026-02-01T00:00:00Z"
        assert EvidenceRequest.from_dict(wire) == original

    def test_offset_timestamps_normalize_to_utc(self):
        wire = {
            "start": "2026-01-01T08:00:00+08:00",
            "end": "2026-02-01T08:00:00+08:00",
        }
        restored = EvidenceRequest.from_dict(wire)
        assert restored.to_dict()["start"] == "2026-01-01T00:00:00Z"

    def test_missing_required_rejected(self):
        with pytest.raises(ContractValidationError, match="missing"):
            EvidenceRequest.from_dict({"start": "2026-01-01T00:00:00Z"})


class TestEvidenceBundleTypes:
    @pytest.mark.parametrize(
        "field",
        [
            "source_exhausted",
            "scope_coverage_proven",
            "results_exhausted",
            "cap_has_more",
        ],
    )
    def test_gate_bool_fields_are_strict(self, field):
        with pytest.raises(ContractValidationError):
            complete_bundle(**{field: 1})

    def test_record_errors_strict_non_negative(self):
        with pytest.raises(ContractValidationError):
            complete_bundle(record_errors=-1)
        with pytest.raises(ContractValidationError):
            complete_bundle(record_errors=True)

    def test_unknown_stays_none(self):
        bundle = complete_bundle(
            source_exhausted=None,
            record_errors=None,
            scope_coverage_proven=None,
            results_exhausted=None,
            cap_has_more=None,
        )
        assert bundle.source_exhausted is None
        assert bundle.record_errors is None
        assert bundle.cap_has_more is None

    def test_deep_immutability(self):
        bundle = complete_bundle()
        assert isinstance(bundle.basis_refs, tuple)
        with pytest.raises(Exception):
            bundle.basis_refs += ("x",)  # type: ignore[operator]

    def test_coverage_true_without_basis_refs_rejected(self):
        with pytest.raises(ContractValidationError, match="basis_refs"):
            complete_bundle(scope_coverage_proven=True, basis_refs=())

    def test_bounds_without_proof_do_not_authorize_coverage(self):
        bundle = complete_bundle(
            scope_coverage_proven=False,
            basis_refs=(),
            declared_start=utc("2026-01-01T00:00:00Z"),
            declared_end=utc("2026-02-01T00:00:00Z"),
            observed_first=utc("2026-01-01T00:00:00Z"),
            observed_last=utc("2026-02-01T00:00:00Z"),
        )
        assert bundle.scope_coverage_proven is False
        assert bundle.to_dict()["declared_start"] == "2026-01-01T00:00:00Z"


class TestSerialization:
    def test_roundtrip_preserves_unknown(self):
        bundle = complete_bundle(
            source_exhausted=None,
            record_errors=None,
            cap_has_more=None,
        )
        wire = bundle.to_dict()
        assert wire["source_exhausted"] is None
        assert wire["record_errors"] is None
        assert "declared_start" in wire
        assert wire["declared_start"] is None
        assert EvidenceBundle.from_dict(wire) == bundle

    def test_missing_optional_vs_explicit_null(self):
        minimal = {
            "source_exhausted": True,
            "record_errors": 0,
            "scope_coverage_proven": False,
            "results_exhausted": True,
            "cap_has_more": False,
        }
        bundle = EvidenceBundle.from_dict(minimal)
        assert bundle.basis_refs == ()
        assert bundle.declared_start is None
        assert bundle.to_dict()["basis_refs"] == []

    def test_required_gate_missing_rejected(self):
        data = {
            "source_exhausted": True,
            "record_errors": 0,
            "scope_coverage_proven": False,
        }
        with pytest.raises(ContractValidationError, match="missing"):
            EvidenceBundle.from_dict(data)

    def test_schema_matches_serialized_shape(self):
        import jsonschema

        schema = json.loads((ROOT / "docs" / "evidence-bundle.schema.json").read_text())
        payload = {
            "request": request().to_dict(),
            "bundle": complete_bundle(
                declared_start=utc("2026-01-01T00:00:00Z"),
                declared_end=utc("2026-02-01T00:00:00Z"),
            ).to_dict(),
        }
        jsonschema.validate(payload, schema)

    def test_schema_rejects_coverage_claim_without_refs(self):
        import jsonschema

        schema = json.loads((ROOT / "docs" / "evidence-bundle.schema.json").read_text())
        payload = {
            "request": request().to_dict(),
            "bundle": {
                "source_exhausted": True,
                "record_errors": 0,
                "scope_coverage_proven": True,
                "results_exhausted": True,
                "cap_has_more": False,
            },
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(payload, schema)


class TestAssessmentBridge:
    def test_all_gates_pass_is_complete(self):
        result = complete_bundle().assess()
        assert result.fetch_status.value == "complete"
        assert result.completeness_category is CompletenessCategory.COMPLETE
        assert result.complete_for_requested_scope is True

    @pytest.mark.parametrize(
        ("field", "value", "expected"),
        [
            ("source_exhausted", None, CompletenessCategory.SOURCE_SCAN_INCOMPLETE),
            ("record_errors", None, CompletenessCategory.RECORD_ERRORS),
            ("results_exhausted", None, CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED),
            ("cap_has_more", True, CompletenessCategory.RESULT_LIMIT_REACHED),
            ("cap_has_more", None, CompletenessCategory.RESULT_LIMIT_REACHED),
        ],
    )
    def test_gate_failure_or_unknown_downgrades(
        self, field, value, expected
    ):
        result = complete_bundle(**{field: value}).assess()  # type: ignore[arg-type]
        assert result.completeness_category is expected
        assert result.complete_for_requested_scope is False

    def test_unknown_cap_has_distinct_basis(self):
        confirmed = complete_bundle(cap_has_more=True).assess()
        unknown = complete_bundle(cap_has_more=None).assess()
        assert confirmed.completeness_basis == "result_limit_reached"
        assert unknown.completeness_basis == "result_limit_unknown"
        assert confirmed.completeness_category == unknown.completeness_category

    def test_unknown_record_errors_not_counted_as_zero(self):
        result = complete_bundle(record_errors=None).assess()
        assert result.completeness_category is CompletenessCategory.RECORD_ERRORS


class TestThirdPartyUsability:
    def test_structural_protocol_without_subclass(self):
        class ExternalAdapter:
            def collect_evidence(self, req: EvidenceRequest) -> EvidenceBundle:
                return complete_bundle()

        adapter = ExternalAdapter()
        assert isinstance(adapter, EvidenceAdapter)
        assert adapter.collect_evidence(request()).source_exhausted is True

    def test_only_public_imports_needed(self):
        # A third party must be able to build a valid bundle and serialize it
        # using only the top-level evidence_mcp namespace.
        bundle = EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=False,
            results_exhausted=True,
            cap_has_more=None,
        )
        assert json.loads(json.dumps(bundle.to_dict()))["cap_has_more"] is None
