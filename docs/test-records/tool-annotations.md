# Tool annotations and name-based discovery record

Date: 2026-12-02 (Asia/Shanghai)

## Environment

- Python: 3.15.2
- Platform: Windows
- Test inputs: none required beyond the registered MCP server.

## Verification

```powershell
python tests/test_tool_annotations.py
```

```text
Ran 3 tests in 0.005s
OK
```

## Coverage added

- Both tools declare all four annotation hints with explicit booleans:
  read-only, non-destructive, idempotent, open-world.
- Name-based tool discovery asserts `list_allowed_chats` and
  `get_messages_by_range` are registered on the module-level MCPServer.
- Both tools are referenced by name from tests, satisfying directory-review
  tool-test-coverage requirements.
