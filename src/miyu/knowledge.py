"""Design rules and counterexamples. Weights rank feasible candidates within ONE page."""

from dataclasses import dataclass

from .canvas import THEMES, Palette
from .vendor.colors import readable, tint_toward


@dataclass(frozen=True)
class Rule:
    name: str
    roles: str
    when: str
    benefit: str
    fail: str
    weight: int
    intent: str = ""


RULES = (
    Rule(
        "quotation",
        "cover focus closing",
        "quote",
        "以原文中的引述作为焦点，保留说话语境",
        "引文缺尾、材料含图片或有长后缀时退回普通标题",
        25,
    ),
    Rule(
        "triangle",
        "focus closing",
        "triangle",
        "从高度、影长和光线的几何关系恢复可编辑的直角三角形",
        "缺少关系证据时不能画，注明非等比",
        34,
    ),
    Rule(
        "prompt",
        "closing",
        "discussion",
        "结尾回到听众可回答的问题，正文保留试讲动作",
        "缺少明确问题时用结论收束",
        22,
    ),
    Rule(
        "negative",
        "cover",
        "image",
        "让标题进入照片低对比留白，保留原始主体",
        "无干净余白则退到图文分栏",
        26,
    ),
    Rule(
        "curve",
        "cover",
        "series",
        "沿时间序列的转折构图，标题与标注错位",
        "分类无时间顺序时不可连线",
        23,
    ),
    Rule(
        "proof",
        "cover",
        "pair",
        "用材料中真实的两处表述形成悬念",
        "标签过长或语义并非对照时改用标题",
        21,
    ),
    Rule(
        "index",
        "cover",
        "metrics",
        "挑出最后一个完整指标，给数字和解释不同权重",
        "互不相干的指标不能用面积暗示比例",
        23,
    ),
    Rule("title", "cover", "plain", "长题目按语义断行，降低元素密度", "不要挤出单字行", 7),
    Rule(
        "plate",
        "cover photo",
        "image",
        "正文与完整证据图分栏，局部观察点可放大",
        "照片较宽时让出更多宽度",
        16,
    ),
    Rule(
        "spread", "photo", "image", "宽幅观测图在上，说明紧贴下缘", "局部目标会变小时优先分栏", 12
    ),
    Rule(
        "plot",
        "chart",
        "series",
        "原生图表主导，注释贴近坐标",
        "分类多或长时切换横向画布",
        16,
        "quantity",
    ),
    Rule(
        "band",
        "chart",
        "series",
        "用横向空间承载多个分类，标题紧挨证据",
        "纵向空间不足时减少内容",
        14,
    ),
    Rule(
        "facts",
        "compare list",
        "numeric",
        "突出可以读出的数字而不混淆计量单位",
        "长解说不宜并排",
        21,
        "quantity",
    ),
    Rule(
        "versus",
        "compare",
        "any",
        "并排保留两个对象的同级基线",
        "多行文本优先改为逐行对照",
        18,
        "contrast",
    ),
    Rule(
        "rows",
        "list steps compare",
        "any",
        "逐行对齐关键词与解释，便于扫读",
        "少量短指标应让数字更突出",
        12,
    ),
    Rule(
        "path",
        "steps list",
        "process",
        "按节点实宽沿阅读方向推进",
        "只有标明先后的流程才使用连线",
        22,
        "sequence",
    ),
    Rule(
        "extract",
        "focus",
        "snippet",
        "源代码行作为证据，其余信息只负责指明看点",
        "长代码移至备注，避免压成小字",
        32,
    ),
    Rule(
        "number",
        "focus closing",
        "number",
        "从证据句中提取数量和完整单位作为重心",
        "数字缺少语境时保留原句",
        22,
        "quantity",
    ),
    Rule(
        "opener",
        "focus closing",
        "any",
        "让问题或判断主导视线，解释让给口播",
        "字数过多时改为分栏",
        14,
        "question",
    ),
    Rule(
        "margin",
        "focus closing",
        "any",
        "让较长的说明与主张并置，错开两者的尺度",
        "过短说明会失去平衡",
        13,
        "explain",
    ),
)


# ink, paper, accent, dark-page accent, mute, line, dark ground
PALETTES = {
    "documentary": Palette("191917", "F3EFE6", "865A1C", "F5D496", "645B4D", "DCD4C4", "11110F"),
    "ledger": Palette("152D27", "F5F5EE", "006951", "C4ED8A", "50685D", "BCD2C3", "092F28"),
    "technical": Palette("141D30", "F0F3F6", "194CCD", "B4F9DB", "505D73", "B9C9E3", "101B34"),
    "editorial": Palette("241E1A", "FAF6EF", "BE3722", "FFBA85", "655A54", "DCCFC5", "291B19"),
}


def palette(style, theme):
    base = PALETTES[style] if theme == "miyu" else THEMES[theme]

    def adjust(c):
        return readable("#" + c, "#" + base.paper)[1:]

    return Palette(
        base.ink,
        base.paper,
        adjust(base.accent),
        base.light,
        adjust(base.mute),
        tint_toward("#" + base.accent, "#" + base.paper, 0.76)[1:],
        base.night,
    )
