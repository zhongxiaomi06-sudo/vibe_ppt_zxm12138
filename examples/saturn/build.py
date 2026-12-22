"""A host-authored classroom deck, using three archived Cassini photographs."""

from pathlib import Path

from miyu import Deck, Item, Slide, Source, export_pptx, read_sources

HERE = Path(__file__).resolve().parent


def build() -> Deck:
    images = read_sources([HERE / f"{n}.jpg" for n in ("11613", "11518", "11665")])
    for source, slug in zip(
        images,
        [
            "photojournal/post-equinox-color",
            "photojournal/from-rings-to-planet",
            "resource/a-small-find-near-equinox",
        ],
        strict=True,
    ):
        source.url = f"https://science.nasa.gov/{slug}/"
        source.label = "NASA / JPL / SSI   ·   PIA" + source.label[:5]
    facts = Source(
        id="rings",
        label="NASA Science  ·  Saturn Facts",
        url="https://science.nasa.gov/saturn/facts/",
        text="土星环主要由冰和岩石碎块组成。环系从土星向外最远延伸约 282,000 公里，主环典型的垂直厚度约为 10 米。",
    )
    images[0].text = "土星昼夜平分时，太阳以极低的角度照到环面，突起会投下长影。"
    images[1].text = "土卫一的影子刚刚离开土星环，落在行星上，位于环影下方。"
    images[2].text = "B 环外侧区域有颗小卫星。影长约 41 公里，推算其高出环面约 200 米。"
    return Deck(
        title="用影子读懂土星环",
        theme="ember",
        sources=[facts, *images],
        slides=[
            Slide(
                id="open",
                layout="cover",
                title="土星环里，\n藏着什么？",
                kicker="CASSINI     /     SATURN",
                body="看卡西尼号的三张照片，\n循着影子寻找一颗小卫星。",
                refs=["s1", "s2", "s3"],
                visual="s1",
                notes="从土星本身开始看。细薄的环越过画面，环上的物体却很难分辨。",
            ),
            Slide(
                id="scale",
                layout="compare",
                title="铺得这么远，却薄得惊人",
                kicker="THE RINGS",
                body="远看连成一片的土星环，由无数冰块和岩石碎片组成。",
                items=[
                    Item(label="约 28.2 万公里", text="环系从土星向外延伸的距离。"),
                    Item(label="约 10 米", text="这是主环通常的垂直厚度。"),
                ],
                refs=["rings"],
                notes="让听众用手势分别指出径向距离和垂直厚度。两个数字描述的方向不同。",
            ),
            Slide(
                id="trace",
                layout="photo",
                title="那条黑线下，\n还有一道短影",
                kicker="THE SHADOW",
                body="沿着土星上的弧形环影往下看。\n你能找到土卫一投下的短影吗？",
                visual="s2",
                detail={"x": 0.542, "y": 0.697, "zoom": 8},
                refs=["s2"],
                notes="先让大家找短影，再说出土卫一的名字。这张图说明，卫星可以在照片里只留下影子。",
            ),
            Slide(
                id="light",
                layout="steps",
                title="太阳贴近环面时，影子会变长",
                kicker="EQUINOX",
                items=[
                    Item(label="等待低角度光照", text="土星昼夜平分前后，\n阳光几乎沿着环面照来。"),
                    Item(label="寻找细长的暗影", text="高出环面的物体会挡住阳光，在环上留下长影。"),
                    Item(
                        label="由影长估算高度", text="知道光线与环面的夹角，\n就能用影长推算高度。"
                    ),
                ],
                refs=["s1", "s3"],
                notes="想想傍晚操场上的人影。人的高度没变，太阳越低，影子越长。",
            ),
            Slide(
                id="moonlet",
                layout="photo",
                title="一道长影，\n一颗小卫星",
                kicker="SATURN     /     B RING",
                body="中央亮点的影子长约 41 公里。\n研究人员据此推算，这颗小卫星\n高出环面约 200 米。",
                visual="s3",
                detail={"x": 0.494, "y": 0.486, "zoom": 4},
                refs=["s3"],
                notes="请看图像中心的亮点及其上方细影。这里的高度是高出环面的部分，不能直接当作直径。",
            ),
            Slide(
                id="end",
                layout="closing",
                title="照片能拍下影子，\n高度是怎么算出来的？",
                body="试着画出光线、环面和卫星高度组成的直角三角形。\n已知影长，还需要知道哪个角？",
                kicker="CLASSROOM     /     DISCUSSION",
                refs=["s1", "s3"],
                notes="请同学标出太阳光线和环面的夹角。若视作平面，高度等于影长乘以这个夹角的正切。",
            ),
        ],
    )


if __name__ == "__main__":
    print(export_pptx(build(), HERE.parents[1] / "out/saturn.pptx"))
