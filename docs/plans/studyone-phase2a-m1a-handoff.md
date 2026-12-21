# StudyOne Phase 2A-M1a 后端交接

交付范围以 [M1a 冻结契约](studyone-phase2a-m1a-contract.md) 为准。模式 B（逐字稿与课件，可绑定录像）和模式 C（纯课件）可在 StudyOne 主环境独立完成导入、确认发布和 Tutor 讲练。M1a 将待补核内容保留为 `[VERIFY]`，可从证据时间戳回查。模式 A 和 Pass B 属于 M1b。

## 实现文件

| 文件 | 变更 |
| --- | --- |
| `course_tracks.py` | Track 存储隔离、授权课程根、只读句柄身份与硬链接检查、撤销授权、不可变 PDF/逐字稿快照、流式上传及配额、标准 MP4 元数据探测、Range 计算、课件页图 |
| `course_ingest.py` | 独立导入队列、Mode B/C、逐字稿配对、分窗检查点、停止和幂等重试、草稿确认与 `release.json` 单指针发布 |
| `server.py` / `llm.py` | `/learn`、资产及导入路由、显式媒体 HEAD、流式 HTTP 响应、本机授权根设置，以及课程任务的 Track 查询边界 |
| `study.py` | 课程会话绑定 Track 和已发布版本、会话派生进度与复测、结构化证据引用、作答与主动查看解析的披露规则 |
| `tools/test_studyone_phase2a.py` | 八组 Windows 专项测试，使用临时工作区和可控模型响应 |

## M2 联调约定

- Track 目录、资产和讲次使用冻结契约中的 `/api/workspaces/code/tracks` 路由。媒体链接使用资产 ID。上传发送二进制请求体及 `X-Asset-Kind` 和 URL 编码的 `X-Filename`。管理预览用 `framework?draft`，授课界面用课程会话视图。
- `GET /api/workspaces/code/courses?track=<tid>` 返回同一发布代的技能图与课程。新会话使用 `course_id=track/<tid>/<nid>`。已有课程会话的读取、更新、开讲、聊天、导出和查看解析带 `?track=<tid>`。开讲与聊天的 `202` 响应带 `task_id` 与 `track_id`，轮询和取消使用 `/api/tasks/<task_id>?workspace=code&track=<tid>` 及相应取消路由。
- 在当前微步骤提交特定练习时，聊天请求附 `exercise_id`。一般 Tutor 问答可省略。作答提交后会话可读到该题参考答案。主动 `reveal-answer` 会记录本步使用帮助。证据跳转使用响应中的 `cited_evidence`，依据课件页号或逐字稿段 ID、起止时间定位。
- 播放和探测从已校验的同一只读句柄读取本机外部录像。M1a 可就标准 MP4 给出编码和时长，无法解析的容器标记为未知。已知配对错误不生成知识点的视频区间。移除授权后，后续外链读取返回 `403 asset_root_revoked`，已保存的只读课件与逐字稿快照仍可学习。
- 旧客户端缺省仍进入 `studyone-code`。课程发布后可用 `release_id` 核对正在消费的图。现阶段保守保留所有已生成发布快照，包括发布前失败产生的孤儿目录，因而可恢复会话和已有读者无需回收竞态协调。启动只回收 M1a 命名的未完成上传暂存文件。发布快照回收尚未启用。

## 专项验证矩阵

| 测试组 | 证据 |
| --- | --- |
| 课程根与句柄 | 本机正向授权、拒绝 UNC/设备路径/ADS/受保护祖先，硬链接登记拒绝及运行时阻断，外部视频内容变化、缺失、撤销、脱敏、跨 Track 拒绝以及注销后源文件仍在 |
| 不可变快照 | 授权撤销后仍能读取已登记的逐字稿快照 |
| 流式上传 | 截断清理、配额、无效 UTF-8、并发登记一致性、HTTP 上传并发上限及重启前暂存文件清理 |
| HTTP 媒体与端到端路由 | `200`、单段 `206` 三种范围、`416`、多段或畸形范围回退、HEAD 零正文、无 Origin 媒体请求、跨站与坏 Host 拒绝、上传并发和媒体连接限制、PDF 图文、HTTP 导入确认到 Tutor 开讲、任务跨 Track 拒绝 |
| Mode B 解析 | CS2312 逐字稿格式、人工与推测页码、时长错配后不生成可误跳的视频区间 |
| 版本发布与授课 | 提交前中断保留旧视图、重复确认、成环拒绝、旧读者与旧会话保留、跨 Track 会话及进度隔离、证据只从本步白名单解析、答题后披露与主动查看记帮助 |
| 独立任务与恢复 | 四个待执行位、单讲单活、取消清理、交互池可继续执行、启动将未完成任务标成 `interrupted`、Mode A 返回 `501` |
| 检查点与模型通道 | Pass C 模拟订阅失败，已完成窗口保留，同 token 重试幂等，重试复用窗口，未改用 API |

最终隔离回归通过 **353 项 Python 测试**（345 项存量和 8 项 M1a 专项，零跳过）与 **42 个前端脚本**。Ruff 高信号规则与 `git diff --check` 通过。原始日志为 `%TEMP%/studyone-m1a-regression-jylxg7xj/m1a-final-python.log` 和同目录的 `m1a-final-javascript.log`。

## CS2312 真实夹具冒烟

只读登记 `CS2312_Lecture01.md`、`Topic01.pdf` 和 `Lec1.mp4`，在系统临时工作区运行。原录像 692,007,205 字节，MP4 探测得到 9,216.534 秒、AVC/AAC。配对状态为 `matched`，生成 14 个窗口和 523 条证据。导入、确认发布、离线开讲与引用定位成功。真实 HTTP 区间读取 `bytes=512000000-512000127` 返回 `206`，128 字节与源文件相同。Pass A/C 使用模拟模型响应，真实订阅输出质量及浏览器界面的自动暂停属于后续实测。

## 只读路径复核

执行前后比较路径清单、文件大小、修改时间与文件类型。覆盖 `papers/`、`store/*.json`、文献与书籍区、`docs/tutor/`、`docs/learning/`、`.env`、旧根 `settings.json`、`D:/Projects/LecturePipeline` 和 `D:/CityU/CS2312`，共 22,786 个条目，变化数为零。此处使用元数据快照，真实录像 Range 冒烟另做字节比对。

当前会话无法核实项目指定的模型及推理强度，也无法读取五小时额度的精确剩余百分比。

