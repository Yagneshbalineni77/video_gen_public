"""
Hybrid chemistry flagship — proves the INTELLIGENT routing:

  scene type "veo"    → cinematic Veo motion (hooks, energy, concepts)   [may hallucinate art, that's fine]
  scene type "rxn"    → RDKit reaction (exact structures + arrow)         [never hallucinates]
  scene type "mol3d"  → rotating 3D molecule (RDKit conformer)            [never hallucinates]
  scene type "ptable" → perfect 118-element periodic table                [never hallucinates]
  scene type "mol"    → labelled molecule card                            [never hallucinates]
  + [[ ]] overlays pin the exact balanced equation on any scene.

The rule: if a beat needs EXACT chemistry → deterministic engine; if it's cinematic/
conceptual → Veo. We keep Veo's beauty AND get chemical truth.

Run:  python chemistry_flagship.py     Out: demo_output/FLAGSHIP_chemistry.mp4
"""
import sys, os, time, subprocess
from pathlib import Path
sys.path.insert(0, "/home/kotes/dextora_micro_services")

import flagship_gen as fg   # reuse client pool, tts, veo prompt, overlay, xfade, ken-burns
from flagship_gen import client, tts, dur, style_kf_prompt, veo_prompt, render_overlay_png, \
                         still_scene, xfade_concat, FADE, W, H
from google.genai import types
from config import settings
from utils import molecule_render as MR
from utils import periodic_table as PT

STYLE = "chemistry_molecular"
VOICE = "Charon"
DIRECTIVE = ("Speak as a warm, curious chemistry explainer — clear and wondering, precise "
             "but never dry, TED-Ed energy, natural pace")
VEO = "veo-3.1-fast-generate-preview"

SCENES = [
  {"type": "veo",
   "narr": "Mix a strong acid with a strong base, and the danger cancels into something you eat.",
   "visual": "two beakers on a dark lab bench, one glowing acidic amber and one glowing blue base, being poured together with a soft flash and swirling reaction, cinematic",
   "motion": "the two liquids pour together and swirl, a soft flash blooms as they react, steam curling up"},
  {"type": "rxn",
   "narr": "Hydrochloric acid plus sodium hydroxide gives common salt and pure water.",
   "reaction": "{{rxn: HCl + NaOH >> NaCl + H2O}}", "header": "Neutralisation",
   "overlay": "HCl + NaOH → NaCl + H₂O"},
  {"type": "veo",
   "narr": "The real action is tiny: a hydrogen ion meets a hydroxide ion and becomes water.",
   "visual": "a glowing red hydrogen ion and a glowing blue hydroxide ion drifting toward each other on a dark stage, merging into a single glowing water molecule with a soft burst",
   "motion": "the two glowing ions drift together and merge into a water molecule with a gentle burst of light",
   "overlay": "H⁺ + OH⁻ → H₂O"},
  {"type": "mol3d",
   "narr": "The water is exact — two hydrogens bent around one oxygen at one hundred four degrees.",
   "molecule": "water", "title": "Water (H₂O)"},
  {"type": "ptable",
   "narr": "And the salt left behind is sodium chloride — sodium and chlorine, plain table salt.",
   "highlight": {"Na", "Cl"}},
  {"type": "veo",
   "narr": "Acid plus base makes salt plus water. That is neutralisation, every single time.",
   "visual": "a triumphant clean shot of clear salt-water and neat salt crystals glowing softly on a dark stage, calm and resolved",
   "motion": "salt crystals glint and a soft glow blooms across the calm clear solution"},
]


def build():
    tmp = "/tmp/flag_chem"; os.makedirs(tmp, exist_ok=True)
    print(f"[chem] {len(SCENES)} scenes (hybrid Veo + deterministic)", flush=True)

    # 1) narration + submit Veo for cinematic scenes; render deterministic assets
    veo_ops = {}; narr_wavs = []; narr_durs = []
    for i, sc in enumerate(SCENES):
        au = f"{tmp}/au_{i}.wav"
        if not os.path.exists(au):
            tts(sc["narr"], au, VOICE, DIRECTIVE)
        d = dur(au); narr_wavs.append(au); narr_durs.append(d)
        t = sc["type"]
        if t == "veo":
            if os.path.exists(f"{tmp}/veo_{i}.mp4"):
                print(f"  [chem] scene {i} VEO cached", flush=True); continue
            kf = f"{tmp}/kf_{i}.png"
            open(kf, "wb").write(fg.generate_image_png(client(), settings.GEMINI_IMAGE_MODEL,
                                 style_kf_prompt(STYLE, sc["visual"]), "16:9"))
            img = types.Image(image_bytes=open(kf, "rb").read(), mime_type="image/png")
            cl = client()
            op = cl.models.generate_videos(model=VEO, prompt=veo_prompt(STYLE, sc["motion"]), image=img,
                    config=types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=8, number_of_videos=1))
            veo_ops[i] = (op, cl)
            print(f"  [chem] scene {i} VEO submitted", flush=True)
        elif t == "rxn":
            r = MR.parse_rxn_spec(sc["reaction"])
            MR.render_reaction_card(r["reactants"], r["products"], Path(f"{tmp}/det_{i}.png"), header=sc.get("header", ""), W=W, H=H)
            print(f"  [chem] scene {i} RDKit reaction card", flush=True)
        elif t == "mol":
            MR.render_molecule_card(sc["items"], Path(f"{tmp}/det_{i}.png"), header=sc.get("header", ""), W=W, H=H)
            print(f"  [chem] scene {i} molecule card", flush=True)
        elif t == "ptable":
            PT.render_periodic_table(Path(f"{tmp}/det_{i}.png"), highlight=sc.get("highlight"), W=2560, H=1600)
            print(f"  [chem] scene {i} periodic table", flush=True)
        elif t == "mol3d":
            MR.render_molecule_3d_video(sc["molecule"], Path(f"{tmp}/det_{i}.mp4"),
                                        seconds=max(4.0, d + 0.6), title=sc.get("title", ""))
            print(f"  [chem] scene {i} rotating 3D molecule", flush=True)

    # 2) poll Veo
    veo_mp4 = {}
    for i, (op, cl) in veo_ops.items():
        t0 = time.time()
        while not op.done and time.time() - t0 < 360:
            time.sleep(6); op = cl.operations.get(op)
        if getattr(op, "error", None) or not (op.response and op.response.generated_videos):
            print(f"  [chem] scene {i} VEO FAILED", flush=True); continue
        veo_mp4[i] = f"{tmp}/veo_{i}.mp4"
        open(veo_mp4[i], "wb").write(cl.files.download(file=op.response.generated_videos[0]))
        print(f"  [chem] scene {i} Veo done", flush=True)
    for i, sc in enumerate(SCENES):
        if sc["type"] == "veo" and i not in veo_mp4 and os.path.exists(f"{tmp}/veo_{i}.mp4"):
            veo_mp4[i] = f"{tmp}/veo_{i}.mp4"

    # helper: composite a fade-in [[overlay]] onto any base clip
    def add_overlay(base, text, dest):
        ov = render_overlay_png(text, f"{tmp}/_ov.png")
        subprocess.run(["ffmpeg", "-y", "-i", base, "-loop", "1", "-i", ov, "-filter_complex",
            "[1:v]format=rgba,fade=t=in:st=0.25:d=0.55:alpha=1[o];[0:v][o]overlay=0:0:format=auto:shortest=1[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", dest], capture_output=True)
        return dest

    # 3) build one normalized scene clip per beat (pad non-last by FADE for the xfade)
    scene_clips = []
    for i, sc in enumerate(SCENES):
        is_last = (i == len(SCENES) - 1)
        target = narr_durs[i] + (0 if is_last else FADE)
        dest = f"{tmp}/scene_{i}.mp4"; t = sc["type"]
        if t == "veo" and i in veo_mp4:
            base = f"{tmp}/_b_{i}.mp4"
            subprocess.run(["ffmpeg", "-y", "-i", veo_mp4[i], "-t", f"{target:.3f}",
                "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=25",
                "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", base], capture_output=True)
            add_overlay(base, sc["overlay"], dest) if sc.get("overlay") else os.replace(base, dest)
        elif t == "mol3d":
            base = f"{tmp}/_b_{i}.mp4"
            subprocess.run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", f"{tmp}/det_{i}.mp4", "-t", f"{target:.3f}",
                "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=25",
                "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", base], capture_output=True)
            add_overlay(base, sc["overlay"], dest) if sc.get("overlay") else os.replace(base, dest)
        else:  # deterministic still (rxn / mol / ptable) → STATIC hold (no shimmer) + overlay
            pad = "0xf7f9fc" if t in ("ptable", "mol", "rxn") else "0x0a0e1c"
            kb = f"{tmp}/_kb_{i}.mp4"; still_scene(f"{tmp}/det_{i}.png", target, kb, pad=pad)
            add_overlay(kb, sc["overlay"], dest) if sc.get("overlay") else os.replace(kb, dest)
        scene_clips.append(dest)
        print(f"  [chem] scene {i} ({t}) clip built ({target:.1f}s){' +overlay' if sc.get('overlay') else ''}", flush=True)

    # 4) xfade + audio + captions + watermark
    video = f"{tmp}/video.mp4"; xfade_concat(scene_clips, narr_durs, video, tmp)
    alist = f"{tmp}/a.txt"
    with open(alist, "w") as f:
        for au in narr_wavs: f.write(f"file '{au}'\n")
    audio = f"{tmp}/audio.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", alist, "-c:a", "pcm_s16le", audio], capture_output=True)
    from utils.premium_captions import premium_captions
    subs = f"{tmp}/subs.ass"; cap_ok = False
    try:
        premium_captions(Path(audio), Path(subs), " ".join(s["narr"] for s in SCENES), video_lang="en", landscape=True)
        cap_ok = os.path.exists(subs)
    except Exception as e:
        print(f"  [chem] captions failed: {e}", flush=True)
    out = "/home/kotes/dextora_micro_services/demo_output/FLAGSHIP_chemistry.mp4"
    vf = ([f"subtitles={subs}"] if cap_ok else []) + \
         [f"drawtext=text='{settings.WATERMARK_TEXT}':fontcolor=white@0.55:fontsize=34:x=w-tw-40:y=40:font=Montserrat"]
    subprocess.run(["ffmpeg", "-y", "-i", video, "-i", audio, "-filter_complex", f"[0:v]{','.join(vf)}[v]",
        "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", out], capture_output=True)
    print(f"[chem] DONE -> {out} ({dur(out):.1f}s)", flush=True)


if __name__ == "__main__":
    build()
