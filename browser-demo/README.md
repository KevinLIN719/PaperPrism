# StudyOne 离线演示 v2

使用当前阅读页和正式版讨论模块，展示公共论文的连续讨论：文本首问、围绕上一轮的追问、结合图像的解读。回答由 `discussion.answer` 生成，不再使用旧单轮问答与图表生成 API。

页面明确标注预生成回放。静态网站不连接模型、不携带密钥，不用固定答案冒充自由问答。会话选择、消息分块、图片预览和原文引用跳转复用当前前端；点击预设图表区域进入图文讨论。任意问题和其他区域需要本地完整版。

## 本机查看

```sh
python -m http.server 8877 --directory browser-demo/dist
```

打开 http://127.0.0.1:8877 ，不要直接双击 HTML。笔记和书签保存在当前浏览器，可导出备份。

## 离线重建

```sh
python tools/build_browser_demo.py
python tools/build_style_reader_preview.py
python tools/check_demo_assets.py
```

这些命令不调用模型，不读取个人书库。公共解析种子在 `tools/demo/sources/`，新版冻结回答在 `tools/demo/discussions/`，适配器源文件在 `tools/demo/`。同一份输入应生成一致产物。

## 重新生成回答

```sh
python tools/build_browser_demo.py --refresh-models
python tools/build_style_reader_preview.py
```

此操作调用已配置的文本与视觉模型/订阅，只发送公共论文的选段和图像，不回退其他供应商。每篇三轮全部成功后原子发布新缓存；失败保留上一版完成缓存。个人笔记、配置和凭据不会导出。

## 部署

将 `browser-demo/dist` 整体部署到静态站点，或使用已有 GitHub Pages 工作流。无需后端或 API Key。本机构建不会自动发布到外网。

公共 PDF 保持原文件内容；旧问答/图表字段、旧截图和旧演示控制逻辑不再发布。真实用户历史和正式版公式、表格及图表定位基础能力保留。
