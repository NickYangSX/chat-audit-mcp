# Parser normalization and exports test record

Date: 2026-11-30 (Asia/Shanghai)

## Environment

- Python: 3.15.2
- Platform: Windows
- All parser fixtures and messages used in tests are synthetic.

## Commands and results

```powershell
python -m unittest discover tests
```

```text
Ran 33 tests in 1.167s
OK
```

```powershell
python -m compileall -q src tests benchmarks
```

```text
passed
```

## Regressions covered

- Empty `thread_id`, `root_message_id`, and `parent_message_id` values normalize to `null`.
- `TelegramJSONParser` is included in `chat_audit_mcp.parsers.__all__` and exported from the package.
- QQ parser warnings are stored only in `scan_report.warnings`; the redundant `self.warnings` attribute has been removed.
