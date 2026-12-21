# StudyOne Phase 2：课程视频与课件驱动的 Tutor 知识框架升级方案（v0.2.1 签收候选稿）

> **状态**：v0.2.1 双方签收定稿（已冻结 Phase 2A-M1a 接口契约：[studyone-phase2a-m1a-contract.md](studyone-phase2a-m1a-contract.md)）  
> **协同**：Gemini Lead（产品设计、前端集成与整体验收） · Codex Core（存储/安全/长任务/核心后端与独立审查）  
> **审查记录**：[studyone-phase2-core-review.md](studyone-phase2-core-review.md)  
> **参考样本**：`D:\CityU\CS2312`（只读分析） · `D:\Projects\LecturePipeline`（仅作受控只读运行时依赖）  
> **红线**：不破坏既有 StudyOne 功能与 345 项 Python / 42 项前端存量测试；`papers/`、`store/*.json`、`store/workspaces/{literature,books}/`、`docs/tutor/`、`docs/learning/`、`D:\Projects\LecturePipeline` 与用户外部课程目录（如 `D:\CityU\CS2312`）全部 **100% 只读零写入**。

### 已确认产品决策汇总
| 决策项 | 确认结论 |
|---|---|
| **Q1 · 多课程技能树组织** | **多知识空间（Track）切换 + 全局主线平行分支**（保留 `studyone-code` 23 节点与 `D1/main` 断点零变化，每门课程独立 DAG 技能树） |
| **Q2 · 大体积录像导入方式** | **三轨并行**：流式上传 + 本机正向授权根目录零拷贝绑定 + 已有逐字稿 `.md` 快捷导入 |
| **Q3 · `[VERIFY]` 关键帧视觉补核** | **默认开启轻量核对**（每讲上限 8 点，走设置中心选定的视觉通道）+ 一键开关可关闭降级为原视频秒级跳转；**阶段切分**：Phase 2A-M1a 零外部 venv 依赖先保留 `[VERIFY]` 与原视频秒级跳转，Pass B 关键帧视觉补核随 Phase 2A-M1b 的 `course_capture_worker.py` 一并启用 |
| **视频平台与播放体验** | 聚焦 **本地录像（Phase 2A）+ YouTube（Phase 2B）**，**暂不做 B 站**；前端抽象统一 `StudyOnePlayer` 接口，支持知识点分段刻度与**知识点讲完自动暂停 → 总结与练题** |
| **自适应双布局** | 课程视频课默认「**视频学习为主体**」三区布局（Layout B）；无视频课（如 `D1`）保持现有代码讲练布局（Layout A），仅保留**一个克制的「拓展视频（YouTube）」链接**，点击后切换为视频主体布局（可一键返回） |
| **分期交付顺序** | **Phase 2A-M1a**（纯 StudyOne 主环境，零外部 venv 依赖：Mode B/C + 纯 Python 只读句柄 MP4 探测 + `[VERIFY]` 秒级跳转 + 本地视频播放与自动暂停，独立优先交付 `CS2312`）→ **Phase 2A-M1b**（统一引入外部只读 venv + GPU 租约 + Job Object：Mode A 本地转录 + `course_capture_worker.py` 全容器探测与默认开启 Pass B 关键帧补核）→ **Phase 2B**（YouTube 云端播放/字幕导入 + 无视频节点拓展链接） |

---

## 1. 需求背景与痛点诊断（基于 `D:\CityU\CS2312` 实测）

| 资产类别 | 实测路径与规模 | 特征 |
|---|---|---|
| 课堂录像（12 讲） | `D:\CityU\CS2312\videos\Lectures\Lec1..11.mp4`、`Lec13.mp4`（479.7–883.4 MB/讲） | 每讲约 2.5 小时（如 `Lec1.mp4` 覆盖 `00:00:00–02:33:36`） |
| 课程课件 PDF | `CS2312_Intro_202627A.pdf`、`Topic01..09.pdf`（0.45–3.21 MB）、合集 `Topics01to09_2021Feb_(100_pages).pdf`（11.4 MB） | 存在多讲共用同一 100 页合集 PDF 场景（Lec3–13） |
| 既有逐字稿（12 讲） | `D:\CityU\CS2312\AI_Ready\CS2312_Lecture01..11.md`、`CS2312_Lecture13.md` + `课件配对说明.md` | 含 `[HH:MM:SS]`、`<!-- segment_id=... -->` 与推测页码（如 `CS2312_Lecture01.md` 共 1,254 行） |
| 现有单次概述笔记 | `D:\CityU\CS2312\Lecture Notes\CS2312_Lecture01_Notes.md`（193 行） | 单次压缩静态摘要，丢失细节与互动闭环 |

**原概述不够详细精确、仍需反复看录像的四大根因**：
1. **单次长文压缩丢细节**：2.5 小时、1,250+ 行逐字稿一次性压成 193 行提纲，丢失推演、边界反例和调试思路。
2. **纯听觉逐字稿缺失板书/IDE 画面/输出**：如 `Day` 类遮蔽演示与递归 `F(5)` 实际打印顺序因缺失画面被迫标 `[VERIFY]`。
3. **静态文档缺少互动讲练闭环**：无“知识点 → 微步骤 → 随堂练习 → 苏格拉底反馈 → 独立程度 → 复测”。
4. **缺少精准回查与播放控制**：课件页、原口述、关键帧与录像秒级时间轴未绑定，无法按知识点暂停总结与练题。

---

## 2. 多知识空间（Track）分区与版本化发布契约（落实 P1 #4）

### 2.1 向后兼容与严格分区
- 第三工作区产品定位升级为「**课程与知识学习（Tutor）**」，内部 `workspace` 标识保留 `"code"`，`/code` 与全部既有 `/api/workspaces/code/*`、`/api/study` 保持 100% 兼容（前端可新增 `/learn` 别名路由指向同一页面）。
- **状态按 `track_id` 严格物理分区**：
  - **`studyone-code`（内置默认空间）**：沿用既有 `docs/tutor/`、`docs/learning/` 只读源与既有 `store/workspaces/code/{roadmap,progress}.json`、`sessions/*.json`（旧会话缺省归属 `track_id="studyone-code"`），保证 `D1/main` 续课、导出、进度与测试 100% 零变化。
  - **课程空间（如 `cs2312`）**：全部状态独立写入 `store/workspaces/code/tracks/<track_id>/`：
    - `track.json`（**仅存静态 Track 元信息**：名称、关联主线分支 ID、创建时间等，不作已发布版本权威源）
    - `release.json`（**唯一权威发布指针**：单文件 `atomic_json` + `fsync` 替换，指向当前代 `release_id`、`graph_path`、`manifest_path` 与发布时间）
    - `releases/<release_id>/`（不可变发布代快照：`graph.json` 纯结构 DAG + `manifest.json` 全部已发布讲次及 `published_version`/`draft_version` 映射）
    - `assets.json`（已授权登记的资产清单，详见 §5.1）
    - `roadmap.json`（本 Track 的分阶段路线、3 槽位聚焦与自定义节点）
    - `sessions/*.json`（本 Track 专属会话单一事实来源 SoT）
    - `progress.json`（本 Track 派生进度缓存，带本 Track `sessions_fingerprint`，缺失/损坏/不一致时仅从本 Track `sessions/*.json` 确定性重建）
    - `lectures/<lec_id>/`（`manifest.json` 仅存草稿/导入元数据，另含 `drafts/`、`published/<published_version>/framework.json` 等，见 §2.2 & §3）
  - **上传文件存储**：`data/workspaces/code/tracks/<track_id>/uploads/<asset_id>/...`。
  - 列表、恢复、开讲、聊天、复测、导出、任务关联与会话指纹全部强制限定在当前 `track_id` 内；跨 Track 同名节点（如两门课都有 `L1-N1`）绝不串扰。
  - 全局学习路线中跨 Track 引用统一采用复合身份 `<track_id>::<node_id>`。

### 2.2 框架确认的单一权威指针原子发布与会话断点隔离
- 每讲导入的草稿产出写入 `lectures/<lec_id>/drafts/<draft_version>/framework.json`（不直接污染已发布代）。
- `POST .../confirm-framework` 严格执行**单一权威发布指针协议**（消除跨多文件更新在崩溃后的撕裂风险）：
  1. 校验 `expected_draft_version`（重复提交相同已发布版本幂等返回成功，版本不符返回 `409 Conflict`）；
  2. 基于当前 `release.json` 指向的上一代图快照，校验所有节点 ID 唯一、前置边存在且整个 Track DAG **无环**（拓扑校验）；
  3. 分配单调递增的新 `release_id`，先写入并校验全部不可变快照且逐一 `fsync`：
     - `lectures/<lec_id>/published/<published_version>/framework.json`
     - `releases/<release_id>/graph.json`（该代完整 Track 纯结构 DAG）
     - `releases/<release_id>/manifest.json`（该代全部已发布讲次及其 `published_version` / `draft_version` 映射）
  4. 最后执行**唯一一次原子替换** `release.json`（指向 `release_id`、`graph_path`、`manifest_path` 与时间戳）。
- **读者一致性与版本保留（孤儿清理红线）**：**所有读者只读 `release.json`** 取同一代不可变图与框架快照；`track.json` 仅存静态元信息，`lectures/<lec_id>/manifest.json` 仅存草稿/导入元数据（二者均不作已发布权威源）。若进程在 `release.json` 替换前崩溃，读者仍看到上一完整代；**必须保留所有可恢复会话引用的发布版本与不可变框架快照，且任何旧版本读者在使用期间不得被清理**——启动清理仅回收既不被 `release.json` 引用、也不被任何可恢复会话或活跃读者持有的孤儿发布目录。
- **会话快照隔离**：每个课程会话创建时永久绑定 `(track_id, node_id, release_id, published_framework_version)` 并快照本会话的 `steps` 与允许的 `evidence_ids`；后续重新导入或重新生成课程框架**绝不暗中改写既有会话的断点与已学进度**，旧会话可随时按原发布快照恢复。

---

## 3. 课程构建流水线与自有只读媒体 Worker（落实 P1 #1 & P2 #6）

### 3.1 StudyOne 自主掌控转录与截帧入口（绝不调 `LecturePipeline` CLI）
> **审查根因（P1 #1）**：`LecturePipeline/app/jobs.py` 会强制写入原项目的 `temp/active.lock` 与 `temp/jobs/<job_id>.json`，`--resume` 会经该全局索引续跑，`capture.py` 会写入传入 job 的 `review/captures`。仅靠 `cwd`、`--output` 与 `-B` 无法阻断。

**硬性隔离方案**：
1. **禁止调用 `LecturePipeline/app/main.py`、`jobs.py` 或 `capture.py`**。
2. 由 StudyOne 编写两个轻量自有 Worker：
   - `course_asr_worker.py`：长视频分窗 Whisper 转录 Worker；
   - `course_capture_worker.py`：按时间点只读截帧与视频编码探测 Worker。
3. 两个 Worker 通过 `D:\Projects\LecturePipeline\.venv\Scripts\python.exe` 启动，强制附加 `-B`、`PYTHONDONTWRITEBYTECODE=1`，并将 `TEMP`、`TMP`、`HF_HOME`、`XDG_CACHE_HOME` 重定向至 `StudyOne/tmp/course_runtime/`。
4. Worker **仅只读复用**该 venv 已安装的库（`faster-whisper`、`ctranslate2`、`av`、NVIDIA DLLs）以及通过显式绝对路径传入的只读本地权重（`models/turbo`、`models/small`）。全部音轨分窗检查点、临时文件和截图 PNG **100% 写入** `store/workspaces/code/tracks/<tid>/lectures/<lid>/`。
5. 续跑严格限定在当前 `(track_id, lec_id)` 检查点目录内，绝不读写 `LecturePipeline` 任何全局索引或锁文件。
6. **区分两层保证**：
   - *应用层保证*：StudyOne 自有 Worker 路径约束 + 环境变量重定向 + `-B`；
   - *系统层验证*：验收测试在外部目录只读 ACL / 全量前后文件快照比对下执行，重点核对 `LecturePipeline/temp/`、`models/` 与源课程目录（如 `D:\CityU\CS2312`）零写入。

### 3.2 导入模式与分期交付顺序
| 阶段 | 模式 | 依赖与行为 |
|---|---|---|
| **Phase 2A-M1a（纯 StudyOne 主环境，零外部 venv 依赖，优先独立交付）** | **模式 B** | 已有逐字稿 `.md` + 课件 PDF + 可选原录像本机路径；视频元数据采用**纯 Python 在已校验只读句柄上解析标准 MP4 `moov/mvhd/stsd`**（非 MP4 或无法解析显式标 `pairing_status="unverified"` / `codec="unknown"`）；**暂不执行 Pass B 关键帧截帧与视觉补核**，疑点保留 `[VERIFY]` 与原视频秒级跳转（`pass_b_status="deferred_to_m1b"` / `"disabled"`） |
| **Phase 2A-M1a** | **模式 C** | 纯课件 PDF（无视频/逐字稿时自动隐藏视频与逐字稿 Tab） |
| **Phase 2A-M1b（统一引入外部只读 venv + GPU 租约 + Job Object）** | **模式 A + Pass B 启用** | 新课程录像走 `course_asr_worker.py` 端到端本地转录；全容器精确探测与 **Pass B 关键帧视觉补核**（默认开启，每讲上限 8 点，可一键关闭）由 `course_capture_worker.py` 经继承只读句柄执行 |
| **Phase 2B** | **模式 Y（YouTube）** | YouTube URL → 拉取公开字幕（无字幕时提示或按需转录）+ 可选课件 PDF → 构建知识框架 |

### 3.3 四阶段流水线（分窗精细生成 + 原子检查点）
1. **Stage 1 · 音轨转录（仅模式 A，Phase 2A-M1b）**：申请 GPU 租约（见 §5.3），按约 12 分钟恢复窗口运行 `course_asr_worker.py`，逐窗原子落盘原始转录段；失败/取消可从已完成窗口续跑。
2. **Stage 2 · 课件解析、逐字稿配对校验与主题分窗**：
   - 复用 `m1_parse.py` 提取课件逐页文本/标题（支持 `page_range: [start, end]` 适配 100 页合集 PDF）。
   - **模式 B 逐字稿-课件/录像配对校验（P2 #6）**：解析逐字稿头部元信息（如 `原始 PDF 文件名`、`材料时间范围`）、`[HH:MM:SS]`、`segment_id` 与推测页码，对照绑定 PDF 总页数与绑定录像探测时长（M1a 为纯 Python 只读句柄 MP4 解析，M1b 升级为句柄继承 PyAV 全容器探测），输出明确 `pairing_status`（`matched` / `duration_mismatch` / `pdf_name_mismatch` / `unverified`）并在界面提示待确认，区分 `inferred`（自动推测页码）与 `verified`（核实引用）。
   - 结合时间与页码线索切分为 **8–15 分钟**主题窗口（过滤休息/设备调试/寒暄），独立提取「考核/考试范围/排除项」提示卡（带教师原句与时间戳）。
3. **Stage 3 · 三遍精细生成（Pass A → Pass B → Pass C）**：
   - **Pass A（分窗精细抽取）**：逐窗送入文本模型（携带该窗命中的课件原页全文 + 原逐字稿全文），产出高保真 `knowledge_units`（保留完整例题、代码、边界反例，明确标注来源：`slide_text` / `teacher_oral` / `exam_notice`）以及缺失板书/IDE 画面的疑点 `verify_points`。
   - **Pass B（按需关键帧视觉补核 · Phase 2A-M1b 起默认开启，每讲上限 8 点，可一键关闭）**：
     - **M1a 阶段**：零外部 venv 依赖，不运行截帧或视觉补核，疑点显式标 `[VERIFY]` 与 `pass_b_status="deferred_to_m1b"`（关闭时为 `"disabled"`），前端保留原视频秒级跳转锚点；
     - **M1b 阶段**：仅对 `verify_points` 由 `course_capture_worker.py` 读取**父进程继承的已校验只读 OS 句柄**截取目标秒附近关键帧至 `frames/*.png`，送入设置中心选定视觉通道核对；关键帧**仅允许证明画面实际可见内容**，回填 `frame_verified` 来源；无视频、无视觉通道或关闭时保留 `[VERIFY]` 与原视频秒级跳转；**订阅视觉失败立即中止该点并留断点，严禁静默回退付费 API**。
   - **Pass C（知识框架与分级题库编排）**：汇总编排 4–8 个可学知识点节点（含精确 `video_span: [start_s, end_s]`、前置依赖边、3–6 个有序微步骤）及分级练习题库（单选/填空/输出追踪/代码补全/边界反例，带阶梯提示与**默认隐藏的参考解析**）。产出写入草稿区待用户预览确认。
4. **Stage 4 · 授课期结构化证据注入与防注入边界（P2 #6）**：
   - 每条证据由服务端分配稳定唯一 `evidence_id`，绑定 `(lec_id, asset_id, asset_version, kind, page|segment_id|start_s|end_s, confidence)`，彻底杜绝多讲共用 PDF 同页码或跨讲同时间戳串台。
   - Tutor 讲练某知识点时，服务端按当前微步骤选取**有 token 上限**的证据包（本步课件原页 + 本段原逐字稿 + 已核实关键帧描述 + 本步目标与预设练习题）；明确将上传的逐字稿、OCR、课件与模型产物包裹在**不可信参考数据**边界内，防止课件/逐字稿内嵌指令劫持 Tutor。
   - 要求 Tutor JSON 返回 `cited_evidence_ids`（仅允许来自本步授权集合）；服务端校验并仅将合法 ID 解析为可点击证据胶囊（非法或伪造 ID 直接丢弃，不生成跳转链接）。
   - 课程课件分支采用独立 `_offline_course_intro()`（与 `studyone-code` 的源码开讲逻辑分离）。
   - 练习题参考答案按答题阶段披露（作答前隐藏，提交或主动点「查看解析」后展示并记为使用帮助）。

---

## 4. 自适应双布局前端与统一播放器 `StudyOnePlayer`

### 4.1 统一播放器抽象（`web/studyone-player.js`）
所有视频来源共用同一套播放器契约，上层布局、路线跳转与自动暂停逻辑零分叉：
```js
// Unified StudyOnePlayer contract
{
  mount(container, source),
  play(), pause(), seek(seconds), getCurrentTime(),
  onTimeUpdate(cb), onStateChange(cb), destroy(),
  capabilities: { canAutoPause, canSeek, canCaptureFrames }
}
```
- **Phase 2A · `LocalVideoPlayer`**：原生 HTML5 `<video>` 接入后端 `Range 206` `/stream`，时间轴叠加**知识点分段刻度**，显示编码可播状态（遇到不支持浏览器直解的编码如 H.265/特定 MKV 给出清晰转码/降级提示）。
- **Phase 2B · `YouTubeIFramePlayer`**：接入官方 YouTube IFrame Player API（开放 `getCurrentTime / seekTo / pauseVideo`），与本地录像一致支持**到点自动暂停练题**。**B 站暂不纳入 Phase 2 范围。**

### 4.2 自适应双布局设计（满足“视频为主体”与“无视频仅留一个拓展链接”）

| 布局模式 | 默认适用场景 | 页面结构 |
|---|---|---|
| **Layout B · 视频学习为主体**（3 区布局） | ① 导入的课程录像课（如 `CS2312`）；<br>② 无视频课点击「拓展视频（YouTube）」链接后切入 | **左栏**：当前视频/本讲总学习路线（知识点顺序、`✅/●/○` 状态、点击精准 `seek`、Track 切换与全景技能树入口）；<br>**主区上方**：`StudyOnePlayer` 播放器（带分段刻度 + **知识点讲完自动暂停开关**）与「课件原页 / 关键帧」切换 Tab（宽屏支持视频与课件并排）；<br>**主区下方**：当前知识点学习进度条、来源标注精讲总结、分级练习题（分阶段披露答案）及 Tutor 讲练 / 本段逐字稿切换；支持一键返回 Layout A（从无视频课进入时） |
| **Layout A · 代码 / 讲练为主体** | 无本地视频的知识课（如 `studyone-code` 的 `D1/B2/B1`）及纯课件无视频课 | 完整保留现有三栏「导航 | 实时源码/课件对照 | Tutor 讲练」布局；<br>仅在课程卡片/Tutor 顶栏保留**一个克制的「拓展视频（YouTube）」链接**（Phase 2B 启用）；点击后弹出轻量推荐检索词跳转或粘贴 YouTube URL 绑定至当前节点，确认即切换为 Layout B 边看边练 |

---

## 5. 安全资产授权、HTTP 媒体协议、非阻塞长任务与 GPU 租约（落实 P1 #2、P1 #3、P2 #5）

### 5.1 正向授权根目录与句柄绑定资产解析器（P1 #2）
1. **正向授权配置**：`store/workspaces/settings.json`（仅本机 `POST /api/settings` 可改）新增 `authorized_course_roots: string[]`（如 `["D:\\CityU"]`），设置中心提供可视化增删管理。
2. **严格 Windows 路径规则**：
   - 仅允许本地固定磁盘盘符（`GetDriveTypeW == DRIVE_FIXED`）；
   - 拒绝 UNC / 网络卷（`\\` / `//`）、设备路径（`\\?\` / `\\.\`）、NTFS 备用数据流（盘符外出现 `:`）；
   - 逐级检查路径组件，拒绝符号链接 / Junction / 重解析点（Reparse Point）与敏感项目目录（`.env`、`settings.json`、`store/`、`docs/tutor/`、`docs/learning/`、`data/workspaces/{literature,books}/`）；
   - 规范化后必须位于任一 `authorized_course_roots` 之内；`D:\Projects\LecturePipeline` 仅作受控运行时依赖，**严禁被登记为课程根目录**。
   - 扩展名白名单：视频 `.mp4/.mkv/.webm/.mov`，课件 `.pdf`，逐字稿 `.md/.txt`。
3. **单一 Track 资产解析器、同句柄消费、硬链接与撤销策略（`course_tracks.py`）**：
   - 登记、播放、解析、探测、截帧与渲染**统一走 `resolve_track_asset(track_id, asset_id)`**，禁止任意接口透传路径。
   - **先开句柄再校验**：以只读模式打开 Windows 文件句柄后，校验普通文件、本地固定磁盘、零重解析点、**当前仍位于 `authorized_course_roots` 之内**，并通过 `GetFileInformationByHandle` 核对 `dwVolumeSerialNumber`、`nFileIndex`、`nFileSize` 与 `nNumberOfLinks`。
   - **硬链接处理**：登记时与运行读取时均校验 `nNumberOfLinks`；若 `nNumberOfLinks > 1`，登记直接返回 `403` 拒绝（引导使用独立文件或上传副本）；运行时发现硬链接新增则立即阻断并标为 `asset_identity_changed`。
   - **授权根撤销（Revocation）**：从设置 `authorized_course_roots` 移除某根目录后，立即阻断该根下全部 `linked` 资产的后续播放、探测、截帧与导入（返回 **`403 asset_root_revoked`**）；Track 内已有不可变快照（PDF、逐字稿、已发布框架与已截取关键帧）仍可只读学习，界面提示重新授权或改用上传副本，绝不触碰外部原件或损毁会话记录。
   - **全链路同句柄消费（消除 TOCTOU，拒绝脆弱的“路径前后复核”）**：
     - PDF 与逐字稿：从已校验的同一只读句柄读取并复制为 Track 内不可变快照，计算全量 SHA-256（保证证据永久稳定）；
     - 播放（`Range 206`）与 M1a 纯 Python MP4 探测：直接读取已校验的同一只读句柄（登记与读取核对句柄身份与头尾快速指纹；明确说明快速指纹用于检出常见变更，证据级不可变性依赖全量校验或自有副本）；
     - M1b `course_capture_worker.py`（PyAV 精确探测与截帧）：通过父进程受控句柄继承接收**同一已校验只读 OS 句柄**，子进程用 `os.fdopen(fd, "rb")` 直接交给 `av.open(fp)` 读取，**绝不按外部路径重新 open**；若遇个别容器/解码器无法在流式句柄上安全 seek，明确拒绝未拷贝外部路径并提示改用 Track 内上传副本，**不回退到路径复核**。
   - 全部派生缓存键绑定 `asset_version`；源外部文件变更或丢失时，准确标记依赖证据为 `asset_changed` / `asset_missing` / `asset_identity_changed` 并提示重新绑定，绝不把旧证据静默套到新文件上。
4. **脱敏、删除语义与并发原子写**：
   - 常规 GET API 仅返回脱敏元数据（`asset_id`、`display_name`、`kind`、`size_bytes`、`duration_s`、`source_type`、`status`），**不泄漏绝对本机路径**；
   - 删除外部引用（`source_type="linked"`）**仅注销元数据，绝不触碰外部源文件**；删除上传资产（`source_type="upload"`）才清理 StudyOne 自有副本；
   - `assets.json` 重复登记幂等且全量写入经 `LOCK` 序列化 + `atomic_json` 原子替换。

### 5.2 流式上传与 HTTP `Range 206` / `HEAD` 协议（P2 #5）
1. **上传与 JSON ingest 彻底分离**：
   - 二进制流式上传走 `POST /api/workspaces/code/tracks/<tid>/assets/upload`；JSON 编排走 `POST /api/workspaces/code/tracks/<tid>/lectures/ingest`。
   - 上传强制校验显式数值 `Content-Length`（拒绝不支持的 `Transfer-Encoding: chunked`），按 **256 KB chunk** 边读边写临时文件并计数，严禁整包读入内存：
     - 单文件上限：PDF ≤ 100 MB、逐字稿 ≤ 20 MB、上传视频 ≤ 2 GB（>100 MB 界面默认推荐本机授权路径零拷贝）；
     - 单 Track 磁盘配额：5 GB；并发上传上限：2；设 socket 读超时；
     - 完整校验魔数/格式及视频编码信息（`video_codec`、`audio_codec`、`duration_s`、`browser_playable`）后才原子公布为资产；失败或断连立即删除临时文件。
2. **本机同源守卫与显式 `do_HEAD`**：
   - 所有新接口复用 `local_study()` 显式拒绝逻辑（非 `DEMO`、本机回环监听、合法 `Host`）。
   - 写请求（`POST`/`DELETE`）强制严格同源 `Origin` 与 `Sec-Fetch-Site`。
   - 媒体 `GET`/`HEAD` 兼容浏览器正常同源 `<video>`/`<img>` 不发送 `Origin` 的情形，同时坚决拒绝 `Sec-Fetch-Site` 为 `cross-site`/`same-site`、不匹配 `Origin`、错误 `Host` 或非本机监听。
   - 在 `Handler` 上**显式实现 `do_HEAD`** 处理媒体、页图与关键帧路由，绝不回落至 `SimpleHTTPRequestHandler.do_HEAD`。
3. **完整字节范围协议与并发边界**：
   - 无 `Range` → `200 OK`（256 KB 分块流式写出，**禁止复用整文件读入的 `send_file()`**）；
   - 合法单段 `Range`（`bytes=a-b`、`bytes=a-`、`bytes=-n`）→ `206 Partial Content` + `Accept-Ranges: bytes` + 精确 `Content-Range` 与 `Content-Length`；
   - 语法合法但越界的单段 `Range` → `416 Range Not Satisfiable` + `Content-Range: bytes */<total>`；
   - 畸形或多段 `Range` → 按 RFC 9110 确定性回退 `200 OK` 完整流；
   - `HEAD` 返回与 `GET` 完全一致的响应头且零响应体；
   - 媒体流读取使用独立并发连接计数上限（如 6），断连（`BrokenPipeError`/`ConnectionResetError`）静默收尾。

### 5.3 非阻塞 `ingest` 队列、GPU 租约、Windows Job Object 与原子检查点（P1 #3）
1. **双通道解耦（不挤占交互 Tutor）**：
   - 保留 `workspace_tasks.py` 现有交互 `TaskPool` 与容量完全不变；
   - 新增独立 `CourseIngestManager`（并发 = 1，有界队列 = 4，同一 `(track_id, lec_id)` 强制单活执行、带幂等重试键与单调递增 `run_generation`），并为后台 LLM 请求设独立限流与超时，防止导入背压耗尽交互槽位。
2. **统一 GPU 租约协议（`gpu_lease.py`，短语音与长转录共享）**：
   - 明确声明当前支持单本地 StudyOne 服务实例管理本机 GPU。
   - 租约状态机：`idle` ↔ `short_active` | `draining_for_long` → `long_active`。
   - 长转录申请租约时：立即切至 `draining_for_long`（新短语音请求马上返回 `429/503` 明确忙提示），有界等待在途短任务排空并确认短语音 Worker 完全退出后，才将租约交给长转录 Worker；
   - 租约**仅在长转录 Worker 及其整棵进程树完全终止并回收后**释放回 `idle`。
3. **Windows Job Object 进程树回收**：
   - 通过 Win32 ctypes 创建启用 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` 的 Job Object 绑定每个 `course_asr_worker.py` 与 `course_capture_worker.py` 子进程；无论是启动失败、主动取消、超时还是 StudyOne 父进程异常崩溃，内核确定性回收整棵子进程树（含 FFmpeg/CUDA 子进程）。
4. **原子检查点与故障恢复**：
   - 检查点键包含 `(asset_version, page_range, window_id, config_revision, generator_version)`；
   - **先原子发布可验证的阶段/窗口产物，再推进 `pipeline_state.json`**；
   - 服务启动时自动扫描残留 `queued/running` 任务标为 `interrupted` 并清理未发布的孤儿临时文件；上游资产或模型配置变更自动失效受影响下游检查点；仅当上一 `run_generation` 完全退出隔离后才允许启动 `retry`；
   - 订阅通道失败直接报错并保留断点，**严禁静默回退付费 API**。

### 5.4 API 契约总表
| 方法与路径 | 说明 |
|---|---|
| `GET/POST /api/settings` | 增量扩展 `authorized_course_roots`（仅本机写、校验规则见 §5.1） |
| `GET/POST /api/workspaces/code/tracks` | 列出 / 新建知识空间（内置 `studyone-code` 始终首项） |
| `GET /api/workspaces/code/tracks/<tid>/assets` | 列出脱敏资产元数据（无原始绝对路径） |
| `POST /api/workspaces/code/tracks/<tid>/assets/link` | 校验并登记授权根目录内的本机文件（返回脱敏 metadata + `asset_id`） |
| `POST /api/workspaces/code/tracks/<tid>/assets/upload` | 二进制流式上传（`Content-Length` + 256 KB 分块 + 配额与编码校验） |
| `DELETE /api/workspaces/code/tracks/<tid>/assets/<aid>` | `linked` 仅注销引用；`upload` 删除 StudyOne 副本 |
| `GET/HEAD /api/workspaces/code/tracks/<tid>/assets/<aid>/stream` | HTTP `200`/`206`/`416`/`HEAD` 分块视频流（独立并发上限 + `local_study()`） |
| `GET/HEAD /api/workspaces/code/tracks/<tid>/assets/<aid>/page/<p>` | 渲染已登记 PDF 物理页图（按 `asset_version` 缓存至 Track 内）或返回页文本 |
| `GET /api/workspaces/code/tracks/<tid>/lectures` | 列出讲次与发布版本/构建状态 |
| `POST /api/workspaces/code/tracks/<tid>/lectures/ingest` | JSON 提交构建任务（Mode A/B/C，页码范围，Pass B 开关，返回 `202` + `lec_id` + `run_generation`） |
| `GET /api/workspaces/code/tracks/<tid>/lectures/<lid>/status` | 阶段/窗口级进度、配对状态、失败原因与可恢复状态 |
| `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/cancel` | 协作取消并经 Job Object 回收进程树（保留已完成检查点） |
| `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/retry` | 带幂等键从中断/失败阶段或窗口续跑 |
| `GET /api/workspaces/code/tracks/<tid>/lectures/<lid>/framework` | 读取草稿或指定已发布版本的框架、证据与题库 |
| `POST /api/workspaces/code/tracks/<tid>/lectures/<lid>/confirm-framework` | 校验 `expected_draft_version` 与 DAG 无环后原子发布至技能树 |
| `GET/HEAD /api/workspaces/code/tracks/<tid>/lectures/<lid>/frames/<fname>` | 安全读取关键帧 PNG（白名单文件名 + 归属校验） |
| 扩展 `GET /api/workspaces/code/courses?track=<tid>` | 缺省 `studyone-code` 100% 兼容；课程 Track 按 `release.json` 单一指针返回同一代节点、结构 DAG、路线与进度视图 |
| 扩展 `GET/POST /api/workspaces/code/sessions` | 兼容现有接口；按 `track_id` 严格隔离，支持 `track/<tid>/<nid>` 并绑定发布版本与快照 |
| *Phase 2B* `POST /api/workspaces/code/tracks/<tid>/youtube/import` | 绑定 YouTube URL + 抓取公开字幕入草稿，或为无视频节点绑定拓展 YouTube 链接 |

---

## 6. 文件归属、分阶段里程碑与硬验收清单

### 6.1 文件归属（严禁并发编辑同一文件）
| 归属方 | 专属文件范围 |
|---|---|
| **Codex Core**（Phase 2A-M1 主导 + 独立审查） | `course_tracks.py`（新）、`course_ingest.py`（新）、`course_asr_worker.py`（新）、`course_capture_worker.py`（新）、`gpu_lease.py`（新）、`asr_service.py`、`study.py`、`llm.py`（`authorized_course_roots`）、`server.py`（M1 串行持有，含显式 `do_HEAD`）、`tools/test_studyone_phase2.py`（新） |
| **Gemini Lead**（Phase 2A-M2 & 2B 前端主导） | `web/studyone-player.js`（新）、`web/studyone-course-ingest.js`（新）、`web/studyone-media-stage.js`（新）、`web/code.html`、`web/studyone-code.js`、`web/studyone-code.css`、`web/studyone-skill-tree.js`、`web/settings-center.js`（授权根目录管理 UI）、`web/index.html`、`web/studyone-shell.js`、`tools/test_studyone_phase2.cjs`（新）、`docs/plans/` |

### 6.2 分阶段里程碑
1. **Phase 2A-M0（当前）**：Codex Core 复核签收 v0.2.1 → 冻结 Phase 2A-M1a 接口契约。
2. **Phase 2A-M1a（纯 StudyOne 主环境，零外部 venv 依赖，可独立优先交付）**：`course_tracks.py` 正向授权/同句柄解析/硬链接与撤销校验/Track 分区与 `release.json` 单指针原子发布、流式上传与 `Range 206`/`HEAD` 视频流、纯 Python 只读句柄 MP4 探测、Mode B/C 流水线（Pass A + Pass C，暂留 `[VERIFY]` 与秒级跳转）、结构化证据 ID 与 Tutor 安全注入。
3. **Phase 2A-M1b（统一引入外部只读 venv + Job Object + GPU 租约）**：`gpu_lease.py`、`course_asr_worker.py`（Mode A 本地视频端到端转录）、`course_capture_worker.py`（继承只读句柄 PyAV 全容器探测 + **默认开启 Pass B 关键帧视觉补核**，上限 8 点且可一键关闭）。
4. **Phase 2A-M2**：`StudyOnePlayer`（`LocalVideoPlayer`）+ 到点自动暂停练题 + Layout B 视频主体三区布局 + 导入弹窗 + 设置中心授权根目录 UI + 前端测试。
5. **Phase 2B（YouTube 拓展）**：`YouTubeIFramePlayer`（云端直看 + 自动暂停）+ YouTube 链接/字幕导入 + `D1` 等无视频节点单链接「拓展视频（YouTube）」与一键切换 Layout B。

### 6.3 硬验收清单（覆盖全部 P1/P2 与零退化要求）
1. **零退化与外部只读**：存量 345+ Python 测试与 42+ 前端脚本全通过；`D1/main` 续课与导出不变；`papers/`、`store/*.json`、`store/workspaces/{literature,books}/`、`docs/tutor/`、`docs/learning/`、**`D:\Projects\LecturePipeline`（含 `temp/active.lock`、`temp/jobs/`、`models/`）** 与 **`D:\CityU\CS2312`** 在只读 ACL/快照比对下全程零写入。
2. **资产安全边界（P1 #2）**：临时夹具覆盖 Track 交叉访问、未授权目录、UNC/设备路径/ADS、重解析点越界、**硬链接拒绝（`nNumberOfLinks > 1` → `403` / 运行时 `asset_identity_changed`）**、**授权根撤销（立即 `403 asset_root_revoked` 且 Track 内不可变快照仍可只读学习）**、句柄身份或内容变化、**M1b 继承只读句柄 PyAV 探测/截帧（不按外部路径重开）**、源文件丢失、注销引用不删原件、并发写 `assets.json` 与脱敏返回。
3. **队列、GPU 租约、进程树与恢复（P1 #3）**：并发短语音 + 长转录（验证 `draining_for_long` 拒单与退出释放）、导入与交互 Tutor 混跑不阻塞、取消/重试竞争、阶段产物落盘瞬间异常中断恢复、父进程退出后 Job Object 回收子进程、订阅视觉失败断点保留。
4. **Track 分区与 `release.json` 单指针原子性（P1 #4）**：两 Track 同名节点隔离、分别确认/进度重建/复测、重复 `confirm-framework` 幂等与版本冲突 `409`、成环 DAG 拒绝、**在 `release.json` 原子替换前/后模拟崩溃均无跨文件撕裂（读者始终取同一完整代）**、孤儿发布目录清理、重新生成框架后旧会话仍按原快照恢复。
5. **上传与媒体协议（P2 #5）**：`200` 完整流、单段 `206`（`a-b` / `a-` / `-n`）、`416`（带 `bytes */N`）、畸形/多段 Range 回退、`HEAD` 零响应体、无 `Origin` 同源视频拖动、拒绝 `cross-site`/`same-site`/错误 `Host`/非本机监听、流式上传峰值内存有界与断连清临时文件、编码可播性探测。
6. **证据契约与 `CS2312` 实战抽检（P2 #6，M1a 独立验收）**：多讲共享 PDF 同页、跨讲同时间戳、纯课件、无录像逐字稿、错配视频、无效证据 ID 丢弃、超预算截断、导入文本含指令防注入；`CS2312 Lecture 01` 在 **M1a 零外部 venv 依赖**下跑通（纯 Python 只读句柄 MP4 探测、疑点暂留 `[VERIFY]` 与秒级跳转），抽检至少 1 处逐步推演、边界反例和训练题，逐项回查原证据并跑通 **视频直播到点自动暂停 → 总结与练习 → Tutor 讲练 → 技能树点亮** 全流程。
7. **M1b 短真实视频与 Pass B 闭环**：3–5 分钟教学视频 + 课件 PDF 走通自有 Worker 本地转录（Mode A）→ 对齐 → `course_capture_worker.py` 句柄继承截帧与 Pass B 关键帧视觉补核（上限 8 点/可关闭）→ 框架抽取 → 直播暂停练题。
