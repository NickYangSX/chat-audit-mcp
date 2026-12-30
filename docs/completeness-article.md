# 扫完了 ≠ 查全了：零网络聊天检索的完整性诚实

> 别人告诉你聊天记录里有什么，我们告诉你：你凭什么相信自己已经查全了。
>
> 这是 `chat-audit-mcp` 的零网络解析路径：把「查全了吗」从一个 Agent 恰好相信的布尔值，变成一组必须逐一回答、且每一项都有证据可核对的问题。

## 一、引子：流畅，是最大的风险

我见过太多检索/RAG 工具，回答永远以「我查过了，结论是……」开头。

但你永远不知道那个「查过了」背后究竟发生了什么：

文件是否读到了结尾？有几行乱码是不是被静默跳过？分页是否真的读完了？结果上限是否截掉了后续消息？请求的时间范围，是否真的被数据源覆盖？

这些问题有一个共同的危险：**静默降级**。

出问题时，工具没有明确报告失败，只是少返回几条消息，然后继续流畅地总结。它甚至可能给出一份结构完整、逻辑连贯、语气笃定的答案。

而流畅恰恰是最大的风险。

一份中间缺了三天的聊天记录，AI 仍然可以总结得头头是道。因为缺失的内容从未进入它的视野，它自然也不会主动告诉你缺了什么。

在审计、争议核对，或者需要追溯历史记录的场景中，这种问题尤其严重：你拿一份「看起来完整」的记录去核对，中间少了几句关键表态，而总结不会告诉你证据有缺口，只会给你一个更加自信的结论。

**真正危险的，不是工具没有找到某条消息，而是它没有找到，却让你以为它已经找到了全部。**

## 二、核心论点：完整性不是布尔值，是证据

读完文件，不等于查全数据。

检索过程中的每一个环节——读取、解析、覆盖判断、分页、结果上限——都可能引入缺失。更麻烦的是，这些缺失未必会在最终摘要中留下任何痕迹。

所以，「读完了 = 全了」这个等号，本身就是错的。

完整性不应该是工具自行宣称的状态，而应该是**由一组可以独立核对的证据所支持的判定**。

这意味着，工具不能只告诉你「我找到了什么」，还必须说明：

- 它实际读取到了哪里；
- 哪些记录可能因为解析问题而没有进入结果；
- 数据源声明的覆盖范围是否包含请求区间；
- 实际观察到的数据边界是否满足请求；
- 所有匹配结果是否已经取完；
- 是否存在因结果上限而被确认省略的记录。

任何一项检查无法通过，都应该明确降级，而不是被最终摘要的流畅表达掩盖。

这里也埋下了整篇文章最重要的原则：

**检索系统能够作出的完整性声明，必须受到它实际掌握的证据约束。**

一句话：**让「查全了」从一句口号，变成一份可核对、可证伪的证据清单。**

## 三、六项检查：把完整性拆成可核对的问题

在 `chat-audit-mcp` 中，一次本地聊天记录检索需要面对六项具体检查。

它们分别对应文件读取、解析质量、时间覆盖和结果获取等不同环节。

| 检查项 | 主要证据字段 | 通过条件 | 未通过意味着什么 |
| --- | --- | --- | --- |
| EOF | `eof_reached` | `true` | 解析器没有读到文件结尾 |
| 范围内解析错误 | `in_scope_parse_errors`、`scope_unknown_parse_errors` | 均为 `0` | 请求范围内或无法确定范围的记录可能存在解析缺失 |
| 声明覆盖 | `declared_coverage_range`、`declared_range_covers_request` | 声明范围包含请求区间 | 来源声明的覆盖范围不足或无法证明 |
| 观测首末 | `observed_message_time_range`、`observed_bounds_cover_request` | 实际首末边界满足请求 | 文件中实际观察到的时间边界不足 |
| 分页 | `has_more` | `false`，且逻辑查询没有未完成的后续页 | 仍有匹配结果尚未取回 |
| 结果上限 | `max_messages`、`matched_count`、`stop_reason` | 没有因上限而确认省略匹配结果 | 已确认存在被结果上限截掉的消息 |

这里有两个需要特别说明的地方。

**第一，解析错误必须按请求范围判断。**

`source_scan.parse_errors` 是整个文件的解析错误总数，不应该直接拿它作为每次查询的完整性结论。

一条错误记录如果能够确定属于其他会话，或者确定在请求时间范围之外，就不应该污染当前查询的完整性判定。

但如果错误记录无法确定所属会话或时间范围，它就不能被简单忽略。因此，当前实现同时检查：

- `in_scope_parse_errors`：能够确认属于本次请求范围的解析错误；
- `scope_unknown_parse_errors`：无法确认是否属于本次请求范围的解析错误。

两者都为零，才满足这一项检查。

这不是为了让错误数字好看，而是为了区分「已知与本次查询无关」和「不知道是否与本次查询有关」。

**第二，触及结果上限，不等于已经发生截断。**

`max_messages` 是一次逻辑查询允许返回的消息数量上限。但如果实际匹配结果本来就没有超过上限，那么触及上限本身并不能证明有消息被省略。

因此，当前实现通过 `matched_count` 统计完整时间索引中的匹配数量，再结合当前返回位置和 `max_messages` 判断是否确实还有匹配记录未返回。

只有在确认仍有匹配记录、且总返回数量已经达到上限时，才会出现 `stop_reason = max_messages`。

这时才可以说：**结果上限确实导致了消息省略。**

### 六项检查与五个通用门槛

这里还有一个容易混淆的实现细节。

文章讨论的是六项来源相关检查，但底层通用包 `evidence-mcp` 并没有复制六份独立逻辑。它将这些检查归并为五个来源无关的判定门槛：

1. `source_exhausted`：来源扫描是否完成；
2. `record_errors`：是否存在相关记录解析错误；
3. `scope_coverage_proven`：请求范围是否有充分覆盖证据；
4. `results_exhausted`：匹配结果是否已经取尽；
5. `result_limit_reached`：是否因结果上限而省略结果。

因此，声明覆盖与观测首末是两个独立的来源检查，但共同支撑同一个通用覆盖门槛。

它们的失败分类对应关系是：

| 来源检查 | 通用失败分类 |
| --- | --- |
| EOF 未到达 | `source_scan_incomplete` |
| 范围内或范围未知的解析错误 | `record_errors` |
| 声明覆盖或观测边界未通过 | `scope_coverage_unproven` |
| 分页尚未取尽 | `result_page_not_exhausted` |
| 确认因结果上限省略消息 | `result_limit_reached` |

判定结果还需要区分几个字段：

- `fetch_status`：整体获取状态，包含 `complete`、`partial`、`failed`、`denied`；
- `complete_for_requested_scope`：当前请求范围是否满足完整性契约；
- `completeness_category`：主要的完整性失败类别；
- `completeness_basis`：更具体的来源适配器判定原因；
- `is_truncated`：取值与 `fetch_status` 严格对应——`complete` 为 `false`，`partial` 为 `true`，`failed` / `denied` 终态为 `false`（没有产出可用结果，五闸门未评估）。

最后一项尤其值得注意：**`is_truncated` 是广义的不完整信号，不应被解读为每一种失败都已经确认有消息被实际截掉。** 覆盖范围无法证明、解析错误存在，也会使结果进入 `partial` 状态；它们意味着当前查询不能被认定为完整，但不必然意味着系统已经确认某条消息被结果上限删除。终态 `failed` / `denied` 虽然 `is_truncated = false`，但 `complete_for_requested_scope` 同样为 `false`，绝不能读作完整。

另外，`completeness_category` 是按判定逻辑选出的主要失败类别，并不是一份保证列出所有并发问题的完整错误清单；P0 新增的可选字段 `deficiencies` 按固定门序列出全部未满足的门（终态路径只列终态失败本身）。阅读结果时，仍然应该结合 `deficiencies`、原始证据字段、`completeness_basis` 和警告信息判断。

**完整性不是一个字段的值，而是多个证据共同支持的判定。**

## 四、时间覆盖的三层关系：请求、声明与观测

时间覆盖是最容易被误判的地方之一。

一次查询至少涉及三个不同的时间概念：

```text
请求时间窗   Query       09:00 ━━━━━━━━━ 10:00
                         用户要求检索的区间

声明覆盖     Declared    00:00 ━━━━━━━━━ 24:00
                         配置声明的来源覆盖范围

观测首末     Observed    09:00 ━━━━━━━━━ 10:00
                         文件中实际观察到的消息时间边界
```

但必须先明确：

**请求时间窗是查询条件，不是覆盖证据；真正的覆盖证据只有声明与观测两层。**

### 1. 请求时间窗：你要求系统查什么

例如，用户要求检索 09:00 到 10:00 的聊天记录。

它定义了查询的目标范围，不代表数据源已经拥有这段时间内的全部记录。

### 2. 声明覆盖：来源声称自己覆盖了什么

`declared_coverage_range` 表示配置提供的来源覆盖区间。

在当前本地文件实现中，这一范围由 `SOURCE_COVERAGE_START` 和 `SOURCE_COVERAGE_END` 配置提供，而不是由系统通过读取文件内容独立证明出来的。

如果请求范围为 09:00–10:00，配置声明的范围为 00:00–24:00，那么声明覆盖检查可以通过。

但它证明的只是：**配置所声明的来源覆盖范围包含了本次请求。**

它不证明这个声明一定真实，也不证明导出文件内部没有缺失。

### 3. 观测首末：文件实际上呈现了什么

`observed_message_time_range` 记录的是所选会话中实际观察到的首条和末条消息时间。

当前检查要求：

- 第一条消息时间不晚于请求开始时间；
- 最后一条消息时间不早于请求结束时间。

这可以防止文件实际观察到的时间边界明显短于请求区间。

但它有一个无法绕开的限制：

**观测首末只是必要边界，不是充分条件。**

首条消息是 09:00，末条消息是 10:00，只能说明观察到的边界满足要求。

中间 09:30 的三条消息是不是缺失了？首末时间无法回答。

所以，即使声明覆盖和观测首末都通过，也不能证明时间区间内部绝对没有缺失记录。

两者分别回答不同的问题：

- 声明覆盖：来源声称覆盖了什么；
- 观测覆盖：文件实际呈现了什么。

**一个是声明证据，一个是观测证据。两者必须交叉检查，但都不能被升级成平台级历史完整性的证明。**

## 五、证据的边界：我们能证明什么，又不能证明什么

最危险的完整性错误，不是没有读完，而是**把证据无法支持的事情，说成已经得到证明的事情**。

一个工具可能确实读完了一份文件，却不代表它读到了平台上的全部历史；它可能确认了首末时间，却不代表中间没有缺失；它可能成功解析了内容，却不代表内容本身真实。

因此，这里需要把五个层次分开：

| 层次 | 要回答的问题 | 当前检查能否提供证据 |
| --- | --- | --- |
| 文件读取层 | 解析器是否读到文件结尾，相关记录是否存在解析错误？ | 可以提供 |
| 检索执行层 | 分页是否完成，是否确认因结果上限省略了消息？ | 可以提供 |
| 时间覆盖层 | 声明覆盖与观测首末是否满足请求范围？ | 可以提供 |
| 平台历史层 | 导出文件是否包含平台上的全部历史？ | 不能自证 |
| 内容真实性层 | 文件中的内容是否真实、未经修改？ | 不能自证 |

前三层是当前完整性检查能够提供证据的范围；后两层是它明确拒绝越界证明的地方。

这里还有一句必须说清楚：

**六项检查全部通过，不等于证明文件内部绝对没有遗漏。它只表示当前检索契约规定的检查条件已经满足。**

### 第一，文件级完整不等于平台级完整

`source_history_completeness` 保持为 `unknown_export_coverage`。

这是一个刻意保留的未知状态。

六项检查能够验证当前导入文件的读取、解析、覆盖声明和结果获取情况，但无法证明平台上不存在更多历史记录。

原因很简单：

- 平台可能没有保留更早的数据；
- 导出工具可能没有导出全部记录；
- 用户提供的文件可能本来就不是完整导出。

这些问题都不在当前文件级检索器能够独立证明的范围内。

所以，当前系统可以说：

「这份导入文件在本次检索契约下通过了完整性检查。」

但不能说：

「平台上的全部历史记录已经被完整检索。」

这两句话看起来相似，实际上承担着完全不同的证明责任。

### 第二，派生 ID 不使用正文哈希

消息缺少原生 ID 时，当前实现使用来源 ID 与文件记录序号生成派生 ID，而不是对消息正文进行哈希。

例如，消息 ID 可以由来源标识和记录序号构成：

```text
local:local-import-01:row:12
```

这样做的目标是让每条消息能够被稳定引用、定位和核对，而不需要把消息正文变成 ID 的输入。

这里也需要避免一个常见误解：普通密码学哈希并不能直接逆向还原原文。真正需要考虑的隐私风险包括低熵内容的字典猜测、相同内容指纹带来的跨数据集关联，以及不必要的内容关联能力。

因此，不使用正文哈希，并不是因为哈希可以直接还原正文，而是因为**消息标识没有必要依赖消息内容**。

当前实现仍然会使用文件级 SHA-256 来检测源文件变化；这个文件摘要保留在本地，并不等于将每条消息正文哈希后作为公开 ID。两者的用途和暴露边界不同。

派生 ID 是一种明确的设计取舍：

**保留消息级可追溯性，同时避免把内容本身引入标识体系。**

### 第三，完整性不等于真实性

这套机制是一把测量「这份文件在当前检索契约下是否满足检查条件」的尺，不是测量「文件内容是否是真相」的尺。

一份文件可以：

- 被完整读取；
- 没有相关解析错误；
- 声明覆盖与观测边界满足请求；
- 所有匹配结果都已取回；

但它仍然可能在导出之前就被修改，或者在更早的环节已经丢失内容。

当前检索器无法仅凭这些完整性检查判断文件内容是否真实、是否被篡改。

**完整性证明的是当前证据能够支持到哪里，不是真相本身。**

## 六、可复用的不是聊天，是证据完整性框架

为什么要把完整性判定抽离出来？

因为聊天平台、邮件系统、会议记录和日志系统的数据格式完全不同，但它们面临的问题高度相似：

**一次检索凭什么可以被称为完整？**

如果完整性判断始终绑定在 QQ、Telegram 等具体解析器上，那么每接入一个新的数据源，就需要重新实现一套完整性逻辑。

这既容易产生重复，也容易让不同数据源对「完整」的定义逐渐失去一致性。

因此，`chat-audit-mcp` 将来源无关的判定逻辑抽离为独立包 `evidence-mcp`。

它抽象的不是聊天消息，而是**完整性判定所需要的证据与门槛**。

聊天适配器负责提供来源相关的证据：文件是否读完、解析错误有多少、时间覆盖是否成立、分页是否完成、结果上限是否造成省略。

通用层则将这些证据归并到五个来源无关的门槛：

- 来源扫描是否完成；
- 相关记录是否存在解析错误；
- 请求范围是否得到证明；
- 匹配结果是否已经取尽；
- 是否因结果上限而省略结果。

这就是从六项具体检查到五个通用门槛的抽象过程。

由此，我们提炼出一条可迁移的设计原则：

**Evidence-Bounded Claims（受证据边界约束的声明）**

一个系统能够作出的声明，不应超过它实际掌握的证据。

| 系统掌握的证据 | 可以作出的声明 |
| --- | --- |
| `eof_reached = true` | 解析器已读到当前文件结尾 |
| 请求范围内及范围未知的解析错误均为零 | 未发现会阻断本次请求完整性的相关解析错误 |
| 声明覆盖与观测边界均满足 | 当前时间覆盖检查通过 |
| 分页完成，且没有确认结果上限截断 | 当前检索契约下的结果获取检查通过 |
| 没有平台全量导出的证明 | 不能宣称平台历史已经完整 |

这条原则的价值在于，它不依赖某一种聊天平台，也不依赖某一种文件格式。

邮件、会议记录、发票、日志以及其他本地证据源，都可以在未来映射到相应的证据与门槛之上。

但需要明确：这些是可迁移的应用方向，不代表当前已经接入了这些数据源。

数据源可以不同，证据形式可以不同，但系统作出完整性声明时，都必须承担相应的证明责任。

因为真正值得复用的，从来不是「我支持 QQ 还是 Telegram」，而是：

**我凭什么告诉你，我查全了？**

## 七、结语：完整性是一种证据责任

网络篇讲的是「联网时如何守住闸门」，这篇讲的是「不联网时如何守住诚实」。

一个管出站，一个管入站。

网络篇限制 Agent 能做什么；完整性篇限制 Agent 能宣称什么。

前者是能力边界，后者是认知与证据边界。

两篇最终落在同一条原则上：

**不夸大能力，不隐藏失败，不把未知包装成已知。**

而这篇文章真正想留下的，是：

**能力可以有边界，声明必须有证据。**

一个敢于说：

> 我只能证明这份文件在当前检索契约下通过了完整性检查；我无法证明平台上是否还存在其他历史记录。

的检索工具，比一个轻易宣称：

> 已为你完整检索全部记录。

的工具，更值得信任。

因为可信赖的系统，不是永远给出肯定答案的系统，而是知道自己凭什么回答、又在哪里必须停下来的系统。

---

项目地址：[github.com/NickYangSX/chat-audit-mcp](https://github.com/NickYangSX/chat-audit-mcp)

<!-- LANG:EN -->

# EOF Is Not Coverage: Honest Completeness in Zero-Network Chat Retrieval

> Others tell you what is in your chat records; we tell you why you should believe you have found it all.
>
> This is the zero-network parsing path of `chat-audit-mcp`: turning “Did we find everything?” from a boolean an agent happens to believe into a set of questions that must be answered with independently checkable evidence.

## 1. The Problem: Fluency Is the Biggest Risk

I have seen too many retrieval and RAG tools begin with the same reassuring phrase: “I've checked. Here's the conclusion.”

But what actually happened behind that “checked”?

Did the parser reach the end of the file? Were malformed records silently skipped? Was pagination completed? Did a result cap exclude later messages? Did the source actually cover the time window being queried?

These questions share one dangerous failure mode: **silent degradation**.

When something goes wrong, the tool does not clearly report the failure. It simply returns fewer messages and continues summarizing fluently. The final answer may still look coherent, well-structured, and confident.

That fluency is precisely the risk.

A chat export with three missing days in the middle can still produce a convincing AI summary. The missing messages never entered the model's view, so the summary has no reason to mention them.

In auditing, dispute resolution, or any situation that requires reconstructing a historical record, this matters enormously. You may bring a record that “looks complete” into a review, only to discover that several crucial statements are missing. The summary will not tell you that its evidence is incomplete. It may simply sound more certain.

**The real danger is not that a tool fails to find a message. It is that the tool fails to find it while making you believe it found everything.**

## 2. Core Thesis: Completeness Is Evidence, Not a Boolean

Reading a file to the end is not the same as finding everything.

Every stage of retrieval — reading, parsing, coverage assessment, pagination, and result limits — can introduce omissions. Worse, those omissions may leave no visible trace in the final summary.

The equation “finished reading = complete” is therefore wrong at its root.

Completeness should not be a state that a tool simply declares about itself. It should be **a judgment supported by independently checkable evidence**.

A retrieval system must do more than tell you what it found. It must also explain:

- how far the source was actually scanned;
- whether relevant records may have been lost during parsing;
- whether the declared source coverage contains the requested interval;
- whether the observed data boundaries satisfy the request;
- whether all matching results have been retrieved;
- whether a result limit has been confirmed to exclude additional matches.

If a check cannot pass, the result must be explicitly downgraded rather than silently absorbed into a fluent summary.

This leads to the principle at the center of this article:

**A retrieval system's completeness claims must be bounded by the evidence it actually holds.**

In one line: **turn “found everything” from a slogan into a checkable, falsifiable evidence checklist.**

## 3. Six Checks: Making Completeness Auditable

In `chat-audit-mcp`, a local chat retrieval must address six concrete checks.

They cover different stages of file reading, parsing, temporal coverage, and result retrieval.

| Check | Main evidence fields | Pass condition | What failure means |
| --- | --- | --- | --- |
| EOF | `eof_reached` | `true` | The parser did not reach the end of the file |
| In-scope parse errors | `in_scope_parse_errors`, `scope_unknown_parse_errors` | Both are `0` | Relevant or unclassifiable records may have been lost during parsing |
| Declared coverage | `declared_coverage_range`, `declared_range_covers_request` | The declared range contains the requested interval | The declared source coverage is insufficient or unproven |
| Observed first/last | `observed_message_time_range`, `observed_bounds_cover_request` | The observed boundaries satisfy the request | The file's observed temporal boundaries are insufficient |
| Pagination | `has_more` | `false`, with no unfinished page in the logical query | Matching results remain to be retrieved |
| Result cap | `max_messages`, `matched_count`, `stop_reason` | No matching results are confirmed to have been omitted because of the cap | The result limit has caused confirmed omissions |

Two details deserve particular attention.

**First, parse errors must be evaluated against the requested scope.**

`source_scan.parse_errors` is the total parse-error count for the entire file. It should not, by itself, determine whether every individual query is complete.

If a malformed record can be identified as belonging to another conversation, or as falling outside the requested time interval, it should not contaminate the completeness judgment for the current query.

But if the record's conversation or timestamp cannot be determined, it cannot simply be ignored.

That is why the implementation distinguishes:

- `in_scope_parse_errors`: parse errors known to belong to the requested scope;
- `scope_unknown_parse_errors`: parse errors whose relevance to the requested scope cannot be determined.

Both must be zero for this check to pass.

The distinction is not about making error counts look better. It is about separating “known to be irrelevant” from “unknown to be relevant.”

**Second, reaching a result cap does not automatically mean truncation occurred.**

`max_messages` limits the number of messages returned by one logical query. But if the total number of matching messages does not exceed that limit, reaching the cap alone does not prove that anything was omitted.

The implementation therefore uses `matched_count` to count matches across the complete time index, then compares that count with the current result position and `max_messages`.

Only when additional matching records are confirmed to exist and the total return limit has been reached does the result use `stop_reason = max_messages`.

At that point, the system can say that the cap actually caused messages to be omitted.

### Six source checks, five generic gates

There is one implementation detail worth making explicit.

This article discusses six source-specific checks, but the underlying generic package, `evidence-mcp`, does not implement six separate pieces of universal logic. It consolidates them into five source-agnostic gates:

1. `source_exhausted`: whether source scanning finished;
2. `record_errors`: whether relevant record parsing errors exist;
3. `scope_coverage_proven`: whether the requested scope is supported by sufficient coverage evidence;
4. `results_exhausted`: whether all matching results have been retrieved;
5. `result_limit_reached`: whether the result cap caused omissions.

Declared coverage and observed first/last are separate source-level checks, but they jointly support the same generic coverage gate.

Their failure mapping is:

| Source-level check | Generic failure category |
| --- | --- |
| EOF not reached | `source_scan_incomplete` |
| In-scope or scope-unknown parse errors | `record_errors` |
| Declared coverage or observed bounds fail | `scope_coverage_unproven` |
| Pagination not exhausted | `result_page_not_exhausted` |
| Confirmed omissions caused by the result cap | `result_limit_reached` |

The result also contains several fields that should not be conflated:

- `fetch_status`: overall fetch status — `complete`, `partial`, `failed`, or `denied`;
- `complete_for_requested_scope`: whether the current request satisfies the completeness contract;
- `completeness_category`: the primary completeness failure category;
- `completeness_basis`: a more specific, adapter-level explanation;
- `is_truncated`: follows `fetch_status` strictly — `false` for `complete`, `true` for `partial`, and `false` for terminal `failed` / `denied` (no usable result; the five gates were not evaluated).

The last field deserves special care: **`is_truncated` is a broad incompleteness signal. It should not be read as proof that every failure involved confirmed message omission.** For example, unproven coverage or parse errors can also produce a `partial` result; they mean the query cannot be certified as complete, not that a particular message was removed by the result cap. Terminal `failed` / `denied` have `is_truncated = false` but `complete_for_requested_scope = false` as well, so they must never be read as complete.

Also, `completeness_category` reports the primary failure category selected by the assessment logic. It is not a guarantee that every simultaneous problem will be listed there; the optional additive field `deficiencies` lists every unsatisfied gate in fixed gate order (on terminal paths it lists only the terminal failure). The underlying evidence fields, `deficiencies`, `completeness_basis`, and warnings still matter.

**Completeness is not the value of one field. It is a judgment supported by multiple pieces of evidence.**

## 4. Three Temporal Layers: Request, Declaration, and Observation

Temporal coverage is one of the easiest parts of retrieval to misinterpret.

A query involves at least three distinct temporal concepts:

```text
Requested window   Query       09:00 ━━━━━━━━━ 10:00
                               The interval requested by the user

Declared coverage  Declared    00:00 ━━━━━━━━━ 24:00
                               The configured source-coverage declaration

Observed bounds    Observed    09:00 ━━━━━━━━━ 10:00
                               The first and last message times actually observed
```

One distinction must come first:

**The requested window is a query condition, not coverage evidence. The actual coverage evidence consists of the declared and observed layers.**

### 1. Requested window: what you asked the system to search

Suppose the user asks for chat records between 09:00 and 10:00.

That defines the target interval. It does not establish that the source contains every record from that interval.

### 2. Declared coverage: what the source claims to cover

`declared_coverage_range` represents the configured source-coverage interval.

In the current local-file implementation, this range is supplied through `SOURCE_COVERAGE_START` and `SOURCE_COVERAGE_END`. It is not independently proven by reading the file's contents.

If the requested interval is 09:00–10:00 and the configured declaration is 00:00–24:00, the declared-coverage check can pass.

But what it proves is limited:

**The configured source-coverage declaration contains the requested interval.**

It does not prove that the declaration is true, nor that the export contains every record from that interval.

### 3. Observed bounds: what the file actually presents

`observed_message_time_range` records the first and last message timestamps actually observed for the selected conversation.

The current check requires:

- the first observed message to be no later than the requested start;
- the last observed message to be no earlier than the requested end.

This prevents a file whose observed temporal boundaries are clearly shorter than the requested interval from being treated as sufficient.

But one limitation remains unavoidable:

**Observed first/last is a necessary boundary, not a sufficient condition.**

If the first message is at 09:00 and the last is at 10:00, the observed boundaries satisfy the check.

But were three messages missing from 09:30? The first and last timestamps cannot answer that.

So even when both declared coverage and observed bounds pass, they cannot prove that no records are missing inside the interval.

They answer different questions:

- Declared coverage: what the source claims to cover;
- Observed coverage: what the file actually presents.

**One is declaration evidence; the other is observation evidence. They must be checked against each other, but neither can be promoted into proof of complete platform history.**

## 5. The Boundary of Evidence: What We Can and Cannot Prove

The most dangerous completeness error is not failing to finish reading. It is **claiming to have proved something that the available evidence cannot establish**.

A tool may genuinely reach the end of a file without having all the platform's history. It may verify the first and last timestamps without proving that nothing is missing in between. It may parse the contents successfully without proving that those contents are authentic.

Five distinct layers must therefore be kept separate:

| Layer | Question | What the current checks can establish |
| --- | --- | --- |
| File reading | Did the parser reach EOF, and were relevant records lost to parse errors? | Evidence can be provided |
| Retrieval execution | Was pagination completed, and were omissions caused by a result cap confirmed? | Evidence can be provided |
| Temporal coverage | Do declared coverage and observed bounds satisfy the requested interval? | Evidence can be provided |
| Platform-history coverage | Does the export contain the platform's entire history? | Cannot be self-proven |
| Content authenticity | Is the file's content genuine and unmodified? | Cannot be self-proven |

The first three layers are within the scope of the current completeness checks. The last two are boundaries the system explicitly refuses to cross.

One statement is especially important:

**Passing all six checks does not prove that the file contains absolutely no omissions. It proves that the conditions required by the current retrieval contract have been met.**

### First, file-level completeness is not platform-level completeness

`source_history_completeness` remains `unknown_export_coverage`.

This is an intentionally preserved unknown state.

The six checks can assess the imported file's reading, parsing, declared coverage, and result retrieval. They cannot prove that no additional history exists on the platform.

For example:

- the platform may not have retained earlier records;
- the export tool may not have exported everything;
- the supplied file may never have been a complete export.

None of these can be independently established by the current file-level retriever.

The system can therefore say:

“This imported file passed the completeness checks under the current retrieval contract.”

But it cannot say:

“All historical records on the platform have been completely retrieved.”

The two statements may sound similar, but they carry very different evidentiary burdens.

### Second, derived IDs do not use message-body hashes

When a message lacks a native ID, the current implementation derives its ID from the source ID and the record ordinal, rather than hashing the message body.

For example, a message ID may take a form such as:

```text
local:local-import-01:row:12
```

This makes each message stably referenceable and auditable without using its content as an input to its identifier.

One common misconception is worth avoiding: ordinary cryptographic hashes are not directly reversible. The privacy concerns are instead about dictionary guessing against low-entropy content, cross-dataset linkage through matching fingerprints, and unnecessary content correlation.

So the reason to avoid body-derived IDs is not that a hash can simply be reversed. It is that **message identity does not need to depend on message content in the first place**.

The current implementation still uses a file-level SHA-256 digest to detect source-file changes. That digest stays local; it is not the same as hashing every message body to create public message IDs. Their purposes and exposure boundaries are different.

Derived IDs are a deliberate design trade-off:

**Preserve message-level traceability without making the content itself part of the identity system.**

### Third, completeness is not authenticity

This mechanism is a ruler for determining whether a file satisfies the current retrieval contract. It is not a ruler for determining whether the file represents the truth.

A file may be:

- fully read;
- free of relevant parse errors;
- supported by declared coverage and observed boundaries;
- completely retrieved under the result-pagination contract;

and still have been altered before export, or have lost content at an earlier stage.

The current retriever cannot determine whether the file's contents are genuine or tamper-free using completeness checks alone.

**Completeness establishes the boundary of what the available evidence supports. It does not establish the truth of the evidence itself.**

## 6. What Is Reusable Is Not Chat, but the Evidence-Integrity Framework

Why separate completeness assessment from the chat parser?

Because chat platforms, email systems, meeting records, and log systems have very different data formats, yet they face a similar question:

**What makes a retrieval result worthy of being called complete?**

If completeness logic remains tied to specific QQ or Telegram parsers, every new source must reinvent it.

That creates duplication and makes it easy for different adapters to drift toward different definitions of “complete.”

`chat-audit-mcp` therefore extracts the source-agnostic assessment logic into a standalone package: `evidence-mcp`.

What it abstracts is not chat messages, but **the evidence and gates required to assess completeness**.

A chat adapter supplies source-specific evidence: whether the file was read to EOF, how many relevant parse errors exist, whether temporal coverage is established, whether pagination is complete, and whether a result cap caused omissions.

The generic layer maps that evidence onto five source-agnostic gates:

- Was source scanning completed?
- Were relevant records free of parse errors?
- Was the requested scope adequately proven?
- Were all matching results retrieved?
- Did a result limit cause omissions?

That is the abstraction from six concrete checks to five generic gates.

From it, we derive a transferable design principle:

**Evidence-Bounded Claims**

A system should make no claim that exceeds the evidence it actually holds.

| Evidence held by the system | Claim it may make |
| --- | --- |
| `eof_reached = true` | The parser reached the end of the current file |
| No in-scope or scope-unknown parse errors | No relevant parse errors were found that block this request's completeness |
| Declared coverage and observed bounds both pass | The current temporal-coverage checks passed |
| Pagination exhausted, with no confirmed result-cap omissions | Result retrieval passed under the current contract |
| No proof of a complete platform export | Platform history cannot be claimed as complete |

The value of this principle is that it does not depend on one chat platform or one file format.

Email, meeting records, invoices, logs, and other local evidence sources could eventually map their own evidence onto the same gates.

To be clear, these are possible applications, not claims that those data sources are already integrated.

Sources may differ. Evidence formats may differ. But whenever a system makes a completeness claim, it must accept the corresponding burden of proof.

Because what is truly worth reusing was never “Do I support QQ or Telegram?”

It is:

**What evidence gives me the right to tell you that I found everything?**

## 7. Closing: Completeness Is an Evidentiary Responsibility

The network article is about how to enforce boundaries when online. This article is about how to preserve honesty when offline.

One governs egress; the other governs ingress.

The network article limits what an agent can do. The completeness article limits what an agent can claim.

One is a capability boundary; the other is an epistemic and evidentiary boundary.

Both ultimately lead to the same principle:

**Do not overstate capability. Do not hide failure. Do not package the unknown as known.**

And the principle this article wants to leave behind is:

**Capabilities can have boundaries; claims must have evidence.**

A retrieval tool that is willing to say:

> I can only establish that this file passed the completeness checks under the current retrieval contract. I cannot prove whether additional history exists on the platform.

is more trustworthy than one that casually claims:

> I have completely retrieved all your records.

A trustworthy system is not one that always gives a confident answer. It is one that knows what supports its answer — and where it must stop.

---

Project: [github.com/NickYangSX/chat-audit-mcp](https://github.com/NickYangSX/chat-audit-mcp)
