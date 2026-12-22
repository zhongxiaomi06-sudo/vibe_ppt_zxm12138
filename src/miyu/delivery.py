"""Carry an optional delivery scope from composition through frozen re-review.

All text stays in the private authoring session. Reports use rule IDs and term
indices. A pending illustration is never counted as delivered evidence.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .delivery_scope import DeliveryScope, copy_blocks, evidence, resolve_scope, visible_blocks
from .delivery_selection import select_delivery


def _brief_key(brief):
    return hashlib.sha256(brief.encode()).hexdigest()


def bind_scope(scope, brief):
    req = resolve_scope(scope, brief)
    if req is None:
        return None
    return {"requirements": req.model_dump(mode="json"), "brief_sha256": _brief_key(brief)}


def scope_for(plans, brief=""):
    saved = plans[0].get("delivery")
    if any(p.get("delivery") != saved for p in plans):
        raise ValueError("inconsistent delivery scope")
    if saved is None:
        return None
    if brief and saved["brief_sha256"] != _brief_key(brief):
        raise ValueError("brief changed since planning")
    return DeliveryScope.model_validate(saved["requirements"])


def _feasible(scope, hits):
    decision = select_delivery(scope, hits, [], [], None, planning=True)
    if decision["state"] != "ready":
        from .composition_gate import GateError

        message = f"delivery requirements unmet before lock: {decision['issues']}"
        raise GateError(message, public=message)


def plan_scope(concepts, scope, brief):
    bound = bind_scope(scope, brief)
    if bound is not None:
        scope = DeliveryScope.model_validate(bound["requirements"])
        _feasible(bound["requirements"], [evidence(scope, copy_blocks(c), None) for c in concepts])
    return bound


def slot_notes(plan):
    if "delivery" not in plan:
        return {}
    scope = scope_for([plan])
    copy = copy_blocks(plan)
    hits = evidence(scope, copy, copy)
    return {
        "delivery": {
            "ideas": scope.ideas,
            "pending": [
                r.id for r in scope.rules if r.stage == "visible" and len(hits[r.id]) < r.minimum
            ],
            "hits": hits,
        }
    }


def check_unlocked(plans, folder: Path, slot, source):
    scope = scope_for(plans)
    if not scope or not scope.rules:
        return
    # Unknown drawings are optimistic only for feasibility. Copy cannot change.
    hits = []
    for idx, plan in enumerate(plans, 1):
        page = folder / f"direction-{idx}.html"
        raw = source if idx == slot else page.read_text() if page.exists() else None
        row = evidence(scope, copy_blocks(plan), visible_blocks(raw) if raw else None)
        if raw is None:
            for r in scope.rules:
                if r.stage == "visible":
                    row[r.id] = list(range(len(r.terms)))
        hits.append(row)
    contract = scope.model_dump(mode="json")
    for r in contract["rules"]:
        r["stage"] = "copy"
    _feasible(contract, hits)


def delivered_hits(plan, blocks):
    """Check copy on rendered text fields and visible terms across fields and illustration."""
    if "delivery" not in plan:
        return {}
    scope = scope_for([plan])
    return {"content_hits": evidence(scope, blocks["copy"], blocks["copy"] + blocks["labels"])}


def decision_input(scope):
    data = scope.model_dump(mode="json")
    for rule in data["rules"]:
        rule["terms"] = [str(i) for i in range(len(rule["terms"]))]
    return data


def evaluate_set(result, review, locked):
    return select_delivery(
        result["scope_index"],
        [r["content_hits"] for r in result["directions"]],
        [r["passed"] for r in result["directions"]],
        [p["distinct"] for p in result["comparisons"]],
        review,
        locked=locked,
    )


def evaluate_formats(scope, original, rows):
    """A single source can only finish a single-idea brief."""
    for row in [original, *rows]:
        row["missing_rules"] = [
            r.id
            for r in scope.rules
            if (r.scope == "each" or scope.ideas == 1)
            and len(row.get("content_hits", {}).get(r.id, ())) < r.minimum
        ]
    ok = all(x["passed"] and not x["missing_rules"] for x in [original, *rows])
    return {
        "delivery_pass": ok and scope.ideas == 1,
        "requested": scope.ideas,
        "state": "revise" if not ok else "requires_set" if scope.ideas != 1 else "verified",
    }
