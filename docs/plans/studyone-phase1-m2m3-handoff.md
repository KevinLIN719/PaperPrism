# StudyOne M2 & M3 前端交付与复核说明

以 [总体定稿 v0.2](studyone-phase1-design.md) 与 [M1 交付说明](studyone-phase1-m1-handoff.md) 为基准，M2（品牌首页、统一壳层、全局设置中心、旧库导入 UI）与 M3（文献/书籍/代码三工作区隔离集成与 Tutor 融合）已完成。

## 变更摘要

### 新增文件
| 模块 | 文件 | 说明 |
|---|---|---|
| 品牌首页 (Hub) | `web/index.html`、`web/studyone-home.css`、`web/studyone-home.js` | StudyOne 首页，提供文献阅读 (`/literature`)、技术书籍 (`/books`)、代码框架 (`/code`) 三个平级入口卡片、脱敏统计与最近打开、模型通道健康条及旧库只读发现入口 |
| 统一导航壳层与抽屉 | `web/studyone-shell.css`、`web/studyone-shell.js` | 顶部平级工作区导航、主题切换同步（写 `studyone.theme.v1`，旧键只读兜底）、按区筛选/取消的后台任务抽屉、旧库只读预览与显式 Copy-on-Import 对话框 |
| 全局设置中心 | `web/settings-center.css`、`web/settings-center.js` | 文本模型 / 视觉模型（含 `inherit` 与订阅/API 双通道）/ ChatGPT 订阅诊断（含 `model/list` 刷新）/ 知乎与偏好四分组；三态增量保存、`provider` 唯一文本持久化键、文本与视觉双通道真实连接测试 |
| 代码框架学习工作区 | `web/code.html`、`web/studyone-code.css`、`web/studyone-code.js` | 对接 `/api/workspaces/code/*`：多课程与并发专题断点、旧浏览器 `studyprism:*` 显式复制、批准白名单实时源码与 `stale` 检测、帮助菜单 (`help_choice`)、异步 `202` 游标轮询与取消、标准 Markdown 断点导出、`docs/tutor/` 100% 只读 |
| 文献/书籍工作区桥接 | `web/studyone-workspace.js` | 自动识别 `literature` / `books`、路由 20 个文档级 API 至 `/api/workspaces/<ws>/*`、按 `doc_id` 走隔离 PDF 流、注入 `studyone:<ws>:*` 命名空间与顶部 StudyOne 切换器 |
| 前端专项测试 | `tools/test_studyone_m2.cjs`、`tools/test_studyone_m3.cjs` | 覆盖壳层/主题/任务/旧库导入/设置中心双通道/首页/三区隔离/书籍持久化/Tutor 异步与源码检测 |

### 最小增量更新（零后端触碰）
- `web/reader.html`：挂载 `StudyOneWorkspace`、`StudyOneShell`、`StudyOneSettings`；接入隔离文档列表与 `?doc=` 首页直达；`books` 区隐藏论文专属模块（知乎拓展、复现评估、论文目的、论文对比）；保留原 `#setmask` 与 `openSettings/saveSettings` 兼容旧单测。
- `web/book-mode.js`：`books` 区默认启用书籍模式、按 `studyone:books:book:<sha>` 隔离并同步持久化 `book_progress` 至后端。
- `web/reading-editor.js`、`web/reading-position.js`、`web/reading-layout.js`、`web/reading-export.js`：接入 `StudyOneWorkspace` 命名空间与隔离导出路由，独立旧单测环境无缝回退原键。

## 测试与验证证据
- **全量前端测试**：41 / 41 个 `tools/test_*.cjs` 脚本全部通过（含 39 个存量回归 + `test_studyone_m2.cjs` + `test_studyone_m3.cjs`）。
- **核心后端契约回归**：`python -m unittest tools.test_studyone_m1 tools.test_studyprism -v` 12 / 12 项通过。
- **实时服务冒烟**：本地临时端口验证 `/`、`/literature`、`/books`、`/code`、`/api/health`、`/api/workspaces/summary`、`/api/legacy/library`、`/api/workspaces/code/courses` 全部返回 `200` 且契约匹配。
- **数据保护核对**：未触碰任何后端 Python 文件、`papers/`、`store/*.json`、`store/ocr-*`、`store/layout-cdla-v1`、`docs/tutor/`、`docs/learning/`、`.env`、`settings.json`。

## 移交 M4 待复核项
1. Codex Core 对 M2/M3 前端隔离边界、设置中心三态提交与代码区接入进行独立代码审查。
2. 执行全量 Python 回归 + 代表性论文与扫描教材（Craig）解析/表格/定位对照 + 真实 ChatGPT 订阅图表与公式端到端业务核验。
