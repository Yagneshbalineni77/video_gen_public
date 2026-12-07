"""UPSC Ethics / GS4 — mature editorial illustration, for ADULT aspirants.

NO science visuals. This is the subject the molecule bug kept landing on: an LLM asked politely
in a prompt to avoid molecules on ethics scenes does it anyway, which is why the gate is code.
"""
from ._base import Subject

SUBJECT = Subject(
    key="ethics",
    style="editorial_illustrated",
    science_visuals=False,
    aliases=("values", "ethics and values", "ethics and integrity", "moral science", "moral",
             "gs4", "general studies 4", "upsc"),
    topic_keywords=(
        "ethics", "ethical", "integrity", "honesty", "morality", "moral values", "virtue",
        "dilemma", "empathy", "compassion", "conscience", "accountability", "probity",
        "governance", "public service", "civil servant", "aptitude", "emotional intelligence",
        "corruption", "duty", "justice", "citizen", "moral", "attitude", "kohlberg",
        "persuasion", "human values", "value system", "public administration", "philosophy",
        "philosopher", "thinker",
    ),
    # These settle it outright: a real science script has no reason to say them.
    decisive_keywords=(
        "ethics", "ethical", "morality", "moral", "virtue", "conscience", "probity", "integrity",
        "empathy", "compassion", "dilemma", "kohlberg", "attitude", "emotional intelligence",
        "civil servant", "public administration", "governance", "philosophy", "philosopher",
        "aptitude", "corruption", "human values", "value system", "upsc", "gs4",
    ),
)
