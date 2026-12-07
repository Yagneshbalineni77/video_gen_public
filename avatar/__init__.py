"""
Talking-Avatar feature — an AI presenter (from a user photo, a preset, or an
AI-generated face) is lipsynced to the narration and composited as a corner
bubble on top of the normal reel.

Design in one line: the avatar reel is a POST-PROCESS on any finished reel —
we take the reel's own narration audio, drive the avatar with it (so lipsync
can never drift), and overlay the talking head. Nothing in the existing
pipeline changes.

    reel.mp4 (video + narration)
        │  extract audio
        ▼
    narration.wav ──► AvatarEngine.animate(portrait, wav) ──► talking_head.mp4
        │                     (the ONLY GPU step)                    │
        └──────────────── compositor.bubble_overlay ◄───────────────┘
                                    ▼
                            avatar_reel.mp4

The GPU step lives behind `AvatarEngine` (see engine.py) so it can run as a
remote microservice on a GPU box, or as a CPU placeholder while that box is
being provisioned.
"""
from avatar.engine import (
    AvatarEngine,
    PlaceholderAvatarEngine,
    RemoteWanAvatarEngine,
    build_engine,
)
from avatar.reel import AvatarReelFactory

__all__ = [
    "AvatarEngine",
    "PlaceholderAvatarEngine",
    "RemoteWanAvatarEngine",
    "build_engine",
    "AvatarReelFactory",
]
