"""跨语言统一验收 harness。

- 以 Python evidence_mcp 0.1.2 库为判定内核 oracle（归档内 oracle/ 目录，无需安装）。
- 逐语言运行 run.sh（stdin JSON -> stdout JSON），比对 247 组闸门判定与 12 个适配器场景。
- 输出 results/report.json，并回写各语言统一运行结果。
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
VECTORS = json.loads((BASE / "vectors" / "vectors.json").read_text(encoding="utf-8"))
# 让解压到任意目录后都能使用归档内的 CSV，而不是硬编码的原始绝对路径
for _c in VECTORS["adapter_cases"]:
    _c["csv_path"] = (BASE / "vectors" / "cases" / Path(_c["csv_path"]).name).as_posix()
RESULTS = BASE / "results"
RESULTS.mkdir(exist_ok=True)

LANGS = [
    ("python", "python", "Python", "3.13"),
    ("ts", "typescript", "TypeScript", "Node 22.23.4"),
    ("java", "java", "Java", "21.0.10"),
    ("cs", "csharp", "C#", ".NET 10.0.402"),
    ("go", "go", "Go", "1.27.5"),
    ("rust", "rust", "Rust", "1.101.0"),
    ("c", "c", "C", "GCC 16.2.0"),
    ("cpp", "cpp", "C++", "G++ 16.2.0"),
]

ASSESS_FIELDS = (
    "fetch_status",
    "is_truncated",
    "complete_for_requested_scope",
    "completeness_category",
    "completeness_basis",
    "deficiencies",
)
GATE_FIELDS = (
    "source_exhausted",
    "record_errors",
    "scope_coverage_proven",
    "results_exhausted",
    "cap_has_more",
)


def run_lang(lang: str, task: str, cases: list[dict]) -> dict:
    payload = json.dumps({"task": task, "cases": cases}, ensure_ascii=False)
    proc = subprocess.run(
        ["bash", str(BASE / "adapters" / lang / "run.sh")],
        input=payload,
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=BASE,
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{lang}/{task} exit={proc.returncode} stderr={proc.stderr[-1000:]}")
    out = json.loads(proc.stdout)
    # wire round-trip 不变性
    again = json.loads(json.dumps(out, ensure_ascii=False))
    assert again == out, f"{lang}/{task} round-trip changed payload"
    return out


def index_results(out: dict) -> dict[str, dict]:
    results = out["results"]
    ids = [r["id"] for r in results]
    assert len(ids) == len(set(ids)), "duplicate ids"
    return {r["id"]: r for r in results}


def compare_assessment(ref: dict | None, got: dict | None) -> list[str]:
    diffs = []
    if (ref is None) != (got is None):
        return [f"error presence: expected {'error' if ref is None else 'assessment'}, got {'error' if got is None else 'assessment'}"]
    if ref is None:
        return []
    for k in ASSESS_FIELDS:
        if ref.get(k) != got.get(k):
            diffs.append(f"{k}: expected {ref.get(k)!r}, got {got.get(k)!r}")
    return diffs


def main() -> None:
    gate_cases = VECTORS["gate_cases"]
    adapter_cases = VECTORS["adapter_cases"]
    all_outputs: dict[str, dict] = {}
    for lang, key, _, _ in LANGS:
        assess_out = run_lang(lang, "assess", gate_cases)
        adapter_out = run_lang(lang, "adapter", adapter_cases)
        merged = {
            "language": key,
            "results": assess_out["results"] + adapter_out["results"],
            "notes": assess_out.get("notes", []) + adapter_out.get("notes", []),
        }
        (RESULTS / f"{key}.json").write_text(
            json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        all_outputs[key] = {
            "assess": index_results(assess_out),
            "adapter": index_results(adapter_out),
            "notes": merged["notes"],
        }
        print(f"ran {lang}: assess={len(assess_out['results'])} adapter={len(adapter_out['results'])}")

    ref = all_outputs["python"]
    report = {
        "oracle": "evidence_mcp 0.1.2 (contract + completeness; rules/judge 0.1.1)",
        "vectors": {"gate_cases": len(gate_cases), "adapter_cases": len(adapter_cases)},
        "languages": [],
        "assess_diffs": {},
        "adapter_assessment_diffs": {},
        "adapter_bundle_diffs": {},
    }
    for lang, key, name, version in LANGS:
        got = all_outputs[key]
        a_diffs = {}
        for c in gate_cases:
            d = compare_assessment(ref["assess"][c["id"]].get("assessment"), got["assess"][c["id"]].get("assessment"))
            if d:
                a_diffs[c["id"]] = d
        ad_diffs = {}
        bundle_diffs = {}
        for c in adapter_cases:
            cid = c["id"]
            d = compare_assessment(ref["adapter"][cid].get("assessment"), got["adapter"][cid].get("assessment"))
            if d:
                ad_diffs[cid] = d
            rb = ref["adapter"][cid].get("bundle")
            gb = got["adapter"][cid].get("bundle")
            if rb and gb:
                bd = {k: {"ref": rb.get(k), "got": gb.get(k)} for k in GATE_FIELDS if rb.get(k) != gb.get(k)}
                if bd:
                    bundle_diffs[cid] = bd
        report["languages"].append({
            "lang": key,
            "name": name,
            "version": version,
            "assess_match": f"{len(gate_cases) - len(a_diffs)}/{len(gate_cases)}",
            "adapter_assessment_match": f"{len(adapter_cases) - len(ad_diffs)}/{len(adapter_cases)}",
            "adapter_bundle_exact_match": f"{len(adapter_cases) - len(bundle_diffs)}/{len(adapter_cases)}",
            "notes_count": len(got["notes"]),
        })
        report["assess_diffs"][key] = a_diffs
        report["adapter_assessment_diffs"][key] = ad_diffs
        report["adapter_bundle_diffs"][key] = bundle_diffs
        print(f"  {key:11s} assess {len(gate_cases)-len(a_diffs)}/{len(gate_cases)}  "
              f"adapter-assessment {len(adapter_cases)-len(ad_diffs)}/{len(adapter_cases)}  "
              f"adapter-bundle {len(adapter_cases)-len(bundle_diffs)}/{len(adapter_cases)}")

    # 分布统计
    dist = Counter(
        all_outputs["python"]["assess"][c["id"]]["assessment"]["completeness_category"]
        if "assessment" in all_outputs["python"]["assess"][c["id"]]
        else "error"
        for c in gate_cases
    )
    report["gate_category_distribution"] = dict(sorted(dist.items()))
    adapter_dist = Counter(
        all_outputs["python"]["adapter"][c["id"]]["assessment"]["completeness_category"]
        for c in adapter_cases
    )
    report["adapter_category_distribution"] = dict(sorted(adapter_dist.items()))
    (RESULTS / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("report ->", RESULTS / "report.json")


if __name__ == "__main__":
    main()
