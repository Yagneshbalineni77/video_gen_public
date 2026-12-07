"""Polity / political science / civics. No science visuals."""
from ._base import Subject

SUBJECT = Subject(
    key="polity",
    style="upsc_infographic",
    science_visuals=False,
    own_markers=("timeline",),
    aliases=("political science", "civics"),
    topic_keywords=("constitution", "article", "parliament", "election", "democracy"),
    decisive_keywords=("constitution", "parliament", "fundamental rights"),
)
