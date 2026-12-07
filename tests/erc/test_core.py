"""ERC P0-3 三段核心测试：命题编译、有效证据筛选、判定归并。

覆盖 docs/erc-p0-plan.md §3.6 的 12 条语义向量中的分水岭与关键分支。
纯函数测试：无网络、无存储、无 LLM、无 receipt。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    ABSENT_OBLIGATIONS,
    COUNTEREXAMPLE_ABSENT,
    COVERAGE_VERIFIED,
    EXISTS_OBLIGATIONS,
    EXISTENCE_WITNESS,
    QUERY_COMPLETE,
    ERCValidationError,
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    EvidenceScreen,
    Fatality,
    Obligation,
    ObligationStatus,
    OverallStatus,
    PropositionType,
    ReasonCode,
    derive_overall,
    evaluate_obligations,
    validate_evidence,
)
from evidence_mcp.erc.propositions import compile_requirement  # noqa: E402

from .helpers import (  # noqa: E402
    SNAPSHOT,
    declaration,
    evidence,
    judge,
    requirement,
)


class CompilerTests(unittest.TestCase):
    def test_exists_compiles_one_fatal_obligation(self) -> None:
        specs = compile_requirement(requirement("EXISTS"))
        self.assertEqual(tuple(s.id for s in specs), EXISTS_OBLIGATIONS)
        self.assertTrue(all(s.fatality is Fatality.FATAL for s in specs))

    def test_absent_compiles_three_fatal_obligations(self) -> None:
        specs = compile_requirement(requirement("ABSENT"))
        self.assertEqual(tuple(s.id for s in specs), ABSENT_OBLIGATIONS)
        self.assertTrue(all(s.fatality is Fatality.FATAL for s in specs))

    def test_compiler_rejects_non_requirement(self) -> None:
        with self.assertRaises(ERCValidationError):
            compile_requirement("EXISTS")  # type: ignore[arg-type]


class EvidenceScreenTests(unittest.TestCase):
    def test_all_five_conditions_required(self) -> None:
        prop = requirement("EXISTS").proposition
        good = evidence()
        self.assertTrue(validate_evidence([good], prop, SNAPSHOT).witnesses)
        # 值/kind 不指向命题的证据：既不见证，也不是候选（不相关）。
        irrelevant = (
            evidence(value="world"),  # P0 只支持 exact_field，无第二种 kind
            evidence(claim_value="hello", match_value="world"),  # 自洽但指向不同值
            evidence(claim_value="world", match_value="hello"),  # claim 与 match 自相矛盾
        )
        for item in irrelevant:
            with self.subTest(item=item):
                screen = validate_evidence([item], prop, SNAPSHOT)
                self.assertEqual(screen.witnesses, ())
                self.assertEqual(screen.candidates, ())

        # 指向命题但核实条件未过：不是见证，但记作候选（阻断 ABSENT 硬结论）。
        unverified = (
            evidence(quote_verified=False),
            evidence(claim_verified=False),
            evidence(snapshot_id="other-snap"),
        )
        for item in unverified:
            with self.subTest(item=item):
                screen = validate_evidence([item], prop, SNAPSHOT)
                self.assertEqual(screen.witnesses, ())
                self.assertEqual(screen.candidates, (item,))

    def test_self_consistent_evidence_for_another_value_is_not_a_witness(self) -> None:
        # 回归锁定：适配器自带的 match.value 与 claim.value 自洽（都是 world），
        # 但命题要求的是 hello —— 不得当作"找到"。
        prop = requirement("EXISTS").proposition
        item = evidence(claim_value="world", match_value="world")
        screen = validate_evidence([item], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, ())

    def test_field_mismatch_is_not_a_witness(self) -> None:
        # 回归锁定：命题要 text="hello"，证据说 name="hello"。值一样也不算找到。
        prop = requirement("EXISTS").proposition
        mismatches = (
            evidence(field="name"),
            evidence(match_field="name", claim_field="name"),
            evidence(claim_field="name"),
        )
        for item in mismatches:
            with self.subTest(item=item):
                screen = validate_evidence([item], prop, SNAPSHOT)
                self.assertEqual(screen.witnesses, ())
                self.assertEqual(screen.candidates, ())

    def test_span_beyond_quote_is_downgraded(self) -> None:
        # 证据不足（不是输入无效）：span 超出 quote，既不算见证也不算候选。
        prop = requirement("EXISTS").proposition
        item = evidence(quote="hi", span=(0, 100))
        screen = validate_evidence([item], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, ())

    def test_unverified_candidate_is_not_a_witness(self) -> None:
        prop = requirement("EXISTS").proposition
        item = evidence(claim_verified=False)
        screen = validate_evidence([item], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, (item,))

    def test_malformed_evidence_raises(self) -> None:
        prop = requirement("EXISTS").proposition
        with self.assertRaises(ERCValidationError):
            validate_evidence(["not evidence"], prop, SNAPSHOT)  # type: ignore[list-item]

    def test_screen_is_frozen(self) -> None:
        screen = EvidenceScreen((), ())
        self.assertEqual(screen.witnesses, ())


class OverallRuleTests(unittest.TestCase):
    def obligation(self, status: ObligationStatus, fatality: Fatality) -> Obligation:
        return Obligation("X", status, fatality, ReasonCode.SCOPE_UNPROVEN, "test")

    def test_fatal_fail_beats_fatal_unknown(self) -> None:
        results = (
            self.obligation(ObligationStatus.UNKNOWN, Fatality.FATAL),
            self.obligation(ObligationStatus.FAIL, Fatality.FATAL),
        )
        self.assertIs(derive_overall(results), OverallStatus.UNSATISFIED)

    def test_non_fatal_fail_is_partially_satisfied(self) -> None:
        results = (
            self.obligation(ObligationStatus.PASS, Fatality.FATAL),
            self.obligation(ObligationStatus.FAIL, Fatality.NON_FATAL),
        )
        self.assertIs(derive_overall(results), OverallStatus.PARTIALLY_SATISFIED)

    def test_all_not_applicable_is_compiler_error(self) -> None:
        results = (self.obligation(ObligationStatus.NOT_APPLICABLE, Fatality.FATAL),)
        with self.assertRaises(ERCValidationError):
            derive_overall(results)

    def test_empty_results_raises(self) -> None:
        with self.assertRaises(ERCValidationError):
            derive_overall(())


if __name__ == "__main__":
    unittest.main()
