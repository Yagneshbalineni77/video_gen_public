"""
Quick QA Evaluator — an automatic quality gate for every generated video.

Grades a finished video against (A) Dextora's production RULES (the Universal Video
Anatomy + hard constraints) and (B) SUBJECT-CONTENT correctness — so a broken or wrong
video is caught automatically before it ever reaches a student.

Three layers, cheap → thorough:
  1. Deterministic rule checks (free, instant): single-language, sentence length, formula
     overlays, slideshow detection, anatomy markers.
  2. LLM content judge (Gemini): factual accuracy for the subject, 8-beat anatomy,
     intuition-before-formula, exam-relevance, hallucinated-claim flags.
  3. Vision spot-check (Gemini vision, optional): sampled frames — do the visuals match
     the narration? garbled AI text? style consistent? actually animated (not a slideshow)?

Returns a scorecard dict {score 0-100, verdict PASS|WARN|FAIL, issues[...]} and logs it.
The judge model is swappable (settings.GEMINI_SCRIPT_MODEL by default; a GLM/other MoE
endpoint can be dropped in by replacing `_judge_json`).

CLI:  python -m pipeline.qa_evaluator <script.json> [final_video.mp4] [--subject physics]
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path

from config import settings

log = logging.getLogger(__name__)

PASS_THRESHOLD = 75          # >= → PASS
WARN_THRESHOLD = 55          # >= → WARN (ship with caution), below → FAIL

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")
_FORMULA_HINT = re.compile(r"[=√²³×÷±]|\b\d+\s*(N|kg|m/s|m/s²|°C|J|W|mol|Hz|V|A)\b")


# ── layer 1: deterministic rule checks ────────────────────────────────────────
def _script_language_profile(narr: str) -> str:
    d, l = len(_DEVANAGARI.findall(narr)), len(_LATIN.findall(narr))
    if d == 0 and l == 0:
        return "none"
    return "devanagari" if d > l else "latin"


def rule_checks(scenes: list[dict]) -> list[dict]:
    """Fast, free, deterministic. Each issue: {check, severity, detail}."""
    issues: list[dict] = []
    narrs = [(s.get("narration") or "").strip() for s in scenes]

    # (a) single language across all scenes (the #1 TTS-drift bug)
    profs = [_script_language_profile(n) for n in narrs if n]
    kinds = {p for p in profs if p != "none"}
    if len(kinds) > 1:
        issues.append({"check": "single_language", "severity": "fail",
                       "detail": f"narration mixes scripts across scenes ({kinds}) → voice/accent will drift"})

    # (b) sentence length (loop / overrun risk)
    long_scenes = [s.get("scene_id") for s, n in zip(scenes, narrs) if len(n.split()) > 20]
    if long_scenes:
        issues.append({"check": "sentence_length", "severity": "warn",
                       "detail": f"scenes {long_scenes} have >20-word narration (scene overrun / audio time-stretch)"})

    # (c) formulas should be pinned as overlays, not drawn by the AI
    unpinned = [s.get("scene_id") for s, n in zip(scenes, narrs)
                if _FORMULA_HINT.search(n) and not (s.get("overlay_text") or "").strip()]
    if unpinned:
        issues.append({"check": "formula_overlay", "severity": "warn",
                       "detail": f"scenes {unpinned} mention a formula/quantity but have no overlay_text ([[ ]]) — risk of garbled AI text"})

    # (d) anatomy markers (heuristic)
    if narrs:
        first = narrs[0].lower()
        if any(first.startswith(x) for x in ("today", "in this video", "let's learn", "we will learn")):
            issues.append({"check": "hook", "severity": "warn",
                           "detail": "opens with 'today/we'll learn' instead of a curiosity hook"})
    if len(scenes) < 3:
        issues.append({"check": "pacing", "severity": "warn", "detail": f"only {len(scenes)} scenes — too thin to teach a topic"})

    return issues


def slideshow_check(video_path: Path, samples: int = 6) -> dict | None:
    """Detect a still-image slideshow by measuring inter-frame motion. Returns an issue
    dict if the video looks static, else None. Uses ffmpeg 'freezedetect'-style sampling."""
    try:
        # mean absolute frame difference via signalstats on a downsampled stream
        out = subprocess.run(
            ["ffmpeg", "-i", str(video_path), "-vf",
             "select='not(mod(n,15))',scale=160:90,tblend=all_mode=difference,signalstats,metadata=print",
             "-an", "-f", "null", "-"],
            capture_output=True, text=True, timeout=120).stderr
        vals = [float(m) for m in re.findall(r"YAVG:([0-9.]+)", out)]
        if not vals:
            return None
        motion = sum(vals) / len(vals)              # ~0 = frozen frames, higher = real motion
        if motion < 1.5:
            return {"check": "slideshow", "severity": "fail",
                    "detail": f"almost no inter-frame motion (avg diff {motion:.2f}) → video is a still-image slideshow, not animated"}
    except Exception as exc:
        log.debug("slideshow_check skipped: %s", exc)
    return None


# ── layer 2 + 3: LLM judges ───────────────────────────────────────────────────
_CLIENT = None
def _client():
    # Persistent client — a fresh genai.Client per call gets GC'd and its httpx
    # session closes ("Cannot send a request, as the client has been closed").
    global _CLIENT
    if _CLIENT is None:
        from google import genai
        _CLIENT = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    return _CLIENT


def _judge_json(parts, model: str | None = None) -> dict:
    """Call the judge model and parse a JSON object out of its reply. `parts` is a list
    of genai content parts (text and/or images). Swap this to target GLM/another MoE."""
    from google.genai import types
    model = model or getattr(settings, "GEMINI_REASONING_MODEL", settings.GEMINI_SCRIPT_MODEL)
    resp = _client().models.generate_content(
        model=model, contents=parts,
        config=types.GenerateContentConfig(response_mime_type="application/json"))
    txt = (resp.text or "").strip()
    try:
        return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}", txt, re.S)
        return json.loads(m.group(0)) if m else {}


_CONTENT_RUBRIC = """You are a strict exam-board content reviewer for an educational video.
Grade the NARRATION SCRIPT below for a {subject} video titled "{title}".

Return ONLY JSON:
{{
  "factual_accuracy": 0-10,        // are all facts, formulas, numbers correct for the subject?
  "anatomy": 0-10,                 // hook -> intuition -> concept -> derivation -> worked example -> recall
  "intuition_before_formula": 0-10,// concrete analogy BEFORE the abstract/formal definition?
  "exam_relevance": 0-10,          // traps, what carries marks, exam framing present?
  "self_sufficient": 0-10,         // could a student learn this WITHOUT the textbook?
  "hallucinations": ["<any factually WRONG or invented claim, verbatim>"],
  "issues": ["<short, specific problems to fix>"],
  "verdict": "pass" | "warn" | "fail"
}}

NARRATION (scene by scene):
{script}
"""

_VISION_RUBRIC = """You are reviewing sampled FRAMES from an educational {subject} video.
For each concern return ONLY JSON:
{{
  "images_match_narration": 0-10,   // do the visuals depict what is being taught?
  "garbled_text": true|false,       // any misspelled/gibberish AI-drawn text/letters/numbers?
  "style_consistent": 0-10,         // consistent art style across frames?
  "looks_animated": true|false,     // evidence of motion/variation (vs identical still frames)?
  "issues": ["<short specific visual problems>"]
}}
The intended narration was: {narration}
"""


def content_judge(scenes: list[dict], subject: str, title: str) -> dict:
    script = "\n".join(f"{i+1}. {(s.get('narration') or '').strip()}"
                       + (f"   [overlay: {s['overlay_text']}]" if s.get("overlay_text") else "")
                       for i, s in enumerate(scenes))
    prompt = _CONTENT_RUBRIC.format(subject=subject or "general", title=title or "", script=script)
    try:
        return _judge_json([prompt])
    except Exception as exc:
        log.warning("[qa] content judge failed: %s", exc)
        return {}


def vision_judge(video_path: Path, narration: str, subject: str, n: int = 4) -> dict:
    """Sample n frames and ask the vision judge about them."""
    from google.genai import types
    frames_dir = Path(tempfile.mkdtemp(prefix="qa_frames_"))
    try:
        subprocess.run(["ffmpeg", "-i", str(video_path), "-vf", f"fps=1/3,scale=640:-1",
                        "-frames:v", str(n), str(frames_dir / "f_%02d.png")],
                       capture_output=True, timeout=120)
        imgs = sorted(frames_dir.glob("f_*.png"))[:n]
        if not imgs:
            return {}
        parts = [_VISION_RUBRIC.format(subject=subject or "general", narration=narration[:600])]
        for p in imgs:
            parts.append(types.Part.from_bytes(data=p.read_bytes(), mime_type="image/png"))
        return _judge_json(parts)
    except Exception as exc:
        log.warning("[qa] vision judge failed: %s", exc)
        return {}
    finally:
        for p in frames_dir.glob("*"):
            p.unlink(missing_ok=True)


# ── aggregate ─────────────────────────────────────────────────────────────────
def evaluate(script, video_path: Path | None = None, subject: str = "",
             use_vision: bool = True) -> dict:
    """Full QA scorecard for a video. `script` = VideoScript, dict, or path to script.json."""
    # normalise the script into {title, scenes:[{narration, overlay_text, scene_id}]}
    if isinstance(script, (str, Path)):
        script = json.loads(Path(script).read_text(encoding="utf-8"))
    if hasattr(script, "model_dump"):
        script = script.model_dump()
    title = script.get("title", "")
    scenes = script.get("scenes", []) or []

    issues: list[dict] = rule_checks(scenes)
    if video_path and Path(video_path).exists():
        ss = slideshow_check(Path(video_path))
        if ss:
            issues.append(ss)

    content = content_judge(scenes, subject, title)
    vision = {}
    full_narr = " ".join((s.get("narration") or "") for s in scenes)
    if use_vision and video_path and Path(video_path).exists():
        vision = vision_judge(Path(video_path), full_narr, subject)

    # score: start 100, subtract for rule issues, blend in the LLM content score
    score = 100
    for it in issues:
        score -= 20 if it["severity"] == "fail" else 8
    if content:
        c = sum(content.get(k, 7) for k in ("factual_accuracy", "anatomy",
                "intuition_before_formula", "exam_relevance", "self_sufficient"))
        score = min(score, int(c / 50 * 100))          # cap by content quality (0-50 → 0-100)
        for h in content.get("hallucinations", []) or []:
            issues.append({"check": "content_accuracy", "severity": "fail", "detail": f"possible wrong/invented claim: {h}"})
        for i in content.get("issues", []) or []:
            issues.append({"check": "content", "severity": "warn", "detail": i})
    if vision:
        if vision.get("garbled_text"):
            score -= 12
            issues.append({"check": "garbled_text", "severity": "warn", "detail": "AI-drawn garbled text detected in frames — pin exact text with [[ ]]"})
        if vision.get("looks_animated") is False:
            score -= 20
            issues.append({"check": "not_animated", "severity": "fail", "detail": "frames look static — video may be a slideshow"})
        for i in vision.get("issues", []) or []:
            issues.append({"check": "visual", "severity": "warn", "detail": i})

    score = max(0, min(100, score))
    verdict = "PASS" if score >= PASS_THRESHOLD else ("WARN" if score >= WARN_THRESHOLD else "FAIL")
    report = {"score": score, "verdict": verdict, "title": title, "subject": subject,
              "scenes": len(scenes), "issues": issues,
              "content": content, "vision": vision}
    _log_report(report)
    return report


def _log_report(r: dict) -> None:
    icon = {"PASS": "✓", "WARN": "▲", "FAIL": "✗"}.get(r["verdict"], "?")
    log.info("  [QA] %s  score=%d/100  verdict=%s  (%s, %d scenes)",
             icon, r["score"], r["verdict"], r.get("subject") or "?", r["scenes"])
    for it in r["issues"]:
        sev = it["severity"].upper()
        log.info("  [QA]   %-4s %-16s %s", sev, it["check"], it["detail"])


if __name__ == "__main__":
    import argparse, sys
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="QA-evaluate a generated video")
    ap.add_argument("script", help="path to script.json (phase2 output)")
    ap.add_argument("video", nargs="?", help="path to final_render.mp4 (optional)")
    ap.add_argument("--subject", default="")
    ap.add_argument("--no-vision", action="store_true")
    a = ap.parse_args()
    rep = evaluate(a.script, Path(a.video) if a.video else None,
                   subject=a.subject, use_vision=not a.no_vision)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["verdict"] != "FAIL" else 1)
