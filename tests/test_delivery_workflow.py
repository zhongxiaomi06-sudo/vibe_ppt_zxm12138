"""The same three candidates must satisfy the brief at planning, proof and review."""

import json
from pathlib import Path

import pytest

from miyu.composition_mcp import Session
from miyu.creative_review import review_proof
from miyu.directions import assess_directions, sealed_sources


def ideas():
    return [
        {
            "idea": story,
            "title": title,
            "note": "Open studio",
            "lead": "13:00 Amara",
            "paper": "#ffffff",
            "ink": "#171717",
            "accent": "#124381",
        }
        for story, title in zip(
            ["river journey", "tracing rings", "overhead birds"],
            ["East", "North", "West"],
            strict=True,
        )
    ]


def scope(n=2):
    return {
        "ideas": n,
        "rules": [
            {
                "id": "speaker",
                "stage": "copy",
                "scope": "each",
                "terms": ["13:00", "Amara"],
                "same_block": True,
            },
            {"id": "programme", "stage": "copy", "scope": "set", "terms": ["East", "West"]},
            {"id": "venue", "stage": "visible", "scope": "each", "terms": ["Hall B"]},
        ],
    }


def art(n, label=True):
    text = '<text x="40" y="40" fill="#181818" font-size="24">Hall B</text>' if label else ""
    return f'<svg><circle cx="110" cy="144" r="{24 * n}" fill="#1A6778"/>{text}</svg>'


def votes(keys, outcome):
    return [
        {
            "stage": stage,
            "key": key,
            "reviewer": reviewer,
            "decisions": list(outcome),
            "observations": ["pair one", "pair two", "pair three"],
        }
        for stage, key in keys.items()
        for reviewer in ("left", "right")
    ]


def test_unfulfillable_copy_stops_before_measurement(tmp_path, monkeypatch):
    def unexpected(*a, **kw):
        pytest.fail("invalid plan was measured")

    monkeypatch.setattr("miyu.precompose._solve", unexpected)
    session = Session(tmp_path, (1150, 930), scope=scope())
    broken = ideas()
    broken[0].update(lead="13:00 Lee", note="Amara")
    with pytest.raises(ValueError, match="delivery"):
        session.plan(broken)
    with pytest.raises(ValueError, match="delivery"):
        Session(tmp_path, (1150, 930), scope=scope(1)).plan(ideas())
    assert not session.plans.exists()
    log = (tmp_path / "rejections.jsonl").read_text()
    assert "Amara" not in log and "13:00" not in log


def test_preflight_rejects_mixed_cli_sessions(tmp_path):
    from miyu.cli import _parser

    opt = ["--scope", "scope.json", "--size", "1100", "900"]
    for args in [["directions", "plan", "ideas.json", "-o", "p"], ["composer-mcp", "--root", "p"]]:
        assert _parser().parse_args(args + opt).scope == Path("scope.json")
    with pytest.raises(ValueError):
        Session(tmp_path, (1100, 900), brief="需要三组独立创意方向", scope=scope()).plan(ideas())


def test_user_scope_bound_across_steps(tmp_path):
    desk = tmp_path / "session"
    t = Session(desk, (1100, 940), brief="Open studio event.", scope=scope())
    slots = t.plan(ideas())
    assert slots[0]["delivery"]["ideas"] == 2
    assert slots[0]["delivery"]["pending"] == ["venue"]
    assert slots == t.plan(ideas())
    with pytest.raises(ValueError, match="scope|brief"):
        Session(desk, t.size, scope=scope(3)).plan(ideas())
    with pytest.raises(ValueError, match="scope|brief"):
        Session(desk, t.size, scope=scope(), brief="Modified").plan(ideas())
    again = Session(desk, t.size)
    with pytest.raises(ValueError, match="delivery"):
        again.draw(1, art(1, False))
    assert not (desk / "art-1.svg").exists()
    # Only East and West jointly qualify. North may lack the label.
    for n in (1, 2, 3):
        again.draw(n, art(n, n != 2))
    again.finish()
    sealed_sources(desk)
    with pytest.raises(ValueError, match="brief"):
        assess_directions(desk, tmp_path / "bad", brief="unrelated")
    proof = tmp_path / "proof"
    result = assess_directions(desk, proof)
    assert result["delivery"]["state"] == "pending"
    keys = result["creative_review"]["keys"]
    assert keys["plan"] == slots[0]["plan_key"]
    check = review_proof(proof, result["proof_key"], votes(keys, "DDD"))
    assert check["delivery"]["delivery_pass"]
    assert check["delivery"]["selected"] == [1, 3]
    conflict = review_proof(proof, result["proof_key"], votes(keys, "DRD"))
    assert not conflict["delivery"]["delivery_pass"]
    assert conflict["delivery"]["state"] == "revise"
    stored = json.loads((proof / "directions.json").read_text())
    stored["delivery"]["selected"] = [1]
    (proof / "directions.json").write_text(json.dumps(stored))
    with pytest.raises(ValueError, match="changed"):
        review_proof(proof, result["proof_key"], votes(keys, "DDD"))


def test_reflow_alone_cannot_meet_two_ideas(tmp_path):
    from miyu import adapt_artwork

    job = Session(tmp_path / "work", (1100, 940), scope=scope())
    job.plan(ideas())
    for n in (1, 2, 3):
        job.draw(n, art(n))
    job.finish()
    rep = adapt_artwork(job.folder, 1, [(1080, 1080)], tmp_path / "adapt")
    assert not rep["delivery"]["delivery_pass"]
    assert rep["delivery"]["state"] == "requires_set"
    assert rep["creative_count"] <= 1


def test_standalone_author_bridge_in_private_folder(tmp_path):
    """The CLI host copies the transport script outside its Python package."""
    import asyncio
    import shutil
    import sys

    from mcp import Client, StdioServerParameters

    from miyu import composition_mcp

    script = shutil.copyfile(composition_mcp.__file__, tmp_path / "transport.py")
    (tmp_path / "size.json").write_text("[1150,930]")
    (tmp_path / "scope.json").write_text(json.dumps(scope()))
    (tmp_path / "prompt.txt").write_text("Open studio")

    async def run():
        server = StdioServerParameters(
            command=sys.executable, args=[str(script), str(tmp_path)], cwd=tmp_path
        )
        async with Client(server, read_timeout_seconds=65) as client:
            invalid = ideas()
            invalid[1]["lead"] = "Private material for speaker and"
            rejected = await client.call_tool("plan", {"concepts": invalid})
            assert rejected.is_error
            error = rejected.content[0].text
            assert "incomplete_copy" in error and "lead" in error and "slot 2" in error
            assert "Private" not in error and not (tmp_path / "plans.json").exists()
            for _ in range(2):
                planned = await client.call_tool("plan", {"concepts": ideas()})
                assert not planned.is_error
            for n in (1, 2, 3):
                result = await client.call_tool("draw", {"slot": n, "svg": art(n)})
                assert not result.is_error
            assert not (await client.call_tool("finish", {})).is_error

    asyncio.run(run())
    assert len(sealed_sources(tmp_path)[1]) == 3


def test_clipped_away_words_are_not_delivery_evidence():
    from miyu.delivery_scope import visible_blocks
    from miyu.directions import artwork_audits

    html = """<main><figure data-role="visual"><svg width="420" height="220" viewBox="0 0 420 220">
      <defs>
        <clipPath id="short"><rect width="64" height="200"/></clipPath>
        <mask id="veil"><rect width="60" height="200" fill="white"/></mask>
      </defs>
      <text x="2" y="30" font-size="18" clip-path="url(#short)">START — HALL B</text>
      <g mask="url(#veil)"><text x="2" y="68" font-size="18">START — HALL C</text></g>
      <text x="2" y="95" font-size="18">HALL D</text>
    </svg></figure></main>"""
    raw = visible_blocks(html)
    observed = artwork_audits([html], (640, 420))[0]["blocks"]["labels"]
    assert observed == ["HALL D"]
    assert raw == ["HALL D"]


def test_host_can_stop_a_duplicate_before_first_drawing(tmp_path):
    desk = tmp_path / "held"
    author = Session(desk, (1150, 930), scope=scope(), hold_for_review=True)
    key = author.plan(ideas())[0]["plan_key"]
    gate = Session(desk, (1150, 930))
    repeat = votes({"plan": key}, "DRD")
    with pytest.raises(ValueError, match="review"):
        gate.draw(1, art(1))
    assert gate.review_plan(key, [])["state"] == "pending"
    assert gate.review_plan(key, repeat[:1])["state"] == "pending"
    assert gate.review_plan(key, repeat)["state"] == "revise"
    # Slot 2 can still change its copy to qualify alongside a locked idea.
    assert gate.review_plan(key, repeat, locked=[1, 3])["redraw"] == [2]
    assert gate.review_plan(key, repeat, locked=[1, 2, 3])["state"] == "locked_conflict"
    assert (
        gate.review_plan(key, [repeat[0], votes({"plan": key}, "DDD")[1]])["state"] == "unresolved"
    )
    with pytest.raises(ValueError, match="key"):
        gate.review_plan("0" * 64, repeat)
    with pytest.raises(ValueError):
        gate.review_plan(key, repeat[:1] * 2)
    with pytest.raises(ValueError, match="review"):
        author.draw(2, art(2))
    assert not list(desk.glob("art-*.svg"))
    approved = gate.review_plan(key, votes({"plan": key}, "RDR"))
    assert approved["state"] == "ready" and approved["candidate"] == [1, 3]
    assert not approved["delivery_pass"]
    with pytest.raises(ValueError, match="already"):
        gate.review_plan(key, repeat)
    again = Session(desk, (1150, 930))
    for i in (1, 2, 3):
        again.draw(i, art(i))
    again.finish()
    sealed_sources(desk)
    receipt = desk / "plan-approval.json"
    assert not receipt.stat().st_mode & 0o222
    receipt.chmod(0o600)
    receipt.write_text("{}")
    with pytest.raises(ValueError, match="approval"):
        sealed_sources(desk)


def test_hold_requires_bound_scope(tmp_path):
    job = Session(tmp_path, (1150, 930), hold_for_review=True)
    with pytest.raises(ValueError, match="scope"):
        job.plan(ideas())
    assert not job.plans.exists()
