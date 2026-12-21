# P0-3 修复 + 导入课程前端只读审查报告

- 审查人：CityU DeepSeek
- 范围：`web/settings-center.css`（唯一写入文件）；只读审查 `web/studyone-course-ingest.js`、`web/studyone-code.css`
- 回归：`tools/test_studyone_{m2,m3,phase15,phase2a}.cjs` 全部 PASS

---

## 一、P0-3 悬浮窗层级（已完成修改）

修改点：`web/settings-center.css:9`，`.s1-set-overlay` 的 `z-index: 140` → `1400`。

核实依据：
- 全站最高弹层为 `.s1-skill-modal`（`web/studyone-code.css:904`）`z-index: 1200`，导入课程弹窗正是复用该类。
- 其余层级均 ≤ 120：`studyone-shell.css:178 = 120`、`buttons.css:194 = 100`、`reader.html:95/90`。1400 高于全部，且与 1200 之间留有足够空间。
- `settings-center.css` 内 **只有一处** z-index，`settings-center.js` 只创建单一 `.s1-set-overlay` 根节点（`body.appendChild`），**无配套遮罩层**需要同步层级——原交接单中"检查是否有其他配套遮罩层"这一项结论为**无**。
- Escape 键：`settings-center.js` 的 `keydown` 只判断自身 `.open` 后 `close()`；导入弹窗不监听 Escape。两层叠放时不会互相误关闭。

**审查建议（可复现，当前测试未覆盖）**：现有 `test_studyone_m2.cjs` 没有任何 z-index 断言，本次改动属于"改了但未被测试保护"。建议补一条静态断言（放在 `test_studyone_m2.cjs`，不在我的修改范围）：

```js
const css = fs.readFileSync('web/settings-center.css', 'utf8');
const z = n => Number(new RegExp(`\\.${n}\\s*\\{[^}]*z-index:\\s*(\\d+)`).exec(css)?.[1] || 0);
assert(z('s1-set-overlay') > 1200, 'settings overlay must sit above .s1-skill-modal');
```

再加一条 e2e：先开导入课程弹窗，再点"前往设置中心添加授权目录"，断言 `#s1-set-overlay` 可见且其 `getBoundingClientRect` 与 `document.elementFromPoint` 命中的是设置中心。

---

## 二、前端只读审查发现（按严重度）

### H1（高）导入页没有任何状态反馈出口，`setNote` 在导入页全部静默
`body.innerHTML`（`studyone-course-ingest.js:1091-1146`）中**不存在 `#s1-ingest-note`**，该节点只在 manage 分支（`:1043`）出现。而所有提示都走 `setNote()`，它只写 `modalEl.querySelector('#s1-ingest-note')`（`:274`），取不到就丢弃。

后果（正是用户现场体验到的："前往设置中心添加授权目录"点了没反应、报错看不见）：
- 点 `#s1-ingest-open-auth`（`:1141`，唯一的授权入口按钮）→ 视觉无变化。
- `linkLocalAsset` 失败"绑定失败：…"、`uploadAssetFile` "上传失败：…"、`startIngest` "提交失败：…" 全部无提示。
- 仍能看到的提示，是因为 `pollOnce` 恰好调用 `renderProgressOnly()` 走了进度块——**状态提示实际被进度块兜住了**，属巧合耦合。

复现：`open({trackId:'x'})` 后断言 `modalEl.querySelector('#s1-ingest-note') === null`，再调 `linkLocalAsset('pdf','')`，观察 DOM 无任何文本变化。

建议：导入分支补 `id="s1-ingest-note" role="status" aria-live="polite"`（全文件 `aria-live` 出现 0 次）。

### H2（高）`data-close-ingest` 删除流程：监听只增不减，且点击弹窗选择器文本"关闭"以外区域安全但**下拉/输入区点"关闭"文字会命中**——实际风险是监听泄漏
`ensureModal()`（`:256-266`）只为 `[data-close-ingest]` 与 `[data-ingest-tab]` 绑定**一次**，这部分正确。但 `render()` 每次整体替换 `body.innerHTML`，重新绑定 body 内所有 listener——本身无泄漏。

**真正的泄漏点**：`bindProgressAndDraftEvents` 被 `renderProgressOnly()` 每秒调用（`pollOnce` 内部），而它绑定到 `progSlot` / `draftSlot` 的元素上；这两个 slot 的 `innerHTML` 每次被重写，旧 listener 随旧节点回收，**同样无泄漏**。

结论修正：经过实测（`grep removeEventListener` 为 0，但所有绑定都发生在会被整体替换的节点上），**未发现监听器累积**。此处撤回风险判断，改为：

**H2 保留项**：`open()` 第二次打开时 `activeTab` 重置但 `quickBox.open` / `slotPicker.kind` / `trackedPhaseStart` **未重置**（`:1262-1288`），上次遗留的目录浏览面板会在下次打开时仍处于展开态并显示上一次的旧目录内容，与当前 `trackId` 可能不一致。建议 `open()` 内重置 `quickBox = {open:false,path:null,data:null,...}`、`slotPicker.kind = null`。

### M1（中）异步竞态：快速导入与槽位选择器共用一个 `slotPicker` 状态对象，无请求序号
`browseSlotFolder()`（`:355-380`）在 `await` 前后都直接读写 **同一个** `slotPicker.data/path/loading`。若用户在请求飞行中切换到另一个槽位（如 pdf → transcript），两个并发请求都会覆盖 `slotPicker.data`，先返回的慢请求会用**错误 kind 的目录数据**渲染到当前槽位；`browseQuickImport` 同理（`:330-353`，`quickBox` 无并发保护）。
`grep` 确认代码中**不存在** `requestId / loadToken / reqSeq` 之类防御标记。

复现思路：mock fetch 让第一次请求延迟 50ms 返回 `D:\A`，第二次立即返回 `D:\B`；连续调用 `browseSlotFolder('pdf','D:\\A')` 与 `browseSlotFolder('transcript','D:\\B')`，断言最终 `slotPicker.data.current` 与 `slotPicker.kind` 不匹配即为复现成功。

建议：加 `slotPicker.seq++`，返回后比对序号不一致则丢弃。

### M2（中）槽位按钮文案/展开态与 `slotPicker` 存在双写
`[data-asset-browse]` 点击时手动改 `btn.textContent`（`:1205`）——这是对"收起目录"文案的**第二处写入**，与 `renderAssetSlot()` 里基于 `pickerOpen` 的模板（`:833`）逻辑重复。`batchLinkQuickLecture` 成功后 `slotPicker.kind = null` 并 `render()`，按钮文案会回来；但若走 `browseSlotFolder` 失败路径，`renderSlotPicker` 只刷 picker 容器、不刷按钮，文案可能停在"收起目录"而面板已空。建议统一由 render 驱动，删除手动 `textContent` 赋值。

### M3（中）`ensureTickTimer` 在 `browseAuthorized`/槽位操作期间不受影响，但 `close()` 之外无生命周期回收
`tickTimer` 仅在 `stopTimers()` 中清理，调用点：`close()`、`pollOnce` 终态、`schedulePoll` 非活跃态。**缺少**的路径：
- `visibilitychange` / `pagehide` 未监听（`grep` 均为 false）。浏览器标签页切到后台时 `setInterval` 被节流，计时胶囊会跳动不匀；页面关闭时若进度在跑，不刷新状态。
- 切换 `#s1-ingest-track` 时调用了 `stopTimers()`（`:1166`）✅ 这一处是对的。
建议补 `document.addEventListener('visibilitychange', ...)` 在隐藏时暂停 tick、可见时立即 `pollOnce()` 校准。

### M4（中）Escape 不会关闭导入弹窗
`ensureModal` 的 header 有"关闭"按钮和 backdrop 点击，但无 `keydown` 监听。用户从设置中心（Escape 可关）切回导入弹窗会形成交互不一致。建议补 Escape 处理。

### L1（低）完成态的 `备注` 丢失
进入 `isDone` 分支时（`:864-879`）直接 `return` 完成卡片，**不渲染 `errorBox` 与 `pairing` 之外的 `notes`**（pairing_notes）。`:869` 只拼 `pairing`，`:916` 那行 `配对校验：… · notes.join` 在完成态不出现。若配对有告警（如 "transcript 与 PDF 页数不一致"），完成后会被隐藏。建议完成态也带上 notes。

### L2（低）`summarizePipeline` 对 Pass C 之前的 `pct` 上限被硬编码 85
`:69` `pct = completed/total*85`，即 Pass A 跑满也只显示 85%，然后 Pass C1 直接跳到 88%。视觉上合理（预留 Pass C 进度），但若 `total === 0`（仅 prepare 阶段）`pct` 恒为 0，进度条为空。建议 prepare 阶段给一个 3–5% 的非零下限，避免用户以为卡死。

### L3（低）`:108-115` 的 `formatDuration` 在跨小时时显示为"120分00秒"
`:41-47` 只处理到分钟。Pass C 若单次超过 60 分钟（拆分后应不会，但保留兜底），建议 `h小时mm分`。

### L4（低）XSS 面已基本安全
所有插值都经 `esc()`（`renderQuickImportMarkup`、`renderAssetSlot`、`renderProgressBlock` 等）；`data-*` 属性经 `esc` 转义后由 `dataset` 读回。**仅** `:931` 的 `#s1-publish-stage` 用固定 `value="stage-1"`，无风险。此项**未发现可利用点**，记录在案。

---

## 三、与 P0-1 / P0-2 的契约核对（供 Codex Core 参考）

前端已就绪并兼容以下字段，后端**必须**提供否则进度块降级：
- `pipeline.stage` ∈ `prepare | pass_a | pass_c_outline | pass_c_exercises | pass_c | complete`
- `pipeline.stage_label`（如 `正在生成练习题与解析（节点 2/6）`）
- `pipeline.stage_started_at`（float epoch 秒，用于计时胶囊）
- `pipeline.stage_progress` `{done,total}`
- `pipeline.active_window` / `pipeline.window_started_at`（Pass A 单窗计时）

注意：`syncStageTimer`（`:195-219`）在 `status` 非活跃时会清空 `trackedPhaseKey`，因此后端若在**同一秒内**从 `pass_a` 直接跳 `pass_c_outline` 且不带 `stage_started_at`，前端会退回本地计时（`:213`），表现为计时从 0 重新开始。**后端务必每阶段写入 `stage_started_at`**。

---

## 四、复现与验证清单

```bash
# 1. 全量前端回归（当前全部通过）
node tools/test_studyone_m2.cjs
node tools/test_studyone_m3.cjs
node tools/test_studyone_phase15.cjs
node tools/test_studyone_phase2a.cjs

# 2. 验证 H1（导入页无状态出口）
node -e "..." # 见第二节 H1 的复现断言

# 3. 验证 P0-3 真实层叠
# 浏览器打开 /learn → 打开导入课程 → 点「前往设置中心添加授权目录」
# 断言 document.elementFromPoint(中心点) 落在 #s1-set-overlay 内
```

## 五、结论

- P0-3 层级问题**已修复**（1400 > 1200），无配套遮罩层，Escape 无冲突，回归通过。
- 前端审查共发现 **H1、H2 两项高危**、**M1–M4 四项中危**、**L1–L4 四项低危**。其中 **H1 直接对应"点按钮没反应"的用户现场症状**，建议最高优先级处理。
- 我未修改 `studyone-course-ingest.js` / `studyone-code.css`（不在我的修改范围），以上均为待领队分派。
