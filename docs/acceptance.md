# 秘语 PPT 0.1 · 首版 Demo 验收

2026-12-19，独立分支 001-miyu-sdk。本机 Python 3.12.13，python-pptx 1.0.2，Ollama 的 qwen2.5:7b，LibreOfficeDev Impress 26.8.0.0.alpha0。没有付费模型请求、文档上传、推送或部署。未在 Microsoft PowerPoint、WPS 或其他设备做交互验收。

## 首先看这三份稿

样例文件位于本地 `out/release/`。原始输入、编排代码与推理记录在 examples 中，生成物不纳入 Git。下表中的数字来自最终导出的 PPTX 和实际渲染的 PDF。

| 样例 | 输入与制作 | 页 | 核对通过的文本框 | 其他证据 |
| --- | --- | ---: | ---: | --- |
| [土星环里的影子](evidence/saturn.json) | [NASA 资料和三张任务照片](../examples/saturn/README.md)，宿主编排 | 6 | 36 / 36 | 5 个原生图片对象，其中两处是对原图的局部放大。位置由作者确定。 |
| [同一年出生人口是增还是减](evidence/data.json) | [国家统计局公报摘录](../examples/data/births.md)和 [CSV](../examples/data/births.csv)，宿主用代码复核 | 4 | 22 / 22 | 1 个原生分类图表，5 对分类和数据与内嵌 XLSX、缓存、单元格引用相符。 |
| [秘语 PPT 如何走出原型](evidence/project.json) | [代码走查](../examples/project/review.md)与[写作要求](../examples/project/brief.txt)送入本地模型，指定单页追改，宿主校订 | 4 | 30 / 30 | [初稿](../examples/project/recorded/draft.json) 和 [单页追改](../examples/project/recorded/revised.json) 均保留。当前稿为第三版，可逐步撤销。 |

三份共 14 页、88 个文本框。已用 Impress 从对应 PPTX 转换 PDF，检查总页数、版心边界、文本区域、对比度、图表与工作簿，并逐页观看渲染。没有发现明显遮挡、裁切或乱码。全部通过 PPTX Skill 自带的 office/validate.py 检查。PPTX 内未发现外链关系。页内和讲者备注里的出处均为文本。

## 真实推理和失败恢复

1. 第一轮模型把“输入天文观察、预览人工智能发展史”对调了，且要求四页却生成五页。把材料重新分段、明确输入与预览关系，将页数和标题限制写入输出约束。第二次四页生成用时 42.5 秒，对话改标题 7.9 秒。该次推理只更改 s2 标题，其他字段全部相等。模型没有完全遵守封面副标题、结尾提问要求。宿主在第三版补充标题层级、删去冗余文字并改为现场演示问题。具体差异见 [demo.py](../examples/demo.py)。时间是单次样本。
2. 另一个公开材料任务为良渚导览，真实推理和改单页都通过。模型会遗漏指令，数字核查无法证明事件方向、语气或因果关系正确。保真场合使用直接输入或照稿排版，模型稿保留审稿环节。见[推理说明](agent.md)。
3. 取消 MIYU_MODEL 后 CLI 返回 AgentError，任务状态 failed，尝试计数 1。用同一份快照指定 qwen2.5:7b 重试，状态 ready，计数 2。再次从 ready 创建新文件，内容相同，计数仍为 2。未配置时没有生成伪稿。
4. Skill 独立演练用论文阅读讲稿，分进程建稿、重开、在预期修订号上只改 p2 标题、重新导出。前后两版第一页与第三页的 XML 和像素一致，第二页仅标题区域变化。另有项目测试覆盖撤销、重做、重开、写入中断与过期冲突。不存在依赖浏览器刷新的会话状态。
5. 将统计样例复制到测试目录，使用 python-pptx 修改原生标题、系列名称、五个分类和值，保存后再由 Impress 打开。PDF 里确认出现新标题及 100 到 500 的专用测试值，内嵌工作簿仍与缓存一致。测试值仅存在于隔离测试副本。这个验证不等于在 Microsoft PowerPoint 中操作过“编辑数据”。

## 渲染与修复

初版无头渲染器仅加载内置字体，中文出现方框。修正为 macOS 渲染进程临时指定系统和用户字体目录，未修改系统字体设置。新增 PDF 页内文字对照，区域审计配合逐页目检。识别出封面孤字、数字单位断行、照片里暗影过小，分别改进了换行规则、作者断行和可编辑放大图。对照旧 PDF 与新 PPTX 的负面样本能检测出四处文本不一致。失败时禁止把旧 PDF 当成新结果。

## 复现

```sh
uv sync --frozen
uv run --frozen ruff check src tests scripts examples
uv run --frozen ruff format --check src tests scripts examples
uv run --frozen pytest -q
MIYU_OLLAMA_SMOKE=qwen2.5:7b uv run --frozen pytest -q
uv run --frozen python examples/demo.py out/another-run --pdf
uv run --frozen python scripts/audit.py out/another-run/data.pptx
uv build -o out/packages
```

- 默认测试 124 通过，跳过一项需显式开启的真实模型测试。开启该测试的完整运行 125 通过，耗时 35.80 秒。Ruff 检查与格式检查均通过。Skill 元数据校验通过。
- 已构建 wheel 和源码包。在另一独立虚拟环境里按锁文件安装 12 个运行依赖，再仅安装 wheel，核对路径为该环境的 site-packages。兼容性检查通过，独立导入生成两页 PPTX、CLI 从 Markdown 生成四页 PPTX 并重开 .miyu。离线只凭普通 requirements 查找两个本机二进制包曾失败，使用本仓 uv.lock 的确定构件恢复。全新机器首次装依赖通常需联网。
- 原始 15 项前端内容和扩展前的 .gitignore 已逐字节比对。Trae 未提交差异与主题再次比对一致，原副本仍处于初始状态。详见[保护记录](history/README.md)。

## 下一次迭代建议

先做逐条事实核对。让模型给出每个可验证主张对应的资料片段，在预览旁展示引用和改稿差异。这样可以系统性处理这次发现的事实反转问题。录音转写、OCR、第三方 PPTX 无损导入、多系列复杂图表、多人协作和公开服务均未纳入此版。预览检查仍会漏掉细微的字距、信息密度及图表内部标签拥挤。
