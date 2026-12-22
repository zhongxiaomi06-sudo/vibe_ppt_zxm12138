# 秘语 0.10.1　静态设计的字体、构图与复核

## 接入

沿用[三方向输入与封存流程](composition-first.md)。Python 使用 `from miyu import plan_compositions`。CLI 的 `directions plan` 和 MCP 的 `composer-mcp` 都支持随原始需求传入 brief。已有项目执行 `uv sync --frozen`。安装 wheel 时也需已有 Node、Playwright 与 Chromium，并将 `NODE_PATH` 指向安装了 Playwright 的 node_modules。未使用远程字体服务。

```python
from pathlib import Path
import json
from miyu import plan_compositions

items = json.loads(Path("examples/three-directions.json").read_text())
plans = plan_compositions(items, size=(1000, 1250), typography="auto")
for plan in plans:
    role = plan["type"]
    print(plan["direction"], plan["boxes"]["art"], role["display"], role["material"])
```

宿主选用何种模型与模型是否付费由宿主负责。三份创意和插图来自宿主，秘语负责字形试排、画框与交付检查。该变化限于静态设计接口，不会自动改动 PPT、网页与三维模块。

## 构图和材料

- 由标题字数、文字系统、视觉重心、作者期望的字体类别选择候选。比较衬线与无衬线、窄体与宽体、正体与斜体等六组配字。适合小写短标题的部分候选会强调末尾完整英文单词。这一规则不能判断语义重音。
- 程序用 Chromium 加载实际字体，测量每种字形的行数、宽度、字框滚动高度和末行长度。组合搜索同时考虑文字与插图的比例、换行、三稿方位和几何差异。先冻结构图，再接收三个独立 SVG。选稿前检查实际渲染的灰度和边缘差异。相同轮廓仅换颜色不会获得独立稿资格。
- 新增 9 个拉丁字体文件和 3 个中文标题字体文件。[拉丁字库清单](../src/miyu/vendor/typekit/manifest.json)与[中文字库清单](../src/miyu/vendor/typekit/cjk/manifest.json)逐项列出固定版本、来源、许可证和 SHA-256。按需嵌入并附许可证。中文标题只打包所需字形并重命名字体子集。正文字体和不覆盖的字符仍会回退到系统，跨机时需在实际环境复核。纸纹、纤维和网点是程序生成的微纹理，另有纯色背景。当前不含照片库、外部商业字体或行业图形库。
- 初测暴露品牌约束问题后，0.10.1 加入配字一致性设置。Python 可传 `typography="cohesive"` 保留排版与图形变化，同时偏向统一标题字族，统一小字和正文，去除装饰性斜体与纹理。`explore` 允许探索。`auto` 仅对中英文明确要求遵循现有设计系统的部分表达自动启用。该识别使用文字规则，可能漏判或误判。只收到品牌名时不会推断其规范，也没有自动获取或认证品牌字体。

## 失败时如何处理

1. 英文说明文字正好占满字段上限，最后仍是小写英文字母，将在规划前要求作者复核。不能判断所有残句，合法无句号的短语也可能需要压缩。程序不会代写缺失的信息。
2. 对仅含空底和重复标题、且字框不到画框面积 12% 的插图拒收。纯标题构成的设计、其他占位手法以及复杂的视觉语义仍需人工复核。正文与图内字的交叉语义并未完全解决。
3. 溢出、越界、遮挡、冲突、缺失与对比度等原检查继续生效。拒收后只允许重交未锁定部分。可控的局部着色、行框补高保留原稿及检查日志。不得通过删字、虚构信息或换题通过。
4. 审核已封存稿件时，使用稿件中的版本、测量与配字策略复算，验证标题、画框、插图和成品摘要。旧版本的分段测量规则单独保留。项目内复核脚本 `verify_type.cjs` 会读取 Chromium 实际渲染的字体，以区别首选字体与回退字体。

[试验结果、反例与复现](../specs/010-type-material/verification.md)
