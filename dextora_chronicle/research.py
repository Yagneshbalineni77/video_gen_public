"""Research dossier: the only material the script may use.

Questions → one Google-Search-grounded answer each → only the sentences Google actually backed with a web
source become claim candidates → a merge pass dedupes them, keeps every source, tags each claim
official / press / allegation / court / opinion and who it is attributed to. Nothing is added in the merge."""
from __future__ import annotations

import datetime as dt
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm

log = logging.getLogger("chronicle")

QUESTIONS = """Today is {today}. We are researching a Hindi documentary (8-10 minutes) on: {topic}
Summary so far: {summary}
Angle: {angle}
Write 12 research questions that together give everything the film needs: the background and history; the
exact timeline with dates; the key people and their official roles; the numbers (money, people, distances,
counts, before/after data); what the government(s) decided and did, step by step; official statements and
quotes (with who and when); outcomes and current status; criticisms raised and the official responses;
comparisons with the past or with other states; and what remains unknown or disputed.
Return {{"questions": ["..."]}}"""

ANSWER = """Today is {today}. Research question for a factual documentary about {region}: {q}
Answer from reliable sources (government releases, court orders, official data, major newspapers). Write short
declarative English sentences, ONE fact per sentence, each with its specific date, number, place or name, and
say who stated or reported it when it is a statement, allegation or estimate. If sources disagree, give both
versions. Do not speculate."""

MERGE = """Below are fact sentences, each backed by web sources [S..]. Build a clean claim list for a documentary.
Rules: merge duplicates (union their sources); split sentences that hold two facts; DROP anything vague, any
speculation and anything not about the topic "{topic}"; do NOT add any fact, number or date that is not in the
sentences; keep numbers exactly. For each claim give:
 "text": one English sentence,
 "kind": "official" (govt/agency data or decision) | "court" | "press" (reported fact) | "allegation" | "opinion",
 "said_by": who stated it if it is a statement/allegation/opinion, else "",
 "date": the event date if known (YYYY or YYYY-MM or YYYY-MM-DD), else "",
 "sources": ["S3", ...] (only ids given below).
Order claims chronologically, then thematically.

SENTENCES:
{rows}

Return {{"claims": [...], "open_questions": ["things the sources could not settle"]}}"""


def build(topic: dict, stance_key: str, out: Path) -> dict:
    dest = out / "dossier.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    st = config.STANCES[stance_key]
    today = dt.date.today().isoformat()
    qs = llm.ask_json(QUESTIONS.format(today=today, topic=topic["title"], summary=topic.get("summary", ""),
                                       angle=topic.get("angle", "")), what="research-questions", expect="questions")["questions"][:12]
    log.info("[research] %d questions", len(qs))

    def one(q):
        return q, llm.grounded(ANSWER.format(today=today, region=st["region"], q=q), what="research")
    with ThreadPoolExecutor(4) as ex:
        answers = list(ex.map(one, qs))

    sources: dict[str, dict] = {}                              # url → {id, url, title, domain}
    rows, raw = [], []
    for q, a in answers:
        local = {}
        for s in a["sources"]:
            if s["url"] not in sources:
                sources[s["url"]] = {"id": f"S{len(sources) + 1}", **{k: s[k] for k in ("url", "title", "domain")}}
            local[s["n"]] = sources[s["url"]]["id"]
        for sup in a["supports"]:
            ids = sorted({local[n] for n in sup["sources"] if n in local})
            if ids:
                rows.append(f"- {sup['text']} [{', '.join(ids)}]")
        raw.append({"q": q, "answer": a["text"], "sources": [local[n] for n in sorted(local)]})
    log.info("[research] %d backed sentences, %d sources", len(rows), len(sources))
    merged = llm.ask_json(MERGE.format(topic=topic["title"], rows="\n".join(rows)), temperature=0.1,
                          what="research-merge", expect="claims")
    valid = {s["id"] for s in sources.values()}
    claims = []
    for c in merged.get("claims", []):
        src = [s for s in c.get("sources", []) if s in valid]
        if src and c.get("text"):
            claims.append({"id": f"C{len(claims) + 1}", **{k: c.get(k, "") for k in ("text", "kind", "said_by", "date")},
                           "sources": src})
    dossier = {"topic": topic, "date": today, "claims": claims, "sources": list(sources.values()),
               "open_questions": merged.get("open_questions", []), "raw": raw}
    out.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(dossier, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("[research] dossier: %d claims", len(claims))
    return dossier


PRESS = ("timesofindia", "indianexpress", "hindustantimes", "thehindu", "ndtv", "indiatoday", "aninews", "ptinews",
         "economictimes", "livemint", "business-standard", "theprint", "news18", "amarujala", "jagran", "bhaskar",
         "livehindustan", "tribuneindia", "deccanherald", "thewire", "scroll", "firstpost", "moneycontrol", "bbc",
         "reuters", "apnews", "aajtak", "abplive", "zeenews", "republicworld", "outlookindia", "frontline", "dw.com")
OFFICIAL = (".gov.in", ".nic.in", "gov.in", "sci.gov", "worldbank.org", "adb.org", "cag.gov", "indiacode",
            "egazette", "prsindia", "mygov", "eci.gov")


def tier(domain: str) -> str:
    """A = government / court / multilateral, B = established news outlet, C = encyclopedia/court databases,
    D = everything else (blogs, travel and coaching sites, social media)."""
    d = (domain or "").lower()
    if any(k in d for k in OFFICIAL):
        return "A"
    if any(k in d for k in PRESS):
        return "B"
    if "wikipedia" in d or "indiankanoon" in d:
        return "C"
    return "D"


def claims_block(dossier: dict) -> str:
    src = {s["id"]: s["domain"] for s in dossier["sources"]}
    lines = []
    for c in dossier["claims"]:
        who = f" (said by: {c['said_by']})" if c.get("said_by") else ""
        best = min((tier(src.get(s, "")) for s in c["sources"]), default="D")
        lines.append(f"{c['id']} [{c['kind']}{', ' + c['date'] if c.get('date') else ''}; tier {best}]{who} "
                     f"{c['text']} <{', '.join(src.get(s, s) for s in c['sources'][:3])}>")
    return "\n".join(lines)


TIER_RULE = ("Source tiers: A = government/court/multilateral, B = established news outlet, C = Wikipedia/case "
             "databases, D = blogs, travel/coaching sites, social media. Numbers, dates in number/year/chart cards "
             "and quotes must rest on a tier A or B claim; a tier C/D claim may only support background colour, "
             "never a headline number. When tiers disagree, prefer A, then B, and say so if it matters.")
