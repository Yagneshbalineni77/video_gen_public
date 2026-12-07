"""Gate 3 — the finished video is watched end to end before it is called done.

A video-capable model watches the final MP4 against the beat timeline (what each beat says and shows) and
reports defects per beat and layer. show.py repairs high-severity presenter / b-roll defects automatically by
re-rendering those clips once; whatever is still wrong is written to NEEDS_REVIEW.md, never silently shipped."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)

PROMPT = """You are the final quality check before this video is published. Watch the WHOLE video carefully.
For each beat of the timeline below, report only REAL defects a viewer would notice:
- presenter: the face changes into a different person; clothes, hair or background change; a cut, jump or
  crossfade inside the beat; distorted face or hands; lips clearly not moving with the speech.
- visual: footage or diagram that does not match what is being said; ANY garbled or invented text, signs,
  logos or brand names; phone screens showing fake content; distorted hands or objects.
- text: captions, labels or graphics that overlap, are cut off, misspelled or unreadable.
- audio: silence, glitches, clipping, or music drowning the voice.
severity "high" = must be fixed before publishing; "low" = minor polish.
Do not report stylistic preferences. If the video is clean, return no issues.

TIMELINE:
{timeline}

Return JSON {{"verdict": "publish" | "fix", "issues": [{{"beat": <n>, "layer": "presenter|visual|text|audio",
"issue": "...", "severity": "high|low"}}]}}"""


def review(client, model: str, video: Path, timeline: list[dict]) -> dict:
    from google.genai import types
    try:
        f = client.files.upload(file=str(video))
    except TypeError:                                     # older SDKs name the argument `path`
        f = client.files.upload(path=str(video))
    t0 = time.time()
    while getattr(f.state, "name", str(f.state)) == "PROCESSING" and time.time() - t0 < 300:
        time.sleep(4)
        f = client.files.get(name=f.name)
    lines = "\n".join(f"beat {b['beat']}: {b['start']:.1f}–{b['end']:.1f}s · on screen: {b['shows']} · says: "
                      f"\"{b['narration']}\"" for b in timeline)
    try:
        resp = client.models.generate_content(
            model=model, contents=[f, PROMPT.format(timeline=lines)],
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
        out = json.loads(resp.text)
    finally:
        try:
            client.files.delete(name=f.name)
        except Exception:
            pass
    out.setdefault("issues", [])
    return out


def write_report(dest: Path, video: Path, result: dict, repaired: list[str]) -> Path:
    lines = [f"# Needs review — {video.name}", "",
             "The automatic checks could not fix these. The video was NOT marked as ready to publish.", ""]
    for i in result.get("issues", []):
        lines.append(f"- **beat {i.get('beat')} · {i.get('layer')} · {i.get('severity')}** — {i.get('issue')}")
    if repaired:
        lines += ["", "Already re-rendered automatically: " + ", ".join(repaired)]
    dest.write_text("\n".join(lines) + "\n")
    return dest


# ── frame-level review (the whole-video pass skimmed: it approved a cut with a garbled "NEWS" studio wall and one
#    with an invented mall sign). Like a human editor: three frames per beat at full size, beside the presenter's
#    reference photo, with the exact on-screen text we put there — anything else is invented. ──────────────────────
BEAT_PROMPT = """These are 3 frames (start, middle, end) from ONE beat of a finished video, plus (first image) the
reference photo of the presenter. The presenter is saying: "{narration}". What is supposed to be on screen: {shows}.

Our own graphics are EXPECTED and correct — ignore them: captions/subtitles, the headline label, keyword chips,
checklist items, cards, the channel bug, name strap, ticker and logo. Their text is: {ours}.

Report a defect ONLY if you clearly see it:
- presenter (only if visible): distorted face or hands (identity, outfit and set are checked separately).
- visual: footage that clearly does NOT fit what is being said (a wrong subject or place) — camera angle,
  framing, lighting or mood differing from the intended shot are NOT defects — OR any OTHER text inside the
  footage or the presenter's
  background — signs, posters, logos, brand names, screen text, garbled pseudo-letters — OR a phone screen showing
  content, OR distorted hands/objects.
- text: our graphics overlapping each other, cut off at the frame edge, or unreadable.
Answer JSON {{"issues": [{{"layer": "presenter|visual|text", "issue": "...", "severity": "high|low"}}]}} — an empty
list when the beat is clean."""


SAME_PROMPT = """Image 1 is the reference photo of the presenter. Images 2-4 are frames from the video (ignore all
overlaid graphics, captions, labels, tickers and boxes — look only at the person and the set behind them; the
presenter may be cropped into a card or circle). Compare with the reference:
- same_person: is it clearly the same person (face, hair)?
- same_outfit: the same clothes (colour and style, tie/top)?
- same_set: the same background set — the same walls, screens and their colours and graphics? A screen, colour or
  word that is not in the reference means false.
If the presenter is not visible in the frames, answer true for all three.
JSON {"same_person": true|false, "same_outfit": true|false, "same_set": true|false, "differences": ["..."]}"""


def _call(client, model: str, contents: list) -> dict:
    """One vision call, retried with backoff: if it still fails, the caller skips the WHOLE final check, so
    a single rate-limit error must not let a video through unwatched."""
    import time
    from google.genai import types
    for k in range(4):
        try:
            return json.loads(client.models.generate_content(
                model=model, contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0)).text)
        except Exception:
            if k == 3:
                raise
            time.sleep(4 * 2 ** k)


def review_frames(client, model: str, video: Path, timeline: list[dict], reference: Path) -> dict:
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    from google.genai import types
    ref = types.Part.from_bytes(data=reference.read_bytes(), mime_type="image/png")

    def beat(b: dict) -> list[dict]:
        issues = []
        parts = [ref]
        span = b["end"] - b["start"]
        for f in (0.42, 0.68, 0.93):                     # after entrance animations have settled
            jpg = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{b['start'] + span * f:.2f}", "-i", str(video),
                                  "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                                 capture_output=True).stdout
            if jpg:
                parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
        # focused check 1 — one question, one job: a broad checklist let a red "NEWS" studio wall through,
        # the same frames asked only about the set flagged it at once
        if "no presenter" not in b["shows"]:
            r = _call(client, model, parts + [SAME_PROMPT])
            bad = [k for k in ("same_person", "same_outfit", "same_set") if r.get(k) is False]
            if bad:
                issues.append({"beat": b["beat"], "layer": "presenter", "severity": "high",
                               "issue": f"{', '.join(k.replace('same_', '') for k in bad)} differ from the reference: "
                                        + "; ".join(r.get("differences", [])[:2])})
        r = _call(client, model, parts + [BEAT_PROMPT.format(narration=b["narration"], shows=b["shows"],
                                                             ours=json.dumps(b.get("ours", []), ensure_ascii=False))])
        for i in r.get("issues", []) or []:
            issues.append({"beat": b["beat"], **i})
        return issues

    # the beats are judged independently, so all at once; the issues keep the beat order
    with ThreadPoolExecutor(max_workers=4) as ex:
        issues = [i for found in ex.map(beat, timeline) for i in found]
    return {"verdict": "fix" if any(i.get("severity") == "high" for i in issues) else "publish", "issues": issues}
