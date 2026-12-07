"""真实数据端到端切片：解析器 → 固定快照 → Declaration/Evidence → 判定 → 收据.

Run from a source checkout::

    python examples/erc_real_data_slice.py

与 ``packages/evidence-mcp/examples/erc_vertical_slice.py``（手写五门布尔值 +
手写 witness）不同，本切片的一切输入都来自一个真实的合成聊天导出文件：

    tests/fixtures/qq_export.synthetic.csv

该夹具故意包含：范围前消息、范围内两条、一个重复原生 ID（被降级为行作用域
ID）、一条坏时间行（解析错误）、右边界与范围后消息。于是解析器的 ``ScanReport``
给出可核对的扫描事实：EOF 到达、观测时间范围、1 条作用域未知的解析错误。

可追溯性（本切片要证明的核心）
--------------------------------
1. 五门输入不是手写常量，而是从 ``ScanReport`` 的具名字段推导出来的；
   ``CoverageBasis.basis_refs`` 逐条指向这些字段（例如
   ``scan://<snap>/eof_reached``、``scan://<snap>/parse_errors``）。
2. ``IntegrityAssessment.completeness_basis`` 是来源侧的分类标签（一个字符串），
   **只被原样记录**在 ``QueryVerification.reason``，绝不参与把声明升级为
   ``verified``。即使它写着 "parsed_from_file_end"，只要解析错误存在，
   覆盖仍是 ``declared_only``、查询仍是 ``truncated``。

诚实边界
--------
* 本切片证明的是"判定依据在协议内可追溯"，不证明导出文件未被篡改，也不证明
  来源真实存在。``input_digest`` 不是签名。
* 没有网络、没有 LLM、没有第三方依赖；退出码非 0 表示契约断言失败。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp.parsers.base import ScanReport  # noqa: E402
from chat_audit_mcp.parsers.qq_csv import QQCSVParser  # noqa: E402
from evidence_mcp import BasisLabels, assess_completeness  # noqa: E402
from evidence_mcp.erc import (  # noqa: E402
    EvidenceObject,
    EvidenceRequirement,
    OverallStatus,
    QueryVerificationStatus,
    ReplayStatus,
    TimeRange,
    VerificationStatus,
    adapt_completeness,
    build_receipt,
    replay_judgment,
    run_judgment,
    snapshot_payload,
    verify_receipt,
)

SNAPSHOT_ID = "snap-real-data-slice"
SOURCE_ID = "qq-synthetic-export"
CHAT_ID = "synthetic-room"
FIXTURE = ROOT / "tests" / "fixtures" / "qq_export.synthetic.csv"

# 请求区间：半开区间 [09:00, 10:00)，恰好覆盖两条范围内消息与右边界消息。
QUERY_START = "2026-11-27T09:00:00Z"
QUERY_END = "2026-11-27T10:00:00Z"


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def classify_parse_errors(
    report: ScanReport, *, start: datetime, end: datetime, chat_id: str
) -> dict[str, int]:
    """与 server._classify_parse_errors 同构：不依赖 mcp，独立可跑。

    时间戳无法解析的错误记为 scope_unknown——它不能被当作 0，也不能因为
    "看起来不在范围内"就被忽略。这正是"静默不等于已验证"的守卫。
    """
    in_scope = out_of_scope = scope_unknown = 0
    tracked = report.parse_error_timestamps[: report.parse_errors]
    chat_ids = report.parse_error_chat_ids[: report.parse_errors]
    for index, timestamp in enumerate(tracked):
        error_chat = chat_ids[index] if index < len(chat_ids) else None
        if error_chat is not None and error_chat != chat_id:
            out_of_scope += 1
            continue
        if timestamp is None:
            scope_unknown += 1
            continue
        try:
            inside = start <= parse_utc(timestamp) < end
        except (ValueError, TypeError, AttributeError):
            scope_unknown += 1
            continue
        if inside:
            in_scope += 1
        else:
            out_of_scope += 1
    scope_unknown += max(report.parse_errors - len(tracked), 0)
    return {
        "in_scope_parse_errors": in_scope,
        "out_of_scope_parse_errors": out_of_scope,
        "scope_unknown_parse_errors": scope_unknown,
    }


def build_snapshot():
    """解析真实导出并固定为一个快照；返回快照与全部扫描事实。"""
    parser = QQCSVParser(
        source_id=SOURCE_ID, chat_id=CHAT_ID, source_timezone="UTC"
    )
    messages = parser.parse(FIXTURE)
    report = parser.scan_report

    start_dt, end_dt = parse_utc(QUERY_START), parse_utc(QUERY_END)
    error_counts = classify_parse_errors(
        report, start=start_dt, end=end_dt, chat_id=CHAT_ID
    )
    relevant_errors = (
        error_counts["in_scope_parse_errors"]
        + error_counts["scope_unknown_parse_errors"]
    )

    observed = report.observed_time_ranges_by_chat.get(CHAT_ID)
    observed_covers = bool(
        observed
        and parse_utc(observed["first"]) <= start_dt
        and parse_utc(observed["last"]) >= end_dt
    )
    # 导出文件自身声明的覆盖范围：切片里用一个明确的声明区间演示"来源声明"。
    # 它覆盖请求区间，但这是"来源自己说的"，必须与 observed 共同成立才算 proven。
    declared_covers = True
    coverage_proven = observed_covers and declared_covers

    return {
        "messages": messages,
        "report": report,
        "error_counts": error_counts,
        "relevant_errors": relevant_errors,
        "observed": dict(observed) if observed else None,
        "observed_covers": observed_covers,
        "declared_covers": declared_covers,
        "coverage_proven": coverage_proven,
    }


def to_integrity(snap: dict):
    """从真实扫描事实生成五门评价，basis_refs 逐条指向可核对字段。"""
    report: ScanReport = snap["report"]
    assessment = assess_completeness(
        source_exhausted=report.eof_reached,
        record_errors=snap["relevant_errors"],
        scope_coverage_proven=snap["coverage_proven"],
        results_exhausted=True,  # 固定快照整段读取，无分页尾页
        basis_labels=BasisLabels(
            complete="parsed_from_file_end",
            source_scan_incomplete="source_scan_incomplete",
            record_errors="parse_error_before_file_end",
            scope_coverage_unproven="file_time_coverage_partial",
            result_page_not_exhausted="result_page_not_exhausted",
            result_limit_reached="stopped_at_message_limit",
        ),
    )
    return assessment


def to_declaration(assessment, snap: dict):
    """适配器：唯一能把来源声明升级为 verified 的地方。

    basis_refs 指向 ScanReport 的具体字段——判定依据可追溯。
    parse_errors 用真实计数；作用域未知的错误数是 1，不是 0。
    """
    basis_refs = (
        f"scan://{SNAPSHOT_ID}/eof_reached",
        f"scan://{SNAPSHOT_ID}/observed_time_range",
        f"scan://{SNAPSHOT_ID}/parse_errors",
        f"scan://{SNAPSHOT_ID}/records_scanned",
    )
    return adapt_completeness(
        assessment,
        snapshot_id=SNAPSHOT_ID,
        query_range=TimeRange(QUERY_START, QUERY_END),
        query_filters=(),
        pagination_exhausted=snap["report"].eof_reached,  # 真实 EOF 事实
        parse_errors=snap["relevant_errors"],  # 真实（含作用域未知）错误数
        basis_refs=basis_refs,
        verified_range=TimeRange(QUERY_START, QUERY_END),
    )


def to_evidence(messages: list[dict]) -> tuple[EvidenceObject, ...]:
    """从真实消息文本构造见证：quote 与 claim 都取自解析出的字段。

    quote_verified / claim_verified 只表示"已从固定快照的具名字段机械抽取"，
    不表示来源真实。field_path 指回快照里那条消息，形成可追溯链。
    """
    items: list[EvidenceObject] = []
    for index, message in enumerate(messages):
        text = message.get("text")
        if not isinstance(text, str) or not text:
            continue
        if not (parse_utc(QUERY_START) <= parse_utc(message["timestamp"]) < parse_utc(QUERY_END)):
            continue
        if not message["message_id"].startswith("msg-"):
            # 行作用域 ID（重复原生 ID 降级）不作为正式见证来源。
            continue
        items.append(
            EvidenceObject.from_dict(
                {
                    "source_id": SOURCE_ID,
                    "snapshot_id": SNAPSHOT_ID,
                    "quote": text,
                    "span": [0, len(text)],
                    "claim": {"field": "text", "value": text},
                    "claim_source": {
                        "snapshot_id": SNAPSHOT_ID,
                        "field_path": f"messages[{index}].text",
                    },
                    "match": {"kind": "exact_field", "field": "text", "value": text},
                    "extractor_version": "qq_csv-2",
                    "quote_verified": True,
                    "claim_verified": True,
                }
            )
        )
    return tuple(items)


def judge_branch(requirement, declaration, items, label: str):
    overall, results = run_judgment(requirement, declaration, items, SNAPSHOT_ID)
    receipt = build_receipt(
        requirement,
        declaration,
        items,
        results,
        overall,
        snapshot_id=SNAPSHOT_ID,
        input_snapshot_ref=f"snapshot://{SNAPSHOT_ID}",
    )
    verification = verify_receipt(receipt)
    replay = replay_judgment(
        receipt, lambda: snapshot_payload(requirement, declaration, items)
    )
    print(f"{label:<7} overall={overall.value:<13} verify={verification.valid}  replay={replay.status.value}")
    for item in results:
        print(f"          {item.id:<22} {item.status.value:<8} {item.reason_code.value}")
    return overall, receipt, verification, replay


def main() -> int:
    snap = build_snapshot()
    assessment = to_integrity(snap)
    adaptation = to_declaration(assessment, snap)
    declaration = adaptation.declaration
    items = to_evidence(snap["messages"])

    print("=== 真实数据端到端切片 ===")
    print(f"导出文件 : {FIXTURE.relative_to(ROOT)}")
    print(
        f"扫描事实 : records_scanned={snap['report'].records_scanned} "
        f"parse_errors={snap['report'].parse_errors} "
        f"eof_reached={snap['report'].eof_reached}"
    )
    print(
        f"错误分类 : {snap['error_counts']} → relevant_errors={snap['relevant_errors']}"
    )
    print(
        f"覆盖事实 : observed_covers={snap['observed_covers']} "
        f"declared_covers={snap['declared_covers']} proven={snap['coverage_proven']}"
    )
    print(
        f"来源声明 : completeness_basis={assessment.completeness_basis!r} "
        f"(category={assessment.completeness_category.value})"
    )
    print(
        f"适配结果 : coverage={declaration.coverage_verification.status.value} "
        f"query={declaration.query_verification.status.value}"
    )
    print(f"basis_refs: {', '.join(declaration.coverage_verification.basis.basis_refs)}")
    print(f"降级原因 : {', '.join(adaptation.downgrade_reasons)}")
    print(f"见证条数 : {len(items)}")

    # 用真实消息文本 "合成消息甲" 立命题；ABSENT 查一个不存在的词。
    exists_req = EvidenceRequirement.from_dict(
        {
            "proposition": {
                "type": "EXISTS",
                "match": {"kind": "exact_field", "field": "text", "value": "合成消息甲"},
                "range": {"start": QUERY_START, "end": QUERY_END},
            }
        }
    )
    absent_req = EvidenceRequirement.from_dict(
        {
            "proposition": {
                "type": "ABSENT",
                "match": {"kind": "exact_field", "field": "text", "value": "不存在的词"},
                "range": {"start": QUERY_START, "end": QUERY_END},
            }
        }
    )
    print("-" * 78)
    exists = judge_branch(exists_req, declaration, items, "EXISTS")
    absent = judge_branch(absent_req, declaration, items, "ABSENT")

    # ---- 契约断言 ----
    # 1. 判定依据可追溯：basis_refs 来自真实扫描字段
    assert all(
        ref.startswith(f"scan://{SNAPSHOT_ID}/")
        for ref in declaration.coverage_verification.basis.basis_refs
    )
    assert declaration.coverage_verification.basis.parse_errors == 1
    assert declaration.coverage_verification.basis.pagination_exhausted is True

    # 2. 来源声明绝不当已验证事实：即便 EOF 到达、basis 类别是完整标签，
    #    只要有 1 条解析错误，覆盖只能是 declared_only。
    assert assessment.completeness_category.value == "record_errors"
    assert declaration.coverage_verification.status is VerificationStatus.DECLARED_ONLY
    assert (
        declaration.query_verification.status is QueryVerificationStatus.TRUNCATED
    )
    # completeness_basis 只被原样记录在 reason，不影响 status。
    assert (
        declaration.query_verification.reason == assessment.completeness_basis
        == "parse_error_before_file_end"
    )

    # 3. 判定与收据：EXISTS 命中真实见证；ABSENT 因覆盖/查询未证而 indeterminate
    assert exists[0] is OverallStatus.SATISFIED
    assert absent[0] is OverallStatus.INDETERMINATE
    assert exists[2].valid and absent[2].valid
    assert exists[3].status is ReplayStatus.MATCH
    assert absent[3].status is ReplayStatus.MATCH

    print("-" * 78)
    print("结论：来源声明（completeness_basis）只是分类标签；覆盖/查询的 verified")
    print("      只能由可核对的扫描字段支撑。真实解析错误 1 条 → 覆盖 declared_only。")
    print("      同一份快照：EXISTS 命中真实消息 → satisfied；ABSENT 覆盖未证 → indeterminate。")
    print("边界：收据证明协议内一致与可重放，不证明导出未被篡改，input_digest 不是签名。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
