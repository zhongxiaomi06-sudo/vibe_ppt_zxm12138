"""Choose a deliverable subset of the three proposals without borrowing discarded evidence."""

from itertools import combinations

_SLOTS = (1, 2, 3)
_PAIRS = [list(p) for p in combinations(_SLOTS, 2)]
_PRIORITY = {
    "verified": 0,
    "ready": 0,
    "pending": 1,
    "unresolved": 2,
    "revise": 3,
    "locked_conflict": 4,
}


def _content_issues(group, rules, evidence):
    for rule in rules:
        key = rule["id"]
        limit = len(rule["terms"])
        minimum = rule.get("minimum", limit)
        sets = [group] if rule["scope"] == "set" else [(i,) for i in group]
        for slots in sets:
            hits = set()
            for i in slots:
                for term in evidence[i - 1].get(key, []):
                    if type(term) is not int or not 0 <= term < limit:
                        raise ValueError("invalid term index in delivery evidence")
                    hits.add(term)
            if len(hits) < minimum:
                yield {
                    "code": "missing_" + rule["scope"],
                    "slots": list(slots),
                    "rule_id": key,
                    "needed": minimum - len(hits),
                    "missing": sorted(set(range(limit)) - hits),
                }


def _pair_issues(group, distinct, review, planning):
    counts = review.get("review_counts", {})
    for index, pair in enumerate(_PAIRS):
        if not set(pair).issubset(group):
            continue
        if not planning and not distinct[index]:
            yield {"code": "spatial_conflict", "slots": pair.copy()}
        for stage in ("plan",) if planning else ("plan", "render"):
            votes = review.get(stage, [])
            if counts.get(stage) != 2 or len(votes) != 3 or votes[index] == "pending":
                yield {"code": "pending", "stage": stage, "slots": pair.copy()}
            elif (planning or stage == "render") and votes[index] != "D":
                code = "repeat" if votes[index] == "R" else "unresolved"
                yield {"code": code, "stage": stage, "slots": pair.copy()}


def _repairs(group, hard, locked):
    # A single change can fix multiple conflicts. A missing set term can be placed
    # on any unlocked member. These are lower bounds, not guarantees after redraw.
    free = [i for i in reversed(group) if i not in locked]
    for size in range(1, len(free) + 1):
        for edit in combinations(free, size):
            if all(set(edit).intersection(issue["slots"]) for issue in hard):
                return sorted(edit)
    return []


def _candidate(group, issues, locked, planning):
    hard = [issue for issue in issues if issue["code"] not in {"pending", "unresolved"}]
    redraw = []
    if hard:
        redraw = _repairs(group, hard, locked)
        state = "revise" if redraw else "locked_conflict"
        if not redraw:
            blocked = [i["slots"] for i in hard if locked.issuperset(i["slots"])]
            issues.append({"code": state, "slots": sorted(set().union(*blocked))})
    elif issues:
        state = "pending" if any(i["code"] == "pending" for i in issues) else "unresolved"
    else:
        state = "ready" if planning else "verified"
    return {
        "state": state,
        "delivery_pass": state == "verified",
        "candidate": list(group),
        "selected": list(group) if state == "verified" else [],
        "redraw": redraw,
        "issues": issues,
    }


def select_delivery(
    scope: dict,
    evidence: list[dict[str, list[int]]],
    technical: list[bool],
    distinct: list[bool],
    review: dict | None,
    *,
    locked=(),
    planning=False,
) -> dict:
    """Use validated scope and positional evidence. Slots are one-based, terms zero-based.

    A planning pass only checks the text already available. On final review,
    compare_reviews supplies votes for pairs 12, 13, 23. Its verdict for all
    three cannot decide a smaller subset. Plans may evolve during illustration.
    """
    count = scope["ideas"]
    if type(count) is not int or count not in _SLOTS or len(evidence) != 3:
        raise ValueError("expected one to three ideas and three evidence records")
    locked = tuple(locked)
    if any(type(slot) is not int or slot not in _SLOTS for slot in locked):
        raise ValueError("lock slots 1, 2 or 3")
    with_votes = review is not None
    review = review or {}
    if not planning:
        for flags in technical, distinct:
            if len(flags) != 3 or any(type(flag) is not bool for flag in flags):
                raise ValueError("expected three technical and three spatial checks")
        if review.get("pair_order", _PAIRS) != _PAIRS:
            raise ValueError("unexpected review pair order")

    rules = [r for r in scope.get("rules", []) if not planning or r["stage"] == "copy"]
    choices = []
    for group in combinations(_SLOTS, count):
        issues = list(_content_issues(group, rules, evidence))
        if not planning:
            for i in group:
                if not technical[i - 1]:
                    issues.append({"code": "technical", "slots": [i]})
        if not planning or with_votes:
            issues.extend(_pair_issues(group, distinct, review, planning))
        choices.append(_candidate(group, issues, set(locked), planning))

    # Stable ties preserve submission order. A complete group always outranks
    # one awaiting review, which in turn avoids unnecessary rework.
    return min(
        choices,
        key=lambda c: (_PRIORITY[c["state"]], len(c["redraw"]), len(c["issues"])),
    )
