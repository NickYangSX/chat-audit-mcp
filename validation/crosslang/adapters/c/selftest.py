#!/usr/bin/env python3
"""Self test for the C adapter.

Only *inputs* are extracted from vectors.json (gate_cases / adapter_cases).
No oracle / expected output is read anywhere: the two task envelopes are
piped through run.sh and the produced JSON is validated for shape.

Writes:
  results/c.assess.json   (raw output of the assess task)
  results/c.adapter.json  (raw output of the adapter task)
  results/c.json          (combined: 247 + 12 = 259 results, one "language":"c")
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VECTORS = ROOT / "vectors" / "vectors.json"
RESULTS = ROOT / "results"
RUN = HERE / "run.sh"


def strip_expected(obj):
    """Keep only input fields (id/bundle/terminal_status or adapter inputs)."""
    if isinstance(obj, dict):
        return {k: strip_expected(v) for k, v in obj.items()
                if k not in ("expected", "oracle", "assessment", "bundle_expected")}
    if isinstance(obj, list):
        return [strip_expected(v) for v in obj]
    return obj


def run_task(task: dict) -> dict:
    payload = json.dumps(task, ensure_ascii=False).encode("utf-8")
    proc = subprocess.run(["bash", str(RUN)], input=payload,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
        raise SystemExit(f"run.sh failed with exit code {proc.returncode}")
    raw = proc.stdout.decode("utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        sys.stderr.write(raw[:2000])
        raise SystemExit(f"stdout is not valid JSON: {e}")


def main() -> int:
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    gate_cases = strip_expected(vectors["gate_cases"])
    adapter_cases = strip_expected(vectors["adapter_cases"])

    assess_task = {"task": "assess", "cases": gate_cases}
    adapter_task = {"task": "adapter", "cases": adapter_cases}

    assess = run_task(assess_task)
    adapter = run_task(adapter_task)

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "c.assess.json").write_text(json.dumps(assess, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RESULTS / "c.adapter.json").write_text(json.dumps(adapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    combined = {
        "language": "c",
        "results": assess["results"] + adapter["results"],
        "notes": assess["notes"],
    }
    (RESULTS / "c.json").write_text(json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- validation ----
    ok = True
    for name, out, cases in (("assess", assess, gate_cases), ("adapter", adapter, adapter_cases)):
        if out.get("language") != "c":
            print(f"[FAIL] {name}: language != c"); ok = False
        if len(out.get("results", [])) != len(cases):
            print(f"[FAIL] {name}: results={len(out.get('results', []))} cases={len(cases)}"); ok = False
        ids_in = [c.get("id") for c in cases]
        ids_out = [r.get("id") for r in out.get("results", [])]
        if ids_in != ids_out:
            print(f"[FAIL] {name}: id order mismatch"); ok = False
        if not isinstance(out.get("notes"), list) or not out["notes"]:
            print(f"[FAIL] {name}: notes missing"); ok = False

    # combined file re-read check
    reread = json.loads((RESULTS / "c.json").read_text(encoding="utf-8"))
    if len(reread["results"]) != len(gate_cases) + len(adapter_cases):
        print("[FAIL] combined results count"); ok = False

    # shape checks
    for r in assess["results"]:
        if "assessment" in r:
            need = {"fetch_status", "is_truncated", "complete_for_requested_scope",
                    "completeness_category", "completeness_basis"}
            if set(r["assessment"].keys()) != need:
                print(f"[FAIL] assessment keys for {r.get('id')}: {r['assessment'].keys()}"); ok = False
        elif "error" not in r:
            print(f"[FAIL] assess result without assessment/error: {r}"); ok = False

    for r in adapter["results"]:
        if "bundle" not in r or "assessment" not in r:
            print(f"[FAIL] adapter result malformed: {r.get('id')}"); ok = False
            continue
        b = r["bundle"]
        need = {"source_exhausted", "record_errors", "scope_coverage_proven",
                "results_exhausted", "cap_has_more", "basis_refs",
                "declared_start", "declared_end", "observed_first", "observed_last"}
        if set(b.keys()) != need:
            print(f"[FAIL] bundle keys for {r.get('id')}: {b.keys()}"); ok = False
        if b["scope_coverage_proven"] is True and not b["basis_refs"]:
            print(f"[FAIL] scp=true without basis_refs: {r.get('id')}"); ok = False

    print(f"assess results : {len(assess['results'])} / {len(gate_cases)} cases")
    print(f"adapter results: {len(adapter['results'])} / {len(adapter_cases)} cases")
    print("errors/guards  :", [(r["id"], r["error"]) for r in assess["results"] if "error" in r])
    print("adapter summary:")
    for r in adapter["results"]:
        b, a = r["bundle"], r["assessment"]
        print(f"  {r['id']}: se={b['source_exhausted']} err={b['record_errors']} scp={b['scope_coverage_proven']} "
              f"ex={b['results_exhausted']} cap={b['cap_has_more']} -> {a['fetch_status']}/{a['completeness_category']}/{a['completeness_basis']}")
    print("SELFTEST:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
