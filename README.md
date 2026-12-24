# 秘语设计引擎 · Miyu Design

> 当前为公开测试素材分支。查看 [全部素材索引](out/README.md)、[六组对照图](out/v12/review-book/png/)及[视觉评论写作任务](out/v12/WRITING.md)。下文的操作说明来自主分支，归档结果无需重新运行。

把一份讲稿变成可编辑的 PowerPoint，把一组标题、正文和图片排成海报，或检查已有设计里的文字有没有被裁掉。**秘语是可以在本机运行的排版与检查工具**，可以在终端、Python 项目里使用，也可以交给 Codex、Kimi Code 等助手调用。

**第一次用，建议先跑下面的四页 PPT 示例。** 有现成讲稿就能用，不需要模型、API Key 或网页账号。

> 这个仓库最初叫 VibePPT。你在 [GitHub Pages](https://zhongxiaomi06-sudo.github.io/vibe_ppt_zxm12138/) 看到的是[早期网页原型](legacy/frontend/)，其中的语音、生成进度和协作只做了界面演示。当前引擎在 [src/miyu](src/miyu/)，可以实际导出文件。

## 先做一份可以改的 PPT

准备好 [uv](https://docs.astral.sh/uv/) 和 Git。项目支持 Python 3.11 及以上，仓库默认使用 3.12。首次安装依赖需要联网。

```sh
git clone https://github.com/zhongxiaomi06-sudo/vibe_ppt_zxm12138.git
cd vibe_ppt_zxm12138
uv sync --frozen
uv run --frozen miyu build examples/quick.md --save out/start.miyu -o out/start.pptx
```

打开 `out/start.pptx`，你会看到封面、两种文件的对比、改稿步骤和结尾。文字可以在 PowerPoint 中继续编辑。保留同目录的 `start.miyu`，它记录了原始材料、页面编号和修改历史。

**只改第二页。** 以下命令适用于 macOS、Linux 或 Git Bash，使用刚创建的项目。

```sh
uv run --frozen miyu show out/start.miyu
uv run --frozen miyu edit out/start.miyu p2 '{"title":"演讲时带哪一份文件？"}' --if-revision 1
uv run --frozen miyu export out/start.miyu -o out/changed.pptx
```

对比 `start.pptx` 和 `changed.pptx`。原文件保留，第二份的第 2 页换了标题。已有项目先用 `show` 查看页 ID 和当前版本号。重新运行整套示例时请换一组输出文件名。

换成自己的讲稿时，照着 [quick.md](examples/quick.md) 写就行。用 `#` 写封面，`##` 开新页，每页最多四个列表项。需要在另一台电脑上展示时，可安装 LibreOffice，在导出命令末尾加 `--pdf` 检查实际版面。PPTX 没有嵌入字体，换机可能改变换行。

## 按手头的任务选入口

| 你手里有什么 | 秘语能帮你做什么 | 入口 |
| --- | --- | --- |
| 讲稿、数据表、来源说明 | 把结论和证据放进同一页，保留可编辑图表 | [数据和图表](docs/briefs.md) · [读取资料](docs/inputs.md) |
| 已有 PPTX | 换配色，或指定哪些页重排，再对照导出的效果 | [换样式](docs/global-studio.md) · [逐页重排](docs/narrative.md) |
| 海报文案或静态界面 | 测量文字，比较构图，检查遮挡、溢出与对比度 | [静态排版](docs/design-quality.md) · [输入示例](examples/quality.json) |
| 多个创意或多个尺寸 | 先确定要交几种创意，再检查每稿必需内容和横竖版适配 | [交付范围](docs/delivery-scope.md) · [如何区分两类需求](docs/intent-review.md) |
| 活动名单 | 生成可编辑名牌和印刷用 PDF | [名牌与拼版](docs/identity.md) |
| 自己搭好的 3D 场景 | 调整相机取景，导出支持的模型和贴图 | [取景](docs/space.md) · [GLB 导出](docs/extract_scene.md) |

## 再试一张海报

[示例文件](examples/quality.json) 给出了画幅、文案、文字角色和配色，没有指定坐标。秘语会尝试不同排法，用浏览器实际渲染，比较结果并保留原稿。这个示例还需要 Node.js、npm 和 Chromium，在仓库根目录运行。

```sh
npm ci --prefix experiments/latin-ui --ignore-scripts
experiments/latin-ui/node_modules/.bin/playwright install chromium
uv run --frozen miyu make surface examples/quality.json -o out/poster --optimize
```

打开 `out/poster/index.png` 看选出的版面，用 `authored.png` 对照初稿。`report.json` 记录选择理由和检查结果。看到 `needs_review` 要人工复核，`verified` 只代表已覆盖的技术检查通过。

## 和 AI 助手一起用

例如，你想把一份周报做成三页演示。可以让助手先从原文找出三个结论，给每个结论标上证据，再调用秘语排版。你看完以后，可以指定只改某一页。

- **Codex 或 Kimi Code** 按[接入说明](docs/bridge.md)配置本地工具。助手负责理解意图、整理内容，秘语负责测量、排版、导出和检查。插画与事实依据由你或助手提供。
- **Python 项目** 使用 [`miyu` 模块](src/miyu/__init__.py)，从[带原生图表的示例](docs/briefs.md)开始。命令行可用 `uv run --frozen miyu --help` 查看。
- **隐私** 上面两个示例在依赖就绪后可离线运行。接入外部助手时，请先确认它能读取和发送哪些材料。需要本机模型起草时再按 [Ollama 说明](docs/agent.md)配置。

## 目前做到哪一步

当前版本为 **0.12.0rc1**。判断两个创意是否真的不同，仍需要看成图。比如同一张活动海报做成横版和竖版，可以满足两个尺寸的要求，但只算一个创意。秘语能核对每稿必备内容、记录评阅意见，最终选稿由人决定。

- [六组设计需求的对照记录](specs/013-delivery-scope/verification.md)列出了成功和失败案例。现有结果尚不能证明不同模型能达到相同审美水平。本分支含[公开对照册](out/v12/output/pdf/Miyu-six-briefs.pdf)，不含私人资料和完整运行环境。
- [字体扩展](specs/014-everyday-design/)与[交互式前端检查](specs/015-codex-proof/)仍在开发。现在可以检查固定画幅的静态稿，弹窗、滚动、跨屏宽回放尚未整合成可用的 `miyu proof` 命令。[实验草稿](experiments/pending/)与正式入口分开存放。
