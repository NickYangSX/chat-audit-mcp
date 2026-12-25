# Command-line report

Besides the MCP tools, a standalone CLI renders the audit result into a **human-readable, printable, shareable HTML audit report** — a credential for people, alongside the JSON receipts for agents.

```bash
# after installation (or run the module directly)
chat-audit-report imports/qq-group.csv
python -m chat_audit_mcp.report_cli imports/qq-group.csv
```

The report includes: the completeness verdict badge with all six gate results, the three-layer time-coverage comparison (requested / declared / observed), the source file's SHA-256 with independent verification commands, the `network = 0` processing declaration, and an honest completeness-boundary note. By default it writes `<file-name>.audit.html` next to the source; open it in a browser or print it to PDF.

Common options:

| Option | Meaning |
| --- | --- |
| `--start / --end` | audit interval (UTC RFC 3339, half-open) |
| `--coverage-start / --coverage-end` | declared export coverage |
| `--parser` | `auto`, `mock_csv`, `qq_csv`, `qq_json`, `telegram_json` |
| `--chat-id` | audit only one conversation (useful for Telegram full exports) |
| `--out` | output path, default `<file-name>.audit.html` |

The CLI shares the same query, parsing, and completeness logic as the MCP tools; only the presentation changes — the verdict cannot differ because it went through the CLI.
