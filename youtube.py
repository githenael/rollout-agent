"""Finds a channel's uploads and their exact dates, through YouTube's official API.

Only used when YOUTUBE_API_KEY is set. Lookups are free, up to a daily limit. YouTube's rules
say its data can't be kept longer than 30 days without checking it again, so `refresh` does that.
"""
import datetime as dt
import json
import re
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3/"
MAX_PAGES = 20      # 50 uploads each
MAX_VIDEOS = 80     # shown to the model at once
CHECK_DAYS, KEEP_DAYS = 25, 29
LINK = re.compile(r"https://www\.youtube\.com/watch\?v=([\w-]{11})")

TOOLS = [
    {"name": "find_youtube_channels",
     "description": "Search YouTube for an artist's channel. Returns up to 5, with subscriber counts, so you can pick the official one.",
     "input_schema": {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}}},
    {"name": "list_youtube_videos",
     "description": "List a channel's uploads between two dates, Shorts included, with the exact day each went up. "
                    "Every video listed counts as a page you opened: cite its address and quote its full title.",
     "input_schema": {"type": "object", "required": ["channel_id", "start", "end"], "properties": {
         "channel_id": {"type": "string"},
         "start": {"type": "string", "description": "YYYY-MM-DD"},
         "end": {"type": "string", "description": "YYYY-MM-DD"}}}},
]


class YouTubeError(Exception):
    """The message is safe to show and to give the model. It never holds the key."""


def link(video):
    return f"https://www.youtube.com/watch?v={video}"


def length(iso):
    """PT1M5S as 1:05."""
    h, m, s = (int(x or 0) for x in re.fullmatch(r"P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "P").groups())
    return f"{h * 60 + m}:{s:02}" if h or m or s else ""


def page(title, day, channel, about):
    """A video as a page of text, title first, so quotes from it are checked like any other."""
    return f"{title}\nPublished {day} on {channel}\n{' '.join(about.split())[:240]}"


def published(text):
    """The day a video went up, or None if this page isn't one that `page` made."""
    made = re.match(r"[^\n]*\nPublished (\d{4}-\d\d-\d\d) on ", text)
    return made and dt.date.fromisoformat(made[1])


class YouTube:
    def __init__(self, key, api=API):
        self.key, self.api = key, api

    def get(self, path, **params):
        # The key goes in a header, so it can't show up in an address or an error.
        request = urllib.request.Request(f"{self.api}{path}?{urllib.parse.urlencode(params)}", headers={"X-Goog-Api-Key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                return json.loads(reply.read())
        except urllib.error.HTTPError as error:
            why = {400: "YouTube turned that request down", 403: "YouTube refused: the key isn't allowed or today's limit is used up",
                   404: "YouTube has no such channel", 429: "Today's YouTube limit is used up"}
            raise YouTubeError(why.get(error.code, f"YouTube had a problem ({error.code})")) from None
        except (OSError, ValueError):
            raise YouTubeError("YouTube couldn't be reached") from None

    def channels(self, query):
        found = [i["id"]["channelId"] for i in self.get("search", part="snippet", type="channel", maxResults=5, q=query).get("items", [])]
        if not found:
            return []
        items = {i["id"]: i for i in self.get("channels", part="snippet,statistics", id=",".join(found)).get("items", [])}
        return [{"channel_id": i, "title": items[i]["snippet"]["title"], "handle": items[i]["snippet"].get("customUrl", ""),
                 "subscribers": items[i].get("statistics", {}).get("subscriberCount", "hidden")} for i in found if i in items]

    def videos(self, channel, start, end):
        """({address: page}, whether the search ended early). Dates are in UTC."""
        info = self.get("channels", part="contentDetails", id=channel).get("items", [])
        if not info:
            raise YouTubeError("YouTube has no such channel")
        uploads, token, found = info[0]["contentDetails"]["relatedPlaylists"]["uploads"], None, {}
        for _ in range(MAX_PAGES):
            reply = self.get("playlistItems", part="snippet,contentDetails", maxResults=50, playlistId=uploads,
                             **({"pageToken": token} if token else {}))
            days = []
            for item in reply.get("items", []):
                day = item["contentDetails"].get("videoPublishedAt", "")[:10]
                if not day:
                    continue  # private or deleted
                days.append(day)
                if start <= day <= end:
                    s = item["snippet"]
                    found[link(item["contentDetails"]["videoId"])] = page(s["title"], day, s["channelTitle"], s.get("description", ""))
            token = reply.get("nextPageToken")
            if not token or days and max(days) < start:  # newest first, so the rest are older
                return found, False
        return found, True

    def lengths(self, videos):
        """{address: how long it runs}, for videos already found."""
        found, videos = {}, list(videos)
        for i in range(0, len(videos), 50):
            for item in self.get("videos", part="contentDetails", maxResults=50, id=",".join(videos[i:i + 50])).get("items", []):
                found[link(item["id"])] = length(item["contentDetails"].get("duration"))
        return found

    def look(self, videos):
        """The current page for each video id that still exists."""
        found, videos = {}, list(videos)
        for i in range(0, len(videos), 50):
            for item in self.get("videos", part="snippet", maxResults=50, id=",".join(videos[i:i + 50])).get("items", []):
                s = item["snippet"]
                found[link(item["id"])] = page(s["title"], s["publishedAt"][:10], s["channelTitle"], s.get("description", ""))
        return found


def use(youtube, name, given, pages):
    """Runs one tool call. Returns (what to tell the model, a short line for the progress list)."""
    if name == "find_youtube_channels":
        channels = youtube.channels(str(given["query"]))
        return json.dumps(channels, ensure_ascii=False) if channels else "No channels found.", f"Looked for {given['query']} on YouTube"
    start, end = (dt.date.fromisoformat(given[k]).isoformat() for k in ("start", "end"))
    found, early = youtube.videos(str(given["channel_id"]), start, end)
    if not found:
        return "No uploads between those dates." + (" There may be older ones this couldn't reach." if early else ""), "Found no YouTube videos in those dates"
    shown = dict(sorted(found.items(), key=lambda v: published(v[1]))[:MAX_VIDEOS])
    pages.update(shown)
    more = f"\n\n{len(found) - len(shown)} later ones aren't shown. Ask for a shorter stretch to see them." if len(found) > len(shown) else ""
    channel = re.search(r"\nPublished \S+ on ([^\n]*)", next(iter(shown.values())))[1]
    try:
        runs = youtube.lengths(LINK.fullmatch(url)[1] for url in shown)
    except YouTubeError:
        runs = {}  # it helps tell a teaser from a video, but the dates matter more
    return "\n\n".join(f"{url}{f' ({runs[url]} long)' if runs.get(url) else ''}\n{text}" for url, text in shown.items()) + more, \
        f"Checked {len(shown)} YouTube video{'s' if len(shown) != 1 else ''} by {channel}"


def refresh(folder, youtube, on_page, today=None):
    """Checks saved YouTube entries again before they turn 30 days old. Ones that can't be checked are removed."""
    today = today or dt.date.today()
    for path in folder.glob("*/*.json"):
        run = json.loads(path.read_text(encoding="utf-8"))
        if "youtube_checked" not in run:
            continue
        age = (today - dt.date.fromisoformat(run["youtube_checked"])).days
        if age < CHECK_DAYS:
            continue
        ids = {m[1] for e in run["events"] if (m := LINK.fullmatch(e["source_url"]))}
        try:
            pages = youtube.look(ids) if youtube else {}
        except YouTubeError:
            if age < KEEP_DAYS:
                continue  # there's still time to try again tomorrow
            pages = {}
        run["events"] = [e for e in run["events"] if not LINK.fullmatch(e["source_url"])
                         or e["source_url"] in pages and on_page(e["quote"], pages[e["source_url"]])]
        run["titles"] = {url: pages[url].split("\n")[0] if url in pages else title for url, title in run.get("titles", {}).items()
                         if not LINK.fullmatch(url) or url in pages}
        run["youtube_checked"] = today.isoformat()
        part = path.with_suffix(".part")
        part.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        part.replace(path)
        path.with_suffix(".log.jsonl").unlink(missing_ok=True)  # the log quotes the old titles
