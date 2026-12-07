"""静态 schema 漂移守卫：不引入 jsonschema 运行时依赖。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    PROTOCOL_VERSION,
    Fatality,
    MatchKind,
    ObligationStatus,
    OverallStatus,
    PropositionType,
    QueryVerificationStatus,
    ReasonCode,
    Repairability,
    VerificationStatus,
)

SCHEMA_PATH = ROOT / "docs" / "erc.schema.json"


class SchemaGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with SCHEMA_PATH.open(encoding="utf-8") as handle:
            cls.schema = json.load(handle)

    def test_schema_is_draft_2020_12(self) -> None:
        self.assertEqual(
            self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema"
        )
        self.assertIn(PROTOCOL_VERSION, self.schema["$id"])

    def test_top_level_defs_present(self) -> None:
        defs = self.schema["$defs"]
        for name in (
            "EvidenceRequirement",
            "EvidenceDeclaration",
            "EvidenceObject",
            "JudgmentReceipt",
        ):
            with self.subTest(name=name):
                self.assertIn(name, defs)

    def test_required_fields_match_current_protocol(self) -> None:
        required = self.schema["$defs"]["JudgmentReceipt"]["required"]
        self.assertEqual(
            set(required),
            {
                "overall",
                "obligations",
                "protocol_version",
                "normalization_version",
                "rules_version",
                "judge_version",
                "adapter_version",
                "input_digest",
                "execution_fingerprint",
                "receipt_digest",
                "snapshot_id",
                "input_snapshot_ref",
                "trace",
            },
        )
        obligation = self.schema["$defs"]["Obligation"]["required"]
        self.assertEqual(
            set(obligation),
            {"id", "status", "fatality", "reason_code", "reason"},
        )

    def test_enum_values_match_models(self) -> None:
        defs = self.schema["$defs"]
        cases = (
            ("PropositionType", PropositionType),
            ("MatchKind", MatchKind),
            ("ObligationStatus", ObligationStatus),
            ("Fatality", Fatality),
            ("ReasonCode", ReasonCode),
            ("VerificationStatus", VerificationStatus),
            ("QueryVerificationStatus", QueryVerificationStatus),
            ("Repairability", Repairability),
            ("OverallStatus", OverallStatus),
        )
        for name, enum_cls in cases:
            with self.subTest(name=name):
                self.assertEqual(
                    defs[name]["enum"], [member.value for member in enum_cls]
                )


if __name__ == "__main__":
    unittest.main()
