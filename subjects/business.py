"""Business studies / accountancy — bold minimal. No science visuals."""
from ._base import Subject

SUBJECT = Subject(
    key="business studies",
    style="bold_minimal",
    science_visuals=False,
    aliases=("accountancy", "business"),
    topic_keywords=("business", "finance", "marketing", "management", "entrepreneur", "startup",
                    "supply and demand", "profit", "investment"),
    decisive_keywords=("entrepreneur", "balance sheet", "marketing mix"),
)
