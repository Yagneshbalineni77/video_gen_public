"""Biology — human body / physiology cinematic look."""
from ._base import Subject

SUBJECT = Subject(
    key="biology",
    style="biology_cinematic",
    science_visuals=True,
    aliases=("life science",),
    topic_keywords=(
        "organ", "heart", "brain", "lung", "kidney", "liver", "blood", "nerve", "neuron", "muscle",
        "digestive", "circulatory", "respiratory", "nervous system", "anatomy", "physiology",
        "hormone", "tissue", "skeleton", "human body", "disease", "cancer", "reproduction",
        "nephron", "alveoli",
    ),
    decisive_keywords=("nephron", "photosynthesis", "physiology"),
)
