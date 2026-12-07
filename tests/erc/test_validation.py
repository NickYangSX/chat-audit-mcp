"""证据校验专项：结构非法抛异常；合法但无法验证走 unknown 义务。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    ERCValidationError,
    ObligationStatus,
    OverallStatus,
    validate_evidence,
)

from .helpers import SNAPSHOT, declaration, evidence, judge, requirement  # noqa: E402


class EvidenceValidationTests(unittest.TestCase):
    def test_illegal_match_kind_raises_instead_of_unknown(self) -> None:
        with self.assertRaises(ERCValidationError):
            evidence(kind="regex")

    def test_unverified_claim_enters_unknown_path(self) -> None:
        prop = requirement("ABSENT").proposition
        item = evidence(claim_verified=False)
        screen = validate_evidence([item], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, (item,))
        overall, results = judge(requirement("ABSENT"), declaration(), (item,))
        self.assertIs(overall, OverallStatus.INDETERMINATE)
        self.assertTrue(
            any(r.status is ObligationStatus.UNKNOWN for r in results)
        )

    def test_span_outside_quote_is_downgraded(self) -> None:
        prop = requirement().proposition
        screen = validate_evidence(
            [evidence(quote="hi", span=(0, 100))], prop, SNAPSHOT
        )
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, ())

    def test_field_mismatch_is_not_a_witness_or_candidate(self) -> None:
        prop = requirement().proposition
        screen = validate_evidence([evidence(field="name")], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, ())

    def test_regex_is_not_a_p0_vector_substitute(self) -> None:
        # P0 only supports exact_field; do not pretend an "irrelevant value"
        # vector exercises regex semantics (search vs fullmatch).
        with self.assertRaises(ERCValidationError):
            evidence(kind="regex")
        overall, _ = judge(
            requirement("ABSENT"), declaration(), (evidence(value="world"),)
        )
        self.assertIs(overall, OverallStatus.SATISFIED)


if __name__ == "__main__":
    unittest.main()
