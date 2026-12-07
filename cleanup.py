import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os

RETENTION_MINUTES = 20

def cleanup_run(run_dir: Path) -> None:
    renders_dir = run_dir / "renders"

    if not renders_dir.is_dir():
        return

   
    final_videos = {
        path for path in renders_dir.glob("*.mp4")
        if path.is_file() and path.stat().st_size > 0
        and ("final_render" in path.name or "walkthrough" in path.name)
    }

    if not final_videos:
        return  

    
    latest_mtime = max(path.stat().st_mtime for path in final_videos)
    latest_final_time = datetime.fromtimestamp(latest_mtime, tz=timezone.utc)
    age = datetime.now(timezone.utc) - latest_final_time

    if age < timedelta(minutes=RETENTION_MINUTES):
        return  

    print(f"[cleanup] 20 minutes passed. Cleaning intermediate files for {run_dir.name}...")

    
    for item in renders_dir.iterdir():
        if item in final_videos:
            continue
        try:
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
        except Exception as exc:
            print(f"[cleanup] Failed to delete {item.name}: {exc}")

    
    for item in run_dir.iterdir():
        if item.name == "renders":
            continue
        try:
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
        except Exception as exc:
            print(f"[cleanup] Failed to delete {item.name}: {exc}")

    print(f"[cleanup] Done. Kept {len(final_videos)} final video(s) for {run_dir.name}.")