"""Mathematics — shares the physics look (3Blue1Brown-style intuition)."""
from ._base import Subject

SUBJECT = Subject(
    key="mathematics",
    style="physics_intuition",
    science_visuals=True,
    aliases=("maths", "math"),
    topic_keywords=(
        "vector", "calculus", "derivative", "integral", "algebra", "equation", "geometry",
        "theorem", "trigonometry", "graph", "function", "probability", "matrix", "pythagoras",
    ),
    decisive_keywords=("pythagoras", "trigonometry",),
)
