#!/usr/bin/env bash
# Free disk on the prod box, safest first. Run ON the box: bash tools/clean_disk.sh
# STEP 1 loses NOTHING (deletes only intermediates, keeps every final_render*.mp4).
set -u
cd "$(dirname "$0")/.." || exit 1
RUNS=output/portal_runs

echo "=== BEFORE ==="
df -h / | tail -1
du -sh "$RUNS" 2>/dev/null

echo
echo "=== STEP 1: delete INTERMEDIATES (keyframes, per-scene clips, tails) — keeps final renders ==="
# per-scene working files live in each run's video/ dir and *_tail.png; renders/ is untouched
find "$RUNS" -type d -name video -prune -exec rm -rf {} + 2>/dev/null
find "$RUNS" -name "*_tail.png" -delete 2>/dev/null
find "$RUNS" -name "scene_*_clip*.mp4" -delete 2>/dev/null
find "$RUNS" -name "scene_*_keyframe.png" -delete 2>/dev/null
find "$RUNS" -type d -name "_tmp_*" -prune -exec rm -rf {} + 2>/dev/null

echo "=== AFTER STEP 1 ==="
df -h / | tail -1
du -sh "$RUNS" 2>/dev/null

echo
echo "If that is enough, STOP HERE — no finished video was touched."
echo "If you still need space, run the API purge (tools/purge_unfinished.py) to drop"
echo "error/cancelled/queued rows, and only then consider deleting done videos AFTER"
echo "your colleague has downloaded them."
