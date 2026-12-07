"""真实数据端到端切片的回归锁（解析器 → 快照 → ERC → 收据）。

覆盖 ``examples/erc_real_data_slice.py`` 的关键不变量；输入取自真实合成导出
``tests/fixtures/qq_export.synthetic.csv``，而非手写布尔值。重点守护两条：

1. 覆盖/查询完整性的判定依据可追溯到 ScanReport 的具名字段；
2. 来源声明 completeness_basis 只被原样记录，绝不升级为 verified。

放在主项目 tests/ 而非 tests/erc/，因为本切片跨两个包（解析器 + ERC），
属于集成层；ERC 分层测试须保持对解析器的零依赖。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    OverallStatus,
    QueryVerificationStatus,
    ReplayStatus,
    VerificationStatus,
)

import erc_real_data_slice as slice  # noqa: E402


class RealDataSliceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = slice.build_snapshot()
        cls.assessment = slice.to_integrity(cls.snap)
        cls.adaptation = slice.to_declaration(cls.assessment, cls.snap)
        cls.declaration = cls.adaptation.declaration
        cls.items = slice.to_evidence(cls.snap["messages"])

    def test_parse_facts_come_from_real_export(self):
        """扫描事实来自真实文件，不是硬编码常量。"""
        self.assertEqual(self.snap["report"].records_scanned, 7)
        self.assertEqual(self.snap["report"].parse_errors, 1)
        self.assertTrue(self.snap["report"].eof_reached)
        # 坏时间行的错误时间戳为 None → 作用域未知，算进 relevant_errors。
        self.assertEqual(self.snap["error_counts"]["scope_unknown_parse_errors"], 1)
        self.assertEqual(self.snap["relevant_errors"], 1)

    def test_coverage_basis_refs_are_traceable_to_scan_fields(self):
        """basis_refs 逐条指向快照的具名扫描字段。"""
        basis = self.declaration.coverage_verification.basis
        refs = basis.basis_refs
        self.assertTrue(refs)
        for ref in refs:
            with self.subTest(ref=ref):
                self.assertTrue(ref.startswith(f"scan://{slice.SNAPSHOT_ID}/"))
        joined = " ".join(refs)
        for field in ("eof_reached", "observed_time_range", "parse_errors", "records_scanned"):
            with self.subTest(field=field):
                self.assertIn(field, joined)
        # basis 里的数字就是真实扫描计数，未被静默改成 0。
        self.assertIs(basis.parse_errors, 1)
        self.assertIs(basis.pagination_exhausted, True)

    def test_source_claim_is_never_promoted_to_verified(self):
        """来源声明只是分类标签，不把声明升级为 verified。"""
        # 声明标签是"完整"语义，但存在解析错误 → 类别是 record_errors。
        self.assertEqual(self.assessment.completeness_category.value, "record_errors")
        self.assertEqual(
            self.assessment.completeness_basis, "parse_error_before_file_end"
        )
        self.assertIs(
            self.declaration.coverage_verification.status,
            VerificationStatus.DECLARED_ONLY,
        )
        self.assertIs(
            self.declaration.query_verification.status,
            QueryVerificationStatus.TRUNCATED,
        )
        # completeness_basis 只被原样放进 reason，不参与 status 判定。
        self.assertEqual(
            self.declaration.query_verification.reason,
            self.assessment.completeness_basis,
        )
        # declared_only 不得携带 verified_range。
        self.assertIsNone(self.declaration.coverage_verification.verified_range)

    def test_downgrade_reasons_record_the_gap(self):
        self.assertIn("QUERY_TRUNCATED", self.adaptation.downgrade_reasons)
        self.assertIn("COVERAGE_NOT_PROVEN", self.adaptation.downgrade_reasons)

    def test_evidence_comes_from_real_messages(self):
        """见证的 quote/claim 来自解析出的真实消息文本。"""
        self.assertEqual(len(self.items), 2)
        texts = {item.quote for item in self.items}
        self.assertEqual(texts, {"合成消息甲", "合成消息乙"})
        for item in self.items:
            with self.subTest(item=item.quote):
                self.assertEqual(item.claim.value, item.quote)
                self.assertEqual(item.match.value, item.quote)
                self.assertEqual(item.claim_source.snapshot_id, slice.SNAPSHOT_ID)
                self.assertTrue(item.claim_source.field_path.startswith("messages["))

    def test_end_to_end_verdict_and_receipt(self):
        """同快照：EXISTS 命中真实见证 → satisfied；ABSENT 覆盖未证 → indeterminate。"""
        exists_req = slice.EvidenceRequirement.from_dict(
            {
                "proposition": {
                    "type": "EXISTS",
                    "match": {"kind": "exact_field", "field": "text", "value": "合成消息甲"},
                    "range": {"start": slice.QUERY_START, "end": slice.QUERY_END},
                }
            }
        )
        absent_req = slice.EvidenceRequirement.from_dict(
            {
                "proposition": {
                    "type": "ABSENT",
                    "match": {"kind": "exact_field", "field": "text", "value": "不存在的词"},
                    "range": {"start": slice.QUERY_START, "end": slice.QUERY_END},
                }
            }
        )
        exists = slice.judge_branch(exists_req, self.declaration, self.items, "EXISTS")
        absent = slice.judge_branch(absent_req, self.declaration, self.items, "ABSENT")

        self.assertIs(exists[0], OverallStatus.SATISFIED)
        self.assertIs(absent[0], OverallStatus.INDETERMINATE)
        for name, branch in (("EXISTS", exists), ("ABSENT", absent)):
            with self.subTest(branch=name):
                self.assertTrue(branch[2].valid, branch[2].reason_codes)
                self.assertIs(branch[3].status, ReplayStatus.MATCH, branch[3].reason_codes)


if __name__ == "__main__":
    unittest.main()
