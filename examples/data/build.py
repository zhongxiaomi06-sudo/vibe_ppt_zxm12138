"""A four-slide classroom talk. Read local data and keep every annual bulletin traceable."""

import re
from pathlib import Path

from miyu import Deck, Item, Slide, read_sources

HERE = Path(__file__).resolve().parent
BULLETINS = "https://www.stats.gov.cn/xxgk/sjfb/tjgb2020/"


def build() -> Deck:
    series, material = read_sources([HERE / "births.csv", HERE / "births.md"])
    chart = series.chart
    if chart is None:
        raise ValueError("出生人口样例需要两列 CSV")

    # Ensure the quoted values and the editable chart agree before deriving differences.
    rows = re.findall(r"\[(\d{4})\]\((https://[^)]+)\) \| (\d+) \|", material.text)
    counts = {year: int(value) for year, _, value in rows}
    if chart.labels != list(counts) or chart.values != list(counts.values()):
        raise ValueError("请核对公报摘录和 CSV 中的年份、顺序与人数")
    citations = "\n".join(f"{year} 年公报  {url}" for year, url, _ in rows)
    series.label = "全国出生人口"
    material.label = "国家统计局 · 年度统计公报"
    material.url = BULLETINS
    refs = [series.id, material.id]
    first, prior, current, last = (counts[y] for y in ("2021", "2023", "2024", "2025"))

    return Deck(
        title="全国出生人口的五年变化",
        theme="tide",
        sources=[series, material],
        slides=[
            Slide(
                id="question",
                layout="cover",
                kicker="DATA LITERACY",
                title="同一年出生人口\n是增还是减？",
                body="用五年的统计公报，读懂比较基准。",
                notes="如果听到有人说出生人口增加了，你最想先问他什么？",
                refs=refs,
            ),
            Slide(
                id="series",
                layout="chart",
                highlight="2024",
                kicker="ANNUAL BIRTHS",
                title="四次年度变化里\n只有一次是回升",
                body=f"2024 年回升到 {current} 万人，\n次年降至 {last} 万人。",
                notes=(
                    "每根柱子代表一年的出生人数，单位是万人。"
                    "从左往右看，哪一根比前一根高？\n\n" + citations
                ),
                visual=series.id,
                refs=refs,
            ),
            Slide(
                id="baseline",
                layout="compare",
                kicker="BASE YEAR",
                title=f"同样是 {current} 万人，和哪一年比？",
                body="把 2024 年的出生人数分别与两个年份比较。",
                items=[
                    Item(
                        label=f"多 {current - prior} 万人",
                        text=f"与 2023 年相比，出生人口从 {prior} 万人增至 {current} 万人。",
                    ),
                    Item(
                        label=f"少 {first - current} 万人",
                        text=f"与 2021 年相比，出生人口从 {first} 万人降至 {current} 万人。",
                    ),
                ],
                notes="两次都用 2024 年的人数减去比较年份的人数。换了起点，差额的正负也变了。",
                refs=refs,
            ),
            Slide(
                id="takeaway",
                layout="closing",
                kicker="READING THE TREND",
                title="说增减，先说和哪年比",
                body=f"2025 年比 2021 年少 {first - last} 万人。\n逐年看，还能发现 2024 年的回升。",
                notes="只看首尾，容易漏掉中间的波动。要解释波动的原因，还需要更多资料。",
                refs=refs,
            ),
        ],
    )


if __name__ == "__main__":
    from miyu import export_pptx

    target = HERE.parents[1] / "out" / "data.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    export_pptx(build(), target)
    print(target)
