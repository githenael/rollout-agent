"""Runs the server against a pretend Anthropic API, through the real SDK. No key, no cost.

    python test_server.py
    python test_server.py --show     keep it open at http://localhost:8010 to look at
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anthropic

import server as s
from test_youtube import PretendYouTube
from youtube import YouTube, link

CODE = secrets.token_urlsafe(18)  # new every time, so no real server can share it
PAGE = "https://www.thefader.com/2024/03/01/test-album"
TEXT = "Published March 1, 2024. Test Artist announced Test Album today and shared Hidden, a new single. Test Album is out March 29, 2024."


def event(date, kind, about, quote):
    return {"date": date, "kind": kind, "what": f"{about} happened", "about": about, "source_url": PAGE, "quote": quote}


ANNOUNCED = "Test Artist announced Test Album today and shared Hidden"
GOOD = [event("2024-03-01", "announcement", "Test Album", ANNOUNCED), event("2024-03-01", "single", "Hidden", ANNOUNCED),
        event("2024-03-29", "album", "Test Album", "Test Album is out March 29, 2024")]
BAD = [event("2024-03-01", "show", "Glasgow", "she played a show in Glasgow last night"), *GOOD]


def search(n, query):
    return [{"type": "server_tool_use", "id": f"srvtoolu_s{n}", "name": "web_search", "input": {"query": query}},
            {"type": "web_search_tool_result", "tool_use_id": f"srvtoolu_s{n}", "content": []}]


def fetch(n, url, text):
    body = {"type": "web_fetch_result", "url": url, "retrieved_at": "2026-12-28T00:00:00Z", "content": {
        "type": "document", "title": "Test Artist Announces Test Album", "source": {"type": "text", "media_type": "text/plain", "data": text}}} \
        if text else {"type": "web_fetch_tool_result_error", "error_code": "url_not_accessible"}
    return [{"type": "server_tool_use", "id": f"srvtoolu_f{n}", "name": "web_fetch", "input": {"url": url}},
            {"type": "web_fetch_tool_result", "tool_use_id": f"srvtoolu_f{n}", "content": body}]


def submit(events):
    return {"type": "tool_use", "id": "toolu_1", "name": "submit_timeline",
            "input": {"album_date": "2024-03-29", "events": events, "notes": "Couldn't find a video.",
                      "artist_name": "Test Artist", "album_name": "Test Album"}}


FIRST = [*search(1, "Test Artist Test Album announcement"), *fetch(1, "https://pitchfork.com/blocked", None), *fetch(2, PAGE, TEXT), submit(BAD)]


def look(n, name, **given):
    return {"type": "tool_use", "id": f"toolu_y{n}", "name": name, "input": given}


# Finds the channel and lists its uploads, then dates a video a week wrong and has to fix it.
VIDEO = {"date": "2024-03-01", "kind": "video", "what": "The Nasty video came out", "about": "Nasty",
         "source_url": link("aaaaaaaaaa1"), "quote": "Nasty"}
WATCHED = [[look(1, "find_youtube_channels", query="Test Artist")],
           [look(2, "list_youtube_videos", channel_id="UCreal", start="2024-01-01", end="2024-06-30")],
           [{**submit([{**VIDEO, "date": "2024-04-02"}]), "input": {**submit([VIDEO])["input"], "album_date": "2024-06-01"}}],
           [{**submit([]), "input": {**submit([{**VIDEO, "date": "2024-04-12"}])["input"], "album_date": "2024-06-01"}}], [submit([])]]


class PretendAPI(BaseHTTPRequestHandler):
    """Streams scripted replies in the API's own format. The second reply depends on the first being sent back intact."""
    pause, mood, seen = 0.0, "good", []

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        PretendAPI.seen.append(request)
        if PretendAPI.mood == "broke":
            data = json.dumps({"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low SECRET"}}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        turn = len(request["messages"]) // 2
        blocks = FIRST if turn == 0 else [submit(GOOD)]
        if PretendAPI.mood == "youtube":
            blocks = WATCHED[turn]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            self.say("message_start", message={"id": "msg_1", "type": "message", "role": "assistant", "model": "test", "content": [],
                                               "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1}})
            for i, block in enumerate(blocks):
                time.sleep(PretendAPI.pause)
                typed = "input" in block
                self.say("content_block_start", index=i, content_block={**block, "input": {}} if typed else block)
                if typed:
                    self.say("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(block["input"])})
                self.say("content_block_stop", index=i)
            self.say("message_delta", delta={"stop_reason": "tool_use", "stop_sequence": None}, usage={"output_tokens": 50})
            self.say("message_stop")
        except (BrokenPipeError, ConnectionResetError):
            pass  # a stopped run hangs up

    def say(self, kind, **body):
        self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **body})}\n\n".encode())
        self.wfile.flush()

    def log_message(self, *args):
        pass


def background(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


HEARD = []  # every reply the server gives, to search for secrets at the end


def ask(port, path, body=None, **headers):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request) as reply:
            status, text = reply.status, reply.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    HEARD.append(text)
    return status, json.loads(text)


def raw(port, line):
    """One request sent exactly as written, since a browser would tidy up a sneaky path first."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
        s.sendall(f"{line} HTTP/1.0\r\nHost: x\r\n\r\n".encode())
        return b"".join(iter(lambda: s.recv(65536), b""))


def break_in():
    """Everything someone without the passcode might try, and everywhere it might leak."""
    PretendAPI.pause, PretendAPI.mood = 0, "good"
    api = background(ThreadingHTTPServer(("127.0.0.1", 0), PretendAPI))
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        env = {**os.environ, "PASSCODE": CODE, "ANTHROPIC_API_KEY": "secret-key-" + CODE[::-1], "YOUTUBE_API_KEY": "youtube-" + CODE[::-1], "PORT": "8011", "DATA_DIR": str(data),
               "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{api}", "DAILY_RUNS": "50"}
        with open(Path(tmp) / "log.txt", "wb") as log:
            process = subprocess.Popen([sys.executable, "server.py", "--online"], cwd=Path(__file__).parent, env=env, stdout=log, stderr=log)
        try:
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", 8011), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            port, before, asked = 8011, set(Path(tmp).iterdir()), len(PretendAPI.seen)
            go = {"artist": "Test Artist", "album": "Test Album", "mode": "web", "code": CODE}

            # Files outside web/ can't be fetched.
            for path in ("/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "/../../../../etc/passwd", "//etc/passwd", "/..%5cserver.py",
                         "/data/starts.json", "/../results/", "/.git/config", "/proc/self/environ"):
                reply = raw(port, f"GET {path}")
                HEARD.append(reply)
                assert b" 404 " in reply.split(b"\r\n")[0] + b" ", (path, reply[:80])

            # Database, shell, template and path tricks in every box are just text.
            tricks = ["' OR '1'='1", "'; DROP TABLE runs; --", f"$(touch {tmp}/hacked)", f"`touch {tmp}/hacked`", f"; touch {tmp}/hacked #",
                      f"| touch {tmp}/hacked", "../../../../etc/passwd", "{{7*7}}", "${7*7}", "<script>alert(1)</script>"]
            for trick in tricks[:4]:
                assert ask(port, "/api/run", {**go, "code": trick})[0] == 403, trick
            for odd in (None, True, 0, [], {}):  # not even text
                assert ask(port, "/api/run", {**go, "code": odd})[0] == 403, odd
            for trick in tricks:
                status, reply = ask(port, "/api/run", {**go, "artist": trick, "album": trick})
                assert status == 200, (trick, reply)
                finish(port)
            for bad in ("x\u0000y", "\ud800", "a\nb", ["a"], {"a": 1}, None):
                assert ask(port, "/api/run", {**go, "artist": bad})[0] == 400, bad
            assert set(Path(tmp).iterdir()) == before, "something was written outside the data folder"
            assert all(p.suffix in (".json", ".jsonl") for p in data.rglob("*") if p.is_file())

            # A run that works, and one that fails with an error.
            ask(port, "/api/run", go)
            assert finish(port)["state"] == "done"
            PretendAPI.mood = "broke"
            ask(port, "/api/run", {**go, "album": "Broke"})
            assert finish(port)["state"] == "failed"

            # 60 guesses at once: nine went wrong above, so one more is looked at and the rest are shut out.
            results = []
            crowd = [threading.Thread(target=lambda i=i: results.append(ask(port, "/api/run", {**go, "code": f"guess {i}"})[0])) for i in range(60)]
            for t in crowd:
                t.start()
            for t in crowd:
                t.join()
            assert sorted(results) == [403] + [429] * 59, results
            assert ask(port, "/api/run", go)[0] == 429  # even the right one waits, or the lock would confirm it
            assert ask(port, "/api/status")[0] == 200   # looking still works

            head = raw(port, "GET /index.html").split(b"\r\n\r\n")[0].decode()
            for name, value in s.HEADERS.items():
                assert f"{name}: {value}" in head
            assert "Python" not in head
        finally:
            process.terminate()
            process.wait(10)

        # Now look for the passcode and the key everywhere they could have ended up.
        places = {"replies": b"".join(HEARD), "server log": (Path(tmp) / "log.txt").read_bytes(),
                  "what the model saw": json.dumps(PretendAPI.seen[asked:]).encode(), **{p.name: p.read_bytes() for p in data.rglob("*") if p.is_file()}}
        assert len(places) > 10 and b"run failed" in places["server log"]
        for place, text in places.items():
            for secret in (CODE, CODE[::-1]):
                assert secret.encode() not in text, f"found a secret in {place}"
    vercel = json.loads((Path(__file__).parent / "web" / "vercel.json").read_text())
    assert {h["key"]: h["value"] for h in vercel["headers"][0]["headers"]} == s.HEADERS


def finish(port):
    for _ in range(200):
        job = ask(port, "/api/status")[1]["job"]
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("never finished")


def main():
    api = background(ThreadingHTTPServer(("127.0.0.1", 0), PretendAPI))
    client = anthropic.Anthropic(api_key="not-a-key", base_url=f"http://127.0.0.1:{api}", max_retries=0)
    if "--show" in sys.argv:
        PretendAPI.pause = 1.2
        print(f"http://localhost:8010, passcode {CODE}", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            s.serve(s.Runs(tmp, client, CODE), True, 8010).serve_forever()

    with tempfile.TemporaryDirectory() as tmp:
        runs = s.Runs(tmp, client, CODE, daily=4)
        port = background(s.serve(runs, True, 0))
        go = {"artist": "test artist", "album": "test  album", "mode": "web", "code": CODE}

        # Looking is open to anyone, and shows nothing secret.
        code, status = ask(port, "/api/status")
        assert code == 200 and status == {"can_run": True, "needs_code": True, "left": 4, "daily": 4, "job": None}
        assert len(ask(port, "/api/albums")[1]) == 3
        # Starting isn't.
        assert ask(port, "/api/run", {**go, "code": "wrong"})[0] == 403
        assert ask(port, "/api/run", {k: v for k, v in go.items() if k != "code"})[0] == 403
        assert ask(port, "/api/run", {**go, "code": "x"})[0] == 403
        assert ask(port, "/api/stop", {"code": "wrong"})[0] == 403
        for change in ({"artist": " "}, {"album": "../.."}, {"album": "x" * 81}, {"mode": "../web"}):
            assert ask(port, "/api/run", {**go, **change})[0] == 400, change
        assert ask(port, "/api/run", go, **{"Content-Type": "text/plain"})[0] == 415
        assert ask(port, "/api/run", {"x": "y" * 5000})[0] == 413
        assert ask(port, "/api/run", [1])[0] == 400
        assert not PretendAPI.seen and ask(port, "/api/status")[1]["left"] == 4  # none of that cost anything
        # Albums that are already mapped are free.
        assert ask(port, "/api/run", {**go, "artist": "TINASHE", "album": "popstar"})[1] == {"saved": "popstar"}

        # A whole run: search, one closed page, one open page, a bad quote sent back, then a good timeline.
        PretendAPI.pause = 0.05
        assert ask(port, "/api/run", go)[1] == {"started": "test-artist-test-album"}
        assert ask(port, "/api/run", {**go, "album": "Other"})[0] == 409
        job = finish(port)
        assert job["state"] == "done", job
        assert [x["kind"] for x in job["steps"]] == ["search", "shut", "read", "write", "fix", "write", "again", "write"], job["steps"]
        assert job["steps"][2]["outlet"] == "The Fader" and job["steps"][2]["text"] == "Test Artist Announces Test Album"
        sent = PretendAPI.seen[-2]["messages"]
        assert "aren't on the page" in json.dumps(sent[2]) and sent[1]["content"][0]["input"] == {"query": "Test Artist Test Album announcement"}
        new = next(a for a in ask(port, "/api/albums")[1] if a["id"] == "test-artist-test-album")
        assert new["checked"] is False and new["album"] == "Test Album" and new["notes"] == "Couldn't find a video."
        assert [x["name"] for x in new["stops"]] == ["Album announced", "Hidden", "Test Album"]
        assert ask(port, "/api/run", go)[1] == {"saved": "test-artist-test-album"}
        assert new["assumption"] == ""

        # Asking for something else, like a song, gets the album it's on, and the map says so.
        ask(port, "/api/run", {**go, "album": "Hidden"})
        finish(port)
        guess = next(a for a in ask(port, "/api/albums")[1] if a["id"] == "test-artist-hidden")
        assert guess["assumption"] == "You asked for “Hidden”. This map covers Test Album."
        (Path(tmp) / "web" / "test-artist-hidden.json").unlink()

        # Stopping, failing, and the limit. Both still count, since both can cost money.
        PretendAPI.pause = 0.3
        ask(port, "/api/run", {**go, "album": "Two"})
        ask(port, "/api/stop", {"code": CODE})
        assert finish(port)["error"] == "You stopped this run."
        PretendAPI.pause, PretendAPI.mood = 0, "broke"
        ask(port, "/api/run", {**go, "album": "Three"})
        job = finish(port)
        assert job["error"] == "The Anthropic account is out of credit." and "SECRET" not in json.dumps(job)
        assert ask(port, "/api/run", {**go, "album": "Four"})[0] == 429
        assert len(ask(port, "/api/albums")[1]) == 4  # neither left a half-made map
        # The limit and the maps survive a restart.
        again = s.Runs(tmp, client, CODE, daily=4)
        assert again.status()["left"] == 0 and len(again.albums()) == 4

    with tempfile.TemporaryDirectory() as tmp:
        # On your own computer there's no passcode, so other websites have to be kept out.
        PretendAPI.mood = "good"
        port = background(s.serve(s.Runs(tmp, client), False, 0))
        for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}, {"Origin": "null"}):
            assert ask(port, "/api/run", go, **headers)[0] == 403, headers
        assert ask(port, "/api/run", go, Origin=f"http://127.0.0.1:{port}")[0] == 200
        assert finish(port)["state"] == "done"

    with tempfile.TemporaryDirectory() as tmp:
        # The same with YouTube switched on.
        PretendAPI.mood, start = "youtube", len(PretendAPI.seen)
        videos = background(ThreadingHTTPServer(("127.0.0.1", 0), PretendYouTube))
        port = background(s.serve(s.Runs(tmp, client, youtube=YouTube("yt-" + CODE, f"http://127.0.0.1:{videos}/")), False, 0))
        ask(port, "/api/run", go)
        job = finish(port)
        assert job["state"] == "done" and [x["text"] for x in job["steps"]] == [
            "Looked for Test Artist on YouTube", "Checked 2 YouTube videos by Tinashe", "Writing the timeline",
            "Some entries didn't match their page, so they went back to be fixed", "Writing the timeline",
            "Looking again at April 13, 2024 to May 31, 2024, which came up empty", "Writing the timeline"], job
        stop = next(a for a in ask(port, "/api/albums")[1] if a["id"] == "test-artist-test-album")["stops"][0]
        assert (stop["name"], stop["date"], stop["sources"][0]["dated"]) == ("Nasty video", "2024-04-12", True)
        path = Path(tmp) / "web" / "test-artist-test-album.json"
        assert json.loads(path.read_text())["youtube_checked"]
        everything = [json.dumps(PretendAPI.seen[start:]), *(p.read_text() for p in Path(tmp).rglob("*") if p.is_file())]
        assert all("yt-" + CODE not in x for x in everything) and "went up on 2024-04-12" in everything[0]
        assert all(r["cache_control"] == {"type": "ephemeral"} and len(r["tools"]) == 5 for r in PretendAPI.seen[start:])
        path.unlink()

        # If YouTube is down, the run carries on without it.
        WATCHED[2:] = [[*FIRST[:-1], submit(GOOD)], [submit([])]]
        PretendYouTube.status = 500
        ask(port, "/api/run", go)
        assert finish(port)["state"] == "done" and "youtube_checked" not in json.loads(path.read_text())
        PretendYouTube.status = 200

        # Press runs only read the press.
        PretendAPI.mood, start = "good", len(PretendAPI.seen)
        ask(port, "/api/run", {**go, "album": "Press", "mode": "press"})
        finish(port)
        assert len(PretendAPI.seen[start]["tools"]) == 3

    break_in()

    # It won't go online without a real passcode.
    for passcode in ("", "short"):
        done = subprocess.run([sys.executable, "server.py", "--online"], cwd=Path(__file__).parent, capture_output=True, text=True,
                              env={**os.environ, "PASSCODE": passcode}, timeout=20)
        assert done.returncode and "at least 12 characters" in done.stderr
    print("all server checks passed")


if __name__ == "__main__":
    main()
