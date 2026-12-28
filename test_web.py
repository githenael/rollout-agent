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
    print("all web checks passed")


if __name__ == "__main__":
    main()
