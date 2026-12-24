# 旧接口退役与离线演示 v2

用户决策：群消息 165 同意删除旧 API，以新逻辑重建离线演示并删除旧相关内容。

## 已实施

- 删除 `/api/ask`、`/api/figure` 在线路由及工作区前端映射；删除无前端消费者的旧 `/api/library` HTTP 入口。`store.library()` 仍服务 MCP，不删除。
- 删除 `ask_pipeline.py`、`llm.ask`、`llm.search_query` 以及两份仅验证旧单轮生成链的测试。`study.py` 源码白名单改指向 `discussion.py`。
- 离线构建改为调用正式版 `discussion.answer`：首问、基于上一轮的追问、带图片的视觉解读。无隐式模型/供应商回退。
- 构建输入移到 `tools/demo/sources/` 的公共种子，校验文件名/ID、PDF SHA-256、范围及公共目录归属，不再读个人 `store/`。冻结新回答在 `tools/demo/discussions/`。
- 静态适配器和控制脚本有规范源文件 `tools/demo/demo-{adapter,controls}.js`，不再把 `dist/` 当源文件。
- 重建 `browser-demo/dist/`、`docs/frontend-style-preview/minimal.html` 与其依赖目录。删除旧 `ask`/`figure` 数据字段、旧独立截图、未完成机器人样本的旧发布副本，以及不被阅读页引用的旧脚本。原 `demo_papers/` PDF 不动。
- 静态演示复用现有讨论 UI，显示多轮对话和图片；可切换论文、定位引用/原图、保存本浏览器笔记/书签/荧光标记。实时自由问答明确锁定，接口请求均截断，不冒充实时生成。
- 修正静态模式误用工作区 PDF URL，使用相对当前 `document.baseURI` 的公共 PDF 路径；同时兼容工作区 API 前缀。

## 生成结果与额度限制

- 两篇真实完成：经济学 `Generative AI at Work`、Transformer `Attention Is All You Need`，各三轮，共六轮，其中两轮为真实视觉解读。
- 机器人样本在第二轮发生 agy 订阅错误。诊断读取到 Gemini 周额度剩余约 0.75%，五小时约 94.97%；错误本身未提供足够细节，不能断言一定由周额度导致。
- 停止新增模型调用，不切换供应商、不填补旧答案。机器人种子保留供将来显式刷新；本次目录仅发布两篇完整 v2 样本。
- 默认构建无模型调用；显式 `--refresh-models` 才重新生成。每篇全部成功后原子替换冻结回答，失败保留已有完整结果。

## 保留边界

- 图表通用几何校验、历史图表位置修复、公式/表格依赖和独立评测工具仍使用 `figure.py` / `figure_check.py`；删除的是旧 HTTP 入口与演示对旧生成链的依赖，未破坏通用引擎与历史读取。
- `ask_check.py` 仍是讨论的手动文字核对，不属于被删除的旧自动核对管线。
- 旧项目计划/审查文档作为历史记录不批量改写；真实书库、课程、设置和只读教学资料无迁移或清理。

## 验证

- Edge 独立临时配置真实运行 `browser-demo/dist`：经济学 PDF 加载、2 个 canvas、3 轮讨论；切换 Transformer 后 PDF 正常、3 轮讨论、1 张消息图片；Runtime 异常 0。此前单纯虚拟时间 dump-dom 不能等待 Worker 完成，未将其算作成功。
- 全部 45 项前端测试通过；新增断言覆盖工作区前缀、禁止静态自由问答、localStorage 不能覆盖公共解析/讨论/设置、荧光标记保存。
- 静态资源与 PDF 原始哈希检查 121 项通过。
- 离线重复构建：最终代码下发布目录和预览依赖目录全部文件内容哈希变化 0。
- Ruff、`git diff --check` 通过。
- Python 最终全量回归 371/371 通过，195.021s；随后公共种子校验重构的相关 8 项测试也通过。
- CityU DeepSeek MCP 两轮审查：第一轮实际代码与第二轮修正说明复审。确认并处理静态 PDF 路径、种子一致性/哈希、浏览器存储白名单等问题；未把辅助模型推测当作事实。

## 复现命令

```powershell
python tools/build_browser_demo.py
python tools/build_style_reader_preview.py
python tools/check_demo_assets.py
python -m http.server 8877 --directory browser-demo/dist
```

打开 `http://127.0.0.1:8877`。构建不会自动部署、提交或推送，也没有重启用户的应用服务。
