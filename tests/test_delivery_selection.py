import json
from itertools import product

import pytest

from miyu.delivery_selection import select_delivery


def review(render="DDD", plan="DDD"):
    return {
        "review_counts": {"plan": 2, "render": 2},
        "plan": list(plan),
        "render": list(render),
        "pair_order": [[1, 2], [1, 3], [2, 3]],
    }


TRIO = [True] * 3
EMPTY = [{}, {}, {}]
COPY = {"id": "title", "scope": "each", "stage": "copy", "terms": ["private-title"]}
SET = {"id": "range", "scope": "set", "stage": "visible", "terms": ["private-a", "private-b"]}


def test_plan_is_not_delivery_and_skips_deferred_rules():
    scope = {"ideas": 2, "rules": [COPY, SET]}
    hits = [{}, {"title": [0]}, {"title": [0]}]
    result = select_delivery(scope, hits, [], [], None, planning=True)
    assert result["state"] == "ready" and result["candidate"] == [2, 3]
    assert not result["delivery_pass"] and not result["selected"]
    assert select_delivery(scope, hits, TRIO, TRIO, review())["state"] == "revise"

    bad = select_delivery(dict(scope, ideas=3), hits, [], [], None, planning=True)
    assert bad["redraw"] == [1] and bad["state"] == "revise"
    assert bad["issues"][0]["rule_id"] == "title"
    assert bad["issues"][0]["slots"] == [1]
    assert "private" not in json.dumps(bad)


def test_one_idea_does_not_need_comparisons_or_accept_missing_content():
    scope = {"ideas": 1, "rules": [COPY]}
    hits = [{}, {"title": [0]}, {"title": [0]}]
    result = select_delivery(scope, hits, [True, False, True], [False] * 3, None, locked=[1])
    assert result["selected"] == [3] and result["delivery_pass"]
    assert result["state"] == "verified" and not result["issues"]


def test_cannot_borrow_from_an_unselected_failed_or_duplicate_direction():
    scope = {"ideas": 2, "rules": [SET]}
    hits = [{"range": [0]}, {"range": [0]}, {"range": [1]}]
    for flags, geometry, r in (
        ([True, True, False], TRIO, review()),
        (TRIO, [True, False, False], review()),
        (TRIO, TRIO, review("DRR")),
    ):
        result = select_delivery(scope, hits, flags, geometry, r)
        assert result["state"] == "revise" and not result["selected"]
        assert not result["delivery_pass"] and len(result["redraw"]) == 1
    ok = select_delivery(scope, hits, TRIO, TRIO, review("DRD"))
    assert ok["selected"] == [2, 3] and ok["delivery_pass"]


def test_no_double_count_and_no_terms_in_report():
    rule = dict(SET, terms=[*SET["terms"], "private-c"], minimum=2)
    scope = {"ideas": 3, "rules": [rule]}
    hits = [{"range": [0, 0]}, {"range": [0]}, {}]
    result = select_delivery(scope, hits, TRIO, TRIO, review(), locked=[3])
    assert result["redraw"] == [2]
    (issue,) = result["issues"]
    assert issue["rule_id"] == "range" and issue["missing"] == [1, 2]
    assert issue["needed"] == 1 and issue["slots"] == [1, 2, 3]
    assert "private" not in json.dumps(result)
    hits[1] = {"range": [1]}
    assert select_delivery(scope, hits, TRIO, TRIO, review())["delivery_pass"]


def test_three_requires_both_stages_and_complete_render_consensus():
    scope = {"ideas": 3, "rules": []}
    missing = dict(review(), review_counts={"plan": 1, "render": 2})
    for r in (None, missing, dict(review(), plan=["D", "D", "pending"])):
        result = select_delivery(scope, EMPTY, TRIO, TRIO, r)
        assert result["state"] == "pending" and not result["delivery_pass"]
    for r in (review("D?D"), review("UDD")):
        result = select_delivery(scope, EMPTY, TRIO, TRIO, r)
        assert result["state"] == "unresolved" and not result["redraw"]
        assert not result["selected"]
    good = select_delivery(scope, EMPTY, TRIO, TRIO, review(plan="RRR"))
    assert good["delivery_pass"] and good["selected"] == [1, 2, 3]


def test_prefer_review_over_redraw_and_verified_over_review():
    scope = {"ideas": 2, "rules": []}
    result = select_delivery(scope, EMPTY, TRIO, TRIO, review("RR?"))
    assert result["state"] == "unresolved" and result["candidate"] == [2, 3]
    assert not result["redraw"]
    result = select_delivery(scope, EMPTY, TRIO, TRIO, review("?DR"))
    assert result["selected"] == [1, 3]


def test_minimum_repairs_are_shared_by_content_technical_and_pair_failures():
    scope = {"ideas": 3, "rules": [COPY, SET]}
    hits = [{"title": [0]}, {}, {"title": [0]}]
    flags = [True, False, True]
    result = select_delivery(scope, hits, flags, TRIO, review("RDR"))
    assert result["redraw"] == [2]
    locked = select_delivery(scope, hits, flags, TRIO, review("RDR"), locked=[2])
    assert locked["state"] == "locked_conflict" and not locked["redraw"]
    base = {"ideas": 3, "rules": []}
    assert select_delivery(base, EMPTY, TRIO, TRIO, review("RDR"), locked=[2])["redraw"] == [1, 3]
    conflict = select_delivery(base, EMPTY, TRIO, [False, True, True], review(), locked=[1, 2])
    assert conflict["state"] == "locked_conflict" and not conflict["delivery_pass"]


@pytest.mark.parametrize("bad", [-1, True, 2, "0"])
def test_evidence_indices_must_exist(bad):
    with pytest.raises(ValueError):
        select_delivery(
            {"ideas": 2, "rules": [SET]}, [{"range": [bad]}, {}, {}], TRIO, TRIO, review()
        )


def test_strict_slot_and_pair_inputs():
    inputs = {
        "scope": {"ideas": 2},
        "evidence": EMPTY,
        "technical": TRIO,
        "distinct": TRIO,
        "review": review(),
    }
    for patch in (
        {"scope": {"ideas": 0}},
        {"scope": {"ideas": 4}},
        {"scope": {"ideas": True}},
        {"technical": [True, True, 1]},
        {"distinct": [True, False]},
        {"evidence": [{}, {}]},
        {"locked": [0]},
        {"locked": [True]},
        {"review": dict(review(), pair_order=[[1, 3]])},
    ):
        with pytest.raises(ValueError):
            select_delivery(**{**inputs, **patch})


@pytest.mark.parametrize("ideas", [1, 2, 3])
def test_minimum_repair_against_all_possible_edits(ideas):
    # Independent oracle. Three bits denote the three slots, or the three
    # unordered pairs for repeats. A redraw can supply the missing set term.
    groups = [mask for mask in range(1, 8) if mask.bit_count() == ideas]
    scope = {"ideas": ideas, "rules": [SET]}
    for bad, repeats, locks, coverage in product(range(8), repeat=4):
        edges = [p for p, flag in zip((3, 5, 6), (1, 2, 4), strict=True) if repeats & flag]
        evidence = [{"range": [0, 1] if coverage & bit else [0]} for bit in (1, 2, 4)]
        tech = [not bad & bit for bit in (1, 2, 4)]
        votes = review(["R" if repeats & bit else "D" for bit in (1, 2, 4)])
        locked = [i + 1 for i in range(3) if locks & (1 << i)]
        result = select_delivery(scope, evidence, tech, TRIO, votes, locked=locked)

        possible = []
        for group, edit in product(groups, range(8)):
            kept = group & ~edit
            if edit & ~group or edit & locks or kept & bad:
                continue
            if not (edit or kept & coverage) or any(kept & edge == edge for edge in edges):
                continue
            possible.append((edit.bit_count(), group, edit))
        if not possible:
            assert result["state"] == "locked_conflict" and not result["redraw"]
            continue
        minimum = min(possible)[0]
        assert result["delivery_pass"] == (minimum == 0)
        chosen = sum(1 << (s - 1) for s in result["candidate"])
        changed = sum(1 << (s - 1) for s in result["redraw"])
        assert (minimum, chosen, changed) in possible
