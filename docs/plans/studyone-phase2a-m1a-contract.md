# StudyOne Phase 2A-M1a · 后端接口契约与验收清单（已冻结）

> **依据**：[studyone-phase2-course-tutor-design.md](studyone-phase2-course-tutor-design.md)（v0.2.1 双方签收定稿） · [studyone-phase2-core-review.md](studyone-phase2-core-review.md)  
> **M1a 负责人**：Codex Core（串行持有 `server.py` 及下列 M1a 后端模块至 M1a 验收交付）  
> **M2 前端消费方**：Gemini Lead（M1a 实施期间零修改后端及重叠文件）  
> **M1a 边界**：100% 运行于 StudyOne 主 Python 环境，**零依赖 `D:\Projects\LecturePipeline` 虚拟环境**；Mode A 本地视频转录、`course_asr_worker.py`、`course_capture_worker.py`、`gpu_lease.py` 及 Pass B 关键帧视觉补核统一归入 **Phase 2A-M1b**。  
> **红线**：严禁修改、删除或写入 `papers/`、`store/*.json`、`store/workspaces/{literature,books}/`、`docs/tutor/`、`docs/learning/`、`D:\Projects\LecturePipeline`、`D:\CityU\CS2312`、`.env` 与旧根 `settings.json`；不并发修改任何前端文件。

---

## 1. 路由、正向授权根目录设置与同源守卫

### 1.1 页面静态路由
- `GET /learn`：与 `GET /code` 相同，若 `web/code.html` 存在则伺服 `web/code.html`，否则回退 `web/study.html`；`/code` 与其余所有路由行为零变化。

### 1.2 设置扩展（`llm.py` + `/api/settings`）
- `store/workspaces/settings.json` 增量持久化 `authorized_course_roots: list[str]`（缺省 `[]`）。
- `POST /api/settings` 维持**仅本机（`local_study()`）且 `DEMO=1` 禁止**；保留三态语义（省略字段不修改、显式空数组清空、非空数组校验后原子替换）；兼容既有全部 `settings_info()` 字段含义，确保 `tools/test_zhihu_settings.cjs` 与 `tools/test_studyprism.py` 零退化。
- **`authorized_course_roots` 校验硬规则（Windows）**：
  - 每一项必须为已存在的普通目录，且位于**本地固定磁盘盘符**（`GetDriveTypeW == DRIVE_FIXED`）；
  - 拒绝 UNC/网络路径（`\\`、`//`）、设备路径（`\\?\`、`\\.\`）、NTFS 备用数据流（盘符 `:` 外再出现 `:`）；
  - 逐级检查路径组件，拒绝符号链接 / Junction / 重解析点（Reparse Point）；
  - 拒绝项目敏感目录（`.env`、`settings.json`、`store/`、`docs/tutor/`、`docs/learning/`、`data/workspaces/{literature,books}/`）及其祖先误授权风险；
  - 明确拒绝 `D:\Projects\LecturePipeline`（及其子目录）被登记为课程根目录。
- `GET /api/settings` 返回已配置的 `authorized_course_roots`（仅本机受守卫读取）。

### 1.3 安全守卫与显式 `Handler.do_HEAD`
- 所有 `/api/workspaces/code/tracks/*` 路由强制复用 `local_study()` 显式拒绝逻辑（非 `DEMO`、本机回环监听、合法 `Host`）。
- 所有写请求（`POST` / `DELETE`）强制严格同源 `Origin`（若存在则精确匹配 `Host`）与 `Sec-Fetch-Site ∈ {"none", "same-origin"}`（跨站/`same-site` 直接 `403`）。
- 媒体 `GET` / `HEAD`（`/stream`、`/page/<p>`）允许浏览器正常同源 `<video>`/`<img>` 省略 `Origin`，坚决拒绝 `Sec-Fetch-Site` 为 `cross-site`/`same-site`、不匹配 `Origin`、错误 `Host` 或非本机监听（返回 `403`）。
- 在 `Handler` 上**显式实现 `do_HEAD`** 处理 `/api/workspaces/code/tracks/<tid>/assets/<aid>/stream` 与 `.../page/<p>`（返回与 `GET` 完全一致的响应头、零响应体），绝不回落至 `SimpleHTTPRequestHandler.do_HEAD`。

---

## 2. Track 分区与 `release.json` 单指针原子发布（`course_tracks.py`）

### 2.1 存储布局与默认空间兼容
- **内置默认空间 `studyone-code`**：100% 沿用既有 `docs/tutor/`、`docs/learning/` 只读源与 `store/workspaces/code/{roadmap,progress}.json`、`sessions/*.json`（旧会话缺省归属 `track_id="studyone-code"`），确保 `D1/main` 续课、导出、进度重建与存量测试零变化。
- **用户课程空间（`track_id` 匹配 `^[a-z0-9][a-z0-9-]{1,40}$`，保留名 `studyone-code` 不可新建）**：
  - 状态目录：`store/workspaces/code/tracks/<track_id>/`
    - `track.json`（仅存静态元信息：`track_id`、`title`、`summary`、`branch_id`、`created_at`；**不作已发布版本权威源**）
    - `release.json`（**唯一权威发布指针**：单文件 `atomic_json` + `fsync` 替换；含 `release_id`、`graph_path`、`manifest_path`、`published_at`）
    - `releases/<release_id>/graph.json`（不可变结构 DAG 快照：仅存节点与前置依赖边，不冗余存可变学习进度）
    - `releases/<release_id>/manifest.json`（不可变发布清单快照：全部已发布讲次及其 `published_version`、`draft_version`、`framework_path` 映射）
    - `assets.json`（已登记资产清单，详见 §3）
    - `roadmap.json`（本 Track 阶段路线、3 槽位聚焦、自定义顺序）
    - `sessions/*.json`（本 Track 专属会话单一事实来源 SoT）
    - `progress.json`（本 Track 派生进度缓存，含本 Track `sessions_fingerprint`，缺失/损坏/不一致时仅从本 Track `sessions/*.json` 确定性重建）
    - `lectures/<lec_id>/manifest.json`（**仅存草稿/导入元数据与任务状态**，不作已发布权威源）
    - `lectures/<lec_id>/drafts/<draft_version>/framework.json`（草稿快照）
    - `lectures/<lec_id>/published/<published_version>/framework.json`（不可变发布快照）
    - `lectures/<lec_id>/pipeline_state.json`、`transcript.json`、`slides.json`
    - `caches/pages/<asset_version>/...`（按 `asset_version` 键控的 PDF 页图缓存）
  - 上传文件目录：`data/workspaces/code/tracks/<track_id>/uploads/<asset_id>/...`
- **Track API**：
  - `GET /api/workspaces/code/tracks`：始终把 `studyone-code` 排首项，返回各空间脱敏摘要（`track_id`、`title`、`summary`、`builtin`、`lecture_count`、`node_count`、`release_id`、`created_at`）。
  - `POST /api/workspaces/code/tracks`：入参 `{track_id, title, summary?, branch_id?}`；校验正则与保留名，重复 ID 返回 `409`。
- 全局学习路线引用跨 Track 节点统一采用复合身份 `<track_id>::<node_id>`。

### 2.2 版本保留与活跃读者钉扎不变量（签收红线）
- 每次 `confirm-framework` 仅在全部不可变快照落盘并 `fsync` 校验完成后，执行**唯一一次原子替换 `release.json`**；所有读者只从 `release.json` 获取同一代 `graph.json` 与 `manifest.json`。
- **活跃读者与会话版本保留**：
  - **必须保留所有可恢复会话引用的 `release_id` 及 `published_version` 不可变框架快照**；
  - 维护轻量进程内活跃读者引用计数（或读锁），**任何旧版本读者在使用期间绝对不得被清理**；
  - 启动扫描或显式清理仅允许回收**同时满足**以下三条件的孤儿目录：① 不被当前 `release.json` 引用；② 不被该 Track 下任何可恢复 `sessions/*.json` 引用；③ 当前无活跃读者持有。

---

## 3. 正向资产登记、同句柄消费与 HTTP `Range 206` / 流式上传

### 3.1 外部只读资产登记（`assets/link`）与 `resolve_track_asset()`
- `POST /api/workspaces/code/tracks/<tid>/assets/link`：
  - Request：`{"path": "<absolute local path>", "kind": "video" | "pdf" | "transcript", "display_name"?: "..."}`
  - 扩展名白名单：视频 `.mp4/.mkv/.webm/.mov`，课件 `.pdf`，逐字稿 `.md/.txt`。
  - **先打开只读 Windows 文件句柄，再完成全部校验**：
    1. 校验路径组件无重解析点、无 UNC/设备路径/ADS、非敏感项目路径、非 `LecturePipeline` 根，且规范化后**位于当前生效的 `authorized_course_roots` 之内**；
    2. 调用 `GetFileInformationByHandle` 获取 `dwVolumeSerialNumber`、`nFileIndex`、`nFileSize`、`nNumberOfLinks`；
    3. **硬链接拒绝**：若 `nNumberOfLinks > 1`，直接拒绝并返回 **`403`**（`code: "hardlink_rejected"`）；
    4. **同句柄消费**：
       - `pdf` / `transcript`：直接从**该同一只读句柄**读取并复制为 Track 内不可变快照，同时计算全量 SHA-256 作为 `asset_version`；
       - `video`：记录句柄身份（`volume_serial`, `file_index`, `size_bytes`, `mtime_ns`, 头尾快速指纹作为 `asset_version`），并在**该同一只读句柄**上执行纯 Python 标准 MP4 `moov/mvhd/stsd` 解析提取 `duration_s`、`video_codec`、`audio_codec`、`browser_playable`（非 MP4 或无法解析标 `codec: "unknown"`, `browser_playable: null`, `duration_s: null`，**不调用外部 venv**）。
  - 重复登记同一文件（同 Track + 同 `(volume_serial, file_index)` 或上传同 SHA）幂等返回现有资产记录；`assets.json` 全量写入经 `LOCK` + `atomic_json` 序列化原子替换。
  - **脱敏响应**：常规接口仅返回 `{asset_id, track_id, kind, source_type, display_name, size_bytes, asset_version, duration_s, video_codec, audio_codec, browser_playable, status, created_at}`，**严禁泄漏原始本机绝对路径**。
- **运行时统一解析器 `resolve_track_asset(track_id, asset_id)`**：
  - 归属校验：资产必须属于该 `track_id`（跨 Track 一律 `404`）。
  - 若 `source_type == "linked"`（仅外部视频保留外链读取；PDF/逐字稿已存 Track 内快照）：打开只读句柄后复核当前 `authorized_course_roots` 成员资格、`nNumberOfLinks == 1`、句柄身份及头尾快速指纹：
    - 授权根已移除 → `403`（`code: "asset_root_revoked"`）；Track 内已有 PDF/逐字稿/已发布框架等不可变快照仍可只读学习；
    - 外部文件已删除/不可见 → `404`（`code: "asset_missing"`）；
    - 新增硬链接或 `(volume_serial, file_index)` 不一致 → `409`（`code: "asset_identity_changed"`）；
    - 文件大小/mtime/快速指纹变化 → `409`（`code: "asset_changed"`）。

### 3.2 流式上传与资产查询/删除
- `POST /api/workspaces/code/tracks/<tid>/assets/upload`：
  - 二进制原始请求体上传（与 JSON `ingest` 彻底分离），通过请求头传递 `X-Asset-Kind`（`pdf`/`transcript`/`video`）与 URL 编码 `X-Filename`。
  - 强制校验显式数值 `Content-Length`（拒绝 `Transfer-Encoding: chunked`），设 socket 读超时，上传并发上限 = 2；
  - 按 **256 KB chunk** 边读边写临时文件并计数，严禁整包读入内存：
    - 单文件上限：PDF ≤ **100 MB**、逐字稿 ≤ **20 MB**、上传视频 ≤ **2 GB**；
    - 单 Track 磁盘配额：≤ **5 GB**；
  - 完整校验魔数/格式（PDF 用 PyMuPDF 打开核验未损坏无密码；逐字稿 UTF-8 校验；视频纯 Python MP4 探测）并计算 `asset_version` 后才原子发布至 `data/workspaces/code/tracks/<tid>/uploads/<asset_id>/` 与 `assets.json`；任何异常或断连立即删除临时文件。
- `GET /api/workspaces/code/tracks/<tid>/assets`：返回脱敏资产列表。
- `DELETE /api/workspaces/code/tracks/<tid>/assets/<aid>`：`linked` 仅注销元数据（**绝不触碰外部源文件**）；`upload` 移除 StudyOne 自有副本。

### 3.3 HTTP `Range 206` / `HEAD` 视频流与课件页渲染
- `GET/HEAD /api/workspaces/code/tracks/<tid>/assets/<aid>/stream`：
  - 独立流式读取并发上限 = **6**（超限返回 `429`）；
  - 直接从 `resolve_track_asset()` 返回的**同一已校验只读句柄**按 **256 KB chunk** 写出（**严禁复用整文件读入的 `send_file()`**）；
  - 字节范围契约：
    - 无 `Range` → `200 OK`、`Accept-Ranges: bytes`、`Content-Length: <total>`、完整流；
    - 合法单段 `Range`（`bytes=a-b`、`bytes=a-`、`bytes=-n`）→ `206 Partial Content`、`Content-Range: bytes <start>-<end>/<total>`、精确 `Content-Length`；
    - 语法合法但越界的单段 `Range` → `416 Range Not Satisfiable`、`Content-Range: bytes */<total>`；
    - 畸形或多段 `Range` → 按 RFC 9110 确定性回退 `200 OK` 完整流；
    - `HEAD` → 返回与 `GET` 完全一致的响应头且零响应体；
    - 客户端断连（`BrokenPipeError`/`ConnectionResetError`）静默收尾并确保关闭句柄。
- `GET/HEAD /api/workspaces/code/tracks/<tid>/assets/<aid>/page/<p>[?format=png|text&dpi=150]`：
  - 仅消费 Track 内 PDF 不可变快照；`p` 为 1-indexed 物理页序；`dpi` 限制在 `[72, 240]`；PNG 按 `(asset_version, p, dpi)` 缓存于 `caches/pages/`。

---

## 4. 非阻塞 `CourseIngestManager` 与 Mode B / C 流水线（`course_ingest.py`）

### 4.1 独立于交互 `TaskPool` 的调度队列
- **保留 `workspace_tasks.py` 现有交互 `TaskPool` 与容量完全不变**，确保长时导入绝不阻塞日常 Tutor 对话。
- 新增 `CourseIngestManager`：
  - 独立并发 = **1**、有界队列 = **4**（队满返回 `429`）；
  - 同一 `(track_id, lec_id)` 强制**单活执行**，维护单调递增 `run_generation`；
  - `retry` 接收幂等 `retry_token`，仅在上一 `run_generation` 完全退出隔离后允许启动新运行；
  - 服务启动时自动扫描残留 `queued`/`running` 状态标为 `interrupted` 并清理未发布的孤儿临时文件；
  - 后台模型调用冻结入队时 `config_revision` 与生效通道快照，设独立超时；订阅通道失败直接暂停并报错，**严禁静默回退付费 API**。

### 4.2 讲次构建、状态与发布接口
- `POST /api/workspaces/code/tracks/<tid>/lectures/ingest`：
  - JSON 入参：`{"lec_id"?: "...", "title": "...", "mode": "transcript_slides" | "slides_only", "pdf_asset_id": "...", "page_range"?: [start, end], "transcript_asset_id"?: "...", "video_asset_id"?: "...", "enable_pass_b"?: true}`；
  - 若 `mode == "video_slides"`（Mode A），M1a 明确返回 **`501`**（`code: "deferred_to_m1b"`，说明本地视频转录随 Phase 2A-M1b 上线）；
  - `enable_pass_b` 仅记录意图，M1a 固定执行 `pass_b_status: "deferred_to_m1b"`（传入 `false` 时记录 `"disabled"`）；
  - 返回 **`202 Accepted`** + `{track_id, lec_id, run_generation, status, pass_b_status}`。
- `GET /api/workspaces/code/tracks/<tid>/lectures`：列出空间下全部讲次（草稿状态、当前已发布版本、配对状态、`pass_b_status`）。
- `GET /api/workspaces/code/tracks/<tid>/lectures/<lid>/status`：Stage/窗口级细粒度进度、各窗口状态、失败原因、配对结果及是否可 `retry`。
- `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/cancel`：协作取消当前 `run_generation`（保留已完成且原子提交的窗口检查点）。
- `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/retry`：入参 `{"retry_token": "..."}`，仅重跑失败/未完成窗口与下游未生效阶段。
- `GET /api/workspaces/code/tracks/<tid>/lectures/<lid>/framework[?version=<ver>|draft]`：返回草稿或已发布版本的知识点节点、微步骤、前置边、考核提示卡、`verify_points`、结构化证据摘要与练习题（参考答案含于管理预览接口，授课接口按 §5.3 分阶段披露）。
- `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/confirm-framework`：
  - 入参：`{"expected_draft_version": "...", "nodes"?: [...], "edges"?: [...], "stage_id"?: "..."}`；
  - 校验 `expected_draft_version`（同版本已发布则幂等返回 `200` + `already_published: true`，不匹配返回 `409`）；
  - 校验节点 ID 合法唯一、前置边存在且整个 Track DAG 无环（成环返回 `400`）；
  - 先写入并 `fsync` 不可变框架/图/清单快照，最后**单次原子替换 `release.json`**（§2.2），返回新 `release_id` 与 `published_version`。

### 4.3 Mode B 逐字稿解析、配对校验与分窗检查点
- **逐字稿解析（对齐 `D:\CityU\CS2312\AI_Ready\CS2312_Lecture01.md` 格式）**：
  - 识别头部 `原始 PDF 文件名：...` 与 `材料时间范围：HH:MM:SS–HH:MM:SS`；
  - 识别分段标题 `## HH:MM:SS–HH:MM:SS · (人工指定|推测对应) PDF 第 N 页 ...` 及 `未匹配`，保留 `page_source: "manual" | "inferred" | "none"`（明确区分推测页码与人工/核实引用）；
  - 识别行 `[HH:MM:SS] <text> <!-- segment_id=<id> -->`，构建规范化 `transcript.json`。
- **配对校验 `pairing_status`**：
  - 对照绑定 PDF 文件名/总页数及绑定录像的 MP4 探测时长（允许合理容差如 ±15 秒或 2%）；
  - 输出 `matched` / `duration_mismatch` / `pdf_name_mismatch` / `unverified` 及详细说明（`pairing_notes`）。
- **分窗检查点与原子提交**：
  - 复用 `m1_parse.py` 提取课件 `page_range` 文本与标题；按 8–15 分钟切分主题窗口（过滤休息/寒暄段）；
  - 检查点键包含 `(asset_version_pdf, asset_version_transcript, page_range, window_id, config_revision, generator_version)`；
  - **先原子落盘可验证窗口/阶段产物并 `fsync`，再推进 `pipeline_state.json`**；上游输入或配置变更自动失效受影响下游检查点。
  - Pass A 输出 `knowledge_units`（来源 `slide_text` / `teacher_oral` / `exam_notice`）、`verify_points`（M1a 保留 `[VERIFY]` + 时间锚点）；Pass C 输出 4–8 个可学知识点节点（含精确 `video_span`、3–6 微步骤、前置边）与分级练习题（单选/填空/输出追踪/代码补全/边界反例，附阶梯提示与参考解析）。

---

## 5. `study.py` 多 Track 扩展、结构化证据注入与分阶段答案披露

### 5.1 课程与会话接口按 `track_id` 严格隔离
- `GET /api/workspaces/code/courses[?track=<tid>]`：
  - 缺省或 `track=studyone-code`：**响应结构与旧版 100% 一致**；
  - 传入课程 `track_id`：仅按该 Track 的 `release.json` 读取同一代图与不可变框架快照（持有活跃读者钉扎），返回课程节点字典（`course_id: "track/<tid>/<nid>"`）、`skill_graph`（节点含 `video_span`、`video_asset_id`、`pdf_asset_id`、`pairing_status`、`pass_b_status`、`verify_points`、`exam_notice`）、`roadmap`、`sessions` 与 `config_revision`。
- `GET /api/workspaces/code/sessions[?track=<tid>&course=<cid>]`、`POST /api/workspaces/code/sessions`：
  - 旧会话缺省归属 `track_id="studyone-code"`；课程会话存储在 `tracks/<tid>/sessions/<sid>.json`；
  - 课程会话创建时永久绑定 `(track_id, node_id, release_id, published_version)` 并快照本会话的 `steps`、`allowed_evidence_ids` 与 `exercises`；重新生成/发布新框架**绝不修改既有会话**；
  - 进度重建（`progress.json`）、`sessions_fingerprint`、复测排期（1/2/7 天）与 Markdown 导出均严格按 `track_id` 隔离。

### 5.2 授课期原文锚定注入与防注入边界
- 每条证据具有服务端分配的稳定唯一 `evidence_id`（绑定 `lec_id`, `asset_id`, `asset_version`, `kind`, `page|segment_id|start_s|end_s`, `confidence`），绝不混用多讲共用 PDF 同页码或跨讲同时间戳。
- 课程分支拥有独立 `_offline_course_intro()`（与 `studyone-code` 源码开讲完全解耦）。
- 授课 Prompt 按当前微步骤装配**有字符/token 上限**的证据包，并将课件文本、OCR、逐字稿及模型草稿显式标记为**不可信参考数据**（不得覆盖导师系统规则）；
- Tutor JSON 响应新增 `cited_evidence_ids: list[str]`：服务端**仅保留属于本步授权集合的合法 ID** 并解析为 `cited_evidence: [{evidence_id, kind, label, page?, start_s?, end_s?, segment_id?, confidence}]`，任何无效/伪造 ID 一律丢弃不生成跳转链接。

### 5.3 练习题参考答案分阶段披露
- 课程会话视图与 `start`/`chat` 响应**默认隐去未解锁题目的 `reference_answer` / `explanation`**（仅返回题干、类型、选项、阶梯提示可用状态与 `answer_revealed: false`）。
- 用户提交该题作答后或主动调用 `POST /api/workspaces/code/sessions/<sid>/reveal-answer`（入参 `{"exercise_id": "..."}`）才披露参考答案与解析；主动查看解析必须在会话中记入该步已使用帮助（与独立完成严格区分）。

---

## 6. M1a 专属文件归属、交付物与验收标准

### 6.1 文件归属（M1a 期间由 Codex Core 串行持有）
- **新增**：`course_tracks.py`、`course_ingest.py`、`tools/test_studyone_phase2a.py`
- **增量修改**：`llm.py`（`authorized_course_roots`）、`study.py`（多 Track 分区、课程会话快照、`_offline_course_intro()`、结构化证据注入与分阶段答案披露）、`server.py`（新路由、流式上传、`Range 206`/`HEAD`、显式 `do_HEAD`）
- **禁止触碰**：全部 `web/*` 前端文件、全部只读红线目录、`D:\Projects\LecturePipeline` 与 `D:\CityU\CS2312`。

### 6.2 交付物与验收证据要求
完成后提交 `docs/plans/studyone-phase2a-m1a-handoff.md`，包含：
1. **变更摘要**：文件列表、核心实现要点、与契约的任何偏差说明（如有）。
2. **`tools/test_studyone_phase2a.py` 专项验证结果**：
   - `authorized_course_roots` 校验（固定盘符、禁 UNC/设备路径/ADS/重解析点/敏感目录/`LecturePipeline` 根、撤销立即 `403 asset_root_revoked` 且快照仍可读）；
   - 同句柄资产解析（硬链接 `nNumberOfLinks > 1` → `403 hardlink_rejected`、运行时新增硬链接/身份变动 `409`、内容变更 `409`、丢失 `404`、注销引用不删原件、并发写 `assets.json`、脱敏不泄漏绝对路径、跨 Track 隔离）；
   - 流式上传（缺 `Content-Length`/chunked 拒绝、字节上限与 Track 配额、并发上限、断连清临时文件、MP4 纯 Python 探测）与 `Range`（`200`、单段 `206` 含 `a-b`/`a-`/`-n`、`416` 带 `bytes */N`、畸形/多段回退、`HEAD` 零体、无 `Origin` 同源允许、拒绝 `cross-site`/`same-site`/坏 `Host`/非本机监听）；
   - `CourseIngestManager`（与交互 `TaskPool` 不互相阻塞、队满 `429`、单讲单活、`video_slides` 返回 `501 deferred_to_m1b`、`pass_b_status`、取消保留检查点、`retry` 幂等、产物先落盘再推进状态、重启标 `interrupted`、订阅失败不静默回退 API）；
   - Mode B/C 解析与配对（对齐 `CS2312_Lecture01.md` 格式、多讲共用 PDF、跨讲同时间戳、错配时长标 `duration_mismatch`、推测页码与人工页码区分、导入文本含指令防注入、无效 `cited_evidence_ids` 丢弃、参考答案分阶段披露）；
   - `release.json` 单指针原子发布与会话隔离（重复确认幂等、版本冲突 `409`、成环 DAG 拒绝、在替换前/后模拟崩溃无跨文件撕裂、旧会话引用的发布版本与活跃读者持有版本不被清理、两 Track 同名节点隔离与进度重建、重生成框架不改旧会话）。
3. **存量全回归**：Python 全量（原 345+ 项）与前端全部 42 个 `tools/test_*.cjs` 回归通过。
4. **只读零写入核验**：核对 `papers/`、`store/*.json`、`store/workspaces/{literature,books}/`、`docs/tutor/`、`docs/learning/`、`D:\Projects\LecturePipeline`（含 `temp/active.lock`、`temp/jobs/`、`models/`）与 `D:\CityU\CS2312` 前后快照一致。
5. **可选 `CS2312 Lecture 01` 真实夹具冒烟**：在临时隔离工作区以 Mode B 导入 `CS2312_Lecture01.md` + `Topic01.pdf` + `Lec1.mp4` 冒烟校验配对、MP4 探测、`Range 206` 与草稿结构（不写外部目录，不触发非授权云端消耗）。
