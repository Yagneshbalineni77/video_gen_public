"""The spec gate: every beat's visual is checked and normalised BEFORE anything is drawn, so the renderer only
ever sees data it can draw correctly. Deterministic, no model calls.

Numbers are parsed ("2.2 crore", "12,000", "₹3.01 lakh") — a value that is not a number would be drawn as 0.
Anything that cannot be made valid becomes a headline card built from the beat's own text, and every change is
reported (spec_report.json) — never silently dropped. A number card whose value does not appear in the claims it
cites is reported for the record."""
from __future__ import annotations

import math
import re

from .places import PLACES

TYPES = {"chapter", "year", "photo", "fullbleed", "broll", "person", "pair", "quote", "number", "compare", "flow",
         "chart", "map", "endcard"}
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]


def number(x) -> float | None:
    """'₹12,000 Cr' → 12000.0 · '2.2 crore' → 2.2 · '59.6' → 59.6 · 'about 7' → 7.0 · 'seven' → None.
    The unit stays in the card's suffix; only the figure is parsed."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(x) else None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(x or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def _s(x, cap: int) -> str:
    s = re.sub(r"\s+", " ", str(x or "")).strip()
    return s if len(s) <= cap else s[:cap - 1].rsplit(" ", 1)[0] + "…"


def _card(beat: dict, why: str, notes: list) -> dict:
    v = beat.get("visual") or {}
    title = (v.get("title") or v.get("label") or v.get("chip") or v.get("name") or v.get("text") or "").strip()
    notes.append(f"{beat.get('id', '?')}: {why} → headline card")
    return {"type": "chapter", "kicker": _s(v.get("kicker") or v.get("label") or "", 40),
            "title": _s(title or "—", 70), "card": True}


def normalise(beat: dict, notes: list) -> dict:
    """Returns a drawable visual for this beat (and appends what it changed to `notes`)."""
    v = dict(beat.get("visual") or {})
    t = v.get("type")
    bid = beat.get("id", "?")
    if t not in TYPES:
        return _card(beat, f"unknown visual type {t!r}", notes)
    for k, cap in (("title", 70), ("kicker", 40), ("chip", 40), ("label", 50), ("source", 50), ("role", 60),
                   ("name", 50), ("unit", 20)):
        if k in v and v[k] is not None:
            v[k] = _s(v[k], cap)
    if t == "year":
        m = re.search(r"\d{3,4}", str(v.get("year", "")))
        if not m:
            return _card(beat, f"year card without a year ({v.get('year')!r})", notes)
        v["year"] = m.group(0)
    elif t == "number":
        n = number(v.get("value"))
        if n is None:
            return _card(beat, f"number card value {v.get('value')!r} is not a number", notes)
        v["value"] = n
        frac = abs(n - round(n))
        v["decimals"] = int(v.get("decimals") or (0 if frac < 1e-9 else 1 if abs(n * 10 - round(n * 10)) < 1e-9 else 2))
        v["decimals"] = max(0, min(2, v["decimals"]))
        v["prefix"], v["suffix"] = _s(v.get("prefix", ""), 4), _s(v.get("suffix", ""), 12)
    elif t == "compare":
        for side in ("left", "right"):
            it = v.get(side)
            if not isinstance(it, dict) or not str(it.get("value", "")).strip():
                return _card(beat, f"compare card missing its {side} value", notes)
            v[side] = {"value": _s(it["value"], 18), "label": _s(it.get("label", ""), 40),
                       "source": _s(it.get("source", ""), 40)}
    elif t == "chart":
        items = []
        for it in v.get("items") or []:
            n = number(it.get("value")) if isinstance(it, dict) else None
            if n is not None:
                items.append({"label": _s(it.get("label", ""), 14), "value": n})
        if len(items) < 2:
            if len(items) == 1:
                notes.append(f"{bid}: chart with one valid value → number card")
                return {"type": "number", "value": items[0]["value"], "label": _s(v.get("title", ""), 50),
                        "suffix": " " + _s(v.get("unit", ""), 10) if v.get("unit") else "",
                        "source": v.get("source", ""), "decimals": 0 if items[0]["value"] % 1 == 0 else 1}
            return _card(beat, "chart without two numeric values", notes)
        v["items"] = items[:10]
        if v.get("kind") not in ("bar", "line"):
            v["kind"] = "bar"
        hl = v.get("highlight")
        v["highlight"] = hl if isinstance(hl, int) and 0 <= hl < len(v["items"]) else len(v["items"]) - 1
    elif t == "flow":
        steps = [_s(x, 34) for x in (v.get("steps") or []) if str(x or "").strip()][:4]
        if len(steps) < 2:
            return _card(beat, "flow with fewer than two steps", notes)
        v["steps"] = steps
    elif t == "quote":
        if not str(v.get("text", "")).strip():
            return _card(beat, "quote card without text", notes)
        words = str(v["text"]).split()
        if len(words) > 32:
            v["text"] = " ".join(words[:32]) + "…"
            notes.append(f"{bid}: quote trimmed to 32 words")
        v["speaker"] = _s(v.get("speaker", ""), 40)
    elif t == "map":
        keep = [p for p in (v.get("places") or []) if p in PLACES]
        dropped = [p for p in (v.get("places") or []) if p not in PLACES]
        if dropped:
            notes.append(f"{bid}: map places not in the gazetteer dropped: {dropped}")
        v["places"] = keep[:6]
    elif t == "person":
        if not str(v.get("name", "")).strip():
            return _card(beat, "person card without a name", notes)
    elif t == "pair":
        sides = [v.get("left"), v.get("right")]
        if not all(isinstance(x, dict) and str(x.get("name", "")).strip() for x in sides):
            return _card(beat, "pair without two named sides", notes)
    return v


def check_claim_numbers(beats: list[dict], claims: dict[str, dict], notes: list) -> None:
    """Record number cards whose figure cannot be found in the text of the claims they cite."""
    for b in beats:
        v = b.get("visual") or {}
        if v.get("type") != "number":
            continue
        n = v.get("value")
        text = " ".join(claims[c]["text"] for c in b.get("claims") or [] if c in claims)
        forms = {f"{n:g}", f"{n:,.0f}", f"{n:.1f}", f"{n:,.2f}"} if isinstance(n, float) else set()
        if isinstance(n, float) and n.is_integer() and 0 <= n < len(WORDS):
            forms.add(WORDS[int(n)])
        text = text.lower()
        compact = text.replace(",", "")
        if not any(f in text or f.replace(",", "") in compact for f in forms):
            notes.append(f"{b.get('id')}: number {n:g} not found in cited claims {b.get('claims')} (audit)")


def gate(beats: list[dict], claims: dict[str, dict] | None = None) -> list[str]:
    notes: list[str] = []
    for b in beats:
        b["visual"] = normalise(b, notes)
    if claims:
        check_claim_numbers(beats, claims, notes)
    return notes
