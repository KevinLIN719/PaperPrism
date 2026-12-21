# StudyOne 本地学习工作台

运行 `python server.py`，访问 http://127.0.0.1:8765/ 。保留 PaperPrism 的文件夹名、存储键和环境变量，旧书库无需迁移。

## 选择正文模型

在 StudyOne 菜单打开设置。使用 Codex 前先运行 `codex login` 并用 ChatGPT 登录。文本和视觉通道都可以选择 ChatGPT · Codex App Server、CLI 或兼容 API。保存后可分别测试连接，测试会消耗所选模型的额度。切换模型后刷新已打开的学习页。

- App Server 为每次提交建立临时线程。Tutor 支持流式显示，会重发最近五轮和本次提问。重启浏览器后，使用同一浏览器配置和同一地址恢复练习。
- CLI 需要支持 `--ignore-user-config` 的版本。两种方式都使用临时工作目录和只读沙箱。订阅失败时直接报告错误。图表和公式使用设置中心选定的视觉通道。
- 本地运行指书库和应用部署在电脑上。使用云模型时，相关材料会发往云端。App Server 会读取本机 Codex 配置，只读沙箱不能阻止所有读取或已配置的外部工具。请使用可信配置和可分享材料。

## 学习工作流

打开「Tutor 学习」。D1 从原课的待答题开始，可以展开实时源码，对照浏览器请求和后端保存函数，再提交自己的解释。导师根据当前断点反馈并追问。草稿和对话保存在浏览器 localStorage，清理站点数据会丢失。课程原件、独立验证评级和 Codex 对话不会随网页练习改变。

课程索引扫描 `docs/tutor/modules/*/*.md`，可按原模板加入其他主题。当前源码关联仅覆盖 D1。下一步可让每个模块声明自己的教材、源码和 PDF 页码，经过独立复测后再把结果写入学习进度。

## 可选 MCP 服务

在具备项目依赖的 Python 环境内运行以下命令。注册操作会修改自己的 Codex 配置，按需使用。

```powershell
python -m pip install -r requirements-mcp.txt
codex mcp add studyprism -- (Get-Command python).Source (Resolve-Path .\study_mcp.py).Path
```

仅连接可信客户端。服务通过 stdio 提供 list_papers、paper_summary 和 tutor_courses。客户端可以读取论文文件名、已保存的概览和教学断点，不提供写入和删除工具。取消注册使用 `codex mcp remove studyprism`。
