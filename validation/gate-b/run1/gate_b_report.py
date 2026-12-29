"""按 Gate B 第 5 节要求生成四段式回报（含规格歧义 finding）。"""
import platform
import sys

from importlib.metadata import version
from datetime import datetime, timezone
from pathlib import Path

from evidence_mcp import EvidenceRequest
from evidence_mcp.conformance import check_adapter_contract, run_standard_suite

from adapter import SerialLogAdapter

BASE = Path(__file__).resolve().parent
LOG = str(BASE / "serial_log.csv")
ADAPTER = str(BASE / "adapter.py")
adapter = SerialLogAdapter(LOG)
request = EvidenceRequest(
    start=datetime(2026, 1, 1, tzinfo=timezone.utc),
    end=datetime(2026, 2, 1, tzinfo=timezone.utc),
)
report = run_standard_suite(adapter, request)
adapter_report = check_adapter_contract(adapter, request)

print("1. 适配器源码")
print(f"   {ADAPTER}（数据源 {LOG}，由 generate_log.py 生成）")
print()
print("2. report.summary() 完整原文")
print(f"   {report.summary()}")
print(f"   adapter track: {adapter_report.summary()}")
print()
print("3. 运行命令与环境")
print("   python -B run_demo.py")
print(f"   Python {platform.python_version()} | evidence-mcp {version('evidence-mcp')} | "
      f"{platform.system()} {platform.release()}")
print()
print("4. 文档不清楚或不得不猜测之处（findings）")
findings = [
    "F1 覆盖证明的最小充分条件：冻结文档只规定 basis_refs 必须让核验者重建完整扫描，"
    "未规定帧序号连续性、采样间隔与 EOF 三者是否足以构成证明，也未规定编号不从 0 开始时如何反推请求区间；"
    "本实现按固定 10s 间隔 + 连续 seq 无缺 + 零解析错误 + 读到 EOF 处理。",
    "F2 不可定位损坏行对覆盖门的影响：冻结文档明确要求把时间戳无法恢复的损坏行保守计入 record_errors，"
    "但未明确它是否同时令 scope_coverage_proven=False；本实现按 False（已知覆盖不成立）处理。",
    "F3 cap_has_more=False 的证明条件：冻结文档说“不自行施加上限的适配器可以肯定地排除上限遗漏”，"
    "未明确请求带 max_messages 且匹配数未达上限时是否仍可报 False；CLARIFICATIONS #3 补了这一句，"
    "但其自述为非规范辅助，与冻结文档冲突时以冻结文档为准。本实现在读完整个文件后按已确认无截断报 False。",
    "F4 basis_refs 的粒度与命名格式：只要求非空且唯一，未规定行号区间、seq 区间、缺口区间能否混用；"
    "本实现混用 snapshot-1:line-1:line-N、snapshot-1:seq-a..b、snapshot-1:gap-seq-a..b、snapshot-1:line-N:parse-error。",
    "F5 公开文档未提及 default_request() 与 ConformanceReport.failures 是属性（CLARIFICATIONS #8 才补充）。",
    "F6 32/32 的语义边界：CLARIFICATIONS #9 指出 27 项为库自检、5 项为结构检查，0 项验证门值语义诚实；"
    "建议冻结文档直接写明对外措辞应为“通过结构一致性套件（32/32），门映射诚实性由随附说明自述”。",
    "F7 多闸门失败时的 reason 优先级未说明：source_exhausted=False 且 record_errors=None 时，"
    "assess() 输出的 completeness_basis 是 record_errors 而非 source_scan_incomplete（实测："
    "EvidenceBundle(False, None, None, None, None, ('r',)).assess() -> partial / record_errors）。"
    "未知被降级为失败值后先命中错误计数，与直觉顺序不一致，建议文档写明优先级。",
    "F8 失败态检查总数会变化：适配器抛异常或返回错类型时，套件输出 FAIL 28/29 而非 32，"
    "A03/A04/A05 因拿不到有效 bundle 被跳过；文档只写 32/32，未说明失败时分母会缩为 29。",
    "F9 适用边界措辞冲突：00_START_HERE_zh.md 以 RAG 零命中为典型场景，"
    "而冻结文档 4.6 写“尚未覆盖 RAG / Agent 工具输出”；建议明确“受控数据源 vs 开放世界检索”的适用边界，"
    "避免参与者误以为装包即可为全网检索背书。",
]
for i, item in enumerate(findings, start=1):
    print(f"   {item}")
print()
print("零结果不自动支持 ABSENT：断电窗口 matched=0，但 seq 120..149 缺口使 "
      "scope_coverage_proven=False，因此判定为 partial / scope_coverage_unproven，"
      "只能说“未在该窗口发现记录”，不能说“该窗口不存在超温”。")
print()
print(f"结构一致性结论：{report.summary()}；门映射诚实性由本说明与 run_demo.py 六场景自述。")
sys.exit(0 if report.ok else 1)
