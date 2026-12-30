import pytest

from miyu.precompose import plan_compositions


def test_line_box_repair_needs_free_space():
    from dataclasses import replace

    from miyu.directions import _leading_space
    from miyu.quality_types import Box, Node, Scene

    b = Box(60, 0, 60, 80)
    name = Node("a", "title", b, font=60, overflow=5, ink=(b,))
    other = Node("b", "subtitle", Box(40, 87, 180, 20))
    assert not _leading_space(Scene(300, 200, (name, other)))
    assert not _leading_space(Scene(300, 86, (name,)))
    assert not _leading_space(Scene(300, 200, (replace(name, locked=True),)))
    assert not _leading_space(Scene(300, 200, (replace(name, overflow=25),)))
    other = replace(other, box=Box(121, 80, 45, 50))
    assert _leading_space(Scene(300, 200, (name, other)))["a"]["box"]["h"] == 86


def concepts():
    return [
        {
            "idea": i,
            "title": "听见树林的回声" if n != 1 else "The texture of silence",
            "lead": "A field guide to listening",
            "note": "Test",
            "paper": "#FAF5E6",
            "ink": "#282522",
            "accent": "#ACE599",
            "face": f,
            "aspect": a,
        }
        for n, (i, f, a) in enumerate(
            [("pine", "serif", 1.7), ("sound", "sans", 0.7), ("rain", "mono", 1)]
        )
    ]


def test_measure_before_art():
    plans = plan_compositions(concepts(), size=(1200, 860))
    assert len(plans) == 3
    assert len({p["direction"] for p in plans}) == 3
    for p in plans:
        assert p["layout_revision"] == 3 and p["type"]["loaded"]
        assert "word_splits" in p
        assert p["ink"] != "#ACE599"
        assert p["boxes"]["art"][2] > 200
        assert p["font"]["title"] > p["font"]["lead"]
        assert p["lines"]["title"]
        assert all(
            x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= 1200 and y + h <= 860
            for x, y, w, h in p["boxes"].values()
        )


def test_duplicate_and_unsafe():
    c = concepts()
    with pytest.raises(ValueError):
        plan_compositions([c[0]] * 3, size=(880, 900))
    c[0]["paper"] = "url(//private)"
    with pytest.raises(ValueError):
        plan_compositions(c, size=(880, 900))


def test_binding_before_lock_and_ink_replay(tmp_path):
    import json

    from miyu.composition_mcp import Session
    from miyu.directions import sealed_sources

    items = concepts()
    items[2]["ink"] = "#FFFEED"
    t = Session(tmp_path, (1200, 860), brief="标注 Edition Two。", required=["Test"])
    slots = t.plan(items)
    p = json.loads(t.plans.read_text())
    assert p[2]["correction"] and p[2]["requested_ink"] == "#FFFEED"
    assert p[1]["required"] == ["Edition Two", "Test"]
    assert all(s["required_in_art"] == ["Edition Two"] for s in slots)
    with pytest.raises(ValueError, match="missing required copy"):
        t.draw(1, '<svg><desc>Edition Two</desc><circle r="22"/></svg>')
    rejection = (tmp_path / "rejections.jsonl").read_text()
    assert json.loads(rejection)["reason"] == "missing_required_copy"
    assert "Edition Two" not in rejection
    assert not (tmp_path / "art-1.svg").exists()
    for n, slot in enumerate(slots, 1):
        w, h = slot["frame"][2:]
        svg = f'<svg viewBox="0 0 {w} {h}"><circle cx="80" cy="120" r="{n * 15}"/><text x="10" y="30">Edition Two</text></svg>'
        t.draw(n, svg)
    t.finish()
    assert sealed_sources(tmp_path)[0] == p


def test_full_flow(tmp_path):
    import asyncio

    from miyu.composition_mcp import MCPServer, Session
    from miyu.quality_surface import optimize_surface

    t = Session(tmp_path, (800, 1000))
    app = MCPServer("work")
    for m in [t.plan, t.draw, t.finish]:
        app.tool()(m)
    tools = asyncio.run(app.list_tools())
    assert "concepts" in tools[0].input_schema["properties"]
    with pytest.raises(ValueError):
        t.draw(1, "x")
    slots = t.plan(concepts())
    assert slots == t.plan(concepts())
    assert not t.page.exists()
    with pytest.raises(ValueError):
        t.finish()
    for i in range(1, 4):
        art = f'<svg><circle cx="130" cy="140" r="{i * 40}"/></svg>'
        assert "LOCKED" in t.draw(i, art)
        if i == 1:
            with pytest.raises(ValueError):
                t.draw(2, art)
    t.finish()
    assert t.finish() == "LOCKED"
    proof = optimize_surface(t.page.read_text(), tmp_path / "proof", observe=True, size=t.size)
    assert proof["status"] == "verified"


def test_set_proof_and_fail_closed(tmp_path):
    import json

    from miyu.composition_mcp import Session
    from miyu.directions import assess_directions, sealed_sources

    t = Session(tmp_path / "session", (1100, 930))
    items = concepts()
    del items[0]["aspect"]
    slots = t.plan(items)
    for slot in slots:
        i = slot["slot"]
        _x, _y, w, h = slot["frame"]
        mark = [
            f'<circle cx="{w // 2}" cy="{h // 2}" r="{min(w, h) // 3}"/>',
            f'<rect x="0" y="0" width="{w // 2}" height="{h}"/>',
            f'<path d="M0 1L{w} {h}L0 {h}Z"/>',
        ][i - 1]
        t.draw(i, f'<svg viewBox="0 0 {w} {h}" fill="#223489">{mark}</svg>')
    t.finish()
    target = tmp_path / "results"
    res = assess_directions(t.folder, target)
    assert res["technical_pass"] and res["usable_count"] == 3
    assert all(
        r["preflight"]["boxes"]["art"] == s["frame"]
        for r, s in zip(res["directions"], slots, strict=True)
    )
    with pytest.raises(FileExistsError):
        assess_directions(t.folder, target)
    file = t.folder / "plans.json"
    file.chmod(0o600)
    data = json.loads(file.read_text())
    data[0]["title"] += "changed"
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="plan changed"):
        sealed_sources(t.folder)
