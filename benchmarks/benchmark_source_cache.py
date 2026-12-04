"""Measure source-parse cache reuse using generated, non-sensitive messages."""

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
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp import server  # noqa: E402
from chat_audit_mcp.parsers.qq_json import QQJSONParser  # noqa: E402


class CountingQQJSONParser(QQJSONParser):
    parser_id = "qq_json_cache_benchmark"
    parser_version = "1"
    parse_calls = 0

    def parse(self, file_path: Path) -> list[dict[str, Any]]:
        type(self).parse_calls += 1
        return super().parse(file_path)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rows", type=int, default=20_000)
    args = cli.parse_args()
    if args.rows < 18_001:
        cli.error("--rows must be at least 18001 to cover both benchmark windows")

    original = {
        name: getattr(server, name)
        for name in (
            "SOURCE_PATH", "SOURCE_COVERAGE_RANGE", "SOURCE_ID", "CHAT_ID",
            "PLATFORM", "PARSER_CLASS", "PARSER_ID", "PARSER_VERSION",
            "SOURCE_TIMEZONE",
        )
    }
    origin = datetime(2026, 11, 27, 8, tzinfo=timezone.utc)

    with tempfile.TemporaryDirectory() as directory:
        source_path = Path(directory) / "synthetic.json"
        rows = [
            {
                "timestamp": int((origin + timedelta(seconds=index)).timestamp()),
                "sender": "synthetic",
                "msg_id": f"synthetic-{index}",
                "text": f"synthetic message {index}",
            }
            for index in range(args.rows)
        ]
        source_path.write_text(
            json.dumps({"messages": rows}, ensure_ascii=False), encoding="utf-8"
        )
        coverage_end = origin + timedelta(seconds=args.rows + 1)

        try:
            with server._CACHE_LOCK:
                if server._CACHE_TIMER is not None:
                    server._CACHE_TIMER.cancel()
                server._CACHE_TIMER = None
                server._PARSED_SOURCE_CACHE = None

            server.SOURCE_PATH = source_path
            server.SOURCE_COVERAGE_RANGE = {
                "start_time": origin.isoformat().replace("+00:00", "Z"),
                "end_time": coverage_end.isoformat().replace("+00:00", "Z"),
            }
            server.SOURCE_ID = "synthetic-benchmark"
            server.CHAT_ID = "synthetic-chat"
            server.PLATFORM = "qq"
            server.PARSER_CLASS = CountingQQJSONParser
            server.PARSER_ID = CountingQQJSONParser.parser_id
            server.PARSER_VERSION = CountingQQJSONParser.parser_version
            server.SOURCE_TIMEZONE = "UTC"
            CountingQQJSONParser.parse_calls = 0

            tracemalloc.start()
            first_started = time.perf_counter()
            first = server.get_messages_by_range(
                chat_id="synthetic-chat",
                start_time="2026-11-27T08:00:00Z",
                end_time="2026-11-27T09:00:00Z",
                page_size=10,
                max_messages=500,
            )
            first_seconds = time.perf_counter() - first_started
            retained_bytes, peak_bytes = tracemalloc.get_traced_memory()

            second_started = time.perf_counter()
            second = server.get_messages_by_range(
                chat_id="synthetic-chat",
                start_time="2026-11-27T12:00:00Z",
                end_time="2026-11-27T13:00:00Z",
                page_size=10,
                max_messages=500,
            )
            second_seconds = time.perf_counter() - second_started
            retained_after_second, _ = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            print(json.dumps({
                "synthetic_rows": args.rows,
                "source_file_bytes": source_path.stat().st_size,
                "first_query_seconds": round(first_seconds, 4),
                "different_window_seconds": round(second_seconds, 4),
                "parser_calls": CountingQQJSONParser.parse_calls,
                "first_cache_hit": first["integrity"]["source_scan"]["parsed_cache_hit"],
                "second_cache_hit": second["integrity"]["source_scan"]["parsed_cache_hit"],
                "retained_python_bytes_after_first": retained_bytes,
                "peak_python_bytes_during_first": peak_bytes,
                "retained_python_bytes_after_second": retained_after_second,
            }, ensure_ascii=False, indent=2))
        finally:
            if tracemalloc.is_tracing():
                tracemalloc.stop()
            for name, value in original.items():
                setattr(server, name, value)
            with server._CACHE_LOCK:
                if server._CACHE_TIMER is not None:
                    server._CACHE_TIMER.cancel()
                server._CACHE_TIMER = None
                server._PARSED_SOURCE_CACHE = None


if __name__ == "__main__":
    main()
