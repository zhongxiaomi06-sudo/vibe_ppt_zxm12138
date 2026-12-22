# 0.5 · 自适应构图与成品复核

收到 scene/1 后，`miyu recompose`、SDK 的 `recompose` 与调用此路径的宿主工具默认启用构图求解。无需改宿主提示、安装 Skill 或接入第二个模型。保真换色、旧版大纲生成和人工编辑仍走各自原有的路径。具体文字、论证和图表数据由作者提供。

## 在本地做可重复对照

演示数据为虚构的场馆导览和构建周报。选择新的输出目录。使用 `--pdf` 时需已安装 LibreOffice，并且原稿可信。

```sh
uv sync --frozen
uv run --frozen python examples/composition_trial.py out/trial
uv run --frozen miyu recompose out/trial/builds/empty.pptx out/trial/builds/plan.json -o out/trial/raw.pptx --exact --pdf
uv run --frozen miyu recompose out/trial/builds/empty.pptx out/trial/builds/plan.json -o out/trial/adaptive.pptx --pdf
uv run --frozen miyu assess out/trial/adaptive.pptx --pdf out/trial/adaptive.pdf
```

`--exact` 或 SDK 的 `adaptive=False` 可选择保留作者的区域坐标，仍执行原生文本适配、包校验与负柱兼容修正。它不能模拟历史编译器。要验证版本影响，分别用两个版本安装包处理同一对原件和计划。

## 怎样处理一页

1. **识别阅读顺序。** [reading.py](../src/miyu/reading.py) 根据相对位置、包含关系、字号、数字及连接符识别标题、关联的证据组、重点值和来源。保留带语义的矢量图、复杂矩阵、多图、刻度等已有结构。规则对几何关系敏感，无法确保理解文章语意。
2. **搜索可行构图。** [flow.py](../src/miyu/flow.py) 和 [adaptive.py](../src/miyu/adaptive.py) 在检测到多底框、小字或标题位置重复时尝试重新分区。按实际字体断行、留白切分和图表占位确定宽高。综合候选代价与近三张连续页面的标题位置、内容重心和阅读顺序，保留最多 12 条路径。若没有可行替代方案则保留原构图。未进入重排的页仍可做颜色校正。
3. **分流与保护。** 只在页面提供备注时才允许把较长来源和已在备注中出现的无数字小字段落收进备注。未选中的页不参与排版。需要逐字保持投影内容与坐标时选精确模式。新构图不会重写论点、推算新数值或替换 Excel 数据。
4. **导出后再选择。** [quality_loop.py](../src/miyu/quality_loop.py) 暂存真实 PPTX，从原生对象重新量测对比度、字号、密度和连续重复。对有多个候选且被标记的页面额外尝试一轮。按低对比、小字、密度与重复、底框数的顺序比较，整体代价严格下降才采用。保留未解决的警告。最后一次性发布，不覆盖已有文件。
5. **投影检查。** `assess` 默认只读 PPTX。传入同一文件导出的 PDF 时，还会用 [chart_guard.py](../src/miyu/chart_guard.py) 比对原生数据与 PDF 中零轴、柱向和距离。负柱显式关闭反色，避免部分渲染器显示错误。仅对可识别的二维簇状柱图或条形图验证方向。堆积图、缺少可靠几何参照或不支持的情形不能按已验证处理。这一步不会反向修改成品。

## 带矢量与表格的页面

从 0.5.1 起，[protected.py](../src/miyu/protected.py) 会先分辨外缘单段分隔线与主体绘图。对远离正文的长直线，在搜索后按原始路径和位置放回，只接受不相交的候选。存在箭头或表格时保留它们的几何关系，允许在与绘图互不重叠的独立矩形内重新测量并垂直排字，或在原文字框内改字号和对比度。中部线条、复杂填充和自绘折线不会当作外缘线移走。多段图和组合对象可能继续受到保护。严格照原坐标导出可用 `--exact`。

局部修正的 `region=original` 表示外层布局保留。查看 `protection` 区分 local 与 protected，`regional_stacks` 统计局部重排组数，`enlarged` 统计放大文字块数量，`margin_rules` 记录全局求解时原位保留的边缘线数。

```sh
uv run --frozen python examples/mixed_media_trial.py out/mixed
uv run --frozen miyu recompose out/mixed/empty.pptx out/mixed/plan.json -o out/mixed/design.pptx --pdf
```

## 阅读报告

| 字段 | 含义 |
|---|---|
| `composition` | 逐页触发原因、候选数量、最终区域与组织方式、颜色修正和移入备注数 |
| `review_pass` | 哪些页参加复选，是否保留复选结果，前后代价 |
| `structural_check` | 原生对象统计，包括承载文字的底框数、同位置标题连续出现的次数、正文字号和颜色警告 |
| `quantity_review` 或 `claims` | 比较基准、倒数方向、百分比与百分点等风险，仅提示核对。无法判断原文和作者是否准确 |
| `review` | 在 recompose 加上 --pdf 后产生。单独运行 assess 加 --pdf 直接返回这部分。应同时读取 errors、warnings 和每个图表的 status |

重复检测有触发阈值，连续次数为 0 表示没有达到报警条件。正文分栏相似的页面仍可能只变了标题重心，需看整套投影确认。正文密度按主阅读区等效字数统计，侧边标题也可能进入统计。字号和密度需分开看。报告不能替人决定是否美观，也不能证明在所有 Office 客户端都一致。请只将同一次导出的 PPTX 和 PDF 配对。

[scene/1 合同与数据绑定](narrative.md) · [引擎验收记录](../specs/005-adaptive-composition/verification.md)
