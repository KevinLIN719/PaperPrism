# StudyOne Phase 1 · M1 后端接口契约与验收清单

> **依据**：[studyone-phase1-design.md](studyone-phase1-design.md)（v0.2 双方签收）  
> **M1 负责人**：Codex Core（串行持有 `server.py` 及后端模块至 M1 验收通过）  
> **M2/M3 消费方**：Gemini Lead（基于本契约对接首页、壳层、设置中心与三工作区前端）  
> **红线**：不修改/删除/原地迁移旧 `papers/`、`store/*.json`、`store/ocr-*`、`store/layout-cdla-v1`、`docs/tutor/`、`docs/learning/`、`.env`、`settings.json`；不并发修改前端业务文件。

---

## 1. 工作区枚举、静态路由与首页汇总

- 合法工作区枚举：`WorkspaceId = "literature" | "books" | "code"`。
- 路由解析白名单工作区后生成不可变 `WorkspaceContext`，显式透传给文件、存储、缓存和任务层；路径与请求体工作区声明冲突时返回 `400`。

### 1.1 页面静态路由（向后兼容平滑切换）
- `GET /`、`GET /index.html`：若 `web/index.html` 存在则伺服 `web/index.html`，否则回退 `web/reader.html`（确保 M1 单独验收时旧入口不破）。
- `GET /literature`、`GET /books`：伺服 `web/reader.html`。
- `GET /code`：若 `web/code.html` 存在则伺服 `web/code.html`，否则回退 `web/study.html`。
- `GET /reader.html`、`GET /study.html`：保持原样兼容。

### 1.2 健康检查与首页只读汇总
- `GET /api/health`：保留全部旧字段（`ok`, `demo`, `usd_cny`, `llm`, `zhihu`），增量返回：
  ```json
  {
    "brand": "StudyOne",
    "workspaces": ["literature", "books", "code"],
    "vision": {"channel": "api", "model": "", "ready": false},
    "config_revision": "rev-..."
  }
  ```
- `GET /api/workspaces/summary`：返回三区只读摘要与脱敏任务计数（不泄露私密正文）：
  ```json
  {
    "workspaces": {
      "literature": {"doc_count": 0, "recent": [], "tasks": {"queued": 0, "running": 0, "failed": 0}},
      "books": {"doc_count": 0, "recent": [], "tasks": {"queued": 0, "running": 0, "failed": 0}},
      "code": {"course_count": 1, "active_sessions": 0, "recent": [], "tasks": {"queued": 0, "running": 0, "failed": 0}}
    },
    "legacy": {"available": true, "pdf_count": 0, "store_count": 0}
  }
  ```

---

## 2. 旧库只读预览与显式复制导入（Copy-on-Import）

旧 `papers/` 与 `store/*.json` 严禁走写入型 `/api/open`，仅通过以下只读发现与显式复制导入接口访问：

- `GET /api/legacy/library`：只读扫描旧 `papers/` 与 `store/*.json`，返回：
  ```json
  {
    "items": [
      {
        "legacy_path": "papers/attention_1706.03762.pdf",
        "name": "attention_1706.03762.pdf",
        "kb": 2163,
        "sha": "<64-hex>",
        "has_record": true,
        "pages": 15,
        "notes": 2,
        "asks": 1,
        "annots": 40,
        "suggested_workspace": "literature",
        "imported_in": ["literature"]
      }
    ]
  }
  ```
- `GET /api/legacy/preview?path=<legacy_path>`：只读返回脱敏元信息与摘要概览，不写任何磁盘状态。
- `POST /api/workspaces/<ws>/import-legacy`（`<ws>` 仅限 `literature` | `books`）：
  - Request：`{"legacy_path": "papers/..."}` 或 `{"legacy_paths": ["papers/..."]}`
  - 行为：在目标工作区暂存 PDF → 校验完整 SHA-256 与旧 JSON 的 `sha` 归属 → 重绑定目标区路径与新 `doc_generation` → 原子发布；同 SHA 重复导入幂等返回已存在文档并保留目标区导入后新增笔记。
  - Response：`{"results": [{"legacy_path": "...", "doc_id": "...", "sha": "...", "generation": 1, "already_exists": false, "name": "..."}]}`

---

## 3. 文献 & 书籍工作区接口（`<ws>` ∈ `{literature, books}`）

物理目录隔离：`data/workspaces/<ws>/files/` 与 `store/workspaces/<ws>/`。
底层预计算缓存（`store/ocr-*`、`store/layout-cdla-v1`）：仅在验证当前工作区拥有该文档后由引擎按 SHA + 版本只读复用；新生成缓存按工作区目录独立写入。

- `GET /api/workspaces/<ws>/documents`：返回该区独立文档列表（含 `doc_id`, `sha`, `generation`, `name`, `path`, `kb`, `updated`, `cached`, `book_progress`）。
- `POST /api/workspaces/<ws>/upload`：沿用严格 PDF 校验与原子发布，返回 `{doc_id, sha, generation, name, path, kb}`。
- `GET /api/workspaces/<ws>/pdf/<doc_id>`：按区内 `doc_id` 解析并校验规范化根目录归属后输出 PDF 流。
- 工作区业务接口（均校验 `doc_id` 或区内 `path` 归属，冲突 `workspace` 声明返回 `400`）：
  - `POST /api/workspaces/<ws>/open`
  - `POST /api/workspaces/<ws>/store`（`books` 区增量支持持久化 `book_progress`）
  - `POST /api/workspaces/<ws>/parse`
  - `POST /api/workspaces/<ws>/jump1`、`annotate`、`ask`、`ask-check`、`claim-check`、`explain`
  - `POST /api/workspaces/<ws>/figure`、`figure-catalogue`、`table-read`、`table-region`、`equation-read`
  - `POST /api/workspaces/<ws>/repro`、`compare`、`zhihu`、`delete`、`export-notes`
- **旧论文 API 固定委托 `literature` 区**：保留全部既有 `/api/*` 与 `/pdf/*` 路径并固定委托 `literature` 区同一业务服务，确保无双份状态且存量测试（含对 `server.PAPERS_DIR` / `store.STORE_DIR` 的测试隔离补丁）100% 兼容。
- **`study_mcp.py`**：明确绑定 `literature` 区（或显式只读工具区分），不跨区暴露。

---

## 4. 代码框架工作区与 Tutor 持久化接口（`code`）

第一阶段 `docs/tutor/` 与 `docs/learning/` 严格 100% 只读；所有练习状态按 `(course_id, topic_id, session_id)` 落盘至 `store/workspaces/code/`。

- `GET /api/workspaces/code/courses`：扫描 `docs/tutor/modules/*/*.md` 及 `docs/learning/`（`LEARNING_PATH.md`, `TECH_TREE.md`, `SKILL_MATRIX.md`），返回课程元数据、批准源码定位清单、该区会话列表摘要及 `config_revision`。
- `GET /api/workspaces/code/source?course=<id>&ref=<path:start-end>`：仅允许课程声明的批准源码范围；校验规范化路径、解析符号链接/Windows junction 后的仓库归属、行号与字节上限；返回 `{path, start, end, lines, content_sha, stale}`。
- `GET /api/workspaces/code/sessions?course=<id>`：列出课程/专题独立会话断点（含 `session_id`, `course_id`, `topic_id`, `revision`, `source_version`, `updated_at`, `next_question`, `help_menu`, `review_dates`）。
- `POST /api/workspaces/code/sessions`：创建或保存会话草稿/专题元数据（带乐观 `revision` 冲突校验，终态在落盘成功后发布）。
- `POST /api/workspaces/code/sessions/<session_id>/import-browser`：显式复制导入旧浏览器 `studyprism:*` 练习历史。
- `POST /api/workspaces/code/sessions/<session_id>/chat`：提交 Tutor 辅导任务（返回 `202` + `task_id`，支持游标轮询增量）；入参含 `message`, `help_choice`（区分未选菜单/选择具体帮助项）, `config_revision`。
- `GET /api/workspaces/code/sessions/<session_id>/export-markdown`：按 `docs/tutor/TEMPLATE.md` / `ROLE.md` 格式导出标准 Markdown 断点草稿。
- **旧 `/api/study`（GET/POST）**：固定委托 `code` 区，保留原有返回格式、NDJSON 流式回包与 `provider` 模型标识检查，加独立并发连接上限与写入超时，断连时取消其临时任务。

---

## 5. 后台任务生命周期接口（`workspace_tasks.py`）

- `GET /api/tasks[?workspace=<ws>]`：返回脱敏任务摘要列表（`task_id`, `workspace`, `kind`, `doc_id`, `status`, `progress`, `created_at`, `updated_at`, `error`）。
- `GET /api/tasks/<task_id>[?cursor=<n>]`：短请求查询任务状态、最终结果及 `cursor` 之后的增量输出 `deltas`（支持断连重连）。
- `POST /api/tasks/<task_id>/cancel`：协作取消（App Server 发 `turn/interrupt` + 有限等待，超时或 CLI 回收进程树）。
- **核心不变量**：
  - 按区限制排队与运行数 + 全局子进程上限 + 跨区公平调度；
  - 任务入队冻结 `(workspace, doc_id, doc_generation, config_snapshot)`；
  - 写回存储时在同一临界区原子检查 `not cancelled and current_generation == task.doc_generation`，同文档读-改-写严格序列化；
  - 服务重启后残留未完成任务标为 `interrupted` 并释放配额。

---

## 6. 设置中心与 ChatGPT 订阅（文本 + 视觉）接口（`llm.py` + `subscription.py`）

- `GET /api/settings`：保留全部旧字段含义，增量返回：
  - `vision_provider`（旧配置缺失时默认行为保持 `"api"`）、`vision_provider_source`
  - `text_codex_model`, `text_reasoning_effort`, `vision_codex_model`, `vision_reasoning_effort`
  - `effective_text`: `{channel, model, base, ready}`
  - `effective_vision`: `{channel, inherited, model, base, ready}`
  - `config_revision`
- `POST /api/settings`：
  - **统一限本机（`local_study()`）且 `DEMO=1` 禁止**；加锁序列化并原子替换 `settings.json`。
  - `provider` 为文本唯一持久化字段（若传 `text_provider` 仅作别名映射，冲突返 `400`）；保留三态语义（省略不动 / 空串清除回退 env / 显式值）与知乎密钥清除语义。
- `POST /api/settings/test`：
  - Request：`{"channel": "text" | "vision"}`（缺省 `"text"`）。
  - 按实际生效通道应用本机守卫（“文本 API + 视觉订阅”同样受守卫保护）；`channel == "vision"` 发送内置生成的最小 PNG 测试图验证真实多模态链路。
- `GET /api/settings/subscription/status[?refresh_models=1]`（限本机）：
  - 返回 Codex 可执行文件与版本、ChatGPT 登录状态、App Server 握手状态与（按需刷新）`model/list` 可用模型列表。
- **订阅视觉多模态传输与完成契约**：
  - 订阅守卫与任务执行绑定同一份生效配置快照；
  - App Server 主路径用请求专属临时目录绝对路径 + `localImage`，CLI 用 `--image`（支持时附 `--output-schema`）；校验图数、单图/总字节、真实图片格式与像素上限，保留图文顺序；
  - 每轮视觉响应先确认本轮终态（App Server 核对 `threadId`/`turnId` 与 `completed`，CLI 核对退出码 0 与非空输出）并完成严格 JSON/业务结构校验，全部通过后再适配 `finish_reason="stop"`；
  - `figure.py` 多轮与 `equation_reader.py` 两轮共享统一截止时间（deadline）；无效输出/中断/超时立即终止并禁止写回；失败直接报错，绝不静默回退付费 API。

---

## 7. M1 专属文件归属与验收标准

- **Codex Core M1 专属文件**：`workspace_store.py`（新）、`workspace_tasks.py`（新）、`subscription.py`、`llm.py`、`store.py`、`study.py`、`figure.py`、`figure_check.py`、`equation_reader.py`、`study_mcp.py`、`server.py`（M1 期间串行独占）、后端 `tools/test_*.py`。
- **M1 验收证据要求**：
  1. 变更摘要（文件列表 + 关键接口偏差说明，如有）。
  2. 新增后端专项测试通过：三区隔离、旧库只读与 Copy-on-Import（并发/重复/中断重试/旧库 SHA 未变）、任务配额/取消/代次防串写、Tutor 持久化/并发专题/源码越界拦截/原件只读、`POST /api/settings` 本机守卫与三态语义、文本 API + 视觉订阅守卫、订阅视觉模拟传输异常矩阵（超时/中断/非法 JSON/不回退 API）。
  3. **真实订阅视觉探针验证**：使用生成的最小 PNG 在本机验证 Codex App Server（`localImage`）与 CLI（`--image`）真实可读性及完成契约（记录实测结果或明确限制）。
  4. 存量 Python 测试及前端既有契约测试（`test_studyprism.py`, `test_study.cjs`, `test_zhihu_settings.cjs` 等）回归通过。
