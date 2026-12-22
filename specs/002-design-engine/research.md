# 002 设计决策和复用审查

## 如何界定这次实验

[AutoPresent 表 3](https://arxiv.org/html/2501.00912v2#S4.T3) 的单页程序生成实验说明专业工具可以改善小模型生成代码的执行率，无法据此推断演讲质量。秘语把模型的权限缩到原句、关系、补充句和代码行的选择，避免让模型生成文件结构或计算数据。原文顺序和小节边界由输入保留。需单独测量内容理解和版面一致性。
[SlideAudit](https://arxiv.org/abs/2508.03630) 的研究给出设计问题分类，把明确缺陷写成反馈比泛泛问模型“好不好看”更有用。本版没有把模型美学分用作验收。
[宾州州立大学技术演讲实验](https://pure.psu.edu/en/publications/how-the-design-of-presentation-slides-affects-audience-comprehens/)启发了讲稿和屏幕信息分开处理。复述和理解仍需人的反馈。

## 开源决策

- [PPT Master](https://github.com/hugohe3/ppt-master/tree/76eee170649692a55dba5eea6c172a8cedca9483) 的 scripts/diagram_layout/colors.py 与 scripts/recall_matching.py 是独立标准库模块。原样纳入 src/miyu/vendor，保留 MIT 许可。前者做可读色和明度计算，后者做中英文标签召回。svg_to_pptx 要求上游整套环境，只在隔离基准中调用。[对照细节](../../docs/master.md)记录哪些是脚本选定的模板、哪些是模型生成的 SVG。未移植模板资源和第三方素材包。
- [Kiwi](https://kiwisolver.readthedocs.io/en/latest/basis/basic_systems.html) 直接作为运行依赖求解宽度与间距。跨栏文字上限、边界与重叠是硬约束，比例与网格是偏好。参考 [Penrose](https://penrose.cs.cmu.edu/docs/ref/constraints) 的约束与目标分离，未引入它的 TypeScript 运行时。
- [AntV Infographic](https://github.com/antvis/Infographic/blob/5e456896e2c9731c5f031a9a6b50c36eb856f585/src/designs/structures/relation-dagre-flow.tsx) 按真实节点尺寸组织流程。当前原生形状足以表达简单关系，避免为少量图示再引入浏览器。复杂图示仍可能需要外部工具。
- [PPTAgent](https://github.com/icip-cas/PPTAgent/blob/1231d7c043af6596bb6291cd93a645d9b07e7088/skills/pptagent/scripts/pptagent_runtime/core.py) 启发了检查实际导出物和记录渲染摘要。秘语保留每次 PPTX、PDF 的哈希和每页像素摘要。没有将其他模型的视觉评论当作本地小模型的能力。
- [Pillow](https://pillow.readthedocs.io/en/stable/reference/ImageFont.html#PIL.ImageFont.FreeTypeFont.getlength)、[uniseg](https://uniseg-py.readthedocs.io/en/latest/linebreak.html)、[jieba](https://github.com/fxsjy/jieba) 分别负责字体测量、Unicode 断行边界和中文词边界。按 [W3C 中文排版需求](https://www.w3.org/TR/clreq/) 校验常见标点与数字单位。字体通过本地 fontconfig 按字族和 TTC 索引选择，不打包个人字体。

## 设计知识来源

| 观察 | 提取的原则 | 运行位置与反例 |
| --- | --- | --- |
| [Duarte 舞台演示](https://www.duarte.com/approach/case-studies/reimagining-event-presentations-to-tell-a-visionary-story/) 的主视觉留白 | 在照片可见裁切区域计算低纹理暗部，文字可进入安静区域 | negative 在白底、高纹理或有副题时退出。plate 让证据图和文字分栏 |
| [Pentagram 的 Deloitte Insights 体系](https://www.pentagram.com/work/deloitte-insights) | 统一字阶与视觉语言，保留图表几何差异 | palette、facts、band、plot。时间顺序不可靠不绘制趋势 |
| [Storytelling with Data](https://www.storytellingwithdata.com/blog/when-one-deck-has-to-do-double-duty) | 让主张、证据和细节分工 | 页面显示有限原句，整段保存在讲者备注。文稿不能按报告全文阅读 |
| [Datawrapper](https://www.datawrapper.de/blog/text-in-data-visualizations) | 把单位和标签放在数据附近 | 图表保留分类与数据标签，曲线封面直接标值，禁止把不同单位画成同量纲柱形 |

知识库维护入口为 [knowledge.py](../../src/miyu/knowledge.py)，规则含适用证据、意图、权重、收益和退让条件。[composition.py](../../src/miyu/composition.py) 将规则转为原生页面，按测得的行数和字号下降扣分。各项分数只用于单页候选排序，没有外部美学意义。输入资产的内容、文本长短和模型关系判断共同影响结果。新增规则需要补适用例、反例、真实渲染和未选页面不漂移测试。

## 试验缺口

整理后的短文只能测受控条件。另取未整理的长论文、陌生行业数据、纯代码库，用等额预算比较预处理投入、可讲性和错配率，才足以判定一般使用价值。没有把同一环境固定采样的重复成功当成跨用户成功率。
