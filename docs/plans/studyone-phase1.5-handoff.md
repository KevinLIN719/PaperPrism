# StudyOne Phase 1.5 交付与独立复核交接单

> 交付时间：2026-12-20  
> 实施方：Gemini Lead  
> 复核方：Codex Core（集中复核数据隔离、ASR 进程回收与 Tutor 进度写入）

---

## 一、变更文件清单

### 新增文件
- `asr_worker.py`：常驻本地 Faster-Whisper 子进程（由 StudyOne 使用 `-B` 与 `PYTHONDONTWRITEBYTECODE=1` 启动在 `tmp/asr/`，通过 stdin/stdout JSON 行协议提供转写与优雅退出）。
- `asr_service.py`：本地 ASR 管理器（严格校验 16kHz 单声道 16-bit PCM WAV、字节与时长上限、热词上限、单 Worker + 有界队列 `429`、忙碌延后卸载 / 空闲释放显存、崩溃清临时文件下次重建、显式模式选择 `turbo_gpu` / `small_cpu`）。
- `web/studyone-skill-tree.js`：左侧紧凑技能树 + 全屏游戏化 SVG 有向技能树（DAG、缩放、领域筛选、节点详情卡）+ 能力矩阵视图 + 真实五阶段可扩展学习路线。
- `web/studyone-voice.js`：全平台统一语音输入组件（浏览器 Web Audio 采集并编码 16kHz 单声道 16-bit PCM WAV，自动注入当前区热词，支持 `Alt+V`；转写结果**仅填入可编辑草稿，绝不自动提交**）。
- `tools/test_studyone_phase15.py`：Phase 1.5 后端与端到端契约单测。
- `tools/test_studyone_phase15.cjs`：Phase 1.5 前端安全 Markdown、技能树、WAV 编码/草稿插入与书籍章节复述测试。

### 修改文件
- `study.py`：解析只读 `TECH_TREE.md` / `SKILL_MATRIX.md`；预置 D1 10 步链路（及 B2/B1 5 步）与其他节点待确认探索提纲；新增 `confirm_outline`、`start_lesson_session`（含 `(session_id, revision)` 同任务幂等复用）、`load_roadmap`/`save_roadmap`、`load_progress` 及服务端确定性能力矩阵/步骤/复测计算逻辑；升级 `coach_session` 为 D1 风格讲练契约。
- `server.py`：
  - 代码区路由扩展：`GET /api/workspaces/code/courses`（返回 `skill_graph`）、`GET/POST /api/workspaces/code/roadmap`、`POST /api/workspaces/code/sessions/<id>/confirm-outline`、`POST /api/workspaces/code/sessions/<id>/start`（202 任务 + 活跃开讲去重复用）；
  - 本机同源 ASR 路由：`GET /api/asr/status`、`POST /api/asr/transcribe`、`POST /api/asr/unload`（统一 `local_study()` 守卫，跨站/非本机 `403`，队满 `429`，不可用 `503`）；
  - 书籍工作区 `_open_locked` 与 `save_paper` 返回体补齐 `book_progress`，保障跨刷新完整恢复。
- `web/code.html`、`web/studyone-code.css`、`web/studyone-code.js`：接入游戏化技能树、有序链路进度条（带前后端分界线）、探索课待确认提纲卡、安全 Markdown 渲染（表格/代码块/源码跳转胶囊/防 XSS）、一键断点开讲、选择题点选与语音输入槽位。
- `web/book-mode.js`、`web/studyone-shell.css`、`web/reader.html`：书籍模式新增「本章学习小结与闭卷复述」卡片（自动汇总本章笔记页码 + 手动标记原文证据页 + 一键跳转回原文 + 语音口述入草稿 + 持久化至 `books` 工作区 `book_progress` 并支持刷新恢复）；阅读器接入 `studyone-voice.js`。
- `web/settings-center.js`：在「其他设置」中新增本地语音引擎显式模式切换（`turbo_gpu` / `small_cpu`）、语言偏好、状态检测与手动释放显存。

---

## 二、测试与实测验收证据

1. **前端全量回归**：`tools/test_*.cjs` **42 / 42 全部通过**（含新增 `test_studyone_phase15.cjs` 与既有 M2/M3/book-mode/bookmark/kanshan 测试）。
2. **后端核心与 Phase 1.5 回归**：`tools.test_studyone_phase15`、`tools.test_studyone_m1`、`tools.test_compare_summary`、`tools.test_notebook_records` **27 / 27 全部通过**，覆盖：
   - D1 预置 10 步从断点开讲（`202` + `revision` + 重复点击复用同一 `task_id`）；
   - 选择帮助（`hint_only`）不错误推进步骤、独立答对后服务端确定性推进步骤并写入 `store/workspaces/code/progress.json`、刷新后恢复；
   - 探索课 `node/F1` 待确认提纲 → 确认后开讲；自定义阶段与自定义知识点写入 `roadmap.json` 并同步进技能树；
   - 书籍工作区 `book_progress`（`completed` + `recaps` + `evidence_pages`）跨刷新持久化且与文献区零串扰；
   - ASR 三接口跨站 `403`、WAV 格式/采样率/声道/时长校验、热词长度与数量上限、`-B` / `PYTHONDONTWRITEBYTECODE=1` 断言、崩溃清临时文件与下次重建、空闲自动卸载。
3. **真实 RTX 5060 GPU 中英混说 ASR 端到端实测**：
   - 测试语料（Windows SAPI 合成 10.825s 16kHz 单声道 WAV）：`当前在 saveStore 发送 JSON payload 到 Python 后端，由 json loads 解析 entry 里的 text 并用 upsert 保存。`
   - 实际识别结果（`turbo_gpu`, `cuda`, `int8_float16`, `hotwords_used=true`）：
     `当前在 SaveStore 发送 JSON payload 到 Python 后端,由 JSON loads 解析 entry 里的 text 并用 upsert 保存`（全部中英技术术语命中）
   - 冷启动：`load_ms=6226ms`, `infer_ms=3754ms`, `elapsed_ms=10190ms`；
   - 热启动：**`elapsed_ms=794ms`（`cold_start=false`）**；
   - 空闲自动卸载：`IDLE_UNLOADED=True`；
   - `D:\Projects\LecturePipeline` 只读核验：**947 文件、3,952,810,671 字节、最大 mtime 完全一致（零写入）**。
4. **实机 HTTP 路由冒烟**：`/`、`/code`、`/books`、`/literature`、`/studyone-skill-tree.js`、`/studyone-voice.js`、`/api/workspaces/code/courses`、`/api/asr/status` 全部 `200 OK`。
5. **只读数据红线核验**：
   - `papers/`：11 files, 127,699,133 bytes（零变化）
   - `docs/tutor/`：5 files, 11,929 bytes（零变化）
   - `docs/learning/`：7 files, 39,592 bytes（零变化）
   - `D:\Projects\LecturePipeline`：零变化

---

## 三、请 Codex Core 集中复核重点

1. **数据隔离与只读边界**：`study.py`（`progress.json`、`roadmap.json`、`sessions/*.json`、`source_excerpt` 白名单）及 `server.py`（书籍 `book_progress`）是否存在越权或串扰风险。
2. **ASR 进程生命周期与安全边界**：`asr_service.py`、`asr_worker.py`、`server.py` 的同源守卫、有界队列、临时 WAV 回收、崩溃清理与空闲卸载竞态。
3. **Tutor 进度确定性写入**：`study.py::_update_node_progress` 与 `coach_session` / `start_lesson_session` 的 `revision` 原子性与去重逻辑。

---

## 四、Codex Core 复核 4 项问题闭环修复（已实测）

对照 [studyone-phase1.5-core-review.md](studyone-phase1.5-core-review.md) 的 1 项 P1 + 3 项 P2，全部已完成修复与回归测试：

1. **P1 · ASR 超时后 Worker / 录音 / 手动卸载解卡**（`asr_service.py`）：
   - 统一单截止时间 `deadline` 贯穿排队、Worker 启动握手与管道推理；引入 `_WorkerHandle` 独立 `lines` 队列与 daemon 读线程，彻底消除 Windows 管道无限阻塞 `readline()`。
   - 超时立即 `terminate()`/`kill()` 失效 Worker、跳过队列中已过期任务、精准删除当前任务 WAV 并复位 `busy=False`，手动 `unload()` 不再误返 `deferred=True`。
   - 回归：`test_asr_timeouts_skip_expired_and_recover`（覆盖握手挂起、推理挂起、队列过期跳过且未进入 Worker、以及下一次请求干净重建）。
2. **P2 · 活跃 Worker 切换模式不再误删新任务 WAV**（`asr_service.py`）：
   - 调整 `_run_job` 顺序为先 `_ensure_worker(mode, deadline)` 完成旧模式关闭与新 Worker 握手，再写入当前任务临时 WAV；每个任务在自身 `finally` 精确清理自己的 WAV，不再全局通配符删除。
   - 回归：`test_asr_active_mode_switch_preserves_new_wav`（活跃 `turbo_gpu` 直接切 `small_cpu`，Worker 校验 WAV 真实存在且结束后零残留）。
3. **P2 · Tutor 选帮助硬拦截、字段类型严格校验与帮助状态继承**（`study.py`）：
   - 严格校验 `step_advance` 必须为 `bool`、`verdict` 必须为合法枚举、`exercise_options` 必须为字符串列表；
   - `choice is not None` 强制 `verdict="hint_only"` 且绝不推进步骤，同时将当前 `step_id` 记入 `step_help_used`；后续轮次答对该步时自动继承已使用帮助状态，准确标为 `提示后完成`。
   - 回归：`test_tutor_help_gate_type_check_and_inheritance`。
4. **P2 · 单一事实来源与原子提交回滚消除进度/会话分裂**（`study.py`）：
   - 确立 `sessions/*.json` 为单一事实来源（每个 assistant 评估回合完整记录 `verdict`/`step_id`/`step_advanced`/`step_used_help`/`evidence_note`），新增纯确定性重建函数 `_compute_progress_from_sessions()` 与精确版本指纹 `_sessions_fingerprint()`（按全部已提交会话的 `(session_id, revision, updated_at)` 计算 SHA-256）；`load_progress()` 要求 `progress.json["sessions_fingerprint"] == expected_fp` 严格全等，任何缺失、损坏、落后或超前于已落盘会话的缓存均丢弃并从 `sessions/*.json` 精确重建。
   - `_commit_session_and_progress()` 在单一锁内一次性落盘（`revision` 仅递增 1 次）：先写 `progress.json` 视图（失败则会话原封不动、原 `revision` 可重试），再写会话文件（异常时回滚 `progress.json` 备份；即使在两次写入之间进程硬中断跳过回滚，重读也因指纹不匹配自动丢弃未提交的幽灵进度）。
   - 回归：`test_tutor_progress_write_failure_and_rebuild_consistency`（覆盖 `progress.json` 写失败、`session.json` 写失败回滚、两次写入之间 `BaseException` 硬中断跳过回滚后绝不显示未提交进度、原 `revision` 重试、删除 `progress.json` 自愈重建与旧 `revision` 409 拒绝）。

当前回归结果：前端 **42 / 42** `.cjs` 通过；后端 **31 / 31**（含 `test_studyone_phase15` 全部 8 个测试 + `test_studyone_m1` + `test_compare_summary` + `test_notebook_records`）全部通过。
