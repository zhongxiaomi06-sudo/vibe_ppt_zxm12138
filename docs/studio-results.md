# 秘语 0.2 本地验收与同稿对照

2026-12-19 在独立副本的 002-design-engine 分支执行。保留首版与 Trae 原目录。未推送、发布、调用付费服务或上传材料。所有成品、项目和临时实验文件都留在 out 下，不随 Git 推送。

## 先看结果

[逐页对照 PDF](../out/release-v2/compare.pdf) · [四组封面](../out/release-v2/covers.png) · [三轮改稿](../out/release-v2/edits.png) · [本机复测数据](../out/release-v2/results.json) · [原始选择与最终正文](evidence/studio.json) · [留存的复测记录](evidence/studio-runs.json)

| 材料 | 秘语 PPTX | PPT Master 同稿 PPTX | 主要观察 |
| --- | --- | --- | --- |
| 天文观测 | [6 页](../out/release-v2/science.pptx) | [6 页](../out/release-v2/master/science.pptx) | 同一 NASA 照片，秘语测暗部放标题；两处人工标注放大点让听众更容易找影子。末页补可编辑几何示意图。 |
| Apple 财报 | [5 页](../out/release-v2/business.pptx) | [5 页](../out/release-v2/master/business.pptx) | 秘语在封面直接标出三年数据，结尾突出净增额。对照组保留纵轴，更适合逐刻度核对。两边各有两个带工作簿的原生图表。 |
| 源码走查 | [5 页](../out/release-v2/code.pptx) | [5 页](../out/release-v2/master/code.pptx) | 秘语用输入与预览的反差开场。第二页仍在解释相同例子，讲者可以酌情合并。 |
| 项目周报 | [5 页](../out/release-v2/week.pptx) | [5 页](../out/release-v2/master/week.pptx) | 封面从最后一项指标中提取数量，内页展开 3 项记录。最后一项未必总是最重要，需要业务人员判断。 |

预览来自 LibreOffice Impress 打开 PPTX 后生成的 PDF。已逐页检查两边共 42 页，未见明显越界、乱码或标题被遮挡。未在 Microsoft PowerPoint、WPS 或其他操作系统现场验证。没有进行观众喜好盲测。

## 模型到底做了什么

- Ollama 0.30.7，本机 qwen2.5:0.5b，ID a8b0c5157701，494.03M 参数、Q4_K_M。温度 0，seed 42，输入输出仅经本机回环。未用更强模型代做推理。SDK 不读取 Skill，模板对照另用隔离环境。
- [实验材料](../examples/studio/README.md)是手工核对的中文原文摘记、标题、段落、项目条目、代码节选、两表和配图，非原始整本论文或未整理的代码库。模型选标题、证据、关系和代码行，程序按证据重排。首张标题来自材料，按段落顺序讲，讲者备注保留原文。没有逐页手调导出文件。
- 17 个段落里模型在 6 个段落重复选择同一句作标题和支持句，16 次将意图选为 explain。去重、指代、问句、长度、证据数字和讲者指令规则改变了 **12 个标题**。这套测试证明了可复核的抽取和排版，尚不能证明开放式写作能力。规则是看过首轮结果后迭代的，四份材料属于开发集。
- 4 种材料各独立推理 3 次，比较 8 对完整文稿和 42 对逐页像素，所有页面字段及对应像素一致。另比较 4 张封面的 6 对占用网格，相似度范围 0.336 至 0.489。旧版数据和项目封面为 0.929，不同内容组合不能解释为审美分数的提升。
- 生成时间仅计 SDK 取材与本地推理，后两轮每份 2.24–3.17 秒。首轮天文和财报因与 SVG 测试共同排队达到 60.25 和 27.53 秒，未纳入速度结论。排版、文件导出、启动 Impress、生成 PDF 和检查另计。
- [额外纯文本验证](../out/v2lab/plain.pdf)直接读取[第一版的审查笔记](../examples/project/review.md)。最初有两对页面过于相似，新增引文与平行句识别后重新推理，形成 4 页，检查无警告。该项未纳入同稿对照。

## 稳定性、可编辑性与对照边界

1. 周报第 3 页连续三轮重开并改标题、正文、标题。第一轮模糊修改曾选错重点。最终试验改用可验证的原文短语，前两轮选对，第三轮模型选择与指令不一致，程序根据原文唯一短语纠正。自动重排与先固定构图各做了一组三轮，未选 4 页共 24 次逐页比较未发现漂移。长标题在自动模式下触发第三页重排，固定后始终保持分栏，字号与分行仍会自动适配。撤销和重做后重开一致。不能保证模糊改稿自动命中。
2. 秘语 119 个文本框逐区域核对，5 个照片对象含两处放大，两个图表共 6 个数值与工作簿匹配。独立测试副本把财报第 2 页的标题、分类和数据改为测试值，再由 Impress 转 PDF，能读回新标题和数据。封面折线是多个可编辑形状，不随内页工作簿联动。仅修改 PPTX 不会回写本地项目。
3. 新建缺模型任务时退出码为 1，未生成 PPTX；指定本地模型后同一任务第二次执行恢复并通过 PDF 检查。这次故障演练使用内容重排调整前的开发包。旧版项目可重新打开。锁文件、项目、任务包含或关联本地素材，交付前请核对备注。
4. [PPT Master 7.3.0 的实跑方式](master.md)为同一个 Deck 交给官方模板、图表、SVG 检查与原生导出工具，两边的输入摘要一致。对照组脚本决定原型映射、字号适配、补充副标题和配色，模板组 4 份共 21 页可打开，64 个文本框、3 个图片、2 个图表。上游财报图表有两处字体继承冗余建议，成品检查提示两页图表相似，两者均未阻止交付。没有运行完整版宿主 Agent，不能据此判断其上限。
5. 独立的 4 张文字封面直写实验中，模型使用上游风格说明与部分 SVG 规范，每张至多两次。天文、周报未过本地安全白名单，代码遇到上游坐标检查和 XML 错误，财报通过上游检查并导出，但矩形遮住标题，真实渲染检查抓到 10 个字形区域没有对比。带反馈复测财报第一轮复现遮挡，第二轮丢失全部文案。最终没有一张通过全部门槛。原始失败样本仅在实验目录保留，不混进交付稿。
6. 180 项 pytest 通过，1 项旧版 7B 本机推理测试未启用。Ruff 检查、格式、锁文件、构建和独立安装复核通过。已单独运行上述真实 0.5B 试验。当前 20 条设计规则仍有重复风险，尚未覆盖长文自动摘要、多系列报表、任意原生 PPTX 无损导入或跨设备字体替换。

## 复现

先按[对照说明](master.md)在 out/v2lab 准备固定上游与隔离环境，在没有同名文件的新输出路径运行下列命令。当前机器第一轮保存在 out/v2lab，修改后共用文稿保存在 out/v2-final，财报直写反馈重跑在 out/v2-final/feedback。发布预览目录为 out/release-v2。

```sh
uv sync --frozen
uv run --frozen python examples/studio/run.py out/recheck/content --repeat 3
uv run --frozen python scripts/studio_evidence.py out/new-proof --lab out/recheck --repeat 3 --edits
for case in science business code week
do
  uv run --frozen python scripts/benchmark_master.py "$case" --mode template --input "out/recheck/content/$case.json" --output out/recheck/master
  uv run --frozen python scripts/benchmark_master.py "$case" --mode direct --input "out/recheck/content/$case.json" --output out/recheck/master
done
uv run --frozen python scripts/compare_studio.py out/new-proof --master out/recheck/master
uv run --frozen pytest -q
uv build -o out/new-packages
```
