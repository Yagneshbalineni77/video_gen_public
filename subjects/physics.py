"""Physics — and maths, which shares its look and its visual vocabulary."""
from ._base import Subject

SUBJECT = Subject(
    key="physics",
    style="physics_intuition",
    science_visuals=True,
    aliases=("physical science",),
    topic_keywords=(
        "force", "motion", "velocity", "acceleration", "gravity", "newton", "momentum", "friction",
        "electric", "magnet", "circuit", "current", "voltage", "wave", "optics", "lens", "quantum",
        "relativity",
    ),
    decisive_keywords=("newton's law", "free body diagram", "projectile motion"),
)
