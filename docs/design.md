# 秘语设计引擎 0.7 使用说明

同一宿主可以交付独立 HTML、三维场景和可编辑文稿。设计者决定内容、材质、物体结构、初始朝向和交互。引擎提供可验证的局部约束。全部内容留在本地，独立的 Kimi 对照实验需要主动执行。

## 本地与 SDK

使用 Python 3.11 以上和 uv。在本仓库执行 `uv sync --frozen`。命令可在项目前加 `uv run --frozen`。0.7 分发包名为 `miyu-design`，继续提供原有 `miyu` Python 模块和同名命令。与旧分发包目录重叠，旧全局环境请保持独立，避免两个包写入同一环境。

```python
from pathlib import Path
from miyu import build, contract, export_runtime, inspect_ui

# 只把 contract 的结果交给模型，素材和私有数据自行决定是否提供。
print(contract("space"))
export_runtime(Path("out/local-kit"), "space")
# 也可以直接打包作者内容。写新目录，保持原文件不动。
build("space", Path("author.html").read_text(), Path("out/room"))
build("slides", {"title":"示例","pages":[{"title":"第一部分","body":"正文"}]}, Path("out/talk"))
```

- 纯 2D 用 `surface`，只交付 miyu.js。文字和按钮只在作者明确标注 data-fit / data-hit 的位置自动修复，保留撤销，并对无法计算的对比度报告未知。详见 [平面](surface.md)。
- 3D 用 `space`，先引入 three.min.js 再引入 miyu.js，两者均为普通脚本。附带 Three.js r160 核心及 MIT 许可证。开发模块 surface.js 和 space.js 在打包时合为 miyu.js。详见 [三维](space.md)。
- 文稿用 `slides`，宿主分离数据表与模型写入的内容。新接口复用原生图形、图表、排字、构图选择与交付检查。详见 [简报](briefs.md)。原印刷、项目编辑、导出等接口保持原样。

## 命令行和 MCP

```sh
miyu-design contract surface
miyu-design make surface interface.html -o out/ui
miyu-design make space author.html -o out/room
miyu-design make slides brief.json --evidence facts.json --proof -o out/talk
miyu-design design-mcp --root out/host --evidence facts.json
```

stdio MCP 只注册 design_contract(target) 和 design_build(target,content) 两个工具。content 是 HTML 原文或简报 JSON 字符串。可选 --evidence 由宿主预加载数据，模型使用证据 ID。--proof 在文稿任务中启动本机 LibreOffice 复检。HTML 写入后不会自动执行，未生成预览时不能称为已验收。旧的 `miyu mcp` 对象编辑协议与此服务独立。无需将整套源码、图片或审查 JSON 放进对话。

## 可选复核和建模资料

浏览器检测使用 Node、Playwright 及其 Chromium，场景导出需 Three.js 同版本模块。独立安装 wheel 时在受信任的工具目录安装 Node 依赖并在此目录启动检测。仓库环境可执行以下命令。

```sh
npm ci --prefix experiments/latin-ui --ignore-scripts
experiments/latin-ui/node_modules/.bin/playwright install chromium
miyu-design review-ui out/room -o out/proof
miyu-design extract out/room -o out/assets
node --test tests/js/*.cjs
```

两个命令会在新建的离线 Chromium 环境执行网页脚本，只适用于已核对可信的页面。只允许三个本地文件 index.html、three.min.js、miyu.js 和内嵌资源。外部字体、网络请求等可能受阻。输出目录必须位于站点之外。复核在截图之后通过隔离环境测量 DOM，报告含桌面 1440×900、移动仿真 390×844 和桌面拖动记录。拖动前后像素变化可能受动画影响，需结合实际画面。报告的 issues 是具体问题线索，不能换算为主观审美分。导出能力与限制详见 [场景快照](extract_scene.md)。
