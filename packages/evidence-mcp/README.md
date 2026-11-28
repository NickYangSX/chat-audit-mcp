# evidence-mcp

Small, source-neutral Python library for expressing whether an MCP result is
complete for the scope an Agent requested. It is suitable for chat, email,
meeting, invoice, log, crawl, and document adapters.

Install this as its own distribution from the monorepo root:

```bash
python -m pip install ./packages/evidence-mcp
```

After confirming the PyPI name is available and publishing the distribution,
the same package can be installed by name:

```bash
python -m pip install evidence-mcp
```

The library has no runtime dependencies and performs no I/O. The caller
provides evidence for five gates: source exhaustion, record errors, requested
scope coverage, result pagination, and result caps. Unknown evidence must be
treated as incomplete. See the repository's
[`evidence-mcp-protocol.md`](../../docs/evidence-mcp-protocol.md) and
[`evidence-mcp.schema.json`](../../docs/evidence-mcp.schema.json).

## Minimal use

```python
from evidence_mcp import BasisLabels, assess_completeness

assessment = assess_completeness(
    source_exhausted=True,
    record_errors=0,
    scope_coverage_proven=True,
    results_exhausted=True,
    result_limit_reached=False,
    basis_labels=BasisLabels(
        complete="parsed_from_file_end",
        scope_coverage_unproven="file_time_coverage_partial",
    ),
)
print(assessment.to_dict())
```

The library decides only the portable integrity classification. It does not
provide authorization, source provenance, auditing, persistence, or guarantees
about upstream source history.

