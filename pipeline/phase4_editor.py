"""
Phase 4 – Programmatic Video Editor
Produces a flawless final_render.mp4 with zero hard cuts between scenes.

Assembly order (matches reference channel style):
  1. Normalise all raw clips to 1920x1080 @ 25fps (silent)
  2. Trim each clip to exact narration duration
  3. Concatenate with 0.7s xfade dissolve transitions  → no gaps
  4. Concatenate all narration audio into one clean track
  5. Mux video + narration
  6. Sidechain-duck background music under narration
  7. Transcribe narration with Whisper → burn ASS subtitles
  8. Output: output/renders/final_render.mp4
"""
from __future__ import annotations

import logging
from pathlib import Path

from config import settings
from schemas.models import AssetBundle, RenderResult
from utils.ffmpeg_helpers import (
    burn_subtitles,
    concat_audio,
    concat_video_xfade,
    image_to_video,
    still_image_to_video,
    master_narration,
    merge_video_audio,
    mix_bgm,
    normalize_clip,
    overlay_image_on_video,
    probe_duration,
    trim_video_to_duration,
)
from utils.whisper_captions import transcribe_to_ass

_OVR_CMAP_CACHE: dict = {}   # font path → set of covered codepoints (for overlay glyph coverage)

log = logging.getLogger(__name__)


_SUB = dict(zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))
_SUP = dict(zip("0123456789+-=()abcdefghijklmnoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"))


def _pretty_math(text: str) -> str:
    """Script-writer LaTeX in overlay text ("K_{max} = hν - Φ", "∫_{a}^{b} y dx") was drawn raw —
    braces and all — on the photoelectric and maths reels. Turn _{…} / ^{…} (and single-char _x / ^2)
    into Unicode sub/superscripts; anything with no Unicode form keeps its meaning as x^(…) / x_(…)."""
    import re

    def conv(m, table, mark):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        if all(c in table for c in body):
            return "".join(table[c] for c in body)
        # no Unicode form: a plain word stays as written ("E_cell"); an expression keeps its grouping
        return f"{mark}{body}" if re.fullmatch(r"[A-Za-z0-9]+", body) else f"{mark}({body})"

    # an unbraced subscript is the WHOLE word after "_" — converting only its first letter turned
    # "E_anode" into "Eₐnode" on a chemistry reel
    # unbraced: a run of digits OR a run of letters, never both ("H_2O" is H₂O, not H_(2O))
    text = re.sub(r"_\{([^{}]*)\}|_(\d+|[A-Za-z]+)", lambda m: conv(m, _SUB, "_"), text)
    text = re.sub(r"\^\{([^{}]*)\}|\^(\d+[+-]?|[+-]\d*|[A-Za-z]+)", lambda m: conv(m, _SUP, "^"), text)
    return text.replace("\\cdot", "·").replace("\\times", "×")


def _box_captions_on_light(sub_path: Path, bundle, clips: list[Path], fade: float) -> None:
    """White outlined captions vanish on a white textbook page — captions that play over a light,
    static diagram scene get a dark backing box (ASS BorderStyle 3); footage keeps the clean outline."""
    import subprocess
    from utils.ffmpeg_helpers import probe_duration
    vmap = {v.scene_id: v for v in bundle.visual_assets}
    windows, t = [], 0.0
    for sc, clip in zip(bundle.script.scenes, clips):
        d = probe_duration(clip)
        if getattr(vmap.get(sc.scene_id), "static", False):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{d / 2:.2f}", "-i", str(clip), "-frames:v", "1",
                                  "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"],
                                 capture_output=True).stdout
            if raw and sum(raw) / len(raw) > 150:
                windows.append((t, t + d - fade))
        t += d - fade
    if not windows:
        return
    lines = sub_path.read_text(encoding="utf-8").splitlines()

    def secs(ts):
        h, m, x = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(x)

    out, boxed = [], 0
    for ln in lines:
        if ln.startswith("Style: Default,"):
            f = ln[len("Style: "):].split(",")
            # BorderStyle 3: the outline colour fills an opaque box behind the text
            f[0], f[5], f[15], f[16], f[17] = "Boxed", "&H50101418", "3", "14", "0"
            out += [ln, "Style: " + ",".join(f)]
            continue
        if ln.startswith("Dialogue:"):
            parts = ln.split(",", 9)
            mid = (secs(parts[1]) + secs(parts[2])) / 2
            if parts[3] == "Default" and any(a <= mid < b for a, b in windows):
                parts[3] = "Boxed"; ln = ",".join(parts); boxed += 1
        out.append(ln)
    sub_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    log.info("  [edit] %d caption(s) boxed over %d light diagram scene(s)", boxed, len(windows))


class VideoEditor:
    def __init__(self, tmp_name: str = "_tmp") -> None:
        """tmp_name: the scratch dir for this editor's intermediates. Every step writes to fixed
        names inside it (narration_full.wav, subtitles.ass, concat_silent.mp4 …), so two editors
        run CONCURRENTLY must not share one — give each track its own (e.g. _tmp_en / _tmp_hi),
        otherwise the Hinglish narration and captions race the English ones into the same files.
        Final outputs are already per-language (final_render_<lang>.mp4) and never collide."""
        self._render_dir = settings.OUTPUT_DIR/ "renders"
        self._tmp = settings.OUTPUT_DIR / "renders" / tmp_name
        self._render_dir.mkdir(parents=True, exist_ok=True)
        self._tmp.mkdir(parents=True, exist_ok=True)

    FADE_DUR = 0.7  # xfade dissolve overlap between scenes (seconds)

    def run(self, bundle: AssetBundle) -> RenderResult:
        log.info("Phase 4 – assembling %d scenes", len(bundle.script.scenes))

        # Step 1 & 2: prepare one silent normalised clip per scene.
        # Each non-final clip is padded by FADE_DUR so the xfade overlap is absorbed
        # by the padding instead of shortening the narration-aligned timeline. This
        # keeps audio/video in sync across all scenes (otherwise N transitions drop
        # N×FADE_DUR seconds of video and -shortest truncates the narration tail).
        silent_clips = self._prepare_scene_clips(bundle, fade_dur=self.FADE_DUR)

        # Step 3: xfade concatenate all clips (no hard cuts)
        concat_silent = self._tmp / "concat_silent.mp4"
        vmap = {v.scene_id: v for v in bundle.visual_assets}
        mask = [not getattr(vmap.get(s.scene_id), "static", False) for s in bundle.script.scenes]
        concat_video_xfade(silent_clips, concat_silent, fade_dur=self.FADE_DUR, grade_mask=mask)
        log.info("  [edit] xfade concat done")

        # Step 4: single continuous narration track, then master it to broadcast
        # loudness/clarity (also evens out level differences between scenes).
        # Each language uses its own natural audio durations — no silence padding.
        # Visuals were generated at max(EN,HI) duration so clips are always long enough.
        narration_raw = self._tmp / "narration_raw.wav"
        audio_paths = [a.path for a in bundle.audio_assets]
        concat_audio(audio_paths, narration_raw)
        narration_wav = self._tmp / "narration_full.wav"
        try:
            master_narration(narration_raw, narration_wav)
            log.info("  [edit] narration mastered (-16 LUFS, compressed)")
        except Exception as exc:
            log.warning("  [edit] mastering failed (%s) — using raw narration", exc)
            narration_wav = narration_raw

        # Step 5: mux video + narration
        with_narration = self._tmp / "with_narration.mp4"
        merge_video_audio(concat_silent, narration_wav, with_narration)
        log.info("  [edit] narration merged")

        # Step 6: add background music
        if bundle.bgm_path:
            with_bgm = self._tmp / "with_bgm.mp4"
            mix_bgm(with_narration, bundle.bgm_path, with_bgm)
            log.info("  [edit] BGM mixed")
            pre_sub = with_bgm
        else:
            pre_sub = with_narration

        # Step 7: PREMIUM subtitles — force-align the KNOWN narration text to the audio
        # (WhisperX) so caption TEXT is always correct and TIMING is exact to the voice,
        # with a per-word active highlight. Language-routed: English→English (Montserrat),
        # Hindi & Hinglish→Devanagari (Noto Sans Devanagari; Hinglish transliterated).
        sub_path = self._tmp / "subtitles.ass"
        if bundle.language == "hi":
            cap_lang = "hinglish"            # bilingual Hinglish track (Roman → Devanagari)
        elif bundle.language == "en":
            cap_lang = "en"
        elif settings.NARRATION_LANGUAGE == "hindi":
            cap_lang = "hindi"
        elif settings.NARRATION_LANGUAGE == "hinglish":
            cap_lang = "hinglish"
        else:
            cap_lang = "en"
        known_text = " ".join((s.narration or "").strip() for s in bundle.script.scenes)
        subs_ready = False
        try:
            from utils.premium_captions import premium_captions
            premium_captions(narration_wav, sub_path, known_text, video_lang=cap_lang, landscape=True)
            subs_ready = sub_path.exists()
            log.info("  [edit] premium captions ready (%s)", cap_lang)
        except Exception as exc:
            # A caption-env issue must never lose subtitles — AND must never hang. We already have
            # the exact narration text, so build captions straight from it (no model, no download).
            # Whisper ASR is a last resort only: it pulls a model from HuggingFace, which throttles
            # unauthenticated requests and can hang the render indefinitely at this step.
            log.warning("  [edit] premium captions failed (%s) — using script-text subtitles", exc)
            try:
                from utils.whisper_captions import subtitles_from_scenes
                audio_map = {a.scene_id: a for a in bundle.audio_assets}
                items = []
                for s in bundle.script.scenes:
                    a = audio_map.get(s.scene_id)
                    dur_ms = (a.duration_ms if a and getattr(a, "duration_ms", 0) else (s.duration_ms or 4000))
                    items.append(((s.narration or "").strip(), int(dur_ms)))
                cap_font = "Noto Sans Devanagari" if cap_lang in ("hindi", "hinglish") else "Arial"
                subtitles_from_scenes(items, sub_path, landscape=True, font=cap_font)
                subs_ready = sub_path.exists()
            except Exception as exc2:
                log.warning("  [edit] script-text subtitles failed (%s) — rendering without", exc2)

        if subs_ready:
            try:
                _box_captions_on_light(sub_path, bundle, silent_clips, self.FADE_DUR)
            except Exception as exc:
                log.warning("  [edit] light-scene caption boxes skipped (%s)", exc)

        # Step 8: burn subtitles (+ brand watermark) → final render. Neither a subtitle
        # failure nor a burn failure may lose the finished video.
        lang_suffix = f"_{bundle.language}" if bundle.language else ""
        burned = self._tmp / f"burned{lang_suffix}.mp4"
        try:
            burn_subtitles(pre_sub, sub_path if subs_ready else None, burned,
                           watermark=settings.WATERMARK_TEXT)
            log.info("  [edit] %s burned",
                     "subtitles + watermark" if subs_ready else "watermark (subtitles skipped)")
        except Exception as exc:
            log.warning("  [edit] burn step failed (%s) — saving un-burned video so the render still completes", exc)
            import shutil
            shutil.copy2(pre_sub, burned)

        # Step 9: hard-trim final output to exact narration audio length.
        # This eliminates any video overrun that BGM mixing or xfade padding can introduce
        # (e.g. a 13-min video with audio content at only 4:33 gets trimmed to 4:33).
        final = self._render_dir / f"final_render{lang_suffix}.mp4"
        narration_dur_s = probe_duration(narration_wav)
        burned_dur_s = probe_duration(burned)
        if burned_dur_s > narration_dur_s + 1.0:
            log.info("  [edit] trimming final from %.1fs to narration length %.1fs",
                     burned_dur_s, narration_dur_s)
            trim_video_to_duration(burned, int(narration_dur_s * 1000), final)
        else:
            import shutil
            shutil.move(str(burned), str(final))

        duration = probe_duration(final)
        log.info("Phase 4 done - %.1fs -> %s", duration, final.name)
        return RenderResult(final_video_path=final, duration_seconds=duration, subtitle_path=sub_path)

    # ── private ──────────────────────────────────────────────────────────────

    def _pad_audio_scenes(self, audio_assets: list, scenes: list) -> list:
        from utils.ffmpeg_helpers import pad_audio_to_duration
        dur_map = {s.scene_id: (s.duration_ms or 0) for s in scenes}
        paths = []
        for a in audio_assets:
            target = dur_map.get(a.scene_id, 0)
            if target > a.duration_ms + 50:
                padded = self._tmp / f"scene_{a.scene_id}_padded.wav"
                pad_audio_to_duration(a.path, target, padded)
                paths.append(padded)
            else:
                paths.append(a.path)
        return paths

    def _prepare_scene_clips(self, bundle: AssetBundle, fade_dur: float = 0.7) -> list[Path]:
        audio_map = {a.scene_id: a for a in bundle.audio_assets}
        visual_map = {v.scene_id: v for v in bundle.visual_assets}
        clips: list[Path] = []

        scenes = bundle.script.scenes
        fade_ms = int(fade_dur * 1000)

        for i, scene in enumerate(scenes):
            sid = scene.scene_id
            audio = audio_map.get(sid)
            visual = visual_map.get(sid)

            # Pad every clip except the last by the fade overlap so the xfade does
            # not consume narration-aligned time (keeps A/V in sync — see run()).
            is_last = (i == len(scenes) - 1)
            dur_ms = audio.duration_ms if audio else (scene.duration_ms or 4000)
            target_ms = dur_ms + (0 if is_last else fade_ms)

            # Raw source → silent normalised MP4. ANY failure here (corrupt clip,
            # missing asset, ffmpeg error) drops to an emergency text card so a single
            # bad scene can never crash the whole render.
            raw_norm = self._tmp / f"scene_{sid}_norm.mp4"
            trimmed = self._tmp / f"scene_{sid}_clip.mp4"
            try:
                if visual and visual.raw_video_path and visual.raw_video_path.exists():
                    normalize_clip(visual.raw_video_path, raw_norm)
                    trim_video_to_duration(raw_norm, target_ms, trimmed)
                elif visual and visual.keyframe_image_path and visual.keyframe_image_path.exists():
                    # Deterministic diagram/molecule/table → hold STATIC (no shimmer);
                    # everything else gets the cinematic Ken-Burns zoom.
                    if getattr(visual, "static", False):
                        still_image_to_video(visual.keyframe_image_path, target_ms, trimmed,
                                             pad="0xf7f9fc")
                    else:
                        image_to_video(visual.keyframe_image_path, target_ms, trimmed)
                else:
                    raise FileNotFoundError(f"no visual asset for scene {sid}")
            except Exception as exc:
                log.warning("  [edit] scene %d clip prep failed (%s) — emergency text card", sid, exc)
                trimmed = self._emergency_clip(scene, target_ms)

            # Pin a guaranteed-accurate formula/term graphic over this scene if the
            # script declared one (model-independent → never garbled like F=ma->f=a).
            # An overlay failure must never drop the scene — skip it and keep the clip.
            if getattr(scene, "overlay_text", None) and getattr(visual, "static", False):
                # an exact diagram (periodic table, molecule, worked solution, graph) carries its own
                # labels — a formula panel pinned top-centre covered its title / group numbers
                log.info("  [edit] scene %d: overlay skipped on deterministic diagram", sid)
            elif getattr(scene, "overlay_text", None):
                scene.overlay_text = _pretty_math(scene.overlay_text)
                ov_clip = self._tmp / f"scene_{sid}_overlay.mp4"
                done = False
                # Preferred: a HAND writes the formula onto the scene (VideoScribe look), placed in
                # the emptiest part of the frame. Deterministic → the maths on screen never garbles.
                if getattr(settings, "HANDWRITE_OVERLAYS", True) and not getattr(visual, "static", False):
                    try:
                        from utils import whiteboard as WB
                        if WB.handwrite_overlay(trimmed, ov_clip, lines=[scene.overlay_text]):
                            trimmed = ov_clip; done = True
                            log.info("  [edit] scene %d hand-overlay: %s", sid, scene.overlay_text)
                    except Exception as exc:
                        log.warning("  [edit] scene %d hand-overlay failed (%s) — static fallback", sid, exc)
                # Fallback: the static, guaranteed-accurate top-centre formula graphic.
                if not done:
                    try:
                        ov_png = self._render_overlay(scene.overlay_text)
                        overlay_image_on_video(trimmed, ov_png, ov_clip)
                        trimmed = ov_clip
                        log.info("  [edit] scene %d overlay: %s", sid, scene.overlay_text)
                    except Exception as exc:
                        log.warning("  [edit] scene %d overlay failed (%s) — skipping overlay", sid, exc)

            log.info("  [edit] scene %d prepared (%.2fs)", sid, target_ms / 1000)
            clips.append(trimmed)

        return clips

    def _emergency_clip(self, scene, target_ms: int) -> Path:
        """Last-resort scene visual: the narration rendered as a dark text card, turned
        into a clip. Guarantees every scene yields a valid clip for the concat even if
        its real visual is missing or ffmpeg choked on the source."""
        from PIL import Image, ImageDraw

        png = self._tmp / f"scene_{scene.scene_id}_emergency.png"
        dest = self._tmp / f"scene_{scene.scene_id}_emergency.mp4"
        try:
            W, H = 1920, 1080
            img = Image.new("RGB", (W, H), (10, 14, 28))
            draw = ImageDraw.Draw(img)
            text = (getattr(scene, "narration", "") or "").strip()
            font = self._overlay_font(58, text)
            words, lines, cur = text.split(), [], ""
            for w in words:
                trial = f"{cur} {w}".strip()
                if draw.textlength(trial, font=font) <= W - 360:
                    cur = trial
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            lines = lines[:6] or [" "]
            lh = int(font.size * 1.4)
            y = (H - lh * len(lines)) // 2
            for ln in lines:
                x = (W - draw.textlength(ln, font=font)) // 2
                draw.text((x, y), ln, font=font, fill=(235, 233, 245))
                y += lh
            img.save(str(png))
        except Exception:
            # even text rendering failed → plain solid frame, still a valid visual
            Image.new("RGB", (1920, 1080), (10, 14, 28)).save(str(png))
        image_to_video(png, target_ms, dest)
        return dest

    @staticmethod
    def _overlay_font(size: int, text: str = ""):
        """Pick a font that actually COVERS the text. Repo-bundled Montserrat for plain terms
        (brand look); matplotlib's bundled DejaVu for formulas — it covers π √ ² ₂ → × θ, which
        Liberation/Noto on the prod Docker image do NOT (so those render as tofu boxes). The old
        code tried system DejaVu first — absent on prod — then fell to Liberation → tofu. Never
        PIL's bitmap default."""
        import os
        from PIL import ImageFont
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mont = os.path.join(root, "assets", "fonts", "Montserrat-Bold.ttf")
        try:
            import matplotlib
            dejavu = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans-Bold.ttf")
        except Exception:
            dejavu = ""

        def covers(path):
            if not path or not os.path.exists(path):
                return False
            cm = _OVR_CMAP_CACHE.get(path)
            if cm is None:
                try:
                    from fontTools.ttLib import TTFont
                    cm = set(TTFont(path).getBestCmap().keys())
                except Exception:
                    cm = set()
                _OVR_CMAP_CACHE[path] = cm
            return bool(cm) and all(c.isspace() or ord(c) in cm for c in text)

        # plain text fully in Montserrat → use it; anything with symbols → DejaVu (covers them all)
        order = ([mont, dejavu] if (text and covers(mont)) else
                 [dejavu, mont, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"])
        for p in order:
            if p and os.path.exists(p):
                try:
                    return ImageFont.truetype(p, size)
                except Exception:
                    continue
        return ImageFont.load_default()

    def _render_overlay(self, text: str) -> Path:
        """Render the exact formula/term as a crisp top-center graphic (RGBA PNG).
        Full Unicode (subscripts ₂, arrows →) via a symbol-capable font — always
        pixel-perfect because it's drawn from the script text, not AI-generated."""
        from PIL import Image, ImageDraw

        W, H = 1920, 1080
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # shrink font until the text fits comfortably across the frame
        size = 72
        font = self._overlay_font(size, text)
        while draw.textlength(text, font=font) > W - 520 and size > 30:
            size -= 4
            font = self._overlay_font(size, text)

        bb = draw.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pad_x, pad_y = 56, 34
        panel_w, panel_h = tw + 2 * pad_x, th + 2 * pad_y
        x0 = (W - panel_w) // 2
        y0 = 70  # top band, clear of bottom subtitles

        # rounded translucent panel + accent border
        draw.rounded_rectangle([x0, y0, x0 + panel_w, y0 + panel_h], radius=22,
                               fill=(8, 12, 28, 205), outline=(79, 195, 247, 235), width=3)
        tx = x0 + pad_x - bb[0]
        ty = y0 + pad_y - bb[1]
        draw.text((tx + 2, ty + 2), text, font=font, fill=(0, 0, 0, 180))   # shadow
        draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))     # text

        dest = self._tmp / "_overlay.png"
        img.save(str(dest))
        return dest
