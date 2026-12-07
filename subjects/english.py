"""English literature — story/poetry. Ghibli look. No science visuals."""
from ._base import Subject

SUBJECT = Subject(
    key="english",
    style="ghibli_anime",
    science_visuals=False,
    aliases=("english literature", "literature"),
    topic_keywords=("story", "poem", "poetry", "literature", "novel", "fable", "mythology",
                    "legend", "narrative", "prose", "folk tale", "moral of the story",
                    "panchatantra"),
    decisive_keywords=("poem", "poetry", "novel", "panchatantra", "folk tale"),
)
