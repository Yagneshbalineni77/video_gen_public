"""Hindi — literature look. No science visuals."""
from ._base import Subject

SUBJECT = Subject(
    key="hindi",
    style="ghibli_anime",
    science_visuals=False,
    aliases=(),
    topic_keywords=("kavita", "kahani", "hindi sahitya"),
    decisive_keywords=("hindi sahitya",),
)
