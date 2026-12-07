"""Gemini calls for Chronicle: JSON answers, grounded (Google Search) answers with their real sources, vision
checks on images, and a usage log. Every call retries; a call that keeps failing raises."""
from __future__ import annotations

import io
import json
import logging
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from google import genai
from google.genai import types

from config import settings

from . import config

log = logging.getLogger("chronicle")
_client = None
_lock = threading.Lock()
USAGE: dict[str, dict[str, int]] = {}
UA = {"User-Agent": "DextoraChronicle/0.1 (research tool; https://dextora.org)"}


def client() -> genai.Client:
    global _client
    with _lock:
        if _client is None:
            _client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
        return _client


def _record(model: str, resp) -> None:
    u = getattr(resp, "usage_metadata", None)
    if not u:
        return
    with _lock:
        d = USAGE.setdefault(model, {"calls": 0, "in": 0, "out": 0})
        d["calls"] += 1
        d["in"] += u.prompt_token_count or 0
        d["out"] += (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)


def save_usage(dest: Path) -> None:
    old = json.loads(dest.read_text(encoding="utf-8")) if dest.exists() else {}
    for m, d in USAGE.items():
        o = old.setdefault(m, {"calls": 0, "in": 0, "out": 0})
        for k in d:
            o[k] += d[k]
    dest.write_text(json.dumps(old, indent=1), encoding="utf-8")
    USAGE.clear()


NETWORK = ("getaddrinfo", "connection", "timed out", "timeout", "remote end closed", "temporarily unavailable",
           "name resolution", "unreachable", "reset by peer")


def _retry(fn, tries: int = 5, what: str = "gemini"):
    """Quota, 5xx and bad JSON get `tries` attempts; a network outage is waited out for up to ~10 minutes
    (a dropped connection once failed a whole QA round)."""
    last, i, net = None, 0, 0
    while True:
        try:
            return fn()
        except Exception as exc:
            last = exc
            if any(k in str(exc).lower() for k in NETWORK) and net < 12:
                net += 1
                wait = min(60, 5 * 2 ** min(net, 4))
                log.warning("  [%s] network down (%s) — waiting %ds", what, str(exc)[:80], wait)
            else:
                i += 1
                if i >= tries:
                    break
                wait = min(60, 4 * 2 ** (i - 1))
                log.warning("  [%s] attempt %d failed: %s — retry in %ds", what, i, str(exc)[:160], wait)
            time.sleep(wait)
    raise RuntimeError(f"{what} failed after {tries} tries: {last}")


def parse_json(text: str):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", t, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def shape(out, expect: str | None):
    """One place for the shapes models actually return: [{...}] → {...}; a bare list where {expect: [...]} was
    asked → wrapped. Raises if the expected key is still missing, so the call is retried instead of crashing later."""
    if expect:
        if isinstance(out, list):
            if len(out) == 1 and isinstance(out[0], dict) and expect in out[0]:
                out = out[0]
            else:
                out = {expect: out}
        if not isinstance(out, dict) or expect not in out:
            raise ValueError(f"answer has no '{expect}'")
        return out
    if isinstance(out, list) and len(out) == 1 and isinstance(out[0], dict):
        out = out[0]
    if not isinstance(out, dict):
        raise ValueError(f"expected a JSON object, got {type(out).__name__}")
    return out


def ask_json(prompt, model: str = config.PRO, temperature: float = 0.4, images: list[bytes] | None = None,
             max_tokens: int = 60000, what: str = "json", expect: str | None = None,
             audio: list[bytes] | None = None):
    """Prompt (+ optional JPEG/PNG images or WAV audio) → a JSON object (see `shape`)."""
    parts = [types.Part(text=prompt)] if isinstance(prompt, str) else list(prompt)
    for img in images or []:
        mime = "image/png" if img[:4] == b"\x89PNG" else "image/jpeg"
        parts.append(types.Part.from_bytes(data=img, mime_type=mime))
    for wav in audio or []:
        parts.append(types.Part.from_bytes(data=wav, mime_type="audio/wav"))

    def call():
        r = client().models.generate_content(
            model=model, contents=types.Content(role="user", parts=parts),
            config=types.GenerateContentConfig(temperature=temperature, max_output_tokens=max_tokens,
                                               response_mime_type="application/json"))
        _record(model, r)
        return shape(parse_json(r.text or ""), expect)
    return _retry(call, what=what)


_resolved: dict[str, str] = {}


def resolve(url: str) -> str:
    """Grounding links are vertexaisearch redirects; follow one hop to the publisher's real URL."""
    if "vertexaisearch" not in url:
        return url
    if url in _resolved:
        return _resolved[url]
    real = url
    try:
        r = requests.get(url, headers=UA, allow_redirects=False, timeout=15)
        real = r.headers.get("Location") or url
    except Exception:
        pass
    _resolved[url] = real
    return real


def grounded(prompt: str, model: str = config.PRO, temperature: float = 0.2, what: str = "grounded") -> dict:
    """Search-grounded answer → {text, sources:[{n,url,title,domain}], supports:[{text, sources:[n]}]}.
    `supports` are the sentences Google actually backed with a web source."""
    def call():
        r = client().models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(temperature=temperature, max_output_tokens=24000,
                                               tools=[types.Tool(google_search=types.GoogleSearch())]))
        _record(model, r)
        if not r.text:
            raise RuntimeError("empty grounded answer")
        return r
    r = _retry(call, what=what)
    gm = r.candidates[0].grounding_metadata if r.candidates else None
    chunks = list(getattr(gm, "grounding_chunks", None) or [])
    sources = []
    for i, ch in enumerate(chunks):
        web = getattr(ch, "web", None)
        if not web or not web.uri:
            continue
        url = resolve(web.uri)
        dom = urlparse(url).netloc.replace("www.", "") if "vertexaisearch" not in url else (web.title or "")
        sources.append({"n": i, "url": url, "title": web.title or dom, "domain": dom or (web.title or "")})
    supports = []
    for s in getattr(gm, "grounding_supports", None) or []:
        seg = getattr(s, "segment", None)
        if seg and seg.text:
            supports.append({"text": seg.text.strip(), "sources": list(s.grounding_chunk_indices or [])})
    return {"text": r.text, "sources": sources, "supports": supports}


def jpeg(path_or_img, width: int = 768, quality: int = 82) -> bytes:
    from PIL import Image
    im = path_or_img if hasattr(path_or_img, "size") else Image.open(path_or_img)
    im = im.convert("RGB")
    if im.width > width:
        im = im.resize((width, int(im.height * width / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()
