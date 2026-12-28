"""Runs the server against a pretend Anthropic API, through the real SDK. No key, no cost.

    python test_server.py
    python test_server.py --show     keep it open at http://localhost:8010 to look at (passcode: open sesame 12)
"""
import json
import os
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

CODE = "open sesame 12"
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
            "input": {"album_date": "2024-03-29", "events": events, "notes": "Couldn't find a video."}}


FIRST = [*search(1, "Test Artist Test Album announcement"), *fetch(1, "https://pitchfork.com/blocked", None), *fetch(2, PAGE, TEXT), submit(BAD)]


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
        blocks = FIRST if len(request["messages"]) == 1 else [submit(GOOD)]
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


def ask(port, path, body=None, **headers):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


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
        with tempfile.TemporaryDirectory() as tmp:
            s.serve(s.Runs(tmp, client, CODE), True, 8010).serve_forever()

    with tempfile.TemporaryDirectory() as tmp:
        runs = s.Runs(tmp, client, CODE, daily=3)
        port = background(s.serve(runs, True, 0))
        go = {"artist": "Test Artist", "album": "Test  Album", "mode": "web", "code": CODE}

        # Looking is open to anyone, and shows nothing secret.
        code, status = ask(port, "/api/status")
        assert code == 200 and status == {"can_run": True, "needs_code": True, "left": 3, "daily": 3, "job": None}
        assert len(ask(port, "/api/albums")[1]) == 3
        # Starting isn't.
        assert ask(port, "/api/run", {**go, "code": "wrong"})[0] == 403
        assert ask(port, "/api/run", {k: v for k, v in go.items() if k != "code"})[0] == 403
        assert ask(port, "/api/run", {**go, "code": ["x"]})[0] == 403
        assert ask(port, "/api/stop", {"code": "wrong"})[0] == 403
        for change in ({"artist": " "}, {"album": "../.."}, {"album": "x" * 81}, {"mode": "../web"}):
            assert ask(port, "/api/run", {**go, **change})[0] == 400, change
        assert ask(port, "/api/run", go, **{"Content-Type": "text/plain"})[0] == 415
        assert ask(port, "/api/run", {"x": "y" * 5000})[0] == 413
        assert ask(port, "/api/run", [1])[0] == 400
        assert not PretendAPI.seen and ask(port, "/api/status")[1]["left"] == 3  # none of that cost anything
        # Albums that are already mapped are free.
        assert ask(port, "/api/run", {**go, "artist": "TINASHE", "album": "popstar"})[1] == {"saved": "popstar"}

        # A whole run: search, one closed page, one open page, a bad quote sent back, then a good timeline.
        PretendAPI.pause = 0.05
        assert ask(port, "/api/run", go)[1] == {"started": "test-artist-test-album"}
        assert ask(port, "/api/run", {**go, "album": "Other"})[0] == 409
        job = finish(port)
        assert job["state"] == "done", job
        assert [x["kind"] for x in job["steps"]] == ["search", "shut", "read", "write", "fix", "write"], job["steps"]
        assert job["steps"][2]["outlet"] == "The Fader" and job["steps"][2]["text"] == "Test Artist Announces Test Album"
        sent = PretendAPI.seen[-1]["messages"]
        assert "aren't on the page" in json.dumps(sent[2]) and sent[1]["content"][0]["input"] == {"query": "Test Artist Test Album announcement"}
        new = next(a for a in ask(port, "/api/albums")[1] if a["id"] == "test-artist-test-album")
        assert new["checked"] is False and new["album"] == "Test Album" and new["notes"] == "Couldn't find a video."
        assert [x["name"] for x in new["stops"]] == ["Album announced", "Hidden", "Test Album"]
        assert ask(port, "/api/run", go)[1] == {"saved": "test-artist-test-album"}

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
        again = s.Runs(tmp, client, CODE, daily=3)
        assert again.status()["left"] == 0 and len(again.albums()) == 4

    with tempfile.TemporaryDirectory() as tmp:
        # On your own computer there's no passcode, so other websites have to be kept out.
        PretendAPI.mood = "good"
        port = background(s.serve(s.Runs(tmp, client), False, 0))
        for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}, {"Origin": "null"}):
            assert ask(port, "/api/run", go, **headers)[0] == 403, headers
        assert ask(port, "/api/run", go, Origin=f"http://127.0.0.1:{port}")[0] == 200
        assert finish(port)["state"] == "done"

    # It won't go online without a real passcode.
    for passcode in ("", "short"):
        done = subprocess.run([sys.executable, "server.py", "--online"], cwd=Path(__file__).parent, capture_output=True, text=True,
                              env={**os.environ, "PASSCODE": passcode}, timeout=20)
        assert done.returncode and "at least 12 characters" in done.stderr
    print("all server checks passed")


if __name__ == "__main__":
    main()
