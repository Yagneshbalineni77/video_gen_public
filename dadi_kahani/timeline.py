"""story.json + the voiced lines -> the fully timed STORY the player draws (scene windows, absolute beat and camera
times, captions, mouth curves). Lines follow each other with a breath; a scene change gets a longer pause for the
crossfade / lantern glow."""
from __future__ import annotations

LEAD = 0.7          # the title is on screen while Dadi starts
GAP = 0.32          # between lines in a scene
SCENE_GAP = 0.95    # between scenes (the transition)
HOLD = 1.1          # after the last line, before the end card
END = 2.6           # the end card


def build(story: dict, voiced: list[dict], fps: int = 30) -> dict:
    lines, scenes, k, t = [], [], 0, LEAD
    for si, S in enumerate(story["scenes"]):
        if si:
            t += SCENE_GAP - GAP
        start = 0.0 if si == 0 else t - SCENE_GAP * 0.55
        beats, cams = [], []
        for L in S["lines"]:
            v = voiced[k]; k += 1
            st, du = t, v["dur"]
            lines.append({"start": round(st, 3), "end": round(st + du, 3), "who": L["who"], "text": L["text"],
                          "kind": L.get("kind", "line"), "env": v["env"], "file": v["file"]})
            for b in L.get("beats") or []:
                b2 = {kk: vv for kk, vv in b.items() if kk != "at"}
                b2["t"] = round(st + float(b.get("at", 0)) * du, 3)
                beats.append(b2)
            if L.get("cam"):
                cams.append({**L["cam"], "t": round(max(start, st - 0.12), 3)})
            t = st + du + GAP
        scenes.append({"bg": S["bg"], "time": S.get("time", "day"), "cast": S.get("cast") or [], "beats": beats,
                       "cams": cams, "start": round(start, 3),
                       "enter": "glow" if si and (S["bg"] == "courtyard" or story["scenes"][si - 1]["bg"] == "courtyard") else "fade"})
    dur = round(t - GAP + HOLD + END, 3)
    for i, s in enumerate(scenes):
        s["end"] = scenes[i + 1]["start"] if i + 1 < len(scenes) else dur
    title_end = max(2.6, min(3.4, lines[1]["start"] - 0.2)) if len(lines) > 1 else 3.0
    return {"fps": fps, "dur": dur, "title": story["title_hi"], "moral": story["moral_hi"], "title_end": round(title_end, 3),
            "lines": lines, "scenes": scenes}
