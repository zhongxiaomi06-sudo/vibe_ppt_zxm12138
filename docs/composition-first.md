# 秘语 0.9 · 在画第一张图前决定构图

这是一条可选的静态设计管线。主体是 Python、Node 与本机 Chromium。原有 PPT、网页和三维接口保留。主实验显示新版让构图有了更多差别，但整体盲评分下降，仍以实验接口提供。保留直接生成及既有 0.8 交付方式。

## 从零运行

在项目根安装运行时。使用现成的离线依赖也可以。独立 wheel 需要能从当前目录解析 playwright，或者通过 NODE_PATH 指明已安装的 node_modules。不同系统字体会改变断行，使用相同字体和浏览器复核。

```sh
uv sync --frozen
npm ci --prefix experiments/latin-ui --ignore-scripts
experiments/latin-ui/node_modules/.bin/playwright install chromium
uv run --frozen miyu directions plan examples/three-directions.json --size 1000 1250 --require 概念稿 -o out/forest
```

命令打印三个画框、局部 viewBox、标题框、字型、标题行数和每张插图内仍缺的指定文字。作者需按返回的局部尺寸分别绘图。三个 SVG 文件来自作者或宿主。调用方也可将原始中文要求保存为文件，用 `--brief 文件` 提取明确标注的文字。需要精确锁定的内容可重复传入 `--require`。客户必需项应逐条核实。

```sh
uv run --frozen miyu directions draw out/forest 1 first.svg
uv run --frozen miyu directions draw out/forest 2 second.svg
uv run --frozen miyu directions draw out/forest 3 third.svg
uv run --frozen miyu directions finish out/forest
uv run --frozen miyu directions proof out/forest -o out/forest-checked
```

宿主可以经 stdio 启动 `uv run --frozen miyu composer-mcp --size 1000 1250 --root out/new-session --brief brief.txt`。使用一个独立新目录，每次只服务一项需求。宿主自行调用其有权使用的模型，只授权 plan、draw、finish 三个工具。引擎没有内置付费网络调用。主机在会话结束后执行 proof。轻量接入也可直接用 Python。

```python
from pathlib import Path
import json
from miyu import plan_compositions, assess_directions
from miyu.composition_mcp import Session

inputs = json.loads(Path("examples/three-directions.json").read_text())
plans = plan_compositions(inputs, size=(1000, 1250))
session = Session(Path("out/another-request"), (1000, 1250), required=["概念稿"])
frames = session.plan(inputs)
# 交给宿主的插画程序分别制作 3 张 SVG 后调用 session.draw(slot, svg)。
# 执行 session.finish() 后，用 assess_directions(session.folder, Path("out/another-proof")) 复核。
```

## 分工与检查

1. 宿主负责理解客户需求。每个方向提交完整的语义内容、图意、字族、颜色、期望比例与主次，画面必须能单独完成任务。概念名只作记录，不能作为创造力证明。
2. 排版器在 Chromium 中先测字。输入不含坐标。候选由边距、画幅、期望图比、阅读分组和对齐关系组合。初版使用四种图文方位及说明分栏。修订版追加上下文案夹图与跨栏标题，调小以画为主时的文字权重，按实际中文分词统计跨行成本。联合选择以保留多样性。无解返回错误。模型看到的是求解后的画框。
3. 新项目在写入前识别可疑断句，检查 SVG 安全子集、重复几何、必需文字、图内标签越界和重叠。重新提交被拦截的槽位即可，成功锁定的内容不能覆盖。rejections.jsonl 仅记录阶段、时间、槽号与归类，不写原文。解析器及外部进程在工具方法外发生的错误仍需宿主记录。
4. 复核会检查计划、绘图顺序与摘要。只对经重建验证的文件启动浏览器。执行 0.8 的缺失、越界、溢出、碰撞、遮挡与对比度检查。只尝试局部校色、描边与富余空间内的字框修正，要求字形位置和字号不变。原 HTML 和图会保留。另行检测空图、图内文字与需求缺项。
5. 每对方案同时看角色位置、面积和消色后的边缘分布。几何至少 0.20，图像变化至少 0.10，调和均值至少 0.20。一组至少两张通过且彼此不同才有技术上的多选资格。读取 directions.json 的技术状态、各方向 problems、warnings、各对距离和可选数量，不能把首张兼容文件 raw.html 当作胜出稿。
6. 0.8 留存每张的 experience.json 和原始证据。项目案例和反馈只在私有交付目录内。可迁移的判定规则须通过其他案例和回归测试后显式更新，不能据单一客户意见自动改变默认偏好。经验和结果见 [本轮记录](../specs/009-composition-first/verification.md)。

## 能力边界

构图搜索限于矩形图面与正文的关系。高密度图解、角色与包装结构仍取决于作者。中文显式题名及英文列举的解析、短句尾判断和分词均可能误判。文字覆盖检查没有证明字样真实可见，也不能证明两册书都画了出来。涂色、旋转、混合效果和逼真的实体封装需要人工核对。安全检查和本地断网渲染不能替代对不可信发布环境的隔离。旧会话检验时保留第一代求解器，历史记录只有修正后墨色时不还原或声称知道原色。
