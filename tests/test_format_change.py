"""A crop, a reflow and an independent idea are different claims."""

import json
from copy import deepcopy

import pytest

from miyu.adaptations import adapt_artwork
from miyu.composition_mcp import Session
from miyu.format_change import classify_format_change


def sample():
    return {
        "artwork_sha256": "a" * 64,
        "size": [1000, 600],
        "boxes": {"art": [0, 0, 500, 600], "title": [520, 100, 450, 130]},
        "text": {"title": "River walk"},
        "window": [0, 0, 1, 1],
    }


def test_equivalent_geometry_is_a_scale_including_one_to_one():
    source = sample()
    assert classify_format_change(source, deepcopy(source))["kind"] == "scale"
    smaller = dict(
        source, size=[500, 300], boxes={"art": [0, 0, 250, 300], "title": [260, 50, 225, 66]}
    )
    result = classify_format_change(source, smaller)
    assert result["kind"] == "scale"
    assert result["evidence"]["scale"] == 0.5
    assert "River walk" not in json.dumps(result)


def test_identical_art_changes_reading_order_even_on_same_canvas():
    target = sample()
    target["boxes"] = {"art": [250, 150, 500, 450], "title": [260, 0, 480, 130]}
    result = classify_format_change(sample(), target)
    assert result["kind"] == "reflow"
    assert result["evidence"]["relations"] == [["art", "title", "left", "below"]]
    # Reading order may also change without changing picture dimensions.
    target["boxes"] = {"art": [500, 0, 500, 600], "title": [20, 100, 450, 130]}
    assert classify_format_change(sample(), target)["kind"] == "reflow"


def test_affine_padding_of_the_whole_group_is_not_a_reflow():
    source = sample()
    target = sample()
    target["size"] = [500, 800]
    target["boxes"] = {"art": [0, 250, 250, 300], "title": [260, 300, 225, 65]}
    report = classify_format_change(source, target)
    assert report["kind"] == "scale"
    assert report["evidence"]["scale"] == 0.5
    assert report["evidence"]["translation"] == [0, 250]


def test_distinct_relative_sizes_can_reflow_without_changing_block_centres():
    target = sample()
    target["boxes"]["title"] = [520, 35, 450, 260]
    finding = classify_format_change(sample(), target)
    assert finding["kind"] == "reflow"
    assert finding["evidence"]["relations"] == []
    assert finding["evidence"]["relative_resize"] == [["art", "title", "height"]]


def test_same_order_can_still_reflow_but_rounding_is_not_a_redesign():
    target = sample()
    target["boxes"]["title"][1] += 140
    assert classify_format_change(sample(), target)["kind"] == "reflow"
    target["boxes"]["title"][1] -= 137
    assert classify_format_change(sample(), target)["kind"] == "unknown"


def test_only_a_recorded_window_of_the_same_master_proves_reframing():
    source = dict(sample(), boxes={"art": [0, 0, 1000, 600]}, text={})
    target = dict(source, size=[500, 600], boxes={"art": [0, 0, 500, 600]})
    assert classify_format_change(source, target)["kind"] == "unknown"
    target["window"] = [0.5, 0, 0.5, 1]
    result = classify_format_change(source, target)
    assert result["kind"] == "crop"
    assert result["evidence"]["windows"] == [source["window"], target["window"]]
    target["artwork_sha256"] = "b" * 64
    assert classify_format_change(source, target)["kind"] == "unknown"


def test_combination_exposes_both_findings():
    target = sample()
    target["window"] = [0, 0, 0.5, 1]
    target["boxes"]["title"][1] += 120
    finding = classify_format_change(sample(), target)
    assert finding["kind"] == "reflow"
    assert finding["evidence"]["window_changed"] is True


@pytest.mark.parametrize(
    "patch",
    [
        {"artwork_sha256": None},
        {"artwork_sha256": "bad"},
        {"window": None},
        {"window": [0.5, 0, 0.6, 1]},
        {"window": [0, 0, float("nan"), 1]},
        {"size": [True, 600]},
        {"boxes": {"title": [0, 0, 100, 50]}},
        {"boxes": {"art": [0, 0, 10, 20], "title": [0, 0, 0, 100]}},
        {"boxes": {"art": [0, 0, 1001, 600], "title": [20, 10, 500, 100]}},
        {"text": {}},
        {"text": {"title": "River walks"}},
    ],
)
def test_weak_or_changed_evidence_cannot_prove_equivalence(patch):
    result = classify_format_change(sample(), {**sample(), **patch})
    assert result["kind"] == "unknown"
    assert result["evidence"]["reason"]
    json.dumps(result, allow_nan=False)


def test_report_uses_measured_roles_and_sealed_picture(tmp_path, monkeypatch):
    folder = tmp_path / "frozen"
    author = Session(folder, (1200, 700))
    slots = author.plan(
        [
            {
                "idea": word,
                "title": "River walk",
                "lead": "Meet by the bridge",
                "paper": "#FFFFFF",
                "ink": "#101010",
                "accent": "#004488",
            }
            for word in ("Bridge", "House", "Bank")
        ]
    )
    for i, slot in enumerate(slots, 1):
        author.draw(
            i,
            f'<svg viewBox="-5 0 100 90"><circle cx="40" cy="40" r="{20 + i}" fill="#1864E0"/></svg>',
        )
    author.finish()
    from miyu import adaptations

    actual = adaptations._reflow
    monkeypatch.setattr(
        adaptations,
        "_reflow",
        lambda plan, size, r: None if size[0] == 130 else actual(plan, size, r),
    )
    output = tmp_path / "proof"
    report = adapt_artwork(folder, 1, [(1200, 700), (500, 980), (130, 3300)], output)
    assert report == json.loads((output / "adaptations.json").read_text())
    same, tall, missing = report["sizes"]
    assert same["change"]["kind"] == "scale"
    assert tall["change"]["kind"] == "reflow"
    assert tall["change"]["evidence"]["window_changed"] is False
    assert missing["change"]["kind"] == "unknown"
    assert report["creative_count"] == 1
    assert report["technical_pass"] is False
