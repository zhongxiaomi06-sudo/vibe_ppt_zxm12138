# PPT Master 对照实验

上游固定为 [PPT Master 7.3.0](https://github.com/hugohe3/ppt-master/tree/76eee170649692a55dba5eea6c172a8cedca9483)（MIT）。通过项目自带的身份检查后，直接调用其 Python 工具。下载目录只保留在本地，未改动上游仓库。本项目的运行时与下述实验隔离。

## 读结果前

[PPT Master 的 Quick 流程](https://github.com/hugohe3/ppt-master/blob/76eee170649692a55dba5eea6c172a8cedca9483/skills/ppt-master/workflows/profiles/quick-generate.md)需要宿主 Agent 根据材料做策略决定、编写 SVG、阅读检查结果并修改。上游没有一个输入 Markdown 和模型名就自动执行整套工作流的命令。把设计决定交给更强的模型会改变实验条件。因此对照分两组，分别保留原始记录。

- **同稿模板渲染**是完整对照文件。两边共用同一个本地小模型选出的页面 JSON。秘语使用自己的排版引擎，对照组用本仓脚本把相同的文字与素材填入官方 SVG 原型。PPT Master 的图表引擎、质量检查和导出器真实运行。它测量两条排版路径在相同内容下的表现，不能代表完整 PPT Master Agent 自主设计的上限。
- **小模型直写 SVG**是独立的文字封面测试。给同一模型读上游具体风格说明和共享 SVG 规范的 1.0 节，要求画指定文字的 1280 × 720 纯矢量封面。科普、业务、代码、周报分别使用 editorial、data-journalism、blueprint、swiss-minimal。每份最多尝试两次，第二次提供第一次的错误。这个测试隔离了小模型编写可执行图形描述的难度。它不包含图片生成、搜索、完整的工具调用循环或全部官方设计资料。受限的本地安全检查、文字核对和上游校验失败需分别看待。完整对照文件不使用这一组的输出。

## 人做了哪些工作

材料来自[公开资料与原型节选](../examples/studio/README.md)。人准备了标题、数据、照片、段落和条目。两条排版路径共用同一份选择结果和讲述顺序。实验实现者决定用哪些上游原型、配色、资源、提示片段及约束，生成后没有手工编辑幻灯片。实验中不调用付费服务，不上传材料，不使用强模型对小模型结果二次润色。

[脚本](../scripts/benchmark_master.py)读取上游的 presentation_core、editorial_bleed、report_core 原型。按封面、照片、对比、要点、图表、结束页自动映射插槽。代码案例套用 technical-deepdive 的备用配色。封面副标题缺失时取下一页的标题，照片按比例裁切。正文行宽按插槽和秘语的初版折行工具适配，修正低对比度的原型占位文字。测试初期发现 Impress 对部分母版占位符额外添加项目符号、换行，因此最终采用上游支持的 flat 模式，保留原型的外形与位置，去除母版插槽绑定。文本、图片、形状和图表可继续编辑，不交付母版。

导出前依次调用 project_manager.py、data_visual_svg.py（有图表时执行 render 和 verify）、svg_quality_checker.py、total_md_split.py 及 svg_to_pptx.py。使用 Quick 的静态导出，禁用动画。导出后重新打开 PPTX，检查每页标题、正文、条目和讲稿，核对原生图表分类及数值。LibreOffice Impress 打开成品并转 PDF，最后用两边共用的 critique 检查分组文字、字形和重复页面。时间从创建项目到导出完成，不包括下载依赖、选择原稿、Impress 验证或人工检查。

直写路径只使用回环地址的本地 Ollama，禁用远端模型别名。解析 XML 时禁止 DTD，用白名单限制元素和属性，不执行模型输出，不支持外链与脚本。只有通过本地输入审查、上游检查和文案核对，才导出单页测试文件。导出后再对真实 PDF 复核字形，如果文字被色块盖住，也会将错误送回下一轮。测试最多两次。原始模型响应以 JSON 保存，不能直接当可信 SVG 使用。

## 本地复现

使用本仓根目录，安装 Python 3.12、uv、LibreOffice、Ollama 以及本地 qwen2.5:0.5b。以下为 macOS/Linux 路径。先准备上游和隔离环境。已有对应仓库时跳过克隆，不要覆盖已有文件。

```sh
uv sync --frozen
git clone https://github.com/hugohe3/ppt-master.git out/v2lab/ppt-master
git -C out/v2lab/ppt-master checkout --detach 76eee170649692a55dba5eea6c172a8cedca9483
uv venv out/v2lab/master-env --python 3.12
uv pip install --python out/v2lab/master-env/bin/python python-pptx==1.0.2 PyYAML==6.0.5 skia-pathops==0.9.2 uharfbuzz==0.57.0 numpy==2.5.5 defusedxml==0.7.1 pypdfium2==5.15.2 lxml==6.2.1 Pillow==13.0.0 pypdf==7.4.2 XlsxWriter==3.3.7
```

准备原稿只执行一次，已有相同 JSON 时跳过。对照脚本每次需要新输出目录，复测可通过 --output 换目录。

```sh
uv run --frozen python examples/studio/run.py out/v2lab/content --model qwen2.5:0.5b
for case in science business code week
do
  uv run --frozen python scripts/benchmark_master.py "$case" --mode template
  uv run --frozen python scripts/benchmark_master.py "$case" --mode direct --model qwen2.5:0.5b
done
```

输出位于 out/v2lab/master。每项 result.json 记录上游提交和同稿输入 SHA-256。模板组还保留原型名称、计时、检查结果与导出日志。直写组保留第一轮提示、各轮回答、用时、错误和成功状态。请保留上游 MIT 许可。照片来源见 [Cassini 材料](../examples/saturn/README.md)。

## 最终对照

请看[第二版验收和逐页结果](studio-results.md)。最终内容样本在 out/v2-final/content，模板及初次直写在 out/v2-final/master，财报的反馈重试在 out/v2-final/feedback。所有模板使用相同来源文稿，额外的直写封面单独评估。

## 第一轮运行记录

这一轮保存于 out/v2lab/master，使用 qwen2.5:0.5b（Ollama ID a8b0c5157701）和最初的摘录结果，保留了若干不适合当标题的指代句。此后标题选择已调整，代码对比页也提高了文字对比度。最终对照须读取对应输出目录中的新结果，不应混用本表。

| 场景 | 模板页数 | 原生文本框 | 模板导出耗时 | 直写封面两次尝试的结果 |
| --- | ---: | ---: | ---: | --- |
| 土星观测 | 6 | 15 | 7.78 秒 | 生成 CSS 动画，未通过本地元素白名单 |
| 苹果财报 | 5 | 19 | 3.96 秒 | 反复输出滤镜参数，达到 720 token 上限，XML 未闭合 |
| 原型代码 | 5 | 15 | 3.11 秒 | 横坐标采用百分比，官方 SVG 检查拒绝 |
| 项目周报 | 5 | 15 | 2.74 秒 | 官方 SVG 检查通过，漏掉副标题，未通过同稿核对 |

21 页模板成品均在 Impress 打开，人工逐页查看渲染结果。三张照片使用原材料。财报两张原生图表的六个数据点与原稿相同，官方几何验证最大漂移小于 0.005 像素；官方检查有两条关于图表字体重复声明的提示。共用的页面检查在财报和周报各标记了一对相似页面，无硬错误。直写测试四项均未达到单页交付条件，其中仅代码场景由上游检查拦下。模型请求存在本机排队，耗时不用于比较产品速度。

## 上游许可

```text
MIT License

Copyright (c) 2025-2026 Hugo He

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```
