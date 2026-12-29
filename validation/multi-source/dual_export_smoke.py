"""Local dual-export smoke for the validation-only multi-source experiment.

Read-only. Uses real QQNT rowids as verified dedup keys and never opens message
payloads (40800), keys.json, or any raw export for inclusion in the repository.
Raw source materials stay on the user's machine; only aggregate findings are
recorded in DUAL_EXPORT_SMOKE.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE.parents[2] / "packages" / "evidence-mcp" / "src"))
from multi_source import evaluate_case  # noqa: E402

KEY_SCHEME = "ntqq-group-msg-rowid-v1"
LINEAGE_PREFIX = "ntqq:local-snapshot:group"


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _interval(start_ts: int, end_ts: int) -> dict[str, str]:
    return {"start": _iso(start_ts), "end": _iso(end_ts)}


def _source(
    source_id: str,
    lineage: str,
    rank: int,
    interval: dict[str, str],
) -> dict[str, object]:
    return {
        "source_id": source_id,
        "shared_underlying_source": lineage,
        "authority_rank": rank,
        "coverage_status": "complete",
        "coverage_verification_status": "verified",
        "coverage_intervals": [interval],
    }


def _observation(
    obs_id: str,
    source_id: str,
    subject_id: str,
    rowid: int,
    ts: int,
    sender_uid: str,
    basis: str,
) -> dict[str, object]:
    return {
        "observation_id": obs_id,
        "source_id": source_id,
        "subject_id": subject_id,
        "match_status": "witness",
        "verification_status": "verified",
        "field": "message_existence",
        "value": {"timestamp": ts, "sender_uid": sender_uid},
        "dedup_key": str(rowid),
        "dedup_key_scheme": KEY_SCHEME,
        "dedup_key_status": "verified",
        "basis_refs": [basis],
    }


def load_rows(db_path: Path, group_uid: str) -> tuple[list[tuple[int, int, str]], int]:
    """Read rowid, timestamp, sender only; exclude non-positive 40050 rows."""
    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        raw = con.execute(
            'SELECT rowid, "40050", "40020" FROM group_msg_table '
            'WHERE CAST("40021" AS TEXT) = ? ORDER BY "40050", rowid',
            (group_uid,),
        ).fetchall()
    finally:
        con.close()
    parsed = [(int(r), int(t), str(s or "")) for r, t, s in raw]
    usable = [(r, t, s) for r, t, s in parsed if t > 0]
    return usable, len(parsed) - len(usable)


def _summary(result: dict[str, object]) -> dict[str, object]:
    return {
        "case_id": result["case_id"],
        "claim": result["claim"],
        "judgment": result["judgment"],
        "verification_status": result["verification_status"],
        "verification_scope": result["verification_scope"],
        "source_materials_opened": result["source_materials_opened"],
        "coverage_union": result["coverage_union"],
        "all_required_sources_complete": result["all_required_sources_complete"],
        "independence_status": result["independence_status"],
        "independent_lineage_count": result["independent_lineage_count"],
        "dedup_status": result["dedup_status"],
        "deduped_observation_count": len(result["deduped_observations"]),
        "dedup_uncertainty_count": len(result["dedup_uncertainties"]),
        "conflict_count": len(result["conflicts"]),
        "conflicts": [
            {
                "kind": c["kind"],
                "field": c["field"],
                "source_ids": c["source_ids"],
                "observed_status": c.get("observed_status"),
                "verification_status": c["verification_status"],
            }
            for c in result["conflicts"]
        ],
        "authority_preference_count": len(result["authority_preferences"]),
    }


def build_cases(rows: list[tuple[int, int, str]], group_uid: str) -> list[dict[str, object]]:
    lineage = f"{LINEAGE_PREFIX}:{group_uid}"
    full_start, full_end = rows[0][1], rows[-1][1] + 1
    pivot = rows[min(96, len(rows) - 1)][1]
    sub_start, sub_end = rows[0][1], pivot + 1
    full_iv = _interval(full_start, full_end)
    sub_iv = _interval(sub_start, sub_end)
    src_full = _source("ntqq-rowid-full", lineage, 2, full_iv)
    src_sub = _source("ntqq-rowid-subset", lineage, 1, sub_iv)
    required = ["ntqq-rowid-full", "ntqq-rowid-subset"]

    # Pick a real message inside the nested subset window as the EXISTS subject.
    witness = next(r for r in rows if sub_start <= r[1] < sub_end)
    rowid, ts, sender = witness
    subject = f"msg:{rowid}"
    obs_full = _observation(
        "rowid-full-1", "ntqq-rowid-full", subject, rowid, ts, sender,
        f"db:group_msg_table:rowid:{rowid}:full",
    )
    obs_sub = _observation(
        "rowid-subset-1", "ntqq-rowid-subset", subject, rowid, ts, sender,
        f"db:group_msg_table:rowid:{rowid}:subset",
    )

    case_a = {
        "case_id": "smoke-rowid-exists-nested-coverage",
        "requested_scope": sub_iv,
        "required_sources": required,
        "sources": [src_full, src_sub],
        "observations": [obs_full, obs_sub],
        "claim": {"kind": "exists", "subject_id": subject},
    }
    # A single partial source cannot support an absence claim over the full
    # requested scope -> clean coverage-gap INDETERMINATE, no conflict.
    src_sub_partial = _source("ntqq-rowid-subset", lineage, 1, sub_iv)
    src_sub_partial["coverage_status"] = "partial"
    case_b = {
        "case_id": "smoke-rowid-absent-coverage-gap",
        "requested_scope": full_iv,
        "required_sources": ["ntqq-rowid-subset"],
        "sources": [src_sub_partial],
        "observations": [],
        "claim": {"kind": "absent", "subject_id": "msg:definitely-absent-smoke-probe"},
    }
    # Same lineage, both marked complete, but the subset's declared intervals
    # do not cover the full requested scope -> locatable coverage declaration
    # conflict (real behavior observed on the first smoke run).
    case_c = {
        "case_id": "smoke-rowid-overclaimed-complete-conflict",
        "requested_scope": full_iv,
        "required_sources": required,
        "sources": [src_full, src_sub],
        "observations": [],
        "claim": {"kind": "absent", "subject_id": "msg:definitely-absent-smoke-probe"},
    }
    return [case_a, case_b, case_c]


def fingerprint_stats(csv_paths: list[Path]) -> dict[str, object]:
    """Record the observed collision behavior of an unverified content fingerprint."""
    if not csv_paths or not all(p.exists() for p in csv_paths):
        return {"status": "skipped"}
    stats: dict[str, object] = {}
    for p in csv_paths:
        with p.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        keys = [
            hashlib.sha256(
                "|".join(r.get(c, "") for c in ("时间", "方向", "类型", "内容")).encode()
            ).hexdigest()[:16]
            for r in rows
        ]
        counts = Counter(keys)
        stats[p.name] = {
            "rows": len(rows),
            "unique_fingerprints": len(counts),
            "repeated_fingerprint_groups": sum(1 for v in counts.values() if v > 1),
            "rows_in_repeated_groups": sum(v for v in counts.values() if v > 1),
            "headers": list(rows[0].keys()) if rows else [],
        }
    return {"status": "observed", "scheme": "content-fingerprint-unverified", "files": stats}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", required=True, type=Path, help="Read-only path to nt_msg_plain.db")
    ap.add_argument("--group-uid", required=True, help="QQNT group uid (40021)")
    ap.add_argument("--csv-full", type=Path, help="Optional ntqq-exporter full CSV for fingerprint stats")
    ap.add_argument("--csv-subset", type=Path, help="Optional ntqq-exporter subset CSV")
    ap.add_argument("--out", type=Path, help="Optional JSON output path (stdout if omitted)")
    args = ap.parse_args()

    rows, nonpositive_ts_rows = load_rows(args.db, args.group_uid)
    if not rows:
        print("No usable rows found for group", args.group_uid, file=sys.stderr)
        return 1

    cases = build_cases(rows, args.group_uid)
    report = {
        "smoke_type": "real_rowid_two_nested_exports",
        "source_materials_opened_by_experiment": False,
        "raw_exports_committed": False,
        "shared_underlying_source": f"{LINEAGE_PREFIX}:{args.group_uid}",
        "row_count_in_db_for_group": len(rows) + nonpositive_ts_rows,
        "nonpositive_ts_rows_excluded": nonpositive_ts_rows,
        "observed_min_ts": rows[0][1],
        "observed_max_ts": rows[-1][1],
        "distinct_rowids": len({r[0] for r in rows}),
        "cases": [_summary(evaluate_case(c)) for c in cases],
        "unverified_content_fingerprint": fingerprint_stats(
            [p for p in (args.csv_full, args.csv_subset) if p is not None]
        ),
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(payload + "\n", encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
