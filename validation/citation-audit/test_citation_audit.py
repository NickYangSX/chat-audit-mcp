from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from citation_audit import audit_payload, main, normalize_timestamp  # noqa: E402

FIXTURE = json.loads((HERE / "fixtures" / "cases.json").read_text(encoding="utf-8"))


def make_message(message_id: str, timestamp: str, speaker: str) -> dict:
    return {
        "message_id": message_id,
        "chat_id": "local:chat-01",
        "timestamp": timestamp,
        "sender": {"id": None, "display_name": speaker},
        "text": "合成 fixture 正文",
    }


def make_page(
    query_id: str,
    *,
    complete_scope: bool,
    messages: list[dict],
    has_more: bool = False,
    next_page_token: str | None = None,
    end_time: str = "2026-11-27T10:00:00Z",
    request_continuation_token: str | None = None,
) -> dict:
    page = {
        "query_id": query_id,
        "receipt_id": f"r_{query_id}",
        "boundary": {
            "platform": "qq",
            "workspace_id": "local:synthetic",
            "source_mode": "local_file",
            "source_id": "synthetic-source",
            "chat_id": "local:chat-01",
            "start_time": "2026-11-27T09:00:00Z",
            "end_time": end_time,
            "time_semantics": "[start_time, end_time)",
            "max_messages": 500,
        },
        "messages": messages,
        "integrity": {
            "fetch_status": "complete" if complete_scope else "partial",
            "is_truncated": has_more,
            "complete_for_requested_scope": complete_scope,
            "completeness_category": (
                "scope_coverage_proven" if complete_scope else "record_errors"
            ),
            "completeness_basis": (
                "parsed_from_file_end" if complete_scope else "file_time_coverage_partial"
            ),
            "source_history_completeness": "unknown_export_coverage",
            "source_scan": {
                "records_scanned": 8,
                "records_skipped": 0,
                "parse_errors": 0,
                "in_scope_parse_errors": 0,
                "out_of_scope_parse_errors": 0,
                "scope_unknown_parse_errors": 0,
            },
            "has_more": has_more,
            "can_continue": has_more,
            "stop_reason": None,
            "next_page_token": next_page_token,
        },
        "failure_reasons": [],
    }
    if request_continuation_token is not None:
        page["request_continuation_token"] = request_continuation_token
    return page


def make_payload(case: dict) -> dict:
    messages = [
        make_message("msg-104", "2026-11-27T09:12:00Z", "张敏"),
        make_message("msg-108", "2026-11-27T09:18:00Z", "王磊"),
    ]
    mode = case["mode"]
    if mode == "partial":
        pages = [
            make_page(
                "q_fixture_mixed",
                complete_scope=False,
                messages=messages,
            )
        ]
    elif mode == "complete":
        pages = [
            make_page(
                "q_fixture_pass",
                complete_scope=True,
                messages=messages[:1],
            )
        ]
    elif mode == "unread":
        pages = [
            make_page(
                "q_fixture_unread",
                complete_scope=False,
                messages=[],
                has_more=True,
                next_page_token="cursor-page-2",
            )
        ]
    elif mode == "conflict":
        pages = [
            make_page(
                "q_fixture_conflict",
                complete_scope=False,
                messages=messages[:1],
                has_more=True,
                next_page_token="cursor-page-2",
            ),
            make_page(
                "q_fixture_conflict",
                complete_scope=True,
                messages=[],
                end_time="2026-11-27T10:30:00Z",
                request_continuation_token="cursor-page-2",
            ),
        ]
    elif mode == "complete_empty":
        pages = [
            make_page(
                "q_fixture_zero",
                complete_scope=True,
                messages=[],
            )
        ]
    else:
        raise AssertionError(f"unknown fixture mode: {mode}")
    return {"answer": case["answer"], "pages": pages}


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["id"])
def test_fixed_cases(case: dict) -> None:
    report = audit_payload(make_payload(case))
    assert report["status"] == case["expected_status"]
    assert report["claims_parsed"] == case["expected_claims_parsed"]
    assert {finding["code"] for finding in report["findings"]} == set(
        case["expected_codes"]
    )
    assert report["query_input_digest"] is not None


def test_tool_response_shaped_multi_page_fixture() -> None:
    fixture_path = HERE / "fixtures" / "tool-shaped-multipage-input.json"
    tool_input = json.loads(fixture_path.read_text(encoding="utf-8"))
    report = audit_payload(tool_input)
    assert report["status"] == "pass"
    assert report["query_id"] == "q_toolshape_7f31a6c2"
    assert report["receipt_id"] == "r_q_toolshape_7f31a6c2"
    assert report["claims_parsed"] == 2
    assert report["scope_status"]["complete_for_requested_scope"] is True
    assert report["findings"] == []


def test_unread_page_does_not_emit_unresolved_reference() -> None:
    case = next(
        case for case in FIXTURE["cases"] if case["id"] == "unread_page_suppresses_unresolved"
    )
    report = audit_payload(make_payload(case))
    assert not any(
        finding["code"] == "UNRESOLVED_REF" for finding in report["findings"]
    )


def test_chinese_multi_reference_and_timezone_normalization() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "mixed_findings")
    report = audit_payload(make_payload(case))
    assert not any(
        finding.get("line") == 2 and finding["code"] == "FIELD_MISMATCH"
        for finding in report["findings"]
    )
    assert normalize_timestamp("2026-11-27T17:12:00+08:00") == "2026-11-27T09:12:00Z"


def test_out_of_scope_parse_errors_do_not_make_scope_partial() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    integrity = payload["pages"][0]["integrity"]
    integrity["source_scan"]["parse_errors"] = 4
    integrity["source_scan"]["out_of_scope_parse_errors"] = 4
    payload["answer"] = (
        "- [FACT] All returned messages in this requested scope are shown. "
        "Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    )
    report = audit_payload(payload)
    assert report["scope_status"]["relevant_parse_errors"] == 0
    assert report["status"] == "pass"
    assert not any(
        finding["code"] == "OVERCLAIM_UNDER_PARTIAL" for finding in report["findings"]
    )


def test_complete_multi_page_chain_is_auditable() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    first = payload["pages"][0]
    first["integrity"].update(
        {
            "fetch_status": "partial",
            "complete_for_requested_scope": False,
            "has_more": True,
            "can_continue": True,
            "next_page_token": "cursor-page-2",
        }
    )
    second = json.loads(json.dumps(first, ensure_ascii=False))
    second["request_continuation_token"] = "cursor-page-2"
    second["boundary"]["start_time"] = "2026-11-27T17:00:00+08:00"
    second["messages"] = [make_message("msg-108", "2026-11-27T09:18:00Z", "王磊")]
    second["integrity"].update(
        {
            "fetch_status": "complete",
            "complete_for_requested_scope": True,
            "has_more": False,
            "can_continue": False,
            "next_page_token": None,
        }
    )
    payload["pages"].append(second)
    payload["answer"] = (
        "- [FACT] 王磊回复了。 Evidence: msg-108; 2026-11-27T09:18:00Z; 王磊."
    )
    report = audit_payload(payload)
    assert report["status"] == "pass"
    assert report["claims_parsed"] == 1


def test_platform_history_absolute_is_hint_even_for_complete_query() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    payload["answer"] = (
        "- [FACT] Nobody ever said this in all history. "
        "Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    )
    report = audit_payload(payload)
    assert report["status"] == "pass"
    assert any(
        finding["code"] == "OVERCLAIM_UNDER_PARTIAL"
        and finding["reason"] == "platform_history_unknown"
        for finding in report["findings"]
    )


def test_unlabelled_body_line_is_not_silently_skipped() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    payload["answer"] += "\nExtra unsupported summary text."
    report = audit_payload(payload)
    assert report["status"] == "not_auditable"
    assert any(
        finding["code"] == "SYNTAX_ERROR"
        and finding["reason"] == "unlabelled_output_line"
        for finding in report["findings"]
    )


def test_failed_fetch_suppresses_unresolved_reference() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    page = payload["pages"][0]
    page["messages"] = []
    page["integrity"].update(
        {
            "fetch_status": "failed",
            "complete_for_requested_scope": False,
            "completeness_category": "request_failed",
            "completeness_basis": "request_failed",
        }
    )
    payload["answer"] = (
        "- [FACT] 这条消息没有返回。 Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    )
    report = audit_payload(payload)
    assert report["status"] == "incomplete_input"
    assert any(f["code"] == "INCOMPLETE_INPUT" for f in report["findings"])
    assert not any(f["code"] == "UNRESOLVED_REF" for f in report["findings"])


def test_cli_stdout_and_explicit_output_file(tmp_path, capsys) -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    input_path = tmp_path / "input.json"
    input_path.write_text(
        json.dumps(make_payload(case), ensure_ascii=False),
        encoding="utf-8",
    )
    assert main([str(input_path)]) == 0
    stdout_report = json.loads(capsys.readouterr().out)
    assert stdout_report["status"] == "pass"

    report_path = tmp_path / "report.json"
    assert main([str(input_path), "--output", str(report_path)]) == 0
    file_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert file_report["status"] == "pass"
    assert "合成 fixture 正文" not in report_path.read_text(encoding="utf-8")


def test_digest_is_deterministic_and_receipt_digest_is_copied_only_when_given() -> None:
    case = next(case for case in FIXTURE["cases"] if case["id"] == "clean_pass")
    payload = make_payload(case)
    first = audit_payload(payload)
    second = audit_payload(payload)
    with_receipt = audit_payload(payload, receipt_digest="erc-sha256:fixture")
    assert first["query_input_digest"] == second["query_input_digest"]
    assert first["receipt_digest"] is None
    assert with_receipt["receipt_digest"] == "erc-sha256:fixture"
    assert first["query_input_digest"] == with_receipt["query_input_digest"]
    assert "合成 fixture 正文" not in json.dumps(first, ensure_ascii=False)
    assert "交付时间定为周五" not in json.dumps(first, ensure_ascii=False)
