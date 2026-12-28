"""Local citation and scope-status audit for captured MCP query outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "citation-audit/0.1-spec"

_TIMESTAMP_RE = re.compile(
    r"^(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
    r"T(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})"
    r"(?:\.(?P<fraction>\d+))?"
    r"(?P<offset>Z|[+-]\d{2}:\d{2})$"
)
_CLAIM_RE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*)?\[(FACT|INFERENCE)\](?:\*\*)?\s*(.*?)\s*$"
)
_CLAIM_MARKER_RE = re.compile(r"\[(?:FACT|INFERENCE)\]")
_LEAD_IN_RE = re.compile(r"(?:Evidence|证据)\s*[:：]")
_NEXT_TRIPLE_RE = re.compile(
    r"[,，](?=\s*(?:[;；]|\x60[^\x60]+\x60\s*[;；]|[^;；,，\s]+\s*[;；]))"
)
_SCOPE_ABSOLUTES = (
    re.compile(r"所有"),
    re.compile(r"全部"),
    re.compile(r"没有"),
    re.compile(r"无人"),
    re.compile(r"\ball\b", re.IGNORECASE),
    re.compile(r"\bevery\b", re.IGNORECASE),
    re.compile(r"\bnone\b", re.IGNORECASE),
    re.compile(r"\bno\b.{0,80}\bat all\b", re.IGNORECASE),
)
_HISTORY_ABSOLUTES = (
    re.compile(r"从未"),
    re.compile(r"整个平台历史"),
    re.compile(r"\bnever in the platform\b", re.IGNORECASE),
    re.compile(r"\ball history\b", re.IGNORECASE),
    re.compile(r"\bthroughout all history\b", re.IGNORECASE),
)
_BOUNDARY_KEYS = ("chat_id", "start_time", "end_time", "max_messages", "time_semantics")
_SCOPE_KEYS = (
    "complete_for_requested_scope",
    "completeness_basis",
    "fetch_status",
    "is_truncated",
    "has_more",
    "can_continue",
    "stop_reason",
    "source_history_completeness",
)
_RECEIPT_KEYS = {
    "overall",
    "obligations",
    "protocol_version",
    "normalization_version",
    "rules_version",
    "judge_version",
    "adapter_version",
    "input_digest",
    "execution_fingerprint",
    "receipt_digest",
    "snapshot_id",
    "input_snapshot_ref",
    "trace",
}


class AuditInputError(ValueError):
    """Raised for malformed JSON inputs that cannot be audited safely."""


def timestamp_key(value: Any) -> tuple[int, Decimal]:
    """Return an exact UTC instant from an RFC 3339 timestamp."""
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    match = _TIMESTAMP_RE.fullmatch(value.strip())
    if match is None:
        raise ValueError("timestamp must be RFC 3339 with an explicit timezone")

    parts = match.groupdict()
    year = int(parts["year"])
    month = int(parts["month"])
    day = int(parts["day"])
    hour = int(parts["hour"])
    minute = int(parts["minute"])
    second = int(parts["second"])
    if second > 59:
        raise ValueError("leap seconds are not supported")

    local = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    offset = parts["offset"]
    offset_seconds = 0
    if offset == "-00:00":
        raise ValueError("RFC 3339 -00:00 is an unknown offset")
    if offset != "Z":
        sign = 1 if offset[0] == "+" else -1
        offset_hour = int(offset[1:3])
        offset_minute = int(offset[4:6])
        if offset_hour > 23 or offset_minute > 59:
            raise ValueError("invalid RFC 3339 UTC offset")
        offset_seconds = sign * (offset_hour * 3600 + offset_minute * 60)

    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = local - epoch
    utc_seconds = delta.days * 86400 + delta.seconds - offset_seconds
    fraction_text = parts["fraction"] or ""
    fraction = Decimal("0." + fraction_text) if fraction_text else Decimal(0)
    return utc_seconds, fraction


def normalize_timestamp(value: Any) -> str:
    """Normalize an RFC 3339 timestamp to UTC without losing precision."""
    seconds, fraction = timestamp_key(value)
    try:
        base = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    except OverflowError as exc:
        raise ValueError("timestamp is outside the supported calendar range") from exc
    normalized = base.strftime("%Y-%m-%dT%H:%M:%S")
    fraction_text = format(fraction, "f").partition(".")[2].rstrip("0")
    if fraction_text:
        normalized += "." + fraction_text
    return normalized + "Z"


def _new_finding(
    code: str,
    severity: str,
    *,
    line: int | None = None,
    message_id: str | None = None,
    field: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    finding: dict[str, Any] = {"code": code, "severity": severity}
    if line is not None:
        finding["line"] = line
    if message_id is not None:
        finding["message_id"] = message_id
    if field is not None:
        finding["field"] = field
    if reason is not None:
        finding["reason"] = reason
    return finding


def _add_blocking(
    findings: list[dict[str, Any]], code: str, reason: str
) -> None:
    finding = _new_finding(code, "blocking", reason=reason)
    if finding not in findings:
        findings.append(finding)


def _normal_boundary(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("boundary must be an object")
    missing = [key for key in _BOUNDARY_KEYS if key not in raw]
    if missing:
        raise ValueError("boundary_missing_" + "_".join(missing))
    if not isinstance(raw["chat_id"], str) or not raw["chat_id"]:
        raise ValueError("boundary_invalid_chat_id")
    if not isinstance(raw["time_semantics"], str) or not raw["time_semantics"]:
        raise ValueError("boundary_invalid_time_semantics")
    if raw["max_messages"] is not None and (
        isinstance(raw["max_messages"], bool) or not isinstance(raw["max_messages"], int)
    ):
        raise ValueError("boundary_invalid_max_messages")
    boundary = dict(raw)
    boundary["start_time"] = normalize_timestamp(raw["start_time"])
    boundary["end_time"] = normalize_timestamp(raw["end_time"])
    if timestamp_key(boundary["end_time"]) <= timestamp_key(boundary["start_time"]):
        raise ValueError("boundary_end_not_after_start")
    return boundary


def _scope_status(integrity: Any, failure_reasons: Any) -> tuple[dict[str, Any], str | None]:
    if not isinstance(integrity, dict):
        return {}, "integrity_missing_or_invalid"
    source_scan = integrity.get("source_scan")
    if not isinstance(source_scan, dict):
        return {}, "source_scan_missing_or_invalid"

    parse_values: list[int] = []
    for key in ("in_scope_parse_errors", "scope_unknown_parse_errors"):
        value = source_scan.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            parse_values = []
            break
        parse_values.append(value)
    relevant_errors: int | None = sum(parse_values) if len(parse_values) == 2 else None

    status: dict[str, Any] = {key: integrity.get(key) for key in _SCOPE_KEYS}
    status["failure_reasons"] = failure_reasons
    status["relevant_parse_errors"] = relevant_errors

    if not isinstance(integrity.get("complete_for_requested_scope"), bool):
        return status, "scope_complete_flag_missing_or_invalid"
    if not isinstance(integrity.get("fetch_status"), str):
        return status, "scope_fetch_status_missing_or_invalid"
    if not isinstance(integrity.get("is_truncated"), bool):
        return status, "scope_truncation_flag_missing_or_invalid"
    if not isinstance(integrity.get("has_more"), bool):
        return status, "scope_has_more_missing_or_invalid"
    if not isinstance(integrity.get("can_continue"), bool):
        return status, "scope_can_continue_missing_or_invalid"
    if relevant_errors is None:
        return status, "scope_parse_error_counts_missing_or_invalid"
    if not isinstance(failure_reasons, list):
        return status, "scope_failure_reasons_missing_or_invalid"
    if not isinstance(integrity.get("source_history_completeness"), str):
        return status, "source_history_completeness_missing_or_invalid"
    return status, None


def _prepare_input(payload: Any) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    if not isinstance(payload, dict):
        _add_blocking(findings, "INPUT_METADATA_CONFLICT", "input_not_object")
        return {
            "findings": findings,
            "pages": [],
            "query_id": None,
            "receipt_id": None,
            "boundary": None,
            "messages": [],
            "message_map": {},
            "scope_status": {},
            "input_complete": False,
            "metadata_conflict": True,
            "query_input_digest": None,
        }

    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        _add_blocking(findings, "INCOMPLETE_INPUT", "no_pages")
        return {
            "findings": findings,
            "pages": [],
            "query_id": None,
            "receipt_id": None,
            "boundary": None,
            "messages": [],
            "message_map": {},
            "scope_status": {},
            "input_complete": False,
            "metadata_conflict": False,
            "query_input_digest": None,
        }

    pages = [page for page in raw_pages if isinstance(page, dict)]
    metadata_conflict = len(pages) != len(raw_pages)
    if metadata_conflict:
        _add_blocking(findings, "INPUT_METADATA_CONFLICT", "page_not_object")

    query_ids = [page.get("query_id") for page in pages]
    valid_query_ids = [
        value for value in query_ids if isinstance(value, str) and value.strip()
    ]
    query_id = valid_query_ids[0] if valid_query_ids else None
    if len(valid_query_ids) != len(pages) or len(set(valid_query_ids)) != 1:
        metadata_conflict = True
        _add_blocking(findings, "INPUT_METADATA_CONFLICT", "query_id_missing_or_conflicting")

    normalized_boundaries: list[dict[str, Any]] = []
    for page in pages:
        try:
            normalized_boundaries.append(_normal_boundary(page.get("boundary")))
        except (TypeError, ValueError):
            normalized_boundaries.append({})
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "boundary_invalid")

    boundary: dict[str, Any] | None = (
        normalized_boundaries[0] if normalized_boundaries and normalized_boundaries[0] else None
    )
    if boundary is None:
        metadata_conflict = True
    if boundary is not None:
        for other in normalized_boundaries[1:]:
            if not other or any(other.get(key) != boundary.get(key) for key in _BOUNDARY_KEYS):
                metadata_conflict = True
                _add_blocking(
                    findings, "INPUT_METADATA_CONFLICT", "query_boundary_conflicting"
                )
                break

    messages: list[Any] = []
    for page in pages:
        page_messages = page.get("messages")
        # server.get_messages_by_range returns a tuple in-process; MCP JSON
        # serialization turns it into an array. Accept both exact shapes.
        if isinstance(page_messages, tuple):
            page_messages = list(page_messages)
        if not isinstance(page_messages, list):
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "messages_missing_or_invalid")
            continue
        messages.extend(page_messages)

    receipt_ids = [
        page.get("receipt_id")
        for page in pages
        if isinstance(page.get("receipt_id"), str) and page.get("receipt_id")
    ]
    receipt_id = receipt_ids[0] if receipt_ids else None
    if len(set(receipt_ids)) > 1:
        metadata_conflict = True
        _add_blocking(findings, "INPUT_METADATA_CONFLICT", "receipt_id_conflicting")

    message_map: dict[str, dict[str, Any]] = {}
    for message in messages:
        if not isinstance(message, dict):
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "message_not_object")
            continue
        message_id = message.get("message_id")
        if not isinstance(message_id, str) or not message_id:
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "message_id_missing_or_invalid")
            continue
        if message_id in message_map:
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "duplicate_message_id")
        else:
            message_map[message_id] = message

    input_complete = True
    for index, page in enumerate(pages):
        integrity = page.get("integrity")
        if not isinstance(integrity, dict):
            input_complete = False
            _add_blocking(findings, "INCOMPLETE_INPUT", "integrity_missing")
            continue
        has_more = integrity.get("has_more")
        next_token = integrity.get("next_page_token")
        can_continue = integrity.get("can_continue")
        stop_reason = integrity.get("stop_reason")
        if stop_reason == "max_messages":
            input_complete = False
            _add_blocking(findings, "INCOMPLETE_INPUT", "max_messages_reached")
        if index < len(pages) - 1:
            if has_more is not True or not isinstance(next_token, str) or not next_token:
                input_complete = False
                _add_blocking(findings, "INCOMPLETE_INPUT", "page_sequence_broken")
            if can_continue is not True:
                input_complete = False
                _add_blocking(findings, "INCOMPLETE_INPUT", "continuation_not_available")
            next_page = pages[index + 1]
            if "request_continuation_token" in next_page:
                if next_page.get("request_continuation_token") != next_token:
                    input_complete = False
                    _add_blocking(
                        findings, "INCOMPLETE_INPUT", "continuation_token_mismatch"
                    )
        else:
            if has_more is not False or next_token is not None or can_continue is not False:
                input_complete = False
                _add_blocking(findings, "INCOMPLETE_INPUT", "last_page_not_terminal")
        if index == 0 and page.get("request_continuation_token") not in (None, ""):
            input_complete = False
            _add_blocking(findings, "INCOMPLETE_INPUT", "first_page_has_continuation_token")

    scope_status: dict[str, Any] = {}
    if pages:
        last_integrity = pages[-1].get("integrity")
        if isinstance(last_integrity, dict) and last_integrity.get("fetch_status") in {
            "failed",
            "denied",
        }:
            input_complete = False
            _add_blocking(findings, "INCOMPLETE_INPUT", "fetch_not_successful")
        scope_status, scope_error = _scope_status(last_integrity, pages[-1].get("failure_reasons"))
        if scope_error:
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", scope_error)

    digest: str | None = None
    if query_id is not None and boundary is not None and pages and scope_status:
        snapshot = {
            "query_id": query_id,
            "boundary": boundary,
            "messages": messages,
            "scope_status": scope_status,
        }
        try:
            canonical = json.dumps(
                snapshot,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            digest = "sha256:" + hashlib.sha256(canonical).hexdigest()
        except (TypeError, ValueError):
            metadata_conflict = True
            _add_blocking(findings, "INPUT_METADATA_CONFLICT", "snapshot_not_json_serializable")

    return {
        "findings": findings,
        "pages": pages,
        "query_id": query_id,
        "receipt_id": receipt_id,
        "boundary": boundary,
        "messages": messages,
        "message_map": message_map,
        "scope_status": scope_status,
        "input_complete": input_complete,
        "metadata_conflict": metadata_conflict,
        "query_input_digest": digest,
    }


def _strip_message_id(value: str) -> str:
    value = value.strip()
    tick = chr(96)
    if value.startswith(tick) or value.endswith(tick):
        if len(value) < 2 or not (value.startswith(tick) and value.endswith(tick)):
            raise ValueError("message_id_backticks_unbalanced")
        value = value[1:-1].strip()
    if not value or any(char.isspace() for char in value):
        raise ValueError("message_id_invalid")
    return value


def _parse_citations(raw: str) -> list[dict[str, Any]]:
    value = raw.strip()
    if value.endswith((".", "。")):
        value = value[:-1].rstrip()
    if not value:
        raise ValueError("citation_empty")

    segments = _NEXT_TRIPLE_RE.split(value)
    citations: list[dict[str, Any]] = []
    for segment in segments:
        parts = re.split(r"[;；]", segment, maxsplit=2)
        if len(parts) != 3:
            raise ValueError("citation_triple_incomplete")
        message_id = _strip_message_id(parts[0])
        timestamp = parts[1].strip()
        timestamp_normalized = normalize_timestamp(timestamp)
        speaker = parts[2].strip()
        if speaker.endswith((".", "。")):
            speaker = speaker[:-1].rstrip()
        if not speaker:
            raise ValueError("citation_speaker_missing")
        if ";" in speaker or "；" in speaker:
            raise ValueError("citation_triple_incomplete")
        citations.append(
            {
                "message_id": message_id,
                "timestamp": timestamp_normalized,
                "timestamp_key": timestamp_key(timestamp),
                "speaker": speaker,
            }
        )
    if not citations:
        raise ValueError("citation_missing")
    return citations


def _parse_answer(answer: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    claims: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for line_number, line in enumerate(answer.splitlines(), start=1):
        match = _CLAIM_RE.fullmatch(line)
        if match is None:
            stripped = line.strip()
            if not stripped:
                continue
            if _CLAIM_MARKER_RE.search(line):
                findings.append(
                    _new_finding(
                        "SYNTAX_ERROR",
                        "error",
                        line=line_number,
                        reason="claim_line_outside_supported_grammar",
                    )
                )
            elif re.match(r"^#{1,6}\s+\S", stripped):
                continue
            elif re.match(r"^>?\s*(?:警告|warning)\s*[:：]", stripped, re.IGNORECASE):
                continue
            elif re.fullmatch(r"[-*_]{3,}", stripped):
                continue
            else:
                findings.append(
                    _new_finding(
                        "SYNTAX_ERROR",
                        "error",
                        line=line_number,
                        reason="unlabelled_output_line",
                    )
                )
            continue

        label, body = match.groups()
        lead_matches = list(_LEAD_IN_RE.finditer(body))
        if not lead_matches:
            findings.append(
                _new_finding(
                    "UNCITED_CLAIM",
                    "error",
                    line=line_number,
                    reason="citation_leadin_missing",
                )
            )
            continue
        if not body[: lead_matches[-1].start()].strip():
            findings.append(
                _new_finding(
                    "SYNTAX_ERROR",
                    "error",
                    line=line_number,
                    reason="claim_text_missing",
                )
            )
            continue
        if len(lead_matches) > 1:
            findings.append(
                _new_finding(
                    "SYNTAX_ERROR",
                    "error",
                    line=line_number,
                    reason="multiple_citation_leadins",
                )
            )
            continue

        try:
            citations = _parse_citations(body[lead_matches[0].end() :])
        except ValueError as exc:
            findings.append(
                _new_finding(
                    "SYNTAX_ERROR",
                    "error",
                    line=line_number,
                    reason=str(exc),
                )
            )
            continue
        claims.append(
            {
                "line": line_number,
                "label": label,
                "claim_text": body[: lead_matches[0].start()].strip(),
                "citations": citations,
            }
        )
    return claims, findings


def _speaker_for_message(message: dict[str, Any]) -> str:
    sender = message.get("sender")
    display_name = sender.get("display_name") if isinstance(sender, dict) else None
    if not isinstance(display_name, str) or not display_name.strip():
        return "unknown"
    return display_name.strip()


def _citation_findings(
    claims: list[dict[str, Any]],
    message_map: dict[str, dict[str, Any]],
    *,
    allow_unresolved: bool,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for claim in claims:
        line_number = claim["line"]
        for citation in claim["citations"]:
            message_id = citation["message_id"]
            message = message_map.get(message_id)
            if message is None:
                if allow_unresolved:
                    findings.append(
                        _new_finding(
                            "UNRESOLVED_REF",
                            "error",
                            line=line_number,
                            message_id=message_id,
                            reason="message_id_not_in_returned_set",
                        )
                    )
                continue

            try:
                actual_timestamp = timestamp_key(message.get("timestamp"))
                cited_timestamp = citation["timestamp_key"]
            except (TypeError, ValueError):
                findings.append(
                    _new_finding(
                        "FIELD_MISMATCH",
                        "error",
                        line=line_number,
                        message_id=message_id,
                        field="timestamp",
                        reason="returned_timestamp_invalid",
                    )
                )
            else:
                if actual_timestamp != cited_timestamp:
                    findings.append(
                        _new_finding(
                            "FIELD_MISMATCH",
                            "error",
                            line=line_number,
                            message_id=message_id,
                            field="timestamp",
                            reason="timestamp_differs",
                        )
                    )

            actual_speaker = _speaker_for_message(message)
            if citation["speaker"].strip() != actual_speaker:
                findings.append(
                    _new_finding(
                        "FIELD_MISMATCH",
                        "error",
                        line=line_number,
                        message_id=message_id,
                        field="speaker",
                        reason="speaker_differs",
                    )
                )
    return findings


def _has_match(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(pattern.search(text) is not None for pattern in patterns)


def _overclaim_hints(
    claims: list[dict[str, Any]], scope_status: dict[str, Any]
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    relevant_errors = scope_status.get("relevant_parse_errors")
    scope_partial = (
        scope_status.get("complete_for_requested_scope") is False
        or (isinstance(relevant_errors, int) and relevant_errors > 0)
    )
    history_unknown = (
        scope_status.get("source_history_completeness") == "unknown_export_coverage"
    )
    for claim in claims:
        text = claim["claim_text"]
        if scope_partial and _has_match(_SCOPE_ABSOLUTES, text):
            findings.append(
                _new_finding(
                    "OVERCLAIM_UNDER_PARTIAL",
                    "hint",
                    line=claim["line"],
                    reason="scope_absolute_wording_under_partial_scope",
                )
            )
        if history_unknown and _has_match(_HISTORY_ABSOLUTES, text):
            findings.append(
                _new_finding(
                    "OVERCLAIM_UNDER_PARTIAL",
                    "hint",
                    line=claim["line"],
                    reason="platform_history_unknown",
                )
            )
    return findings


def audit_payload(
    payload: Any, *, receipt_digest: str | None = None
) -> dict[str, Any]:
    """Audit a captured query payload without returning claim or message text."""
    prepared = _prepare_input(payload)
    findings = list(prepared["findings"])

    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, str):
        answer = ""
        prepared["metadata_conflict"] = True
        _add_blocking(findings, "INPUT_METADATA_CONFLICT", "answer_missing_or_invalid")

    claims, parse_findings = _parse_answer(answer)
    findings.extend(parse_findings)
    if claims and isinstance(prepared.get("message_map"), dict):
        findings.extend(
            _citation_findings(
                claims,
                prepared["message_map"],
                allow_unresolved=(
                    prepared["input_complete"] and not prepared["metadata_conflict"]
                ),
            )
        )
    findings.extend(_overclaim_hints(claims, prepared["scope_status"]))

    claims_parsed = len(claims)
    has_syntax_error = any(item["code"] == "SYNTAX_ERROR" for item in findings)
    has_metadata_conflict = prepared["metadata_conflict"] or any(
        item["code"] == "INPUT_METADATA_CONFLICT" for item in findings
    )
    has_error = any(item["severity"] == "error" for item in findings)

    if claims_parsed == 0 and not any(
        item["code"] == "NOT_AUDITABLE" for item in findings
    ):
        _add_blocking(findings, "NOT_AUDITABLE", "zero_claims_parsed")

    if has_syntax_error or has_metadata_conflict or claims_parsed == 0:
        status = "not_auditable"
    elif not prepared["input_complete"]:
        status = "incomplete_input"
    elif has_error:
        status = "findings"
    else:
        status = "pass"

    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "query_id": prepared["query_id"],
        "receipt_id": prepared["receipt_id"],
        "query_input_digest": prepared["query_input_digest"],
        "receipt_digest": receipt_digest,
        "scope_status": prepared["scope_status"],
        "claims_parsed": claims_parsed,
        "findings": findings,
    }


def _load_erc_receipt_digest(path: Path) -> str:
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditInputError("could not read ERC receipt JSON") from exc
    if not isinstance(receipt, dict) or not _RECEIPT_KEYS.issubset(receipt):
        raise AuditInputError("file is not a serialized ERC JudgmentReceipt")
    value = receipt.get("receipt_digest")
    if not isinstance(value, str) or not value:
        raise AuditInputError("ERC receipt_digest is missing or invalid")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit citation references and query-scope status locally."
    )
    parser.add_argument("input", type=Path, help="JSON containing answer and pages")
    parser.add_argument(
        "--erc-receipt",
        type=Path,
        help="optional serialized ERC JudgmentReceipt JSON; digest is copied, not verified",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="write the report here; default is stdout",
    )
    args = parser.parse_args(argv)

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        digest = _load_erc_receipt_digest(args.erc_receipt) if args.erc_receipt else None
        report = audit_payload(payload, receipt_digest=digest)
        output = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            args.output.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
    except (OSError, json.JSONDecodeError, AuditInputError) as exc:
        print(f"citation-audit: {exc}", file=sys.stderr)
        return 2
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
