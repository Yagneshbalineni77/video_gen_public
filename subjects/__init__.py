"""The subject registry — one module per subject, and everything else derives from it.

    from subjects import get, science_visuals_allowed, all_subjects

    get("geo").style            -> "upsc_infographic"
    science_visuals_allowed("geography") -> False

Adding a subject means adding ONE module here. settings, the domain classifier and the visual
gate all read from this, so a new subject cannot be half-registered — the failure mode that let
"geography" have a style but no gate entry, and molecules onto the Western Ghats.

This package holds DATA ONLY and imports nothing from config/pipeline, so it can be imported
from anywhere without a cycle.
"""
from __future__ import annotations

from ._base import Subject
from . import (biology, business, chemistry, computer_science, economics, english, ethics,
               geography, hindi, history, mathematics, physics, polity, sociology)

_MODULES = (physics, mathematics, chemistry, biology, computer_science,
            geography, history, polity, economics, ethics, english, hindi, business, sociology)

ALL: tuple[Subject, ...] = tuple(m.SUBJECT for m in _MODULES)

# every name (key or alias) → its Subject
_BY_NAME: dict[str, Subject] = {}
for _s in ALL:
    for _n in _s.names():
        _BY_NAME[_n.lower()] = _s


def get(name: str = "") -> Subject | None:
    """The Subject for a key or alias, or None if unknown/empty."""
    return _BY_NAME.get((name or "").strip().lower())


def all_subjects() -> tuple[Subject, ...]:
    return ALL


def keys() -> tuple[str, ...]:
    """Canonical keys — what the domain classifier is allowed to answer."""
    return tuple(dict.fromkeys(s.key for s in ALL))


def names() -> tuple[str, ...]:
    """Every accepted name, keys and aliases."""
    return tuple(_BY_NAME)


def science_visuals_allowed(name: str = "") -> bool | None:
    """Whether this subject may render exact science objects. None = subject unknown, so the
    caller must decide from other evidence rather than assume either way."""
    s = get(name)
    return None if s is None else s.science_visuals


def base_style(name: str = "") -> str | None:
    s = get(name)
    return None if s is None else s.style


def decisive_keywords(science: bool | None = None) -> tuple[str, ...]:
    """Words that settle what a video teaches. science=False → humanities only."""
    out: list[str] = []
    for s in ALL:
        if science is None or s.science_visuals is science:
            out.extend(s.decisive_keywords)
    return tuple(dict.fromkeys(out))


def topic_keywords(science: bool | None = None) -> tuple[str, ...]:
    out: list[str] = []
    for s in ALL:
        if science is None or s.science_visuals is science:
            out.extend(s.topic_keywords)
    return tuple(dict.fromkeys(out))
