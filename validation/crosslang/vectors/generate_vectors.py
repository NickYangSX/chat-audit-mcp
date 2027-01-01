"""生成语言无关的跨语言验证向量（243 组五闸门 + 12 个适配器场景）。

只生成输入，不生成期望输出；期望输出由 Python 参考库在 harness 中即时计算。
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
CASES = BASE / "cases"
CASES.mkdir(parents=True, exist_ok=True)

START = "2026-01-01T00:00:00Z"


def ts(sec: int) -> str:
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"2026-01-01T{h:02d}:{m:02d}:{s:02d}Z"


def build_gate_cases() -> list[dict]:
    cases = []
    vals = [True, False, None]
    errs = [0, 1, None]
    i = 0
    for se, re_, scp, ex, cap in itertools.product(vals, errs, vals, vals, vals):
        cases.append({
            "id": f"g-{i:03d}",
            "bundle": {
                "source_exhausted": se,
                "record_errors": re_,
                "scope_coverage_proven": scp,
                "results_exhausted": ex,
                "cap_has_more": cap,
                "basis_refs": ["snap-1:rows-0-20"] if scp else [],
                "declared_start": None,
                "declared_end": None,
                "observed_first": None,
                "observed_last": None,
            },
            "terminal_status": None,
        })
        i += 1
    # 终态用例：与闸门无关，终态优先
    for j, term in enumerate(("failed", "denied")):
        cases.append({
            "id": f"g-term-{term}",
            "bundle": {
                "source_exhausted": True,
                "record_errors": 0,
                "scope_coverage_proven": True,
                "results_exhausted": True,
                "cap_has_more": False,
                "basis_refs": ["snap-1:rows-0-20"],
                "declared_start": None,
                "declared_end": None,
                "observed_first": None,
                "observed_last": None,
            },
            "terminal_status": term,
        })
    # 构造守卫用例
    guard = {
        "source_exhausted": True,
        "record_errors": 0,
        "scope_coverage_proven": True,
        "results_exhausted": True,
        "cap_has_more": False,
        "basis_refs": [],
        "declared_start": None,
        "declared_end": None,
        "observed_first": None,
        "observed_last": None,
    }
    cases.append({"id": "g-guard-empty-basis", "bundle": guard, "terminal_status": None})
    neg = dict(guard, basis_refs=["snap-1"], record_errors=-1)
    cases.append({"id": "g-guard-negative-errors", "bundle": neg, "terminal_status": None})
    return cases


def make_csv(
    name: str,
    *,
    drop_frames: set[int] | None = None,
    bad_payload: dict[int, str] | None = None,
    duplicate_frame: set[int] | None = None,
    garbage_at: int | None = None,
    capture_error: bool = False,
) -> str:
    drop_frames = drop_frames or set()
    bad_payload = bad_payload or {}
    duplicate_frame = duplicate_frame or set()
    lines = [
        "# capture heartbeat=5s",
        "# capture frame_period=1s",
    ]
    if capture_error:
        lines.append("# CAPTURE_ERROR")
    lines.append("kind,utc,payload")
    payload_at = None
    for sec in range(21):
        if sec % 5 == 0:
            lines.append(f"heartbeat,{ts(sec)},")
        if garbage_at == sec:
            lines.append("??GARBAGE??")
        if sec not in drop_frames:
            p = bad_payload.get(sec, f"{40.0 + sec:.1f}")
            lines.append(f"frame,{ts(sec)},{p}")
            if sec in duplicate_frame:
                lines.append(f"frame,{ts(sec)},{float(p) + 0.1:.1f}")
        if payload_at is None:
            payload_at = sec
    return "\n".join(lines) + "\n"


ADAPTER_SPECS = [
    ("a-01", "正常全收", dict(), "00:00:00", "00:00:10", None, None),
    ("a-02", "断电缺帧", dict(drop_frames={5, 6, 7, 8}), "00:00:00", "00:00:10", None, None),
    ("a-03", "坏 payload", dict(bad_payload={3: "NaN"}), "00:00:00", "00:00:10", None, None),
    ("a-04", "无时间戳损坏行", dict(garbage_at=6), "00:00:00", "00:00:10", None, None),
    ("a-05", "上限截断", dict(), "00:00:00", "00:00:10", 3, None),
    ("a-06", "采集器错误", dict(capture_error=True), "00:00:00", "00:00:10", None, None),
    ("a-07", "文件不存在", None, "00:00:00", "00:00:10", None, None),
    ("a-08", "拒绝访问", dict(), "00:00:00", "00:00:10", None, "denied"),
    ("a-09", "零命中覆盖已证", dict(), "00:00:10", "00:00:15", None, None),
    ("a-10", "窗口超出心跳覆盖", dict(), "00:00:20", "00:00:30", None, None),
    ("a-11", "同槽位重复帧", dict(duplicate_frame={4}), "00:00:00", "00:00:10", None, None),
    ("a-12", "半开边界单槽位", dict(), "00:00:00", "00:00:01", None, None),
]


def build_adapter_cases() -> list[dict]:
    cases = []
    for cid, title, kw, start_hms, end_hms, cap_limit, terminal in ADAPTER_SPECS:
        path = CASES / f"{cid}.csv"
        if kw is not None:
            path.write_text(make_csv(cid, **kw), encoding="utf-8")
        cases.append({
            "id": cid,
            "title": title,
            "csv_path": (path if kw is not None else CASES / "a-99-missing.csv").as_posix(),
            "start": f"2026-01-01T{start_hms}Z",
            "end": f"2026-01-01T{end_hms}Z",
            "cap_limit": cap_limit,
            "terminal_status": terminal,
        })
    return cases


def main() -> None:
    vectors = {
        "schema": "evidence-wire-v0.1",
        "start": START,
        "gate_cases": build_gate_cases(),
        "adapter_cases": build_adapter_cases(),
    }
    (BASE / "vectors.json").write_text(
        json.dumps(vectors, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("gate_cases:", len(vectors["gate_cases"]))
    print("adapter_cases:", len(vectors["adapter_cases"]))
    print("csv_files:", len(list(CASES.glob("*.csv"))))


if __name__ == "__main__":
    main()
