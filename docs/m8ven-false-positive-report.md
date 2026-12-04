# M8ven 误判报告：内存 SQLite 索引被判定为「写副作用」

> 项目：chat-audit-mcp（https://github.com/NickYangSX/chat-audit-mcp）
> 相关版本：0.1.2（修复前）→ 0.1.3（修复后）
> 相关提交：`da4d5ed3`（SQLite 版）→ `6b4962c`（纯 Python 版）
> 复扫记录：commit `60e956f`，2026-12-03，analyzer 113

---

## 1. 项目背景

chat-audit-mcp 是一个**本地只读**的群聊审计工具：读取用户本地导出的聊天文件（CSV / JSON / JSONL），按时间范围返回消息，并附带完整性、证据等元数据。

它对外暴露两个 MCP 工具，二者都标注为 read-only：

| 工具 | 行为 |
| --- | --- |
| `list_allowed_chats` | 列出文件中的会话，不写任何东西 |
| `get_messages_by_range` | 读取并返回消息，不写任何东西 |

两个工具**从不写磁盘文件、从不发网络请求、从不修改任何外部状态**。

## 2. 被误判的原始代码

为了高效地按 `(chat_id, timestamp)` 做范围查询，早期版本使用了一个 **SQLite `:memory:` 内存库**来构建「仅元数据」的字节偏移索引——只存 `record_index / chat_id / timestamp / byte_offset / message_id / id_kind`，**从不保存消息文本**。

```python
def _build_offset_index_cache_entry(*, binding, source_hash, parser, path):
    """Build a metadata-only SQLite index in RAM; never retain message text."""
    connection = sqlite3.connect(":memory:", check_same_thread=False)   # 内存库，非磁盘
    try:
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute(
            """CREATE TABLE source_records (          # ← line 609，被误判的触发点
                record_index INTEGER PRIMARY KEY,
                chat_id TEXT NOT NULL,
                timestamp_us INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                byte_offset INTEGER NOT NULL,
                message_id TEXT NOT NULL,
                id_kind TEXT NOT NULL
            )"""
        )
        ...
        connection.executemany("INSERT INTO source_records VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
        connection.execute(
            "CREATE INDEX source_records_by_scope "
            "ON source_records(chat_id, timestamp_us, record_index)"
        )
        connection.commit()
    ...
    return _put_cached_source(..., indexed_db=connection)
```

关键在第 2 行：`sqlite3.connect(":memory:")`——这是**进程内内存库，从不落盘，进程结束即消失**。

## 3. M8ven 的误判

M8ven 的 Tool declarations / annotations 静态检查，追踪了工具 handler 的调用链：

```
list_allowed_chats / get_messages_by_range
  → _load_parsed_source
    → _build_offset_index_cache_entry
      → connection.execute("CREATE TABLE source_records ...")
```

它把 `connection.execute()` 里的 DDL/DML（`CREATE TABLE` / `INSERT` / `CREATE INDEX`）**静态地判定为「写/删/执行」副作用**，于是报告：

1. **Tool annotations 与行为不匹配** —— 工具标注 `read_only_hint=true`，但 handler 里检测到「写」。
2. **Tool description 与 handler 不一致** —— 描述声称 read-only，但 handler 里检测到写。

并给出建议：

> Either remove the `readOnlyHint: true` annotation, or remove the write/delete call from the tool handler.

## 4. 为什么这是误判

1. **这是 `:memory:` 内存库**（`sqlite3.connect(":memory:")`），不是外部持久化存储，不写任何磁盘文件。
2. **对外零副作用**：整个流程是「读源文件 → 在 RAM 里建临时索引 → 查询」，不产生文件系统写操作、不发网络、不改任何外部状态。
3. **语义上就是 read-only**：`CREATE TABLE` / `INSERT` 只是把解析结果暂存进 RAM 当索引用，等价于构建一个 `dict` / `list` 数据结构，而非业务意义上的「写」。
4. **`read_only_hint=true` 是正确且必要的标注**，不应被移除。

## 5. 审查建议的悖论

M8ven 给出的两个选项都不可接受：

- **移除 `readOnlyHint: true`**：会误导 MCP 客户端——一个只读本地文件、返回消息的工具，若被标成「会写」，客户端会因其 destructive 属性而拒绝自动执行，反而制造**更严重的行为误标**。
- **移除写调用**：SQLite 的 DDL 是建内存索引的必要手段，不是可选的业务写逻辑。

## 6. 为迁就误判而做的改动（0.1.3）

我们没有删功能、也没有改动 annotations，而是**把内存索引从 SQLite 整体替换为纯 Python 结构**，彻底消除 `execute() / executemany() / commit()` 的静态模式：

```python
@dataclass(frozen=True)
class OffsetIndex:
    """Read-only in-memory index over one chat's source records."""
    timestamps_us: tuple[int, ...]
    records: tuple[SourceRecordIndex, ...]


def _build_offset_index_cache_entry(*, binding, source_hash, parser, path):
    """Build a metadata-only, read-only index in RAM; never retain message text."""
    grouped: dict[str, list[tuple[int, SourceRecordIndex]]] = {}
    for indexed in parser.iter_indexed_messages(path):
        record = indexed.index
        timestamp_us = _epoch_microseconds(parse_utc(record.timestamp))
        grouped.setdefault(record.chat_id, []).append((timestamp_us, record))

    offset_index_by_chat: dict[str, OffsetIndex] = {}
    for chat_id, dated in grouped.items():
        dated.sort(key=lambda item: (item[0], item[1].record_index))
        offset_index_by_chat[chat_id] = OffsetIndex(
            timestamps_us=tuple(i[0] for i in dated),
            records=tuple(i[1] for i in dated),
        )

    return _put_cached_source(..., offset_index_by_chat=offset_index_by_chat)
```

查询改为 `bisect` 二分查找：

```python
matched_start = bisect_left(index.timestamps_us, start_us)
matched_end   = bisect_left(index.timestamps_us, end_us)
page = list(index.records[matched_start + offset : matched_start + page_end])
```

同时删除了 `import sqlite3`、`import weakref`、`index_lock` 锁，以及 `except sqlite3.Error`。

**代价**：放弃了 SQLite 的复合索引与 SQL 表达力，改为手写排序 + 二分。功能等价、性能相当，但这是**被误判逼出来的绕路**，并非原本的最优技术选型。

## 7. 验证

- 功能正确性：46 项测试全过，全量 128 passed + 24 subtests 零回归。
- M8ven 复扫（commit `60e956f`，analyzer 113，2026-12-03）：`code = 100`，findings `17 pass / 0 warn / 0 fail`，Tool declarations 检查通过。

## 8. 诉求

希望 M8ven 修正其静态分析规则：

**对 `sqlite3.connect(":memory:")`（以及其它内存数据库，如 DuckDB in-memory、pandas DataFrame）上的 DDL/DML，不应判定为「写 / 删 / 执行」副作用；这类操作对外零持久化副作用，语义上仍属 read-only。**

更一般地：判定「写副作用」应区分**持久化写（磁盘 / 网络 / 外部状态）**与**进程内内存操作**，只有前者才构成对 read-only 注解的破坏。
