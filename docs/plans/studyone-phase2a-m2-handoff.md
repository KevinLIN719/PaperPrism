# StudyOne Phase 2A-M2 前端集成交付说明

> 交付时间：2026-12-21  
> 实施方：Gemini Lead（接手 Codex Core 暂停后的全部后续工作）  
> 依据：[studyone-phase2a-m1a-contract.md](studyone-phase2a-m1a-contract.md) · [studyone-phase2a-m1a-handoff.md](studyone-phase2a-m1a-handoff.md)

## 一、变更文件清单

### 新增文件
| 文件 | 说明 |
|---|---|
| `web/studyone-player.js` | 统一 `StudyOnePlayer` 抽象（`LocalVideoPlayer`、`formatClock`、`createAutoPauseTracker`）：知识点时间分段刻度条、编码兼容性警告、到点自动暂停检查点横幅（去做随堂练习 / 继续下一知识点 / 重播本段），为 Phase 2B `YouTubeIFramePlayer` 预留统一接口 |
| `web/studyone-media-stage.js` | Layout B 视频主体多模态对照台：视图模式（并排 / 仅视频 / 仅课件）、自动暂停开关、配对状态徽章、课件 PDF 页图渲染/缩放/纯文本降级、微步骤进度条、来源标注精讲与 `[VERIFY]` 秒级跳播、随堂练习（**严格只读公开会话 `session.exercises`，绝不提前泄漏答案**）、本段逐字稿点击跳播 |
| `web/studyone-course-ingest.js` | 课程导入与管理弹窗：新建/切换知识空间、Mode B（逐字稿+课件+可选录像）/ Mode C（纯课件）导入、授权本机路径零拷贝绑定（未授权时直达设置中心）、流式二进制上传、页码范围、队列进度轮询/取消/断点重试、草稿框架勾选与 `confirm-framework` 原子发布、讲次与资产管理（注销外链绝不删原文件） |
| `tools/test_studyone_phase2a.cjs` | Phase 2A-M2 专项前端单测（覆盖播放器自动暂停状态机、分阶段答案披露、证据跳转、导入流程、多 Track `studyone-code.js`、授权根目录补丁） |

### 修改文件
| 文件 | 说明 |
|---|---|
| `server.py` | 1 行修复：`POST /api/settings`（已通过 `local_study()` 守卫）返回 `llm.settings_info(include_course_roots=True)`，保存授权根目录后前端即时获得校验后规范路径 |
| `web/settings-center.js` | 「拓展与偏好」页签内新增「本机授权课程根目录」管理列表与增删；未加载或未修改该字段时不写入 patch，100% 兼容既有设置契约 |
| `web/code.html` | 新增知识空间切换栏 `#s1-track-bar`、课程总路线 `#s1-course-roadmap`、多模态对照台 `#s1-media-stage`、当前绑定练习条 `#s1-active-exercise-bar` 及新脚本加载顺序 |
| `web/studyone-code.js` | 接入多 Track（`studyone-code` 默认 URL 零变化）、Layout B ↔ Layout A 切换、课程框架懒加载缓存、`?track=` 任务轮询/取消/导出、`exercise_id` 作答绑定、`reveal-answer` 展开解析并记帮助、服务端校验 `cited_evidence` 胶囊点击联动 |
| `web/studyone-code.css` | 新增 Track 栏、课程总路线、Layout B 三区自适应网格、播放器分段刻度与自动暂停横幅、课件预览、三标签底栏、来源/`[VERIFY]` 徽章及导入弹窗样式 |
| `web/studyone-shell.js` / `web/index.html` | 第三工作区显示名升级为「课程与知识学习」，保留 `id="code"` 与 `/code` 路由兼容 |

## 二、验证证据
- **前端全量回归**：`tools/test_*.cjs` **43 / 43 全部通过**（含原 42 个存量脚本 + `tools/test_studyone_phase2a.cjs`）。
- **Python 全量回归**：`python -m unittest discover -s tools -p "test_*.py"` **353 / 353 OK**（191.680s，零失败、零跳过）。
- **静态检查**：`python -m ruff check .` 通过；`git diff --check` 通过。
- **本机 HTTP 冒烟**：临时回环端口探测 `/`（200）、`/learn`（200）、`/code`（200）、`/studyone-player.js`（200）、`/studyone-media-stage.js`（200）、`/studyone-course-ingest.js`（200）、`/api/workspaces/code/tracks`（200）。
- **受保护目录核对**：`papers/`（11 文件, 127,699,133 B）、`docs/tutor/`（5 文件, 11,929 B）、`docs/learning/`（7 文件, 39,592 B）文件数、字节数与最新 mtime 与 M4 基线完全一致。

## 三、待推进事项（Gemini Lead 接续）
1. **真机浏览器体验走查**：按 `CS2312 Lecture 01`（`CS2312_Lecture01.md` + `Topic01.pdf` + `Lec1.mp4`）实测视频播放、到点自动暂停总结与练题、真实订阅模型框架生成质量。
2. **Phase 2A-M1b**：StudyOne 自有 `course_asr_worker.py` / `course_capture_worker.py`、`gpu_lease.py`、Windows Job Object 进程树回收、Mode A 新录像本地转录与 Pass B 关键帧视觉补核。
3. **Phase 2B**：`YouTubeIFramePlayer`（云端观看 + 自动暂停）、YouTube 字幕导入及 `D1` 等无视频节点单链接「拓展视频（YouTube）」与一键切 Layout B。
