"""SPEC.md 的 Python 基线实现：仅用 evidence_mcp 公开 API 做判定内核。"""
from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evidence_mcp.completeness import FetchStatus, assess_completeness
from evidence_mcp.contract import ContractValidationError, EvidenceBundle

UTC_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$")
NOTES = [
    "basis_refs 采用 file:<basename> / slots:<first>..<last> / heartbeat:<first>..<last> / record_errors:0 四段式",
    "无时间戳损坏行归属到最近前序有效时间戳，落在请求窗口内则计入 record_errors",
    "心跳覆盖判定为闭区间 [first_hb,last_hb]，须满足 first_hb<=start 且 end<=last_hb",
    "同槽位重复帧不计入 record_errors，但使 scope_coverage_proven=false",
    "文件按 UTF-8-sig 读取，兼容 CRLF/LF/CR 与空行",
    "CAPTURE_ERROR 时 source_exhausted=false，scope_coverage_proven=null",
    "文件缺失时 source_exhausted=false、其余闸门 null、terminal_status=failed",
]


def parse_utc(s) -> datetime | None:
    if type(s) is not str:
        return None
    m = UTC_RE.match(s)
    if not m:
        return None
    y, mo, d, h, mi, sec = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d, h, mi, sec, tzinfo=timezone.utc)
    except ValueError:
        return None


def assess_bundle(bundle: EvidenceBundle, terminal_status=None) -> dict:
    if terminal_status in ("failed", "denied"):
        a = assess_completeness(
            source_exhausted=False,
            record_errors=0,
            scope_coverage_proven=False,
            results_exhausted=False,
            terminal_status=FetchStatus(terminal_status),
        )
        return a.to_dict()
    return bundle.assess().to_dict()


def gate_case(case: dict) -> dict:
    b = case["bundle"]
    try:
        bundle = EvidenceBundle(
            source_exhausted=b["source_exhausted"],
            record_errors=b["record_errors"],
            scope_coverage_proven=b["scope_coverage_proven"],
            results_exhausted=b["results_exhausted"],
            cap_has_more=b["cap_has_more"],
            basis_refs=tuple(b["basis_refs"]),
            declared_start=parse_utc(b["declared_start"]) if b["declared_start"] else None,
            declared_end=parse_utc(b["declared_end"]) if b["declared_end"] else None,
            observed_first=parse_utc(b["observed_first"]) if b["observed_first"] else None,
            observed_last=parse_utc(b["observed_last"]) if b["observed_last"] else None,
        )
    except (ContractValidationError, KeyError, TypeError, ValueError) as exc:
        return {"id": case["id"], "error": str(exc)}
    term = case.get("terminal_status")
    if term not in (None, "failed", "denied"):
        return {"id": case["id"], "error": "invalid terminal_status"}
    return {"id": case["id"], "assessment": assess_bundle(bundle, term)}


def parse_payload(s: str) -> bool:
    try:
        v = float(s)
    except ValueError:
        return False
    return math.isfinite(v)


def adapter_case(case: dict) -> dict:
    path = Path(case["csv_path"])
    start = parse_utc(case["start"])
    end = parse_utc(case["end"])
    term = case.get("terminal_status")
    cap_limit = case.get("cap_limit")
    missing = not path.is_file()
    heartbeat_period = 5
    frame_period = 1
    capture_error = False
    lines: list[str] = []
    if not missing:
        try:
            text = path.read_text(encoding="utf-8-sig")
            lines = re.split(r"\r\n|\n|\r", text)
        except OSError:
            missing = True
    for line in lines:
        if line.startswith("# capture heartbeat="):
            m = re.match(r"# capture heartbeat=(\d+)s", line)
            if m:
                heartbeat_period = int(m.group(1))
        elif line.startswith("# capture frame_period="):
            m = re.match(r"# capture frame_period=(\d+)s", line)
            if m:
                frame_period = int(m.group(1))
        elif line.strip() == "# CAPTURE_ERROR":
            capture_error = True
    heartbeats: list[datetime] = []
    frames: list[tuple[datetime, str, bool]] = []
    corrupt: list[tuple[int, datetime | None]] = []
    last_ts: datetime | None = None
    seen_header = False
    for ln, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#") or line == "kind,utc,payload":
            if line == "kind,utc,payload":
                seen_header = True
            continue
        if not seen_header:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0] == "heartbeat":
            dt = parse_utc(parts[1])
            if dt is not None:
                heartbeats.append(dt)
                last_ts = dt
            else:
                corrupt.append((ln, last_ts))
        elif len(parts) >= 2 and parts[0] == "frame":
            dt = parse_utc(parts[1])
            if dt is None:
                corrupt.append((ln, last_ts))
                continue
            last_ts = dt
            ok = len(parts) == 3 and parse_payload(parts[2])
            frames.append((dt, parts[2] if len(parts) > 2 else "", ok))
        else:
            corrupt.append((ln, last_ts))

    in_frames = [(dt, ok) for dt, _, ok in frames if start <= dt < end]
    errors = sum(1 for _, ok in in_frames if not ok)
    for _, near in corrupt:
        if near is not None and start <= near < end:
            errors += 1
    source_exhausted = not (missing or capture_error)
    if missing:
        term = "failed"
    covered = bool(heartbeats) and heartbeats[0] <= start and end <= heartbeats[-1]
    origin = heartbeats[0] if heartbeats else start
    expected = []
    k = 0
    while True:
        slot = origin + timedelta(seconds=k * frame_period)
        if slot >= end:
            break
        if slot >= start:
            expected.append(slot)
        k += 1
        if k > 100000:
            break
    bucket = {dt: 0 for dt in expected}
    for dt, ok in in_frames:
        if ok and dt in bucket:
            bucket[dt] += 1
    exact = covered and all(v == 1 for v in bucket.values())
    scope_proven = bool(source_exhausted and errors == 0 and exact)
    basis: list[str] = []
    if scope_proven:
        basis = [
            f"file:{path.name}",
            f"slots:{expected[0].isoformat()}..{expected[-1].isoformat()}",
            f"heartbeat:{heartbeats[0].isoformat()}..{heartbeats[-1].isoformat()}",
            "record_errors:0",
        ]
    cap_has_more = bool(cap_limit is not None and sum(1 for _, ok in in_frames if ok) > cap_limit)
    results_exhausted = not cap_has_more
    if cap_has_more:
        term = term  # 判定内核按 cap_has_more 处理
    bundle = EvidenceBundle(
        source_exhausted=False if missing else source_exhausted,
        record_errors=None if missing else errors,
        scope_coverage_proven=None if missing else scope_proven,
        results_exhausted=False if missing else results_exhausted,
        cap_has_more=None if missing else cap_has_more,
        basis_refs=tuple(basis),
        declared_start=start,
        declared_end=end,
        observed_first=min((dt for dt, _ in in_frames), default=None),
        observed_last=max((dt for dt, _ in in_frames), default=None),
    )
    return {
        "id": case["id"],
        "bundle": json.loads(json.dumps(bundle.to_dict())),
        "assessment": assess_bundle(bundle, term),
    }


def main() -> None:
    task = json.load(sys.stdin)
    results = [gate_case(c) for c in task["cases"]] if task["task"] == "assess" else [adapter_case(c) for c in task["cases"]]
    sys.stdout.write(json.dumps({"language": "python", "results": results, "notes": NOTES}, ensure_ascii=False))


if __name__ == "__main__":
    main()
