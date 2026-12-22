"""Offline subset selection on frozen v10 artwork, v11 reviews and content labels.

Run from the repository root with the project environment and a NEW directory:
.venv/bin/python experiments/composition/delivery_replay.py out/v10 out/v12/replay
"""

import argparse
import csv
import json
from pathlib import Path

from intent_replay import read, require, sha, write_json

from miyu.creative_review import PAIRS, compare_reviews, plan_key, review_key
from miyu.delivery_scope import DeliveryScope
from miyu.delivery_selection import select_delivery

ARMS = ("B", "D")
COUNTS = (1, 2, 3)
# This rule consumes labels from the archived independent content reviews.
# Its indices refer to the reviewers, NOT text found in the artwork.
TWO_P = {"id": "archived_P", "scope": "each", "terms": ["reviewer_1", "reviewer_2"]}
POLICIES = {"baseline": [], "two_P": [TWO_P]}


def indexed(rows, field):
    result = {}
    for row in rows:
        key = row["task"], row[field]
        require(key not in result, f"duplicate {key}")
        result[key] = row
    return result


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return indexed(csv.DictReader(stream), "code")


def choose(technical, distinct, review, labels):
    choices = {}
    for policy, rules in POLICIES.items():
        rows = []
        for votes in labels:
            hits = [i for i, vote in enumerate(votes) if vote == "P"]
            rows.append({"archived_P": hits} if rules else {})
        choices[policy] = {}
        for count in COUNTS:
            scope = DeliveryScope(ideas=count, rules=rules).model_dump(mode="json")
            result = select_delivery(scope, rows, technical, distinct, review)
            choices[policy][str(count)] = result
            if result["delivery_pass"]:
                require(count == len(result["selected"]), "selection count")
                if count > 1:
                    require(choices[policy][str(count - 1)]["delivery_pass"], "monotonic count")
                require(choices["baseline"][str(count)]["delivery_pass"], "monotonic policy")
    require(choices["baseline"]["3"]["delivery_pass"] == review["verified_three"], "old triple")
    return choices


def group(root, archive, key, posts, content, prior):
    task, arm = key
    folder = root / "checked" / task / arm
    receipt = read(folder / "receipt.json")
    require((receipt["task"], receipt["arm"]) == key and receipt["count"] == 3, key)
    original = root / receipt["input_dir"]
    prompt = original / "prompt.txt"
    plans = original / "plans.json"
    log = [json.loads(line) for line in (original / "calls.jsonl").read_text().splitlines()]
    require([r["sha256"] for r in log if r["action"] == "plan"] == [sha(plans)], "plan")
    require(sha(prompt) == receipt["prompt_hash"], "prompt")
    report = read(folder / "directions.json")
    rows, pairs = report["directions"], report["comparisons"]
    require([tuple(p["pair"]) for p in pairs] == list(PAIRS), "comparison order")
    require([r["slot"] for r in rows] == [1, 2, 3], "slot order")
    technical, labels, hashes = [], [], []
    for i, row in enumerate(rows, 1):
        code = f"{arm}{i}"
        post, c = posts[task, code], content[task, code]
        image = folder / str(i) / "index.png"
        require(image == folder / row["file"], "original image path")
        digest = sha(image)
        blind = root / "blind" / task / f"{c['blind_id']}.png"
        require(blind.resolve() == (archive / "business" / c["image"]).resolve(), "blind path")
        require(digest == sha(blind) == post["sha256"] == c["sha256"], f"PNG {task}/{code}")
        require(receipt["prompt_hash"] == c["prompt_hash"], "review prompt")
        require(str(row["passed"]) == post["original"], "initial technical record")
        require(str(int(row["passed"])) == c["initial_check"], "content initial record")
        require(post["cleared"] in ("True", "False"), "technical postcheck")
        ok = row["passed"] and post["cleared"] == "True"
        votes = [c["reviewer_1"], c["reviewer_2"]]
        require(set(votes) <= {"P", "M", "U"}, "content votes")
        require(c["agreement"] == (votes[0] if votes[0] == votes[1] else "?"), "content consensus")
        require(c["post_check"] == str(int(ok)), "technical agreement")
        require(c["post_and_two_P"] == str(int(ok and votes == ["P", "P"])), "joint gate")
        require(c["old_three"] == str(int(prior["verified_three"])), "archived triple")
        hashes.append(digest)
        labels.append(votes)
        technical.append(ok)
    require(hashes == prior["png_sha256"], "replay images")
    distinct = [p["distinct"] for p in pairs]
    plan = plan_key(read(plans), prompt.read_text())
    keys = {"plan": plan, "render": review_key("render", hashes, plan)}
    votes = read(archive / "replay" / f"{task}-{arm}-reviews.json")
    review = compare_reviews(keys, technical, distinct, votes)
    require(all(prior[k] == v for k, v in review.items()), f"paired reviews {key}")
    return {
        "task": task,
        "arm": arm,
        "receipt_model": receipt["model"],
        "input_dir": receipt["input_dir"],
        "prompt_sha256": receipt["prompt_hash"],
        "png_sha256": hashes,
        "technical": technical,
        "distinct": distinct,
        "review": review,
        "content_votes": labels,
        "choices": choose(technical, distinct, review, labels),
    }


def summary(groups):
    lines = [
        "# 六题封存稿的交付数量敏感性",
        "",
        "只重放 0.10 两组各 18 张原图及 0.11 存档评阅。没有新生成、客户验收或新增审美打分。",
        "每次从同题同臂三张中选够指定数量。各列复用原稿，不能合计为独立项目。",
        "基础条件沿用逐张技术复核，选多稿还须通过所选各对的几何检查、两阶段双评及成图一致判异。",
        "附加条件要求每张入选稿的两位内容评阅者均标 P。M、U 和分歧均不计 P。这是外部标签敏感性分析，不能推断引擎能自行识别画面语义。",
        "",
        "|历史组|基础 1 稿|2 稿|3 稿|附加双 P 1 稿|2 稿|3 稿|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in ARMS:
        subset = [g for g in groups if g["arm"] == arm]
        totals = [
            sum(g["choices"][p][str(n)]["delivery_pass"] for g in subset)
            for p in POLICIES
            for n in COUNTS
        ]
        name = "Kimi Code" if arm == "B" else "Codex 宿主"
        lines.append(f"|{arm} · {name}|" + "|".join(f"{x}/{len(subset)}" for x in totals) + "|")
    lines += [
        "",
        "以下数字为入选稿号，按原始顺序稳定择一。待核表示证据不足，返工仅为规则诊断。",
        "",
        "|题目|组|基础 1 稿|2 稿|3 稿|附加双 P 1 稿|2 稿|3 稿|",
        "|---|---|---|---|---|---|---|---|",
    ]
    for g in groups:
        cells = []
        for policy in g["choices"].values():
            for result in policy.values():
                if result["delivery_pass"]:
                    cells.append("、".join(map(str, result["selected"])))
                else:
                    cells.append("返工" if result["state"] == "revise" else "待核")
        lines.append(f"|{g['task']}|{g['arm']}|" + "|".join(cells) + "|")
    lines += [
        "",
        "选送一稿仍从历史三候选中挑选，不能与只生成一稿的直接生成组比较。",
        "评阅者属于同一模型系列。归档模型名仅按回执记录，无法从回执确认服务端实际档位。",
        "逐图摘要、原始内容标签、评阅摘要、入选组合和未通过原因见[本次重放明细](replay.json)。",
    ]
    return "\n".join(lines) + "\n"


def replay(root, archive, out):
    tasks = [t["id"] for t in read(root / "tasks.json")]
    require(len(set(tasks)) == len(tasks) == 6, "six tasks")
    posts = table(root / "postchecks.csv")
    content = table(archive / "business/delivery-review.csv")
    prior = indexed(read(archive / "replay/replay.json"), "arm")
    groups = []
    for task in tasks:
        current = [
            group(root, archive, (task, arm), posts, content, prior[task, arm]) for arm in ARMS
        ]
        require(len({g["prompt_sha256"] for g in current}) == 1, f"paired prompts {task}")
        groups.extend(current)
    out.mkdir(parents=True, mode=0o700)
    write_json(out / "replay.json", groups)
    (out / "summary.md").write_text(summary(groups), encoding="utf-8")
    print(summary(groups))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="v10 archive")
    parser.add_argument("output", type=Path, help="new directory")
    parser.add_argument("--archive", type=Path, help="v11 reviews, defaults to sibling v11")
    args = parser.parse_args()
    replay(args.source, args.archive or args.source.parent / "v11", args.output)
