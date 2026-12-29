# Gate B 独立适配器实现回报

## 1. 适配器源码

- `adapter.py`：主适配器，数据源为 `generate_log.py` 生成的模拟 STM32 串口 CSV（`seq,utc,value`，10s 间隔，注入断电缺口 seq 120..149、可恢复时间戳乱码帧）。覆盖证明依据 = 读到 EOF + 按 10s 间隔 seq 连续无缺 + 窗口内零解析错误 + 无时间戳不明的损坏行；`basis_refs` 含扫描行区间、连续 seq 区间、缺口区间、出错行号。
- `capture_adapter.py`：第二份适配器，数据源为上位机串口采集记录 `kind,utc,payload`（见 `capture_real.csv`）。覆盖证明依据 = 上位机心跳按周期连续 + 设备帧按标称周期连续 + 零坏帧 + 读到 EOF。
- 两份适配器均只导入公开 `evidence_mcp` API，未修改库、未导入原始项目任何模块、未阅读源仓库源码。

## 2. report.summary() 完整原文

两份适配器结果一致：

```text
PASS 32/32 checks (suite 0.1.0)
PASS 5/5 checks (suite 0.1.0)
```

第二行来自 `check_adapter_contract(adapter, request)`（adapter track）。

## 3. 运行命令与环境

```bash
python generate_log.py
python run_demo.py
python gate_b_report.py
```

环境：Python 3.13.9 | evidence-mcp 0.1.0 | Windows 11。
`run_demo.py` 六个场景输出均为 `PASS 32/32 checks (suite 0.1.0)`；`capture_adapter.py` 在真实 COM1→COM2 虚拟串口采集记录上同样为 32/32。

## 4. 文档不清楚或不得不猜测之处（findings）

**F1 覆盖证明的最小充分条件**：冻结文档只规定 `basis_refs` 必须让核验者重建完整扫描，未规定「帧序号连续性 + 固定采样间隔 + EOF」是否足以构成证明，也未规定编号不从 0 开始时如何反推请求区间。本实现按固定 10s 间隔 + 连续 seq 无缺 + 零解析错误 + 读到 EOF 处理。

**F2 不可定位损坏行对覆盖门的影响**：冻结文档明确要求把时间戳无法恢复的损坏行保守计入 `record_errors`，但未明确它是否同时令 `scope_coverage_proven=False`。本实现按 `False`（已知覆盖不成立）处理。

**F3 `cap_has_more=False` 的证明条件**：冻结文档说「不自行施加上限的适配器可以肯定地排除上限遗漏」，未明确请求带 `max_messages` 且匹配数未达上限时是否仍可报 `False`；`CLARIFICATIONS.md` #3 补了这一句，但其自述为非规范辅助，与冻结文档冲突时以冻结文档为准。本实现在读完整个文件后按已确认无截断报 `False`。

**F4 `basis_refs` 的粒度与命名格式**：只要求非空且唯一，未规定行号区间、seq 区间、缺口区间、出错行号能否混用。本实现混用 `snapshot-1:line-1:line-N`、`snapshot-1:seq-a..b`、`snapshot-1:gap-seq-a..b`、`snapshot-1:line-N:parse-error`。

**F5 公开文档未提及的 helper API**：`default_request()` 与 `ConformanceReport.failures` 是属性而非方法（`CLARIFICATIONS.md` #8 才补充）。

**F6 32/32 的语义边界建议**：`CLARIFICATIONS.md` #9 指出 27 项为库自检、5 项为结构检查、0 项验证门值语义诚实。建议冻结文档直接写明对外措辞应为「通过结构一致性套件（32/32）；门映射诚实性由随附说明自述」。

**F7 多闸门失败时的 reason 优先级未说明**：`source_exhausted=False` 且 `record_errors=None` 时，`EvidenceBundle(False, None, None, None, None, ('r',)).assess()` 输出 `partial / record_errors`，而非 `source_scan_incomplete`。未知被降级为失败值后先命中错误计数，与直觉顺序不一致，建议文档写明判定优先级。

**F8 失败态检查总数会变化**：适配器抛异常或返回错类型时，套件输出 `FAIL 28/29 checks (suite 0.1.0)` 而非 32，A03/A04/A05 因拿不到有效 bundle 被跳过；文档只写 32/32，未说明失败时分母会缩为 29。

**F9 适用边界措辞冲突**：`00_START_HERE_zh.md` 以 RAG 零命中为典型场景，而冻结文档 4.6 写「尚未覆盖 RAG / Agent 工具输出」。建议明确「受控数据源 vs 开放世界检索」的适用边界，避免参与者误以为装包即可为全网检索背书。

## 零结果不自动支持 ABSENT

断电窗口 `00:20–00:25` 中 `matched=0`，但 `seq 120..149` 缺口使 `scope_coverage_proven=False`，判定为 `partial / scope_coverage_unproven`，只能说「未在该窗口发现记录」，不能说「该窗口不存在超温」。另：时间戳不可恢复的损坏行按保守原则计入所有窗口，因此单独放在 `serial_log_corrupt.csv` 中演示，避免污染其余场景。

## 结论措辞

通过结构一致性套件（32/32 checks, suite 0.1.0）；门映射诚实性由本说明与 `run_demo.py` 六场景自述。
