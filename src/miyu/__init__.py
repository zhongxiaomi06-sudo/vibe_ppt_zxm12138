"""Miyu Design · offline interfaces, spaces, print and presentations."""

from .adaptations import adapt_artwork
from .agent import AgentError, generate, revise
from .bridge import Page, create_deck
from .briefs import compile_brief
from .compose import compose
from .composition import explain
from .creative_review import compare_reviews, review_key, review_plan, review_proof
from .delivery_scope import ContentRule, DeliveryScope, resolve_scope
from .design_runtime import export_runtime
from .directions import assess_directions
from .engine import build, contract
from .inspect_ui import inspect_ui
from .jobs import prepare, resume
from .models import Chart, Deck, Detail, Item, Slide, Source
from .nameplates import nameplates
from .narrative import Narrative, inspect_source, recompose
from .precompose import Concept, artwork_slot, plan_compositions
from .preview import PreviewError, preview
from .project import Project, ProjectConflictError, edit, move, remove, retheme
from .quality_experience import generalize, record_feedback
from .quality_input import normalize_design
from .quality_surface import optimize_surface
from .render import export_pptx, preflight
from .restyle import restyle
from .sources import SourceError, read_sources
from .studio import design
from .typography import LayoutError
from .visual_selection import refine

__all__ = [
    "AgentError",
    "Chart",
    "Concept",
    "ContentRule",
    "Deck",
    "DeliveryScope",
    "Detail",
    "Item",
    "LayoutError",
    "Narrative",
    "Page",
    "PreviewError",
    "Project",
    "ProjectConflictError",
    "Slide",
    "Source",
    "SourceError",
    "adapt_artwork",
    "artwork_slot",
    "assess_directions",
    "build",
    "compare_reviews",
    "compile_brief",
    "compose",
    "contract",
    "create_deck",
    "design",
    "edit",
    "explain",
    "export_pptx",
    "export_runtime",
    "generalize",
    "generate",
    "inspect_source",
    "inspect_ui",
    "move",
    "nameplates",
    "normalize_design",
    "optimize_surface",
    "plan_compositions",
    "preflight",
    "prepare",
    "preview",
    "read_sources",
    "recompose",
    "record_feedback",
    "refine",
    "remove",
    "resolve_scope",
    "restyle",
    "resume",
    "retheme",
    "review_key",
    "review_plan",
    "review_proof",
    "revise",
]
