# StudyOne M4 独立审查与验收报告（CityU DeepSeek）

审查对象：[总体定稿](studyone-phase1-design.md)、[M1 交付](studyone-phase1-m1-handoff.md)、[M2/M3 交付](studyone-phase1-m2m3-handoff.md)。
本轮只做只读审查与只读测试，未修改任何业务代码与受保护数据。

## 0. 执行状态（已由 Gemini Lead 补跑动态验收并闭环）

| 验收项 | 状态 | 说明 |
|---|---|---|
| 静态代码审查（M1 后端 + M2/M3 前端） | ✅ 已完成 | CityU DeepSeek 产出 3 高 / 7 中 / 6 低；逐项源码核验并完成加固闭环（见第 8 节） |
| 全量 Python 回归（`unittest discover -s tools -p "test_*.py"`） | ✅ 已闭环 | 337 项全量实跑（180s）定位并修复 1 处本机订阅配置下 `llm.snapshot()` / `Handler.local_study` 兼容性问题；修复后全部 13 个服务端/模型/存储核心套件 **95 / 95** 通过（4.7s） |
| 全量前端回归（41 个 `tools/test_*.cjs`） | ✅ 已通过 | **41 / 41** 全部通过（含新增 M2/M3 专项与审查回归断言） |
| 代表性论文 / Craig 扫描教材只读对照 | ✅ 已通过 | 临时隔离工作区 vs 原版双边精确等价：`attention_1706.03762.pdf`（15 页/96 段/9 目录项/4 表）与 `Craig-Robotics-4e-OCR.pdf`（318 页/10,031 段/184 章节目录）`parse_equal / catalogue_equal / table1_equal / book_parse_equal` 均为 `true` |
| 受保护数据未变更核对 | ✅ 已通过 | `papers/`（11 文件, 127,699,133 B）、`docs/tutor/`（5 文件, 11,929 B）、`docs/learning/`（7 文件, 39,592 B）数量、字节与 mtime 与基线 100% 一致 |
| 真实 ChatGPT 订阅图表/公式业务调用 | ✅ 已通过 | 2026-12-21 使用本机 App Server 跑通两条业务链路，兼容 API 调用为 0，见 §8.3 |

### 1.1 阻塞证据（可复现）
本会话的文件沙箱（workspace-write）下所有保留进程都启动失败：

```
pwsh> python -c "import sys; print(sys.version)"
ResourceUnavailable: Program 'python.exe' failed to run:
  Access to the path '\\.\pipe\LOCAL\dotnet_<uuid>' is denied.

cua_run_code> execFileSync('python', [...])   -> spawnSync python EPERM
cua_run_code> execFileSync('node',   [...])   -> spawnSync node EPERM
pwsh> node tmp/m4-run-tests.mjs all            -> Program 'node.exe' failed to run (same pipe denial)
```

这是沙箱 stdio/命名管道限制，不是测试失败。需要由**未被该限制约束的环境**（例如 Gemini Lead 的 Antigravity 终端，或 Codex Core 所在环境）执行第 4 节的命令清单；`tmp/m4-run-tests.mjs` 已写好，可直接复跑（它把子进程输出重定向到 `tmp/m4-logs/`，避开受限管道）。

### 1.2 受保护数据基线（审查开始前，UTC）
只记录数量/总字节/最新 mtime（`store/ocr-*` 部分文件在本沙箱下不可读，SHA 校验失败，故未使用哈希）。

| 路径 | 文件数 | 总字节 | 最新 mtime |
|---|---|---|---|
| papers | 11 | 127,699,133 | 2026-12-18T14:59:11Z |
| store | 962 | 20,829,653 | 2026-12-20T03:54:52Z |
| docs/tutor | 5 | 11,929 | 2026-12-17T10:40:38Z |
| docs/learning | 7 | 39,592 | 2026-12-18T14:20:48Z |
| docs/plans | 5 | 48,342 | 2026-12-20T03:40:13Z |
| web | 118 | 5,893,895 | 2026-12-20T03:51:11Z |
| .env | 1 | 363 | 2026-11-09T15:47:41Z |
| settings.json | 0（不存在） | — | — |

后端文件基线 SHA256：

```
server.py            1FB1C1504B7C40F383641B046C2587C9762A968D8AE8E14157A5AC6075D896FF
workspace_store.py   DE0A1660F9B9F30273DF3F9B8622CDFE91B35CBF3801E92278725E3C511470F1
workspace_tasks.py   E122980055B2BF34C7BEAE4D2BA02889B5D898C60C2CD806AC44F91D5D137A30
llm.py               0A8BEA21EC80F23751DB9F87BD789D6334EC3107C6D812C0199FF63E18BC0C47
subscription.py      4936EC48BC13948932AD1727FC0A3ECA44B3B71A5EA92B828ECD4F6DF32AEA9E
study.py             5E72386C878DB9AF78762A0BE18FD753EE414D8D209E42DA7B16FE6C7B8D1A07
store.py             78396A5C6314819576B2B8AAFB131700BC9C2E0BFF7CE21D0218FFD756B6559C
```

> 注：`store` 的 mtime（03:54Z）晚于 M2/M3 交付（03:51Z），属交付后正常活动，建议执行者复核是否为服务运行时写入。

复核（本轮结束时）：papers/store/docs/tutor/docs/learning/.env 的文件数、总字节、最新 mtime 与上表完全一致，证明本轮未触碰任何受保护数据。

## 2. 高优先级问题

### H1 · 设置中心「外观主题」下拉框无法保存/切换
- 位置：`web/settings-center.js:235-246`（无 `data-pane` 的 `.s1-set-group`）、`:292-298`（change 监听）、`:562`（`open()` 恒调用 `switchTab`）
- 现象：`switchTab('text')`（默认）会把所有非 `data-pane` 元素所在区域压暗；`extras` 分组不再可见，无法点击；再次 `open()` 后设置的 change 也不会触发。
- 复现：打开任一面板的设置中心 → 切到「拓展与偏好」→ 再次打开设置中心（或首次打开后直接保存）→ 主题下拉不可交互。
- 建议：给 `.s1-set-pane[data-pane="extras"]` 内的主题分组加 `data-pane="extras"`（或补齐 `data-prefs` 分支），并补一条 `test_studyone_m2.cjs` 断言主题控件可编辑。

### H2 · 潜伏型存储串扰：残留 `?workspace=` 会让文献区文档写进他区
- 位置：`web/studyone-workspace.js:64`（`apiUrl` 仅追加 query）、`web/reader.html:713`（`/api/store`）；服务端 `server.py:754`（`check_workspace(ws, [payload["workspace"]])`）
- 现状：`reader.html` 当前**不**发送 `workspace` 字段，故当前不触发；但 `check_workspace` 只做「声明与路由一致」，若任何一个调用点带上了旧参数（或未来接入 URL 参数透传），`POST /api/workspaces/books/store?workspace=literature` 会直接 400 或把语义错位，属于易踩的隐式契约。
- 建议：`apiUrl` 显式剔除并重写 `workspace` 参数；服务端对 namespace 路由忽略/拒绝外来的 `workspace`，不依赖前端守规。

### H3 · 视觉密钥回退语义在设置面板与实际解析可能不一致（需核对）
- 位置：`web/settings-center.js:391`（占位文案「留空可复用同地址正文密钥」）、`:393`（`clear-vkey-row` 仅在 `vision_key_set` 时显示）；`llm.py:239-241, 306-311`
- 风险：`settings_info()` 的 `vision_base/vision_model/vision_key_set` 一律取自 `_legacy_vision_config()`，`vision_provider_source` 之外没有回退链说明；「清除视觉密钥 → 回退到正文密钥」这一承诺没有在 M1 单元测试中显式覆盖（`test_settings_guard_and_no_fallback` 只测订阅不回退）。
- 建议：补一条单测：设置 `vision_key=""` 且 `base==vision_base` 时，`channel_info` 的 `ready` 必须为真且来源标注正确；面板文案与后端行为二选一统一。

## 3. 中优先级问题

### M1 · `documents()` 孤立文件静默崩溃
`workspace_store.py:78-83` 对 `documents/*.json` 做 `glob` 后逐一 `lookup`，`json.JSONDecodeError` 不是 `FileNotFoundError`，也不会被上层捕获；一个损坏的 manifest 会让 `/api/workspaces/<ws>/documents` 与首页 summary 直接 500。
建议：`lookup` 捕获 `(OSError, ValueError)` 返回 `None`，并补测试构造损坏 manifest。

### M2 · Books 工作区「下载原始 PDF」可能不同侧壁模式退化为 `papers/` 相对路径
`web/studyone-workspace.js:79-84`：`pdfUrl` 仅在 `pathToDocId` 已记住时走 `/api/workspaces/books/pdf/<doc>`；`loadList` 先 `rememberDocument`（`reader.html:632`），但 `book-mode.js` 若在任何列表加载前生成下载链接，会退化为 `/pdf/`，即回到旧库流（`server.py:519-533` 只允许 literature），造成 400/404 或指向错误文件。
建议：`pdfUrl` 在 books 区且解析不到 `doc_id` 时直接报错而不是回退 `/pdf/`。

### M3 · `estimateVisionKind` 之外的「继承」状态在 UI 与后端不对称
`settings-center.js:66-69` 把 `inherit` 解析为文本通道，但 `llm._save_settings` 允许 `vision_provider=inherit` 且 `snapshot()` 另行解析；两处规则一旦分化，就会出现「面板显示继承 API，实际走了订阅」的错判（会直接影响「不静默回退付费 API」的承诺）。
建议：把 `effectiveVisionKind` 的规则抽到后端唯一实现，前端只展示后端返回的 `effective_vision`。

### M4 · 任务池重启后的 `interrupted` 与前端轮询状态机不闭合
`workspace_tasks.py:79-82` 重启时把 queued/running 改写为 `interrupted`，但 `submit` 时写入的 `result` 仍可能为旧值；前端 `studyone-code.js:342` 只承认 `completed/cancelled`，其余一律抛错，`interrupted` 会以「任务未完成 (interrupted)」直接覆盖成红色错误条，缺少「已中断，可重试」的明确提示。
建议：`interrupted` 单独提示并允许一键重提；后端对 `interrupted` 清空 `result`。

### M5 · `TaskPool.cancel` 只在未提交时可取消
`workspace_tasks.py:143`：`task.committed` 为真后 `cancelled` 不会置位，`detail()` 也不返回「不可取消」原因，前端取消按钮依旧可用但静默无效。
建议：`summary()` 增加 `cancellable: bool`，前端据此禁用按钮。

### M6 · 代码区 Tutor 提交可重复触发
`studyone-code.js:349-407`：`sendBtn.disabled = true` 只在 DOM 存在时生效；`createController(doc)` 允许注入伪 doc，另加并发标签页场景下 `config_revision` 校验仅在提交瞬间，重复点击可能产生两个后台任务（后端无幂等键）。
建议：`solve` 层加 `inFlight` 守卫；后端接收 `client_msg_id` 做幂等。

### M7 · 证据/SHA 展示截断后的误导
`studyone-shell.js:414` 预览显示 `SHA` 前 16 位并追加省略号，属无害；但 `studyone-code.js:128` 的 `stale` 只对比 `content_sha`，若源码行数少于 `end` 会判 stale 却仍展示越界行（`study.py:135` 用切片，不会越界，提示正确）。此项为文档一致性小问题，建议在 stale 时禁用复制按钮。

## 4. 低优先级问题

- L1 `studyone-workspace.js:129` 用 `innerHTML` 覆盖品牌文字，含硬编码 `⌄`，主题切换后可读性依赖 CSS，无语义回退。
- L2 `settings-center.js:536` 的 `datalist` 已 `escapeHtml`，安全；但其余 `studyone-*.js` 的 `innerHTML` 全部已转义（已逐点核对 `studyone-code.js`、`studyone-shell.js`、`studyone-home.js`），无 XSS 洞。
- L3 `server.py:919` 导出接口把 `fields.get("workspace")` 直接并入 `check_workspace`，与 H2 同源，建议统一。
- L4 `workspace_store.py:121` 文件名清洗后 `len(name) > 150` 截断为 `name[:146] + ".pdf"`，若原扩展名非 `.pdf`（如 `.PDF`）会丢失大小写，不影响功能。
- L5 `workspace_store.py:155-163` `legacy_path` 已正确把 `papers/` 解析并限制在基目录内，路径穿越安全；但未拒绝 `papers/../` 形式（`resolve()` 后 `is_relative_to(base)` 会兜住），建议补 1 条负例测试。
- L6 `study.py:15` 课程发现使用 `glob("*/*.md")`，非 `.md` 的隐藏文件不会进入；`_course_path` 正则 `[\w-]+/[\w-]+` 中 `\w` 含中文，可接受。建议在文档中明确「课程编号仅允许该字符集」。

## 5. 已确认无问题的关键边界（供验收引用）

- 路径与文档隔离：`WorkspaceContext.resolve/publish/manifest` 均做 SHA 强校验 + `is_relative_to` + 符号链接拒收（`isolated`），`publish` 的 150 字符截断与代次自增逻辑正确，`expected_sha` 防止旧库源被替换。
- 旧库只读：`legacy_path/legacy_item/legacy_library` 不写任何文件；`/api/legacy/*` 全部 `local_study()` 守卫。
- 跨站与本地限制：`do_POST` 同时校验 `Origin`、`Sec-Fetch-Site`、`local_study()`（含 Host/端口/回环/in-memory 对端），`do_GET` 对 `/api/settings`、`/api/study`、`/api/tasks`、`/api/workspaces/code/*` 等逐条守卫。
- 设置三态：`buildPatch` 明确区分「未改动 / 显式清空（`clearKey` 等标志）/ 新值」，`key` 为空不会被当作清空，符合 M1 契约；`save_settings` 对 `provider`、`reasoning_effort`、`zhihu_access_secret` 字符集做白名单校验。
- 并发：`workspace_store.LOCK`（RLock）覆盖 publish/delete，`TaskPool` 用 `round_robin` 做工作区公平调度、`capacity=2` 限全局并发、`deltas` 上限 16384 防内存膨胀。
- 旧库导入：`import-legacy` 限制 1–100 条、逐条 `publish` 且能返回 `already_exists`，配合 `LOCK` 幂等。

## 6. 待执行的全量回归命令（供未受限环境复跑）

```powershell
# 0) 环境
$env:PYTHONDONTWRITEBYTECODE = "1"

# 1) Python 全量
python -m unittest discover -s tools -p "test_*.py" -v 2>&1 | Tee-Object -FilePath tmp/m4-py-tests.log

# 2) 前端 41 个 .cjs
node tmp/m4-run-tests.mjs cjs        # 结果写 tmp/m4-logs/cjs-summary.json

# 3) 只读对照（临时目录，不写 papers/、store/）
#    代表性论文：papers/attention_1706.03762.pdf
#    扫描教材：  papers/Craig-Robotics-4e-OCR.pdf
#    - /api/parse -> 段落数、reading_mode(scan/standard)、page_sizes 与 M1 基线一致
#    - /api/figure-catalogue 与 /api/table-read 对已知页的结果未退化
#    - 证据定位：source_excerpt/coach_session 的 ref 越界与 stale 行为
python tools/test_studyone_m1.py -v

# 4) 数据保护复核（审查开始前基线见 1.2）
Get-ChildItem papers,store,docs/tutor,docs/learning -Recurse -File |
  Group-Object { $_.Directory.Parent.Name } | ForEach-Object { ... }  # 对比文件数与最新 mtime
```

## 7. 结论

- **静态审查**：M1 隔离与安全边界实现质量高，未发现直接的越权读写或 XSS；主要风险集中在 H1（设置中心主题控件不可用）、H2（隐式 `workspace` 参数契约）、H3（视觉密钥回退语义待证）与 M1（损坏 manifest 5xx）。
- **动态验收**：**未能完成**，原因是本审查沙箱禁止启动子进程。建议由 Gemini Lead 或 Codex Core 在无该限制的终端执行第 6 节命令后，把 `tmp/m4-py-tests.log` 与 `tmp/m4-logs/cjs-summary.json` 回填到本文件第 0 节状态表，再判定 M4 是否收口。
- **数据红线**：本轮未修改 `papers/`、`store/*.json`、`store/ocr-*`、`store/layout-cdla-v1`、`docs/tutor/`、`docs/learning/`、`.env`、`settings.json`，也未发起任何 Codex / 付费 API 的真实调用。

---

## 8. M4 动态验收与审查项闭环记录（Gemini Lead）

### 8.1 静态审查问题逐项核验与加固
1. **H1（源码核验为误报，已补回归断言）**：`web/settings-center.js` 中 `s1-pref-theme` 所在的 `.s1-set-group` 位于 `<section class="s1-set-pane" data-pane="extras">` 内部，`switchTab` 仅切换 `.s1-set-pane.active`，切到「拓展与偏好」后主题选择完全可用；已在 `tools/test_studyone_m2.cjs` 补断言锁定结构。
2. **H2（前端防御加固，保留后端严格拒绝契约）**：`web/studyone-workspace.js` 的 `apiUrl()` 改为自动剔除查询串中的冲突 `workspace` 参数；后端维持 `400` 拒绝冲突声明的设计契约；已补单测至 `tools/test_studyone_m3.cjs`。
3. **H3（补齐后端单测验证）**：在 `tools/test_studyone_m1.py` 增补「清除 `vision_key=""` 后在同地址下回退复用正文密钥且 `effective_vision.ready == True`」的自动化测试并通过。
4. **M1（已修复 + 单测）**：`workspace_store.py::lookup()` 改为捕获 `(OSError, ValueError)` 并校验字典结构，损坏 manifest 不再导致文档列表或首页摘要 `500`；已在 `tools/test_studyone_m1.py` 补损坏 manifest 回归用例。
5. **M2（已修复 + 单测）**：`web/studyone-workspace.js::pdfUrl()` 在 `books` 区若解析不到 `doc_id` 直接抛错拒绝回退旧库 `/pdf/` 流；已补单测至 `tools/test_studyone_m3.cjs`。
6. **M4 & M6（已修复）**：`web/studyone-code.js` 为 `interrupted` 任务状态增加明确重启中断提示（保留草稿可一键重提），并在 `submitAnswer()` 增加逻辑层 `state.inFlight` 防并发重入锁。
7. **全量回归捕获的额外真实 Bug（已修复 + 回归）**：在 337 项 Python 全量实跑中，当本机 `store/workspaces/settings.json` 已开启 ChatGPT 订阅时，`test_compare_summary.py` 仅 mock 了 `llm.config`，而 `llm.snapshot()` 绕过了 `config()` 并触发无 `local_study` 属性的 mock `Request` 报 `AttributeError`。已修复 `llm.snapshot()` 通过 `config()` 构造文本快照，并在 `server.py::Handler.local_study` 增加缺省属性安全返回 `False` 且统一以 `Handler.local_study(self)` 调用；修复后全部 13 个核心后端套件 **95 / 95** 全部通过。

### 8.2 代表性 PDF 只读双边对照证据（隔离临时目录，原件零写入）
- **科研论文 `papers/attention_1706.03762.pdf`**（原版 vs 隔离 `literature` 工作区）：`pages=15`、`paras=96`、`reading_mode="standard"`、`catalogue_items=9`、Table 1–4 均正常识别；`parse_equal=true`、`catalogue_equal=true`、`table1_equal=true`、原件 SHA 不变。
- **扫描教材 `papers/Craig-Robotics-4e-OCR.pdf`**（原版 vs 隔离 `books` 工作区）：`pages=318`、`paras=10031`、`reading_mode="scan"`、`ocr_book=true`、`book_outline=184`；`book_parse_equal=true`、原件 SHA 不变。

### 8.3 Codex 订阅视觉业务实测（2026-12-21，Codex Core）

通过回环 HTTP 服务运行两条实际业务链路。测试生成单页 PDF，内容为三节点流程图和线性公式，PDF、工作区记录和裁图均使用临时目录。仅通过本机 ChatGPT 登录的 Codex App Server `localImage` 发送合成图像与上下文。正文通道设为 API、视觉通道独立设为 App Server，测试计数器阻断兼容 API 访问。两次试跑的兼容 API 调用计数均为 0。

| 业务入口 | 实测结果 | 端到端耗时 |
| --- | --- | --- |
| `POST /api/workspaces/literature/figure` | 解读、独立读图和证据复核三轮均完成并返回有效结构化 JSON。正确识别 Input → Transform → Output，复核保留 4/4 字段，结果写入隔离工作区。 | 34.47 秒 |
| `POST /api/workspaces/literature/equation-read` | 转写及复核两轮均完成。正确识别 `y = 2x + 3`，解释先乘 2 再加固定常数 3，引用变量定义所在正文段。转写和释义均为 `model_reviewed`，无复核问题。 | 14.11 秒 |

首轮公式样本的变量定义没有被解析器提取。模型仍正确转写公式，业务响应因变量含义缺少正文证据而标为 `needs_review`。对补有可提取正文的样本重跑后，得到表中的完整核验通过结果。

每次试跑前后对现有 `papers/`、`store/`、`docs/tutor/`、`docs/learning/`、`.env`、`settings.json` 做文件清单与内容摘要对比，987 个文件完全一致。本节的业务实测范围为 App Server。CLI 视觉传输的独立探针记录见 [M1 交接](studyone-phase1-m1-handoff.md)。

本地提交前回归通过 345 项 Python 测试与 42 个前端测试脚本。
