# 0.6 · 名牌、可复用的排版参数和渲染复核

## 第一次制作

请在有 LibreOffice、思源黑体 CN、Helvetica Neue 的电脑上使用本地可信文件。缺字体时引擎会受系统替代字体影响。样例为虚构活动。只运行本机程序，无需网页和模型。画面来自原生文字和矢量形状。

```sh
uv sync --frozen
uv run --frozen miyu nameplates examples/guest_demo.json -o out/sample-01 --compare
uv run --frozen miyu nameplates examples/guest_demo.json -o out/sample-02 --style out/sample-01/style.json
```

JSON 的 event 为活动名、edition 为场次、guests 为按纸张顺序排列的字符串数组。允许重名，逐条保留。首尾空格和控制字符需先确认。兼容单名、中文名后接空格和英文、末尾括注、长网名。中文网名带空格可能存在歧义，制作人应先核对。项目常规入口如下。

```python
from pathlib import Path
from miyu import nameplates

job = nameplates(
    {"event":"Field Notes", "edition":"Spring", "guests":["小满","雨声 Ray"]},
    Path("out/spring"),
    reference=Path("local-poster.png"),
    compare=True,
)
print(job["print"], job["folded"])
```

命令行参考图参数是 `--reference poster.png`。参考图仅用于本地色相统计。当前视觉语言为手工编写的黑底彩色角色系统，图案在 [guest_art.py](../src/miyu/guest_art.py) 内生成。不会根据任意图片复刻图案、读取海报文案或发给外部服务。没有匹配颜色时使用默认值。项目目录已有同名输出会拒绝覆盖。

## 哪些决策可以复用

- [identity.py](../src/miyu/identity.py) 复用知识库的 Rule 类型和实测字体宽度。识别主名、括注、中英组合与完整长名。通过角色决定是否分行、字距、字号、标题占位和下划线跨度。排版前核对主次内容和原始分隔还原相同字符串。每页备注保留原始姓名。
- A 采用相同输入、色彩与角色插画，固定活动名在上、地点在下，姓名单行适配。B 将活动和地点合在上方，按姓名组织阅读顺序，每个人至少生成两种候选。对照是同一版本内的功能对比。旧版没有三折名牌入口。
- [identity_review.py](../src/miyu/identity_review.py) 用实际 Impress 投影测量姓名笔画、边界、间距、对比度和视觉重心。任何缺字、过小、碰撞等硬错误都会排除对应候选。用知识规则在可行候选中选择，按实际偏差微调，再渲染并逐页核对。代价上升的修正回退，混合后要求像素一致。局部测量能辅助判断投影可读性，无法代表个人审美或准确识别所有字体缺字方框。
- `style.json` 记录版本、五种颜色和各类姓名采用的字号上限、次行字号及字距中位数。它不存放名单、原图、个人偏好或逐人位移。只有主动传入 `--style` 才会加入一组历史候选，重新适配新文本和重新渲染筛选。交付给人看的效果仍由人确认。未来可以增加风格、样例和规则，并保留这批测试的结果作为对照。
- `brief.json`、`review.json`、PPTX 和输出 PDF 含活动信息，按原资料保管。脚本与测试只使用合成样例。输出子目录均独立保留。

## 制作与再编辑

`design.pptx` 每页仅保留一面。修改名单建议先复制一份 brief.json，改完后带上旧 style.json 生成新目录。若在 `design-A4.pptx` 手改，正面组和背面组需分别修改。投影字体替换时以 `design-A4.pdf` 为印刷依据。单面排版另存为 PDF 后也可用 `miyu impose faces.pdf -o sheets.pdf` 制作黑底拼版。请使用 2∶1 的无旋转原生页面。

A4 竖版单面打印，选择 100% 实际大小。先把外侧虚线对应的三处压痕标好，再沿外侧实线对齐裁切，净纸 180 × 270 mm。距裁后上缘 45、135、225 mm 折叠，图文朝外。底翼搭接 12 mm 粘合。两侧展示面各 180 × 90 mm，底宽 78 mm。相同纸张先试一张确认走纸、出血与黑色覆盖。可用 `python scripts/tent_proof.py faces.pdf proof.png --page 1` 在安装 Blender 的本机生成灯光样机。

## 常规 PPT 的选版

```sh
uv run --frozen python examples/mixed_media_trial.py out/review-input
uv run --frozen miyu recompose out/review-input/empty.pptx out/review-input/plan.json -o out/selected.pptx --optimize
```

SDK 用 `miyu.refine(source, output, plan)`。对受信的本地 16∶9 演示文稿，基于已有 scene/1 结构生成作者版及自动排版版，分别渲染，通过 [visual_selection.py](../src/miyu/visual_selection.py) 按页核对缺字、越界、碰撞、投影字号、留白分布与重复项。完全相同时优先作者。各页来自不同候选时重新合并复查，保留选中页的原生对象和未选页原始部件。失败记录可从 visual_selection 查看。启用该选项时同时写出独立 PPTX 和 PDF。与 --exact 互斥，不会自动调用在线模型。常规 PPT 使用自己的证据、图表和正文规则，不套用名牌样式。
