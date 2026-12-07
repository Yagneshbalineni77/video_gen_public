"""
Regression set for the quality gates: every defect that ever reached a finished video is kept here as a real
frame (or audio file), next to good scenes, and every gate must still catch the bad ones and pass the good ones.
A new failure found in production becomes a new fixture in tests/fixtures/gates/cases.json.

    venv/bin/python -m pytest tests/test_gates.py                    # offline tests (cache binding, facts, narration)
    RUN_LIVE_GATES=1 venv/bin/python -m pytest tests/test_gates.py   # + the vision gates (calls Gemini, ~₹5)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures" / "gates"
CASES = json.loads((FIX / "cases.json").read_text())
LIVE = os.getenv("RUN_LIVE_GATES") == "1"


# ── the final scene review (vision + verification) ────────────────────────────────────────────────────────────
@pytest.mark.skipif(not LIVE, reason="calls Gemini; set RUN_LIVE_GATES=1")
@pytest.mark.parametrize("case", [c for c in CASES if c["file"].endswith(".jpg")], ids=lambda c: c["name"])
def test_scene_review(case):
    from google import genai
    from config import settings
    from utils import scene_review as SR
    client = genai.Client(api_key=settings.GEMINI_API_KEYS[0])
    kept, _ = SR.review(client, settings.TEXTBOOK_POINT_MODEL, settings.GEMINI_REASONING_MODEL, FIX / case["file"],
                        case["narration"], case.get("concept", ""), "UPSC aspirants")
    if case["expect"] == "bad":
        assert kept, f"{case['name']}: the review let a known defect through"
    else:
        assert not kept, f"{case['name']}: the review flagged a good scene: {kept}"


# ── the narration gate (local whisper, no API) ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("case", [c for c in CASES if c["file"].endswith(".wav")], ids=lambda c: c["name"])
def test_narration_matches_its_line(case):
    from utils import narration_check as NC
    ov = NC.overlap(FIX / case["file"], case["narration"])
    if case["expect"] == "bad":
        assert ov < NC.MIN_OVERLAP, f"stale narration passed ({ov:.0%})"
    else:
        assert ov >= NC.MIN_OVERLAP, f"correct narration failed ({ov:.0%})"


# ── cache binding: a cached file made for other content is never reused ───────────────────────────────────────
def test_cache_binding(tmp_path):
    from pipeline.phase3_assets import AssetFactory
    f = tmp_path / "scene_1_en.wav"
    f.write_bytes(b"x")
    key_a, key_b = AssetFactory._key("line A", "voice"), AssetFactory._key("line B", "voice")
    AssetFactory._stamp(f, key_a)
    assert AssetFactory._fresh(object(), f, key_a)           # same content → reused
    assert not AssetFactory._fresh(object(), f, key_b)       # different content → set aside, remade
    assert not f.exists() and (tmp_path / "stale" / f.name).exists()


# ── computed facts given to the studio reviewers ──────────────────────────────────────────────────────────────
def test_facts_snell_and_balance():
    from dextora_studio import spec
    f = spec.facts({"scenes": [
        {"id": "a", "recipe": "refraction", "top": {"name": "Water", "n": 1.33}, "bottom": {"name": "Glass", "n": 1.5},
         "i": 45, "down": True},
        {"id": "b", "recipe": "balance", "states": [{"at": "x", "left": ["H2", "O2"], "right": ["H2O"]}]},
    ]})
    assert "r = 39°" in f["a"] and "TOWARDS" in f["a"]
    assert "LEFT pan is heavier" in f["b"] and "34 u" in f["b"]
