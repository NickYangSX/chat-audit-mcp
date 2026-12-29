# Dual-export smoke (local, validation-only)

Status: **complete (real dual-export smoke, 3/3 cases matched expectation)**.
Not part of CI or the frozen `evidence-mcp` wire schema. Raw exports, the
decrypted database, and the key file stay on the user's machine and are not
committed.

## Materials

Two authorized exports of the same QQNT group conversation, produced with
`ntqq-exporter` (v0.2.x) from one locally decrypted `nt_msg_plain.db` snapshot:

| Artifact | Rows | Time range (local, GMT+8) | Role |
|---|---:|---|---|
| `export_full.csv` | 909 | `2026-12-16 18:34:34` → `2026-12-29 21:16:59` | full export |
| `export_subset.csv` | 96 | `2026-12-16 18:34:34` → `2026-12-20 18:55:19` | nested prefix (`--limit 100`) |

Both CSVs have headers `时间 / 方向 / 类型 / 内容`, UTF-8 BOM. The `方向`
column only contains `我` / `对方`; there is **no message ID and no sender UID**.

## Read-only findings

1. **Coverage nesting holds on real data.** The 96-row subset is the exact
   leading prefix of the 909-row full export under a content fingerprint, and
   its time window is strictly nested inside the full window. Real
   `coverage_merge` nested-interval case.
2. **CSV content fingerprint is unsafe as a verified dedup key.** 909 rows
   yield only 843 unique `(时间, 方向, 类型, 内容)` fingerprints: 66 extra
   duplicate rows across 64 repeated groups, affecting 130 rows (subset: 96
   rows / 93 unique / 3 repeated groups / 6 rows). Marking this key `verified`
   would over-deduplicate distinct messages and turn an `EXISTS` claim into a
   false negative. Under SPEC it must be `declared_only` / `unknown`, so the
   two CSVs alone cannot produce a `resolved` dedup state.
3. **Real stable keys are available in the decrypted database.** In
   `group_msg_table`, the target group has 913 rows and **913 distinct 64-bit
   `rowid` values**, plus `40020` (sender UID) and `40050` (Unix seconds).
   `rowid` is the explicit, stable dedup key for the smoke; scheme
   `ntqq-group-msg-rowid-v1`.
4. **Real data has a dirty timestamp.** At least one row has `40050 = 0`,
   which dragged the first run's `coverage_union` start to
   `1970-01-01T00:00:00Z`. The runner now excludes non-positive `40050` rows
   from coverage computation and reports the excluded count explicitly.
5. **Over-claiming `complete` on a nested source is caught as a real
   conflict.** The first run's absent case declared both sources `complete`
   over the full requested scope while the subset only covered a prefix.
   `conflict_detect` correctly emitted `coverage_declaration_conflict`
   (`complete_but_scope_has_gap`) and returned `INDETERMINATE /
   conflicting_sources` instead of a plain coverage-gap reason.

The core smoke finding: `ntqq-exporter`'s four-column CSV drops the identity
that the protocol requires. The smoke therefore uses rowids from the local
plaintext database, not the CSV content fingerprint.

## Observation-set design

`dual_export_smoke.py` constructs observation sources over the **same**
snapshot and declared lineage `ntqq:local-snapshot:group:<group_uid>`:

- `ntqq-rowid-full` — `complete` / `verified`, full observed interval, `authority_rank: 2`
- `ntqq-rowid-subset` — `complete` or `partial` / `verified`, nested prefix interval, `authority_rank: 1`

Three cases after incorporating the real-data findings:

| case_id | Claim | Requested scope | Expected |
|---|---|---|---|
| `smoke-rowid-exists-nested-coverage` | `exists` on a real `msg:<rowid>` | nested subset window | `SATISFIED / verified_witness`, `dedup_status: resolved`, 1 deduped observation, 0 conflicts, `independence_status: known`, `independent_lineage_count: 1` |
| `smoke-rowid-absent-coverage-gap` | `absent` on a probe subject | full window, single `partial` subset source | `INDETERMINATE / required_sources_incomplete_or_unknown`, 0 conflicts |
| `smoke-rowid-overclaimed-complete-conflict` | `absent` on a probe subject | full window, both sources declared `complete` | `INDETERMINATE / conflicting_sources`, 1 `coverage_declaration_conflict` locating `ntqq-rowid-subset` |

## Recorded run — round 1 (raw, before cleanup)

Command (run from repository root, PowerShell):

```powershell
python validation/multi-source/dual_export_smoke.py `
  --db "C:\Users\35742\QQNT-Database-Export-Tool\ntqq-exporter\nt_msg_plain.db" `
  --group-uid 594150464 `
  --csv-full "C:\Users\35742\QQNT-Database-Export-Tool\ntqq-exporter\export_full.csv" `
  --csv-subset "C:\Users\35742\QQNT-Database-Export-Tool\ntqq-exporter\export_subset.csv"
```

Key output values:

```json
{
  "smoke_type": "real_rowid_two_nested_exports",
  "shared_underlying_source": "ntqq:local-snapshot:group:594150464",
  "row_count_in_db_for_group": 913,
  "observed_min_ts": 0,
  "observed_max_ts": 1798550219,
  "distinct_rowids": 913,
  "cases": [
    {
      "case_id": "smoke-rowid-exists-nested-coverage",
      "claim": {"kind": "exists", "subject_id": "msg:7720485229354278403"},
      "judgment": {"judgment": "SATISFIED", "reason": "verified_witness"},
      "verification_status": "declared_only",
      "verification_scope": "internal_consistency_only",
      "source_materials_opened": false,
      "coverage_union": [{"start": "1970-01-01T00:00:00Z", "end": "2026-12-29T13:17:00Z"}],
      "all_required_sources_complete": true,
      "independence_status": "known",
      "independent_lineage_count": 1,
      "dedup_status": "resolved",
      "deduped_observation_count": 1,
      "dedup_uncertainty_count": 0,
      "conflict_count": 0,
      "authority_preference_count": 0
    },
    {
      "case_id": "smoke-rowid-absent-coverage-gap",
      "claim": {"kind": "absent", "subject_id": "msg:definitely-absent-smoke-probe"},
      "judgment": {"judgment": "INDETERMINATE", "reason": "conflicting_sources"},
      "verification_status": "conflicting",
      "all_required_sources_complete": false,
      "dedup_status": "resolved",
      "conflict_count": 1
    }
  ],
  "unverified_content_fingerprint": {
    "export_full.csv": {"rows": 909, "unique_fingerprints": 843, "repeated_fingerprint_groups": 64, "rows_in_repeated_groups": 130},
    "export_subset.csv": {"rows": 96, "unique_fingerprints": 93, "repeated_fingerprint_groups": 3, "rows_in_repeated_groups": 6}
  }
}
```

Interpretation: `exists` behaved exactly as designed on real rowids (two
observations merged into one verified witness, `SATISFIED`). The `absent` case's
`conflicting_sources` was the protocol correctly reporting the overclaimed
`complete` declaration, not a defect.

## Recorded run — round 2 (cleaned cases, passed)

Same command as round 1, re-run after excluding non-positive `40050` rows and
splitting the absent case into coverage-gap and overclaimed-complete cases.

Dataset summary:

```json
{
  "smoke_type": "real_rowid_two_nested_exports",
  "source_materials_opened_by_experiment": false,
  "raw_exports_committed": false,
  "shared_underlying_source": "ntqq:local-snapshot:group:594150464",
  "row_count_in_db_for_group": 913,
  "nonpositive_ts_rows_excluded": 4,
  "observed_min_ts": 1797417274,
  "observed_max_ts": 1798550219,
  "distinct_rowids": 909
}
```

Cross-check: 909 usable rows / 909 distinct rowids matches `export_full.csv`'s
909 exported rows exactly — the 4 rows with `40050 = 0` were also skipped by
the exporter. UTC `2026-12-16T10:34:34Z` equals local (GMT+8)
`2026-12-16 18:34:34`, matching the CSV's `first`; `2026-12-29T13:17:00Z`
equals local `21:17:00`, within one second of the CSV's `last` (`21:16:59`,
truncated to whole seconds). Real timestamps and real IDs line up.

Case results (all 3 matched expectation):

| case_id | Judgment | Reason | complete | dedup | conflicts |
|---|---|---|---|---|---|
| `smoke-rowid-exists-nested-coverage` | `SATISFIED` | `verified_witness` | true | `resolved`, 1 deduped obs, 0 uncertainties | 0 |
| `smoke-rowid-absent-coverage-gap` | `INDETERMINATE` | `required_sources_incomplete_or_unknown` | false | `resolved`, 0 obs | 0 |
| `smoke-rowid-overclaimed-complete-conflict` | `INDETERMINATE` | `conflicting_sources` | false | `resolved`, 0 obs | 1 |

All cases report `verification_status: declared_only` (except the conflict
case: `conflicting`), `verification_scope: internal_consistency_only`,
`source_materials_opened: false`, `independence_status: known`,
`independent_lineage_count: 1`, `authority_preference_count: 0`.

The single conflict is fully localized:

```json
{
  "kind": "coverage_declaration_conflict",
  "field": "coverage_intervals",
  "source_ids": ["ntqq-rowid-subset"],
  "observed_status": "complete_but_scope_has_gap",
  "verification_status": "conflicting"
}
```

Conclusion: on real QQNT data, verified `rowid` keys survive cross-export
dedup, nested half-open coverage merges without drift, a partial source cannot
support an absence claim, and an overclaimed `complete` declaration is caught
and localized. With this item closed, the P1 dual-export smoke is no longer
pending.

## Proof boundary

- Both sources come from **one** local database snapshot and declare the **same**
  `shared_underlying_source`. This smoke validates that real IDs survive the
  mapping/dedup pipeline; it is **not** an independent dual-source corroboration
  case.
- Reports emitted by `evaluate_case` carry
  `verification_scope: internal_consistency_only` and
  `source_materials_opened: false`. A declared `verified` status is still an
  upstream assertion without an independent source checker.
- No raw export, decrypted database, key file, or chat text is included in this
  report or in any fixture.
