"""Dextora Chronicle safeguards — offline, no API calls. Every case here is a failure that happened in a real run.

  pytest tests/test_chronicle.py
"""
import wave

import numpy as np
import pytest

from dextora_chronicle import llm, media, research, spec, voiceqa


# ── model answers come in many shapes (a bare list crashed the gate once) ──────────────────────────────────────
def test_shape_wraps_a_bare_list_under_the_expected_key():
    assert llm.shape([{"hi": "x"}], "beats") == {"beats": [{"hi": "x"}]}


def test_shape_unwraps_a_single_object_list():
    assert llm.shape([{"beats": []}], "beats") == {"beats": []}
    assert llm.shape([{"ok": True}], None) == {"ok": True}


def test_shape_raises_when_the_key_is_missing_so_the_call_is_retried():
    with pytest.raises(ValueError):
        llm.shape({"scenes": []}, "beats")


def test_parse_json_survives_code_fences():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}


# ── the spec gate: the renderer only ever sees drawable data ────────────────────────────────────────────────────
@pytest.mark.parametrize("raw,want", [("₹12,000 Cr", 12000.0), ("2.2 crore", 2.2), (59.6, 59.6), ("about 7", 7.0),
                                      ("seven", None), (True, None), (float("nan"), None)])
def test_number_parsing(raw, want):
    assert spec.number(raw) == want


def _beat(v, hi="कुछ"):
    return {"id": "s001", "hi": hi, "visual": v}


def test_a_number_card_with_text_becomes_a_headline_card():
    notes = []
    v = spec.normalise(_beat({"type": "number", "value": "lots", "label": "PILGRIMS"}), notes)
    assert v["type"] == "chapter" and notes


def test_a_number_card_value_is_parsed():
    v = spec.normalise(_beat({"type": "number", "value": "17.6 lakh", "label": "PILGRIMS"}), [])
    assert v["value"] == 17.6 and v["decimals"] == 1


def test_a_chart_with_one_value_becomes_a_number_card():
    v = spec.normalise(_beat({"type": "chart", "title": "Tourists", "items": [{"label": "2023", "value": "59.6"}]}), [])
    assert v["type"] == "number" and v["value"] == 59.6


def test_chart_values_are_numbers_and_highlight_is_in_range():
    v = spec.normalise(_beat({"type": "chart", "items": [{"label": "a", "value": "1,000"}, {"label": "b", "value": 2}],
                              "highlight": 9}), [])
    assert [i["value"] for i in v["items"]] == [1000.0, 2.0] and v["highlight"] == 1


def test_unknown_type_and_missing_fields_fall_back_to_a_card():
    for v in ({"type": "hologram"}, {"type": "year", "year": "long ago"}, {"type": "flow", "steps": ["one"]},
              {"type": "person"}, {"type": "compare", "left": {"value": "1"}}):
        assert spec.normalise(_beat(v), [])["type"] == "chapter"


def test_map_places_outside_the_gazetteer_are_dropped():
    v = spec.normalise(_beat({"type": "map", "places": ["Kedarnath", "Atlantis"]}), [])
    assert v["places"] == ["Kedarnath"]


def test_number_audit_accepts_number_words():
    beats = [{"id": "s1", "claims": ["C1"], "visual": {"type": "number", "value": 7.0}}]
    notes = []
    spec.check_claim_numbers(beats, {"C1": {"text": "reports cite seven fatalities"}}, notes)
    assert notes == []


# ── sources and licences ────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("domain,t", [("cag.gov.in", "A"), ("pib.gov.in", "A"), ("timesofindia.indiatimes.com", "B"),
                                      ("en.wikipedia.org", "C"), ("viewuttarakhand.blogspot.com", "D"),
                                      ("facebook.com", "D")])
def test_source_tiers(domain, t):
    assert research.tier(domain) == t


@pytest.mark.parametrize("lic,ok", [("GODL-India", True), ("CC BY-SA 4.0", True), ("Public domain", True),
                                    ("CC0", True), ("CC BY-NC 2.0", False), ("All rights reserved", False)])
def test_photo_licences(lic, ok):
    assert media._licence_ok(lic) is ok


# ── voice measurements (clipping was found on ~40% of lines in a real run) ──────────────────────────────────────
def _wav(path, a, sr=48000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


def test_clipping_is_detected(tmp_path):
    t = np.arange(48000 * 3) / 48000
    a = 1.4 * np.sin(2 * np.pi * 220 * t)
    assert "clipped" in voiceqa.measure(_wav(tmp_path / "c.wav", a), "एक दो तीन चार पांच छह")


def test_a_clean_line_passes(tmp_path):
    t = np.arange(48000 * 3) / 48000
    a = 0.5 * np.sin(2 * np.pi * 220 * t)
    assert voiceqa.measure(_wav(tmp_path / "ok.wav", a), "एक दो तीन चार पांच छह") == []


def test_a_dropout_inside_the_line_is_detected(tmp_path):
    t = np.arange(48000) / 48000
    tone = 0.5 * np.sin(2 * np.pi * 220 * t)
    a = np.concatenate([tone, np.zeros(int(48000 * 1.6)), tone])
    assert any("silence" in p for p in voiceqa.measure(_wav(tmp_path / "d.wav", a), "एक दो तीन चार पांच छह"))


# ── the Director's scenes are cleaned before anything executes them ─────────────────────────────────────────────
from dextora_chronicle import director, voice  # noqa: E402


def test_director_scene_defaults_and_bounds():
    s = director._clean_scene({"hi": "यह बदलाव कैसे आया?", "visual": {"type": "chapter", "title": "X"},
                               "voice": {"tone": "ecstatic", "pace": "warp", "stress": ["बदलाव", "virtually"],
                                         "pause": 9}, "cut": "spin", "sfx": "boom", "music": "loud"}, 1)
    assert s["voice"]["tone"] == "story" and s["voice"]["pace"] == "normal"
    assert s["voice"]["stress"] == ["बदलाव"] and s["voice"]["pause"] == 1.4
    assert (s["cut"], s["sfx"], s["music"]) == ("cut", "none", "none")


def test_director_rejects_scenes_without_narration_or_visual():
    assert director._clean_scene({"hi": "", "visual": {"type": "chapter"}}, 1) is None
    assert director._clean_scene({"hi": "कुछ", "visual": "photo"}, 1) is None


def test_voice_never_asks_to_stress_words_absent_from_the_line():
    d = {"tone": "grave", "pace": "slow", "stress": ["virtually clueless", "बेखबर"], "pause": 1.0}
    text = "तब की राज्य सरकार पूरी तरह बेखबर रही।"
    ins = voice.instruction(d, text)
    assert "बेखबर" in ins and "virtually" not in ins


# ── outages and unreviewed work fail CLOSED (a DNS drop once passed a QA round unseen) ──────────────────────────
def test_network_outage_is_waited_out(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 8:                                  # more failures than the normal 5 tries
            raise OSError("[Errno 11001] getaddrinfo failed")
        return "ok"
    assert llm._retry(flaky, what="t") == "ok"


def test_a_real_error_still_gives_up(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        llm._retry(lambda: (_ for _ in ()).throw(ValueError("bad json")), tries=3, what="t")


def test_an_unreviewed_scene_is_never_escalated(tmp_path):
    from dextora_chronicle import qa
    beats = [{"id": "s001", "hi": "x", "visual": {"type": "photo", "img": "s001", "need": "a temple"}}]
    cache = tmp_path / "media.json"
    for _ in range(3):
        qa.repair({"s001": [{"kind": "unreviewed", "detail": "network"}]}, beats, tmp_path, cache)
    assert beats[0]["visual"]["type"] == "photo" and "_strikes" not in beats[0]


# ── the final gate names the frozen SCENE (a re-render cannot fix a freeze; more motion on that scene can) ─────
def test_verify_maps_a_freeze_to_its_scene(tmp_path):
    import shutil
    import subprocess
    from dextora_chronicle import verify
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=4",
                    "-f", "lavfi", "-i", "color=c=gray:size=320x180:rate=30:duration=7",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", str(v)], check=True)
    timeline = {"duration": 11.0, "lines": [{"id": "s1", "slot": {"start": 0, "end": 4}},
                                           {"id": "s2", "slot": {"start": 4, "end": 11}}]}
    r = verify.check(v, timeline, None)
    assert r["checks"]["picture"]["frozen_scenes"] == ["s2"] and r["fix"] in ("motion", "rerender", "remix")
