"""
Pipeline for generating whiteboard animated videos from a prompt.

1. Gemini Script  -> Generates structured multi-scene script (3-5 scenes)
2. Gemini Image   -> Generates clean black-and-white marker line art on pure white background
3. Gemini TTS     -> Generates natural narration audio (.wav) for each scene
4. whiteboard_animator -> Renders each scene in sync with the audio duration into a hand-drawn MP4
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

from config import settings
from utils.image_gen import generate_image_png


try:
    from whiteboard_animator import Scene, render_video
    from whiteboard_animator.render import probe_duration
except ImportError as exc:
    logging.getLogger("dextora").warning("whiteboard_animator import error: %s", exc)
    Scene = None
    render_video = None
    probe_duration = None

log = logging.getLogger(__name__)


def generate_whiteboard_script(
    prompt: str,
    client: genai.Client,
    model: str | None = None,
) -> dict:
    """Generate a structured multi-scene script for whiteboard animation."""
    script_model = model or getattr(settings, "GEMINI_SCRIPT_MODEL", "gemini-3.8-flash")

    system_prompt = """You are an expert educational whiteboard animator and scriptwriter.
Convert the user's topic or prompt into an engaging, clear whiteboard animation script.
Create 3 to 5 sequential scenes explaining the concept step-by-step.

For each scene, provide:
1. "scene_id": integer starting from 1
2. "narration": concise, spoken explanation for this scene (about 12 to 24 words). Must sound natural when read aloud.
3. "image_prompt": detailed visual description of what drawing appears on the whiteboard.
   It must be a simple, clean, labeled diagram, doodle sketch, flow chart, or equation suitable for black marker on a pure white background.

Return ONLY a valid JSON object matching this schema:
{
  "title": "Title of the video",
  "scenes": [
    {
      "scene_id": 1,
      "narration": "...",
      "image_prompt": "..."
    }
  ]
}
"""

    user_prompt = f"Topic to animate on whiteboard:\n{prompt.strip()}"

    resp = client.models.generate_content(
        model=script_model,
        contents=[system_prompt, user_prompt],
    )

    text = resp.text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        script = json.loads(text)
    except json.JSONDecodeError:
        # Fallback regex extraction if model included surrounding text
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            script = json.loads(m.group(0))
        else:
            raise ValueError(f"Failed to parse script JSON from Gemini: {text[:200]}")

    scenes = script.get("scenes", [])
    if not scenes:
        raise ValueError("Generated script contains no scenes")

    return script


def generate_whiteboard_image(
    client: genai.Client,
    prompt: str,
    output_path: Path,
    model: str | None = None,
) -> Path:
    """Generate a clean whiteboard sketch image on solid white background."""
    img_model = model or getattr(settings, "GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")

    # Enforce pure white background, black marker line art styling
    styled_prompt = (
        "Minimalist clean black marker line art diagram on pure solid white background, "
        "hand-drawn whiteboard sketch style, sharp black ink outlines, simple educational doodle diagram, "
        "high contrast vector sketch, no gradients, no shading, no photographic textures: "
        + prompt.strip()
    )

    img_bytes = generate_image_png(
        client=client,
        model=img_model,
        prompt=styled_prompt,
        aspect_ratio="16:9",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(img_bytes)
    return output_path


def generate_whiteboard_audio(
    client: genai.Client,
    narration: str,
    output_path: Path,
    voice: str | None = None,
    model: str | None = None,
) -> float:
    """Generate TTS narration audio and save as 24kHz 16-bit mono WAV. Returns duration in seconds."""
    tts_model = model or getattr(settings, "GEMINI_TTS_MODEL", "gemini-3.1-flash-tts-preview")
    tts_voice = voice or getattr(settings, "TTS_VOICE_OVERRIDE", "") or getattr(settings, "GEMINI_TTS_VOICE", "Charon")

    resp = client.models.generate_content(
        model=tts_model,
        contents=narration.strip(),
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=tts_voice)
                )
            ),
        ),
    )

    try:
        audio_data = resp.candidates[0].content.parts[0].inline_data.data
    except (AttributeError, IndexError) as exc:
        raise RuntimeError("Gemini TTS returned no audio data") from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(audio_data)

    duration = probe_duration(output_path) if probe_duration else 0.0
    return duration


def generate_whiteboard_video(
    prompt: str,
    run_dir: Path,
    settings_obj=None,
    quality: str = "medium",
    voice: str | None = None,
    script_obj: dict | None = None,
) -> Path:
    """
    Execute end-to-end whiteboard animation from user prompt or existing script:
    1. Gemini script generation (skipped if script_obj provided)
    2. Gemini image generation (whiteboard style)
    3. Gemini TTS narration generation (audio length decides animation pace)
    4. whiteboard_animator render & assembly into final_render.mp4
    """
    cfg = settings_obj or settings
    api_key = cfg.GEMINI_API_KEY
    client = genai.Client(api_key=api_key)

    run_dir = Path(run_dir)
    images_dir = run_dir / "images"
    audio_dir = run_dir / "audio"
    renders_dir = run_dir / "renders"
    images_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)

    if script_obj:
        script = script_obj
        print("[Whiteboard] Using provided script (skipping Phase 2 script generation)")
    else:
        print("Phase 2 – generating script")
        print(f"[Whiteboard] Generating script for prompt: {prompt[:80]}")
        script = generate_whiteboard_script(prompt, client)

    script_path = run_dir / "script.json"
    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Phase 2 done")

    scenes_data = script.get("scenes", [])
    scenes_total = len(scenes_data)
    print(f"Phase 3 – generating assets for {scenes_total} scenes")

    wb_scenes: list[Scene] = []

    for item in scenes_data:
        scene_id = item.get("scene_id", 1)
        narration = item.get("narration", "")
        img_prompt = item.get("image_prompt", prompt)

        # 1. Generate image
        img_path = images_dir / f"scene_{scene_id}.png"
        generate_whiteboard_image(client, img_prompt, img_path)
        print(f"[whiteboard] scene {scene_id} -> image generated")

        # 2. Generate audio
        audio_path = audio_dir / f"scene_{scene_id}.wav"
        duration = generate_whiteboard_audio(client, narration, audio_path, voice=voice)
        print(f"[whiteboard] scene {scene_id} -> audio generated ({duration:.1f}s)")

        wb_scenes.append(Scene(image=str(img_path), audio=str(audio_path)))

    print("Phase 4 – assembling")
    final_video = renders_dir / "final_render.mp4"

    render_video(wb_scenes, str(final_video), quality=quality)

    print("Phase 4 done")
    print(f"VIDEO_READY={final_video}")
    print(f"Done — downloadable video: {final_video}")
    print("✅ Done")

    return final_video
