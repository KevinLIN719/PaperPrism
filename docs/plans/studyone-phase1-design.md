# StudyOne 第一阶段总体设计与架构方案（v0.2 双方签收定稿）

> **状态**：Gemini Lead 起草，Codex Core 独立审查并复核签收，提交 Kevin 审批  
> **协同**：Gemini Lead（总设计师/前端与集成） · Codex Core（核心架构/数据隔离/独立审查）  
> **审查记录**：[studyone-phase1-core-review.md](studyone-phase1-core-review.md)  
> **红线**：不破坏现有未提交代码、不删除/不擅自迁移真实用户数据、保留成熟 PDF/表格/图表/公式/证据定位能力零退化。

---

## 1. 当前仓库基线与资产保护（目标 7）

### 1.1 Git 与工作区现状（2026-12-20 实测）
- **当前分支**：`codex/cross-paper-batch1-20261211`（另存在关联 worktree `codex/maintenance-pdf-reader-20261211`）
- **已有未提交修改（5 个文件）**：
  - `README.md`、`llm.py`、`server.py`、`web/reader.html`、`tools/test_zhihu_settings.cjs`
- **已有未跟踪新文件（8 个文件）**：
  - `docs/StudyPrism.md`、`study.py`、`subscription.py`、`study_mcp.py`、`requirements-mcp.txt`、`web/study.html`、`tools/test_study.cjs`、`tools/test_studyprism.py`
- **真实用户数据与资产（严禁删除、覆盖或未经授权迁移）**：
  - `papers/`（含科研论文及扫描版教材 `Craig-Robotics-4e-OCR.pdf`、`Craig-Robotics-4e-PP-OCRv6.pdf`）
  - `store/*.json`（11 份已有阅读记录）及 `store/layout-cdla-v1/`、`store/ocr-rapid-v6-1/`、`store/ocr-v1/`
  - `docs/tutor/`（含 `ROLE.md`、`STATE.md`、`modules/D1/main.md` 真实断点）与 `docs/learning/`
  - `.env` 及本地可能存在的 `settings.json`

### 1.2 保护策略
1. **吸收演进**：保留上述 13 个未提交/未跟踪文件中的有效成果，在现有基础上演进为 StudyOne 第一阶段实现。
2. **旧根目录绝对只读保护**：StudyOne 的在线服务及任何缓存生成入口均不得写入、移动或删除现有 `papers/`、`store/*.json`、`store/layout-*`、`store/ocr-*`、`docs/tutor/`、`docs/learning/`。
3. **开工前快照建议**：获批进入代码实施阶段前，建议由 Kevin 确认是否先为当前未提交改动打保护提交或切出独立开发分支。

---

## 2. 品牌、首页与统一导航系统（目标 1 & 2）

### 2.1 品牌与视觉语言
- **品牌名**：**StudyOne**（本地 All-in-One AI 学习平台）
- **视觉基调**：延续并升格 `reader-minimal.css` + `reading-theme.css` 的极简可读风格；全局共享主题变量（经典白/柔和灰/暖白纸/豆沙绿/深色黑/跟随系统/自定义色），首页、三工作区与设置中心视觉一致。

### 2.2 页面路由与信息架构
| 路由 | 页面文件 | 角色与职责 |
|---|---|---|
| `/` | `web/index.html` | **StudyOne 首页（Hub）**：品牌首屏、三个平级工作区入口卡片、各区隔离的最近记录与脱敏任务状态计数、旧库只读发现入口、全局设置中心入口 |
| `/literature` | `web/reader.html?workspace=literature` | **文献阅读工作区**：完整保留 PaperPrism 科研论文精读能力（PDF 原页、段落热区、概览/主张核验、全文路线、复现评估、跨论文对比、图/表/公式定位与解读、知乎拓展、笔记与导出） |
| `/books` | `web/reader.html?workspace=books` | **技术书籍学习工作区**：复用成熟 PDF/OCR/表格/公式/证据引擎与 `BookMode`，强化章节目录树、章首摘录、后端持久化章节进度、书签与习题/推导笔记、章节级问答与图表公式解读；默认隐藏论文专属模块（复现评估、知乎拓展、跨论文对比） |
| `/code` | `web/code.html`（由 `web/study.html` 升级） | **代码框架学习工作区**：深度融入 `docs/tutor/` 与 `docs/learning/` 教学体系，左栏学习路线/模块/专题/技术树，中栏实时源码对照阅读与断点任务区，右栏苏格拉底式 Tutor 对话与帮助菜单 |
| `/reader.html`、`/study.html` | 向后兼容入口 | `/reader.html` 无参固定归属 `literature`；`/study.html` 固定归属 `code`。若旧书签指向未导入的旧库文件，引导进入只读预览并提示显式复制到目标区，不直接触发旧 `/api/open` 落盘 |

### 2.3 统一顶部导航壳层（`web/studyone-shell.js` + `web/studyone-shell.css`）
1. **品牌区**：`StudyOne` 标识（返回 `/` 首页）。
2. **平级工作区切换器**：`文献阅读` | `技术书籍` | `代码框架`（切换前保存草稿并切换会话上下文）。
3. **全局工具区**：
   - **后台任务指示器**：按工作区展示脱敏任务状态与计数，支持展开取消当前或指定工作区的任务，不跨区弹窗干扰。
   - **全局设置中心入口**：在任意页面打开统一设置中心。
   - **主题快捷切换**（复用现有主题引擎）。

---

## 3. 三工作区严格隔离架构（目标 3）

定义严格的工作区枚举：`WorkspaceId = Literal["literature", "books", "code"]`。路由层校验白名单后构造不可变 `WorkspaceContext`，显式透传给文件解析、存储、缓存和任务层；请求中若出现冲突的工作区声明直接 `400` 拒绝。

### 3.1 物理存储与旧数据零破坏策略（确认采用方案 A）
1. **全对称独立工作区目录**：
   - 状态与记录：`store/workspaces/{literature,books,code}/`
   - 文档文件库：`data/workspaces/{literature,books}/files/`（代码区只读绑定批准范围内的仓库源码）
   - 新生成的解析/版面/OCR 派生缓存均按工作区独立目录写入。
2. **旧根目录只读预览与显式复制导入（Copy-on-Import）**：
   - 由于现有 `/api/open` 会执行 `store.save()` / `store.merge()` 落盘且 `/api/paper/delete` 会删原件，旧 `papers/` 与旧 `store/*.json` **只能通过独立只读入口发现和预览**（`GET /api/legacy/library`、`GET /api/legacy/preview`），绝不复用写入型打开路径。
   - 显式导入接口（`POST /api/workspaces/<ws>/import-legacy`）流程：
     1. 在目标区暂存 PDF 副本；
     2. 校验完整 SHA-256 及对应旧 JSON 记录的 `sha` 归属；
     3. 重新绑定目标工作区路径并分配/递增目标文档代次（`doc_generation`）；
     4. 原子发布目标文档索引与提交标记；
     5. 重复导入同内容文档时幂等返回已存在记录，**保留导入后用户新增的所有笔记、书签与追问**；导入中断后可安全重试，原 `papers/` 与 `store/*.json` 全程只读不动。
3. **只读底层预计算资产复用边界**：
   - `store/ocr-*` 与 `store/layout-cdla-v1` 为按内容 SHA-256 寻址且带完成标记的纯静态只读预计算特征（不含任何用户状态）。
   - 仅当验证**当前工作区已合法拥有该文档**后，解析引擎才按内容 SHA + 引擎版本**只读查找**复用；若缺失或不兼容则走正常解析，**任何新生成的缓存均按工作区目录独立写入**，严禁向旧根目录回写。

### 3.2 六大隔离维度与 API 绑定规则
| 维度 | 强制隔离设计 |
|---|---|
| **API 路由与旧入口绑定** | 标准接口统一为 `/api/workspaces/<ws>/...`。**旧论文 API**（`/api/papers`, `/api/open`, `/api/store`, `/api/parse`, `/api/figure`, `/api/table-*`, `/api/compare`, `/api/paper/delete`, `/pdf/*` 等）**固定委托 `literature` 区同一业务服务**（消除双份状态）；**旧 `/api/study`** 固定委托 `code` 区并保留 NDJSON 流式响应。PDF 文件流、分页目标、导出、比较、删除均按区内文档 ID 解析并校验规范化根目录归属。`study_mcp.py` 明确绑定 `literature` 区或独立作为只读旧库工具。 |
| **笔记与进度** | 文献笔记/批注/书签/阅读目的存 `store/workspaces/literature/`；书籍章节进度/笔记/书签存 `store/workspaces/books/`；代码练习与断点存 `store/workspaces/code/`。浏览器 `localStorage` 统一命名空间 `studyone:<workspace>:<feature>:<id>`，旧 `paperprism-*` / `studyprism:*` 键仅提供显式只读复制，不覆写或删除旧键。 |
| **AI 对话与上下文** | 三区 AI 对话独立存储与检索；每次 LLM / Codex 调用严格限定当前工作区上下文与独立临时沙箱，绝不跨区拼接历史。 |
| **服务端缓存** | `_PARSE_CACHE` 按 `(workspace, doc_id, file_stamp)` 隔离；删除拦截改为文档代次（`doc_generation`）机制而非全局 `_REMOVED_RECORDS` 单 SHA 集合。 |
| **后台任务与并发** | 由 `workspace_tasks.py` 统一管理生命周期、配额、取消与写回校验（详见 3.3 节）。 |
| **全局共享范围** | 仅设置中心（`settings.json`）与首页脱敏任务摘要（仅返回区、状态与计数）为全局作用域。 |

### 3.3 后台任务生命周期、取消与文档代次（`workspace_tasks.py`）
1. **短请求提交与查询**：
   - 新后台任务接口提交后返回 `202 Accepted` + `task_id`；状态查询与取消走短请求；代码区新 Tutor 接口支持按游标轮询增量输出（客户端断连后可重连查询）。
   - 旧 `/api/study` NDJSON 流式接口保留向后兼容，配独立并发连接上限与写入超时；检测到客户端断连时主动取消其关联的临时任务。
2. **分区配额与公平调度**：
   - 按工作区限制排队上限与运行上限，同时设全局子进程上限与跨区公平调度，避免单区批量批注饿死另一区的交互请求（如 Tutor 对话或图表解读）。
3. **协作取消与进程回收**：
   - 任务取消时：运行中的 Codex App Server 发送 `turn/interrupt` 并做有限等待，超时则终止其所属进程树；CLI 子进程直接回收所属进程树并清理临时目录；服务重启时残留未完成任务自动标为中断并释放容量。
4. **文档代次（`doc_generation`）防竞态写回**：
   - 每个工作区文档维护单调递增的 `doc_generation`（删除后重新导入同 SHA 文档必启用新代次，根治现有 `paper_sha()` 解除删除标记后旧结果迟到写回的问题）。
   - 任务入队时冻结不可变快照 `(workspace, doc_id, doc_generation, config_revision)`；写回存储时在同一临界区内原子核对**任务未取消**且**文档代次一致**，同文档的读-改-写严格序列化。

---

## 4. 成熟 PDF 解析、表格识别与证据定位能力保留（目标 4）

1. **引擎层零退化**：保持 `m1_parse.py`、`ocr_layout.py`、`table_reader.py`、全部 `table_*.py`、`figure.py`、`figure_catalogue.py`、`figure_check.py`、`figure_conflicts.py`、`figure_isolation.py`、`equation_catalogue.py`、`equation_reader.py`、`note_anchors.py`、`notebook_records.py`、`claim_check.py`、`ask_check.py`、`summary_pipeline.py`、`ask_pipeline.py`、`paragraph_explain.py`、`paper_compare.py`、`repro.py` 核心算法稳定，不随意更改 `PARSE_VERSION` / `GEOMETRY_VERSION` / `INDEX_VERSION`。
2. **文献区与书籍区差异化装配**：
   - 文献区启用全部科研精读引擎能力；
   - 书籍区复用 PDF/OCR/表格/图表/公式/段落解释/证据定位/笔记导出及 `BookMode` 章节结构，并将章节完成进度持久化至 `store/workspaces/books/`。

---

## 5. Tutor 教学体系融入设计（目标 5）

### 5.1 严格只读原件与第一阶段导出边界
- **第一阶段 `docs/tutor/` 与 `docs/learning/` 100% 只读**：绝不自动修改课程原件、断点文件或能力矩阵评级。
- **断点导出**：提供“导出标准 Markdown 断点草稿”功能，生成符合 `docs/tutor/TEMPLATE.md` 与 `ROLE.md` 规范的断点摘要供用户手动审阅或后续同步（受控回写放入第二阶段评估）。

### 5.2 持久化数据结构与动态源码安全白名单
1. **代码区持久化（`store/workspaces/code/`）**：
   - 按 `(course_id, topic_id, session_id)` 独立存储：草稿、对话轮次、下一问、当前帮助菜单顺序、实际选中的帮助级别（严格区分“看到菜单”与“使用提示/跟随讲解”）、独立验证证据与复测日期（当天/次日/7 天）；
   - 记录修订号 `revision` 与课程来源版本哈希；同模块支持多个并发专题断点，互不覆盖；终态仅在落盘成功后发布。
   - 浏览器已有 `studyprism:*` 练习历史支持一键显式复制到 `store/workspaces/code/`，原 `localStorage` 旧键只读保留。
2. **动态源码定位与安全校验**：
   - 课程索引解析 `docs/tutor/modules/*/*.md` 及 `docs/learning/` 资产，不再硬编码 `D1/main`；
   - 源码读取仅允许课程索引中声明的**明确批准源码范围**，后端强制校验规范化绝对路径、解析符号链接与 Windows junction 后的真实仓库归属（禁止越界及读取 `.env`/`settings.json`/`store/` 等敏感路径）、行号范围与读取字节上限；
   - 当源码文件哈希相对课程记录发生变化时，前端展示“源码已变动，请核对定位”提示。
3. **跨工作区只读联动**：
   - 代码区与技术书籍区可通过只读链接关联教材章节页码（如 Craig 第 1–3 章与 D1/B2/B1），点击跳转至书籍区对应页，两边数据、笔记与对话彻底隔离。

---

## 6. 设置中心重构与 ChatGPT 订阅文本/视觉调用（目标 6）

### 6.1 设置中心前端（`web/settings-center.js` + `web/settings-center.css`）
抽离原 `reader.html` 内联弹窗为全局共享组件，首页及三工作区均可唤起，采用四分组结构：
1. **文本模型**：来源（`ChatGPT 订阅 · Codex App Server` / `ChatGPT 订阅 · Codex CLI` / `兼容 API`）、模型与推理参数、API 预设与密钥脱敏展示、**测试文本连接**。
2. **视觉模型**：来源（`跟随文本来源 (inherit)` / `ChatGPT 订阅 · Codex App Server` / `ChatGPT 订阅 · Codex CLI` / `兼容 API`）、独立模型/推理覆盖或视觉 API 参数、**测试视觉连接**（后端发送生成测试图校验真实多模态链路）。
3. **ChatGPT 订阅诊断**：探测本机 Codex 可执行文件与版本、ChatGPT 登录状态、App Server 握手、`model/list` 可用模型列表；明确告知云端发送、订阅额度消耗与不回退 API 原则。
4. **拓展与偏好**：知乎拓展密钥（完整保留保存/回退/显式清除交互）、全局外观主题与旧库导入管理入口。

### 6.2 后端 Schema 冻结与兼容规则（`llm.py`）
1. **唯一持久化字段与兼容映射**：
   - `provider` 作为文本来源的唯一持久化字段（`"api" | "app" | "cli"`）；若请求传 `text_provider` 仅作入口别名映射，与 `provider` 值冲突时 `400` 拒绝。
   - 新增可选字段：`text_codex_model`、`text_reasoning_effort`、`vision_provider`（`"api" | "inherit" | "app" | "cli"`）、`vision_codex_model`、`vision_reasoning_effort`。
   - **旧配置零变化**：`settings.json` 缺少 `vision_provider` 时，严格保留现有 API 视觉配置与环境变量回退逻辑；`"inherit"` 仅在用户显式启用时生效（继承文本传输通道，允许单独覆盖视觉模型与推理参数）。
2. **字段更新三态语义与并发安全**：
   - 明确区分：① **省略字段**（不修改）、② **空字符串**（清除 `settings.json` 中保存的值并沿用现有环境变量/默认值回退，完整保留知乎密钥清除行为）、③ **显式停用/切换**。
   - `settings.json` 写入加锁序列化并临时文件原子替换。
   - `settings_info()` 保留全部既有字段含义（兼容 `tools/test_zhihu_settings.cjs`），增量返回 `effective_text_channel`、`effective_vision_channel`、脱敏状态与配置修订号 `config_revision`（新 Tutor 接口用 `config_revision` 检测模型变更，旧 `/api/study` 保留 `provider` 标识兼容 `tools/test_studyprism.py`）。

### 6.3 订阅视觉多模态传输、安全守卫与完成契约（`subscription.py` + 视觉业务模块）
1. **按实际通道实施本机守卫与配置快照一致**：
   - 设置写入（`POST /api/settings`）统一限本机；所有依赖模型调用的路由、任务入队点与 `/api/settings/test` 均按**该请求实际生效的文本或视觉通道**校验本机限制（`local_study()`：非 `DEMO`、本机环回监听、同源 Host/Origin/Sec-Fetch-Site），且**订阅守卫校验与任务执行绑定同一份生效配置快照**，防止检查与执行间配置漂移。即使“文本走 API + 视觉走订阅”，调用视觉功能或测试视觉连接时也强制执行本机守卫。
2. **多模态安全传输**：
   - 统一提取 `messages` 中文本与 `image_url`（data URL），严格校验图片数量上限、单图与总字节上限、实际图片格式与像素尺寸上限，保留图文顺序对应；
   - 解码写入本次请求专属 `TemporaryDirectory` 内的受控临时图片文件（随上下文退出立即销毁，不落永久存储）：
     - **App Server 主路径**：使用绝对路径通过 `localImage` 传入 `turn/start`（M1 首要实测 Windows 只读沙箱读取能力及 `image` data URL 兼容性备选）；
     - **CLI 路径**：复用同一临时文件并通过 `--image <path>` 传入，版本支持时附带 `--output-schema`。
   - 保持工具禁用、用户配置隔离、环境变量脱敏与反向工具请求拦截；订阅失败直接报错，**严禁静默回退至付费 API**。
3. **严格完成契约与统一截止时间（Deadline）**：
   - 视觉响应每轮均须先确认本轮终态（App Server 按 `threadId` / `turnId` 确认最终 `agentMessage` 与 `turn/completed` 且 `status == "completed"`；CLI 核对退出码为 `0` 且输出非空），并在 `figure.py`、`figure_check.py`、`equation_reader.py` 内先完成严格 JSON 与业务结构校验，**全部通过后**再对外归一化适配 `usage.finish_reason = "stop"`（附 `billing: "subscription"`）；
   - 为图表多轮（`explain` + `ground_image` + `review`）与公式两轮设置**统一截止时间（deadline）**，排队等待、握手与有限重试均计入总预算；任一步骤出现无效输出、中断或超时，立即中止后续轮次且禁止写回存储。

---

## 7. 文件归属、里程碑与验收标准

### 7.1 文件归属（禁止并发编辑同一文件）
| 归属方 | 主要职责 | 专属文件范围 |
|---|---|---|
| **Codex Core** | 核心存储与缓存隔离、任务管理器、订阅文本+视觉多模态、安全守卫、视觉与 Tutor 后端、后端测试与独立代码审查 | `workspace_store.py`（新）、`workspace_tasks.py`（新）、`subscription.py`、`llm.py`、`store.py`、`study.py`、`figure.py`、`figure_check.py`、`equation_reader.py`、`study_mcp.py`、后端 `tools/test_*.py`；**M1 阶段串行持有 `server.py` 至后端契约验收完成** |
| **Gemini Lead** | 产品与 UI 设计、StudyOne 首页、统一导航壳层、设置中心前端、三工作区前端页面与交互集成、前端测试与整体验收 | `web/index.html`（新）、`web/studyone-shell.css/.js`（新）、`web/settings-center.css/.js`（新）、`web/code.html`（新，兼容 `study.html`）、`web/reader.html`、`web/book-mode.js`、`web/reading-*.js`、`docs/`、前端 `tools/test_*.cjs` |
| **串行协作文件** | 契约先定、单方串行编辑、另一方复核 | `server.py`（M1 由 Codex Core 持有；M2/M3 仅在需要静态路由微调时交接）、`README.md` |

### 7.2 实施里程碑
- **M1（核心底座 · Codex Core 主导）**：落地 `workspace_store.py`、`workspace_tasks.py`、旧库只读预览与显式 Copy-on-Import、`llm.py` + `subscription.py`（文本+视觉多模态+实际通道守卫+统一截止时间）、`figure.py`/`figure_check.py`/`equation_reader.py`/`study.py`/`study_mcp.py`/`server.py` 适配与后端契约测试，并完成 Windows 沙箱下 Codex 视觉实测探针。
- **M2（品牌首页、壳层与设置中心 · Gemini Lead 主导）**：落地 `web/index.html`、`web/studyone-shell.*`、`web/settings-center.*` 及旧库导入 UI，完成前端测试并由 Codex Core 审查。
- **M3（三工作区集成与 Tutor 融合 · 按归属并行、接口对齐）**：文献/书籍区接入隔离 API 与命名空间 `localStorage`；书籍区接入后端章节进度并精简面板；代码区升级 `web/code.html`，接入动态源码白名单、帮助菜单与独立程度记录、持久化断点与 Markdown 导出。
- **M4（独立审查与全量验收 · 双方联合交付）**：执行全量存量测试 + 定向隔离/并发/取消测试 + 代表性论文与扫描教材对照 + 真实订阅视觉与业务核验。

### 7.3 硬验收清单
1. **品牌与首页**：`/` 展示 StudyOne 首页与文献/技术书籍/代码框架三个平级入口，顶部壳层可在三区间无缝切换且视觉统一。
2. **三区隔离与旧库导入**：
   - 新旧 API 路由读写同一份状态，冲突工作区声明被 `400` 拒绝；
   - 同 SHA PDF 在文献区与书籍区各自独立操作（笔记/进度/书签/追问/删除）互不污染；
   - 并发导入、中断后重试、重复导入保留新增笔记、旧 `papers/` 与 `store/*.json` 摘要全程不变；
   - 满队列拒绝、取消与提交竞态、删除再导入（新代次拦截旧任务迟到写回）、服务重启中断与容量释放全部有自动化测试覆盖。
3. **PDF 能力零退化**：存量 `tools/test_*.py` 与 `tools/test_*.cjs` 全量通过；代表性科研论文与扫描版教材（如 Craig）的解析、表格识别、图表与证据定位对照无退化。
4. **Tutor 融合与只读保护**：多专题并发断点、断线恢复下一问、区分“看到菜单”与“使用帮助”、源码越界拦截与变动提示、Markdown 导出全部通过；`docs/tutor/` 与 `docs/learning/` 校验哈希全程未变。
5. **设置中心与 ChatGPT 订阅（文本 + 视觉）**：
   - 旧配置缺少 `vision_provider` 时默认视觉 API 行为不变，知乎密钥清除语义不变；
   - “文本 API + 视觉订阅”组合触发本机守卫且非本机/DEMO 被拦截；
   - 模拟传输覆盖超时/中断/非法 JSON/禁止回退 API；
   - **真实订阅视觉验收**：使用生成的最小测试图跑通 App Server 与 CLI 视觉探针，并在订阅模式下完成 `figure.py` 与 `equation_reader.py` 端到端业务核验。
6. **资产完整性**：既有 5 个未提交修改、8 个未跟踪成果与全部真实用户数据无损保留。
