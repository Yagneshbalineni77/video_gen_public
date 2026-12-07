"""Topic radar: what is trending, or about to, for the stance's region — found with live Google Search grounding,
then scored. A topic only scores well if it can be told truthfully (enough public evidence) and shown (real
licensed photos exist on Wikimedia Commons)."""
from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

from . import config, llm, media

log = logging.getLogger("chronicle")

SCAN = """Today is {today}. You are the research desk of a Hindi YouTube documentary channel about {region}.
Search the web (news from the last 45 days, plus anything scheduled in the next 60 days) and list the 14 stories
about {region} that are trending now or are likely to trend: politics and governance, government decisions and
schemes, big infrastructure, incidents and disasters and how they were handled, elections and by-elections,
court rulings, anniversaries of major events, culture/faith events (Char Dham yatra, Kumbh, Nanda Devi Raj Jat)
with policy angles. For each: what happened (with dates), who is involved, why it is in the news now, and what
public evidence exists (government releases, court orders, data, major newspapers). Be factual and specific."""

STRUCT = """Turn this research into JSON. Editorial line of the channel: {brief}

RESEARCH NOTES:
{notes}

Return {{"topics":[{{
 "title": "short English working title",
 "summary": "2-3 factual sentences with dates",
 "why_now": "why people will search for this now",
 "angle": "the documentary angle consistent with the editorial line, honest to the facts",
 "people": ["named public figures central to it"],
 "commons_queries": ["2-3 Wikimedia Commons search queries for real photos of the places/people/projects"],
 "trend": 0-10, "stance_fit": 0-10, "evidence": 0-10, "story": 0-10,
 "risk": 0-10,
 "risk_note": "legal/defamation/communal/sub-judice risk in one line"
}}]}}
Scores: trend = search interest now/soon; stance_fit = how naturally the true facts support the editorial line;
evidence = how much verifiable public record exists; story = has a narrative arc (stakes, turn, outcome) for an
8-10 minute documentary; risk = higher is riskier (ongoing criminal case about a private person, communal angle,
unverified allegations). Keep all 14 topics."""


def scan(stance_key: str, out: Path) -> dict:
    dest = out / "topics.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    st = config.STANCES[stance_key]
    today = dt.date.today().isoformat()
    log.info("[radar] scanning live news for %s", st["region"])
    notes = llm.grounded(SCAN.format(today=today, region=st["region"]), what="radar-scan")
    data = llm.ask_json(STRUCT.format(brief=st["brief"], notes=notes["text"]), model=config.PRO, what="radar-struct", expect="topics")
    topics = data.get("topics", [])
    for t in topics:
        hits = sum(media.commons_count(q) for q in t.get("commons_queries", [])[:3])
        t["photos"] = min(10, hits // 4)                          # 40+ licensed photos → 10
        t["score"] = round(1.5 * t.get("trend", 0) + 1.5 * t.get("stance_fit", 0) + 2 * t.get("evidence", 0)
                           + 1.5 * t.get("story", 0) + 1.0 * t["photos"] - 2 * t.get("risk", 0), 1)
    topics.sort(key=lambda t: -t["score"])
    res = {"date": today, "stance": stance_key, "topics": topics,
           "sources": notes["sources"][:40]}
    out.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def table(res: dict) -> str:
    rows = [f"{'score':>5} {'tr':>2} {'fit':>3} {'ev':>2} {'st':>2} {'ph':>2} {'rk':>2}  title"]
    for t in res["topics"]:
        rows.append(f"{t['score']:>5} {t.get('trend',0):>2} {t.get('stance_fit',0):>3} {t.get('evidence',0):>2} "
                    f"{t.get('story',0):>2} {t['photos']:>2} {t.get('risk',0):>2}  {t['title']}")
    return "\n".join(rows)
