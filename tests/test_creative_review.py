import hashlib

import pytest

from miyu.creative_review import compare_reviews, review_key


def packet(stage):
    return review_key(
        stage, [hashlib.sha256(f"doc{i}".encode()).hexdigest() for i in (1, 2, 3)], "same brief"
    )


def reviewers(stage, verdict="DDD", second=None):
    return [
        {
            "stage": stage,
            "key": packet(stage),
            "reviewer": person,
            "decisions": list(votes),
            "observations": ["proof 12", "proof 13", "proof 23"],
        }
        for person, votes in (("A", verdict), ("B", second or verdict))
    ]


def evaluate(reviews, tech=(True, True, True), geometry=(True, True, True), locked=()):
    return compare_reviews(
        {"plan": packet("plan"), "render": packet("render")}, tech, geometry, reviews, locked=locked
    )


def test_identity_order_and_brief_are_bound():
    docs = [hashlib.sha256(c).hexdigest() for c in (b"a", b"b", b"c")]
    key = review_key("plan", docs, "x")
    assert key != review_key("render", docs, "x")
    assert key != review_key("plan", docs[::-1], "x")
    assert key != review_key("plan", docs, "y")
    with pytest.raises(ValueError):
        review_key("plan", docs[:2], "y")


def test_no_auto_approval_and_final_drawing_outweighs_plan():
    assert evaluate([])["state"] == "pending"
    assert not evaluate(reviewers("plan"))["verified_three"]
    assert not evaluate(reviewers("render"))["verified_three"]
    ok = evaluate(reviewers("plan", "RRR") + reviewers("render"))
    assert ok["verified_three"] and ok["plan_alerts"] == [[1, 2], [1, 3], [2, 3]]
    fail = evaluate(reviewers("plan") + reviewers("render", "RDR"))
    assert not fail["verified_three"] and fail["redraw"] == [2]
    assert fail["became_repeat"] == [[1, 2], [2, 3]]
    assert evaluate(reviewers("plan") + reviewers("render", "RDR"), locked=(2,))["redraw"] == [1, 3]


def test_technical_and_lock_and_ambiguity():
    reviews = reviewers("plan") + reviewers("render")
    assert evaluate(reviews, (True, False, True))["redraw"] == [2]
    assert evaluate(reviews, geometry=(True, True, False))["redraw"] == [3]
    blocked = evaluate(reviews, geometry=(True, True, False), locked=(2, 3))
    assert blocked["state"] == "locked_conflict" and not blocked["redraw"]
    for other in ("DUD", "RDD"):
        res = evaluate(reviewers("plan") + reviewers("render", "DUD", other))
        assert not res["verified_three"] and res["state"] == "unresolved"
        assert not res["redraw"]


def test_no_reused_or_wrong_evidence():
    for patch in (
        {"reviewer": "A"},
        {"reviewer": " a "},
        {"key": packet("render")},
        {"stage": "render"},
        {"observations": ["", "b", "c"]},
        {"decisions": ["D", "R"]},
        {"decisions": ["X"] * 3},
        {"extra": True},
    ):
        rows = reviewers("plan")
        rows[1].update(patch)
        with pytest.raises(ValueError):
            evaluate(rows)
    with pytest.raises(ValueError):
        evaluate([], locked=(4,))
    with pytest.raises(ValueError):
        evaluate([], tech=(False, 1, True))


def test_low_level_not_creative_pass(tmp_path):
    from miyu.cli import _parser

    parser = _parser()
    args = parser.parse_args(
        ["directions", "proof", "set", "--reviews", "votes.json", "--lock", "1", "-o", "proof"]
    )
    assert args.lock == [1] and args.reviews.name == "votes.json"
    argv = [
        "directions",
        "adapt",
        "set",
        "--slot",
        "1",
        "--size",
        "1080",
        "1080",
        "--size",
        "1080",
        "1350",
        "-o",
        "sizes",
    ]
    assert parser.parse_args(argv).size == [[1080, 1080], [1080, 1350]]


def test_read_frozen_proof_reject_changes_and_partial_evidence(tmp_path):
    from miyu.creative_review import plan_key, review_key, review_proof, seal_proof

    files = []
    for i in range(1, 4):
        path = tmp_path / str(i) / "index.png"
        path.parent.mkdir()
        path.write_bytes(bytes([i]))
        files.append(hashlib.sha256(path.read_bytes()).hexdigest())
    key = plan_key([{"id": i} for i in range(3)], "test")
    keys = {"plan": key, "render": review_key("render", files, key)}
    data = {
        "creative_review": {"keys": keys, "png_sha256": files},
        "directions": [{"slot": i, "passed": True} for i in range(1, 4)],
        "comparisons": [{"pair": pair, "distinct": True} for pair in [[1, 2], [1, 3], [2, 3]]],
    }
    data["proof_key"] = seal_proof(data)
    import json

    path = tmp_path / "directions.json"
    path.write_text(json.dumps(data))
    votes = reviewers("plan") + reviewers("render")
    for vote in votes:
        vote["key"] = keys[vote["stage"]]
    assert review_proof(tmp_path, data["proof_key"], votes)["verified_three"]
    with pytest.raises(ValueError):
        review_proof(tmp_path, "0" * 64, votes)
    with pytest.raises(ValueError):
        review_proof(tmp_path, data["proof_key"], reviewers("render"))
    (tmp_path / "1/index.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="image"):
        review_proof(tmp_path, data["proof_key"], votes)
    data["directions"][0]["passed"] = False
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="proof"):
        review_proof(tmp_path, data["proof_key"], votes)
