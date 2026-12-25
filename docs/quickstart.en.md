# Quick setup

This guide covers installation, full paths, environment variables, export coverage, and common errors. The project requires Python 3.11+ and runs as an MCP stdio server.

## 1. Prepare an export

Use a tool you trust to export the chat, then place the file in a local directory. For example:

    chat-audit-mcp/
    └── imports/
        └── qq-group.csv

The repository does not include real chat data. The repository imports/ directory is ignored by Git and can hold local exports, but protect those files according to your own backup and access policies.

Supported inputs are QQ CSV, JSON, JSONL / NDJSON, and Telegram Desktop JSON. CHAT_PARSER=auto is the default. If a JSON structure cannot be identified uniquely, the server returns FORMAT_AMBIGUOUS; set the parser explicitly. A full Telegram export can expose multiple conversations through list_allowed_chats.

## 2. Install

We recommend creating a virtual environment in the project or a dedicated environment:

    python -m venv .venv

macOS / Linux:

    .venv/bin/python -m pip install chat-audit-mcp

Windows PowerShell:

    ./.venv/Scripts/python.exe -m pip install chat-audit-mcp

This installs chat-audit-mcp and evidence-mcp, and provides the chat-audit-mcp, chat-audit-report, chat-audit-trust, chat-audit-keygen, and chat-audit-confirm commands. On Windows, tzdata is installed for IANA time zones such as Asia/Shanghai.

For development from a source checkout, install the local evidence-mcp package before the main package:

macOS / Linux:

    .venv/bin/python -m pip install -e ./packages/evidence-mcp
    .venv/bin/python -m pip install -e .

Windows PowerShell:

    ./.venv/Scripts/python.exe -m pip install -e ./packages/evidence-mcp
    ./.venv/Scripts/python.exe -m pip install -e .

## 3. Get two absolute paths

MCP clients usually do not use your terminal's current directory. Use absolute paths in the configuration:

- Server command: project directory/.venv/bin/chat-audit-mcp on macOS / Linux; project directory\.venv\Scripts\chat-audit-mcp.exe on Windows.
- Import directory: for example, project directory/imports.

If you installed into a system environment instead of a virtual environment, make sure chat-audit-mcp is on the MCP client's PATH. If the client cannot resolve the command, use the executable's full path.

On macOS / Linux, use ls -l to inspect the command path. In Windows PowerShell:

    Test-Path '<project directory>\.venv\Scripts\chat-audit-mcp.exe'

## 4. Configure your MCP client

Add the following to an MCP stdio client's settings. Configuration locations vary by client. Common Claude Desktop locations are ~/Library/Application Support/Claude/claude_desktop_config.json on macOS and %APPDATA%\Claude\claude_desktop_config.json on Windows. For Cursor, Cline, and other clients, use their MCP settings or configuration file.

    {
      "mcpServers": {
        "chat-audit-mcp": {
          "command": "<absolute path to the server command>",
          "args": [],
          "env": {
            "CHAT_IMPORT_ROOT": "<absolute path to the export directory>",
            "CHAT_FILE_NAME": "qq-group.csv",
            "CHAT_PARSER": "auto",
            "CHAT_SOURCE_ID": "qq-export-2026-11",
            "CHAT_PLATFORM": "qq-export",
            "CHAT_ID": "local:qq-group-01",
            "CHAT_NAME": "Project discussion",
            "CHAT_SOURCE_TIMEZONE": "Asia/Shanghai",
            "SOURCE_COVERAGE_START": "2026-11-27T00:00:00Z",
            "SOURCE_COVERAGE_END": "2026-11-28T00:00:00Z"
          }
        }
      }
    }

In Windows JSON paths, write each backslash twice, for example C:\\Users\\me\\chat-audit-mcp\\.venv\\Scripts\\chat-audit-mcp.exe.

### Environment variables

| Variable | Purpose |
| --- | --- |
| CHAT_IMPORT_ROOT | Directory containing the export |
| CHAT_FILE_NAME | Filename relative to the import directory |
| CHAT_PARSER | auto, mock_csv, qq_csv, qq_json, or telegram_json |
| CHAT_SOURCE_ID | Stable identifier for this import snapshot; use a new value when replacing the file |
| CHAT_PLATFORM | Source label; does not imply official API access |
| CHAT_ID | Local conversation identifier; may be omitted for a full Telegram export |
| CHAT_NAME | Display name for the agent; may be omitted for a full Telegram export |
| CHAT_SOURCE_TIMEZONE | Time zone for naive time strings; Unix timestamps are converted using UTC |
| SOURCE_COVERAGE_START / SOURCE_COVERAGE_END | Actual export coverage, in RFC 3339 with a time zone |
| CHAT_MAX_SOURCE_FILE_BYTES | Whole JSON export size limit, 128 MiB by default; does not apply to QQ JSONL / NDJSON |

The size limit is an input guardrail. It does not guarantee that a file below the limit can be parsed on every machine; check available memory before raising it.

## 5. Restart and verify the connection

Fully quit and restart your MCP client so it reloads the configuration. First ask:

> List the available chat conversations.

The agent should call list_allowed_chats and return the conversation ID you configured.

A full Telegram Desktop export does not require CHAT_ID or CHAT_NAME in advance. Call list_allowed_chats first, then query a conversation using its returned telegram:<type>:<id> identifier. If the export has no native conversation ID, the parser builds one from the conversation name and its ordinal in the file.

## 6. Query and check completeness

For example:

> Summarize local:qq-group-01 from 2026-11-27 09:00 to 10:00 UTC. Separate facts from inferences and cite the message ID, time, and speaker for each conclusion. If the data is incomplete, explain what evidence is missing first.

Query bounds use the half-open interval [start_time, end_time): the start is included and the end is excluded. SOURCE_COVERAGE_START and SOURCE_COVERAGE_END should describe the export's actual coverage, not the requested query. Do not guess when the range is unknown; the server will report that completeness is unproven.

When next_page_token is returned, continue with the same query_id and query bounds. MCP clients that support prompts can also use summarize_chat_range for summary guidance.

## Troubleshooting

- FORMAT_AMBIGUOUS: change CHAT_PARSER from auto to the actual format, such as qq_csv, qq_json, or telegram_json.
- SOURCE_UNCONFIGURED or discovery.status unconfigured: check that CHAT_IMPORT_ROOT and CHAT_FILE_NAME are both set, and verify the path, filename, and time zone. Restart the client after changes.
- Command not found: use the full path to the executable in the virtual environment; double each backslash in Windows JSON.
- Completeness warning on the first query: check the declared export coverage and the first and last times observed in the file. Keep the warning if you do not have a reliable declaration.

Chat parsing and retrieval make no network requests by default. Optional trust checks are separate and can use the network only with explicit authorization; see the [privacy policy](../PRIVACY.md) and [trust gate](trust-gate.en.md).
