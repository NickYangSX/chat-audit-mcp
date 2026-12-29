"""读取真实 STM32 串口日志的证据适配器，只依赖公开 evidence_mcp API。"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evidence_mcp import EvidenceBundle, EvidenceRequest

UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z$")
TS_IN_LINE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")


def parse_utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class SerialLogAdapter:
    """把串口抓包 CSV 的事实如实映射到五个闸门。

    覆盖证明来自：完整读到 EOF + 帧序号按固定采样间隔连续无缺 +
    窗口内零解析错误 + 无时间戳不明的损坏行。
    """

    def __init__(self, path: str | Path, snapshot_id: str = "snapshot-1"):
        self.path = Path(path)
        self.snapshot_id = snapshot_id
        self.diagnostics: dict = {}

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        # 只支持整文件顺序扫描；不支持的过滤/分页全部如实标为未知
        if request.query_filters or request.offset != 0 or request.page_size is not None:
            self.diagnostics = {"reason": "unsupported_filters"}
            return EvidenceBundle(None, None, None, None, None)

        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            self.diagnostics = {"reason": "read_failed", "error": str(exc)}
            return EvidenceBundle(None, None, None, None, None)

        lines = text.splitlines()
        declared_start = declared_end = None
        interval = None
        valid: list[tuple[int, datetime, int]] = []
        errors_in_range = 0
        unknown_ts_error = False
        error_refs: list[str] = []

        for line_no, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                m = re.search(r"declared_range=(\S+)/(\S+)", line)
                if m:
                    declared_start, declared_end = parse_utc(m.group(1)), parse_utc(m.group(2))
                m = re.search(r"interval=([0-9]+)s", line)
                if m:
                    interval = timedelta(seconds=int(m.group(1)))
                continue
            if line == "seq,utc,value":
                continue

            parts = line.split(",")
            if len(parts) == 3 and parts[0].isdigit() and UTC_RE.match(parts[1]):
                try:
                    valid.append((int(parts[0]), parse_utc(parts[1]), line_no))
                    continue
                except ValueError:
                    pass

            # 解析失败：时间戳可恢复则按窗口计数；不可恢复则保守计入任何窗口
            hit = TS_IN_LINE.search(line)
            if hit:
                ts = parse_utc(hit.group(0))
                if request.start <= ts < request.end:
                    errors_in_range += 1
                    error_refs.append(f"{self.snapshot_id}:line-{line_no}:parse-error")
            else:
                unknown_ts_error = True
                errors_in_range += 1
                error_refs.append(f"{self.snapshot_id}:line-{line_no}:unlocated-error")

        basis_refs = [f"{self.snapshot_id}:line-1:line-{len(lines)}"]
        in_window = [(seq, ts, ln) for seq, ts, ln in valid if request.start <= ts < request.end]
        matched_count = len(in_window)
        cap_has_more = request.max_messages is not None and matched_count > request.max_messages

        seq_gaps: list[tuple[int, int]] = []
        gap_refs: list[str] = []
        if valid and interval is not None:
            first_seq, first_ts, _ = valid[0]
            origin_ts = first_ts - first_seq * interval
            start_idx = math.ceil((request.start - origin_ts) / interval)
            end_idx = math.ceil((request.end - origin_ts) / interval) - 1
            expected = set(range(start_idx, end_idx + 1))
            actual = {seq for seq, _, _ in in_window}
            missing = sorted(expected - actual)
            if missing:
                run_start = run_end = missing[0]
                for seq in missing[1:]:
                    if seq == run_end + 1:
                        run_end = seq
                    else:
                        seq_gaps.append((run_start, run_end))
                        run_start = run_end = seq
                seq_gaps.append((run_start, run_end))
                gap_refs = [f"{self.snapshot_id}:gap-seq-{a}..{b}" for a, b in seq_gaps]

        # 连续序号区间作为可核对的覆盖证据
        if valid:
            ordered = sorted(valid, key=lambda r: r[0])
            run_start = run_end = ordered[0][0]
            for seq, _, _ in ordered[1:]:
                if seq == run_end + 1:
                    run_end = seq
                else:
                    basis_refs.append(f"{self.snapshot_id}:seq-{run_start}..{run_end}")
                    run_start = run_end = seq
            basis_refs.append(f"{self.snapshot_id}:seq-{run_start}..{run_end}")
        basis_refs.extend(gap_refs)
        basis_refs.extend(error_refs)

        if interval is None or not valid:
            scope_coverage_proven = None
        elif unknown_ts_error or errors_in_range > 0 or seq_gaps:
            scope_coverage_proven = False
        else:
            scope_coverage_proven = True

        self.diagnostics = {
            "reason": "ok",
            "matched_count": matched_count,
            "errors_in_range": errors_in_range,
            "unknown_ts_error": unknown_ts_error,
            "seq_gaps": seq_gaps,
            "line_count": len(lines),
        }

        return EvidenceBundle(
            source_exhausted=True,
            record_errors=errors_in_range,
            scope_coverage_proven=scope_coverage_proven,
            results_exhausted=True,
            cap_has_more=cap_has_more,
            basis_refs=tuple(dict.fromkeys(basis_refs)),
            declared_start=declared_start,
            declared_end=declared_end,
            observed_first=in_window[0][1] if in_window else None,
            observed_last=in_window[-1][1] if in_window else None,
        )
