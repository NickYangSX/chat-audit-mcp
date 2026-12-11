# evidence-mcp: portable completeness protocol

`evidence_mcp` is a source-neutral Python library for MCP servers that give an
Agent bounded, potentially incomplete evidence. It does not read files, call
APIs, store receipts, log data, or know what a chat, invoice, email, or event
means. An adapter supplies the evidence for each check; the library makes the
same conservative completeness decision for every source domain.

## The five evidence gates

A result is complete for its requested scope only when every gate is proven:

1. **Source exhausted** — the source stream/page walk reached its defined end.
2. **No relevant record errors** — no in-scope source records were skipped or
   failed to normalize, and no skipped records have unknown scope. Errors
   proven to be outside the request remain visible in adapter metadata but do
   not make that request incomplete.
3. **Scope covered** — evidence establishes that the source covers the full
   requested boundary. Reaching EOF alone does not establish this.
4. **Results exhausted** — all result pages for the request have been read.
5. **No result cap** — a safety limit is proven not to have stopped results
   while matches remain. This gate input, `result_limit_reached`, is tri-state:
   `False` = proven no cap omission (passes), `True` = confirmed omission,
   `None` = unknown. Only `False` passes. The default is `None`, so omitting the
   argument cannot accidentally claim completeness. `None` must never be
   coerced to `False`; the portable category is `result_limit_reached` for both
   failure states, while `completeness_basis` distinguishes `result_limit_unknown`
   from `result_limit_reached`.

An unknown boolean check does not pass. An adapter must not turn absence of
evidence into proof. For example, a file ending at 09:30 cannot prove a
requested interval through 10:00, even if it parsed cleanly to EOF. A file with
observed first and last message times outside the requested interval also does
not prove that it contains every record between those endpoints; the adapter
should require an appropriate declared coverage statement as well. Observed
bounds are a necessary boundary, not proof of no internal gaps — see
[`SPEC.md`](SPEC.md) §3 for the three completeness concepts and the required
structured coverage evidence.

## Stable decision and adapter detail

`assess_completeness()` returns these portable fields:

```json
{
  "fetch_status": "partial",
  "is_truncated": true,
  "complete_for_requested_scope": false,
  "completeness_category": "scope_coverage_unproven",
  "completeness_basis": "file_time_coverage_partial"
}
```

The standalone JSON Schema for this object is
[`evidence-mcp.schema.json`](evidence-mcp.schema.json).

`completeness_category` is the stable, source-neutral classification. The
adapter may map that category to a precise `completeness_basis`, such as
`file_time_coverage_partial`, `api_cursor_expired`, or
`invoice_archive_interval_unknown`, using `BasisLabels`. Keep source-specific
facts (declared range, observed bounds, cursor state, parse counts) beside this
object in an adapter-owned `source_scan` or equivalent structure. Never hide
these details behind the category label.

Categories are evaluated in this deterministic order: record errors, source
scan incomplete, scope coverage unproven, result limit reached, result page not
exhausted, complete. A terminal `failed` or `denied` state is preserved as such
and always has `complete_for_requested_scope: false`. The `partial` status is
truncated and incomplete. A clean complete assessment requires all five gates.

The library is intentionally small and side-effect free. Its independently
buildable distribution lives in `packages/evidence-mcp/`, with import package
`packages/evidence-mcp/src/evidence_mcp/`, and has no third-party dependencies.
It can be reused by meeting, email, invoice, log, crawl, and document MCP
adapters by translating their source-specific boundary evidence to the five
gate inputs. Keep
authorization, provenance, audit logging, data retention, and source semantics
in the host adapter; this library does not claim to provide them.

## Adapter checklist

- Normalize request boundaries before assessing scope coverage.
- Define what “source exhausted” means for the specific API or local file.
- Count malformed/skipped records; classify them as in-scope, out-of-scope, or
  unknown when the source provides enough evidence. Unknown-scope errors block
  completeness; do not silently drop errors.
- Prove the requested interval is inside declared and observed source coverage,
  and retain structured coverage evidence beside the portable result. State
  what continuity level the source can actually prove; boundary coverage is not
  proof of no internal gaps.
- Treat pagination and safety limits as separate gates. Evaluate
  `result_limit_reached` as tri-state: pass only on proven `False`; keep `None`
  (unknown) distinct from `True` (confirmed cap) in the basis label.
- Return source-specific bounds and failure details with the portable result.
- Keep source history completeness separate from completeness of the requested
  scope. A complete import does not prove the source platform exported all
  historical records.
- Preserve the original assessment across pages; do not mark a logical query
  complete until continuation is exhausted.

## Local chat adapter example

The chat adapter calls `assess_completeness()` with parser EOF, the count of
in-scope plus unknown-scope parse errors, proven declared-and-observed time
coverage, page exhaustion, and the `max_messages` cap. The full-file parse
error count and scoped counts remain available in `source_scan`. It maps the
portable categories to the existing contract:

| Category | Chat adapter `completeness_basis` |
| --- | --- |
| `complete` | `parsed_from_file_end` |
| `source_scan_incomplete` | `source_scan_incomplete` |
| `record_errors` | `parse_error_before_file_end` |
| `scope_coverage_unproven` | `file_time_coverage_partial` |
| `result_page_not_exhausted` | `result_page_not_exhausted` |
| `result_limit_reached` | `stopped_at_message_limit` |

The Agent prompt must still warn at the top whenever status is not complete,
`is_truncated` is true, or `complete_for_requested_scope` is false.
