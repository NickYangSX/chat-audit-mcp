"""Human-side CLIs for out-of-band approval.

Two commands, both meant to run in a terminal the Agent does not drive:

``chat-audit-keygen``
    Create an Ed25519 keypair. The private half is written passphrase-encrypted
    with mode 600; the public half goes into the gate's config.

``chat-audit-confirm``
    Read a ``confirmation_request`` (the JSON the gate handed back while
    blocked), render it as readable prose, ask the human to confirm that
    prose, then sign the canonical payload and print the proof.

Design rule for this module: **never blind-sign a hash.** The human sees the
operation, the target, the verdict, and every risk item. The signature covers
the same payload those lines were rendered from, so "what you saw" and "what
you signed" are the same bytes. All human-facing prose goes to stderr; stdout
carries the proof JSON only, so ``chat-audit-confirm ... > proof.json`` works.

Every human-facing line is printed in Chinese and English. The Chinese line is
kept verbatim (existing users and tests rely on it); the English line is added
alongside. This is not cosmetic: "don't blind-sign" only works if the person
signing can actually read the screen, regardless of their language. English is
always marked as a reading aid where the signed text itself is Chinese.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import getpass
import json
import os
import sys
from pathlib import Path

from chat_audit_mcp import approval


def _say(zh: str, en: str, *, out=None) -> None:
    """Print one message in Chinese then English (stderr by default)."""
    stream = out if out is not None else sys.stderr
    print(zh, file=stream)
    print(en, file=stream)


def _die(code: str, message: str, *, exit_code: int = 2) -> int:
    """``message`` may carry both languages; callers add the English line."""
    print(f"[拒绝/REJECTED] {code}: {message}", file=sys.stderr)
    return exit_code


# -- keygen ----------------------------------------------------------------


def keygen_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chat-audit-keygen",
        description=(
            "生成 Ed25519 审批密钥对（私钥口令加密，仅人类侧保存）。 / "
            "Create an Ed25519 approval keypair (private half passphrase-encrypted, "
            "kept on the human side only)."
        ),
    )
    parser.add_argument(
        "--out-dir",
        default=approval.DEFAULT_KEY_DIR,
        help=(
            f"密钥目录（默认 {approval.DEFAULT_KEY_DIR}） / "
            f"Key directory (default {approval.DEFAULT_KEY_DIR})"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "覆盖已存在的密钥文件（会作废旧公钥） / "
            "Overwrite existing key files (invalidates the old public key)"
        ),
    )
    args = parser.parse_args(argv)

    out_dir = Path(os.path.expanduser(args.out_dir))
    private_path = out_dir / approval.PRIVATE_KEY_NAME
    public_path = out_dir / approval.PUBLIC_KEY_NAME
    if not args.force and (private_path.exists() or public_path.exists()):
        return _die(
            "KEY_EXISTS",
            f"{private_path} 已存在。覆盖会让所有旧 proof 失效；确认要换请加 --force。\n"
            f"  EN: {private_path} already exists. Overwriting invalidates all old "
            f"proofs; pass --force to replace it.",
        )

    _say(
        "口令用于加密私钥，是「Agent 拿不到私钥」的唯一依赖。",
        "The passphrase encrypts the private key; it is the only thing keeping "
        "the Agent from reading it.",
    )
    passphrase = getpass.getpass(
        "设置私钥口令（至少 8 字符） / Set private key passphrase (min 8 chars): "
    )
    confirm = getpass.getpass("再输一次 / Enter it again: ")
    if passphrase != confirm:
        return _die(
            "PASSPHRASE_MISMATCH",
            "两次输入不一致。\n  EN: The two entries do not match.",
        )

    try:
        private_pem, public_pem = approval.generate_keypair(passphrase)
        public_key = approval.load_public_key(public_pem)
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    out_dir.mkdir(parents=True, exist_ok=True)
    # Create with 600 from the start rather than chmod-after-write, so the
    # private key is never briefly world-readable.
    fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(private_pem)
    public_path.write_bytes(public_pem)
    os.chmod(public_path, 0o644)

    print("", file=sys.stderr)
    _say(
        f"[ok] 私钥（口令加密，600）: {private_path}",
        f"[ok] Private key (passphrase-encrypted, mode 600): {private_path}",
    )
    _say(
        f"[ok] 公钥（给 gate 用）    : {public_path}",
        f"[ok] Public key (for the gate) : {public_path}",
    )
    _say(
        f"[ok] 公钥指纹              : {approval.key_fingerprint(public_key)}",
        f"[ok] Public key fingerprint    : {approval.key_fingerprint(public_key)}",
    )
    print("", file=sys.stderr)
    _say(
        "把这一行加到 gate 的启动环境里（配置后 approve 必须带 proof）：",
        "Add this line to the gate's startup environment "
        "(once set, approve requires a proof):",
    )
    print(f"  {approval.PUBKEY_ENV}={public_path}", file=sys.stderr)
    print("", file=sys.stderr)
    _say(
        "提醒：私钥文件不要放在 Agent 可读的目录，也不要放进项目仓库。",
        "Reminder: keep the private key out of any Agent-readable directory "
        "and out of the project repository.",
    )
    return 0


# -- confirm ---------------------------------------------------------------


def _render(request: approval.ConfirmationRequest, fingerprint: str) -> None:
    """Print exactly what the human is about to approve. All to stderr."""
    out = sys.stderr
    print("=" * 66, file=out)
    print("待确认的操作（这一屏就是你签的内容）", file=out)
    print("Pending operation — this entire screen is what you are signing", file=out)
    print("=" * 66, file=out)
    print(f"操作 / Operation     : {request.operation}", file=out)
    print(f"目标 / Target        : {request.target}", file=out)
    verdict_line = request.verdict
    extra = []
    if request.grade:
        extra.append(f"评级 {request.grade} / grade {request.grade}")
    if request.score is not None:
        extra.append(f"分数 {request.score} / score {request.score}")
    if extra:
        verdict_line += "（" + "，".join(extra) + "）"
    print(f"当前判定 / Verdict   : {verdict_line}", file=out)
    if request.findings:
        counts = ", ".join(f"{k}={v}" for k, v in sorted(request.findings.items()))
        print(f"上游统计 / Findings  : {counts}", file=out)
    if request.risks:
        print("风险项 / Risks       :", file=out)
        for item in request.risks:
            print(
                f"  - [{item['severity']}] {item['code']}: {item['detail']}", file=out
            )
    print(f"语义摘要 / Summary   : {request.summary}", file=out)
    # The signed text is the Chinese summary above. The English line below is a
    # reading aid only — labelled as such so no one mistakes a translation for
    # bytes covered by the signature. All values come from the same stored
    # fields, so it cannot disagree with what was rendered above.
    print(
        "  EN (reading aid only — not signed): Approve "
        f"operation={request.operation}, target={request.target}, "
        f"verdict={request.verdict}"
        + (f", grade={request.grade}" if request.grade else "")
        + (f", score={request.score}" if request.score is not None else "")
        + f", risk_items={len(request.risks)}",
        file=out,
    )
    print(f"决策 ID / Decision ID: {request.decision_id}", file=out)
    try:
        expires = request.expires_at_dt()
        remaining = max(0, int((expires - _dt.datetime.now(_dt.timezone.utc)).total_seconds()))
        print(
            f"有效期至 / Expires at: {request.expires_at}"
            f"（剩余 {remaining} 秒 / {remaining}s left）",
            file=out,
        )
    except approval.ApprovalError:
        print(f"有效期至 / Expires at: {request.expires_at}", file=out)
    print(f"签名公钥 / Signing key: 指纹 / fingerprint {fingerprint}", file=out)
    print("-" * 66, file=out)
    print(
        "若上面任何一行与你预期不符，直接拒绝。 "
        "If ANY line above is not what you expected, refuse it.",
        file=out,
    )


def confirm_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chat-audit-confirm",
        description=(
            "把 gate 的确认请求渲染成可读语义，由人类确认后签名。 / "
            "Render the gate's confirmation request as readable prose and sign "
            "it after human confirmation."
        ),
    )
    parser.add_argument(
        "--request",
        required=True,
        help=(
            "confirmation_request 的 JSON 文件（- 表示从 stdin 读） / "
            "Path to the confirmation_request JSON ('-' reads stdin)"
        ),
    )
    parser.add_argument(
        "--key",
        default=str(Path(os.path.expanduser(approval.DEFAULT_KEY_DIR)) / approval.PRIVATE_KEY_NAME),
        help=(
            "Ed25519 私钥路径（默认 ~/.chat-audit/approval_ed25519） / "
            "Ed25519 private key path (default ~/.chat-audit/approval_ed25519)"
        ),
    )
    parser.add_argument(
        "--decision",
        default="approve",
        choices=["approve", "deny"],
        help=(
            "approve 会签名；deny 不需要签名（拒绝不应比批准更难） / "
            "approve signs; deny needs no key (saying no must not be harder "
            "than saying yes)"
        ),
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help=(
            "跳过交互确认（仅用于脚本；你就是在没读屏幕的情况下签名） / "
            "Skip the interactive check (scripts only; you are signing without "
            "reading the screen)"
        ),
    )
    args = parser.parse_args(argv)

    if args.decision == "deny":
        _say(
            "拒绝不需要签名：直接调用 resolve_decision(action=\"deny\") 即可。\n"
            "让拒绝也需要密钥，会把「说不」变得比「说是」更难，这是反的。",
            "Denial needs no signature: just call resolve_decision(action=\"deny\").\n"
            "Requiring a key to say no would make refusing harder than approving "
            "— that is backwards.",
        )
        return 0

    try:
        if args.request == "-":
            raw = sys.stdin.read()
        else:
            raw = Path(os.path.expanduser(args.request)).read_text(encoding="utf-8")
        payload = json.loads(raw)
        request = approval.ConfirmationRequest.from_dict(payload)
    except OSError as exc:
        return _die(
            "REQUEST_UNREADABLE",
            f"读不到确认请求：{exc}\n"
            f"  EN: Cannot read the confirmation request: {exc}",
        )
    except json.JSONDecodeError as exc:
        return _die(
            "REQUEST_MALFORMED",
            f"确认请求不是合法 JSON：{exc}\n"
            f"  EN: Confirmation request is not valid JSON: {exc}",
        )
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    # Local self-consistency check: the prose must be exactly what the data
    # renders to. A payload whose summary was swapped out is refused here,
    # before the human is asked to trust it.
    expected = approval.render_summary(
        request.operation, request.target, request.verdict, request.grade,
        request.score, request.risks,
    )
    if request.summary != expected:
        return _die(
            "REQUEST_INCONSISTENT",
            "摘要与字段不一致——这份请求可能被改过，不签。\n"
            "  EN: Summary disagrees with the fields — this request may have "
            "been altered; refusing to sign.",
        )
    try:
        if request.expires_at_dt().timestamp() <= _dt.datetime.now(_dt.timezone.utc).timestamp():
            return _die(
                "REQUEST_EXPIRED",
                "确认请求已过期，请让 gate 重新发起。\n"
                "  EN: Confirmation request has expired; ask the gate to issue "
                "a fresh one.",
            )
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    private_path = Path(os.path.expanduser(args.key))
    try:
        private_pem = private_path.read_bytes()
    except OSError as exc:
        return _die(
            "KEY_UNREADABLE",
            f"读不到私钥 {private_path}：{exc}\n"
            f"  EN: Cannot read the private key {private_path}: {exc}",
        )

    passphrase = getpass.getpass("私钥口令 / Private key passphrase: ")
    try:
        private_key = approval.load_private_key(private_pem, passphrase)
        fingerprint = approval.key_fingerprint(private_key.public_key())
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    _render(request, fingerprint)

    if not args.yes:
        answer = input(
            "输入 approve 确认（其他任意输入取消） / "
            "Type 'approve' to confirm (anything else cancels): "
        ).strip().lower()
        if answer != "approve":
            _say(
                "已取消，未生成任何 proof。",
                "Cancelled. No proof was generated.",
            )
            return 1

    try:
        proof = approval.sign_request(request, private_key)
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    # stdout carries the proof only, so it can be piped or redirected.
    print(proof)
    _say(
        f"[ok] 已签名，决策 {request.decision_id}，公钥指纹 {fingerprint}",
        f"[ok] Signed. Decision {request.decision_id}, "
        f"public key fingerprint {fingerprint}",
    )
    _say(
        "下一步：把这段 proof 原样交给 resolve_decision（Agent 只能转交，无法伪造）。",
        "Next: hand this proof to resolve_decision verbatim "
        "(the Agent can only relay it, never forge it).",
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(keygen_main())
