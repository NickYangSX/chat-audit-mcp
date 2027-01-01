"""Self-test driver for the C# adapter.

This script only *extracts inputs* from vectors.json (never reads any oracle/expected output),
feeds them to ./run.sh through stdin, checks the structural contract of the JSON that comes
back, and stores the combined output in ../results/cs.json.
"""
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VECTORS = ROOT / "vectors" / "vectors.json"
RESULTS_DIR = ROOT / "results"


def run_task(task, cases):
    payload = json.dumps({"task": task, "cases": cases}, ensure_ascii=False).encode("utf-8")
    proc = subprocess.run(
        ["bash", "run.sh"],
        cwd=str(HERE),
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
    )
    if proc.returncode != 0:
        raise SystemExit("run.sh failed rc=%d stderr=%s" % (proc.returncode, proc.stderr.decode("utf-8", "replace")))
    if proc.stderr.strip():
        sys.stderr.write("[warn] stderr from run.sh: %s\n" % proc.stderr.decode("utf-8", "replace")[:2000])
    raw = proc.stdout
    if raw[:3] == b"\xef\xbb\xbf":
        raise SystemExit("stdout starts with a UTF-8 BOM")
    out = json.loads(raw.decode("utf-8"))
    if out.get("language") != "csharp":
        raise SystemExit("bad language field: %r" % out.get("language"))
    if not isinstance(out.get("results"), list) or not isinstance(out.get("notes"), list):
        raise SystemExit("results/notes missing or wrong type")
    if len(out["results"]) != len(cases):
        raise SystemExit("result count mismatch for task %s: %d != %d" % (task, len(out["results"]), len(cases)))
    for i, (res, case) in enumerate(zip(out["results"], cases)):
        if res.get("id") != case["id"]:
            raise SystemExit("id order mismatch at %d: %r != %r" % (i, res.get("id"), case["id"]))
        if task == "assess":
            if "error" in res:
                assert isinstance(res["error"], str) and res["error"], res
            else:
                a = res["assessment"]
                assert list(a.keys()) == [
                    "fetch_status",
                    "is_truncated",
                    "complete_for_requested_scope",
                    "completeness_category",
                    "completeness_basis",
                    "deficiencies",
                ], a
                assert isinstance(a["is_truncated"], bool) and isinstance(a["complete_for_requested_scope"], bool), a
                assert isinstance(a["fetch_status"], str) and isinstance(a["completeness_category"], str), a
                assert isinstance(a["completeness_basis"], str), a
                assert isinstance(a["deficiencies"], list) and all(isinstance(x, str) for x in a["deficiencies"]), a
        else:
            b = res["bundle"]
            assert list(b.keys()) == [
                "source_exhausted",
                "record_errors",
                "scope_coverage_proven",
                "results_exhausted",
                "cap_has_more",
                "basis_refs",
                "declared_start",
                "declared_end",
                "observed_first",
                "observed_last",
            ], list(b.keys())
            for k in ("source_exhausted", "scope_coverage_proven", "results_exhausted", "cap_has_more"):
                assert b[k] is None or isinstance(b[k], bool), (k, b[k])
            assert b["record_errors"] is None or (isinstance(b["record_errors"], int) and not isinstance(b["record_errors"], bool) and b["record_errors"] >= 0), b["record_errors"]
            assert isinstance(b["basis_refs"], list) and all(isinstance(x, str) for x in b["basis_refs"]), b["basis_refs"]
            for k in ("declared_start", "declared_end", "observed_first", "observed_last"):
                assert b[k] is None or isinstance(b[k], str), (k, b[k])
            assert list(res["assessment"].keys()) == [
                "fetch_status",
                "is_truncated",
                "complete_for_requested_scope",
                "completeness_category",
                "completeness_basis",
                "deficiencies",
            ]
            assert isinstance(res["assessment"]["deficiencies"], list) and all(
                isinstance(x, str) for x in res["assessment"]["deficiencies"]), res["assessment"]
    return out


def main():
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    gate_cases = vectors["gate_cases"]
    adapter_cases = vectors["adapter_cases"]

    assess_out = run_task("assess", gate_cases)
    adapter_out = run_task("adapter", adapter_cases)

    merged_notes = []
    for n in assess_out["notes"] + adapter_out["notes"]:
        if n not in merged_notes:
            merged_notes.append(n)

    combined = {
        "language": "csharp",
        "results": assess_out["results"] + adapter_out["results"],
        "notes": merged_notes,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, doc in (
        ("cs.json", combined),
        ("cs.assess.json", assess_out),
        ("cs.adapter.json", adapter_out),
    ):
        text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        (RESULTS_DIR / name).write_text(text, encoding="utf-8", newline="\n")

    errors = [r for r in assess_out["results"] if "error" in r]
    print("assess results=%d (error entries=%d: %s)" % (
        len(assess_out["results"]), len(errors), [(r["id"], r["error"]) for r in errors]))
    print("adapter results=%d" % len(adapter_out["results"]))
    print("combined results=%d notes=%d" % (len(combined["results"]), len(combined["notes"])))
    print("--- adapter bundle/assessment summary ---")
    for r in adapter_out["results"]:
        b, a = r["bundle"], r["assessment"]
        print("%s | gates: se=%s re=%s scope=%s res_exh=%s cap_more=%s | basis=%s | decl=%s..%s obs=%s..%s | %s/%s/%s/%s/%s" % (
            r["id"], b["source_exhausted"], b["record_errors"], b["scope_coverage_proven"],
            b["results_exhausted"], b["cap_has_more"], b["basis_refs"],
            b["declared_start"], b["declared_end"], b["observed_first"], b["observed_last"],
            a["fetch_status"], a["is_truncated"], a["complete_for_requested_scope"],
            a["completeness_category"], a["completeness_basis"]))


if __name__ == "__main__":
    main()
