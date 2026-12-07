"""Sociology and psychology. No science visuals."""
from ._base import Subject

SUBJECT = Subject(
    key="sociology",
    style="upsc_infographic",
    science_visuals=False,
    own_markers=("timeline",),
    aliases=("psychology",),
    topic_keywords=("society", "social", "caste", "gender", "community"),
    decisive_keywords=(),
)
