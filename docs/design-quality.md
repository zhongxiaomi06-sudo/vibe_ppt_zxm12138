# 秘语设计引擎 0.8　接入和判定边界

本版处理静态画幅的语义构图、局部修正和版面审核。宿主决定模型、获准素材、文本和交付格式。引擎默认不发起模型请求。原有文稿、GLB 与浏览器运行时保持独立。模型接入者优先使用数据契约，旧界面可按需选择只读观察。

## 最短路径

安装 Python 3.11 以上、uv 和 Node.js，执行仓库根 README 的依赖安装。命令行、Python SDK 或 MCP 宿主可任选一种。wheel 仅包含运行时代码和脚本，需另备 Playwright 与 Chromium，在装有依赖的目录启动或设置 NODE_PATH。字体与浏览器版本会影响换行和像素。

```python
import json
from pathlib import Path
from miyu import contract, optimize_surface

# 只向模型返回短契约。下列调用用本地示例替代模型输入。
print(contract("surface", optimize=True, size=(1280, 720)))
data = json.loads(Path("examples/quality.json").read_text())
result = optimize_surface(data, Path("out/proof-one"), budget=8)
print(result["status"], result["preview"], result["report"])
```

```sh
uv run --frozen miyu make surface examples/quality.json -o out/proof-two --optimize
uv run --frozen miyu make surface trusted.html -o out/proof-three --observe --size 1200 628
uv run --frozen miyu design-mcp --root out/host --optimize
```

第三条命令启动本地 MCP 宿主。优化模式只接收结构化内容。协议见[输入约定](quality-input.md)。不可把匿名网页作可信文件直接打开。离线复核只接收单个 main 静态稿，禁止作者脚本、网页请求和嵌套浏览器，使用隔离 Chromium 观察。仍需在受信主机上控制源文件与字体。输入画布尺寸必须与实稿一致。不得提交未授权的客户原件到模型。

## 设计知识与证据

|设计判断|程序怎样执行|保留的例外|
|---|---|---|
|标题与层次|按标题、量值、说明等八个排字角色设字级、行高和行长。字形与信息层级分别度量|正文较长时先找折行，单句页面允许大面积留白|
|语义构图|五类关系为连续节点选择合并方向和间隔。无坐标时按横纵分割搜索，测量后以相对方向去重|装饰、原图比例、固定区和已有样式受保护。照片内容与叙事要由作者决定|
|视觉焦点|测量明暗与颜色变化的分布，结合字形面积和边线，判断重心、层级、行距与分组|只有同一内容的可行候选才比较软分。不用单一分数跨品牌排名|
|阅读负担|实测正文、图内标注和嵌套小字。短标签有容差，长串注释按小字占比扣分|长文、纸面和缩略图阅读距离不同。不能以删字代替减负|
|实际像素|同一候选渲染两次，隐藏文字取得底图，采样字后颜色与图形遮挡。大号单行可见文字在字体指标一致时按字形缩紧行盒|纹理、透明前景、嵌套裁切、复杂字体与故意叠印可能误报或漏报|
|局部修正|移动未锁定边线，扩大容器，校正局部文字颜色或给受干扰的 SVG 标签描边。每次从原稿计算，实渲染后再选|不跨入原本独立的图形面板。只有未锁定、标注关系可解释的元素才适合变动|
|批量变化|每稿默认最多 8 次候选渲染，最多 16 次。可保留至多三个满足条件且结构不同的结果|复杂既有构图常只有一份安全选图，零可行时返回原稿并标记待复核|

阅读依据包括 [Nielsen Norman Group 视觉层级与平衡](https://www.nngroup.com/articles/principles-visual-design/)、[USWDS 字体与可读性](https://designsystem.digital.gov/components/typography/)、[Carbon 网格](https://carbondesignsystem.com/elements/2x-grid/overview/)、[W3C 中文排版需求](https://www.w3.org/TR/clreq/) 和 [W3C 对比度说明](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)。普通字 4.5、大字 3 用于早期筛查。小字负担权重、边距和搜索成本由项目自定，仍需校准。本检查不构成无障碍或印刷认证。

## 如何放行

1. 看 `report.json` 的 status 和 selected。缺失、越界、溢出、相撞、遮挡、对比度是六类阻断检查。没有安全改动时保留作者版，结构未定位也必须标为待复核。候选列表还含未获选的失败方案。
2. 看实际 `index.png` 和 `authored.png`。verified 只表示可测的硬性检查通过。核对标题原意、数据和来源、缩小后可读性、电话与二维码、实际封装与使用逻辑、版权和客户要求。引擎不能判断封条是否跨过盒口或商标是否可用。
3. `source.html` 保留原稿，`index.html` 为本地成品。每次写新目录。旧文稿选择器仅在已有两稿同等满足上游条件时，利用渲染的重心和细节密度做有限取舍，静态 HTML 试验不等于整套 PPTX 实测。
4. `experience.json` 记录症状、原则、方法、变动与证据。客户反馈默认为空。仅在收到真实答复后调用 `record_feedback(目录, 结论, 备注)`，结论允许 accepted、neutral、rejected。日志只追加且保持私有，未主动导出任何反馈。
5. `generalize([目录一, 目录二])` 会验图、按原始像素去重并只输出匿名规则计数。全部有改进且至少两份不同原件时为 candidate。失败或被客户拒绝会进入 review。未出现在原件中的新增问题也计失败。同一客户不同图不能证明跨客户泛化，需真实独立任务、负例与工程评审。程序不会全局学习私人内容或把单一评价写成用户偏好。

设计细节见[构图说明](quality-layout.md)，验证结果见[本次记录](../specs/008-design-quality/verification.md)。
