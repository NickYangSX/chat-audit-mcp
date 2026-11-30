"""Benchmark JSONL streaming/indexing with generated, non-sensitive records."""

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


def clear_source_cache() -> None:
    with server._CACHE_LOCK:
        if server._CACHE_TIMER is not None:
            server._CACHE_TIMER.cancel()
        server._CACHE_TIMER = None
        server._PARSED_SOURCE_CACHE = None


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rows", type=int, default=100_000)
    args = cli.parse_args()
    if args.rows < 3:
        cli.error("--rows must be at least 3")

    original = {
        name: getattr(server, name)
        for name in (
            "SOURCE_PATH", "SOURCE_COVERAGE_RANGE", "SOURCE_ID", "CHAT_ID",
            "PLATFORM", "PARSER_CLASS", "PARSER_ID", "PARSER_VERSION",
            "SOURCE_TIMEZONE",
        )
    }
    origin = datetime(2026, 11, 27, 8, tzinfo=timezone.utc)
    coverage_end = origin + timedelta(seconds=args.rows)
    query_start = origin + timedelta(seconds=1)
    query_end = origin + timedelta(seconds=args.rows - 1)
    timestamp = lambda value: value.isoformat().replace("+00:00", "Z")

    with tempfile.TemporaryDirectory() as directory:
        source_path = Path(directory) / "synthetic.jsonl"
        with source_path.open("w", encoding="utf-8", newline="\n") as stream:
            for index in range(args.rows):
                row = {
                    "timestamp": timestamp(origin + timedelta(seconds=index)),
                    "sender": "synthetic-sender",
                    "msg_id": f"synthetic-{index}",
                    "text": f"synthetic message body {index}",
                }
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")

        try:
            clear_source_cache()
            server.SOURCE_PATH = source_path
            server.SOURCE_COVERAGE_RANGE = {
                "start_time": timestamp(origin),
                "end_time": timestamp(coverage_end),
            }
            server.SOURCE_ID = "synthetic-jsonl-benchmark"
            server.CHAT_ID = "synthetic-chat"
            server.PLATFORM = "synthetic"
            server.PARSER_CLASS = QQJSONParser
            server.PARSER_ID = QQJSONParser.parser_id
            server.PARSER_VERSION = QQJSONParser.parser_version
            server.SOURCE_TIMEZONE = "UTC"

            tracemalloc.start()
            build_started = time.perf_counter()
            first = server.get_messages_by_range(
                chat_id="synthetic-chat",
                start_time=timestamp(query_start),
                end_time=timestamp(query_end),
                page_size=25,
                max_messages=1_000,
            )
            build_seconds = time.perf_counter() - build_started

            cache_hit_started = time.perf_counter()
            second = server.get_messages_by_range(
                chat_id="synthetic-chat",
                start_time=timestamp(origin + timedelta(seconds=10)),
                end_time=timestamp(origin + timedelta(seconds=70)),
                page_size=25,
                max_messages=1_000,
            )
            cache_hit_seconds = time.perf_counter() - cache_hit_started
            _, python_peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            entry = server._PARSED_SOURCE_CACHE
            if entry is None or entry.indexed_db is None:
                raise RuntimeError("the JSONL offset index was not created")
            db = entry.indexed_db
            page_count = db.execute("PRAGMA page_count").fetchone()[0]
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            db_columns = {
                item[1]
                for item in db.execute("PRAGMA table_info(source_records)").fetchall()
            }

            result: dict[str, Any] = {
                "synthetic_rows": args.rows,
                "source_file_bytes": source_path.stat().st_size,
                "index_build_and_first_query_seconds": round(build_seconds, 4),
                "cached_query_seconds_including_sha256_seconds": round(cache_hit_seconds, 4),
                "python_peak_traced_bytes": python_peak_bytes,
                "sqlite_index_page_count": page_count,
                "sqlite_index_page_size": page_size,
                "sqlite_index_bytes": page_count * page_size,
                "index_contains_message_body_column": "text" in db_columns,
                "first_query_cache_mode": first["integrity"]["source_scan"]["cache_mode"],
                "index_build_records_scanned_this_call": first["integrity"]["source_scan"]["records_scanned_this_call"],
                "first_query_indexed_records_read": first["integrity"]["source_scan"]["indexed_records_read_this_call"],
                "cached_query_cache_hit": second["integrity"]["source_scan"]["parsed_cache_hit"],
                "cached_query_records_scanned_this_call": second["integrity"]["source_scan"]["records_scanned_this_call"],
                "cached_query_indexed_records_read": second["integrity"]["source_scan"]["indexed_records_read_this_call"],
                "hash_passes_per_query": first["integrity"]["source_scan"]["file_hash_passes_this_call"],
                "benchmark_note": (
                    "The index-build scan count is a full-file scan, not the "
                    "number of messages returned in the requested page."
                ),
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            if tracemalloc.is_tracing():
                tracemalloc.stop()
            clear_source_cache()
            for name, value in original.items():
                setattr(server, name, value)


if __name__ == "__main__":
    main()
