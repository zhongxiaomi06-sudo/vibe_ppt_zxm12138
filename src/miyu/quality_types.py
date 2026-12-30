"""Device-independent geometry. Measurements and proposals share the same immutable schema."""

from dataclasses import dataclass

ROLES = frozenset(
    [
        "title",
        "subtitle",
        "body",
        "label",
        "metric",
        "visual",
        "step",
        "meta",
        "source",
        "brand",
        "decor",
        "background",
    ]
)


@dataclass(frozen=True, slots=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def area(self):
        return max(0, self.w) * max(0, self.h)


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    role: str
    box: Box
    text: str = ""
    group: str = ""
    font: float = 0
    bold: bool = False
    locked: bool = False
    overflow: float = 0
    lines: int = 0
    color: str = ""
    ink: tuple[Box, ...] = ()
    align: str = "left"
    borders: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class Scene:
    width: int
    height: int
    nodes: tuple[Node, ...]


@dataclass(frozen=True, slots=True)
class Candidate:
    name: str
    scene: Scene
    reasons: tuple[str, ...] = ()
