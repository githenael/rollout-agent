"""Turns saved timelines into the data the web page reads. No key needed.

    python build_web.py                      the saved answers in results/timeline
    python build_web.py --from timelines     your own runs

server.py uses the same code to add albums while it's running.

An album can have two runs, web and press. The same event in both becomes one stop
with both articles attached. For albums in the answer key, events neither run found
are added as missed stops, so the page shows the agent's gaps too.
"""
import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

from agent import HERE, slug
from timeline import MODES, pair_up, parse, plain

LINES = {"announcement": "news", "single": "music", "video": "music", "album": "album", "show": "live",
         "press": "press", "social": "press", "other": "press"}
OUTLETS = {
    "youtube.com": "YouTube",
    "uproxx.com": "Uproxx", "ra.co": "Resident Advisor", "djmag.com": "DJ Mag",
    "thelineofbestfit.com": "The Line of Best Fit", "clashmusic.com": "Clash", "nme.com": "NME",
    "consequence.net": "Consequence", "ca.billboard.com": "Billboard Canada", "hypebeast.com": "Hypebeast",
    "complex.com": "Complex", "thefader.com": "The Fader", "stereogum.com": "Stereogum",
    "contactmusic.com": "Contactmusic", "yahoo.com": "Yahoo", "music-promotions.co.uk": "Music Promotions",
    "riffmagazine.com": "RIFF", "edm.com": "EDM.com", "digitalmusicnews.com": "Digital Music News",
    "grimygoods.com": "Grimy Goods", "sonymusic.ca": "Sony Music Canada", "kissfmdetroit.com": "KISS FM Detroit",
    "en.wikipedia.org": "Wikipedia", "thatgrapejuice.net": "That Grape Juice", "readdork.com": "Dork",
    "pitchfork.com": "Pitchfork", "rollingstone.com": "Rolling Stone", "billboard.com": "Billboard",
    "mixmag.net": "Mixmag", "brooklynvegan.com": "BrooklynVegan",
}


def outlet(url):
    host = urlparse(url).hostname.removeprefix("www.")
    return OUTLETS.get(host, host)


def tidy(name):
    """Older answers kept the name as it was typed. Capitalize those typed all in lowercase."""
    return " ".join(w[:1].upper() + w[1:] for w in name.split(" ")) if name.islower() else name


def assumed(run):
    """What the agent took the request to mean, when that isn't exactly what was typed."""
    if run.get("assumption"):
        return run["assumption"]
    # Before it had a place of its own, it came first in the notes.
    old = re.match(r"assumption[^:\n]{0,20}:\s*(.+?)(?:\n\s*\n|$)", run.get("notes", ""), re.I | re.S)
    if old:
        return old[1].strip()
    asked = run.get("asked", run["album"])
    if plain(asked) not in plain(run["album"]) and plain(run["album"]) not in plain(asked):
        return f"You asked for “{asked}”. This map covers {run['album']}."
    return ""


def shorten(quote):
    """Saved answers keep only the first 90 characters. End those on a whole word."""
    return quote if len(quote) < 90 else quote.rsplit(" ", 1)[0].rstrip(",;:") + " …"


def near(a, b):
    (a1, a2), (b1, b2) = parse(a), parse(b)
    return (b1 - a2).days <= 3 and (a1 - b2).days <= 3


def merge(events):
    """One stop per event. The same name at about the same time in both runs is the same event."""
    stops = []
    for e in events:
        source = {"url": e["source_url"], "quote": e["quote"], "dated": e["date_on_page"]}
        same = next((s for s, mode in stops if mode != e["mode"] and s["name"] == e["name"]
                     and near(s["date"], e["date"])), None)
        if not same:
            stops.append(({k: e[k] for k in ("name", "date", "line", "kind", "what")} | {"sources": [source]}, e["mode"]))
            continue
        if source["url"] not in [s["url"] for s in same["sources"]]:
            same["sources"].append(source)
        if len(e["date"]) > len(same["date"]):  # a day beats a month
            same.update(date=e["date"], what=e["what"])
        if same["kind"] == "social" and e["kind"] == "announcement":
            same.update(kind=e["kind"], line=e["line"])
    return [s for s, _ in stops]


def one_release(stops, date):
    """The map ends at release day, so there has to be exactly one stop for it."""
    out = [s for s in stops if s["line"] == "album"]
    main = min(out, key=lambda s: (s["date"] != date, s["date"]), default=None)
    for s in out:
        if s is not main:
            s["line"] = "music"  # a vinyl edition, say
    if not main:
        stops.append({"name": "Release day", "date": date, "line": "album", "kind": "album",
                      "what": "The agent gave this date without quoting an article for it.", "sources": []})


def name_of(e, album):
    """A short name for the map, from what the agent said the event is about."""
    about = e.get("about") or e["what"]
    if e["kind"] == "announcement" and plain(about) == plain(album):
        return "Album announced"
    if e["kind"] == "video" and "video" not in about.lower():
        about += " video"
    if e["kind"] == "social" and "post" not in about.lower():
        about += " post"  # so it isn't mistaken for the song it's about
    return about if len(about) <= 26 else about[:25].rstrip() + "…"


def load(folder, names):
    """Every album's events, from both runs, with a short name and a line for each."""
    albums = {}
    for mode in MODES:
        for path in sorted((folder / mode).glob("*.json")):
            run = json.loads(path.read_text(encoding="utf-8"))
            album = albums.setdefault(path.stem, {"artist": tidy(run["artist"]), "album": tidy(run["album"]),
                                                  "date": run["album_date"], "events": [], "headlines": {},
                                                  "notes": run.get("notes", ""), "assumption": assumed(run)})
            album["headlines"].update(run.get("titles", {}))
            given = names["stops"].get(f"{mode}/{path.stem}", [])
            by_hand = len(given) == len(run["events"]) and "about" not in run["events"][0]
            for i, e in enumerate(run["events"]):
                if not e["source_url"].startswith(("https://", "http://")):
                    continue  # only ever link to a web page
                line, _, name = given[i].rpartition(":") if by_hand else ("", "", name_of(e, run["album"]))
                album["events"].append({**e, "name": name, "line": line or LINES[e["kind"]], "mode": mode,
                                        "quote": e.get("quote") or shorten(e["quote_start"])})
    return albums


def build(folder, more=None):
    """Every album in folder, plus any in `more` that folder doesn't have."""
    names = json.loads((HERE / "web" / "names.json").read_text(encoding="utf-8"))
    truth = defaultdict(list)
    with open(HERE / "timeline_truth.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            truth[slug(row["artist"], row["album"])].append(row)
    out = []
    for key, album in {**(load(more, names) if more else {}), **load(folder, names)}.items():
        stops = merge(album["events"])
        one_release(stops, album["date"])
        rows = truth[key]
        found = pair_up(rows, album["events"])
        for i, row in enumerate(rows):
            if i not in found:
                stops.append({"name": row["event"], "date": row["date"], "line": LINES[row["kind"]], "kind": row["kind"],
                              "what": row["event"], "missed": True,
                              "sources": [{"url": row["source"], "quote": "", "dated": True}]})
        stops.sort(key=lambda s: (parse(s["date"])[0 if len(s["date"]) == 10 else 1], s["line"] == "album"))
        headlines = {**album["headlines"], **names["headlines"]}
        articles = defaultdict(int)
        for s in stops:
            for source in s["sources"]:
                if not s.get("missed"):
                    articles[source["url"]] += 1
        # Scored albums get the short address. Others use both names, since albums can share a title.
        out.append({"id": slug("", album["album"]) if rows else key, "checked": bool(rows), "key": len(rows),
                    "notes": "" if rows else album["notes"], "assumption": "" if rows else album["assumption"], "artist": album["artist"], "album": album["album"], "date": album["date"],
                    "stops": stops, "articles": {
                        url: {"outlet": outlet(url), "headline": headlines.get(url, "")}
                        for url in {**articles, **{s["sources"][0]["url"]: 0 for s in stops if s.get("missed")}}}})
    return sorted(out, key=lambda a: a["date"], reverse=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--from", dest="folder", default="results/timeline")
    data = build(HERE / p.parse_args().folder)
    text = json.dumps(data, ensure_ascii=False, indent=1)
    (HERE / "web" / "data.js").write_text(f"// Made by build_web.py\nwindow.ROLLOUTS = {text};\n", encoding="utf-8")
    for a in data:
        missed = sum(1 for s in a["stops"] if s.get("missed"))
        print(f"{a['artist']} - {a['album']}: {len(a['stops']) - missed} stops, {missed} missed, {len(a['articles'])} articles")


if __name__ == "__main__":
    main()
