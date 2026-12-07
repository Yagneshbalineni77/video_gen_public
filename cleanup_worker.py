import time
from pathlib import Path
from cleanup import cleanup_run

CHECK_INTERVAL_SECONDS = 30

def check_all_runs():
    
    runs_dir = Path(__file__).parent / "output" / "runs"
    
    if not runs_dir.exists():
        return

    
    for run_dir in runs_dir.iterdir():
        if run_dir.is_dir() and run_dir.name.startswith("job_"):
            try:
                cleanup_run(run_dir)
            except Exception as exc:
                print(f"[cleanup] Failed for {run_dir.name}: {exc}")

if __name__ == "__main__":
    print("Starting background cleanup loop...")
    while True:
        try:
            check_all_runs()
        except Exception as exc:
            print(f"[cleanup] Cycle failed: {exc}")
            
        time.sleep(CHECK_INTERVAL_SECONDS)