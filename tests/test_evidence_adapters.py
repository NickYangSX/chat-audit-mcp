"""Stage 3.4: the three reference adapters run the public conformance suite.

Every adapter here imports only the public ``evidence_mcp`` API. The suite is
the same one a third party would use; no private core module is touched.
Synthetic fixtures only -- no real chat exports are committed.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp.evidence_adapters import (  # noqa: E402
    ChatExportAdapter,
    ChatQueryFacts,
    ChatScanFacts,
    EmailCsvAdapter,
    EventJsonlAdapter,
)
from evidence_mcp import CompletenessCategory, EvidenceRequest  # noqa: E402
from evidence_mcp import conformance as cf  # noqa: E402

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
END = datetime(2026, 2, 1, tzinfo=timezone.utc)
DECLARED = ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


def request(**overrides: object) -> EvidenceRequest:
    values = {"start": START, "end": END}
    values.update(overrides)
    return EvidenceRequest(**values)  # type: ignore[arg-type]


def chat_adapter(**scan_overrides: object) -> ChatExportAdapter:
    scan_values = {
        "snapshot_id": "snap-chat-1",
        "eof_reached": True,
        "parse_error_timestamps": (),
        "parse_error_chat_ids": (),
        "declared_coverage": DECLARED,
        "first_observed_at": DECLARED[0],
        "last_observed_at": DECLARED[1],
    }
    scan_values.update(scan_overrides)
    query = ChatQueryFacts(
        matched_count=5,
        chat_id="c1",
        offset=0,
        page_size=10,
        max_messages=100,
        first_in_page=0,
        last_in_page=4,
    )
    return ChatExportAdapter(ChatScanFacts(**scan_values), query)  # type: ignore[arg-type]


def jsonl_adapter(tmp_path: Path, *, lines: list[str] | None = None) -> EventJsonlAdapter:
    payload = lines if lines is not None else [
        json.dumps({"timestamp": "2026-01-05T00:00:00Z", "event": "a"}),
        json.dumps({"timestamp": "2026-01-20T00:00:00Z", "event": "b"}),
        "not json",
    ]
    path = tmp_path / "events.jsonl"
    path.write_text("\n".join(payload), encoding="utf-8")
    return EventJsonlAdapter(path, declared_coverage=DECLARED)


def email_adapter(tmp_path: Path, *, rows: list[str] | None = None) -> EmailCsvAdapter:
    # Bounds span the full request [start, end) so coverage can be proven:
    # first <= start and last >= end. Half-open: the end-row is out of scope
    # for matching but still a valid observed upper bound.
    payload = rows if rows is not None else [
        "date,sender,subject",
        "2026-01-01T00:00:00Z,a@example.com,one",
        "2026-02-01T00:00:00Z,b@example.com,two",
    ]
    path = tmp_path / "mail.csv"
    path.write_text("\n".join(payload), encoding="utf-8")
    return EmailCsvAdapter(path, declared_coverage=DECLARED)


class TestAllAdaptersPassConformance:
    """Same public suite, three independent source implementations."""

    @pytest.mark.parametrize("kind", ["chat", "jsonl", "email"])
    def test_adapter_contract(self, kind, tmp_path):
        adapter = {
            "chat": lambda: chat_adapter(),
            "jsonl": lambda: jsonl_adapter(tmp_path),
            "email": lambda: email_adapter(tmp_path),
        }[kind]()
        report = cf.check_adapter_contract(adapter, request())
        assert report.ok, f"{kind}: {report.summary()}"

    @pytest.mark.parametrize("kind", ["chat", "jsonl", "email"])
    def test_standard_suite_with_adapter(self, kind, tmp_path):
        adapter = {
            "chat": lambda: chat_adapter(),
            "jsonl": lambda: jsonl_adapter(tmp_path),
            "email": lambda: email_adapter(tmp_path),
        }[kind]()
        report = cf.run_standard_suite(adapter, request())
        assert report.ok, f"{kind}: {report.summary()}"
        assert cf.TRACK_ADAPTER in {item.track for item in report.results}


class TestSourceSpecificEvidence:
    """Each adapter genuinely parses its own format; gates are not faked."""

    def test_chat_eof_false_downgrades(self):
        adapter = chat_adapter(eof_reached=False)
        assert adapter.collect_evidence(request()).assess().completeness_category is (
            CompletenessCategory.SOURCE_SCAN_INCOMPLETE
        )

    def test_chat_in_scope_parse_error_blocks(self):
        adapter = chat_adapter(parse_error_timestamps=("2026-01-10T00:00:00Z",))
        assert adapter.collect_evidence(request()).assess().completeness_category is (
            CompletenessCategory.RECORD_ERRORS
        )

    def test_chat_cap_reached(self):
        scan = ChatScanFacts(
            snapshot_id="s", eof_reached=True, parse_error_timestamps=(),
            parse_error_chat_ids=(), declared_coverage=DECLARED,
            first_observed_at=DECLARED[0], last_observed_at=DECLARED[1],
        )
        # matched 200, page shows 100, cap 100 -> confirmed omission
        query = ChatQueryFacts(
            matched_count=200, chat_id="c1", offset=0, page_size=100,
            max_messages=100, first_in_page=0, last_in_page=99,
        )
        bundle = ChatExportAdapter(scan, query).collect_evidence(request())
        assert bundle.cap_has_more is True
        assert bundle.assess().completeness_category is (
            CompletenessCategory.RESULT_LIMIT_REACHED
        )

    def test_jsonl_malformed_line_counted(self, tmp_path):
        adapter = jsonl_adapter(tmp_path)
        bundle = adapter.collect_evidence(request())
        assert bundle.record_errors == 1  # the "not json" line
        assert bundle.source_exhausted is True

    def test_jsonl_out_of_scope_error_ignored(self, tmp_path):
        path = tmp_path / "e.jsonl"
        path.write_text(
            "\n".join([
                json.dumps({"timestamp": "2026-01-05T00:00:00Z"}),
                json.dumps({"timestamp": "2026-01-20T00:00:00Z"}),
                json.dumps({"timestamp": "2027-01-01T00:00:00Z", "bad": True}),
            ]),
            encoding="utf-8",
        )
        # third line is well-formed but out of scope -> not an error; provide a
        # malformed out-of-scope line instead to test scope classification
        path.write_text(
            "\n".join([
                json.dumps({"timestamp": "2026-01-05T00:00:00Z"}),
                json.dumps({"timestamp": "2026-01-20T00:00:00Z"}),
                "BROKEN {",
            ]),
            encoding="utf-8",
        )
        bundle = EventJsonlAdapter(path, declared_coverage=DECLARED).collect_evidence(request())
        # malformed line has no timestamp -> scope-unknown -> still blocks
        assert bundle.record_errors == 1

    def test_email_missing_date_column_is_unknown(self, tmp_path):
        path = tmp_path / "m.csv"
        path.write_text("sender,subject\na@example.com,one\n", encoding="utf-8")
        bundle = EmailCsvAdapter(path, declared_coverage=DECLARED).collect_evidence(request())
        assert bundle.record_errors == 1  # row has no scorable timestamp
        assert bundle.scope_coverage_proven is False

    def test_email_valid_rows_cover_scope(self, tmp_path):
        bundle = email_adapter(tmp_path).collect_evidence(request())
        assert bundle.record_errors == 0
        assert bundle.scope_coverage_proven is True
        assert bundle.assess().complete_for_requested_scope is True

    def test_same_bytes_rebuild_same_bundle(self, tmp_path):
        """Determinism: same source bytes -> same bundle -> same verdict."""
        adapter = jsonl_adapter(tmp_path)
        req = request()
        b1, b2 = adapter.collect_evidence(req), adapter.collect_evidence(req)
        assert b1 == b2
        assert b1.assess() == b2.assess()
        assert b1.to_dict() == b2.to_dict()
