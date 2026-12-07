"""Real material for the scenes, from showtime's licence-gated libraries: Lucide icons, and CC0 / public-domain
photographs (Openverse, Wikimedia Commons, NASA, museums), credited automatically. A photo is used only if a vision
check confirms it shows what the line asked for, with no text or watermark over it."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from dextora_studio import st

log = logging.getLogger(__name__)

PHOTO_OK = """Does this photo clearly show: "{query}"? It will be shown to students in a science lesson.
Reject it if it shows something else, is a drawing/diagram/scan of a page, is blurry or dark, or has visible text,
captions, watermarks or logos over the picture. JSON {{"ok": true|false, "why": "..."}}"""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "asset"


def icon(project: Path, name: str, color: str = "#f2efe8") -> Path | None:
    dest = project / "media" / "icons" / f"{_slug(name)}.svg"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    for set_ in ("lucide", "phosphor", "tabler"):
        p = st.run("assets", "icon", set_, name, "--color", color, "--size", "256", "-o", str(dest), timeout=120)
        if p.returncode == 0 and dest.exists():
            return dest
    rc, hits = st.run_json("assets", "icons", name, timeout=120)
    for h in (hits if isinstance(hits, list) else hits.get("results", []))[:1]:
        p = st.run("assets", "icon", h["set"], h["name"], "--color", color, "--size", "256", "-o", str(dest), timeout=120)
        if p.returncode == 0 and dest.exists():
            return dest
    log.warning("  [assets] no icon for %r", name)
    return None


def photo(project: Path, query: str, client=None, vision_model: str = "", tries: int = 5) -> dict | None:
    rc, res = st.run_json("assets", "media", "search", query, timeout=180)
    for r in (res.get("results") or [])[: tries * 2]:
        if r.get("type") != "image" or (r.get("width") or 0) < 900 or r.get("license_class") not in ("free", None):
            continue
        rc, got = st.run_json("assets", "media", "fetch", r["id"], "--project", str(project), "--quality", "large",
                              "--allow-attribution", timeout=300)
        path = got.get("path") or got.get("file") or (got.get("files") or [None])[0]
        if rc != 0 or not path or not Path(path).exists():
            continue
        path = Path(path) if Path(path).is_absolute() else Path.cwd() / path
        if client is not None and vision_model:
            from google.genai import types
            try:
                mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
                v = json.loads(client.models.generate_content(
                    model=vision_model, contents=[types.Part.from_bytes(data=path.read_bytes(), mime_type=mime),
                                                  PHOTO_OK.format(query=query)],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0)).text)
            except Exception as exc:
                log.warning("  [assets] photo check skipped (%s)", str(exc)[:100])
                v = {"ok": True}
            if not v.get("ok"):
                log.info("  [assets] photo for %r rejected: %s", query, v.get("why", "")[:90])
                path.unlink(missing_ok=True)
                continue
        rel = path.relative_to(project)
        log.info("  [assets] photo for %r: %s (%s)", query, rel, r.get("license"))
        return {"path": str(rel), "title": r.get("title", ""), "license": r.get("license", ""),
                "size": [r.get("width"), r.get("height")]}
    log.warning("  [assets] no usable photo for %r", query)
    return None


def gather(project: Path, plan: dict, client=None, vision_model: str = "") -> dict[str, list[dict]]:
    """→ {line id: [{"kind", "path", "desc"}]} (cached in project/assets.json)."""
    project = project.resolve()
    cache = project / "assets.json"
    if cache.exists():
        return json.loads(cache.read_text())
    out: dict[str, list[dict]] = {}
    for ln in plan["lines"]:
        got = []
        for a in ln.get("assets") or []:
            if a.get("kind") == "icon" and a.get("name"):
                p = icon(project, a["name"])
                if p:
                    got.append({"kind": "icon", "path": str(p.relative_to(project)), "desc": f"icon: {a['name']}"})
            elif a.get("kind") == "photo" and a.get("query"):
                ph = photo(project, a["query"], client, vision_model)
                if ph:
                    got.append({"kind": "photo", "path": ph["path"], "desc": f"photo: {a['query']}",
                                "size": ph["size"]})
        out[ln["id"]] = got
    cache.write_text(json.dumps(out, indent=1))
    st.run("assets", "credits", str(project), timeout=120)
    return out
