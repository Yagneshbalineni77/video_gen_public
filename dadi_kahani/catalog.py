"""What the story writer may use: the cast and the sets that exist in the vector kit (read from the JS, so a new
character or set in the kit is available to the writer at once)."""
from __future__ import annotations

import re
from pathlib import Path

KIT = Path(__file__).resolve().parent / "kit"


def _keys(block: str, src: str) -> list[str]:
    m = re.search(rf"const {block} = \{{(.*?)\n\}};", src, re.S)
    return re.findall(r"^\s{2}(\w+):\s*\{", m.group(1), re.M) if m else []


def cast() -> dict[str, str]:
    src = (KIT / "chars.js").read_text(encoding="utf-8")
    out = {k: "animal" for k in _keys("MAMMALS", src)}
    out.update({k: "bird" for k in _keys("BIRDS", src)})
    out.update({"crocodile": "water animal (only in river/pond water)", "tortoise": "animal", "frog": "animal"})
    out.update({k: "person" for k in _keys("PEOPLE", src)})
    return out


def sets() -> dict[str, str]:
    src = (KIT / "bgs.js").read_text(encoding="utf-8")
    m = re.search(r"K\.BGS = \{(.*?)\n\};", src, re.S)
    return dict(re.findall(r'^\s{2}(\w+):\s*"([^"]+)"', m.group(1), re.M))


WATER_SETS = {"river", "pond"}
PERCH_SETS = {"river", "forest", "village", "pond"}
PERCHERS = {"monkey", "squirrel", "crow", "sparrow", "parrot", "owl", "eagle", "cat", "peacock"}
SWIMMERS = {"crocodile"}
ACTIONS = {
    "enter": "walk in from off-screen: from left|right, to x",
    "exit": "walk off-screen: to left|right",
    "walk": "walk to x (optional on: ground|perch|water)",
    "run": "run to x",
    "swim": "swim to x (water animals only)",
    "fly": "birds: fly to x (optional on: perch|ground)",
    "fly_in": "birds: fly in from left|right to x",
    "leap": "big jump to x, optional on: perch|ground|water (e.g. monkey leaps onto the tree)",
    "jump": "jump on the spot", "hop": "small happy hops",
    "turn": "turn round (face: 1 right, -1 left)",
    "mood": "set face mood: happy|sad|angry|scared|surprised|sly|sleepy|neutral",
    "look": "look at another cast id (at)",
    "nod": "nod", "bow": "bow", "shake": "tremble with fear", "laugh": "laugh", "cry": "cry with tears",
    "sleep": "fall asleep (zzz)", "wake": "wake up", "fall": "fall over",
    "peek": "lean over and look down (into water, a well, a hole)",
    "dive": "leap into the water with a splash and vanish (river/pond only; to = x of the water spot)", "sit": "crouch", "stand": "stand up",
    "hide": "fade away / hide", "appear": "fade in", "grow": "grow bigger", "shrink": "shrink",
    "dance": "dance with joy", "think": "thought bubble ?", "wow": "surprised ! bubble",
    "emote": "emote: idea|heart|angry|question|music|sparkle",
    "hold": "hold a prop: fruit|mango|roti|pot|stone|coins|crown|fish|flower|stick|cheese|bag",
    "drop": "drop the prop",
    "ride": "sit on another actor's back (on_who) — e.g. monkey rides the crocodile", "dismount": "get off",
}
COURTYARD_ACTIONS = {"chintu": {"nod", "wow", "sleep"}, "dadi": {"look"}}
PROPS = {"fruit", "mango", "roti", "pot", "stone", "coins", "crown", "fish", "flower", "stick", "cheese", "bag"}
EMOTES = {"idea", "heart", "angry", "question", "music", "sparkle"}
MOODS = {"happy", "sad", "angry", "scared", "surprised", "sly", "sleepy", "neutral"}
