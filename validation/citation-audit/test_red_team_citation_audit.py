from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from citation_audit import audit_payload  # noqa: E402


def message(message_id: str = "msg-104") -> dict:
    return {
        "message_id": message_id,
        "chat_id": "local:chat-red-team",
        "timestamp": "2026-11-27T09:12:00Z",
        "sender": {"id": None, "display_name": "张敏"},
        "message_type": "text",
        "text": "仅用于 C-lite 对抗测试的合成正文。",
        "thread": {
            "thread_id": None,
            "root_message_id": None,
            "parent_message_id": None,
        },
        "state": {"is_edited": None, "is_deleted": None},
        "attachments": [],
        "source": {
            "source_id": "synthetic-red-team",
            "record_index": 1,
            "id_kind": "derived",
            "parser_id": "qq_json",
            "parser_version": "1",
        },
    }


def page(
    query_id: str = "q_red_team",
    *,
    messages: list[dict] | None = None,
    has_more: bool = False,
    next_page_token: str | None = None,
    fetch_status: str = "complete",
    complete_for_scope: bool = True,
    request_continuation_token: str | None = None,
    end_time: str = "2026-11-27T10:00:00Z",
) -> dict:
    result = {
        "query_id": query_id,
        "receipt_id": f"r_{query_id}",
        "boundary": {
            "platform": "qq",
            "workspace_id": "local:synthetic-red-team",
            "source_mode": "local_file",
            "source_id": "synthetic-red-team",
            "chat_id": "local:chat-red-team",
            "start_time": "2026-11-27T09:00:00Z",
            "end_time": end_time,
            "time_semantics": "[start_time, end_time)",
            "max_messages": 20,
        },
        "messages": messages if messages is not None else [message()],
        "integrity": {
            "fetch_status": fetch_status,
            "is_truncated": has_more,
            "complete_for_requested_scope": complete_for_scope,
            "completeness_category": (
                "scope_coverage_proven" if complete_for_scope else "result_page_not_exhausted"
            ),
            "completeness_basis": (
                "parsed_from_file_end" if complete_for_scope else "result_page_not_exhausted"
            ),
            "source_history_completeness": "unknown_export_coverage",
            "source_scan": {
                "records_scanned": 1,
                "records_skipped": 0,
                "parse_errors": 0,
                "parse_error_details_truncated": False,
                "in_scope_parse_errors": 0,
                "out_of_scope_parse_errors": 0,
                "scope_unknown_parse_errors": 0,
                "warnings": [],
                "warning_details": [],
                "eof_reached": True,
                "observed_message_time_range": {
                    "first": "2026-11-27T09:12:00Z",
                    "last": "2026-11-27T09:12:00Z",
                },
                "declared_coverage_range": {
                    "start_time": "2026-11-27T08:00:00Z",
                    "end_time": "2026-11-27T11:00:00Z",
                },
                "observed_bounds_cover_request": True,
                "declared_range_covers_request": True,
                "time_coverage_proven": True,
                "parser_id": "qq_json",
                "parser_version": "1",
                "parsed_cache_hit": False,
                "cache_mode": "parsed_source_snapshot",
                "records_scanned_this_call": 1,
                "indexed_records_read_this_call": 0,
                "file_hash_passes_this_call": 1,
            },
            "pages_fetched": None,
            "source_passes": 1,
            "returned_count": len(messages if messages is not None else [message()]),
            "has_more": has_more,
            "can_continue": has_more,
            "stop_reason": None,
            "next_page_token": next_page_token,
            "warnings": [],
        },
        "failure_reasons": [],
        "audit": {
            "started_at": "2026-11-27T10:00:00Z",
            "finished_at": "2026-11-27T10:00:01Z",
            "processing_mode": "local_read_only",
            "plugin_network_requests": 0,
            "source_file_copied": False,
            "source_file_path_logged": False,
            "temporary_files_created": False,
            "message_bodies_persisted": False,
            "transient_message_cache_in_memory": True,
            "receipt_retention_days": 0,
        },
    }
    if request_continuation_token is not None:
        result["request_continuation_token"] = request_continuation_token
    return result


def payload(answer: str, pages: list[dict] | None = None) -> dict:
    return {"answer": answer, "pages": pages if pages is not None else [page()]}


def test_valid_id_with_forged_timestamp_is_a_field_mismatch() -> None:
    report = audit_payload(
        payload("- [FACT] 张敏发过消息。 Evidence: msg-104; 2026-11-27T09:13:00Z; 张敏.")
    )
    assert report["status"] == "findings"
    assert any(
        finding["code"] == "FIELD_MISMATCH"
        and finding["field"] == "timestamp"
        and finding["message_id"] == "msg-104"
        for finding in report["findings"]
    )
    assert not any(finding["code"] == "UNRESOLVED_REF" for finding in report["findings"])


def test_fact_embedded_in_prose_is_not_silently_accepted() -> None:
    answer = (
        "摘要正文先写了一句说明，再嵌入标签 [FACT] 张敏发过消息。 "
        "Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    )
    report = audit_payload(payload(answer))
    assert report["status"] == "not_auditable"
    assert any(
        finding["code"] == "SYNTAX_ERROR"
        and finding["reason"] == "claim_line_outside_supported_grammar"
        for finding in report["findings"]
    )


def test_bad_triple_in_a_multi_reference_line_fails_closed() -> None:
    answer = (
        "- [INFERENCE] 两条消息支持这个推断。 Evidence: "
        "msg-104; 2026-11-27T09:12:00Z; 张敏, "
        "msg-205; not-a-timestamp; 李四."
    )
    report = audit_payload(payload(answer))
    assert report["status"] == "not_auditable"
    assert report["claims_parsed"] == 0
    assert any(finding["code"] == "SYNTAX_ERROR" for finding in report["findings"])
    assert not any(finding["code"] == "FIELD_MISMATCH" for finding in report["findings"])


@pytest.mark.parametrize(
    "bad_tail",
    [", ; not-a-timestamp; 李四.", ", ；not-a-timestamp; 李四."],
)
def test_multi_reference_with_empty_id_fails_closed(bad_tail: str) -> None:
    answer = (
        "- [FACT] 张敏发过消息。 Evidence: "
        "msg-104; 2026-11-27T09:12:00Z; 张敏" + bad_tail
    )
    report = audit_payload(payload(answer))
    assert report["status"] == "not_auditable"
    assert report["claims_parsed"] == 0
    assert any(
        finding["code"] == "SYNTAX_ERROR"
        and finding["reason"] == "message_id_invalid"
        for finding in report["findings"]
    )
    assert not any(
        finding["code"] == "FIELD_MISMATCH" for finding in report["findings"]
    )


def test_semicolons_in_reason_prefix_do_not_enter_the_citation_parser() -> None:
    answer = (
        "- **[INFERENCE]** 可能先做试点。依据：先讨论了时间; "
        "随后说明了范围; 这段都是理由；证据：msg-104；"
        "2026-11-27T09:12:00Z；张敏。"
    )
    report = audit_payload(payload(answer))
    assert report["status"] == "pass"
    assert report["claims_parsed"] == 1
    assert report["findings"] == []


@pytest.mark.parametrize("fetch_status", ["failed", "denied"])
def test_failed_or_denied_final_page_suppresses_unresolved(fetch_status: str) -> None:
    first_page = page(
        messages=[message("msg-first")],
        has_more=True,
        next_page_token="red-team-terminal-cursor",
        fetch_status="partial",
        complete_for_scope=False,
    )
    terminal_page = page(
        messages=[],
        fetch_status=fetch_status,
        complete_for_scope=False,
        request_continuation_token="red-team-terminal-cursor",
    )
    answer = "- [FACT] 查询没有返回消息。 Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    report = audit_payload(payload(answer, [first_page, terminal_page]))
    assert report["status"] == "incomplete_input"
    assert any(finding["code"] == "INCOMPLETE_INPUT" for finding in report["findings"])
    assert not any(finding["code"] == "UNRESOLVED_REF" for finding in report["findings"])


def test_page_level_failure_reasons_stay_report_level() -> None:
    terminal = page()
    terminal["failure_reasons"] = [
        {"code": "SOURCE_SCAN_WARNING", "stage": "parse", "message": "synthetic"}
    ]
    answer = "- [FACT] 张敏发过消息。 Evidence: msg-104; 2026-11-27T09:12:00Z; 张敏."
    report = audit_payload(payload(answer, [terminal]))
    assert report["status"] == "pass"
    assert report["scope_status"]["failure_reasons"] == terminal["failure_reasons"]
    assert report["findings"] == []


def test_reversed_pages_fail_closed() -> None:
    first = page(
        messages=[message("msg-first")],
        has_more=True,
        next_page_token="red-team-cursor-2",
        fetch_status="partial",
        complete_for_scope=False,
    )
    second_message = message("msg-second")
    second_message["timestamp"] = "2026-11-27T09:18:00Z"
    second_message["sender"]["display_name"] = "王磊"
    second = page(
        messages=[second_message],
        request_continuation_token="red-team-cursor-2",
    )
    answer = "- [FACT] 张敏发过消息。 Evidence: msg-first; 2026-11-27T09:12:00Z; 张敏."
    report = audit_payload(payload(answer, [second, first]))
    assert report["status"] == "incomplete_input"
    assert any(finding["code"] == "INCOMPLETE_INPUT" for finding in report["findings"])
    assert not any(finding["code"] == "UNRESOLVED_REF" for finding in report["findings"])
