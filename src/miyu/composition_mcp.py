"""Write-once prepress tool. Each host allocates one private directory per request."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from functools import wraps
from pathlib import Path
from threading import Lock

from mcp.server import MCPServer

from miyu.composition_svg import art_signature
from miyu.precompose import Concept, artwork_slot, plan_compositions, render_composition


def _sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def _pack(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True)


def check_approval(folder, events, plans):
    """Bind the host's decision to the plan. Never expose approval as an author tool."""
    from miyu.composition_gate import GateError
    from miyu.creative_review import plan_key

    submitted = [e for e in events if e["action"] != "ready"]
    if not submitted or not submitted[0].get("hold_for_review"):
        return submitted
    if len(submitted) < 2 or submitted[1]["action"] != "approve":
        raise GateError("waiting for host plan review", public="pending host plan review")
    receipt = Path(folder) / "plan-approval.json"
    if not receipt.is_file() or _sha(receipt.read_text()) != submitted[1]["sha256"]:
        raise ValueError("plan approval mismatch")
    approval = json.loads(receipt.read_bytes())
    if approval.get("key") != plan_key(plans, "") or approval.get("state") != "ready":
        raise ValueError("wrong plan approval")
    return [submitted[0], *submitted[2:]]


class Session:
    def __init__(
        self,
        folder: Path,
        size: tuple[int, int],
        *,
        brief="",
        required=(),
        layout_revision=4,
        material="flat",
        scope=None,
        hold_for_review=False,
    ):
        self.hold_for_review = hold_for_review
        self.scope = scope
        self.brief = brief
        self.layout_revision = layout_revision
        self.material = material
        self.required = required
        self.folder = Path(folder)
        self.size = size
        self.lock = Lock()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.folder / "site").mkdir(exist_ok=True)
        self.plans = self.folder / "plans.json"
        self.page = self.folder / "site/index.html"

    def _save(self, file, content):
        with file.open("x", encoding="utf-8") as f:
            f.write(content)
        file.chmod(0o400)

    def log(self, action, **metadata):
        with (self.folder / "calls.jsonl").open("a") as f:
            print(
                _pack(dict(action=action, at=dt.datetime.now(dt.UTC).isoformat(), **metadata)),
                file=f,
            )

    def _rejection(self, stage, reason, slot=None):
        # Keep content and personal data out of the diagnostic stream. The seal
        # covers successful writes only, including after a recoverable error.
        with (self.folder / "rejections.jsonl").open("a") as stream:
            print(
                _pack(
                    {
                        "stage": stage,
                        "reason": reason,
                        "slot": slot,
                        "at": dt.datetime.now(dt.UTC).isoformat(),
                    }
                ),
                file=stream,
            )

    def _events(self):
        return [json.loads(s) for s in (self.folder / "calls.jsonl").read_text().splitlines()]

    def review_plan(self, key, reviews, *, locked=()):
        from miyu.creative_review import plan_key, review_plan

        with self.lock:
            plans = self._read_plans()
            if key != plan_key(plans, self.brief):
                raise ValueError("wrong plan key")
            events = [e for e in self._events() if e["action"] != "ready"]
            if not events[0].get("hold_for_review") or len(events) != 1:
                raise ValueError("not held for review or already approved")
            result = review_plan(plans, reviews, locked=locked)
            if result["state"] == "ready":
                packed = _pack(result)
                self._save(self.folder / "plan-approval.json", packed)
                self.log("approve", sha256=_sha(packed))
            return result

    def _read_plans(self):
        raw = self.plans.read_text()
        events = self._events()
        stamp = next((e for e in events if e["action"] == "plan"), {})
        if stamp.get("sha256") != _sha(raw):
            raise ValueError("plan changed")
        if self.hold_for_review and not stamp.get("hold_for_review"):
            raise ValueError("hold must be set before planning")
        plans = json.loads(raw)
        if self.scope is not None or self.brief:
            from miyu.delivery import bind_scope

            if bind_scope(self.scope, self.brief) != plans[0].get("delivery"):
                raise ValueError("scope or brief changed since planning")
        return plans

    def plan(self, concepts: list[Concept]) -> list[dict]:
        """先提交三种互不相同的语义与画面构想，每个含完整正文。引擎实测文字并锁定三种构图。idea 是不印刷的插图构思，title 必填，eyebrow、lead、note 选填，均由引擎排字。paper、ink、accent 为 #RRGGBB，aspect 为期望画框宽高比，bleed 为画框是否贴边。返回的 frame 为插图矩形，direction 为插图方位。"""
        with self.lock:
            if self.plans.exists():
                plans = self._read_plans()
            else:
                try:
                    data = plan_compositions(
                        concepts,
                        size=self.size,
                        brief=self.brief,
                        required=self.required,
                        layout_revision=self.layout_revision,
                        material=self.material,
                        scope=self.scope,
                    )
                except ValueError as exc:
                    cause = "incomplete_copy" if "copy" in str(exc) else "invalid_or_infeasible"
                    self._rejection("plan", "delivery_scope" if "delivery" in str(exc) else cause)
                    raise
                if self.hold_for_review and "delivery" not in data[0]:
                    raise ValueError("hold needs an explicit delivery scope")
                packed = _pack(data)
                self._save(self.plans, packed)
                control = {"hold_for_review": True} if self.hold_for_review else {}
                self.log("plan", sha256=_sha(packed), **control)
                plans = data
            from miyu.creative_review import plan_key
            from miyu.idea_evidence import plan_signals

            key = plan_key(plans, self.brief)
            signals = plan_signals([p["idea"] for p in plans])
            return [
                dict(
                    slot=i,
                    **artwork_slot(p),
                    plan_key=key,
                    review_pairs=[s for s in signals if s["risk"] and i in s["pair"]],
                    fallback=p.get("intent", {}).get("fallback", []),
                )
                for i, p in enumerate(plans, 1)
            ]

    def draw(self, slot: int, svg: str) -> str:
        """在 plan 后依次为 1、2、3 各交付一个独立的原创 SVG 作品。一次传完整 SVG，使用返回的 viewBox 局部坐标，画框外已排好正文。可用路径、分组、渐变、SVG 文字和行内样式。禁图片、脚本、外部引用。成功锁定单图，报错时仅重交未锁定的 slot。"""
        with self.lock:
            if not self.plans.exists() or not 1 <= slot <= 3:
                raise ValueError("call plan first then use slot 1, 2 or 3")
            artfile = self.folder / f"art-{slot}.svg"
            if artfile.exists():
                return "LOCKED"
            plans = self._read_plans()
            check_approval(self.folder, self._events(), plans)
            try:
                source = render_composition(plans[slot - 1], svg)
                sig = art_signature(svg)
            except ValueError:
                self._rejection("draw", "invalid_svg", slot)
                raise
            if any(art_signature(x.read_text()) == sig for x in self.folder.glob("art-*.svg")):
                self._rejection("draw", "duplicate_geometry", slot)
                raise ValueError("duplicate geometry")
            from miyu.composition_gate import GateError, check_picture, missing_copy

            missing = missing_copy(plans[slot - 1].get("required", ()), source)
            if missing:
                self._rejection("draw", "missing_required_copy", slot)
                omitted = [i for i, t in enumerate(plans[slot - 1]["required"]) if t in missing]
                raise GateError(
                    f"missing required copy: {missing}. Slot is not locked.",
                    public=f"slot {slot}: missing required copy at indices {omitted}. Slot is not locked.",
                )
            try:
                check_picture(source, plans[slot - 1]["size"])
            except ValueError as exc:
                reason = next(
                    (
                        k
                        for k in (
                            "repeated_title_only",
                            "overlapping_labels",
                            "label_outside_picture",
                            "unavailable_font",
                        )
                        if k in str(exc)
                    ),
                    "picture_review",
                )
                self._rejection("draw", reason, slot)
                raise
            if "delivery" in plans[0]:
                from miyu.delivery import check_unlocked

                try:
                    check_unlocked(plans, self.folder, slot, source)
                except ValueError:
                    self._rejection("draw", "delivery_scope", slot)
                    raise
            self._save(artfile, svg)
            self._save(self.folder / f"direction-{slot}.html", source)
            self.log("draw", slot=slot, art=_sha(svg), html=_sha(source), signature=sig)
            return f"slot {slot} LOCKED"

    def finish(self) -> str:
        """完成全部三幅作品后，调用一次封存。"""
        with self.lock:
            if self.page.exists():
                return "LOCKED"
            pages = [self.folder / f"direction-{i}.html" for i in range(1, 4)]
            missing = [i for i, x in enumerate(pages, 1) if not x.exists()]
            if missing:
                self._rejection("finish", "missing_slot")
                raise ValueError(f"missing slots {missing}")
            contents = [x.read_text() for x in pages]
            # Preserve compatibility with single-page authoring hosts. The set is
            # sealed together and compared as three pages, never just page one.
            self._save(self.folder / "raw.html", contents[0])
            self._save(self.page, contents[0])
            self.log("finish", sha256=[_sha(x) for x in contents])
            return "3/3 LOCKED"


def _for_wire(method):
    # The SDK masks ordinary exceptions. Only disclose approved diagnostics,
    # preserving tool names, signatures, help and the original acceptance rules.
    from mcp.server.mcpserver.exceptions import ToolError

    from miyu.composition_gate import GateError

    @wraps(method)
    def call(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except GateError as exc:
            raise ToolError(exc.public) from None

    return call


def serve(
    folder,
    size,
    *,
    brief="",
    required=(),
    layout_revision=4,
    material="flat",
    scope=None,
    hold_for_review=False,
):
    session = Session(
        folder,
        size,
        brief=brief,
        required=required,
        layout_revision=layout_revision,
        material=material,
        scope=scope,
        hold_for_review=hold_for_review,
    )
    app = MCPServer("work")
    for method in (session.plan, session.draw, session.finish):
        app.tool()(_for_wire(method))
    session.log("ready", size=size)
    app.run(transport="stdio")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    scope_file = root / "scope.json"
    serve(
        root,
        tuple(json.loads((root / "size.json").read_text())),
        brief=(root / "prompt.txt").read_text() if (root / "prompt.txt").is_file() else "",
        scope=json.loads(scope_file.read_bytes()) if scope_file.is_file() else None,
    )
