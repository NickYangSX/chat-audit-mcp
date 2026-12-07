"""Strict model-layer tests for ERC P0-2.

Covers the six约定 in docs/erc-p0-plan.md §4.5: dataclass+Enum, strict
construction, explicit from_dict/to_dict, UTC RFC3339 half-open intervals,
input-invalid vs evidence-insufficient, and independent version constants.
"""

from __future__ import annotations

import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

import evidence_mcp  # noqa: E402
from evidence_mcp.erc import (  # noqa: E402
    NORMALIZATION_VERSION,
    PROTOCOL_VERSION,
    CoverageBasis,
    CoverageVerification,
    ERCValidationError,
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    Fatality,
    JudgmentReceipt,
    MatchKind,
    ObligationStatus,
    OverallStatus,
    PropositionType,
    QueryVerificationStatus,
    Repairability,
    TimeRange,
    VerificationStatus,
)


def range_dict(start: str = "2026-01-01T00:00:00Z", end: str = "2026-02-01T00:00:00Z"):
    return {"start": start, "end": end}


def basis_dict():
    return {
        "source_snapshot_id": "snap-1",
        "query_range": range_dict(),
        "query_filters": [{"field": "author", "value": "alice"}],
        "pagination_exhausted": True,
        "parse_errors": 0,
        "adapter_version": "qq-csv-1.2",
        "verifier_version": "verify-2.0",
        "basis_refs": ["scan://snap-1/page-1"],
    }


def declaration_dict():
    return {
        "coverage_verification": {
            "status": "verified",
            "verified_range": range_dict(),
            "basis": basis_dict(),
        },
        "query_verification": {"status": "complete", "reason": ""},
        "gaps": [{"kind": "unknown_scope", "repairability": "repairable"}],
    }


def evidence_dict():
    return {
        "source_id": "chat-1",
        "snapshot_id": "snap-1",
        "quote": "hello",
        "span": [0, 5],
        "claim": {"field": "text", "value": "hello"},
        "claim_source": {"snapshot_id": "snap-1", "field_path": "messages[0].text"},
        "match": {"kind": "exact_field", "field": "text", "value": "hello"},
        "extractor_version": "extract-1.0",
        "quote_verified": True,
        "claim_verified": True,
    }


def requirement_dict():
    return {
        "proposition": {
            "type": "EXISTS",
            "match": {"kind": "exact_field", "field": "text", "value": "hello"},
            "range": range_dict(),
        }
    }


def receipt_dict():
    return {
        "overall": "indeterminate",
        "obligations": [
            {
                "id": "COVERAGE_VERIFIED",
                "status": "unknown",
                "fatality": "fatal",
                "reason_code": "scope_unproven",
                "reason": "declared_only",
            }
        ],
        "protocol_version": "0.1.0",
        "normalization_version": "0.1.0",
        "rules_version": "rules-0.1.0",
        "judge_version": "judge-0.1.0",
        "adapter_version": "adapter-0.1.0",
        "input_digest": "abc123",
        "execution_fingerprint": "def456",
        "receipt_digest": "ghi789",
        "snapshot_id": "snap-1",
        "input_snapshot_ref": "snap://abc123",
        "trace": [
            {
                "obligation_id": "COVERAGE_VERIFIED",
                "status": "unknown",
                "fatality": "fatal",
                "reason_code": "scope_unproven",
            }
        ],
    }


class RoundTripTests(unittest.TestCase):
    def test_requirement_round_trip(self) -> None:
        obj = EvidenceRequirement.from_dict(requirement_dict())
        self.assertIs(obj.proposition.type, PropositionType.EXISTS)
        self.assertIs(obj.proposition.match.kind, MatchKind.EXACT_FIELD)
        self.assertEqual(obj.to_dict(), requirement_dict())

    def test_requirement_absent_type(self) -> None:
        raw = requirement_dict()
        raw["proposition"]["type"] = "ABSENT"
        obj = EvidenceRequirement.from_dict(raw)
        self.assertIs(obj.proposition.type, PropositionType.ABSENT)
        self.assertEqual(obj.to_dict(), raw)

    def test_declaration_round_trip(self) -> None:
        obj = EvidenceDeclaration.from_dict(declaration_dict())
        self.assertIs(obj.coverage_verification.status, VerificationStatus.VERIFIED)
        self.assertIs(obj.query_verification.status, QueryVerificationStatus.COMPLETE)
        self.assertIs(obj.gaps[0].repairability, Repairability.REPAIRABLE)
        self.assertEqual(obj.to_dict(), declaration_dict())

    def test_evidence_round_trip(self) -> None:
        obj = EvidenceObject.from_dict(evidence_dict())
        self.assertTrue(obj.quote_verified)
        self.assertTrue(obj.claim_verified)
        self.assertEqual(obj.span.to_dict(), [0, 5])
        self.assertEqual(obj.to_dict(), evidence_dict())

    def test_receipt_round_trip(self) -> None:
        obj = JudgmentReceipt.from_dict(receipt_dict())
        self.assertIs(obj.overall, OverallStatus.INDETERMINATE)
        self.assertIs(obj.obligations[0].status, ObligationStatus.UNKNOWN)
        self.assertIs(obj.obligations[0].fatality, Fatality.FATAL)
        self.assertEqual(obj.to_dict(), receipt_dict())

    def test_to_dict_emits_protocol_values_not_internal_objects(self) -> None:
        obj = EvidenceRequirement.from_dict(requirement_dict())
        payload = obj.to_dict()
        self.assertIsInstance(payload["proposition"]["type"], str)
        self.assertIsInstance(payload["proposition"]["range"], dict)
        self.assertIsInstance(payload["proposition"]["match"], dict)


class StrictValidationTests(unittest.TestCase):
    def test_missing_field_raises(self) -> None:
        for raw in (
            {},
            {"proposition": {"type": "EXISTS"}},
            {"proposition": {"type": "EXISTS", "match": {}, "range": {}}},
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ERCValidationError):
                    EvidenceRequirement.from_dict(raw)

    def test_unknown_field_raises(self) -> None:
        raw = requirement_dict()
        raw["coverage"] = range_dict()  # v3 deleted this field
        with self.assertRaises(ERCValidationError) as ctx:
            EvidenceRequirement.from_dict(raw)
        self.assertIn("unknown field(s): coverage", str(ctx.exception))

    def test_unknown_nested_field_raises(self) -> None:
        raw = evidence_dict()
        raw["claim"]["extra"] = "x"
        with self.assertRaises(ERCValidationError):
            EvidenceObject.from_dict(raw)

    def test_wrong_type_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            TimeRange.from_dict({"start": 1, "end": "2026-02-01T00:00:00Z"})
        with self.assertRaises(ERCValidationError):
            EvidenceObject.from_dict({**evidence_dict(), "quote_verified": "true"})

    def test_no_silent_string_to_int(self) -> None:
        raw = basis_dict()
        raw["parse_errors"] = "0"
        with self.assertRaises(ERCValidationError):
            EvidenceDeclaration.from_dict(
                {**declaration_dict(), "coverage_verification": {
                    **declaration_dict()["coverage_verification"], "basis": raw}}
            )

    def test_no_silent_int_to_bool(self) -> None:
        raw = evidence_dict()
        raw["claim_verified"] = 1
        with self.assertRaises(ERCValidationError):
            EvidenceObject.from_dict(raw)

    def test_unknown_enum_value_raises(self) -> None:
        raw = requirement_dict()
        raw["proposition"]["type"] = "MAYBE"
        with self.assertRaises(ERCValidationError) as ctx:
            EvidenceRequirement.from_dict(raw)
        self.assertIn("unknown PropositionType", str(ctx.exception))

    def test_unknown_match_kind_raises(self) -> None:
        raw = requirement_dict()
        raw["proposition"]["match"]["kind"] = "regex"
        with self.assertRaises(ERCValidationError) as ctx:
            EvidenceRequirement.from_dict(raw)
        self.assertIn("unknown MatchKind", str(ctx.exception))

    def test_constructor_requires_enum_members(self) -> None:
        proposition = EvidenceRequirement.from_dict(requirement_dict()).proposition
        with self.assertRaises(ERCValidationError):
            # raw string where an Enum is required -> no silent coercion
            proposition.__class__("EXISTS", proposition.match, proposition.range)
        # The enum member itself constructs fine.
        rebuilt = proposition.__class__(
            PropositionType.EXISTS, proposition.match, proposition.range
        )
        self.assertIs(rebuilt.type, PropositionType.EXISTS)

    def test_time_strings_are_valid_constructor_input(self) -> None:
        # TimeRange fields are strings by definition; normalization happens here.
        obj = TimeRange("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")
        self.assertEqual(obj.start, "2026-01-01T00:00:00Z")

    def test_frozen_dataclasses(self) -> None:
        obj = TimeRange.from_dict(range_dict())
        with self.assertRaises(FrozenInstanceError):
            obj.start = "2026-03-01T00:00:00Z"  # type: ignore[misc]


class TimeValidationTests(unittest.TestCase):
    def test_offsets_normalized_to_utc_z(self) -> None:
        obj = TimeRange.from_dict(
            range_dict("2026-01-01T08:00:00+08:00", "2026-02-01T00:00:00Z")
        )
        self.assertEqual(obj.start, "2026-01-01T00:00:00Z")
        self.assertEqual(obj.to_dict()["start"], "2026-01-01T00:00:00Z")

    def test_start_equal_end_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            TimeRange.from_dict(range_dict("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))

    def test_start_after_end_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            TimeRange.from_dict(range_dict("2026-02-01T00:00:00Z", "2026-01-01T00:00:00Z"))

    def test_naive_time_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            TimeRange.from_dict(range_dict("2026-01-01T00:00:00", "2026-02-01T00:00:00Z"))

    def test_invalid_calendar_date_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            TimeRange.from_dict(range_dict("2026-02-30T00:00:00Z", "2026-03-01T00:00:00Z"))

    def test_span_requires_half_open_nonnegative_ints(self) -> None:
        for span in ([0, 0], [5, 3], [-1, 3], ["0", 3], [0, True]):
            with self.subTest(span=span):
                with self.assertRaises(ERCValidationError):
                    EvidenceObject.from_dict({**evidence_dict(), "span": span})


class ValidationVsInsufficiencyTests(unittest.TestCase):
    def test_invalid_input_raises_not_unknown(self) -> None:
        raw = declaration_dict()
        raw["coverage_verification"]["status"] = "not_a_status"
        with self.assertRaises(ERCValidationError):
            EvidenceDeclaration.from_dict(raw)

    def test_insufficient_evidence_is_representable(self) -> None:
        raw = declaration_dict()
        raw["coverage_verification"]["status"] = "declared_only"
        raw["coverage_verification"]["verified_range"] = None
        obj = EvidenceDeclaration.from_dict(raw)
        self.assertIs(obj.coverage_verification.status, VerificationStatus.DECLARED_ONLY)
        self.assertIsNone(obj.coverage_verification.verified_range)

    def test_verified_status_requires_verified_range(self) -> None:
        raw = declaration_dict()
        raw["coverage_verification"]["verified_range"] = None
        with self.assertRaises(ERCValidationError):
            EvidenceDeclaration.from_dict(raw)

    def test_non_verified_status_rejects_verified_range(self) -> None:
        for status in ("declared_only", "conflicting"):
            with self.subTest(status=status):
                raw = declaration_dict()
                raw["coverage_verification"]["status"] = status
                with self.assertRaises(ERCValidationError):
                    EvidenceDeclaration.from_dict(raw)

    def test_unknown_and_indeterminate_are_valid_values(self) -> None:
        receipt = JudgmentReceipt.from_dict(receipt_dict())
        self.assertIs(receipt.overall, OverallStatus.INDETERMINATE)
        self.assertIs(receipt.obligations[0].status, ObligationStatus.UNKNOWN)


class VersionIndependenceTests(unittest.TestCase):
    def test_versions_are_strings_and_independent(self) -> None:
        self.assertIsInstance(PROTOCOL_VERSION, str)
        self.assertIsInstance(NORMALIZATION_VERSION, str)
        self.assertTrue(PROTOCOL_VERSION)
        self.assertTrue(NORMALIZATION_VERSION)

    def test_versions_do_not_follow_package_version(self) -> None:
        # evidence-mcp's own release version is unrelated to the protocol version.
        self.assertNotEqual(PROTOCOL_VERSION, "295")
        self.assertNotEqual(NORMALIZATION_VERSION, "295")
        self.assertFalse(hasattr(evidence_mcp, "PROTOCOL_VERSION"))


class CoverageBasisUnknownTests(unittest.TestCase):
    """None means unknown; it must survive the protocol round trip verbatim."""

    def test_none_round_trip(self) -> None:
        raw = basis_dict()
        raw["pagination_exhausted"] = None
        raw["parse_errors"] = None
        basis = CoverageBasis.from_dict(raw)
        self.assertIsNone(basis.pagination_exhausted)
        self.assertIsNone(basis.parse_errors)
        out = basis.to_dict()
        self.assertIsNone(out["pagination_exhausted"])
        self.assertIsNone(out["parse_errors"])

    def test_bool_is_not_an_int_error_count(self) -> None:
        raw = basis_dict()
        raw["parse_errors"] = False  # False == 0 in Python; must still be rejected
        with self.assertRaises(ERCValidationError):
            CoverageBasis.from_dict(raw)

    def test_negative_error_count_rejected(self) -> None:
        raw = basis_dict()
        raw["parse_errors"] = -1
        with self.assertRaises(ERCValidationError):
            CoverageBasis.from_dict(raw)

    def test_pagination_requires_bool_or_none(self) -> None:
        raw = basis_dict()
        raw["pagination_exhausted"] = 1
        with self.assertRaises(ERCValidationError):
            CoverageBasis.from_dict(raw)


if __name__ == "__main__":
    unittest.main()
