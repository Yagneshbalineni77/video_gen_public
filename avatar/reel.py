"""
AvatarReelFactory — turn a finished reel into a talking-avatar reel.

This is deliberately a POST-PROCESS: it takes an already-rendered reel (the normal
pipeline output, with its narration baked in), lifts that narration back out, drives
the avatar with it, and composites the talking head as a corner bubble. Because the
avatar is animated from the reel's OWN audio, the lipsync is locked to the voice.
"""
from __future__ import annotations

import logging
from pathlib import Path

from avatar import compositor
from avatar.engine import AvatarEngine, build_engine
from avatar.prep import prepare_portrait
from utils.ffmpeg_helpers import run_ffmpeg

log = logging.getLogger(__name__)


class AvatarReelFactory:
    def __init__(self, engine: AvatarEngine | None = None, settings=None) -> None:
        if settings is None:
            from config import settings as settings  # noqa: PLW0127
        self.s = settings
        self.engine = engine or build_engine(settings)

    def _extract_narration(self, reel: Path, dest: Path) -> Path:
        """Pull the reel's audio out as a 16 kHz mono wav — the format talking-head
        models expect, and the exact voice the avatar must mouth."""
        run_ffmpeg(
            ["-i", str(reel), "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", str(dest)],
            desc="extract narration",
        )
        return dest

    def run(
        self,
        reel_video: Path,
        avatar_image: Path,
        out_dir: Path,
        position: str | None = None,
        size_frac: float | None = None,
        shape: str | None = None,
        resolution: int = 480,
    ) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        work = out_dir / "_avatar"
        work.mkdir(exist_ok=True)
        log.info("Avatar reel — engine=%s, base=%s", self.engine.name, reel_video.name)

        # 1. narration out of the finished reel
        narration = self._extract_narration(reel_video, work / "narration.wav")

        # 2. clean square portrait
        portrait = prepare_portrait(avatar_image, work / "portrait.png",
                                    size=getattr(self.s, "AVATAR_TARGET_SIZE", 720))

        # 3. the one GPU step: photo + narration → lipsynced talking head
        head = self.engine.animate(portrait, narration, work / "talking_head.mp4", resolution=resolution)

        # 4. composite the bubble onto the reel (keeps the reel's narration audio).
        # Name off the base reel so EN/HI (or multiple reels) never clobber each other.
        dest = out_dir / f"{reel_video.stem}_avatar.mp4"
        compositor.bubble_overlay(
            reel_video, head, dest,
            position=position or self.s.AVATAR_POSITION,
            size_frac=size_frac if size_frac is not None else self.s.AVATAR_SIZE,
            shape=shape or self.s.AVATAR_SHAPE,
            accent=self.s.AVATAR_ACCENT,
            margin_frac=self.s.AVATAR_MARGIN,
        )
        log.info("Avatar reel done → %s", dest)
        return {"avatar_reel": dest, "talking_head": head, "narration": narration}
