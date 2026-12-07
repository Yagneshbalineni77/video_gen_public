"""
Premium caption worker — runs in the WhisperX venv (isolated from the main app).

Given an audio file + the EXACT known narration text, it force-aligns that text to
the audio (WhisperX / wav2vec2) to get precise per-word timestamps, then renders a
premium ASS subtitle file with a word-by-word "active highlight" synced to the voice.

Why known-text alignment (not plain ASR): the caption text is then 100% correct (it
IS the script), while the timing is exact (aligned to the real audio). ASR alone
mis-hears words; even-spreading has wrong timing. This gives both right.

Invoked as a subprocess by utils/premium_captions.py:
    python caption_worker.py <job.json>
job.json: {audio, text, align_lang, dest, landscape, font, accent}
Falls back to transcribe+align, then to even-spread, so it never hard-fails.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _load_words(audio, text, align_lang):
    """Return [(word, start, end)] via known-text forced alignment, with fallbacks."""
    import whisperx

    device = "cuda"
    a = whisperx.load_audio(audio)
    dur = len(a) / 16000.0

    def align(segments):
        model_a, meta = whisperx.load_align_model(language_code=align_lang, device=device)
        r = whisperx.align(segments, model_a, meta, a, device, return_char_alignments=False)
        out = []
        for s in r["segments"]:
            for w in s.get("words", []):
                if w.get("start") is not None and w.get("end") is not None:
                    out.append((w["word"], float(w["start"]), float(w["end"])))
        return out

    expected = max(1, len(text.split()))
    # 1) known-text alignment (one segment spanning the whole clip)
    try:
        words = align([{"start": 0.0, "end": dur, "text": text}])
        if len(words) >= 0.6 * expected:
            return words
    except Exception as e:
        print(f"[caption_worker] known-text align failed: {e}", file=sys.stderr)

    # 2) transcribe + align (ASR text, still accurately timed)
    try:
        m = whisperx.load_model("small", device, compute_type="float16", language=align_lang)
        r = m.transcribe(a, batch_size=16, language=align_lang)
        words = align(r["segments"])
        if words:
            return words
    except Exception as e:
        print(f"[caption_worker] transcribe+align failed: {e}", file=sys.stderr)

    # 3) even-spread fallback (correct text, approximate timing)
    ws = text.split()
    per = dur / max(1, len(ws))
    return [(w, i * per, (i + 1) * per) for i, w in enumerate(ws)]


# ── premium ASS rendering ─────────────────────────────────────────────────────

MAX_WORDS = 4          # words per on-screen caption line
GAP_SPLIT = 0.55       # a pause longer than this starts a new line

def _chunk(words):
    chunks, cur = [], []
    for i, (w, s, e) in enumerate(words):
        if cur and (len(cur) >= MAX_WORDS or s - cur[-1][2] > GAP_SPLIT):
            chunks.append(cur); cur = []
        cur.append((w, s, e))
    if cur:
        chunks.append(cur)
    return chunks


def _ts(t):
    h = int(t // 3600); m = int((t % 3600) // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _render_ass(words, landscape, font, accent_bgr):
    if landscape:
        res_x, res_y, fs, mv = 1920, 1080, 60, 130
    else:
        res_x, res_y, fs, mv = 1080, 1920, 66, 320
    is_deva = "Devanagari" in font
    spacing = 0 if is_deva else 0.4
    # Primary white, heavy near-black outline, soft shadow — clean, no box.
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {res_x}
PlayResY: {res_y}
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fs},&H00FFFFFF,&H00FFFFFF,&H00141414,&HA0000000,-1,0,0,0,100,100,{spacing},0,1,4.5,2.5,2,80,80,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    accent = f"&H00{accent_bgr}"      # active word colour
    white = "&H00FFFFFF"
    lines = []
    for chunk in _chunk(words):
        c_start, c_end = chunk[0][1], chunk[-1][2]
        n = len(chunk)
        for i, (w, s, e) in enumerate(chunk):
            # each word "owns" the screen from its start until the next word starts,
            # so the highlight moves continuously in lockstep with the voice.
            seg_start = s if i == 0 else chunk[i][1]
            seg_end = chunk[i + 1][1] if i + 1 < n else c_end
            parts = []
            for j, (wj, *_ ) in enumerate(chunk):
                if j == i:
                    parts.append(f"{{\\c{accent}}}{wj}{{\\c{white}}}")
                else:
                    parts.append(wj)
            text = " ".join(parts)
            fade = r"\fad(90,0)" if i == 0 else ""
            eff = fade + (r"\fad(0,80)" if i == n - 1 else "")
            lines.append(
                f"Dialogue: 0,{_ts(seg_start)},{_ts(seg_end)},Default,,0,0,0,,{{{eff}}}{text}"
            )
    return header + "\n".join(lines) + "\n"


def main():
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    words = _load_words(job["audio"], job["text"], job.get("align_lang", "en"))
    ass = _render_ass(
        words,
        landscape=job.get("landscape", True),
        font=job.get("font", "Montserrat"),
        accent_bgr=job.get("accent", "4ef2d8"),  # brand lime #d8f24e in ASS BGR
    )
    Path(job["dest"]).write_text(ass, encoding="utf-8")
    print(f"[caption_worker] wrote {job['dest']} ({len(words)} words)")


if __name__ == "__main__":
    main()
