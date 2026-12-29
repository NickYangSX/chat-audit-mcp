"""读取上位机串口采集记录（kind,utc,payload），如实映射五个闸门。

覆盖证明依据（按强度）：
  1. 上位机心跳按周期连续（证明采集进程没断）
  2. 若声明了 frame_period，设备帧按标称周期连续（可检出设备断电/漏发）
  3. 读到 EOF、窗口内零坏帧、无时间戳不明的损坏行
"""
from __future__ import annotations

import csv
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evidence_mcp import EvidenceBundle, EvidenceRequest

UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z$")
TS_IN_LINE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")


def parse_utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class CaptureAdapter:
    def __init__(self, path: str | Path, snapshot_id: str = "capture-1"):
        self.path = Path(path)
        self.snapshot_id = snapshot_id
        self.diagnostics: dict = {}

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        if request.query_filters or request.offset != 0 or request.page_size is not None:
            self.diagnostics = {"reason": "unsupported_filters"}
            return EvidenceBundle(None, None, None, None, None)

        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            self.diagnostics = {"reason": "read_failed", "error": str(exc)}
            return EvidenceBundle(None, None, None, None, None)

        lines = text.splitlines()
        heartbeat_period = frame_period = None
        capture_failed = False
        heartbeats: list[tuple[datetime, int]] = []
        frames: list[tuple[datetime, int, str]] = []
        errors_in_range = 0
        unknown_ts_error = False
        error_refs: list[str] = []

        for line_no, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line:
                continue
            if line == "kind,utc,payload":
                continue
            if line.startswith("#"):
                m = re.search(r"heartbeat=([0-9]+(?:\.[0-9]+)?)s", line)
                if m:
                    heartbeat_period = timedelta(seconds=float(m.group(1)))
                m = re.search(r"frame_period=([0-9]+(?:\.[0-9]+)?)s", line)
                if m:
                    frame_period = timedelta(seconds=float(m.group(1)))
                if "CAPTURE_ERROR" in line:
                    capture_failed = True
                    error_refs.append(f"{self.snapshot_id}:line-{line_no}:capture-error")
                continue

            try:
                row = next(csv.reader([line]))
            except csv.Error:
                row = []
            if len(row) != 3 or row[0] not in ("HEARTBEAT", "FRAME") or not UTC_RE.match(row[1]):
                hit = TS_IN_LINE.search(line)
                if hit and request.start <= parse_utc(hit.group(0)) < request.end:
                    errors_in_range += 1
                    error_refs.append(f"{self.snapshot_id}:line-{line_no}:parse-error")
                elif not hit:
                    unknown_ts_error = True
                    errors_in_range += 1
                    error_refs.append(f"{self.snapshot_id}:line-{line_no}:unlocated-error")
                continue

            kind, ts_text, payload = row[0], parse_utc(row[1]), row[2]
            if kind == "HEARTBEAT":
                heartbeats.append((ts_text, line_no))
                continue

            # FRAME：载荷必须能转成 float，否则视为坏帧
            try:
                float(payload.strip())
            except ValueError:
                if request.start <= ts_text < request.end:
                    errors_in_range += 1
                    error_refs.append(f"{self.snapshot_id}:line-{line_no}:bad-payload")
                continue
            frames.append((ts_text, line_no, payload))

        in_hb = [(ts, ln) for ts, ln in heartbeats if request.start <= ts < request.end]
        in_frames = [(ts, ln, p) for ts, ln, p in frames if request.start <= ts < request.end]
        matched_count = len(in_frames)
        cap_has_more = request.max_messages is not None and matched_count > request.max_messages

        basis_refs = [f"{self.snapshot_id}:line-1:line-{len(lines)}"]
        hb_gaps: list[tuple[int, int]] = []
        frame_gaps: list[tuple[int, int]] = []

        def gap_runs(expected: set[int], actual: set[int]) -> list[tuple[int, int]]:
            missing = sorted(expected - actual)
            if not missing:
                return []
            out = []
            a = b = missing[0]
            for n in missing[1:]:
                if n == b + 1:
                    b = n
                else:
                    out.append((a, b))
                    a = b = n
            out.append((a, b))
            return out

        def slots(period: timedelta, records: list[tuple[datetime, int]], origin: datetime):
            start_idx = math.ceil((request.start - origin) / period)
            end_idx = math.ceil((request.end - origin) / period) - 1
            expected = set(range(start_idx, end_idx + 1))
            actual = {round((ts - origin) / period) for ts, _ in records
                      if request.start <= ts < request.end}
            return expected, actual

        if heartbeat_period is not None and heartbeats:
            origin_hb = heartbeats[0][0]
            exp_hb, act_hb = slots(heartbeat_period, heartbeats, origin_hb)
            hb_gaps = gap_runs(exp_hb, act_hb)
            basis_refs.append(f"{self.snapshot_id}:heartbeat-count-{len(in_hb)}")

        if frame_period is not None and frames and not unknown_ts_error:
            origin_f = frames[0][0]
            exp_f, act_f = slots(frame_period, [(ts, ln) for ts, ln, _ in frames], origin_f)
            frame_gaps = gap_runs(exp_f, act_f)
            basis_refs.append(f"{self.snapshot_id}:frame-count-{len(in_frames)}")

        for a, b in hb_gaps:
            basis_refs.append(f"{self.snapshot_id}:heartbeat-gap-slot-{a}..{b}")
        for a, b in frame_gaps:
            basis_refs.append(f"{self.snapshot_id}:frame-gap-slot-{a}..{b}")
        basis_refs.extend(error_refs)

        if capture_failed:
            scope_coverage_proven = False
        elif heartbeat_period is None or not heartbeats:
            scope_coverage_proven = None
        elif hb_gaps or frame_gaps or errors_in_range > 0 or unknown_ts_error:
            scope_coverage_proven = False
        else:
            scope_coverage_proven = True

        self.diagnostics = {
            "reason": "capture_failed" if capture_failed else "ok",
            "heartbeat_gaps": hb_gaps,
            "frame_gaps": frame_gaps,
            "errors_in_range": errors_in_range,
            "matched_frames": matched_count,
            "heartbeat_period": heartbeat_period,
            "frame_period": frame_period,
            "device_seq_proven": False,
        }

        return EvidenceBundle(
            source_exhausted=not capture_failed,
            record_errors=errors_in_range,
            scope_coverage_proven=scope_coverage_proven,
            results_exhausted=True,
            cap_has_more=cap_has_more,
            basis_refs=tuple(dict.fromkeys(basis_refs)),
            observed_first=in_frames[0][0] if in_frames else None,
            observed_last=in_frames[-1][0] if in_frames else None,
        )
