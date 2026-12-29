"""STM32 串口日志适配器的场景验证。"""
from datetime import datetime, timezone
from pathlib import Path

from evidence_mcp import EvidenceRequest, FetchStatus, assess_completeness
from evidence_mcp.conformance import run_standard_suite

from adapter import SerialLogAdapter

BASE = Path(__file__).resolve().parent
LOG = BASE / "serial_log.csv"
LOG_CORRUPT = BASE / "serial_log_corrupt.csv"
adapter = SerialLogAdapter(LOG)
corrupt_adapter = SerialLogAdapter(LOG_CORRUPT)


def req(start: str, end: str, max_messages: int | None = None) -> EvidenceRequest:
    return EvidenceRequest(
        start=datetime.fromisoformat(start.replace("Z", "+00:00")),
        end=datetime.fromisoformat(end.replace("Z", "+00:00")),
        max_messages=max_messages,
    )


cases = [
    ("正常窗口 00:00-00:20", adapter, req("2026-01-01T00:00:00Z", "2026-01-01T00:20:00Z")),
    ("断电缺口 00:20-00:25", adapter, req("2026-01-01T00:20:00Z", "2026-01-01T00:25:00Z")),
    ("乱码帧 00:30-00:31", adapter, req("2026-01-01T00:30:00Z", "2026-01-01T00:31:00Z")),
    ("结果上限 5 条 00:00-00:20", adapter, req("2026-01-01T00:00:00Z", "2026-01-01T00:20:00Z", 5)),
    ("整段声明范围 00:00-01:00", adapter, req("2026-01-01T00:00:00Z", "2026-01-01T01:00:00Z")),
    ("时间戳不明损坏行 00:40-00:41", corrupt_adapter,
     req("2026-01-01T00:40:00Z", "2026-01-01T00:41:00Z")),
]

for name, target, request in cases:
    bundle = target.collect_evidence(request)
    verdict = bundle.assess()
    d = target.diagnostics
    print(f"=== {name} ===")
    print(f"  source_exhausted={bundle.source_exhausted} record_errors={bundle.record_errors} "
          f"scope_coverage_proven={bundle.scope_coverage_proven} "
          f"results_exhausted={bundle.results_exhausted} cap_has_more={bundle.cap_has_more}")
    print(f"  matched={d['matched_count']} seq_gaps={d['seq_gaps']} "
          f"unlocated_error={d['unknown_ts_error']}")
    print(f"  basis_refs={list(bundle.basis_refs)[:4]}")
    print(f"  => {verdict.fetch_status.value} / {verdict.completeness_basis} "
          f"(complete={verdict.complete_for_requested_scope})")

print("=== 文件读取失败（终态另行报告）===")
missing = SerialLogAdapter(BASE / "NOT_EXIST.csv")
b = missing.collect_evidence(cases[0][2])
print(f"  五个闸门: {b.source_exhausted}, {b.record_errors}, {b.scope_coverage_proven}, "
      f"{b.results_exhausted}, {b.cap_has_more}")
terminal = assess_completeness(
    source_exhausted=True, record_errors=0, scope_coverage_proven=True,
    results_exhausted=True, result_limit_reached=False,
    terminal_status=FetchStatus.FAILED,
)
print(f"  => {terminal.fetch_status.value} / {terminal.completeness_basis} "
      f"(complete={terminal.complete_for_requested_scope})")

print("=== 公开一致性套件 ===")
report = run_standard_suite(adapter, cases[0][2])
print(report.summary())
assert report.ok, report.summary()
