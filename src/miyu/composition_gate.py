"""Reject likely incomplete copy and spatial conflicts before freezing a new draft."""

import re
import unicodedata

from lxml import html


class GateError(ValueError):
    """An author-correctable rejection with a separate, non-sensitive wire message."""

    def __init__(self, diagnostic: str, *, public: str):
        super().__init__(diagnostic)
        self.public = public


def required_copy(brief: str):
    """High precision only. Explicit quoted names and listed Latin-script titles in Chinese briefs."""
    fields = []
    for group in re.finditer(
        r"(?:总题|题目|标题|主题|名称|类别|标注|分别)(?:分别)?(?:为|用|是|写)?[：:\s]*(「[^」\n]{1,180}」|“[^”\n]{1,180}”|[A-Za-z0-9][A-Za-z0-9 /&–—'-]{1,180}(?:\s*[和与、]\s*[A-Za-z0-9][A-Za-z0-9 /&–—'-]{1,180})*)",
        brief,
    ):
        s = group[1].strip()
        if s.startswith(("「", "“")):
            fields.append(s[1:-1])
        else:
            fields.extend(x.strip() for x in re.split("[和与、]", s))
    return list(dict.fromkeys(x for x in fields if x))


def missing_copy(required, source):
    """Look only for text elements. SVG descriptions, CSS and comments cannot satisfy a requirement."""
    if not required:
        return []

    def clean(s):
        return "".join(unicodedata.normalize("NFKC", s).casefold().split())

    root = html.fromstring(source)
    tags = root.xpath("//main/div | //main/figure//*[local-name()='text']")
    visible = []
    for tag in tags:
        if any(
            p.tag in ("mask", "defs", "pattern", "symbol", "clippath")
            or p.get("display") == "none"
            or p.get("opacity") == "0"
            or p.get("visibility") == "hidden"
            for p in [tag, *tag.iterancestors()]
        ):
            continue
        visible.append(clean("".join(tag.itertext())))
    # Titles may be broken across multiple SVG text siblings, especially covers.
    corpus = "".join(visible)
    return [r for r in required if clean(r) not in corpus]


_UNFINISHED = re.compile(
    r"[,，、;；:：]$|\b(?:to|for|into|and|or|the|a|an|by|from|of|with|between|including|than|such as)$"
    r"|(?:以及|并且|例如|通过以下|包括|分别是|从而|为了)$",
    re.IGNORECASE,
)
# A tail of conjunction + bare verb near a field limit warrants review.
_BARE = re.compile(r"\b(?:and|but|then|or)\s+[a-z]{2,15}$", re.IGNORECASE)
_END = re.compile(r"""[.!?。！？…]['"”’）)]*$""")


def copy_flags(concept: dict):
    from .precompose import Concept

    problems = []
    for key in ("lead", "note"):
        text = concept.get(key, "").strip()
        if not text or _END.search(text):
            continue
        limit = next(
            m.max_length for m in Concept.model_fields[key].metadata if hasattr(m, "max_length")
        )
        if len(text) >= 18 and _UNFINISHED.search(text):
            problems.append(["incomplete_copy", key])
        elif len(text) >= 0.94 * limit and _BARE.search(text) and re.search(r"[a-z]", text):
            problems.append(["review_copy_tail", key])
        elif len(text) == limit and re.search(r"[a-z]$", text):
            # A model may submit a mid-word cut to obey the tool schema.
            # A full text box then passes geometry checks. Flag capacity, not
            # spelling: the author can shorten the copy before any art is drawn.
            problems.append(["review_copy_at_limit", key])
    return problems


def check_concepts(concepts):
    from .precompose import Concept

    for slot, item in enumerate(concepts, 1):
        problems = copy_flags(Concept.model_validate(item).model_dump())
        if problems:
            raise GateError(
                f"slot {slot}: {problems}. Check the final word and shorten any full field. "
                "No slot was locked.",
                public=f"slot {slot}: {problems}. No slot was locked.",
            )


def check_picture(source, size):
    from .directions import artwork_audits

    (audit,) = artwork_audits([source], size, label_bounds=True)
    if audit["problems"]:
        codes = [
            [code, *(i for i in fields if type(i) is int)]
            for code, *fields in audit["problems"][:8]
            if re.fullmatch(r"[a-z_]+", code)
        ]
        bounds = audit.get("bounds", {})
        raise GateError(
            f"SVG lettering: {audit['problems'][:8]}. This slot is not locked.",
            public=f"SVG lettering: {codes}. Zero-based labels, viewBox xywh {bounds}. This slot is not locked.",
        )
