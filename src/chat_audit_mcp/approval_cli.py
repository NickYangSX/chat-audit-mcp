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


def _die(code: str, message: str, *, exit_code: int = 2) -> int:
    print(f"[拒绝] {code}: {message}", file=sys.stderr)
    return exit_code


# -- keygen ----------------------------------------------------------------


def keygen_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chat-audit-keygen",
        description="生成 Ed25519 审批密钥对（私钥口令加密，仅人类侧保存）。",
    )
    parser.add_argument(
        "--out-dir",
        default=approval.DEFAULT_KEY_DIR,
        help=f"密钥目录（默认 {approval.DEFAULT_KEY_DIR}）",
    )
    parser.add_argument(
        "--force", action="store_true", help="覆盖已存在的密钥文件（会作废旧公钥）"
    )
    args = parser.parse_args(argv)

    out_dir = Path(os.path.expanduser(args.out_dir))
    private_path = out_dir / approval.PRIVATE_KEY_NAME
    public_path = out_dir / approval.PUBLIC_KEY_NAME
    if not args.force and (private_path.exists() or public_path.exists()):
        return _die(
            "KEY_EXISTS",
            f"{private_path} 已存在。覆盖会让所有旧 proof 失效；确认要换请加 --force。",
        )

    print("口令用于加密私钥，是「Agent 拿不到私钥」的唯一依赖。", file=sys.stderr)
    passphrase = getpass.getpass("设置私钥口令（至少 8 字符）: ")
    confirm = getpass.getpass("再输一次: ")
    if passphrase != confirm:
        return _die("PASSPHRASE_MISMATCH", "两次输入不一致。")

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
    print(f"[ok] 私钥（口令加密，600）: {private_path}", file=sys.stderr)
    print(f"[ok] 公钥（给 gate 用）    : {public_path}", file=sys.stderr)
    print(f"[ok] 公钥指纹              : {approval.key_fingerprint(public_key)}", file=sys.stderr)
    print("", file=sys.stderr)
    print("把这一行加到 gate 的启动环境里（配置后 approve 必须带 proof）：", file=sys.stderr)
    print(f"  {approval.PUBKEY_ENV}={public_path}", file=sys.stderr)
    print("", file=sys.stderr)
    print("提醒：私钥文件不要放在 Agent 可读的目录，也不要放进项目仓库。", file=sys.stderr)
    return 0


# -- confirm ---------------------------------------------------------------


def _render(request: approval.ConfirmationRequest, fingerprint: str) -> None:
    """Print exactly what the human is about to approve. All to stderr."""
    out = sys.stderr
    print("=" * 66, file=out)
    print("待确认的操作（这一屏就是你签的内容）", file=out)
    print("=" * 66, file=out)
    print(f"操作      : {request.operation}", file=out)
    print(f"目标      : {request.target}", file=out)
    verdict_line = request.verdict
    extra = []
    if request.grade:
        extra.append(f"评级 {request.grade}")
    if request.score is not None:
        extra.append(f"分数 {request.score}")
    if extra:
        verdict_line += "（" + "，".join(extra) + "）"
    print(f"当前判定  : {verdict_line}", file=out)
    if request.findings:
        counts = ", ".join(f"{k}={v}" for k, v in sorted(request.findings.items()))
        print(f"上游统计  : {counts}", file=out)
    if request.risks:
        print("风险项    :", file=out)
        for item in request.risks:
            print(
                f"  - [{item['severity']}] {item['code']}: {item['detail']}", file=out
            )
    print(f"语义摘要  : {request.summary}", file=out)
    print(f"决策 ID   : {request.decision_id}", file=out)
    try:
        expires = request.expires_at_dt()
        remaining = (expires - _dt.datetime.now(_dt.timezone.utc)).total_seconds()
        print(
            f"有效期至  : {request.expires_at}（剩余 {max(0, int(remaining))} 秒）",
            file=out,
        )
    except approval.ApprovalError:
        print(f"有效期至  : {request.expires_at}", file=out)
    print(f"签名公钥  : 指纹 {fingerprint}", file=out)
    print("-" * 66, file=out)
    print("若上面任何一行与你预期不符，直接拒绝。", file=out)


def confirm_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chat-audit-confirm",
        description="把 gate 的确认请求渲染成可读语义，由人类确认后签名。",
    )
    parser.add_argument(
        "--request",
        required=True,
        help="confirmation_request 的 JSON 文件（- 表示从 stdin 读）",
    )
    parser.add_argument(
        "--key",
        default=str(Path(os.path.expanduser(approval.DEFAULT_KEY_DIR)) / approval.PRIVATE_KEY_NAME),
        help="Ed25519 私钥路径（默认 ~/.chat-audit/approval_ed25519）",
    )
    parser.add_argument(
        "--decision",
        default="approve",
        choices=["approve", "deny"],
        help="approve 会签名；deny 不需要签名（拒绝不应比批准更难）",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="跳过交互确认（仅用于脚本；你就是在没读屏幕的情况下签名）",
    )
    args = parser.parse_args(argv)

    if args.decision == "deny":
        print(
            "拒绝不需要签名：直接调用 resolve_decision(action=\"deny\") 即可。\n"
            "让拒绝也需要密钥，会把「说不」变得比「说是」更难，这是反的。",
            file=sys.stderr,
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
        return _die("REQUEST_UNREADABLE", f"读不到确认请求：{exc}")
    except json.JSONDecodeError as exc:
        return _die("REQUEST_MALFORMED", f"确认请求不是合法 JSON：{exc}")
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
            "摘要与字段不一致——这份请求可能被改过，不签。",
        )
    try:
        if request.expires_at_dt().timestamp() <= _dt.datetime.now(_dt.timezone.utc).timestamp():
            return _die("REQUEST_EXPIRED", "确认请求已过期，请让 gate 重新发起。")
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    private_path = Path(os.path.expanduser(args.key))
    try:
        private_pem = private_path.read_bytes()
    except OSError as exc:
        return _die("KEY_UNREADABLE", f"读不到私钥 {private_path}：{exc}")

    passphrase = getpass.getpass("私钥口令: ")
    try:
        private_key = approval.load_private_key(private_pem, passphrase)
        fingerprint = approval.key_fingerprint(private_key.public_key())
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    _render(request, fingerprint)

    if not args.yes:
        answer = input('输入 approve 确认（其他任意输入取消）: ').strip().lower()
        if answer != "approve":
            print("已取消，未生成任何 proof。", file=sys.stderr)
            return 1

    try:
        proof = approval.sign_request(request, private_key)
    except approval.ApprovalError as exc:
        return _die(exc.code, exc.message)

    # stdout carries the proof only, so it can be piped or redirected.
    print(proof)
    print(
        f"[ok] 已签名，决策 {request.decision_id}，公钥指纹 {fingerprint}",
        file=sys.stderr,
    )
    print(
        "下一步：把这段 proof 原样交给 resolve_decision（Agent 只能转交，无法伪造）。",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(keygen_main())
