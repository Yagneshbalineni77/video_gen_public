"""Instagram Reels publisher (official Instagram Graph API, resumable upload — no public video hosting needed).

Flow for one reel:
  1. prepare   probe the file; transcode to Instagram's Reels spec if needed (H.264 ≤ 25 Mbps, AAC 48 kHz, 9:16,
               23–60 fps, 3 s – 15 min, faststart) -> <name>.ig.mp4 next to it (cached)
  2. container POST /{ig-user-id}/media  media_type=REELS upload_type=resumable caption=… share_to_feed=true
  3. upload    POST https://rupload.facebook.com/ig-api-upload/{ver}/{container}  (the file bytes, resumable offset)
  4. wait      GET  /{container}?fields=status_code   until FINISHED (ERROR / EXPIRED -> fail with the reason)
  5. publish   POST /{ig-user-id}/media_publish creation_id={container}
  6. link      GET  /{media-id}?fields=permalink,shortcode,timestamp

Nothing is posted unless --live is given (dry run = prepare + validate + print what would be posted).
Credentials come from .env (never printed):  IG_ACCESS_TOKEN, IG_USER_ID,
  IG_API_HOST = graph.instagram.com (Instagram Login, default) | graph.facebook.com (Facebook Login), IG_API_VERSION.
Setup guide: docs/INSTAGRAM_SETUP.md

CLI (python -m social.instagram …):
  check                                   verify the token + account, show the daily publishing quota
  post  <video> [--caption T | --caption-file F] [--cover-at S] [--live]
  queue add <video> [--caption …] [--at "YYYY-MM-DD HH:MM" | --next-slot]   (slots: IG_SLOTS="10:00,18:00")
  queue list
  queue run [--once] [--live]             post everything that is due (loop; --once for Task Scheduler)
  refresh                                 refresh a long-lived Instagram-Login token (do it every < 60 days)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
QDIR = Path(os.getenv("IG_QUEUE_DIR", ROOT / "output" / "insta_queue"))
QFILE, LOG = QDIR / "queue.json", QDIR / "posted.jsonl"
MAX_MBPS, MAX_SECONDS, MIN_SECONDS, MAX_BYTES = 25, 15 * 60, 3, 1_000_000_000
CAPTION_MAX, HASHTAG_MAX = 2200, 30


class IGError(RuntimeError):
    pass


def _env():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except Exception:  # noqa: BLE001
        pass
    host = os.getenv("IG_API_HOST", "graph.instagram.com").strip()
    ver = os.getenv("IG_API_VERSION", "v21.0").strip()
    return {"token": os.getenv("IG_ACCESS_TOKEN", "").strip(), "user": os.getenv("IG_USER_ID", "").strip(),
            "base": os.getenv("IG_API_BASE", f"https://{host}/{ver}").rstrip("/"), "ver": ver, "host": host,
            "rupload": os.getenv("IG_RUPLOAD_BASE", f"https://rupload.facebook.com/ig-api-upload/{ver}").rstrip("/")}


def _redact(s: str, token: str) -> str:
    return s.replace(token, "***") if token else s


# ---------------------------------------------------------------- video prep
def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate,sample_rate,channels"
                        ":format=duration,bit_rate,size", "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode:
        raise IGError(f"cannot read {path}: {r.stderr.strip()[:200]}")
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        raise IGError(f"{path.name}: no video stream")
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    return {"vcodec": v.get("codec_name"), "w": int(v["width"]), "h": int(v["height"]), "fps": float(num) / float(den or 1),
            "acodec": a.get("codec_name") if a else None, "sr": int(a.get("sample_rate", 0)) if a else 0,
            "dur": float(j["format"]["duration"]), "mbps": float(j["format"].get("bit_rate", 0)) / 1e6,
            "bytes": int(j["format"]["size"])}


def problems(m: dict) -> list[str]:
    out = []
    if m["vcodec"] != "h264":
        out.append(f"video codec {m['vcodec']} (needs h264)")
    if m["mbps"] > MAX_MBPS:
        out.append(f"bitrate {m['mbps']:.1f} Mbps (max {MAX_MBPS})")
    if not (23 <= m["fps"] <= 60):
        out.append(f"{m['fps']:.1f} fps (needs 23-60)")
    if m["acodec"] not in ("aac", None) or (m["sr"] and m["sr"] > 48000):
        out.append(f"audio {m['acodec']} {m['sr']} Hz (needs AAC ≤ 48 kHz)")
    if abs(m["w"] / m["h"] - 9 / 16) > 0.02:
        out.append(f"aspect {m['w']}x{m['h']} (Reels want 9:16)")
    if m["w"] > 1080:
        out.append(f"width {m['w']} (max 1080 for a clean encode)")
    return out


def prepare(path: Path) -> Path:
    """Return a file that meets the Reels spec (the original if it already does)."""
    path = Path(path)
    m = probe(path)
    if m["dur"] < MIN_SECONDS or m["dur"] > MAX_SECONDS:
        raise IGError(f"{path.name}: {m['dur']:.1f}s (Reels must be {MIN_SECONDS}s–{MAX_SECONDS // 60} min)")
    issues = problems(m)
    if not issues and m["bytes"] <= MAX_BYTES:
        return path
    out = path.with_suffix(".ig.mp4")
    if out.exists() and out.stat().st_mtime > path.stat().st_mtime and not problems(probe(out)):
        return out
    print(f"  transcoding for Instagram ({'; '.join(issues) or 'size'}) -> {out.name}", flush=True)
    vf = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
    fps = min(60, max(23, round(m["fps"])))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", vf, "-r", str(fps),
                    "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "18", "-maxrate", "12M",
                    "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart", str(out)], check=True)
    left = problems(probe(out))
    if left:
        raise IGError(f"{out.name} still off-spec: {left}")
    return out


def check_caption(caption: str) -> list[str]:
    out = []
    if len(caption) > CAPTION_MAX:
        out.append(f"caption {len(caption)} chars (max {CAPTION_MAX})")
    tags = re.findall(r"#\w+", caption)
    if len(tags) > HASHTAG_MAX:
        out.append(f"{len(tags)} hashtags (max {HASHTAG_MAX})")
    return out


# ---------------------------------------------------------------- the API
class Instagram:
    def __init__(self, env: dict | None = None):
        self.e = env or _env()
        if not self.e["token"] or not self.e["user"]:
            raise IGError("IG_ACCESS_TOKEN / IG_USER_ID are not set in .env (see docs/INSTAGRAM_SETUP.md)")
        self.s = requests.Session()

    def _req(self, method: str, url: str, **kw):
        kw.setdefault("timeout", 60)
        params = dict(kw.pop("params", {}) or {})
        params["access_token"] = self.e["token"]
        for attempt in range(4):
            try:
                r = self.s.request(method, url, params=params, **kw)
            except requests.RequestException as exc:
                if attempt == 3:
                    raise IGError(_redact(f"network error: {exc}", self.e["token"])) from None
                time.sleep(5 * (attempt + 1)); continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(10 * (attempt + 1)); continue
            try:
                j = r.json()
            except ValueError:
                j = {"raw": r.text[:300]}
            if r.status_code >= 400 or "error" in j:
                err = j.get("error", j)
                msg = err.get("error_user_msg") or err.get("message") or str(err)
                raise IGError(_redact(f"{method} {url.split('?')[0]} -> {r.status_code}: {msg}", self.e["token"]))
            return j
        raise IGError("gave up after retries")

    def account(self) -> dict:
        fields = "username,name,account_type,media_count,followers_count" if "instagram" in self.e["host"] else \
                 "username,name,media_count,followers_count"
        return self._req("GET", f"{self.e['base']}/{self.e['user']}", params={"fields": fields})

    def quota(self) -> dict:
        try:
            j = self._req("GET", f"{self.e['base']}/{self.e['user']}/content_publishing_limit",
                          params={"fields": "config,quota_usage"})
            d = (j.get("data") or [{}])[0]
            return {"used": d.get("quota_usage"), "limit": (d.get("config") or {}).get("quota_total")}
        except IGError as exc:
            return {"error": str(exc)}

    def publish_reel(self, video: Path, caption: str, cover_at: float | None = None, share_to_feed: bool = True,
                     log=print) -> dict:
        video = Path(video)
        size = video.stat().st_size
        params = {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                  "share_to_feed": "true" if share_to_feed else "false"}
        if cover_at is not None:
            params["thumb_offset"] = str(int(cover_at * 1000))
        c = self._req("POST", f"{self.e['base']}/{self.e['user']}/media", params=params)
        cid = c["id"]
        uri = c.get("uri") or f"{self.e['rupload']}/{cid}"
        log(f"  container {cid}; uploading {size / 1e6:.1f} MB")
        # Resumable: send the rest of the file from the offset the upload server holds; if a slow link gets the request
        # cut off ("ProcessingFailedError"), ask the server how far it got and continue from there.
        auth = {"Authorization": f"OAuth {self.e['token']}"}
        off, msg = 0, ""
        with open(video, "rb") as fh:
            for attempt in range(8):
                fh.seek(off)
                try:
                    r = self.s.post(uri, data=fh, timeout=900, headers={**auth, "offset": str(off), "file_size": str(size)})
                    if r.status_code < 400:
                        break
                    msg = r.text[:300]
                except requests.RequestException as exc:
                    msg = str(exc)
                if attempt == 7:
                    raise IGError(_redact(f"upload failed at {off / 1e6:.1f} MB: {msg}", self.e["token"]))
                time.sleep(10)
                try:
                    off = int(self.s.get(uri, headers=auth, timeout=60).json().get("offset", off))
                except Exception:  # noqa: BLE001
                    pass
                log(f"    upload cut off ({_redact(msg, self.e['token'])[:90]}); server has {off / 1e6:.1f} MB, resuming")
        log("  uploaded; Instagram is processing")
        t0 = time.time()
        while True:
            st = self._req("GET", f"{self.e['base']}/{cid}", params={"fields": "status_code,status"})
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise IGError(f"processing {code}: {st.get('status', '')}")
            if time.time() - t0 > 900:
                raise IGError("processing did not finish within 15 min")
            time.sleep(6)
        pub = self._req("POST", f"{self.e['base']}/{self.e['user']}/media_publish", params={"creation_id": cid})
        mid = pub["id"]
        info = {}
        try:
            info = self._req("GET", f"{self.e['base']}/{mid}", params={"fields": "permalink,shortcode,timestamp"})
        except IGError:
            pass
        return {"media_id": mid, "container": cid, "permalink": info.get("permalink"), "timestamp": info.get("timestamp")}

    def refresh_token(self) -> dict:
        if "instagram" not in self.e["host"]:
            raise IGError("refresh is for Instagram-Login tokens; Facebook system-user tokens don't expire")
        return self._req("GET", f"https://{self.e['host']}/refresh_access_token", params={"grant_type": "ig_refresh_token"})


# ---------------------------------------------------------------- one post (dry-run unless live)
def post(video: Path, caption: str, live: bool = False, cover_at: float | None = None, log=print) -> dict:
    video = Path(video)
    issues = check_caption(caption)
    if issues:
        raise IGError("; ".join(issues))
    ready = prepare(video)
    m = probe(ready)
    log(f"  ready: {ready.name}  {m['w']}x{m['h']} {m['fps']:.0f}fps {m['dur']:.1f}s {m['mbps']:.1f} Mbps "
        f"{m['bytes'] / 1e6:.1f} MB")
    log("  caption: " + (caption[:140] + ("…" if len(caption) > 140 else "")).replace("\n", " ⏎ "))
    if not live:
        log("  DRY RUN — nothing posted (add --live to publish)")
        return {"dry_run": True, "file": str(ready)}
    ig = Instagram()
    q = ig.quota()
    if q.get("used") is not None and q.get("limit") and q["used"] >= q["limit"]:
        raise IGError(f"daily publishing limit reached ({q['used']}/{q['limit']})")
    res = ig.publish_reel(ready, caption, cover_at=cover_at, log=log)
    QDIR.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "file": str(video), **res},
                           ensure_ascii=False) + "\n")
    log(f"  PUBLISHED: {res.get('permalink') or res['media_id']}")
    return res


# ---------------------------------------------------------------- queue / scheduler
def _qload() -> list[dict]:
    return json.loads(QFILE.read_text(encoding="utf-8")) if QFILE.exists() else []


def _qsave(q: list[dict]) -> None:
    QDIR.mkdir(parents=True, exist_ok=True)
    tmp = QFILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(QFILE)


def next_slot(q: list[dict], now: dt.datetime | None = None) -> dt.datetime:
    slots = [s.strip() for s in os.getenv("IG_SLOTS", "10:00,18:00").split(",") if s.strip()]
    taken = {x["at"] for x in q if x.get("status") in ("pending", "posting", "posted")}
    now = now or dt.datetime.now()
    day = now.date()
    for _ in range(366):
        for s in slots:
            h, m = (int(v) for v in s.split(":"))
            cand = dt.datetime.combine(day, dt.time(h, m))
            if cand > now + dt.timedelta(minutes=5) and cand.isoformat(timespec="minutes") not in taken:
                return cand
        day += dt.timedelta(days=1)
    raise IGError("no free slot")


def queue_add(video: Path, caption: str, at: str | None = None, cover_at: float | None = None) -> dict:
    q = _qload()
    when = dt.datetime.fromisoformat(at) if at else next_slot(q)
    item = {"id": f"{int(time.time())}_{Path(video).stem}"[:80], "video": str(Path(video).resolve()), "caption": caption,
            "at": when.isoformat(timespec="minutes"), "cover_at": cover_at, "status": "pending"}
    issues = check_caption(caption)
    if issues:
        raise IGError("; ".join(issues))
    q.append(item)
    _qsave(q)
    return item


def queue_run(live: bool, once: bool) -> None:
    while True:
        q = _qload()
        now = dt.datetime.now()
        due = [x for x in q if x["status"] == "pending" and dt.datetime.fromisoformat(x["at"]) <= now]
        for x in due:
            print(f"[{now:%H:%M}] posting {Path(x['video']).name} (slot {x['at']})", flush=True)
            x["status"] = "posting"; _qsave(q)
            try:
                res = post(Path(x["video"]), x["caption"], live=live, cover_at=x.get("cover_at"))
                x.update(status="posted" if live else "pending", result=res)
                if not live:
                    print("  (dry run: left pending)")
            except Exception as exc:  # noqa: BLE001  network blips / Meta "ProcessingFailedError" are usually transient
                tries = x.get("tries", 0) + 1
                x.update(tries=tries, error=str(exc)[:400])
                if tries < int(os.getenv("IG_RETRIES", "12")):
                    x.update(status="pending", at=(dt.datetime.now() + dt.timedelta(minutes=15)).isoformat(timespec="minutes"))
                    print(f"  FAILED (try {tries}, again at {x['at']}): {exc}", flush=True)
                else:
                    x["status"] = "failed"
                    print(f"  FAILED for good: {exc}", flush=True)
            _qsave(q)
        if once:
            return
        time.sleep(60)


def _caption(a) -> str:
    if a.caption_file:
        return Path(a.caption_file).read_text(encoding="utf-8").strip()
    if a.caption:
        return a.caption
    side = Path(a.video).with_suffix(".caption.txt")
    if side.exists():
        return side.read_text(encoding="utf-8").strip()
    raise IGError("no caption: pass --caption / --caption-file or put <video>.caption.txt next to the video")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m social.instagram", description="Instagram Reels publisher")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("refresh")
    p = sub.add_parser("post")
    p.add_argument("video"); p.add_argument("--caption"); p.add_argument("--caption-file")
    p.add_argument("--cover-at", type=float); p.add_argument("--live", action="store_true")
    qp = sub.add_parser("queue").add_subparsers(dest="qcmd", required=True)
    qa = qp.add_parser("add")
    qa.add_argument("video"); qa.add_argument("--caption"); qa.add_argument("--caption-file")
    qa.add_argument("--at"); qa.add_argument("--next-slot", action="store_true"); qa.add_argument("--cover-at", type=float)
    qp.add_parser("list")
    qr = qp.add_parser("run")
    qr.add_argument("--once", action="store_true"); qr.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            ig = Instagram()
            acc = ig.account()
            print("account:", {k: v for k, v in acc.items() if k != "id"})
            print("publishing quota (24 h):", ig.quota())
        elif a.cmd == "refresh":
            r = Instagram().refresh_token()
            print("token refreshed; expires in", r.get("expires_in"), "s — put the new token in .env (not printed here)")
            (QDIR / "new_token.txt").parent.mkdir(parents=True, exist_ok=True)
            (QDIR / "new_token.txt").write_text(r.get("access_token", ""), encoding="utf-8")
        elif a.cmd == "post":
            post(Path(a.video), _caption(a), live=a.live, cover_at=a.cover_at)
        elif a.cmd == "queue":
            if a.qcmd == "add":
                it = queue_add(Path(a.video), _caption(a), at=a.at, cover_at=a.cover_at)
                print(f"queued {Path(it['video']).name} for {it['at']}")
            elif a.qcmd == "list":
                for x in _qload():
                    print(f"{x['at']}  {x['status']:8s}  {Path(x['video']).name}  "
                          f"{(x.get('result') or {}).get('permalink') or x.get('error', '')}")
            elif a.qcmd == "run":
                queue_run(live=a.live, once=a.once)
    except IGError as exc:
        print("ERROR:", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
