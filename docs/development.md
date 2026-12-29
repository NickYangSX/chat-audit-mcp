# 开发与测试

CI 使用 `pytest` 作为正式测试入口（契约、一致性与确定性测试均在 pytest 下执行）。`evidence-mcp` 已发布到 PyPI，安装主包时会自动带出；从本地检出开发时：

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q
cd packages/evidence-mcp && python -m pytest tests -q
```

若只需跑标准库 `unittest` 口径，也可以执行 `python -m unittest discover tests`（两套口径的测试数量不可直接比较）。测试集合包含信任闸门负向/诚实回归测试（契约不变量 I1–I11）、带外确认证明链、多源画像、解析器一致性、ERC 判定与收据，以及双语不可删断言、真子进程 stdio 握手和软启动测试。

当前工作区核对的 pytest 结果：主包 **372 passed + 71 subtests**、子包 **197 passed + 55 subtests**、`validation/` **160 passed**（合计 729 passed + 126 subtests）。历史记录与对应原始输出见[测试记录索引](test-records/README.md)。

`validation/` 下的 Stage 4 协议验证不属于任何发布包。运行前安装验证依赖和本地协议包：

```bash
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pip install hypothesis pydantic jsonschema
python -m pytest validation/ -q
```

合成测试夹具覆盖 QQ CSV/JSON/JSONL、Telegram JSON 自动识别与多会话、歧义格式、截断文件、坏行、重复 ID、按会话的时间覆盖不足、分页续读和结果截断。
