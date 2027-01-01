"""Wire v0.2 self-check for the C# adapter (written only from SPEC.md, no reference implementation).

- Feeds all 247 gate_cases and 12 adapter_cases to run.sh through stdin.
- Recomputes, straight from SPEC 3.1 / 3.2 / 3.3, the expected six-field assessment for
  every case and compares it with what run.sh returned.
- Deliberately invokes run.sh by absolute path from a foreign cwd (the system temp dir).
"""
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VECTORS = json.loads((ROOT / "vectors" / "vectors.json").read_text(encoding="utf-8"))
ASSESS_KEYS = [
    "fetch_status", "is_truncated", "complete_for_requested_scope",
    "completeness_category", "completeness_basis", "deficiencies",
]
BUNDLE_KEYS = [
    "source_exhausted", "record_errors", "scope_coverage_proven", "results_exhausted",
    "cap_has_more", "basis_refs", "declared_start", "declared_end", "observed_first", "observed_last",
]


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def kernel(b, terminal):
    """SPEC 3.1 + 3.2 + 3.3. Returns the expected assessment dict."""
    if terminal in ("failed", "denied"):
        return {
            "fetch_status": terminal,
            "is_truncated": False,
            "complete_for_requested_scope": False,
            "completeness_category": terminal,
            "completeness_basis": terminal,
            "deficiencies": [terminal],
        }
    se, re_, sc, rs, cap = (b["source_exhausted"], b["record_errors"], b["scope_coverage_proven"],
                            b["results_exhausted"], b["cap_has_more"])
    # deficiencies: fixed gate order of 3.3
    d = []
    if se is not True:
        d.append("source_scan_incomplete")
    if re_ != 0:  # covers None and > 0
        d.append("record_errors")
    if sc is not True:
        d.append("scope_coverage_unproven")
    if rs is not True:
        d.append("result_page_not_exhausted")
    if cap is None:
        d.append("result_limit_unknown")
    elif cap is True:
        d.append("result_limit_reached")
    # category: priority of 3.2
    if re_ != 0:
        cat = basis = "record_errors"
    elif se is not True:
        cat = basis = "source_scan_incomplete"
    elif sc is not True:
        cat = basis = "scope_coverage_unproven"
    elif cap is not False:
        cat = "result_limit_reached"
        basis = "result_limit_reached" if cap is True else "result_limit_unknown"
    elif rs is not True:
        cat = basis = "result_page_not_exhausted"
    else:
        cat = basis = "complete"
    if cat == "complete":
        return {
            "fetch_status": "complete",
            "is_truncated": False,
            "complete_for_requested_scope": True,
            "completeness_category": "complete",
            "completeness_basis": "complete",
            "deficiencies": [],
        }
    return {
        "fetch_status": "partial",
        "is_truncated": True,
        "complete_for_requested_scope": False,
        "completeness_category": cat,
        "completeness_basis": basis,
        "deficiencies": d,
    }


def gate_case_valid(case):
    """SPEC 2.4 construction guard. Returns None when valid, else a reason string."""
    b = case.get("bundle")
    if not isinstance(b, dict):
        return "bundle not object"
    for k in ("source_exhausted", "scope_coverage_proven", "results_exhausted", "cap_has_more"):
        if k not in b or not (b[k] is None or isinstance(b[k], bool)):
            return "bad gate " + k
    if "record_errors" not in b:
        return "missing record_errors"
    re_ = b["record_errors"]
    if not (re_ is None or (is_int(re_) and re_ >= 0)):
        return "bad record_errors"
    br = b.get("basis_refs")
    if "basis_refs" in b and not (isinstance(br, list) and all(isinstance(x, str) for x in br)):
        return "bad basis_refs"
    if b["scope_coverage_proven"] is True and not br:
        return "scope true without basis_refs"
    for k in ("declared_start", "declared_end", "observed_first", "observed_last"):
        if k in b and b[k] is not None and not isinstance(b[k], str):
            return "bad time " + k
    t = case.get("terminal_status")
    if not (t is None or t in ("failed", "denied")):
        return "bad terminal_status"
    return None


def run(task, cases):
    payload = json.dumps({"task": task, "cases": cases}, ensure_ascii=False).encode("utf-8")
    with tempfile.TemporaryDirectory() as foreign_cwd:
        proc = subprocess.run(["bash", str(HERE / "run.sh")], cwd=foreign_cwd, input=payload,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    if proc.returncode != 0:
        raise SystemExit("run.sh rc=%d stderr=%s" % (proc.returncode, proc.stderr.decode("utf-8", "replace")[-2000:]))
    raw = proc.stdout
    if raw[:3] == b"\xef\xbb\xbf":
        raise SystemExit("stdout has BOM")
    text = raw.decode("utf-8")
    out = json.loads(text)  # raises if stdout carries anything besides one JSON value
    if proc.stderr.strip():
        sys.stderr.write("[warn] stderr: %s\n" % proc.stderr.decode("utf-8", "replace")[:500])
    if list(out.keys()) != ["language", "results", "notes"]:
        raise SystemExit("top-level keys: %r" % list(out.keys()))
    out["_raw"] = raw
    return out


def main():
    fails = []
    gate_cases = VECTORS["gate_cases"]
    adapter_cases = [dict(c) for c in VECTORS["adapter_cases"]]
    for c in adapter_cases:
        c["csv_path"] = (ROOT / "vectors" / "cases" / pathlib.Path(c["csv_path"]).name).as_posix()

    # ---- assess
    a_out = run("assess", gate_cases)
    if a_out["language"] != "csharp" or len(a_out["results"]) != len(gate_cases):
        fails.append("assess: bad language or result count")
    stat = {"assessment": 0, "error": 0}
    dist = {}
    for case, res in zip(gate_cases, a_out["results"]):
        cid = case["id"]
        if res.get("id") != cid:
            fails.append("%s: id/order mismatch" % cid)
            continue
        valid = gate_case_valid(case)
        if valid is not None:
            if "error" not in res or "assessment" in res or not isinstance(res["error"], str) or not res["error"]:
                fails.append("%s: expected error (%s), got %r" % (cid, valid, res))
            else:
                stat["error"] += 1
            continue
        if "error" in res or "assessment" not in res:
            fails.append("%s: unexpectedly rejected: %r" % (cid, res))
            continue
        if set(res.keys()) != {"id", "assessment"}:
            fails.append("%s: extra keys %r" % (cid, list(res.keys())))
        got = res["assessment"]
        if list(got.keys()) != ASSESS_KEYS:
            fails.append("%s: assessment key order %r" % (cid, list(got.keys())))
            continue
        exp = kernel(case["bundle"], case.get("terminal_status"))
        for k in ASSESS_KEYS:
            if got[k] != exp[k] or type(got[k]) is not type(exp[k]):
                fails.append("%s: %s expected %r got %r" % (cid, k, exp[k], got[k]))
        stat["assessment"] += 1
        dist[exp["completeness_category"]] = dist.get(exp["completeness_category"], 0) + 1
    print("assess: %d cases -> %r, category dist %r" % (len(gate_cases), stat, dict(sorted(dist.items()))))

    # ---- adapter
    d_out = run("adapter", adapter_cases)
    if d_out["language"] != "csharp" or len(d_out["results"]) != len(adapter_cases):
        fails.append("adapter: bad language or result count")
    print("adapter: %d cases" % len(adapter_cases))
    for case, res in zip(adapter_cases, d_out["results"]):
        cid = case["id"]
        if res.get("id") != cid:
            fails.append("%s: id/order mismatch" % cid)
            continue
        if set(res.keys()) != {"id", "bundle", "assessment"}:
            fails.append("%s: keys %r" % (cid, list(res.keys())))
            continue
        b, a = res["bundle"], res["assessment"]
        if list(b.keys()) != BUNDLE_KEYS:
            fails.append("%s: bundle key order %r" % (cid, list(b.keys())))
        if list(a.keys()) != ASSESS_KEYS:
            fails.append("%s: assessment key order %r" % (cid, list(a.keys())))
            continue
        # SPEC 1.2 / 4.3: an unreadable or missing CSV forces terminal "failed" unless the case set one.
        eff_terminal = case.get("terminal_status")
        if eff_terminal is None and not pathlib.Path(case["csv_path"]).exists():
            eff_terminal = "failed"
            print("  (%s: csv missing -> expected terminal 'failed')" % cid)
        exp = kernel(b, eff_terminal)
        for k in ASSESS_KEYS:
            if a[k] != exp[k] or type(a[k]) is not type(exp[k]):
                fails.append("%s: %s expected %r got %r" % (cid, k, exp[k], a[k]))
        print("  %s gates=[se=%s re=%s sc=%s rs=%s cap=%s] -> %s/%s def=%s" % (
            cid, b["source_exhausted"], b["record_errors"], b["scope_coverage_proven"],
            b["results_exhausted"], b["cap_has_more"], a["fetch_status"], a["completeness_category"],
            a["deficiencies"]))

    print("notes: assess=%d adapter=%d" % (len(a_out["notes"]), len(d_out["notes"])))
    if fails:
        print("FAIL (%d):" % len(fails))
        for f in fails[:60]:
            print("  -", f)
        raise SystemExit(1)
    print("OK: 0 differences against SPEC-derived expectations")


if __name__ == "__main__":
    main()
