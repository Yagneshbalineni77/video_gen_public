"""End-to-end test of social.instagram against a local mock of the Instagram Graph API (no network, no token).
Checks: container creation params, resumable upload headers + bytes, processing poll, publish, permalink, quota,
posted log, token never printed.  run: python tests/test_instagram_mock.py <some_video.mp4>"""
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TOKEN = "TESTTOKEN_abc123_secret"
SEEN = {"uploaded": 0, "polls": 0, "create": None, "headers": None}


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        assert q.get("access_token") == [TOKEN], "token missing"
        if u.path.endswith("/content_publishing_limit"):
            return self._json(200, {"data": [{"config": {"quota_total": 100}, "quota_usage": 3}]})
        if u.path.endswith("/C1"):
            SEEN["polls"] += 1
            return self._json(200, {"status_code": "FINISHED" if SEEN["polls"] >= 2 else "IN_PROGRESS"})
        if u.path.endswith("/M1"):
            return self._json(200, {"permalink": "https://www.instagram.com/reel/TEST/", "timestamp": "now"})
        if u.path.endswith("/1784"):
            return self._json(200, {"username": "test_account", "account_type": "MEDIA_CREATOR"})
        return self._json(404, {"error": {"message": "unknown " + u.path}})

    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path.startswith("/rupload/"):
            n = int(self.headers["Content-Length"] or 0)
            data = self.rfile.read(n)
            SEEN["uploaded"] = len(data)
            SEEN["headers"] = {k: self.headers[k] for k in ("Authorization", "offset", "file_size")}
            return self._json(200, {"success": True})
        assert q.get("access_token") == [TOKEN]
        if u.path.endswith("/1784/media"):
            SEEN["create"] = {k: v[0] for k, v in q.items() if k != "access_token"}
            return self._json(200, {"id": "C1", "uri": f"http://127.0.0.1:{PORT}/rupload/C1"})
        if u.path.endswith("/1784/media_publish"):
            assert q["creation_id"] == ["C1"]
            return self._json(200, {"id": "M1"})
        return self._json(404, {"error": {"message": "unknown"}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmpq = tempfile.mkdtemp()
os.environ.update(IG_ACCESS_TOKEN=TOKEN, IG_USER_ID="1784", IG_API_BASE=f"http://127.0.0.1:{PORT}/v21.0",
                  IG_RUPLOAD_BASE=f"http://127.0.0.1:{PORT}/rupload", IG_QUEUE_DIR=tmpq)
import importlib  # noqa: E402
import social.instagram as ig  # noqa: E402
importlib.reload(ig)

video = Path(sys.argv[1])
buf = io.StringIO()
with redirect_stdout(buf):
    rc = ig.main(["post", str(video), "--caption", "Test reel #dadikikahani", "--live", "--cover-at", "1.5"])
    rc2 = ig.main(["check"])
out = buf.getvalue()
print(out)
ready = video.with_suffix(".ig.mp4") if video.with_suffix(".ig.mp4").exists() else video
ok = [
    ("exit code 0", rc == 0 and rc2 == 0),
    ("REELS + resumable + caption + share_to_feed + thumb_offset", SEEN["create"] == {
        "media_type": "REELS", "upload_type": "resumable", "caption": "Test reel #dadikikahani",
        "share_to_feed": "true", "thumb_offset": "1500"}),
    ("upload headers", SEEN["headers"] == {"Authorization": f"OAuth {TOKEN}", "offset": "0",
                                           "file_size": str(ready.stat().st_size)}),
    ("all bytes uploaded", SEEN["uploaded"] == ready.stat().st_size),
    ("polled until FINISHED", SEEN["polls"] >= 2),
    ("permalink reported", "https://www.instagram.com/reel/TEST/" in out),
    ("posted log written", (Path(tmpq) / "posted.jsonl").exists()),
    ("token never printed", TOKEN not in out),
]
for name, good in ok:
    print(("PASS " if good else "FAIL ") + name)
srv.shutdown()
sys.exit(0 if all(g for _, g in ok) else 1)
