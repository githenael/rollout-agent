"""Checks the YouTube lookups against a pretend YouTube. No key needed."""
import datetime as dt
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import timeline as t
import youtube as yt

KEY = "secret-youtube-key"
VIDEOS = [("aaaaaaaaaa1", "Nasty", "2024-04-12"), ("aaaaaaaaaa2", "Getting No Sleep (Official Video)", "2024-05-31"),
          ("aaaaaaaaaa3", "Old song", "2020-01-01")]


class PretendYouTube(BaseHTTPRequestHandler):
    seen, gone, status = [], set(), 200

    def do_GET(self):
        PretendYouTube.seen.append((self.path, self.headers.get("X-Goog-Api-Key")))
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        name = url.path.rsplit("/", 1)[1]
        if name == "search":
            body = {"items": [{"id": {"channelId": "UCfan"}}, {"id": {"channelId": "UCreal"}}]}
        elif name == "channels":
            body = {"items": [{"id": c, "snippet": {"title": c, "customUrl": "@" + c}, "statistics": {"subscriberCount": "5"},
                               "contentDetails": {"relatedPlaylists": {"uploads": "UUreal"}}} for c in ("UCreal", "UCfan") if c in q["id"]]}
        elif name == "playlistItems":  # one per page, newest first
            i = int(q.get("pageToken", 0))
            v, title, day = sorted(VIDEOS, key=lambda v: v[2], reverse=True)[i]
            body = {"items": [{"snippet": {"title": title, "channelTitle": "Tinashe", "description": "Out now"},
                               "contentDetails": {"videoId": v, "videoPublishedAt": day + "T04:00:00Z"}}]}
            if i + 1 < len(VIDEOS):
                body["nextPageToken"] = str(i + 1)
        else:
            body = {"items": [{"id": v, "snippet": {"title": title, "channelTitle": "Tinashe", "publishedAt": day + "T04:00:00Z", "description": ""},
                               "contentDetails": {"duration": "PT14S" if v.endswith("1") else "PT3M5S"}}
                              for v, title, day in VIDEOS if v in q["id"] and v not in PretendYouTube.gone]}
        data = json.dumps(body if PretendYouTube.status == 200 else {"error": {"message": f"bad key {KEY}"}}).encode()
        self.send_response(PretendYouTube.status)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def fails(f, *args, **kwargs):
    try:
        f(*args, **kwargs)
    except (yt.YouTubeError, ValueError) as error:
        return str(error)
    raise AssertionError("should have failed")


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), PretendYouTube)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    y = yt.YouTube(KEY, f"http://127.0.0.1:{server.server_address[1]}/")

    assert [c["channel_id"] for c in y.channels("tinashe & co")] == ["UCfan", "UCreal"]
    pages = {}
    told, line = yt.use(y, "list_youtube_videos", {"channel_id": "UCreal", "start": "2024-03-01", "end": "2024-08-16"}, pages)
    nasty, sleep = yt.link("aaaaaaaaaa1"), yt.link("aaaaaaaaaa2")
    assert list(pages) == [nasty, sleep] and "Old song" not in told and "Published 2024-04-12" in told
    assert line == "Checked 2 YouTube videos by Tinashe"
    # How long each runs helps tell a teaser from the real video.
    assert f"{nasty} (0:14 long)\n" in told and f"{sleep} (3:05 long)\n" in told
    assert [yt.length(x) for x in ("PT1H2M3S", "PT45S", "P0D", None)] == ["62:03", "0:45", "", ""]
    assert "No uploads" in yt.use(y, "list_youtube_videos", {"channel_id": "UCreal", "start": "2022-01-01", "end": "2022-02-01"}, {})[0]
    fails(yt.use, y, "list_youtube_videos", {"channel_id": "UCreal", "start": "last week", "end": "2022-02-01"}, {})

    # A one-word title is proof for a video, but the date has to be the day it went up.
    entry = {"date": "2024-04-12", "kind": "video", "what": "Nasty came out", "about": "Nasty", "source_url": nasty, "quote": "Nasty"}
    done = t.submit_timeline(pages, "2024-08-16", [entry], "")
    assert done["events"][0]["date_on_page"] and done["titles"] == {nasty: "Nasty"}
    t.submit_timeline(pages, "2024-08-16", [{**entry, "date": "2024-04-11"}], "")  # time zones
    assert "went up on 2024-04-12" in fails(t.submit_timeline, pages, "2024-08-16", [{**entry, "date": "2024-04-20"}], "")
    assert "aren't on the page" in fails(t.submit_timeline, pages, "2024-08-16", [{**entry, "quote": "Nasty girl"}], "")
    assert not t.on_page("Nasty", "Nasty\nAn ordinary article about Nasty")

    # The tools and instructions only exist with a key.
    assert [x["name"] for x in t.tools("web")] == ["submit_timeline", "web_search", "web_fetch"]
    assert len(t.tools("web", youtube=y)) == 5

    # The key is never in an address or an error.
    for PretendYouTube.status in (400, 403, 404, 429, 500):
        assert KEY not in fails(y.channels, "x")
    PretendYouTube.status = 200
    assert KEY not in fails(yt.YouTube(KEY, "http://127.0.0.1:1/").channels, "x")
    assert all(KEY not in path and key == KEY for path, key in PretendYouTube.seen)

    # Saved entries are checked again before 30 days, and go if the video is gone or can't be checked.
    article = {**entry, "source_url": "https://a.com/x", "quote": "from an ordinary article"}
    day = dt.date(2026, 12, 1)

    def later(days, youtube, gone=(), status=200):
        PretendYouTube.gone, PretendYouTube.status = set(gone), status
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "web" / "a.json"
            path.parent.mkdir()
            path.with_suffix(".log.jsonl").write_text("{}")
            path.write_text(json.dumps({"events": [entry, article], "titles": {nasty: "Nasty", "https://a.com/x": "A"}, "youtube_checked": "2026-12-01"}))
            yt.refresh(Path(tmp), youtube, t.on_page, day + dt.timedelta(days=days))
            run = json.loads(path.read_text())
            assert run["events"][-1] == article and (len(run["titles"]) == len(run["events"]))
            return len(run["events"]), run["youtube_checked"][5:], path.with_suffix(".log.jsonl").exists()

    assert later(10, y) == (2, "12-01", True)
    assert later(25, y) == (2, "12-26", False)
    assert later(25, y, gone=["aaaaaaaaaa1"]) == (1, "12-26", False)
    assert later(26, y, status=500) == (2, "12-01", True)   # try again tomorrow
    assert later(29, y, status=500) == (1, "12-30", False)  # out of time
    assert later(25, None) == (1, "12-26", False)
    print("all YouTube checks passed")


if __name__ == "__main__":
    main()
