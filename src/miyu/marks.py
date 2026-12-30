"""Data-driven editable annotations for source numbers without an Office chart."""

from decimal import Decimal

from .narrative import Block, Label, Scale
from .typography import LayoutError


def _value(s, box, size, color, bold=False, align="center"):
    return Label(
        kind="text",
        box=box,
        role="figure",
        text=s,
        size=size,
        align=align,
        color=color,
        latin="Baskerville",
        bold=bold,
        leading=1.1,
        name=f"读数 {s}",
        floor=max(14, size - 3),
    )


def place_marks(scale: Scale):
    x, y, w, h = scale.box
    n = len(scale.marks)
    shapes, labels = [], []

    def block(a, b, c, d, color, name, kind="rect"):
        shapes.append(Block(kind=kind, name=name, box=(a, b, c, d), color=color))

    if scale.kind == "bars":
        row = h / n
        reserve = max(91, max(len(m.value) for m in scale.marks) * 18)
        if row < 42 or w < reserve + 86:
            raise LayoutError("条形图无法同时排下数值和条形")
        ceiling = max(Decimal(m.value) for m in scale.marks)
        for i, m in enumerate(scale.marks):
            width = (w - reserve - 13) * float(Decimal(m.value) / ceiling)
            yy = y + (i + 0.5) * row
            bar_h = min(row * 0.43, 35)
            if width > 0:
                if width < 0.1:
                    raise LayoutError("量级差距超出条形图精度")
                block(x, yy - bar_h / 2, width, bar_h, m.color, f"数量 {i + 1}")
            labels.append(
                _value(m.value, (x + width + 13, yy - 21, reserve, 42), 30, m.color, True, "left")
            )
    else:
        row = (h - 30) / n
        if row < 80 or w < 260:
            raise LayoutError("区间图空间不足")
        lo, hi = Decimal(scale.ticks[0]), Decimal(scale.ticks[-1])

        def project(v):
            return x + 38 + (w - 76) * float((Decimal(v) - lo) / (hi - lo))

        guides = [project(k) for k in scale.ticks]
        for xx, reading in zip(guides, scale.ticks, strict=True):
            block(xx - 0.45, y + 30, 0.9, h - 30, scale.grid, "刻度")
            labels.append(_value(reading, (xx - 32, y, 64, 29), 21, scale.muted))
        for i, m in enumerate(scale.marks):
            yy = y + 30 + row * (i + 0.5)
            xx = project(m.value)
            if m.interval:
                left, right = map(project, m.interval)
                if right - left < 56:
                    raise LayoutError("区间端点标签过近，请扩大比例尺")
                block(left, yy - 1.8, right - left, 3.6, scale.band, "区间")
                for at, reading in zip((left, right), m.interval, strict=True):
                    block(at - 0.6, yy - 9, 1.2, 18, scale.band, "端点")
                    labels.append(_value(reading, (at - 28, yy + 11, 56, 24), 17, scale.band))
            block(xx - 7, yy - 7, 14, 14, m.color, "点预测", "oval")
            # Prefer a free side for a point, above its line for an interval.
            slots = [(xx - 37, yy - 40, "center")]
            if not m.interval:
                sides = [(xx + 13, yy - 16, "left"), (xx - 87, yy - 16, "right")]
                sides = [s for s in sides if x <= s[0] <= x + w - 74]

                # Keep digits off grid lines. The text occupies the end nearest the point.
                def clearance(side):
                    a, _, align = side
                    center = a + (22 if align == "left" else 52)
                    return min(abs(center - t) for t in guides)

                slots = sorted(sides, key=clearance, reverse=True) + slots
            a, b, align = slots[0]
            labels.append(_value(m.value, (a, b, 74, 32), 26, m.color, align=align))
    return shapes + labels
