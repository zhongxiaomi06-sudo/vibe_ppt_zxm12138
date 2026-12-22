"""The serializable contract shared by the SDK, model adapter, and CLI."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Theme = Literal["miyu", "tide", "ember"]
Layout = Literal["cover", "focus", "steps", "compare", "chart", "photo", "closing", "list"]


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class Chart(Model):
    name: str = Field(min_length=1, max_length=80)
    labels: list[Annotated[str, Field(min_length=1, max_length=20)]] = Field(
        min_length=2, max_length=10
    )
    values: list[float] = Field(min_length=2, max_length=10)

    @model_validator(mode="after")
    def aligned(self) -> Self:
        if any(s.startswith(("=", "{=")) for s in [self.name, *self.labels]):
            raise ValueError("图表字段不接受工作簿公式")
        if len(self.labels) != len(self.values) or len(set(self.labels)) != len(self.labels):
            raise ValueError("图表需一一对应的分类与数值，分类不能重复")
        return self


class Source(Model):
    id: Id
    label: str = Field(min_length=1, max_length=180)
    text: str = Field(default="", max_length=8000)
    url: str = Field(default="", max_length=1024)
    image: str = Field(default="", max_length=12_000_000, description="Base64 JPEG or PNG")
    chart: Chart | None = None

    @model_validator(mode="after")
    def check_content(self) -> Self:
        if not (self.text or self.image or self.chart):
            raise ValueError("来源没有文字、图片或数据")
        if self.image and self.chart:
            raise ValueError("图片和数据应各自独立记录")
        if self.url and not self.url.startswith(("https://", "http://")):
            raise ValueError("只接受 HTTP(S) 引用，框架不会自动访问")
        return self


class Item(Model):
    label: str = Field(min_length=1, max_length=60)
    text: str = Field(default="", max_length=180)


class Detail(Model):
    """Normalized image coordinates of the region to magnify."""

    x: float = Field(ge=0.1, le=0.9)
    y: float = Field(ge=0.1, le=0.9)
    zoom: int = Field(default=5, ge=3, le=9)


class Slide(Model):
    composition: str = Field(default="", pattern=r"^[a-z]{0,24}$")
    detail: Detail | None = None
    highlight: str = Field(default="", max_length=20)
    id: Id
    layout: Layout = "focus"
    title: str = Field(min_length=1, max_length=96)
    kicker: str = Field(default="", max_length=68)
    body: str = Field(default="", max_length=360)
    items: list[Item] = Field(default_factory=list, max_length=4)
    notes: str = Field(default="", max_length=3000)
    refs: list[Id] = Field(default_factory=list, max_length=16)
    visual: str = Field(default="", max_length=64)

    @model_validator(mode="after")
    def layout_contract(self) -> Self:
        if self.highlight and self.layout != "chart":
            raise ValueError("仅图表页可指定突出显示的分类")
        if self.detail and self.layout != "photo":
            raise ValueError("只有照片页可以加局部放大")
        if self.layout in {"list", "steps", "compare"}:
            if len(self.items) < 2 or (self.layout == "compare" and len(self.items) != 2):
                raise ValueError("对比需要两项，列表和步骤需要二至四项")
        elif self.items:
            raise ValueError("此版式无法展示 items，请用 list、steps 或 compare")
        if self.layout in {"chart", "photo"} and not self.visual:
            raise ValueError("该页需要 visual 来源 ID")
        if self.visual and (
            self.layout not in {"photo", "cover", "chart"} or self.visual not in self.refs
        ):
            raise ValueError("visual 必须是该图表、照片或封面页 refs 中的来源")
        if len(set(self.refs)) != len(self.refs):
            raise ValueError("请勿重复引用同一来源")
        return self


class Selection(Model):
    """Original inference record. Indices refer to evidence, never to coordinates."""

    page: Id
    sentences: list[Annotated[str, Field(max_length=360)]] = Field(max_length=12)
    lead: int = Field(ge=0)
    support: int = Field(ge=0)
    intent: Literal["contrast", "explain", "sequence", "question", "quantity"]
    snippet: str = Field(default="", max_length=300)
    tokens: int = Field(ge=0, default=0)

    @model_validator(mode="after")
    def evidence(self) -> Self:
        if max(self.lead, self.support) >= len(self.sentences):
            raise ValueError("原文选择越界")
        return self


class Direction(Model):
    engine: Literal["studio/2"] = "studio/2"
    model: str = Field(max_length=120)
    brief: str = Field(max_length=2000)
    style: Literal["documentary", "ledger", "technical", "editorial"]
    decisions: list[Selection] = Field(max_length=40)
    motif: list[Item] = Field(default_factory=list, max_length=4)
    series: str = Field(default="", max_length=64)


class Deck(Model):
    direction: Direction | None = None
    schema_version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=160)
    theme: Theme = "miyu"
    sources: list[Source] = Field(default_factory=list, max_length=64)
    slides: list[Slide] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def links(self) -> Self:
        index = {s.id: s for s in self.sources}
        if len(index) != len(self.sources) or len({s.id for s in self.slides}) != len(self.slides):
            raise ValueError("页 ID 和来源 ID 必须各自唯一")
        if self.direction and self.direction.series:
            key = self.direction.series
            if key not in index or not index[key].chart:
                raise ValueError("封面趋势必须引用图表")
        for page in self.slides:
            if page.composition and not self.direction:
                raise ValueError("只有第二版设计稿可以固定构图")
            if not set(page.refs) <= index.keys():
                raise ValueError(f"{page.id} 引用了未知来源")
            if page.visual:
                data = index[page.visual]
                if not (data.chart if page.layout == "chart" else data.image):
                    raise ValueError(f"{page.id} 的版式与来源类型不符")
                if page.highlight and page.highlight not in data.chart.labels:
                    raise ValueError("突出显示的分类不在图表中")
        return self
