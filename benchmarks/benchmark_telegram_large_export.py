"""Benchmark Telegram Desktop JSON export parsing with generated, non-sensitive data.

Measures peak Python memory and wall time for the two phases of
``TelegramJSONParser.parse``:

  1. read + ``json.load`` (whole-document object tree)
  2. normalize (building the output message list)

The parser is imported directly, without ``chat_audit_mcp.server``, so this
benchmark does not need optional MCP dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
os.environ["CHAT_SOURCE_TIMEZONE"] = "UTC"
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.parsers.telegram_json import TelegramJSONParser  # noqa: E402


def generate_export(path: Path, messages: int, chats: int, payload_chars: int) -> None:
    """Write a synthetic Telegram Desktop multi-chat JSON export."""
    origin = datetime(2026, 11, 27, 8, tzinfo=timezone.utc)
    filler = "x" * payload_chars
    per_chat = max(1, messages // chats)
    chat_list = []
    serial = 0
    for chat_index in range(chats):
        records = []
        for _ in range(per_chat):
            serial += 1
            stamp = origin + timedelta(seconds=serial)
            records.append(
                {
                    "id": serial,
                    "type": "message",
                    "date": stamp.isoformat(),
                    "date_unixtime": str(int(stamp.timestamp())),
                    "from": "synthetic-sender",
                    "from_id": "user100",
                    "text": f"msg {serial} {filler}",
                }
            )
        chat_list.append(
            {
                "type": "private_group",
                "id": 100 + chat_index,
                "name": f"Synthetic chat {chat_index}",
                "messages": records,
            }
        )
    document = {"chats": {"list": chat_list}}
    with path.open("w", encoding="utf-8") as stream:
        json.dump(document, stream, ensure_ascii=False)


def measure(path: Path, chat_id: str) -> dict[str, Any]:
    """Parse once under tracemalloc, splitting load vs normalize memory."""
    parser = TelegramJSONParser(
        source_id="bench-telegram", chat_id=chat_id, source_timezone="UTC"
    )

    tracemalloc.start()
    total_started = time.perf_counter()

    load_started = time.perf_counter()
    with path.open("r", encoding="utf-8-sig") as stream:
        document = json.load(stream)
    load_seconds = time.perf_counter() - load_started
    load_current, load_peak = tracemalloc.get_traced_memory()
    # Do NOT reset the peak: total_peak must cover the whole parse, including
    # the moment when the json.load object tree and the normalized output
    # coexist. Peak memory is monotonic here, so the post-normalize reading is
    # the true whole-parse high-water mark.

    chats = document["chats"]["list"] if isinstance(document.get("chats"), dict) else [document]
    output: list[dict[str, Any]] = []
    seen_ids: dict[str, set[str]] = {}
    normalize_started = time.perf_counter()
    for ordinal, chat in enumerate(chats, start=1):
        output.extend(parser._normalize_chat(chat, chat_ordinal=ordinal, seen_ids=seen_ids))
    normalize_seconds = time.perf_counter() - normalize_started
    normalize_current, _ = tracemalloc.get_traced_memory()
    total_seconds = time.perf_counter() - total_started
    _, total_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    file_bytes = path.stat().st_size
    return {
        "source_file_bytes": file_bytes,
        "source_file_mib": round(file_bytes / (1024 * 1024), 2),
        "messages_parsed": len(output),
        "load_seconds": round(load_seconds, 4),
        "normalize_seconds": round(normalize_seconds, 4),
        "total_seconds": round(total_seconds, 4),
        "load_resident_mib": round(load_current / (1024 * 1024), 2),
        "load_peak_mib": round(load_peak / (1024 * 1024), 2),
        "normalize_resident_mib": round(normalize_current / (1024 * 1024), 2),
        "total_peak_mib": round(total_peak / (1024 * 1024), 2),
        "peak_over_file_x": round(total_peak / file_bytes, 2) if file_bytes else None,
        "bytes_per_message": round(file_bytes / len(output), 1) if output else None,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--messages", type=int, default=50_000, help="total messages in the export")
    cli.add_argument("--chats", type=int, default=1, help="number of chats (multi-chat export)")
    cli.add_argument("--payload-chars", type=int, default=120, help="filler chars per message text")
    args = cli.parse_args()
    if args.messages < 1 or args.chats < 1 or args.payload_chars < 0:
        cli.error("--messages/--chats must be >= 1 and --payload-chars >= 0")

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic_telegram_export.json"
        generate_export(path, args.messages, args.chats, args.payload_chars)
        result = measure(path, "synthetic-room")
        result.update(
            {
                "requested_messages": args.messages,
                "chats": args.chats,
                "payload_chars": args.payload_chars,
                "python_version": sys.version.split()[0],
                "note": (
                    "tracemalloc counts Python allocations only (the json.load "
                    "object tree + normalized output); it excludes native "
                    "interpreter overhead and the file buffer."
                ),
            }
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
