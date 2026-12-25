# 命令行报告

除了 MCP 工具，还提供一个独立命令行入口，把审计结果渲染成一份**人眼可读、可打印、可转发的 HTML 审计报告**——给 Agent 的 JSON 收据之外，给「人」的凭证。

```bash
# 安装后（或直接运行模块）
chat-audit-report imports/qq-group.csv
python -m chat_audit_mcp.report_cli imports/qq-group.csv
```

报告包含：完整性判定徽章与六项检查逐项结果、请求/声明/观测三层时间覆盖对照、源文件 SHA-256 与独立验证命令、`network = 0` 处理声明，以及完整性的诚实边界说明。默认输出到源文件旁的 `<文件名>.audit.html`，用浏览器打开即可，也可以直接打印成 PDF。

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--start / --end` | 指定审计时间区间（UTC RFC 3339，半开区间） |
| `--coverage-start / --coverage-end` | 声明导出文件的覆盖范围 |
| `--parser` | 指定解析器：`auto`、`mock_csv`、`qq_csv`、`qq_json`、`telegram_json` |
| `--chat-id` | 只审计文件中的某个会话（Telegram 全量导出时有用） |
| `--out` | 输出路径，默认 `<文件名>.audit.html` |

CLI 与 MCP 共用同一套查询、解析和完整性判定逻辑，只是换了呈现方式——判定结果不会因为走 CLI 而不同。
