"""Editable spot illustrations for sparse pages. Coordinates use a 100 × 100 drawing box."""

from math import cos, pi, sin, tau

from lxml import etree as ET

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
STAMP = "Miyu Print • "


def tag(q):
    pre, local = q.split(":")
    return f"{{{NS[pre]}}}{local}"


def add(parent, q, **attrs):
    return ET.SubElement(parent, tag(q), {k: str(v) for k, v in attrs.items()})


def arc(x, y, r, start=0, end=tau, n=80):
    return [
        (x + r * cos(start + (end - start) * i / n), y + r * sin(start + (end - start) * i / n))
        for i in range(n + 1)
    ]


class Press:
    """Put print layers behind existing shapes without reindexing or grouping them."""

    def __init__(self, tree, width, height):
        self.tree = tree
        self.width, self.height = width, height
        self.seq = max(int(x.get("id", "0")) for x in tree.findall(".//p:cNvPr", NS))
        self.at = 2
        self.frame(0, 0, 1, 1)

    def frame(self, x, y, w, h):
        self.box = (x * self.width, y * self.height, w * self.width, h * self.height)
        return self

    def fill(self, colour, *polygons):
        if not polygons:
            return
        x, y, w, h = self.box
        self.seq += 1
        shape = ET.Element(tag("p:sp"))
        nv = add(shape, "p:nvSpPr")
        add(nv, "p:cNvPr", id=self.seq, name=STAMP + str(self.seq))
        add(nv, "p:cNvSpPr")
        add(nv, "p:nvPr")
        sp = add(shape, "p:spPr")
        tf = add(sp, "a:xfrm")
        add(tf, "a:off", x=round(x), y=round(y))
        add(tf, "a:ext", cx=round(w), cy=round(h))
        geo = add(sp, "a:custGeom")
        for name in ("avLst", "gdLst", "ahLst", "cxnLst"):
            add(geo, "a:" + name)
        add(geo, "a:rect", l="l", t="t", r="r", b="b")
        paths = add(geo, "a:pathLst")
        for polygon in polygons:
            path = add(paths, "a:path", w=100000, h=100000, stroke="0")
            for i, (u, v) in enumerate(polygon):
                cmd = add(path, "a:lnTo" if i else "a:moveTo")
                add(cmd, "a:pt", x=round(u * 1000), y=round(v * 1000))
            add(path, "a:close")
        add(add(sp, "a:solidFill"), "a:srgbClr", val=colour)
        add(add(sp, "a:ln"), "a:noFill")
        self.tree.insert(self.at, shape)
        self.at += 1

    def rule(self, x, y, w, h, colour):
        self.frame(x, y, w, h).fill(colour, [(0, 0), (100, 0), (100, 100), (0, 100)])

    def folio(self, ink, face, fold):
        # A concertina book seen in perspective. The inner zigzag follows the spine.
        def pages(d):
            return [
                (4, 26 + d),
                (33, 9 + d),
                (65, 22 + d),
                (96, 4 + d),
                (96, 62 + d),
                (65, 80 + d),
                (33, 67 + d),
                (4, 84 + d),
            ]

        self.fill(ink, pages(13))
        for d in (10, 7, 4):
            self.fill(face, pages(d))
            self.fill(ink, pages(d - 1))
        self.fill(face, pages(0))
        self.fill(fold, [(33, 9), (65, 22), (65, 80), (33, 67)])
        self.fill(
            ink,
            arc(18, 42, 9),
            *[
                [(70, 33 + i * 3), (90, 21 + i * 3), (90, 22 + i * 3), (70, 34 + i * 3)]
                for i in range(8)
            ],
        )
        self.fill(ink, [(39, 54), (57, 34), (57, 61)])

    def clock(self, ink, face):
        self.fill(face, arc(50, 50, 47))

        def p(i, r):
            theta = i * tau / 60
            return 50 + sin(theta) * r, 50 - cos(theta) * r

        self.fill(
            ink,
            *[
                [
                    p(i - 0.13, 44),
                    p(i + 0.13, 44),
                    p(i + 0.13, 37 if i % 5 == 0 else 41),
                    p(i - 0.13, 37 if i % 5 == 0 else 41),
                ]
                for i in range(60)
            ],
        )
        self.fill(ink, [(49, 51), (48, 18), (52, 18), (52, 49), (73, 60), (71, 64)], arc(50, 50, 4))

    def orbit(self, ink, face):
        self.fill(face, arc(50, 50, 47))
        self.fill(
            ink,
            *[
                [
                    (
                        50 + 45 * cos(t) * cos(i * pi / 14) - 12 * sin(t) * sin(i * pi / 14),
                        50 + 45 * cos(t) * sin(i * pi / 14) + 12 * sin(t) * cos(i * pi / 14),
                    )
                    for t in (j * tau / 90 for j in range(90))
                ]
                for i in range(14)
            ],
        )
        self.fill(face, arc(50, 50, 17))
        self.fill(ink, arc(50, 50, 7))

    def gates(self, ink, face):
        self.fill(
            ink, [(6, 27), (43, 6), (43, 74), (6, 95)], [(57, 6), (94, 27), (94, 95), (57, 74)]
        )
        self.fill(face, arc(34, 44, 4), arc(66, 44, 4))

    def ridge(self, ink, red, paper):
        # Stylised landscape. No data marks or axes are inferred from source text.
        self.fill(red, arc(61, 39, 34))
        profile = [
            (0, 82),
            (14, 74),
            (25, 66),
            (34, 57),
            (41, 45),
            (44, 45),
            (47, 46),
            (50, 45),
            (53, 45),
            (60, 57),
            (71, 68),
            (82, 74),
            (100, 82),
        ]
        self.fill(ink, profile + [(100, 83), (0, 83)])
        self.fill(
            paper,
            [
                (35, 57),
                (41.5, 46),
                (47, 47),
                (52, 46),
                (59, 58),
                (52, 53),
                (55, 60),
                (48, 53),
                (46, 62),
                (44, 54),
                (40, 58),
                (41, 53),
            ],
        )
        self.fill(
            ink,
            *[
                [
                    (4 + i * 4, 85 + i * 2.3),
                    (99 - i * 3, 85 + i * 2.3),
                    (92 - i * 3, 86 + i * 2.3),
                    (9 + i * 4, 86 + i * 2.3),
                ]
                for i in range(5)
            ],
        )
