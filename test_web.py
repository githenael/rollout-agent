"""Checks the web page's data against the saved answers. No key needed.

    python test_web.py
"""
import json
import re

import build_web as b
from agent import HERE


def main():
    saved = (HERE / "web" / "data.js").read_text(encoding="utf-8")
    data = b.build(HERE / "results" / "timeline")
    assert json.loads(re.search(r"window\.ROLLOUTS = (.*);", saved, re.S)[1]) == data, "run python build_web.py"
    names = json.loads((HERE / "web" / "names.json").read_text(encoding="utf-8"))
    counts = {}
    for path in (HERE / "results" / "timeline").glob("*/*.json"):
        run = json.loads(path.read_text(encoding="utf-8"))
        assert len(names["stops"][f"{path.parent.name}/{path.stem}"]) == len(run["events"]), path
        counts.setdefault(run["album"], set()).update((e["source_url"], b.shorten(e["quote_start"])) for e in run["events"])
    for album in data:
        stops = album["stops"]
        assert sum(s["line"] == "album" for s in stops) == 1
        for s in stops:
            assert s["sources"] and all(x["url"] in album["articles"] for x in s["sources"])
            if not s.get("missed"):  # nothing on the page that isn't in the saved answers
                assert all((x["url"], x["quote"]) in counts[album["album"]] for x in s["sources"]), s
    assert {a["album"]: sum(bool(s.get("missed")) for s in a["stops"]) for a in data} == {
        "Popstar": 0, "USB002": 5, "Ain't No Damn Way!": 0}
    assert b.near("2025-10", "2025-10-31") and not b.near("2025-10-03", "2025-10-10")

    # A real one: asked for the song "new flower", the agent mapped the album it's on.
    old = {"album": "13 Months of Sunshine", "notes": "ASSUMPTION TO CHECK: I found no album called \"new flower\".\n\nNot confirmed:\n- a"}
    assert b.assumed(old) == 'I found no album called "new flower".'
    assert b.assumed({"album": "Popstar", "asked": "popstar", "notes": "Nothing on assumptions: fine"}) == ""
    assert b.assumed({"album": "Brat", "asked": "brat (deluxe)"}) == ""
    assert "“vacay”" in b.assumed({"album": "13 Months of Sunshine", "asked": "vacay"})

    # Names say what a stop is, without the click. These are from a real run on Brat.
    def name(kind, about, what, quote="", **more):
        return b.name_of({"kind": kind, "about": about, "what": what, "quote": quote, "source_url": "https://www.revolt.tv/x", **more}, "Brat")
    for made, expected in [
        (name("video", "Von dutch", "A short teaser titled 'Von dutch' went up on YouTube."), "Von dutch teaser"),
        (name("video", "Von dutch", "The Von dutch official video premiered."), "Von dutch official video"),
        (name("video", "So I", "Official lyric videos went up on release day, including So I."), "So I lyric video"),
        (name("video", "BRAT", "She kicked off release week with a post."), "BRAT post"),
        (name("single", "Von dutch", "The Von dutch remix by A. G. Cook featuring Addison Rae was released."), "Von dutch remix: Addison Rae"),
        (name("single", "360", "The single 360 was released."), "360"),
        (name("announcement", "360", "She announced the single 360."), "360 announced"),
        (name("announcement", "Sweat", "The Sweat arena tour was announced."), "Sweat tour announced"),
        (name("announcement", "Brat", "She announced the album.", label="Brat news"), "Album announced"),
        (name("show", "So I", "She premiered So I at an awards show."), "So I live debut"),
        (name("show", "Boiler Room", "She previewed unreleased tracks."), "Boiler Room"),
        (name("press", "Brat", "A feature ran ahead of the album."), "REVOLT feature"),
        (name("teaser", "360", "A clip.", label="360 teaser with a date"), "360 teaser with a date"),
    ]:
        assert made == expected, (made, expected)
    assert b.kind_of({"kind": "show", "what": "She teased a song in her set"}) == "show"
    # Quotes lose the web page's own markup and nothing else.
    for raw, clean in [
        ("during her [Boiler Room](https://en.wikipedia.org/wiki/Boiler_Room_(music_broadcaster)) set", "during her Boiler Room set"),
        ("Charli XCX](http://a.com/tag/x) has confirmed *Brat*.", "Charli XCX has confirmed Brat."),
        ("the next single, \"\n[360]", 'the next single, " 360'),
        ("she [sic] said (really) it's out", "she [sic] said (really) it's out"),
    ]:
        assert b.readable(raw) == clean, b.readable(raw)
    print("all web checks passed")


if __name__ == "__main__":
    main()
