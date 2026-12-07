"""What a subject IS, in one place.

Until now a subject was smeared across seven files: SUBJECT_BASE_STYLE picked its look,
STYLE_TOPIC_RULES held its keywords, NON_STEM_STYLES and three more tuples decided whether it
could show science visuals, domain_classify listed it again, the visual director's prompt named
its markers, and phase3 gated it. Nothing owned "geography". That is why sealing the ethics gate
silently took away geography's text cards — the two facts lived in different files and neither
knew about the other.

One module per subject now declares all of it, and the rest of the system derives from these.
To perfect a subject, open its module.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Subject:
    """Everything the pipeline needs to know about one subject.

    key      : canonical name. Must match what domain_classify may return and what --subject takes.
    style     : VISUAL_STYLE_PRESETS key — the look, before topic keywords may refine it.
    science_visuals: may this subject render EXACT science objects (molecule, periodic table,
                function graph, circuit)? False for humanities, where such a visual is always
                wrong. Text cards (mgtitle/mgdef/mgcompare/mgbullets/mgstat) are NOT science and
                stay available to every subject — they are typography set from the script's own
                words, and they are what keeps a humanities video off pure Veo invention.
    own_markers : deterministic visuals that belong to THIS subject even though it renders no
                science objects. Geography's monsoon and Earth-interior animations are the case
                that forced this: they are not science visuals, but they are not generic text
                cards either, and the science gate would strip them and send geography back to
                pure Veo invention.
    aliases   : other names the API/CLI may send for this subject.
    topic_keywords : words that suggest this subject's TOPICS. Used to refine the style.
    decisive_keywords : words that settle what a video teaches on their own. Only put a word here
                if a video from ANOTHER subject would never use it — science borrows humanities
                words as metaphor ("the atomic tug-of-war" is not history), and a shared word
                here would misclassify real videos.
    """

    key: str
    style: str
    science_visuals: bool
    own_markers: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    topic_keywords: tuple[str, ...] = ()
    decisive_keywords: tuple[str, ...] = field(default=())

    def names(self) -> tuple[str, ...]:
        """Every name this subject answers to."""
        return (self.key,) + tuple(self.aliases)
