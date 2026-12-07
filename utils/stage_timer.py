"""Stage timing for the render pipeline — a readable timeline in each script's run.log.

The portal integrator (and we) need to see WHERE a render spends its minutes: is it TTS, the Veo
clips, or the final assemble? Every other line in the log is detail; these lines are the skeleton.
They are prefixed with a stable, greppable marker so a caller can `grep "⏱"` (or the ASCII
"[STAGE]") and get a clean per-phase breakdown with wall-clock seconds, plus a TOTAL at the end.

    from utils.stage_timer import stage, mark, total_elapsed

    with stage("assets:veo"):      # logs "▶ START" then "✓ done in 210.4s (elapsed 225.5s)"
        ...render the clips...

    mark("request received")       # a single instant marker

Everything is wall-clock (time.perf_counter), logged at INFO so it lands in run.log. Cheap, no deps.
"""
from __future__ import annotations

import functools
import logging
import time
from contextlib import contextmanager

log = logging.getLogger("stage")

# Anchored the first time this module is imported — i.e. near the start of the render subprocess.
_T0 = time.perf_counter()


def total_elapsed() -> float:
    """Seconds since the pipeline process started (module import)."""
    return time.perf_counter() - _T0


def mark(label: str) -> None:
    """Log a single instant on the timeline (no duration)."""
    log.info("⏱ [STAGE] %-22s · at %6.1fs", label, total_elapsed())


@contextmanager
def stage(name: str):
    """Time a block: logs a START line, then a done line with the block's own duration AND the
    total elapsed since process start. Exceptions are timed too (logged as 'FAILED after')."""
    t = time.perf_counter()
    log.info("⏱ [STAGE] %-22s ▶ START           (at %.1fs)", name, total_elapsed())
    try:
        yield
    except BaseException as exc:  # noqa: BLE001 — re-raised; we only annotate the timeline
        log.info("⏱ [STAGE] %-22s ✗ FAILED after %.1fs (%s)", name, time.perf_counter() - t,
                 type(exc).__name__)
        raise
    else:
        dt = time.perf_counter() - t
        log.info("⏱ [STAGE] %-22s ✓ done in %.1fs   (elapsed %.1fs)", name, dt, total_elapsed())


def timed(name: str):
    """Decorator form of `stage()` — wrap a whole method's runtime as one timeline stage."""
    def deco(fn):
        @functools.wraps(fn)
        def wrap(*a, **k):
            with stage(name):
                return fn(*a, **k)
        return wrap
    return deco
