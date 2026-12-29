"""Reference adapter for the existing chat export link.

Thin mapping from a normalized chat export (the message shape already produced
by the bundled parsers) onto the public EvidenceBundle. Parsing logic is NOT
reimplemented: a caller supplies already-normalized records plus the existing
scan report facts. This adapter only turns those facts into a portable bundle.

【注解版参考实现 / annotated reference implementation】
本文件是「先自己实现、再对照」用的可读样板，不属于 Gate B 分发包（handout/）。
只追加解释、不改动任何逻辑：值得学的是「为什么这么填」，不是抄这 100 多行。
模块为何这样划分、接口为何这样设计，见 `docs/ARCHITECTURE.md`（中英双语）。
For module boundaries and interface design rationale, see `docs/ARCHITECTURE.md` (bilingual).
"""

# 一句总纲：契约不创造证据，只消费证据。
# 本适配器不读文件、不解密、不联网，也绝不替解析器猜数字；
# 它只把上游已经观测到的事实，如实搬进 EvidenceBundle 的五道闸门。
# 铁律：五个闸门里「不知道」一律填 None，绝不填 False 或 0。

from __future__ import annotations

from dataclasses import dataclass

from evidence_mcp import EvidenceBundle, EvidenceRequest

from .common import (
    classification_counts,
    declared_range_covers,
    result_facts,
    scope_bounds_cover,
)


@dataclass(frozen=True)
class ChatScanFacts:
    """Facts already computed by a bundled chat parser's scan report."""

    snapshot_id: str  # 这份导出快照的身份，进 basis_refs 供事后核对「依据的是哪一份文件」
    eof_reached: bool  # 是否读到文件末尾。注意：EOF 只证明「文件读完了」，不证明「请求时间窗有覆盖」
    parse_error_timestamps: tuple[str | None, ...]  # 出错行的 timestamp；None = 连时间都不知道，仍必须计入错误
    parse_error_chat_ids: tuple[str | None, ...]  # 对应的会话 ID；本次区间分类用不到，保留给后续扩展
    declared_coverage: tuple[str, str] | None  # 配置侧声明的来源范围（SOURCE_COVERAGE_START/END）；None = 没声明，不能自证覆盖
    first_observed_at: str | None  # 解析器实际扫到的最早消息时间（观测边界，不是声明边界）
    last_observed_at: str | None = None  # 解析器实际扫到的最晚消息时间


@dataclass(frozen=True)
class ChatQueryFacts:
    """Facts from one query page over the parsed source."""

    matched_count: int | None  # 请求区间内命中总条数；None = 上游没给全量计数（如流式），不是 0！
    chat_id: str  # 会话标识，进 basis_refs
    offset: int = 0  # 本页起始偏移
    page_size: int | None = None  # 每页条数上限；None 时 common.result_facts 按 matched_count 处理
    max_messages: int | None = None  # 总量硬上限；触顶时 cap_has_more 要如实报出「还有没取的」
    first_in_page: int = 0  # 本页首条在全部命中中的序号，进 basis_refs
    last_in_page: int = 0  # 本页末条序号


class ChatExportAdapter:
    """EvidenceAdapter over normalized chat records + existing scan facts.

    Constructed from facts already computed by the chat pipeline (scan report
    plus one query page). ``collect_evidence`` maps them to a portable bundle;
    it never parses a file and imports no chat-audit-mcp internals beyond the
    shared pure helpers in this package. An adapter that lacks a full match
    count passes ``matched_count=None`` and gets unknown result gates.

    白话：输入是「扫描报告 + 一页查询结果」，输出是一张「我到底查全了没有」的验收单。
    它不碰聊天正文，只处理计数、边界和时间戳这类可核查的事实。
    """

    def __init__(self, scan: ChatScanFacts, query: ChatQueryFacts) -> None:
        self._scan = scan
        self._query = query

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        scan, query = self._scan, self._query
        start, end = request.start, request.end

        # 闸门 2（record_errors）：把解析出错的行按「是否落在请求区间」分类。
        # 落在区间内 → 计入；区间外 → 本次请求不受影响，故 _out 忽略；
        # 连时间都解析不出来（None）→ 归入 unknown，仍必须计入错误，不能悄悄丢掉。
        in_scope, _out, unknown = classification_counts(
            list(scan.parse_error_timestamps),
            [],
            [],
            start,
            end,
        )

        # 闸门 4/5（results_exhausted、cap_has_more）：由计数算术推出，不靠感觉。
        # 关键：matched_count=None 会一路传成 (None, None)，即「不知道有没有翻完」；
        # 绝不能拿 0 冒充「已经翻完且没有更多」。
        results_exhausted, cap_has_more = result_facts(
            matched_count=query.matched_count,
            offset=query.offset,
            page_size=query.page_size,
            max_messages=query.max_messages,
        )

        # 闸门 3（scope_coverage_proven）：必须两个条件同时成立，缺一不可——
        #   1) declared_range_covers：配置声明的来源范围覆盖了请求区间；
        #   2) scope_bounds_cover：解析器实际观测到的最早/最晚时间也盖住请求区间。
        # 只有 EOF、只有观测边界、或只有配置声明，都不足以证明覆盖。
        # 这正是「读到文件末尾 ≠ 查全了请求时间窗」的代码落点。
        covered = (
            declared_range_covers(scan.declared_coverage, start, end)
            and scope_bounds_cover(
                scan.first_observed_at, scan.last_observed_at, start, end
            )
        )

        # basis_refs：说「范围已覆盖」必须附可查的凭据编号，光给起止时间不能自证。
        # 这里只放快照 ID、会话 ID、计数与声明范围，不放任何消息正文。
        basis_refs = [
            f"snapshot:{scan.snapshot_id}",
            f"chat:{query.chat_id}",
        ]
        if query.matched_count is not None:
            basis_refs.append(f"matched:{query.matched_count}")
            basis_refs.append(f"page:{query.first_in_page}:{query.last_in_page}")
        if scan.declared_coverage is not None:
            basis_refs.append(
                f"declared:{scan.declared_coverage[0]}/{scan.declared_coverage[1]}"
            )

        # 五道闸门打包交 EvidenceBundle.assess() 判级。对照表：
        #   source_exhausted        ← eof_reached                （文件读到 EOF？）
        #   record_errors           ← 区间内错误 + 区间未知错误   （有没有解析失败？）
        #   scope_coverage_proven   ← 声明覆盖 AND 观测覆盖       （时间窗有覆盖凭据？）
        #   results_exhausted       ← result_facts[0]            （分页翻完了吗？）
        #   cap_has_more            ← result_facts[1]            （是否触到总量上限？）
        #
        # F7 现状提醒（协议冻结期不改行为）：assess() 在多闸门同时失败时，
        # category 按 record_errors → source_scan → scope_coverage → result_limit
        # → result_page 的固定优先级取一个；除 cap 外，「未知(None)」与「确认失败」
        # 会产出相同的 completeness_basis 标签。这是已由
        # packages/evidence-mcp/tests/test_f7_characterization.py 锁住的现状，
        # 不是「未知等于失败」的规范背书，解冻前不要据此改口径。
        return EvidenceBundle(
            source_exhausted=scan.eof_reached,
            record_errors=in_scope + unknown,
            scope_coverage_proven=covered,
            results_exhausted=results_exhausted,
            cap_has_more=cap_has_more,
            basis_refs=tuple(basis_refs),
        )
