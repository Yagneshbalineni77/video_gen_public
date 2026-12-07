"""Preflight: check everything a run depends on BEFORE any money or hours are spent, and stop with a plain
message when something is wrong. Each check is cheap (a one-word model call, a HEAD request, a disk query).

Born from real failures: a billing-blocked key (403 dunning), retired models (404 for new projects), a missing
showtime install, Wikimedia unreachable, a full disk, and a box with 1 GB of RAM left."""
from __future__ import annotations

import logging
import shutil
from concurrent.futures import ThreadPoolExecutor

from . import config, llm

log = logging.getLogger("chronicle")


class PreflightError(RuntimeError):
    pass


TRANSIENT = ("500", "503", "429", "internal", "unavailable", "overloaded", "deadline", "resource_exhausted")


def _model(name: str, kind: str) -> str | None:
    """None if the model answers. Transient errors (500/503/429, network) are retried; only hard failures block."""
    import time
    for attempt in range(4):
        problem = _try_model(name, kind)
        if problem is None:
            return None
        hard = any(k in problem for k in ("billing", "retired", "invalid"))
        if hard or not any(k in problem.lower() for k in TRANSIENT + llm.NETWORK):
            return problem
        time.sleep(10 * (attempt + 1))
    return problem


def _try_model(name: str, kind: str) -> str | None:
    from google.genai import types
    c = llm.client()
    try:
        if kind == "text":
            c.models.generate_content(model=name, contents="Reply with the word ok.")
        elif kind == "grounded":
            c.models.generate_content(model=name, contents="Name the capital of Uttarakhand.",
                                      config=types.GenerateContentConfig(
                                          tools=[types.Tool(google_search=types.GoogleSearch())]))
        elif kind == "tts":
            c.models.generate_content(model=name, contents="नमस्कार", config=types.GenerateContentConfig(
                response_modalities=["AUDIO"], speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.TTS_VOICE)))))
        elif kind == "image":
            from utils.image_gen import generate_image_png
            generate_image_png(c, name, "a plain grey stone on a white table", "16:9")
        return None
    except Exception as exc:
        msg = str(exc)
        if "dunning" in msg or "PERMISSION_DENIED" in msg:
            return f"{kind} model {name}: the Google project's billing is blocked — fix billing or change GEMINI_API_KEYS"
        if "no longer available" in msg or "NOT_FOUND" in msg:
            return f"{kind} model {name}: retired / not available to this key — set a current model in .env"
        if "API key" in msg or "API_KEY" in msg:
            return f"{kind} model {name}: the API key is invalid — check GEMINI_API_KEYS in .env"
        return f"{kind} model {name}: {msg[:160]}"


def check(images: bool = True) -> list[str]:
    """Returns warnings; raises PreflightError listing every blocking problem."""
    from config import settings
    from dextora_studio import st
    problems, warnings = [], []
    if not settings.GEMINI_API_KEYS:
        raise PreflightError("No Gemini key: set GEMINI_API_KEYS in .env")
    jobs = [(config.PRO, "text"), (config.FLASH, "text"), (config.PRO, "grounded"), (config.TTS_MODEL, "tts")]
    if images:
        jobs.append((config.IMAGE_MODEL, "image"))
    with ThreadPoolExecutor(len(jobs)) as ex:
        problems += [p for p in ex.map(lambda j: _model(*j), jobs) if p]
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            problems.append(f"{tool} is not installed / not on PATH")
    if not st.SKILL.exists():
        problems.append(f"showtime is not installed (expected at {st.SKILL}) — run its setup")
    try:
        r = llm.requests.get("https://commons.wikimedia.org/w/api.php?action=query&meta=siteinfo&format=json",
                             headers=llm.UA, timeout=20)
        if r.status_code != 200:
            warnings.append(f"Wikimedia Commons answered {r.status_code}: fewer real photos this run")
    except Exception as exc:
        warnings.append(f"Wikimedia Commons unreachable ({str(exc)[:80]}): fewer real photos this run")
    free_gb = shutil.disk_usage(config.OUTPUT.parent if config.OUTPUT.parent.exists() else config.ROOT).free / 1e9
    if free_gb < 4:
        problems.append(f"only {free_gb:.1f} GB free on the output disk — a 10-minute render needs ~4 GB")
    try:
        import ctypes

        class MEM(ctypes.Structure):
            _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("avail", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                        ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
        m = MEM(); m.len = ctypes.sizeof(MEM)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) and m.avail / 1e9 < 2:
            warnings.append(f"only {m.avail / 1e9:.1f} GB RAM free — close other apps; renders may be slow")
    except Exception:
        pass
    if problems:
        raise PreflightError("Preflight failed:\n  - " + "\n  - ".join(problems))
    for w in warnings:
        log.warning("[preflight] %s", w)
    log.info("[preflight] ok: models %s, %s, %s, %s%s; ffmpeg; showtime; %.0f GB free", config.PRO, config.FLASH,
             config.TTS_MODEL, "grounding", f", {config.IMAGE_MODEL}" if images else "", free_gb)
    return warnings
