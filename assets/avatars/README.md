# Preset avatar library

Drop front-facing portrait images here (`.png` / `.jpg`) — each becomes a
selectable preset in the app (`GET /api/avatars`) and via `--avatar <filename-without-ext>`.

Guidelines for a good preset (best lipsync):
- Head-and-shoulders, facing the camera, mouth relaxed/closed.
- Even lighting, plain background, sharp focus on the face.
- Square-ish or portrait framing (we auto-crop to a centered square).

Filenames become the preset id (`maya_host.png` → id `maya_host`, shown as "Maya Host").
Prefix with `_` to hide a file from the list. These images are the ONLY thing users
see for a preset, so keep them on-brand.
