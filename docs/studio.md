# 使用秘语设计引擎 v2

本地 Ollama 提供小模型，Python 包内完成资料检查、选句约束、排版、生成、重开与改稿。无需启动网页。不会读取任何 SKILL.md。首次安装模型需自行选择本地模型并下载，推理请求只到 127.0.0.1。下面的命令用于此独立副本，已有同名项目、任务请换新文件名。

```sh
uv sync --frozen
ollama list
uv run --frozen miyu design out/first.miyu --brief '和财务同事解释增长来自哪里' --model qwen2.5:0.5b --source examples/studio/business.md --source examples/studio/sales.csv --source examples/studio/services.csv -o out/first.pptx --pdf
uv run --frozen miyu explain out/first.miyu
uv run --frozen miyu revise out/first.miyu s2 '固定构图'
uv run --frozen miyu edit out/first.miyu s2 '{"title":"增长来自哪项业务？"}' --if-revision 2
uv run --frozen miyu export out/first.miyu -o out/revised.pptx --pdf
uv run --frozen miyu undo out/first.miyu
```

- design 保存项目、可恢复任务与 PPTX。可选 --pdf 需要 LibreOffice，触发重新渲染和自动检查。渲染失败时项目可用 export 重试。生成失败用 miyu retry out/first.job.json out/first.miyu --model qwen2.5:0.5b 恢复，再导出。ready 复用已验证结果，失败则从材料快照重做整份选择。
- 传入一份普通短文或多份命名来源。可省略文件，直接把口述原文作为 --brief。首行可选 # 标题，空行划分话题，较长段落每五句一组。每段可附二至四条 `- 名称 | 说明`，或 `![说明](附件名)`。附件名只匹配显式传入的文件名或来源 ID。素材格式见 [输入规范](inputs.md)。CSV 第一行必须说明指标、单位，支持单系列。图片没有自动识物，科学照片的细节位置由提供者标注。单张图片需配说明。
- 本版为抽取式。模型在每一组原句中选重点、辅助句和关系，有代码时可选证据行。程序把含悬空指代、过长或明显是讲者指令的句子降权，按提问和原文位置调整权重。选了相同句时从其他句中优先找有数据支持的说明，并保留模型原始选择。原文中连续出现的“某个环节时，操作”句式可提取为并列记录。条目页正文移入备注。文内数字不经模型重算。讲者备注是原文段落加来源，不是自由发挥的完整演讲稿。主标题取输入标题或短原句。不要将材料里的数字真实与否、视觉语义和陈述逻辑视为自动验证过的结论。
- 每个来源最多 8000 字，每句上限 360 字，每组需有一句不超过 96 字的候选标题，最多 40 组。传入长篇或复杂表格前建议先做内容筛选。项目和任务包含材料明文，只在本机保留。交付前检查备注里的原文与来源。
- 固定构图、换个构图、解除固定是确定性命令，不调用模型。也可在 edit 中把 composition 设为 explain 列出的可行候选名或空字符串。已固定的构图容纳不下新文字时，命令会失败，旧项目保留。普通 revise --model 按要求从该段原文选另一句作标题，指明正文时改正文。连续三字以上的唯一原文短语可以纠正选句。引号指定精确文案时直接用原话并检查数字，不计为模型写稿。复杂改写请直接 edit。改动不自动重写讲稿，讲者可单独修改 notes。
- 原始方向、引用、图片与图表绑定锁定。修改入口按稳定 ID 隔离，主题和页序的整稿调整会影响页码等全局信息。模型可能选错句或不理解指令，先看差异再交付。用户直接手改文字不受原句约束。旧版 generate、compose 和导出仍可用。

## SDK

```python
from miyu import design, explain, export_pptx, read_sources
sources = read_sources(["examples/studio/code.md", "examples/studio/prototype.jsx"])
deck = design("向开发者讲解输入与预览的差异", sources, model="qwen2.5:0.5b")
print([page["chosen"] for page in explain(deck)])
export_pptx(deck, "out/walkthrough.pptx")
```

[知识库及取舍](../specs/002-design-engine/research.md) · [排版评价](critique.md) · [同稿对照](master.md)
