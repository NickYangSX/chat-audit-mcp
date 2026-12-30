"""一步调用入口测试（P1，纯 additive）：组合必须与分段路径逐字一致。

被测对象是 ``evidence_mcp.erc.models.judge_from_dict`` /
``receipt_from_dict``。它们只做"wire dict → 严格解析 → 既有纯函数"的组合：

* 不填默认值、不猜字段、不把 ``None`` 降级成 ``False``；
* 不新增规则、不动 wire schema、不 bump 任何版本号；
* 输出必须与 ``compile → validate → evaluate → derive`` 分段路径完全一致。

因此本文件同时是"入口没有偷偷放宽诚实约束"的守卫。
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import evidence_mcp.erc as erc  # noqa: E402
from evidence_mcp.erc import (  # noqa: E402
    ERCValidationError,
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    JudgmentReceipt,
    OverallStatus,
    ReplayStatus,
    build_receipt,
    compile_requirement,
    derive_overall,
    evaluate_obligations,
    replay_judgment,
    run_judgment,
    snapshot_payload,
    validate_evidence,
    verify_receipt,
)
from evidence_mcp.erc.models import judge_from_dict, receipt_from_dict  # noqa: E402

SNAPSHOT = "snap-1"
START = "2026-01-01T00:00:00Z"
END = "2026-02-01T00:00:00Z"
SHORT_END = "2026-01-15T00:00:00Z"


def requirement_dict(prop_type: str = "EXISTS", value: str = "hello", field: str = "text") -> dict:
    return {
        "proposition": {
            "type": prop_type,
            "match": {"kind": "exact_field", "field": field, "value": value},
            "range": {"start": START, "end": END},
        }
    }


def declaration_dict(
    coverage: str = "verified",
    query: str = "complete",
    *,
    covers: bool = True,
    pagination_exhausted: bool | None = True,
    parse_errors: int | None = 0,
) -> dict:
    return {
        "coverage_verification": {
            "status": coverage,
            "verified_range": (
                {"start": START, "end": END if covers else SHORT_END}
                if coverage == "verified"
                else None
            ),
            "basis": {
                "source_snapshot_id": SNAPSHOT,
                "query_range": {"start": START, "end": END},
                "query_filters": [],
                "pagination_exhausted": pagination_exhausted,
                "parse_errors": parse_errors,
                "adapter_version": "adapter-1",
                "verifier_version": "verifier-1",
                "basis_refs": ["scan://snap-1"],
            },
        },
        "query_verification": {"status": query, "reason": ""},
        "gaps": [],
    }


def evidence_dict(**overrides: object) -> dict:
    item: dict = {
        "source_id": "chat-1",
        "snapshot_id": SNAPSHOT,
        "quote": "hello",
        "span": [0, 5],
        "claim": {"field": "text", "value": "hello"},
        "claim_source": {"snapshot_id": SNAPSHOT, "field_path": "messages[0].text"},
        "match": {"kind": "exact_field", "field": "text", "value": "hello"},
        "extractor_version": "extract-1",
        "quote_verified": True,
        "claim_verified": True,
    }
    item.update(overrides)
    return item


def staged(
    requirement: dict, declaration: dict, evidence: list[dict]
) -> tuple[OverallStatus, tuple]:
    """分段路径：解析 → 编译 → 筛选 → 逐项判定 → 归并。"""
    parsed_requirement = EvidenceRequirement.from_dict(requirement)
    parsed_declaration = EvidenceDeclaration.from_dict(declaration)
    items = tuple(EvidenceObject.from_dict(item) for item in evidence)
    specs = compile_requirement(parsed_requirement)
    screen = validate_evidence(items, parsed_requirement.proposition, SNAPSHOT)
    results = evaluate_obligations(
        specs, parsed_requirement.proposition, parsed_declaration, screen
    )
    return derive_overall(results), results


# (name, requirement, declaration, evidence, expected overall)
CASES: tuple[tuple[str, dict, dict, list[dict], OverallStatus], ...] = (
    (
        "exists_witness_on_incomplete_data",
        requirement_dict("EXISTS"),
        declaration_dict("declared_only"),
        [evidence_dict()],
        OverallStatus.SATISFIED,
    ),
    (
        "exists_no_witness_in_verified_scope",
        requirement_dict("EXISTS"),
        declaration_dict(),
        [],
        OverallStatus.UNSATISFIED,
    ),
    (
        "exists_no_witness_outside_scope",
        requirement_dict("EXISTS"),
        declaration_dict("declared_only"),
        [],
        OverallStatus.INDETERMINATE,
    ),
    (
        "exists_witness_with_short_coverage",
        requirement_dict("EXISTS"),
        declaration_dict(covers=False),
        [evidence_dict()],
        OverallStatus.SATISFIED,
    ),
    (
        "exists_candidate_only",
        requirement_dict("EXISTS"),
        declaration_dict("declared_only"),
        [evidence_dict(claim_verified=False)],
        OverallStatus.INDETERMINATE,
    ),
    (
        "absent_proven_in_verified_complete_scope",
        requirement_dict("ABSENT"),
        declaration_dict(),
        [],
        OverallStatus.SATISFIED,
    ),
    (
        "absent_counterexample_found",
        requirement_dict("ABSENT"),
        declaration_dict(),
        [evidence_dict()],
        OverallStatus.UNSATISFIED,
    ),
    (
        "absent_candidate_blocks_proven_absent",
        requirement_dict("ABSENT"),
        declaration_dict(),
        [evidence_dict(claim_verified=False)],
        OverallStatus.INDETERMINATE,
    ),
    (
        "absent_zero_results_do_not_prove_absent",
        requirement_dict("ABSENT"),
        declaration_dict("declared_only"),
        [],
        OverallStatus.INDETERMINATE,
    ),
    (
        "absent_short_coverage_is_unknown",
        requirement_dict("ABSENT"),
        declaration_dict(covers=False),
        [],
        OverallStatus.INDETERMINATE,
    ),
    (
        "absent_truncated_query_is_unknown",
        requirement_dict("ABSENT"),
        declaration_dict(query="truncated"),
        [],
        OverallStatus.INDETERMINATE,
    ),
)


class OneStepJudgeTests(unittest.TestCase):
    """judge_from_dict 与分段路径、run_judgment 三者一致，且语义不被放宽。"""

    def test_matches_staged_composition_for_every_case(self) -> None:
        for name, requirement, declaration, evidence, expected in CASES:
            with self.subTest(case=name):
                overall, results = judge_from_dict(
                    requirement, declaration, evidence, SNAPSHOT
                )
                staged_overall, staged_results = staged(requirement, declaration, evidence)
                self.assertIs(overall, staged_overall)
                self.assertEqual(results, staged_results)

    def test_matches_run_judgment_on_parsed_models(self) -> None:
        for name, requirement, declaration, evidence, expected in CASES:
            with self.subTest(case=name):
                expected_overall, expected_results = run_judgment(
                    EvidenceRequirement.from_dict(requirement),
                    EvidenceDeclaration.from_dict(declaration),
                    tuple(EvidenceObject.from_dict(item) for item in evidence),
                    SNAPSHOT,
                )
                overall, results = judge_from_dict(
                    requirement, declaration, evidence, SNAPSHOT
                )
                self.assertIs(overall, expected_overall)
                self.assertEqual(results, expected_results)

    def test_expected_overall_per_case(self) -> None:
        for name, requirement, declaration, evidence, expected in CASES:
            with self.subTest(case=name):
                overall, _ = judge_from_dict(requirement, declaration, evidence, SNAPSHOT)
                self.assertIs(overall, expected)

    def test_accepts_empty_evidence_list(self) -> None:
        overall, results = judge_from_dict(
            requirement_dict("EXISTS"), declaration_dict("declared_only"), [], SNAPSHOT
        )
        self.assertIs(overall, OverallStatus.INDETERMINATE)
        self.assertEqual(len(results), 1)

    def test_does_not_mutate_caller_input(self) -> None:
        requirement = requirement_dict("ABSENT")
        declaration = declaration_dict()
        evidence = [evidence_dict()]
        before = copy.deepcopy((requirement, declaration, evidence))
        judge_from_dict(requirement, declaration, evidence, SNAPSHOT)
        self.assertEqual((requirement, declaration, evidence), before)


class OneStepReceiptTests(unittest.TestCase):
    """receipt_from_dict 等价于 judge + build_receipt，且收据可自检可重放。"""

    def test_equals_manual_build_receipt(self) -> None:
        requirement = requirement_dict("ABSENT")
        declaration = declaration_dict()
        evidence = [evidence_dict(claim_verified=False)]
        parsed_requirement = EvidenceRequirement.from_dict(requirement)
        parsed_declaration = EvidenceDeclaration.from_dict(declaration)
        parsed_evidence = tuple(EvidenceObject.from_dict(item) for item in evidence)
        overall, results = run_judgment(
            parsed_requirement, parsed_declaration, parsed_evidence, SNAPSHOT
        )
        manual = build_receipt(
            parsed_requirement,
            parsed_declaration,
            parsed_evidence,
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="file://snap-1.json",
        )
        receipt = receipt_from_dict(
            requirement, declaration, evidence, SNAPSHOT, "file://snap-1.json"
        )
        self.assertIsInstance(receipt, JudgmentReceipt)
        self.assertEqual(receipt.to_dict(), manual.to_dict())
        self.assertEqual(receipt.receipt_digest, manual.receipt_digest)

    def test_receipt_verifies_and_replays(self) -> None:
        requirement = requirement_dict("EXISTS")
        declaration = declaration_dict()
        evidence = [evidence_dict()]
        receipt = receipt_from_dict(
            requirement, declaration, evidence, SNAPSHOT, "file://snap-1.json"
        )
        self.assertTrue(verify_receipt(receipt).valid)
        payload = snapshot_payload(
            EvidenceRequirement.from_dict(requirement),
            EvidenceDeclaration.from_dict(declaration),
            tuple(EvidenceObject.from_dict(item) for item in evidence),
        )
        result = replay_judgment(receipt, lambda: payload)
        self.assertIs(result.status, ReplayStatus.MATCH)

    def test_receipt_does_not_change_verdict(self) -> None:
        requirement = requirement_dict("ABSENT")
        declaration = declaration_dict("declared_only")
        receipt = receipt_from_dict(
            requirement, declaration, [], SNAPSHOT, "file://snap-1.json"
        )
        overall, _ = judge_from_dict(requirement, declaration, [], SNAPSHOT)
        self.assertIs(receipt.overall, overall)


class StrictnessTests(unittest.TestCase):
    """入口不得填默认值、不得吞掉未知、不得接受非 wire 输入。"""

    def test_missing_field_still_raises(self) -> None:
        declaration = declaration_dict()
        basis = dict(declaration["coverage_verification"]["basis"])
        basis.pop("basis_refs")
        declaration["coverage_verification"]["basis"] = basis
        with self.assertRaises(ERCValidationError) as caught:
            judge_from_dict(requirement_dict(), declaration, [evidence_dict()], SNAPSHOT)
        self.assertIn("basis_refs", str(caught.exception))

    def test_missing_gaps_is_not_defaulted(self) -> None:
        declaration = declaration_dict()
        declaration.pop("gaps")
        with self.assertRaises(ERCValidationError) as caught:
            judge_from_dict(requirement_dict(), declaration, [], SNAPSHOT)
        self.assertIn("gaps", str(caught.exception))

    def test_unknown_field_still_raises(self) -> None:
        requirement = requirement_dict()
        requirement["proposition"]["tolerance"] = 3
        with self.assertRaises(ERCValidationError) as caught:
            judge_from_dict(requirement, declaration_dict(), [], SNAPSHOT)
        self.assertIn("unknown field", str(caught.exception))

    def test_unknown_gate_values_are_preserved_not_collapsed(self) -> None:
        declaration = declaration_dict(
            "declared_only", pagination_exhausted=None, parse_errors=None
        )
        parsed = EvidenceDeclaration.from_dict(declaration)
        self.assertIsNone(parsed.coverage_verification.basis.pagination_exhausted)
        self.assertIsNone(parsed.coverage_verification.basis.parse_errors)
        overall, _ = judge_from_dict(
            requirement_dict("ABSENT"), declaration, [], SNAPSHOT
        )
        self.assertIs(overall, OverallStatus.INDETERMINATE)

    def test_evidence_must_be_a_list(self) -> None:
        for bad in (evidence_dict(), "hello", b"hello", 3, None):
            with self.subTest(value=type(bad).__name__):
                with self.assertRaises(ERCValidationError) as caught:
                    judge_from_dict(
                        requirement_dict(), declaration_dict(), bad, SNAPSHOT
                    )
                self.assertIn("evidence: expected a list", str(caught.exception))

    def test_evidence_item_must_be_an_object_and_reports_index(self) -> None:
        with self.assertRaises(ERCValidationError) as caught:
            judge_from_dict(
                requirement_dict(), declaration_dict(), [evidence_dict(), 3], SNAPSHOT
            )
        self.assertIn("evidence[1]", str(caught.exception))

    def test_snapshot_id_must_be_non_empty_str(self) -> None:
        for bad in ("", None, 1):
            with self.subTest(value=repr(bad)):
                with self.assertRaises(ERCValidationError) as caught:
                    judge_from_dict(
                        requirement_dict(), declaration_dict(), [], bad
                    )
                self.assertIn("snapshot_id", str(caught.exception))

    def test_input_snapshot_ref_must_be_non_empty_str(self) -> None:
        for bad in ("", None, 1):
            with self.subTest(value=repr(bad)):
                with self.assertRaises(ERCValidationError) as caught:
                    receipt_from_dict(
                        requirement_dict(), declaration_dict(), [], SNAPSHOT, bad
                    )
                self.assertIn("input_snapshot_ref", str(caught.exception))

    def test_models_are_not_accepted_in_place_of_wire_input(self) -> None:
        with self.assertRaises(ERCValidationError):
            judge_from_dict(
                EvidenceRequirement.from_dict(requirement_dict()),
                declaration_dict(),
                [],
                SNAPSHOT,
            )


class PublicSurfaceTests(unittest.TestCase):
    """冻结的公开接口面不变：入口不进 ``erc.__all__``，只从 models 导入。"""

    def test_entries_are_not_exported_from_package(self) -> None:
        self.assertNotIn("judge_from_dict", erc.__all__)
        self.assertNotIn("receipt_from_dict", erc.__all__)
        self.assertFalse(hasattr(erc, "judge_from_dict"))
        self.assertFalse(hasattr(erc, "receipt_from_dict"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
