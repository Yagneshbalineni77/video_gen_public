"""History.

No science visuals. Its own visual is the TIMELINE (utils/history_anim) — the one thing that
carries most history videos, and exactly what an image model cannot do: asked for "a timeline of
the freedom struggle" Veo returns a decorative ribbon with garbled dates and invented events. The
dates are the whole point, and {{timeline}} takes them from the script, so they are as correct as
the script is.

Still missing: historical maps (empire extents, trade routes) — those need a licensed basemap,
the same blocker geography has for locational maps.
"""
from ._base import Subject

SUBJECT = Subject(
    key="history",
    style="upsc_infographic",
    science_visuals=False,
    own_markers=("timeline",),
    aliases=(),
    topic_keywords=(
        "history", "war", "empire", "revolution", "civilization", "civilisation", "dynasty",
        "treaty", "freedom struggle", "mughal", "colonial",
    ),
    # "war" is NOT decisive: "the atomic tug-of-war" is chemistry.
    decisive_keywords=("dynasty", "freedom struggle", "mughal", "colonial rule"),
)
