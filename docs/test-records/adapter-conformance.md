# Adapter specification and conformance test record

Date: 2026-11-30 (Asia/Shanghai)

## Environment

- Python: 3.15.2
- Platform: Windows
- Fixtures contain synthetic chat data only.

## Commands and results

```powershell
python -m unittest discover tests
```

```text
Ran 37 tests in 1.393s
OK
```

```powershell
python -m compileall -q src tests benchmarks
```

```text
passed
```

```powershell
python -m json.tool docs/tool-schemas.json > $null
```

```text
valid JSON
```

## Coverage

- Added the adapter specification for parser identity/versioning, supported
  formats, normalized message fields, `ScanReport`, and error semantics.
- Added shared conformance validators and ran them against the bundled QQ CSV,
  QQ JSON/JSONL, Telegram JSON, and Mock CSV parsers.
- Verified that registry adapters declare supported extensions and that their
  streaming/indexing capability flags agree with their declarations.
