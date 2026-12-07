"""
Re-assemble a finished render from its own cached assets — regenerating ONLY what was deleted.

Every Phase 3 asset is cached by filename (scene_N.wav, scene_N_keyframe.png, scene_N_veo.mp4), so:
delete the bad pieces, run this, and only those are rebuilt; everything else — narration, keyframes,
other clips — is reused exactly. Phase 4 (overlays, captions, intro) always re-runs, so an overlay or
caption fix lands without touching the GPU.

    # redo scene 8's motion clip + all overlays of a chemistry reel
    rm output/edu2_chem_daniell/video/scene_8_veo.mp4
    python tools/resume_render.py output/edu2_chem_daniell --style chemistry --subject chemistry

The visual director is NOT re-run (AUTO_TRUTH_MARKERS=false): it is an LLM and could re-route a
scene to a different visual than the one already rendered.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output_dir", type=Path)
    ap.add_argument("--style", required=True, help="the --style the render was made with (e.g. chemistry)")
    ap.add_argument("--subject", default="")
    ap.add_argument("--lang", default="indian_english")
    ap.add_argument("--bilingual", action="store_true", help="the render was made with --bilingual (EN + Hinglish)")
    ap.add_argument("--director", action="store_true",
                    help="re-run the visual director (a render killed before its script was re-saved "
                         "lost the director's overlays; this regenerates them)")
    a = ap.parse_args()

    from main import STYLE_MAP
    os.environ.update(OUTPUT_DIR=str(a.output_dir), VISUAL_STYLE=STYLE_MAP.get(a.style, a.style),
                      VIDEO_SUBJECT=a.subject, NARRATION_LANGUAGE=a.lang,
                      AUTO_TRUTH_MARKERS="true" if a.director else "false")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s – %(message)s")
    for n in ("httpx", "google_genai", "matplotlib"):
        logging.getLogger(n).setLevel(logging.WARNING)

    from main import _maybe_add_intro
    from utils import usage
    usage.install()                                 # what this resume spends → cost_resume.json
    from pipeline.phase3_assets import AssetFactory
    from pipeline.phase4_editor import VideoEditor
    from schemas.models import VideoScript

    script = VideoScript.model_validate_json((a.output_dir / "script.json").read_text(encoding="utf-8"))
    topic = script.trend_source.title if script.trend_source else script.metadata.title
    if a.bilingual:
        from main import _render_bilingual
        r_en, r_hi = _render_bilingual(AssetFactory(), script)
        _maybe_add_intro(r_en.final_video_path, {"title": topic}, a.subject)
        _maybe_add_intro(r_hi.final_video_path, {"title": topic}, a.subject)
        usage.write(a.output_dir); (a.output_dir / "cost.json").replace(a.output_dir / "cost_resume.json")
        print(f"VIDEO_READY_EN={r_en.final_video_path}")
        print(f"VIDEO_READY_HI={r_hi.final_video_path}")
        return
    bundle = AssetFactory().run(script)
    result = VideoEditor().run(bundle)
    _maybe_add_intro(result.final_video_path, {"title": topic}, a.subject)
    usage.write(a.output_dir); (a.output_dir / "cost.json").replace(a.output_dir / "cost_resume.json")
    print(f"VIDEO_READY={result.final_video_path}")


if __name__ == "__main__":
    main()
