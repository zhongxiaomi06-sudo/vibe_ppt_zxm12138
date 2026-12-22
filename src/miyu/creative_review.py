"""Combine independent observations without treating visual distance as creativity.

The host controls assessor assignment. Hashes identify the material being reviewed,
not reviewer identity or the quality of the observations. Never call a model here.
"""

import hashlib
import json
import re
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

PAIRS = ((1, 2), (1, 3), (2, 3))
STAGES = ("plan", "render")
HEX = r"^[0-9a-f]{64}$"


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    stage: Literal["plan", "render"]
    key: str = Field(pattern=HEX)
    reviewer: str = Field(min_length=1, max_length=64)
    decisions: list[Literal["D", "R", "U"]] = Field(min_length=3, max_length=3)
    observations: list[str] = Field(min_length=3, max_length=3)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def review_key(stage, hashes, context):
    if (
        stage not in STAGES
        or len(hashes) != 3
        or not all(isinstance(x, str) and re.fullmatch(HEX, x) for x in hashes)
    ):
        raise ValueError("expected three ordered input hashes")
    return _digest(["miyu.creative/1", stage, hashes, context])


def plan_key(plans, brief):
    if "delivery" in plans[0]:
        # Binding already contains the exact brief digest. A resumed CLI proof
        # may omit the original text but cannot substitute another request.
        from .delivery import scope_for

        scope_for(plans, brief)
        brief = plans[0]["delivery"]["brief_sha256"]
    return review_key("plan", [_digest(p) for p in plans], brief)


def _corrections(technical, distinct, results, locked):
    # A rejected slot must be revised. Each conflict requires at least one endpoint.
    # When several minimal sets exist protect the earliest submitted slot first.
    locked = tuple(locked)
    if any(type(i) is not int or i not in (1, 2, 3) for i in locked):
        raise ValueError("lock slots 1, 2 or 3")
    required = {i for i, ok in enumerate(technical, 1) if not ok}
    edges = [
        pair
        for pair, ok, vote in zip(PAIRS, distinct, results, strict=True)
        if not ok or vote == "R"
    ]
    free = [i for i in (3, 2, 1) if i not in locked]
    for n in range(len(free) + 1):
        for subset in combinations(free, n):
            if required.issubset(subset) and all(set(pair).intersection(subset) for pair in edges):
                return sorted(subset)
    return None


def _observations(keys, reviews):
    votes = {stage: {} for stage in keys}
    rows = TypeAdapter(list[Observation]).validate_python(list(reviews))
    for row in rows:
        reviewer = row.reviewer.casefold()
        if row.stage not in keys:
            raise ValueError("wrong review stage")
        peers = votes[row.stage]
        if row.key != keys[row.stage] or reviewer in peers or len(peers) >= 2:
            raise ValueError("wrong material or duplicate/excess reviewer")
        if any(not 1 <= len(note.strip()) <= 1000 for note in row.observations):
            raise ValueError("each pair requires an observation or evidence reference")
        peers[reviewer] = row.decisions

    def agreement(peers):
        if len(peers) != 2:
            return ["pending"] * 3
        return [a if a == b else "?" for a, b in zip(*peers.values(), strict=True)]

    return rows, votes, {s: agreement(v) for s, v in votes.items()}


def review_plan(plans, reviews, *, locked=()):
    """A pre-drawing decision only. Never use it as an assessment of rendered work."""
    from .delivery import scope_for
    from .delivery_scope import copy_blocks, evidence
    from .delivery_selection import select_delivery

    scope = scope_for(plans)
    if scope is None:
        raise ValueError("review needs a bound delivery scope")
    key = plan_key(plans, "")
    rows, votes, results = _observations({"plan": key}, reviews)
    review = {"plan": results["plan"], "review_counts": {"plan": len(votes["plan"])}}
    decision = select_delivery(
        scope.model_dump(mode="json"),
        [evidence(scope, copy_blocks(p), None) for p in plans],
        [],
        [],
        review,
        locked=locked,
        planning=True,
    )
    return {
        "key": key,
        "evidence_sha256": _digest([r.model_dump() for r in rows]),
        **review,
        **decision,
    }


def compare_reviews(keys, technical, distinct, reviews, *, locked=()):
    """Three booleans per axis, in slot order and pair order 12, 13, 23 respectively."""
    if set(keys) != set(STAGES) or any(
        not isinstance(v, str) or not re.fullmatch(HEX, v) for v in keys.values()
    ):
        raise ValueError("need both review keys")
    for flags in (technical, distinct):
        if len(flags) != 3 or any(type(x) is not bool for x in flags):
            raise ValueError("need three technical and three spatial checks")
    rows, votes, outcomes = _observations(keys, reviews)
    ideas, images = (outcomes[s] for s in STAGES)
    retry = _corrections(technical, distinct, images, locked)
    if retry is None:
        state = "locked_conflict"
    elif retry:
        state = "revise"
    elif "pending" in images or "pending" in ideas:
        state = "pending"
    elif any(label != "D" for label in images):
        state = "unresolved"
    else:
        state = "verified"

    return {
        "schema": "miyu.creative/1",
        "mode": "independent",
        "keys": dict(keys),
        "pair_order": [list(p) for p in PAIRS],
        "review_counts": {s: len(v) for s, v in votes.items()},
        "evidence_sha256": _digest([row.model_dump() for row in rows]),
        "plan": ideas,
        "render": images,
        "plan_alerts": [list(p) for p, v in zip(PAIRS, ideas, strict=True) if v == "R"],
        "became_repeat": [
            list(p) for p, i, v in zip(PAIRS, ideas, images, strict=True) if i == "D" and v == "R"
        ],
        "state": state,
        "verified_three": state == "verified",
        "redraw": retry or [],
    }


def inspect_set(plans, rows, pairs, previews, *, brief="", reviews=(), locked=()):
    """Inspect actual rendered proofs. The automatic signals are advisory only."""
    from .idea_evidence import plan_signals, render_signals

    plan = plan_key(plans, brief)
    hashes = [hashlib.sha256(f.read_bytes()).hexdigest() for f in previews]
    keys = {"plan": plan, "render": review_key("render", hashes, plan)}
    decision = compare_reviews(
        keys, [r["passed"] for r in rows], [p["distinct"] for p in pairs], reviews, locked=locked
    )
    decision["png_sha256"] = hashes
    decision["signals"] = {
        "plan": plan_signals([p["idea"] for p in plans]),
        "render": render_signals(previews, [r["preflight"]["boxes"] for r in rows]),
    }
    return decision


def seal_proof(result):
    """Record this value separately at creation to check a later review against the same proof."""
    return _digest({k: v for k, v in result.items() if k != "proof_key"})


def review_proof(folder: Path, proof_key: str, reviews, *, locked=()):
    """Evaluate a frozen proof. Never re-render the viewed images to approximate a match."""
    folder = Path(folder)
    result = json.loads((folder / "directions.json").read_bytes())
    if (
        not isinstance(result, dict)
        or proof_key != result.get("proof_key")
        or seal_proof(result) != proof_key
    ):
        raise ValueError("wrong proof or changed technical report")
    previous = result["creative_review"]
    keys = previous["keys"]
    hashes = [
        hashlib.sha256((folder / str(i) / "index.png").read_bytes()).hexdigest() for i in (1, 2, 3)
    ]
    if (
        hashes != previous["png_sha256"]
        or review_key("render", hashes, keys["plan"]) != keys["render"]
    ):
        raise ValueError("image changed after proof")
    rows = result["directions"]
    pairs = result["comparisons"]
    if [row["slot"] for row in rows] != [1, 2, 3] or [tuple(p["pair"]) for p in pairs] != list(
        PAIRS
    ):
        raise ValueError("unexpected proof order")
    locked = tuple(locked)
    result_review = {
        "proof_key": proof_key,
        "png_sha256": hashes,
        **compare_reviews(
            keys,
            [r["passed"] for r in rows],
            [p["distinct"] for p in pairs],
            reviews,
            locked=locked,
        ),
    }
    if "scope_index" in result:
        from .delivery import evaluate_set

        result_review["delivery"] = evaluate_set(result, result_review, locked)
    return result_review
