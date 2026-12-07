# 真实数据端到端切片 — 2026-12-07 — v0.4.0 基线

## 目的

把上一轮"手写五门布尔值 + 手写 witness"的垂直切片升级为**真实数据驱动**：
用合成聊天导出文件走通 `解析器 → 固定快照 → Declaration/Evidence → 判定 → 收据`，
重点验证两件事：

1. 覆盖与查询完整性的判定依据**确实可追溯**到解析器的具名扫描字段；
2. 来源声明 `completeness_basis` **绝不被当作已验证事实**。

## 环境

- Python：WorkBuddy 自带 3.13.12（`C:/Users/35742/.workbuddy/binaries/python/versions/3.13.12/python.exe`）
- 工作目录：仓库根；无网络、无 LLM、无第三方依赖（仅标准库 + 两个本地包）
- 输入夹具：`tests/fixtures/qq_export.synthetic.csv`

## 新增文件

- `examples/erc_real_data_slice.py` — 可运行端到端切片（exit 0）
- `tests/test_erc_real_data_slice.py` — 6 条回归锁测试
- `docs/erc-delivery-decision.md` — 交付方式决策分析（待用户拍板，非代码）

## 实测结果

### 可运行切片

```
python examples/erc_real_data_slice.py
EXIT=0
```

```
扫描事实 : records_scanned=7 parse_errors=1 eof_reached=True
错误分类 : {'in_scope_parse_errors': 0, 'out_of_scope_parse_errors': 0,
            'scope_unknown_parse_errors': 1} → relevant_errors=1
覆盖事实 : observed_covers=True declared_covers=True proven=True
来源声明 : completeness_basis='parse_error_before_file_end' (category=record_errors)
适配结果 : coverage=declared_only query=truncated
basis_refs: scan://snap-real-data-slice/eof_reached, .../observed_time_range,
            .../parse_errors, .../records_scanned
降级原因 : QUERY_TRUNCATED, COVERAGE_NOT_PROVEN
见证条数 : 2
EXISTS  overall=satisfied     verify=True  replay=match
ABSENT  overall=indeterminate verify=True  replay=match
```

解析器 stderr（夹具故意制造的两条告警，符合预期）：
```
qq_csv record_index=4; physical_line=5: duplicate native message ID; using a row-scoped ID
qq_csv record_index=5; physical_line=6: timestamp could not be parsed
```

### 测试

```
python -m unittest tests.test_erc_real_data_slice -v
Ran 6 tests in 0.013s — OK

python -m unittest discover -s tests/erc -t . -p "test_*.py"
Ran 95 tests in 0.012s — OK   （独立包零依赖未被破坏）

python -m unittest discover -s tests -t . -p "test_erc_real_data_slice.py"
Ran 6 tests in 0.012s — OK    （discover 能发现新测试）
```

## 锁定的不变量

- **可追溯**：`basis_refs` 逐条指向 `scan://<snap>/{eof_reached,observed_time_range,
  parse_errors,records_scanned}`；`CoverageBasis.parse_errors` 等于真实扫描计数 1、
  `pagination_exhausted` 等于真实 `eof_reached=True`，未被静默改成 0。
- **来源声明不当事实**：`completeness_basis == "parse_error_before_file_end"`（完整语义标签）
  只被原样记录进 `QueryVerification.reason`；因 1 条解析错误，类别为 `record_errors`，
  覆盖为 `DECLARED_ONLY`、查询为 `TRUNCATED`、`verified_range=None`。
- **判定分叉**：同一快照，EXISTS 命中真实消息文本 → `satisfied`；ABSENT 因覆盖/
  查询未证 → `indeterminate`；两分支 `verify.valid=True`、`replay=MATCH`。
- **证据来自真实消息**：2 条见证的 quote/claim/match 都取自解析出的"合成消息甲/乙"，
  `claim_source.field_path` 指回 `messages[i].text`；重复原生 ID 行被排除，不作见证。

## 诚实边界

- 切片证明的是"判定依据在协议内可追溯"，**不证明**导出文件未被篡改或来源真实；
  `input_digest` 不是签名。
- 没有网络、没有 LLM、没有人类批准参与；收据不证明真人同意任何步骤。
- 新测试放在主项目 `tests/`，因切片跨两个包（解析器 + ERC），属集成层；ERC 分层
  测试须保持对解析器的零依赖（本次 95 条全绿证实未破坏）。

## 全量套件说明

本轮只跑了目标测试与 ERC 分层，未跑全量。助手侧 Python 3.13 缺 `mcp` 依赖，
全量套件中依赖 `mcp` 的 server/handshake/CLI 测试会 `ModuleNotFoundError` —— 这是
环境缺口非回归。权威全量基线仍以用户本地 Python 3.15 的 390 OK 为准；新增 6 条
测试后，用户本地预期为 396。
