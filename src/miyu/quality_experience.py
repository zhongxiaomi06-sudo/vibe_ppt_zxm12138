"""Private render history and explicit, content-free cross-case evidence.

A generalization is an offline review candidate. A local opinion can never
install a rule or change the behavior of another project implicitly.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from .quality_eval import HARD, RULES

# Symptom, safe response, principle, limit. No brand or client vocabulary.
REMEDIES = {
    "contrast": (
        "文字与局部底色过近",
        "按字形背后的颜色复核，优先尝试局部校色",
        "文字在实际背景上可辨认",
        "渐变、阴影和透明文字要求人工复核",
    ),
    "overflow": (
        "文字占用超过内容框",
        "扩大文字框并保留显式换行，再检查重叠",
        "先保内容再调整字级",
        "字体替换会改变行数",
    ),
    "outside": ("内容超出画布", "在安全边界内平移或重排", "保留完整信息", "出血图像和锁区有例外"),
    "collision": (
        "内容墨迹互相侵入",
        "先找最近空位，再尝试分区",
        "阅读单元间保留净空",
        "故意叠印需复核",
    ),
    "missing": (
        "未观测到预期内容",
        "保留原件，检查可见性与输入",
        "不能以删除信息消除冲突",
        "无法从空白恢复缺失素材",
    ),
    "occlusion": (
        "图层局部遮字",
        "移动非锁定遮挡物或文字",
        "按可见像素判断遮挡",
        "透明形状、轮廓和装饰线需复核",
    ),
}
ACTIONS = {
    "hierarchy": "提高主张与解释的字级差",
    "alignment": "微调到最近的共享轴线",
    "small": "扩大字号并重新度量",
    "crowding": "移开过近的内容框",
    "edge": "把文字移入安全区",
    "fineprint": "比较候选中的小字负担，缺乏可行替代时交还作者简化图解",
}
for key, (_, why, limit) in RULES.items():
    REMEDIES[key] = (
        f"测量偏离建议范围，{why}",
        ACTIONS.get(key, "比较其他分区的实际渲染"),
        why,
        limit,
    )


def _chosen(report):
    return next(t for t in report["candidates"] if t["name"] == report["selected"])


def experience(report):
    first = report["candidates"][0]
    last = _chosen(report)
    active = {i["kind"] for i in first["issues"]}
    remaining = {i["kind"] for i in last["issues"]}
    observations = []
    for key in sorted(active | remaining):
        if key not in REMEDIES:
            continue
        cause, solution, principle, limits = REMEDIES[key]
        observations.append(
            {
                "id": key,
                "cause": cause,
                "method": solution,
                "principle": principle,
                "limits": limits,
                "automatable": key != "missing",
                "present_before": key in active,
                "resolved": key in active and key not in remaining,
                "introduced": key not in active,
            }
        )
    return {
        "schema": "miyu.observation/1",
        "scope": "private",
        "before": {"file": "authored.png", "sha256": first["sha256"]},
        "after": {"file": "index.png", "sha256": last["sha256"]},
        "action": last["name"],
        "actual_changes": last["moves"],
        "observations": observations,
        "outcome": report["status"],
        "feedback": None,
        "history": "feedback.jsonl",
        "transfer": "untested",
    }


def record_feedback(root: Path, verdict: str, note: str = ""):
    """Append only actual feedback. Never forward private notes to an engine or model."""
    root = Path(root)
    if (
        verdict not in ("accepted", "rejected", "neutral")
        or not isinstance(note, str)
        or len(note) > 4096
    ):
        raise ValueError("客户反馈格式无效")
    if not (root / "experience.json").is_file() or (root / "feedback.jsonl").is_symlink():
        raise ValueError("需要本地复核目录")
    data = {"at": datetime.now(UTC).isoformat(), "verdict": verdict, "note": note}
    with (root / "feedback.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(data, ensure_ascii=False) + "\n")


def generalize(roots):
    """Aggregate verified before/after evidence without exporting any customer field.

    Distinct original renders are necessary, not sufficient, for independent
    cases. The host must supply distinct tasks and review confounds before release.
    """
    groups = defaultdict(dict)
    for root in map(Path, roots):
        report = json.loads((root / "report.json").read_bytes())
        card = experience(report)
        for part in ("before", "after"):
            image = card[part]
            if sha256((root / image["file"]).read_bytes()).hexdigest() != image["sha256"]:
                raise ValueError("原稿或选图与证据不符")
        log = root / "feedback.jsonl"
        feedback = (
            [json.loads(row)["verdict"] for row in log.read_bytes().splitlines()]
            if log.exists()
            else []
        )
        if report["reason"] == "observe":
            continue
        for obs in card["observations"]:
            success = (
                obs["resolved"]
                and report["status"] == "verified"
                and all(_chosen(report)["hard"][k] == 0 for k in HARD)
                and card["before"]["sha256"] != card["after"]["sha256"]
                and "rejected" not in feedback
            )
            values = groups[obs["id"]]
            digest = card["before"]["sha256"]
            values[digest] = values.get(digest, True) and success
    result = {}
    for key, trials in sorted(groups.items()):
        state = (
            "review" if not all(trials.values()) else "single" if len(trials) < 2 else "candidate"
        )
        _, method, principle, limits = REMEDIES[key]
        result[key] = {
            "state": state,
            "distinct_inputs": len(trials),
            "resolved": sum(trials.values()),
            "principle": principle,
            "method": method,
            "limits": limits,
        }
    return result
