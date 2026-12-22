# 逐页设计与原生图表

0.4 引入 scene/1。作者或宿主先决定每页要讲的关系、删减范围、证据和讲稿，然后交给本地编译器排版。只需要保留原布局换色时可以继续用 restyle。两种入口彼此独立。已有文件不会被覆盖。

## 在本地运行

```sh
uv sync --frozen
uv run --frozen miyu inspect source.pptx > evidence.json
uv run --frozen miyu scene-schema > scene.schema.json
uv run --frozen miyu recompose source.pptx plan.json -o revised.pptx --pdf
uv run --frozen python scripts/audit_narrative.py source.pptx revised.pptx revised.pdf --json audit.json
```

inspect 的输出包含原文和图表缓存，请按私人资料保管。供作者提取数据使用。它不会把长文自动变成页面计划。设计计划按原文件的 SHA-256 和从 1 开始的页号绑定。小样可运行 [examples/narrative.py](../examples/narrative.py)。新建示范文件需传空目录名。

```python
from pathlib import Path
from miyu import recompose
from miyu.narrative import read_plan

report = recompose(Path("source.pptx"), Path("draft.pptx"), read_plan(Path("plan.json")))
print(report["changed"], report["scene_metrics"])
```

保留原件和最后满意的计划。下一轮只改计划里的目标对象，换新文件名重新编译。若要继续用 PowerPoint 手动修订的结果，应先单独保存，再从新文件重新提取资料。计划不合并输出文件中的手工改动。散列不同会停止。

## 页面如何构成

每张选中页都从原始关系表重建。逻辑画布为 960 × 540 pt，按稿件同比例缩放。box 依次为左、上、宽、高。先叠背景和线稿，再放文字和源图表。阅读区相交、后绘实心块遮挡已有阅读区、字号降至下限仍排不下、缺失图表或组合图不同分类等情况会拒绝生成。自定义曲线路径仍须目检。

| 内容 | 输入 | 引擎行为 |
| --- | --- | --- |
| 论点、注释及讲稿 | text、notes | 按字体度量和中文断句排版。notes 省略时保留，显式提供时需原页有独立备注部件 |
| 共享阅读行 | row | 子元素可为文字或图表。以子 box 的宽为最低列宽，求解四个候选比例，比较字号、行数及需求宽度。子元素最终共用行的高度 |
| 条件分支 | relation，含 origin | 分离共同起点、条件、原因与结果。测量最长词组，计算三列和连线的对应位置 |
| 时间或过程 | relation，省略 origin | 沿一条连续路径展开两个至四个时点。各位置只表达顺序，不代表数值 |
| 可以比较的数量 | bars | 正值按共同的零基线和最大值绘制，保留原始小数位。零值只显示标签 |
| 估计值与区间 | intervals | 使用给定刻度投影点和上下界，标签优先避开刻度线。拒绝反向区间、越界值和不能区分的端点 |
| 原生图表 | chart | 每个源图必须且只能出现一次，index 按原页图表顺序从 1 计。可重定位和设置色标。保留系列、公式、缓存、关系及嵌入工作簿 |
| 数据矩阵 | table | 生成 PowerPoint 原生表格，在每个单元格里测字、断行 |
| 主题插画 | vector、rect、oval | 直接生成可编辑的 DrawingML。路径坐标相对其 box。输入不执行代码 |

bars 和 intervals 适合原先只存在于文字中的数字。字符串形式的 marks 数值是这类图形的几何依据。改计划后重编，位置与读数一起更新。在 Office 内它们是形状和文字，不会像源图表一样打开 Excel。跨页文字、表格和备注支持从图表缓存取值。例子 {{v:2:1:1:3}} 表示第 2 页第 1 图第 1 序列第 3 点。{{bp:2:1:2:3:1}} 将相同分类第 2 序列减第 1 序列，按百分点乘 100 转为基点。输入应为百分数读数，例如 1.25 表示 1.25%。这些是编译时快照，导出后编辑工作簿不会自动更新独立文本框。数值引用范围和结构可验证，单位选择与事实出处仍由作者审查。

## 模型可以修改什么

[工具契约](../specs/004-narrative-layout/contracts/tools.v2.json) 的 miyu_recompose 接收 inbox 中的 filename 和 plan_filename。可选 links 只对唯一声明 host_editable 为 true 的 relation 生效。每条需给 when、why 和 result 三项纯文字，路径数与计划一致。不接受资料引用表达式。通过这个入口，模型无法替换图表数据、字体或坐标。返回本机相对文件名、任务标识和页数等计数。没有主动向模型返回源文字或数据的读取工具。

MCP 下的重构不自动渲染外来文档。CLI 指定 --pdf 才使用本机 LibreOffice 打开可信副本。全稿审计会将只换标题和未改正文的页判作失败。局部编辑时检查未选择的部件原样保留即可。坐标变化度只用于发现换皮，最终视觉仍须看投影和导出。

## 限制

仅支持受信任的本地 16∶9 PPTX。选中重建页会替换原文字和形状并丢弃旧动画及过渡。保留未选页。重建时不自动丢弃源图片、原生表格、SmartArt、分组或嵌入对象，遇到不支持的内容会停止。配色只适用于支持的折线、柱形和特定辅助面积系列组合图，保留原图样式可省略 colors。使用本机实际字体验证，其他平台字体替代、图表标签和不同版本 Office 的差异仍需目检。模型是否准确选择问题和图形要单独评价，局部测试不能证明任意输入的全自动质量。
