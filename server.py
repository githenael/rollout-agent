"""Runs the timeline agent from a web page, and shows the finished maps.

    python server.py             on your own computer: http://localhost:8000, no passcode
    python server.py --online    on a server: anyone can look, only the passcode can start a run

Settings, all from the environment:
    ANTHROPIC_API_KEY   needed to start runs. It stays here and is never sent to the page
    YOUTUBE_API_KEY     optional. Adds exact upload dates from YouTube to web runs
    PASSCODE            needed with --online, at least 12 characters
    DAILY_RUNS          most runs in any 24 hours, 5 unless set
    DATA_DIR            where finished maps are saved, timelines/ unless set
    PORT                8000 unless set
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
import threading
import time
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent import HERE, slug
from build_web import build, outlet
from timeline import MODES, on_page, opened, run
from youtube import YouTube, refresh

SHIPPED = HERE / "results" / "timeline"
DAY = 24 * 60 * 60
MAX_MINUTES = 20
MAX_WRONG, WRONG_MINUTES = 10, 15  # wrong passcodes before everyone has to wait
MAX_NAME = 80


# Sent with every page. Only this site's own scripts run, they can only talk to this site, and no
# other site can put it in a frame. web/vercel.json sends the same ones.
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "font-src 'self'; img-src 'self' data:; connect-src 'self'; form-action 'self'; "
                               "base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
}


class Refused(Exception):
    """Something the person can act on. The message is shown on the page."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Stopped(Exception):
    pass


def friendly(error):
    """What to show when a run fails. The full error only goes to the server's own log."""
    if isinstance(error, Stopped):
        return str(error)
    status, text = getattr(error, "status_code", None), str(error).lower()
    if "credit balance" in text:
        return "The Anthropic account is out of credit."
    if status in (401, 403) or "api_key" in text:
        return "Anthropic didn't accept the API key."
    if status in (429, 529):
        return "Anthropic is too busy right now. Try again in a few minutes."
    return "The run failed. The server's log says why."


def fingerprint(text):
    return hashlib.sha256(str(text).encode("utf-8", "replace")).digest()


class Runs:
    """Starts runs, one at a time, and keeps track of what the current one is doing."""

    def __init__(self, data, client, passcode="", daily=5, youtube=None):
        self.data, self.client, self.daily, self.youtube = Path(data), client, daily, youtube
        self.passcode = passcode and fingerprint(passcode)  # the passcode itself isn't kept
        self.lock, self.door = threading.Lock(), threading.Lock()
        self.wrong = []
        self.job = None
        self.data.mkdir(parents=True, exist_ok=True)

    # ----- limits -----

    def starts(self):
        """When runs were started in the last 24 hours. Failed runs count, since they cost money too."""
        try:
            times = json.loads((self.data / "starts.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            times = []
        return [t for t in times if t > time.time() - DAY]

    def check(self, code):
        """Raises Refused unless the passcode is right. One at a time, so guesses can't race past the limit."""
        if not self.passcode:
            return
        with self.door:
            now = time.time()
            self.wrong = [t for t in self.wrong if t > now - WRONG_MINUTES * 60]
            if len(self.wrong) >= MAX_WRONG:
                wait = max(1, round((self.wrong[0] + WRONG_MINUTES * 60 - now) / 60))
                raise Refused(429, f"Too many wrong passcodes. Try again in {wait} minute{'s' if wait != 1 else ''}.")
            right = hmac.compare_digest(fingerprint(code), self.passcode)
            if not right:
                self.wrong.append(now)
        if not right:
            raise Refused(403, "That passcode isn't right.")

    # ----- albums -----

    def albums(self):
        return build(SHIPPED, self.data)

    def saved(self, artist, album):
        name = slug(artist, album)
        if any((folder / mode / f"{name}.json").exists() for folder in (SHIPPED, self.data) for mode in MODES):
            return slug("", album) if any((SHIPPED / mode / f"{name}.json").exists() for mode in MODES) else name
        # Someone may have found it by another name, such as a song on it.
        return next((a["id"] for a in self.albums() if slug(a["artist"], a["album"]) == name), None)

    # ----- runs -----

    def start(self, artist, album, mode, code):
        self.check(code)
        if not all(isinstance(x, str) and x.isprintable() for x in (artist, album)):
            raise Refused(400, "Type an artist and an album.")
        artist, album = (" ".join(x.split()) for x in (artist, album))
        name = slug(artist, album)
        if not slug("", artist) or not slug("", album):
            raise Refused(400, "Type an artist and an album.")
        if max(len(artist), len(album)) > MAX_NAME or len(name.encode()) > 200:
            raise Refused(400, "That name is too long.")
        if mode not in MODES:
            raise Refused(400, "Pick where to look.")
        if have := self.saved(artist, album):
            return {"saved": have}
        if not self.client:
            raise Refused(503, "This server has no API key, so it can only show finished maps.")
        with self.lock:
            if self.job and self.job["state"] == "running":
                raise Refused(409, "Another album is being mapped. Wait for it to finish.")
            starts = self.starts()
            if len(starts) >= self.daily:
                hours = max(1, round((starts[0] + DAY - time.time()) / 3600))
                raise Refused(429, f"That's all {self.daily} runs for now. The next one opens in about "
                                   f"{hours} hour{'s' if hours != 1 else ''}.")
            (self.data / "starts.json").write_text(json.dumps([*starts, time.time()]), encoding="utf-8")
            self.job = {"state": "running", "artist": artist, "album": album, "started": time.time(),
                        "seconds": 0, "steps": [], "id": name, "error": "", "stop": False}
            threading.Thread(target=self.work, args=(self.job, mode), daemon=True).start()
        return {"started": name}

    def stop(self, code):
        self.check(code)
        if self.job and self.job["state"] == "running":
            self.job["stop"] = True

    def work(self, job, mode):
        folder = self.data / mode
        folder.mkdir(parents=True, exist_ok=True)
        path, asked = folder / f"{job['id']}.json", {}

        def note(kind, text, **more):
            job["steps"].append({"kind": kind, "text": text, **more})

        def watch(event):
            if job["stop"]:
                raise Stopped("You stopped this run.")
            if time.time() - job["started"] > MAX_MINUTES * 60:
                raise Stopped(f"This run passed {MAX_MINUTES} minutes, so it was stopped.")
            if event.type == "content_block_start" and event.content_block.type == "tool_use" \
                    and event.content_block.name == "submit_timeline":
                note("write", "Writing the timeline")
            if event.type != "content_block_stop":
                return
            block = event.content_block
            if block.type == "server_tool_use" and block.name == "web_search":
                note("search", str(block.input.get("query", "")))
            elif block.type == "server_tool_use" and block.name == "web_fetch":
                asked[block.id] = str(block.input.get("url", ""))
            elif block.type == "web_fetch_tool_result":
                page = opened(block)
                url = page[0] if page else asked.get(block.tool_use_id, "")
                if url.startswith(("http://", "https://")):
                    note("read" if page else "shut", page[1].split("\n")[0].strip() if page else "",
                         outlet=outlet(url), url=url)

        try:
            with open(folder / f"{job['id']}.log.jsonl", "w", encoding="utf-8") as f:
                def log(event):
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
                    f.flush()
                    if "rejected" in event:
                        note("fix", "Some entries didn't match their page, so they went back to be fixed")
                    if "looking_again" in event:
                        note("again", f"Looking again at {event['looking_again']}, which came up empty")
                    if "youtube" in event:
                        note("videos", event["youtube"])
                    if "youtube_error" in event:
                        note("videos", "YouTube couldn't be checked")
                answer = run(self.client, job["artist"], job["album"], log, mode, watch,
                             self.youtube if mode == "web" else None)
            # Written beside the final name first, so a half-written map is never shown.
            part = path.with_suffix(".part")
            part.write_text(json.dumps(answer, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            part.replace(path)
            job["state"] = "done"
        except Exception as error:
            print(f"run failed: {job['id']}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            job["error"] = friendly(error)
            job["state"] = "failed"
        job["seconds"] = round(time.time() - job["started"])

    def status(self):
        job = self.job
        return {
            "can_run": bool(self.client), "needs_code": bool(self.passcode),
            "left": max(0, self.daily - len(self.starts())), "daily": self.daily,
            "job": job and {**{k: job[k] for k in ("state", "artist", "album", "steps", "id", "error")},
                            "seconds": round(time.time() - job["started"]) if job["state"] == "running" else job["seconds"]},
        }


class Handler(SimpleHTTPRequestHandler):
    timeout = 30
    server_version, sys_version = "RolloutMap", ""

    def __init__(self, *args, runs, online, **kwargs):
        self.runs, self.online = runs, online
        super().__init__(*args, directory=str(HERE / "web"), **kwargs)

    def allowed(self):
        """On your own computer, only this page may use the key, not some other site you have open."""
        if self.online:
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        return host in ("localhost", "127.0.0.1") and origin in (None, f"http://{self.headers.get('Host')}")

    def answer(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if not path.startswith("/api/"):
            return super().do_GET()
        if not self.allowed():
            return self.answer(403, {"error": "Open this page at localhost."})
        if path == "/api/status":
            return self.answer(200, self.runs.status())
        if path == "/api/albums":
            return self.answer(200, self.runs.albums())
        self.answer(404, {"error": "Nothing here."})

    def do_POST(self):
        try:
            if not self.allowed():
                raise Refused(403, "Open this page at localhost.")
            # Another site can't send this type without asking first, and the answer is no.
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Refused(415, "Send JSON.")
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                size = -1
            if not 0 <= size <= 4096:
                self.close_connection = True
                raise Refused(413, "That request is too big.")
            try:
                body = json.loads(self.rfile.read(size))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise Refused(400, "That isn't valid JSON.")
            code = body.get("code", "")
            if self.path == "/api/run":
                return self.answer(200, self.runs.start(body.get("artist", ""), body.get("album", ""), body.get("mode"), code))
            if self.path == "/api/stop":
                self.runs.stop(code)
                return self.answer(200, {})
            raise Refused(404, "Nothing here.")
        except Refused as error:
            self.answer(error.status, {"error": str(error)})

    def log_message(self, *args):
        """Nothing about requests is logged, so a passcode can't end up in the logs."""


def serve(runs, online, port):
    host = "0.0.0.0" if online else "127.0.0.1"
    return ThreadingHTTPServer((host, port), partial(Handler, runs=runs, online=online))


def keep_fresh(runs):
    """YouTube's data has to be checked again within 30 days, so look once a day."""
    while True:
        try:
            refresh(runs.data, runs.youtube, on_page)
        except Exception as error:
            print(f"refresh failed: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        time.sleep(DAY)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--online", action="store_true", help="accept visitors. Needs PASSCODE")
    online = p.parse_args().online
    # Taken out of the environment, so nothing started later can read it there.
    passcode = os.environ.pop("PASSCODE", "").strip()
    if not online:
        passcode = ""
    if online and len(passcode) < 12:
        sys.exit("Set PASSCODE to at least 12 characters before going online, or anyone could spend your API key.")
    key = os.environ.pop("YOUTUBE_API_KEY", "").strip()
    youtube = YouTube(key) if key else None
    client = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        import anthropic
        client = anthropic.Anthropic()
    else:
        print("ANTHROPIC_API_KEY isn't set, so this only shows finished maps.")
    port = int(os.environ.get("PORT", 8000))
    runs = Runs(os.environ.get("DATA_DIR") or HERE / "timelines", client, passcode, int(os.environ.get("DAILY_RUNS", 5)), youtube)
    threading.Thread(target=keep_fresh, args=(runs,), daemon=True).start()
    try:
        server = serve(runs, online, port)
    except OSError:
        sys.exit(f"Port {port} is in use. Try: PORT={port + 1} python server.py")
    print(f"Rollout Map is running at http://localhost:{port}. Press Control + C to stop.", flush=True)
    if not online:
        webbrowser.open(f"http://localhost:{port}/{'#new' if client else ''}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
