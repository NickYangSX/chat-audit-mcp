# Telegram 大导出解析基准 — 2026-12-07 — v0.4.0 基线

## 目的

`TelegramJSONParser.parse()` 用 `json.load` 把整份导出读成一个 Python 对象树，
再逐条 `_normalize_chat` 构造全量消息列表。本记录量化该路径的峰值内存与耗时，
为「流式解析 vs 显式大小上限」的取舍提供数据，而不是凭直觉决策。

## 环境

- Python：`3.13.14`（WorkBuddy 自带 3.13 解释器；注意用户机器 3.15 未测）
- 测量：`tracemalloc.get_traced_memory()` 记录 Python 峰值分配（不含原生解释器开销与文件缓冲）
- 输入：`benchmarks/benchmark_telegram_large_export.py` 生成的**合成** Telegram Desktop
  多 chat 导出，每条消息 120 字符填充文本，约 294 B/msg；无敏感数据、无网络、无 LLM
- 命令：`python benchmarks/benchmark_telegram_large_export.py --messages N --chats C --payload-chars 120`
- 原始输出：`erc-wheelcheck/telegram-bench.log`（工作区临时目录，非仓库）

## 实测数据

| messages | chats | 文件 MiB | load 峰值 MiB | 全程峰值 MiB | 峰值/文件 | 总耗时 s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1 | 0.28 | 1.02 | 1.93 | 6.99× | 0.046 |
| 10,000 | 1 | 2.78 | 9.95 | 19.29 | 6.93× | 0.351 |
| 50,000 | 1 | 14.0 | 49.77 | 95.93 | 6.85× | 1.70 |
| 100,000 | 1 | 28.02 | 99.47 | 191.69 | 6.84× | 3.35 |
| 200,000 | 1 | 56.25 | 199.24 | 383.61 | 6.82× | 7.08 |
| 100,000 | 10 | 28.02 | 99.52 | 192.16 | 6.86× | 3.45 |

结论：峰值内存与消息数**线性**相关，放大倍数稳定在 6.82–6.99×；chat 数量不影响
内存模型（100k 单 chat 191.69 vs 10 chat 192.16，差异在噪声内）。

## 内存分解（@100k 消息）

| 组成 | MiB | 占全程峰值 |
| --- | ---: | ---: |
| `json.load` 对象树驻留（`load_resident`） | 71.4 | 37.4% |
| 归一化输出列表净增（`normalize_resident − load_resident`） | 119.5 | 62.6% |
| 全程峰值 | 190.9 | 100% |

**这是决定性的数字**：峰值的大头（~63%）不是 `json.load` 读入，而是 `_normalize_chat`
构造的全量 `output` 列表。因为 `parse()` 的契约是 `list[dict]`（全量返回），这份输出
必须整体驻留。把 `json.load` 换成流式解析器（如 ijson）只能消掉对象树那 ~37%，
且会引入新依赖、改变 malformed/truncated 的错误语义、破坏 `eof_reached` 的完整性判定；
净降幅约 38%，量级不变。

## 线性外推（合成数据基线，偏乐观）

| 消息数 | 文件 | 全程峰值 |
| ---: | ---: | ---: |
| 100,000 | 29 MB | 192 MiB |
| 500,000 | 147 MB | 959 MiB |
| 1,000,000 | 294 MB | 1.87 GiB |
| 2,000,000 | 588 MB | 3.74 GiB |
| 5,000,000 | 1.47 GB | 9.36 GiB |

真实 Telegram 导出的单条消息常含富文本实体、转发、附件元数据，体积大于合成基线，
因此同样消息数下峰值会**更高**——上表是乐观下界，不是上界。

## 诚实边界

- `tracemalloc` 只计 Python 分配；实际进程 RSS 高于此值（原生解释器、编码缓冲等）。
- 基准用 3.13，非用户本地 3.15；只测单进程 `parse()`，未计入 server 缓存层叠加。
- 合成数据单条偏小，外推偏乐观；未测超大单条附件消息的内存尖峰。
- 本次**未修改解析器代码**，只新增基准脚本，产出数据与决策依据。

## 待决策

见 [`telegram-large-file-decision.md`](../telegram-large-file-decision.md)。
方向：显式文件大小上限（fail-closed）vs 流式解析，或两者组合。由用户拍板。
