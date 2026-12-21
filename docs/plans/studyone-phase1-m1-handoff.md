# StudyOne M1 交付与前端接入

以 [M1 接口契约](studyone-phase1-m1-contract.md) 为基准。M1 后端在当前工作区交付，前端从 M2/M3 开始接入。

| 范围 | 实现 |
|---|---|
| 文档、旧库和路由 | `workspace_store.py`、`store.py`、`server.py` |
| 后台任务、取消和文档代次 | `workspace_tasks.py`、`workspace_store.py`、`server.py` |
| Tutor 会话、课程源码和 MCP | `study.py`、`study_mcp.py`、`server.py` |
| 设置、文本与视觉传输和核验 | `llm.py`、`subscription.py`、`figure.py`、`figure_check.py`、`equation_reader.py`、`requirements.txt` |
| 定向验证 | `tools/test_studyone_m1.py` |

## 接入细节

- 文献和书籍前端使用各自的 `/api/workspaces/<ws>/...`。旧论文入口固定委托文献区。旧库元数据与摘要通过 `/api/legacy/library`、`/api/legacy/preview?path=...` 读取。旧库 PDF 只读文件流使用 `/api/legacy/pdf?path=...`。显式导入成功后使用新 `doc_id` 打开或编辑。
- 文档业务接口默认返回原有同步响应。支持后台执行的文档接口在 JSON 请求里传 `"async": true` 后返回 `202` 和 `task_id`。代码区新 Tutor 聊天始终返回 `202`。轮询 `GET /api/tasks/<task_id>?workspace=<ws>&cursor=<n>`，沿用返回的 `cursor`。取消走 `POST /api/tasks/<task_id>/cancel?workspace=<ws>`。
- Tutor 会话保存带 `revision`，冲突返回 `409`。聊天带最新的 `config_revision`。帮助选项用 `help_choice` 传从 1 开始的菜单序号，直接回答时省略。读取源码时可以把上次的 `content_sha` 一并传给 source 接口以判断变化。
- 旧 `settings.json` 作为只读配置来源。界面写入新的 `store/workspaces/settings.json`，现有保存值随首次显式保存继承。视觉依赖 Pillow 校验 PNG、JPEG、WebP 的实际类型与像素尺寸，PDF 引擎仍沿用 PyMuPDF。

## 验收范围

临时库测试覆盖三区路由隔离、旧库摘要一致、并发和可重试导入、文档代次、任务取消及重启状态、Tutor 恢复，以及设置本机限制和订阅异常。Windows 本机的 Codex CLI 0.175.0 已用生成 PNG 验证 App Server `localImage` 与 CLI `--image` 两条链路，结构化答案都通过。代表性论文与扫描教材的产品级对照及真实订阅图表、公式业务链路仍按 M4 验收。

- Python 全量回归通过 336 项。最终的图片校验和跨站请求守卫调整后，M1、旧 Tutor、论文对比和导出定向回归通过 24 项。
- 前端全部 39 个测试脚本通过，包括旧 Tutor 与知乎设置契约。
