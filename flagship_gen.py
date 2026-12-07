"""
Flagship video generator — showcases the upgraded engine end to end:
  • subject-specific visual style pack (physics_intuition / biology_cinematic)
  • REAL Veo motion per scene (no still-slideshow)
  • pixel-perfect [[formula]] overlays that FADE IN (never pop/garble)
  • below-object labelled specimen cards (the NCERT "classification" scene)
  • smooth cross-dissolve transitions (cinematic, not PowerPoint cuts)
  • premium voice-synced captions + brand watermark

Run:  python flagship_gen.py <physics|maths|bio>
Out:  demo_output/FLAGSHIP_<subject>.mp4
"""
import sys, os, time, wave, subprocess, itertools
from pathlib import Path
sys.path.insert(0, "/home/kotes/dextora_micro_services")
from dotenv import load_dotenv; load_dotenv("/home/kotes/dextora_micro_services/.env")
from google import genai
from google.genai import types
from config import settings
from utils.image_gen import generate_image_png
from utils.labeled_card import render_labeled_card, parse_card_spec

ROOT = "/home/kotes/dextora_micro_services"
VEO = "veo-3.1-fast-generate-preview"
FADE = 0.6                       # cross-dissolve seconds
W, H = 1920, 1080

# round-robin over the whole key pool for resilience (persistent clients — do NOT
# recreate per call, httpx sessions get closed on GC otherwise)
_keys = settings.GEMINI_API_KEYS
_clients = [genai.Client(api_key=k) for k in _keys]
_cycle = itertools.cycle(_clients)
def client(): return next(_cycle)

# ── audio ────────────────────────────────────────────────────────────────────
def tts(text, dest, voice, directive):
    """Robust TTS: 6 attempts alternating DIRECTED / PLAIN across the key pool. Gemini TTS
    occasionally returns an empty response for a given (key, phrasing) — alternating the
    phrasing and rotating the key almost always recovers, so silence is virtually never used."""
    last = None
    for attempt in range(6):
        contents = f"{directive}:\n\n{text}" if attempt % 2 == 0 else text   # directed | plain
        try:
            r = client().models.generate_content(
                model=settings.GEMINI_TTS_MODEL, contents=contents,
                config=types.GenerateContentConfig(response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))))
            for cand in (r.candidates or []):
                for p in (getattr(getattr(cand, "content", None), "parts", None) or []):
                    d = getattr(getattr(p, "inline_data", None), "data", None)
                    if d:
                        with wave.open(dest, "wb") as wf:
                            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000); wf.writeframes(d)
                        return
        except Exception as e:
            last = e
        time.sleep(2 + attempt * 2)
    # last resort (extremely rare): proportional silence so the render still completes
    secs = max(2.0, len(text.split()) / 2.6)
    with wave.open(dest, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000)
        wf.writeframes(b"\x00\x00" * int(24000 * secs))
    print(f"  [tts] no audio after 6 retries — {secs:.1f}s silence ({str(last)[:50]})", flush=True)

def dur(p):
    return float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","csv=p=0",p], capture_output=True, text=True).stdout.strip() or 0)

# ── style prompts ────────────────────────────────────────────────────────────
def style_kf_prompt(style, scene_visual):
    s = settings.VISUAL_STYLE_PRESETS[style]
    return (f"RENDER STYLE: {s['medium']}\n\nSCENE: {scene_visual}\n\n"
            f"The ENTIRE image MUST be: {s['medium']}. Colour palette: {s['color_palette']}. "
            f"Lighting: {s['lighting']}. Depth: {s['lens']}. Texture: {s['texture']}. "
            f"Absolutely NOT: {s['negative_extra']}. NO text, NO letters, NO numbers, NO labels in the image.")

def veo_prompt(style, motion):
    s = settings.VISUAL_STYLE_PRESETS[style]
    return (f"{s['medium']}. Animate this scene while keeping its EXACT style, colours and composition — "
            f"do NOT add realism or change the art style. {motion}. {s['movement']}. Smooth eased motion, "
            f"subtle depth and glow. NO text, NO captions, NO watermark.")

# ── overlay (crisp [[formula]] graphic, faded in later) ──────────────────────
_MONT = "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf"
_DEJA = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def _font(size, bold=True):
    from PIL import ImageFont
    for p in (_MONT, _DEJA):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def _font_for(text, size):
    """Montserrat (stylish) when it covers every glyph, else DejaVu (full math/Greek
    coverage: √ ν ∝ → ² × ÷ …) so science overlays never show tofu boxes."""
    from PIL import ImageFont
    try:
        from fontTools.ttLib import TTFont
        cmap = TTFont(_MONT).getBestCmap()
        if all(ord(ch) in cmap or ch in " \t\n" for ch in text):
            return ImageFont.truetype(_MONT, size)
    except Exception:
        pass
    return ImageFont.truetype(_DEJA, size) if os.path.exists(_DEJA) else _font(size)

def render_overlay_png(text, dest):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    size = 84; f = _font_for(text, size)
    while d.textlength(text, font=f) > W - 520 and size > 34:
        size -= 4; f = _font_for(text, size)
    bb = d.textbbox((0, 0), text, font=f); tw, th = bb[2]-bb[0], bb[3]-bb[1]
    px, py = 60, 40; pw, ph = tw+2*px, th+2*py
    x0 = (W-pw)//2; y0 = 96
    d.rounded_rectangle([x0, y0, x0+pw, y0+ph], radius=26,
                        fill=(8, 12, 30, 210), outline=(93, 210, 255, 240), width=4)
    tx, ty = x0+px-bb[0], y0+py-bb[1]
    d.text((tx+2, ty+3), text, font=f, fill=(0, 0, 0, 170))
    d.text((tx, ty), text, font=f, fill=(255, 255, 255, 255))
    img.save(dest); return dest

# ── scene clip builders ──────────────────────────────────────────────────────
def veo_clip_to_scene(veo_mp4, target_s, overlay_text, dest, tmp):
    """Fit Veo to exactly target_s (time-stretch if narration is longer than the 8s
    Veo clip, so motion runs the whole scene — never a frozen slideshow tail), add a
    fade-in [[overlay]] if present -> normalized scene clip."""
    vd = dur(veo_mp4) or 8.0
    base = f"{tmp}/_trim.mp4"
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    if target_s > vd + 0.05:                      # need MORE than the clip has → slow it
        factor = min(target_s / vd, 1.8)          # gentle stretch, capped
        vf = f"setpts=PTS*{factor:.4f},{vf},fps=25"
    else:
        vf = f"{vf},fps=25"
    subprocess.run(["ffmpeg","-y","-i",veo_mp4,"-t",f"{target_s:.3f}",
        "-vf",vf,"-an","-c:v","libx264","-crf","16","-pix_fmt","yuv420p",base], capture_output=True)
    if not overlay_text:
        os.replace(base, dest); return dest
    ov = render_overlay_png(overlay_text, f"{tmp}/_ov.png")
    subprocess.run(["ffmpeg","-y","-i",base,"-loop","1","-i",ov,"-filter_complex",
        f"[1:v]format=rgba,fade=t=in:st=0.25:d=0.55:alpha=1[o];[0:v][o]overlay=0:0:format=auto:shortest=1[v]",
        "-map","[v]","-t",f"{target_s:.3f}","-c:v","libx264","-crf","16","-pix_fmt","yuv420p",dest],
        capture_output=True)
    return dest

def card_to_scene(card_png, target_s, dest):
    """Slow, subtle push-in on a labelled card (keeps labels crisp, feels alive)."""
    frames = max(1, int(target_s*25))
    subprocess.run(["ffmpeg","-y","-loop","1","-i",card_png,
        "-vf",(f"scale=2400:-1,zoompan=z='min(zoom+0.00035,1.06)':d={frames}:"
               f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=25,setsar=1"),
        "-t",f"{target_s:.3f}","-c:v","libx264","-crf","16","-pix_fmt","yuv420p",dest],
        capture_output=True)
    return dest

def still_scene(png, target_s, dest, pad="0x0a0e1c"):
    """100% STATIC hold — identical pixels every frame (NO zoom, NO pan, NO fade), so fine
    lines/text/diagrams can never shimmer or vibrate. Use for all deterministic scenes."""
    subprocess.run(["ffmpeg","-y","-loop","1","-i",png,"-t",f"{target_s:.3f}",
        "-vf",(f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
               f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={pad},setsar=1,fps=25"),
        "-r","25","-fps_mode","cfr","-c:v","libx264","-preset","medium","-qp","0",
        "-x264-params","keyint=1:scenecut=0","-pix_fmt","yuv420p","-tune","stillimage",dest],
        capture_output=True)
    return dest

def xfade_concat(scene_clips, narr_durs, out, tmp):
    """Cross-dissolve chain. offset_i = cumulative narration duration before scene i."""
    if len(scene_clips) == 1:
        os.replace(scene_clips[0], out); return out
    cur = scene_clips[0]
    cum = narr_durs[0]
    for i in range(1, len(scene_clips)):
        nxt = f"{tmp}/_xf_{i}.mp4"
        acc = dur(cur)
        off = min(cum, acc - FADE - 0.02)         # never place the fade past the stream end
        r = subprocess.run(["ffmpeg","-y","-i",cur,"-i",scene_clips[i],"-filter_complex",
            f"[0:v][1:v]xfade=transition=fade:duration={FADE}:offset={off:.3f},format=yuv420p[v]",
            "-map","[v]","-c:v","libx264","-crf","16","-pix_fmt","yuv420p",nxt], capture_output=True, text=True)
        if not os.path.exists(nxt) or dur(nxt) < acc - 0.5:
            print(f"    xfade {i} WARN off={off:.2f} acc={acc:.2f} -> {r.stderr[-300:]}", flush=True)
        cur = nxt; cum += narr_durs[i]
    os.replace(cur, out); return out

# ══ MAIN ══════════════════════════════════════════════════════════════════════
def build(cfg):
    subj = cfg["key"]; style = cfg["style"]
    tmp = f"/tmp/flag_{subj}"; os.makedirs(tmp, exist_ok=True)
    scenes = cfg["scenes"]
    print(f"[{subj}] {len(scenes)} scenes, style={style}", flush=True)

    # 1) keyframes / cards + narration; submit Veo (parallel)
    veo_ops = {}
    narr_wavs = []; narr_durs = []
    for i, sc in enumerate(scenes):
        au = f"{tmp}/au_{i}.wav"
        tts(sc["narr"], au, cfg["voice"], cfg["directive"])
        d = dur(au); narr_wavs.append(au); narr_durs.append(d)
        print(f"  [{subj}] scene {i} narration {d:.1f}s", flush=True)
        if sc.get("card"):
            spec = parse_card_spec(sc["card"])
            def gen_png(prompt, aspect="1:1"):
                return generate_image_png(client(), settings.GEMINI_IMAGE_MODEL, prompt, aspect)
            render_labeled_card(spec["header"], spec["items"], gen_png,
                                Path(f"{tmp}/card_{i}.png"),
                                style=settings.VISUAL_STYLE_PRESETS[style], W=W, H=H)
            print(f"  [{subj}] scene {i} labelled card ({len(spec['items'])} items)", flush=True)
        else:
            kf = f"{tmp}/kf_{i}.png"
            open(kf,"wb").write(generate_image_png(client(), settings.GEMINI_IMAGE_MODEL,
                                                   style_kf_prompt(style, sc["visual"]), "16:9"))
            img = types.Image(image_bytes=open(kf,"rb").read(), mime_type="image/png")
            vp = veo_prompt(style, sc["motion"])
            cl = client()
            op = cl.models.generate_videos(model=VEO, prompt=vp, image=img,
                config=types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=8, number_of_videos=1))
            veo_ops[i] = (op, cl, img, vp)   # keep img+prompt so we can retry a transient failure
            print(f"  [{subj}] scene {i} keyframe + Veo submitted", flush=True)

    def _veo_cfg():
        return types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=8, number_of_videos=1)
    def _await(op, cl):
        t0 = time.time()
        while not op.done and time.time()-t0 < 360:
            time.sleep(6); op = cl.operations.get(op)
        return op

    # 2) poll Veo + download (one retry on transient failure so flagship keeps its motion)
    veo_mp4 = {}
    for i, (op, cl, img, vp) in veo_ops.items():
        op = _await(op, cl)
        if getattr(op,"error",None) or not (op.response and op.response.generated_videos):
            print(f"  [{subj}] scene {i} VEO failed — retrying once", flush=True)
            cl = client()
            op = _await(cl.models.generate_videos(model=VEO, prompt=vp, image=img, config=_veo_cfg()), cl)
        if getattr(op,"error",None) or not (op.response and op.response.generated_videos):
            print(f"  [{subj}] scene {i} VEO FAILED (twice): {getattr(op,'error',None)}", flush=True); continue
        vb = cl.files.download(file=op.response.generated_videos[0])
        veo_mp4[i] = f"{tmp}/veo_{i}.mp4"; open(veo_mp4[i],"wb").write(vb)
        print(f"  [{subj}] scene {i} Veo done", flush=True)

    # 3) build normalized scene clips (pad non-last by FADE so xfade keeps A/V sync)
    scene_clips = []
    for i, sc in enumerate(scenes):
        is_last = (i == len(scenes)-1)
        target = narr_durs[i] + (0 if is_last else FADE)
        dest = f"{tmp}/scene_{i}.mp4"
        if sc.get("card"):
            card_to_scene(f"{tmp}/card_{i}.png", target, dest)
        elif i in veo_mp4:
            veo_clip_to_scene(veo_mp4[i], target, sc.get("overlay"), dest, tmp)
        else:  # veo failed -> ken-burns the keyframe so the render still completes
            card_to_scene(f"{tmp}/kf_{i}.png", target, dest)
        scene_clips.append(dest)
        print(f"  [{subj}] scene {i} clip built ({target:.1f}s){' +overlay' if sc.get('overlay') else ''}", flush=True)

    # 4) cross-dissolve concat + audio
    video = f"{tmp}/video.mp4"; xfade_concat(scene_clips, narr_durs, video, tmp)
    alist = f"{tmp}/a.txt"
    with open(alist,"w") as f:
        for au in narr_wavs: f.write(f"file '{au}'\n")
    audio = f"{tmp}/audio.wav"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",alist,"-c:a","pcm_s16le",audio], capture_output=True)

    # 5) premium captions (English) + burn + watermark
    from utils.premium_captions import premium_captions
    subs = f"{tmp}/subs.ass"
    full = " ".join(sc["narr"] for sc in scenes)
    try:
        premium_captions(Path(audio), Path(subs), full, video_lang="en", landscape=True)
        cap_ok = os.path.exists(subs)
    except Exception as e:
        print(f"  [{subj}] captions failed: {e}", flush=True); cap_ok = False

    out = f"{ROOT}/demo_output/FLAGSHIP_{subj}.mp4"
    vf = []
    if cap_ok: vf.append(f"subtitles={subs}")
    vf.append(f"drawtext=text='{settings.WATERMARK_TEXT}':fontcolor=white@0.55:fontsize=34:"
              f"x=w-tw-40:y=40:font=Montserrat")
    subprocess.run(["ffmpeg","-y","-i",video,"-i",audio,
        "-filter_complex", f"[0:v]{','.join(vf)}[v]", "-map","[v]","-map","1:a",
        "-c:v","libx264","-crf","18","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-shortest", out],
        capture_output=True)
    print(f"[{subj}] DONE -> {out}  ({dur(out):.1f}s)", flush=True)
    return out

# ══ SUBJECT CONFIGS ═══════════════════════════════════════════════════════════
PHYS_VOICE, PHYS_DIR = "Charon", "Speak as a warm, precise, curious physics explainer — calm measured pace, clear articulation, 3Blue1Brown energy, thoughtful and confident"
BIO_VOICE, BIO_DIR   = "Puck", "Speak as a warm, wondering science storyteller — curious and engaging, Kurzgesagt and TED-Ed energy, natural human pace"

CONFIGS = {
  "physics": {
    "key":"physics","style":"physics_intuition","voice":PHYS_VOICE,"directive":PHYS_DIR,
    "scenes":[
      {"narr":"Push an empty cart, it rolls away. Push a loaded truck the same way — it barely moves.",
       "visual":"a glowing simple cart and a heavy truck side by side on a dark stage, an identical white push-arrow behind each",
       "motion":"identical push arrows appear behind both; the light cart accelerates away quickly while the heavy truck only creeps forward"},
      {"narr":"The heavier the object, the harder it is to change its motion. We call that resistance mass.",
       "visual":"two glowing spheres on a dark background, one small and one large, each with an identical force arrow pushing it",
       "motion":"the small sphere zips off fast, the large sphere drifts slowly; a soft label glow pulses on the large one"},
      {"narr":"That link has a name. Force equals mass times acceleration.",
       "visual":"a clean dark stage with three glowing elements — a force arrow, a mass block, and an acceleration arrow — arranged in a row",
       "motion":"the three glowing elements ease into place one by one and gently pulse",
       "overlay":"F = ma"},
      {"narr":"More force means more acceleration. More mass means less. It is a simple balance.",
       "visual":"a glowing horizontal bar for force growing, driving an acceleration arrow longer; then a mass bar growing, shrinking the arrow",
       "motion":"the force bar grows and the acceleration arrow extends; then the mass bar grows and the arrow shortens, smooth eased motion",
       "overlay":"a = F / m"},
      {"narr":"Try it. A ten newton push on a five kilogram box gives two meters per second squared.",
       "visual":"a glowing box on a horizontal line on a dark stage, a labelled force arrow pushing it, a motion trail behind",
       "motion":"the force arrow pushes, the box accelerates along the line leaving a glowing motion trail",
       "overlay":"a = 10 N ÷ 5 kg = 2 m/s²"},
      {"narr":"Heavy resists, force persuades. F equals m a — the rule behind every single motion.",
       "visual":"a triumphant clean dark stage, small cart and truck icons orbiting a glowing central space",
       "motion":"the small icons gently orbit and settle, a soft radial glow blooms outward",
       "overlay":"F = ma"},
    ]},
  "maths": {
    "key":"maths","style":"physics_intuition","voice":PHYS_VOICE,"directive":PHYS_DIR,
    "scenes":[
      {"narr":"A ladder leans against a wall. How long must it be to reach the window?",
       "visual":"a glowing right-angled triangle formed by a wall, the ground, and a leaning ladder on a dark stage, the right angle marked",
       "motion":"the wall, ground and ladder draw themselves in as glowing lines, the right-angle square marker fades in"},
      {"narr":"Draw a square on each side of a right triangle. Something magical connects their areas.",
       "visual":"a right triangle on a dark stage with a coloured square built outward on each of its three sides, blue and yellow on the legs, green on the longest side",
       "motion":"a coloured square grows outward from each side one at a time, gently glowing"},
      {"narr":"The two smaller squares together exactly equal the biggest one.",
       "visual":"the two smaller coloured squares glowing, their areas flowing as particles into the large square on the longest side",
       "motion":"glowing particles flow from the two small squares and fill the large square until it is complete",
       "overlay":"a² + b² = c²"},
      {"narr":"Legs of three and four. Square them to get nine and sixteen.",
       "visual":"a right triangle with legs clearly of length three and four on a dark stage, a small square of area nine on one leg and sixteen on the other",
       "motion":"the two leg squares fill in and softly pulse, one after the other",
       "overlay":"3² + 4² = 9 + 16 = 25"},
      {"narr":"Their sum is twenty five. The square root of twenty five is five. The ladder is five.",
       "visual":"the completed triangle with the longest side glowing brightly, a large square of area twenty five on it",
       "motion":"the large square condenses along the hypotenuse which lights up brightly, resolving the length",
       "overlay":"c = √25 = 5"},
      {"narr":"Square the legs, add, take the root. That is Pythagoras — forever.",
       "visual":"a clean triumphant dark stage with a single glowing right triangle centered, soft radial glow",
       "motion":"the triangle gently pulses and a soft glow blooms outward",
       "overlay":"a² + b² = c²"},
    ]},
  "bio": {
    "key":"bio","style":"biology_cinematic","voice":BIO_VOICE,"directive":BIO_DIR,
    "scenes":[
      {"narr":"Right now, a silent war is raging inside your body.",
       "visual":"a dramatic cinematic wide shot inside the bloodstream, a glowing blue immune cell facing a menacing spiky virus, warm biological haze, bokeh particles",
       "motion":"slow cinematic push-in toward the immune cell, particles drifting, gentle depth parallax"},
      {"narr":"A virus breaks in and hijacks your cells to copy itself.",
       "visual":"a spiky virus particle docking onto a host cell and releasing glowing genetic material inside, ominous teal and purple glow",
       "motion":"the virus drifts in and docks, a pulse of glowing genetic material releases into the cell"},
      {"narr":"Meet your defenders — three white blood cells, each with a different job.",
       "card":"{{card: White Blood Cells | a single neutrophil immune cell, multi-lobed purple nucleus, pale granular body :: Neutrophil | a single macrophage immune cell with reaching pseudopod arms, warm amber body :: Macrophage | a single round lymphocyte immune cell, large dark blue-purple nucleus, thin cyan rim :: Lymphocyte }}"},
      {"narr":"Macrophages swallow invaders whole. Lymphocytes remember them forever.",
       "visual":"a large glowing macrophage engulfing a spiky virus with a flowing membrane, and nearby a lymphocyte with a soft memory glow, warm light",
       "motion":"the macrophage reaches out and engulfs the virus, membrane flowing; the lymphocyte pulses with a soft memory glow"},
      {"narr":"Antibodies tag the enemy, marking every invader for destruction.",
       "visual":"many small Y-shaped antibodies latching onto spiky viruses, glowing green tags, deep blue plasma with floating particles and depth of field",
       "motion":"antibodies drift in and clip onto the viruses one by one with a gentle floating motion"},
      {"narr":"Every day, your immune system wins millions of these battles — silently.",
       "visual":"a triumphant wide shot of many glowing healthy immune cells patrolling a calm bright bloodstream, hopeful warm light, clean and premium",
       "motion":"a slow majestic drift across the patrolling immune cells, serene parallax, light blooming"},
    ]},
}

if __name__ == "__main__":
    key = sys.argv[1] if len(sys.argv) > 1 else "physics"
    build(CONFIGS[key])
