"""Turns saved timelines into the data the web page reads. No key needed.

    python build_web.py                      the saved answers in results/timeline
    python build_web.py --from timelines     your own runs

An album can have two runs, web and press. The same event in both becomes one stop
with both articles attached. For albums in the answer key, events neither run found
are added as missed stops, so the page shows the agent's gaps too.
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

from agent import HERE, slug
from timeline import MODES, pair_up, parse

LINES = {"announcement": "news", "single": "music", "video": "music", "album": "album", "show": "live",
         "press": "press", "social": "press", "other": "press"}
OUTLETS = {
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


def shorten(quote):
    """Saved answers keep only the first 90 characters. End those on a whole word."""
    return quote if len(quote) < 90 else quote.rsplit(" ", 1)[0].rstrip(",;:") + " …"


def near(a, b):
    (a1, a2), (b1, b2) = parse(a), parse(b)
    return (b1 - a2).days <= 3 and (a1 - b2).days <= 3


def merge(events):
    """One stop per event. Same name at about the same time means the same event."""
    stops = []
    for e in events:
        source = {"url": e["source_url"], "quote": e["quote"], "dated": e["date_on_page"]}
        same = next((s for s in stops if s["name"] == e["name"] and near(s["date"], e["date"])), None)
        if not same:
            stops.append({k: e[k] for k in ("name", "date", "line", "kind", "what")} | {"sources": [source]})
            continue
        if source["url"] not in [s["url"] for s in same["sources"]]:
            same["sources"].append(source)
        if len(e["date"]) > len(same["date"]):  # a day beats a month
            same.update(date=e["date"], what=e["what"])
        if same["kind"] == "social" and e["kind"] == "announcement":
            same.update(kind=e["kind"], line=e["line"])
    return stops


def load(folder, names):
    """Every album's events, from both runs, with a short name and a line for each."""
    albums = {}
    for mode in MODES:
        for path in sorted((folder / mode).glob("*.json")):
            run = json.loads(path.read_text(encoding="utf-8"))
            album = albums.setdefault(path.stem, {"artist": run["artist"], "album": run["album"],
                                                  "date": run["album_date"], "events": [], "headlines": {}})
            album["headlines"].update(run.get("titles", {}))
            given = names["stops"].get(f"{mode}/{path.stem}", [])
            by_hand = len(given) == len(run["events"]) and "about" not in run["events"][0]
            for i, e in enumerate(run["events"]):
                line, _, name = given[i].rpartition(":") if by_hand else ("", "", e.get("about") or e["what"][:28])
                if not by_hand and e["kind"] == "video":
                    name += " video"
                album["events"].append({**e, "name": name, "line": line or LINES[e["kind"]],
                                        "quote": shorten(e.get("quote") or e["quote_start"])})
    return albums


def build(folder):
    names = json.loads((HERE / "web" / "names.json").read_text(encoding="utf-8"))
    truth = defaultdict(list)
    with open(HERE / "timeline_truth.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            truth[slug(row["artist"], row["album"])].append(row)
    out = []
    for key, album in load(folder, names).items():
        stops = merge(album["events"])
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
        out.append({"id": slug("", album["album"]), "artist": album["artist"], "album": album["album"], "date": album["date"],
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
