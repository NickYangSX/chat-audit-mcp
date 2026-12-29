# 三份独立实现的复现记录（供核对）

这份记录给出三份独立 Adapter 各自的接入方式、运行步骤和真实输出，供读者逐项核对。

一个必须先说清的点：

**库自检的标准命令不等于三份实现的复现命令。**

```bash
# 不传 adapter：只跑 27 项库自检，输出 PASS 27/27
python -c "from evidence_mcp.conformance import run_standard_suite; r=run_standard_suite(); print(r.summary())"
```

`run_standard_suite()` 在不传 adapter 时只跑 27 项；要得到 32/32，必须把 Adapter 传进去：`run_standard_suite(adapter, request)`。下面三份实现都是这么跑的。

## 32 项检查的准确构成

源码位置：`packages/evidence-mcp/src/evidence_mcp/conformance.py`（冻结版本，自 tag `evidence-mcp-v0.1.0` / `v0.5.0` 起未改动）。

| 轨道          |     项数 | case id                                | 用什么数据       |
| ----------- | -----: | -------------------------------------- | ----------- |
| gate        |      8 | G01, G02, G03, G04, G05, G06, G07, G09 | 合成 bundle   |
| terminal    |      2 | G10, G11                               | 合成 bundle   |
| coverage    |      5 | C01, C02, C03, C04, G08                | 合成 bundle   |
| metamorphic |     12 | M01×5, M02×6, M03×1                    | 合成 bundle   |
| **库自检小计**   | **27** | —                                      | 与适配器无关      |
| adapter     |      5 | A01, A02, A03, A04, A05                | **实际调用适配器** |
| **合计**      | **32** | —                                      | —           |

adapter 的 5 项检查的是结构：协议形状、返回类型、序列化往返、`None` 保留、`assess()` 合法。**没有一项检查门值是否真实反映数据源。** 这就是第二份实现指出的边界。

## 实现 1（Codex · MemoryLogAdapter）

- 文件：`test1_codex_adapter.py`
- 数据源：模块内的不可变单条快照
- 请求：文件内自建 `EvidenceRequest(2026-01-01 .. 2026-02-01)`
- 接入：`main()` 里 `adapter = MemoryLogAdapter()`，`run_standard_suite(adapter, request)`

```bash
python test1_codex_adapter.py
```

真实输出：

```text
PASS 32/32 checks (suite 0.1.0)
report.ok: True
```

## 实现 2（DeepSeek · ToyLogAdapter）

- 文件：`test2_deepseek_adapter.py`（导入名 `toy_adapter`）+ `test2_deepseek_run_suite.py`
- 数据源：`build_toy_records()` 生成的连续 id 日志，带声明覆盖窗口
- 请求：`default_request()`（2026-01-01 .. 2026-02-01）
- 接入：`ToyLogAdapter(records, source_declared_start=..., source_declared_end=...)`，`run_standard_suite(adapter, request)`

归档目录里的文件名和脚本内的 import 名不一致，直接跑会 `ImportError`。脚本 `test2_deepseek_run_suite.py` 里写的是 `from toy_adapter import ...`，而适配器归档名是 `test2_deepseek_adapter.py`。按下面三步跑（先把适配器复制成脚本期待的导入名）：

```bash
cp test2_deepseek_adapter.py toy_adapter.py
python test2_deepseek_run_suite.py
```

（`evidence_mcp` 若未从 PyPI 安装，同样可用 `PYTHONPATH` 指向 `packages/evidence-mcp/src`。）

真实输出（节选）：

```text
report.ok: True
PASS 32/32 checks (suite 0.1.0)
failures: (none)

adapter 轨道逐项：
A01_PROTOCOL_SHAPE           passed=True
A02_COLLECT_RETURNS_BUNDLE   passed=True
A03_SERIALIZATION_ROUNDTRIP  passed=True
A04_UNKNOWN_PRESERVED        passed=True
A05_ASSESS_VALID             passed=True

check_adapter_contract(adapter, request):
PASS 5/5 checks (suite 0.1.0)
```

这份实现还实现了覆盖证明：用 id 连续性 + 源声明窗口判定 `scope_coverage_proven`，窗口外零命中返回 `scope=False`，不会误判成 ABSENT。

## 实现 3（Codex · MemorySnapshotAdapter）

- 文件：`test3_codex_adapter.py`
- 数据源：固定合成事件快照（3 条，跨 2026-01 至 2026-06）
- 请求：文件内自建 `EvidenceRequest(2026-01-01 .. 2026-02-01)`
- 接入：`main()` 里 `adapter = MemorySnapshotAdapter()`，`run_standard_suite(adapter, request)`，失败则 `SystemExit(1)`

```bash
python test3_codex_adapter.py
```

真实输出：

```text
PASS 32/32 checks (suite 0.1.0)
```

## 环境说明

三份复现用的是 `evidence-mcp 0.1.0`。核对时若未从 PyPI 安装，也可把源码目录 `packages/evidence-mcp/src` 加入 `PYTHONPATH`，两种方式结果一致。三份 Adapter 只 import `evidence_mcp` 公共 API，未访问项目仓库源码。

## 一句话结论

三份独立实现各自传入 Adapter 后均通过 32/32；32 项里 27 项是库自检、5 项是结构检查，0 项验证门值语义诚实。不传 adapter 的库自检命令输出是 27/27，不能用来复现 32/32。
