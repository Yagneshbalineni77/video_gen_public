"""
Property Walkthrough — real-estate listing photos → one cinematic tour video.

Pipeline (no script/narration; photos ARE the content):
  1. classify each uploaded photo into a room type (Gemini vision)
  2. order rooms into a natural tour (exterior → living → kitchen → beds → yard)
  3. animate each photo with a camera move MATCHED to the room (Veo 3.1 image-to-video)
  4. add an intro title card (address/price/beds) + per-room lower-thirds + outro card
  5. stitch with smooth transitions, mix background music, watermark
  6. output a 16:9 master (+ a 9:16 social cut)

This reuses the same Veo engine + ffmpeg helpers as the main pipeline; the value is
the per-room camera-move mapping and the stitched, branded result.
"""
from __future__ import annotations

import io
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from google import genai
from google.genai import types

from config import settings
from utils.ffmpeg_helpers import (
    concat_video_xfade, image_to_video, mix_bgm, normalize_clip,
    overlay_image_on_video, probe_duration, run_ffmpeg,
)

log = logging.getLogger(__name__)

# Camera move per room type — the core "walkthrough" insight: each room reads like
# a purposeful shot a real videographer would pick.
ROOM_MOVES: dict[str, str] = {
    # homes
    "exterior": "cinematic aerial drone approach gliding toward the front of the building, slow smooth descent",
    "living":   "smooth steadicam push-in and gentle orbit through the living room, revealing the space",
    "kitchen":  "slow steadicam glide along the kitchen counters and island, subtle push-in",
    "dining":   "smooth cinematic glide around the dining area, gentle reveal",
    "bedroom":  "gentle slow push-in floating into the bedroom, soft and airy",
    "bathroom": "slow elegant push-in across the bathroom, spa-like calm",
    "hall":     "smooth steadicam walk down the hallway, leading the eye forward",
    "backyard": "rising crane reveal lifting over the outdoor space and garden",
    "office":   "slow push-in revealing the office workspace",
    # hotels / hospitality
    "lobby":      "grand slow steadicam glide through the hotel lobby, sweeping reveal",
    "reception":  "smooth steadicam approach toward the reception desk",
    "pool":       "cinematic rising reveal gliding over the swimming pool and deck",
    "restaurant": "elegant steadicam glide through the restaurant, warm ambient reveal",
    "spa":        "serene slow push-in across the spa, calm and luxurious",
    "gym":        "smooth steadicam glide through the fitness centre",
    "view":       "slow rising reveal of the scenic view from the balcony",
    "other":      "smooth cinematic push-in slowly revealing the space",
}
# Order into a natural tour (works for homes AND hotels).
ROOM_ORDER = ["exterior", "lobby", "reception", "hall", "living", "view", "dining",
              "restaurant", "kitchen", "office", "bedroom", "bathroom", "spa", "gym",
              "pool", "backyard", "other"]
ROOM_LABEL = {"exterior": "Welcome", "living": "Living Space", "kitchen": "Kitchen",
              "dining": "Dining Area", "bedroom": "Bedroom", "bathroom": "Bathroom",
              "hall": "Entryway", "backyard": "Outdoor Space", "office": "Workspace",
              "lobby": "Lobby", "reception": "Reception", "pool": "Swimming Pool",
              "restaurant": "Restaurant", "spa": "Spa", "gym": "Fitness Centre",
              "view": "The View", "other": "Feature"}


class WalkthroughFactory:
    def __init__(self) -> None:
        self._clients = [genai.Client(api_key=k) for k in settings.GEMINI_API_KEYS]
        self._i = 0

    def _client(self):
        c = self._clients[self._i % len(self._clients)]
        self._i += 1
        return c

    # ── room classification ──────────────────────────────────────────────────
    def _classify(self, img_bytes: bytes) -> str:
        """Gemini vision → one room-type keyword."""
        try:
            part = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
            resp = self._client().models.generate_content(
                model=settings.GEMINI_SCRIPT_MODEL,
                contents=[part,
                          "Classify this property/hotel photo into ONE word from: exterior, lobby, reception, "
                          "hall, living, view, dining, restaurant, kitchen, office, bedroom, bathroom, spa, "
                          "gym, pool, backyard, other. Reply with only the word."],
            )
            w = (resp.text or "").strip().lower().split()[0].strip(".,")
            return w if w in ROOM_MOVES else "other"
        except Exception as exc:
            log.warning("  [walkthrough] classify failed (%s) — 'other'", exc)
            return "other"

    # ── per-room Veo image-to-video ──────────────────────────────────────────
    def _animate(self, img_bytes: bytes, room: str, dest: Path) -> Path | None:
        if dest.exists():
            return dest
        move = ROOM_MOVES.get(room, ROOM_MOVES["other"])
        prompt = (
            f"Cinematic real-estate walkthrough video. {move}. Photorealistic; keep the EXACT room, "
            f"furniture, finishes and lighting from the image unchanged — do not add or remove objects, "
            f"no people, no text or captions. Premium property tour, smooth stabilized motion."
        )
        start = types.Image(image_bytes=img_bytes, mime_type="image/png")
        try:
            client = self._client()
            op = client.models.generate_videos(
                model=settings.VEO_REFERENCE_MODEL, prompt=prompt, image=start,
                config=types.GenerateVideosConfig(aspect_ratio="16:9", number_of_videos=1))
            t = time.time()
            for _ in range(120):
                op = client.operations.get(op)
                if op.done:
                    break
                time.sleep(5)
            if not (op.done and op.response and op.response.generated_videos):
                log.warning("  [walkthrough] %s: no video (%s)", room, getattr(op, "error", "blocked"))
                return None
            client.files.download(file=op.response.generated_videos[0].video)
            op.response.generated_videos[0].video.save(str(dest))
            log.info("  [walkthrough] %s clip done in %.0fs", room, time.time() - t)
            return dest
        except Exception as exc:
            log.warning("  [walkthrough] %s animate failed (%s)", room, exc)
            return None

    # ── title cards + lower-thirds (PIL) ─────────────────────────────────────
    @staticmethod
    def _font(size: int, bold: bool = True):
        from PIL import ImageFont
        names = ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
        for n in names:
            for base in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/"):
                try:
                    return ImageFont.truetype(base + n, size)
                except Exception:
                    continue
        return ImageFont.load_default()

    def _card_png(self, lines: list[tuple[str, int]], dest: Path, accent: str = "#d8f24e") -> Path:
        """Elegant full-frame dark title card. lines = [(text, fontsize), ...]."""
        from PIL import Image, ImageDraw
        W, H = 1920, 1080
        img = Image.new("RGB", (W, H), (14, 14, 18))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, 6], fill=accent)               # top accent bar
        d.rectangle([0, H - 6, W, H], fill=accent)
        total = sum(fs for _, fs in lines) + 26 * (len(lines) - 1)
        y = (H - total) // 2
        for text, fs in lines:
            f = self._font(fs)
            w = d.textlength(text, font=f)
            d.text(((W - w) // 2, y), text, font=f, fill=(244, 243, 239))
            y += fs + 26
        img.save(str(dest))
        return dest

    def _hero_card(self, photo_bytes: bytes, lines: list, dest: Path, center: bool = False,
                   accent=(216, 242, 78)) -> Path:
        """Cinematic title card OVER the property's hero photo: the photo, a soft dark
        gradient for legibility, an accent tick, and the title text. image_to_video
        then gives it a slow Ken Burns push for a premium open/close."""
        from PIL import Image, ImageDraw
        W, H = 1920, 1080
        base = Image.open(io.BytesIO(photo_bytes)).convert("RGB").resize((W, H), Image.LANCZOS).convert("RGBA")
        # vertical dark gradient (stronger at the bottom where the text sits)
        grad = Image.new("L", (1, H))
        for y in range(H):
            grad.putpixel((0, y), int(60 + 150 * (y / H)))
        shade = Image.new("RGBA", (W, H), (8, 9, 12, 255))
        shade.putalpha(grad.resize((W, H)))
        base.alpha_composite(shade)
        d = ImageDraw.Draw(base)
        margin = 120
        maxw = W - 2 * margin
        # auto-shrink each line's font so nothing gets cut off at the frame edge
        fitted = []
        for text, fs in lines:
            f = self._font(fs)
            while d.textlength(text, font=f) > maxw and fs > 22:
                fs -= 3; f = self._font(fs)
            fitted.append((text, f, fs))
        block = sum(fs for _, _, fs in fitted) + 20 * (len(fitted) - 1)
        if center:
            y = (H - block) // 2
            for text, f, fs in fitted:
                tw = d.textlength(text, font=f)
                d.text(((W - tw) // 2, y), text, font=f, fill=(244, 243, 239, 255)); y += fs + 20
            d.rectangle([(W - 90) // 2, y + 8, (W + 90) // 2, y + 14], fill=accent + (255,))
        else:
            y = H - block - 120
            d.rectangle([margin, y - 26, margin + 90, y - 18], fill=accent + (255,))  # accent tick
            for text, f, fs in fitted:
                d.text((margin, y), text, font=f, fill=(244, 243, 239, 255)); y += fs + 20
        base.convert("RGB").save(str(dest))
        return dest

    def _lower_third(self, label: str, dest: Path, accent=(216, 242, 78)) -> Path:
        """Transparent PNG: a room label as a bottom-left chip."""
        from PIL import Image, ImageDraw
        W, H = 1920, 1080
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        f = self._font(52)
        tw = d.textlength(label, font=f)
        x0, y0 = 90, H - 190
        d.rounded_rectangle([x0, y0, x0 + tw + 70, y0 + 82], radius=12, fill=(14, 14, 18, 220))
        d.rectangle([x0, y0, x0 + 8, y0 + 82], fill=accent + (255,))
        d.text((x0 + 30, y0 + 14), label, font=f, fill=(244, 243, 239, 255))
        img.save(str(dest))
        return dest

    # ── main ─────────────────────────────────────────────────────────────────
    def run(self, photo_paths: list[Path], details: dict, out_dir: Path) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        clips_dir = out_dir / "_clips"; clips_dir.mkdir(exist_ok=True)
        log.info("Walkthrough — %d photos", len(photo_paths))

        # 1. load + normalise (trim baked-in borders, fill-crop to clean 16:9) + classify.
        # Real listing photos arrive in every aspect ratio and sometimes with white
        # margins — normalising here avoids letterbox/border artifacts in the clips.
        def _load(p: Path) -> bytes:
            from PIL import Image, ImageChops
            im = Image.open(p).convert("RGB")
            # trim a uniform border matching the corner colour (white/black margins)
            bg = Image.new("RGB", im.size, im.getpixel((0, 0)))
            bbox = ImageChops.difference(im, bg).getbbox()
            if bbox:
                im = im.crop(bbox)
            # centre fill-crop to 16:9, then to 1920x1080
            W, H = im.size
            if W / H > 16 / 9:
                nw = int(H * 16 / 9); x = (W - nw) // 2; im = im.crop((x, 0, x + nw, H))
            else:
                nh = int(W * 9 / 16); y = (H - nh) // 2; im = im.crop((0, y, W, y + nh))
            im = im.resize((1920, 1080), Image.LANCZOS)
            buf = io.BytesIO(); im.save(buf, format="PNG")
            return buf.getvalue()
        blobs = [_load(p) for p in photo_paths]
        with ThreadPoolExecutor(max_workers=min(8, len(blobs))) as ex:
            rooms = list(ex.map(self._classify, blobs))
        tagged = list(zip(photo_paths, blobs, rooms))
        log.info("  [walkthrough] rooms: %s", [r for _, _, r in tagged])

        # 2. order into a natural tour
        tagged.sort(key=lambda t: ROOM_ORDER.index(t[2]) if t[2] in ROOM_ORDER else len(ROOM_ORDER))

        # Number duplicate room types so labels read "Bedroom 1 / Bedroom 2",
        # "Bathroom 1 / 2" — handles properties with several of the same room.
        counts: dict[str, int] = {}
        for _, _, r in tagged:
            counts[r] = counts.get(r, 0) + 1
        # Non-room greeting/feature types aren't numbered (no "Welcome 2").
        NO_NUMBER = {"exterior", "pool", "view", "backyard", "lobby", "reception"}
        seen: dict[str, int] = {}
        items = []
        for path, blob, room in tagged:
            base = ROOM_LABEL.get(room, "Feature")
            seen[room] = seen.get(room, 0) + 1
            if room == "exterior":
                label = "Welcome" if seen[room] == 1 else "The Exterior"
            elif counts.get(room, 0) > 1 and room not in NO_NUMBER:
                label = f"{base} {seen[room]}"
            else:
                label = base
            items.append((path, blob, room, label))
        log.info("  [walkthrough] tour: %s", [lbl for _, _, _, lbl in items])

        # 3. animate each (parallel, capped)
        def _one(idx_item):
            i, (path, blob, room, label) = idx_item
            raw = clips_dir / f"{i:02d}_{room}.mp4"
            clip = self._animate(blob, room, raw)
            if not clip:
                return None
            norm = clips_dir / f"{i:02d}_{room}_n.mp4"
            normalize_clip(clip, norm)
            # burn the (numbered) room label lower-third
            lt = clips_dir / f"{i:02d}_lt.png"
            self._lower_third(label, lt)
            labeled = clips_dir / f"{i:02d}_lbl.mp4"
            try:
                overlay_image_on_video(norm, lt, labeled)
                return labeled
            except Exception:
                return norm
        workers = max(1, settings.VEO_CONCURRENCY)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            room_clips = [c for c in ex.map(_one, enumerate(items)) if c]
        if not room_clips:
            raise RuntimeError("walkthrough: no room clips generated")

        # 4. intro over the hero (facade) photo + an elegant outro card → short clips
        seq: list[Path] = []
        addr = details.get("address", "Property Tour")
        price = details.get("price", "")
        specs = details.get("specs", "")   # e.g. "4 Bed · 3 Bath · 2,400 sqft"
        agent = details.get("agent", "")
        # hero = the exterior/facade shot (fallback: the first photo) → cinematic title over it
        hero_blob = next((b for _, b, r, _ in items if r == "exterior"), items[0][1])
        intro_png = self._hero_card(
            hero_blob,
            [(addr, 74)] + ([(price, 100)] if price else []) + ([(specs, 44)] if specs else []),
            out_dir / "_intro.png")
        intro_clip = clips_dir / "00_intro.mp4"; image_to_video(intro_png, 3600, intro_clip)
        seq.append(intro_clip)
        seq.extend(room_clips)
        # outro over a darkened interior (living/first) so it feels like part of the film
        outro_blob = next((b for _, b, r, _ in items if r in ("living", "lobby")), items[-1][1])
        outro_png = self._hero_card(
            outro_blob,
            [("Book a viewing", 66)] + ([(agent, 48)] if agent else []) + [("Dextora Stays", 38)],
            out_dir / "_outro.png", center=True)
        outro_clip = clips_dir / "99_outro.mp4"; image_to_video(outro_png, 2800, outro_clip)
        seq.append(outro_clip)

        # 5. stitch with smooth transitions — no cinematic grade/vignette so the
        # property stays bright and true-to-life (a vignette reads as a dark frame).
        stitched = out_dir / "_stitched.mp4"
        concat_video_xfade(seq, stitched, fade_dur=0.6, grade=False)

        # 6. background music — add the track directly as the audio bed with a soft
        # tail fade (the video has no narration, so we don't duck; just lay it under).
        # LOOP the music (-stream_loop -1) so it covers the FULL video: the track is
        # shorter than most tours, and without looping -shortest would truncate the
        # video to the music length (dropping the final rooms + outro).
        master = out_dir / "walkthrough.mp4"
        bgm = self._pick_bgm()
        added = False
        if bgm:
            try:
                sdur = probe_duration(stitched)
                fout = max(0.0, sdur - 3.2)
                run_ffmpeg(["-i", str(stitched), "-stream_loop", "-1", "-i", str(bgm),
                            "-filter_complex", f"[1:a]loudnorm=I=-15:TP=-1.5,afade=t=out:st={fout:.2f}:d=3.2[a]",
                            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "192k", "-shortest", str(master)], desc="add bgm")
                added = True
            except Exception as exc:
                log.warning("  [walkthrough] bgm add failed (%s) — no music", exc)
        if not added:
            import shutil; shutil.move(str(stitched), str(master))

        # 7. 9:16 social cut (centre-crop the 16:9 master, keep the music)
        social = out_dir / "walkthrough_9x16.mp4"
        try:
            run_ffmpeg(["-i", str(master), "-vf", "crop=ih*9/16:ih,scale=1080:1920",
                        "-c:a", "copy", str(social)], desc="9:16 social cut")
        except Exception as exc:
            log.warning("  [walkthrough] 9:16 cut failed (%s)", exc); social = None

        dur = probe_duration(master)
        log.info("Walkthrough done — %.1fs, %d rooms -> %s", dur, len(room_clips), master.name)
        return {"master": master, "social": social, "duration": dur, "rooms": len(room_clips)}

    @staticmethod
    def _pick_bgm() -> Path | None:
        d = settings.BGM_DIR
        if not d.exists():
            return None
        tracks = list(d.glob("*.mp3")) + list(d.glob("*.wav"))
        if not tracks:
            return None
        import random
        return random.choice(tracks)
