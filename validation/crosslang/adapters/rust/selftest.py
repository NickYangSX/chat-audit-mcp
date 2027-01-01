#!/usr/bin/env python3
"""Self-test for the Rust implementation.

Only reads vectors.json (inputs) to build the task payloads; never reads any
oracle/reference results. Feeds the tasks to run.sh via stdin, validates the
output shape, and stores results/rust*.json.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CROSS = os.path.abspath(os.path.join(HERE, "..", ".."))
VECTORS = os.path.join(CROSS, "vectors", "vectors.json")
RESULTS = os.path.join(CROSS, "results")
RUN_SH = os.path.join(HERE, "run.sh")


def run_task(task_obj):
    payload = json.dumps(task_obj, ensure_ascii=False).encode("utf-8")
    proc = subprocess.run(
        ["bash", RUN_SH],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=HERE,
        timeout=600,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
        raise SystemExit("run.sh exited with code %d" % proc.returncode)
    raw = proc.stdout.decode("utf-8")
    return raw, json.loads(raw)


def main():
    with open(VECTORS, "r", encoding="utf-8") as f:
        vectors = json.load(f)
    gate_cases = vectors["gate_cases"]
    adapter_cases = vectors["adapter_cases"]

    raw_a, out_a = run_task({"task": "assess", "cases": gate_cases})
    assert out_a["language"] == "rust", out_a.get("language")
    assert len(out_a["results"]) == len(gate_cases), (len(out_a["results"]), len(gate_cases))
    assert [r["id"] for r in out_a["results"]] == [c["id"] for c in gate_cases]
    assert isinstance(out_a.get("notes"), list) and out_a["notes"]
    for r in out_a["results"]:
        assert ("assessment" in r) ^ ("error" in r), r

    raw_b, out_b = run_task({"task": "adapter", "cases": adapter_cases})
    assert out_b["language"] == "rust"
    assert len(out_b["results"]) == len(adapter_cases), (len(out_b["results"]), len(adapter_cases))
    assert [r["id"] for r in out_b["results"]] == [c["id"] for c in adapter_cases]
    assert isinstance(out_b.get("notes"), list) and out_b["notes"]
    for r in out_b["results"]:
        assert "error" in r or ("bundle" in r and "assessment" in r), r

    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, "rust.assess.json"), "w", encoding="utf-8") as f:
        f.write(raw_a)
    with open(os.path.join(RESULTS, "rust.adapter.json"), "w", encoding="utf-8") as f:
        f.write(raw_b)
    combined = {
        "language": "rust",
        "results": out_a["results"] + out_b["results"],
        "notes": out_a["notes"],
    }
    with open(os.path.join(RESULTS, "rust.json"), "w", encoding="utf-8") as f:
        json.dump(combined, f, ensure_ascii=False)
        f.write("\n")

    # Re-parse to be sure rust.json is valid JSON on disk
    with open(os.path.join(RESULTS, "rust.json"), "r", encoding="utf-8") as f:
        chk = json.load(f)
    assert len(chk["results"]) == len(gate_cases) + len(adapter_cases)

    n_err = sum(1 for r in out_a["results"] if "error" in r)
    print("assess results:", len(out_a["results"]), "errors:", n_err)
    print("adapter results:", len(out_b["results"]), "errors:",
          sum(1 for r in out_b["results"] if "error" in r))
    print("combined results:", len(chk["results"]), "notes:", len(chk["notes"]))
    print("OK")


if __name__ == "__main__":
    main()
