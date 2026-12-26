# StudyOne

本地文献阅读、技术书籍精读与课程/代码讲练一体化工作台。参阅 [Tutor、订阅接入和 MCP 使用指南](docs/StudyPrism.md)。

把阅读、证据与主动练习放在同一屏：在 PDF 原页做多轮图文讨论、划词翻译与多色荧光标记；在技术书籍中按章节路线推进与自测；在课程与代码空间里结合录像、课件、源码与 Tutor 完成闭环训练。

[在线体验](https://kevinlin719.github.io/StudyOne/) · [三大学习空间](#三大学习空间) · [本地安装](#本地安装) · [文献阅读流程](#文献阅读流程) · [验证范围](docs/pdf-reader-validation.md)

**在线体验**（离线演示 v2）提供三篇公共示例论文与预生成的多轮图文讨论回放、荧光标记及笔记书签体验（保存在当前浏览器本地）。导入自己的 PDF/课程录像、实时模型讨论、即时翻译、视觉解读与跨篇对照请使用本地版。详见 [演示说明](browser-demo/README.md)。

---

## 三大学习空间

启动本地服务后，可通过首页工作台或顶部空间切换器进入三个相互隔离的工作区：

| 空间 | 核心场景 | 主要能力 |
| --- | --- | --- |
| **文献阅读**（`/literature`） | 论文精读、证据核查、组会与复现 | PDF 原页段落细框定位、**多轮流式图文讨论**（按需核对原文出处）、**双击秒翻 + 5 色荧光标记**（带可调高度的即时翻译与语境精解面板）、原生表格阅读、图表框选解读、公式 KaTeX 转写与跨论文对照 |
| **技术书籍**（`/books`） | 教材章节学习与扫描件阅读 | 目录章节路线与完成度勾选、本章摘录与章后自测回顾、扫描版教材本地 OCR（PP-OCRv6 / RapidLayout / Windows OCR）及按需框选解读保护 |
| **课程与代码学习**（`/code`） | 课堂录像+课件讲练、项目源码精读 | **课程空间**：从已授权本地目录绑定「课件 PDF + 逐字稿 + 录像」自动构建知识框架与英文随堂练习，视频分段进度条**到点自动暂停练题**，右栏 `[课件 \| 源码 \| Tutor]` 同屏切换；**代码框架空间**：围绕真实项目核心片段的步骤式 Tutor 引导、游戏化技能树、本机离线语音输入与 Markdown 导出 |

---

## 本地安装

建议使用 Python 3.11 或更新版本。在项目目录运行以下命令（已有克隆可跳过前两行）：

```sh
git clone https://github.com/KevinLIN719/StudyOne.git
cd StudyOne
python -m venv .venv
```

Windows PowerShell：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py
```

macOS / Linux：

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

打开 [本地工作台](http://127.0.0.1:8765)。如需更换端口，在启动前设置环境变量 `PAPERPRISM_PORT`。

### 模型与订阅接入

1. 打开 **StudyOne → 设置**，可分别为 **文本模型** 与 **视觉模型** 选择通道（点击测试按钮时会自动保存未保存的修改）：
   - **兼容 API**：支持 DeepSeek / OpenAI 兼容接口（也可复制 `.env.example` 为 `.env` 配置 `DEEPSEEK_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`）。
   - **ChatGPT Codex 订阅**：支持本机 `Codex App Server` 与 `Codex CLI`。
   - **Google Antigravity (`agy`) CLI 订阅**：支持文本与原生多模态视觉调用，界面按模型家族自动分组并匹配可用推理强度档位。
   - 所有本机订阅通道均运行在只读隔离环境中，调用失败会直接提示具体原因，**绝不静默回退到付费 API**。
2. 界面设置保存在 `store/workspaces/settings.json`（含课程空间的正向授权根目录 `authorized_course_roots`）。
3. 首次体验文献阅读可将 `demo_papers/attention_1706.03762.pdf` 拖入或复制到 `papers/` 后点击 **解析**。**标准阅读下的原生论文会自动请求摘要和逐段模型批注**；技术书籍模式与扫描件默认不自动发起全文请求。处理敏感材料前请先阅读 [数据与模型调用](#数据与模型调用)。

---

## 课程与代码框架学习（`/code`）

- **授权课程目录**：在 **设置 → 附加功能 → 课程本地授权目录** 中添加课程所在根目录（如 `D:\Courses`）。后端仅以只读句柄访问授权目录下的固定磁盘普通文件，拒绝未授权路径、符号链接与硬链接，移除授权后立即阻断外部文件读取。
- **构建课程知识框架**：在课程页点击 **+ 导入**，新建或选择课程空间，通过快速配对或按槽位选择课件 PDF、逐字稿与录像后开始构建。流水线支持窗口级与阶段级断点续跑，构建完成后可预览 AI 推荐阶段与知识点列表，勾选发布至课程技能树，并支持单独 **重出练习**。
- **视频联动讲练**：播放录像时底部展示按知识点切分的进度条，支持 **到点自动暂停** 并一键切至右栏 Tutor 做英文随堂练习（导师采用中英混合解析，题目附带可点击跳转的课件页码与课堂时间戳来源；涉及实验代码时可在右栏 `源码` 标签直接对照本地实验代码）。
- **内置代码课前提**：内置的 StudyOne 代码框架讲义（如 `D1`）读取本地 `docs/tutor/` 目录；全新克隆且不含私有讲义目录时，可直接点击 **+ 导入** 创建自己的课程空间开始使用。未配置模型密钥时，本地 PDF 阅读、目录跳转、荧光标记与书签笔记仍可正常离线使用。

---

## 阅读技术书籍与扫描教材 OCR

进入 **技术书籍（`/books`）** 工作区即可使用教材章节阅读模式（**文献阅读（`/literature`）** 固定使用标准论文阅读模式）。扫描件与目录中有明确多章、多节结构的教材在书籍工作区中会自动适配章节路线与按需解读保护。

- **概览与路线**：随阅读位置展示当前章摘录、学习目标与章后自测；在路线中按目录跳转并勾选章节完成度。
- **区域解读**：在单页拖选框选区域，主动点击图表解读或公式转写才会把对应选区和关联文字发送给视觉模型。

### 扫描教材 OCR

**中文教材优先试用 PP-OCRv6**（独立虚拟环境，无需改动主环境）：

```powershell
python -m venv tmp/ocr-v6
.\tmp\ocr-v6\Scripts\python.exe -m pip install rapidocr==3.10.1 onnxruntime-directml==1.23.0 pymupdf==1.26.4
.\tmp\ocr-v6\Scripts\python.exe tools\ocr_book.py "D:\Books\教材.pdf" "papers\教材-PP-OCRv6.pdf" --engine rapid
```

**可选的扫描教材版面分析**（使用 RapidLayout CDLA 模型辅助区分正文、脚注和插图，请在首次打开 OCR 副本前运行）：

```powershell
.\tmp\ocr-v6\Scripts\python.exe -m pip install --no-deps rapid-layout==1.2.1
.\tmp\ocr-v6\Scripts\python.exe tools\ocr_layout_index.py "papers\教材-PP-OCRv6.pdf"
```

**Windows 内置识别**（免下载外部模型，需系统已安装简体中文 OCR）：

```powershell
.\.venv\Scripts\python.exe tools\ocr_book.py "D:\Books\教材.pdf" "papers\教材-OCR.pdf"
```

生成的带隐藏文字层副本缓存在 `store/ocr-*/` 中，打开时不自动补摘要、逐段批注或知乎检索。

### 配置知乎拓展阅读（可选）

在 **StudyOne → 设置**（或 `.env` 的 `ZHIHU_ACCESS_SECRET`）填入 [知乎开发者个人中心](https://developer.zhihu.com/profile) 申请的 **Access Secret**（无需 `Bearer` 前缀），即可在 **概览 → 拓展阅读 · 知乎** 查看相关讨论。未配置时不影响任何其他功能。

---

## 文献阅读流程

以阅读 Attention 论文为例：

| 想完成的事 | 在哪里操作 | 建议留下什么 |
| --- | --- | --- |
| 快速筛选 | **概览** 中看阅读建议、三句总结和核心主张，展开主张回查原文 | 一句研究问题和最值得验证的主张 |
| 安排精读 | **路线** 中选择快速筛选、课堂／组会或准备复现，展开全文路线 | 要回看的章节和实验页 |
| 查词与重点标记 | **双击单词**即时翻译并画下划线；**拖选词句**弹出 5 色荧光标记与翻译浮条，按需点 **语境精解** | 关键术语释义与分色荧光重点（点击已有荧光可改色或删除） |
| 理解方法 | 点击 PDF 正文段落（细线框选），在 **本段** 对照原文、批注与分层讲解 | 自己对方法的解释和仍不理解的概念 |
| 多轮深度讨论 | 在 **讨论** 面板新建或切换主题会话，围绕选段或图表截图连续追问，流式查看回答并按需核对原文出处 | 连续推导脉络与已核实的原文引用 |
| 核对图表与公式 | 在 **图表** 或直接点击原页表格、框选图片与公式（本地 KaTeX 渲染） | 数据集、比较对象、单位、指标方向和原始数字 |
| 整理与导出 | **本段 → 保存批注** 或 **笔记 → 新建笔记 / 读后回顾**，最后 **导出笔记** | Markdown 或带离线 MathML 公式排版的 HTML |

### 布局、即时翻译与阅读主题

- **自定义布局**：点击阅读器顶部 **布局**，可在「标准阅读 / 文献速览 / 精读批注 / 实验复现」预设间切换，拖拽模块至左栏、右栏或隐藏，也可一键开关 **即时翻译**、术语表、知乎拓展与看山助手。右侧底部的即时翻译面板支持拖拽顶部分隔条自由调整高度并自动记忆。
- **外观与主题**：在 **布局 → 外观与主题** 中可选柔和灰、经典白、暖白纸、豆沙绿、深色黑、跟随系统或自定义配色；勾选 **PDF 纸张跟随主题** 可在深色模式下同步柔和反转页面明暗（核对彩色热力图时建议取消勾选）。
- **原文往返与恢复**：支持 `Ctrl+F` / `⌘F` 段落搜索、页码旁 `←` / `→` 跳转历史回退、离开重开后的 **继续阅读** 定位恢复，以及解析升级后的批注原文快照重锚定。

---

## 阅读记录与备份

| 操作 | 影响 |
| --- | --- |
| 切换论文或段落 | 个人批注和笔记草稿按 PDF 内容保存在当前浏览器；荧光标记、已保存笔记与讨论会话实时持久化到本地存储。 |
| 重算摘要与批注 | 再次调用模型更新摘要和逐段批注，保留个人批注、荧光标记、书签、讨论会话和图表记录。 |
| 删除论文 | 删除项目内所选 PDF，默认保留书库记录；拖入前位于项目外的源文件不受影响。 |

**备份时请先停止服务，再一起复制 `store/`、`data/workspaces/` 和旧库 `papers/`：**

- `store/`：保存各工作区的阅读记录、讨论历史、技能树进度以及本机设置与凭据（`store/workspaces/settings.json`，**含敏感配置，请勿公开分享**）。
- `data/workspaces/`：保存新版导入到文献/技术书籍工作区的 PDF 原件，以及课程空间中上传或快照化的课件与逐字稿资产（**仅备份 `store/` 而不备份 `data/workspaces/` 会导致恢复后找不到新版上传原件**）。
- `papers/`：保存早期旧库直放的 PDF 原件。
- **需单独保管的外部与本地项**：通过「授权课程目录」外链引用的本机课程录像与外部源码不会复制到仓库内，迁移机器后需在新机重新授权对应目录；浏览器 `localStorage` 中的未提交草稿与阅读位置仅保存在当前浏览器本地；`.env` 与私有讲义 `docs/tutor/` 如在使用也请单独备份。

---

## 数据与模型调用

| 操作 | 数据去向 |
| --- | --- |
| PDF 渲染、原生文本解析、荧光标记、图表目录与原生表格提取 | 完全本地处理。 |
| 即时翻译 | 「快速翻译」请求 Google Translate 公开接口发送所选词句；「语境精解」将所选词句与所在段落发往已配置的文本模型/订阅。 |
| 摘要、批注、分层讲解、多轮讨论、课程知识框架构建、Tutor 讲练与跨篇对照 | 向已配置的 API 或本机订阅 CLI（Codex / Antigravity）发送任务所需的文本片段与上下文。不会把整份 PDF 或整部录像作为模型附件上传。 |
| 图表解读、多模态图文讨论、公式转写、课程关键帧视觉核对 | 向已配置的视觉模型/视觉订阅发送所选区域截图（或开启「用关键帧核对课件」时的最多 8 张课程视频关键帧画面）与关联核对文本。 |
| 本机语音输入 | 由本地 ASR 服务在本机处理音频，不上传外部语音云接口。 |

不要公开 `.env`、`settings.json`、私人 PDF 或 `store/` 目录。建议仅在可信的本机环境运行。

---

## 识别范围与开发验证

开发验证需安装 Node.js 22 和 Python 开发依赖。在已激活的 Python 虚拟环境中运行：

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m unittest discover -s tools -p "test_*.py"
python tools/check_public_samples.py
python tools/check_demo_assets.py
```

前端回归逐个运行 `tools/test_*.cjs`（PowerShell）：

```powershell
Get-ChildItem tools/test_*.cjs | Sort-Object Name | ForEach-Object { node $_.FullName; if ($LASTEXITCODE) { throw $_.Name } }
```

离线重建浏览器体验版静态包（不读取个人书库与配置）：

```sh
python tools/build_browser_demo.py
python tools/build_style_reader_preview.py
python tools/check_demo_assets.py
```

### 核心代码入口

- `server.py`、`store.py`、`workspace_store.py`：本机 HTTP 服务、多工作区隔离存储与增量持久化。
- `llm.py`、`subscription.py`、`discussion.py`：兼容 API 与 Codex / Antigravity (`agy`) 订阅推理、多轮流式图文讨论。
- `web/reader.html`、`web/reader-discussion.js`、`web/reading-*.js`、`web/book-mode.js`：文献与技术书籍阅读器、荧光标记、即时翻译、笔记与布局系统。
- `study.py`、`course_tracks.py`、`course_ingest.py`、`web/code.html`、`web/studyone-*.js`：代码框架 Tutor、多课程空间资产安全解析、知识框架构建流水线与视频分段讲练界面。
- `m1_parse.py`、`figure_catalogue.py`、`table_reader.py`、`equation_catalogue.py`、`figure.py`、`equation_reader.py`：PDF 版面、原生表格、图表与公式识别。

本仓库尚未声明项目开源许可证。示例论文和第三方组件的权利归各自权利人所有。
