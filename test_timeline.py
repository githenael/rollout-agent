"""Runs the timeline agent with a scripted model and made-up pages. No key, no cost.

    python test_timeline.py
"""
import csv
import json
import tempfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace as NS

import timeline as t

PAGE = "https://example.com/2024/03/01/news"
TEXT = "Published March 1, 2024. Test Artist announced the album today & shared “Hidden,” a new single."
GOOD = {"date": "2024-03-01", "kind": "single", "what": "Hidden comes out", "about": "Hidden", "source_url": PAGE,
        "quote": "announced the album today & shared \"Hidden\""}


class Refused(Exception):
    status_code = 400


class ScriptedModel:
    """Each move is a list of blocks and a stop reason, or an error to raise."""

    def __init__(self, moves):
        self.moves, self.requests, self.messages = list(moves), [], self

    def create(self, **request):
        self.requests.append(json.loads(json.dumps(request, default=str)))
        move = self.moves.pop(0)
        if isinstance(move, Exception):
            raise move
        blocks, stop = move
        for b in blocks:
            b.model_dump = lambda b=b: {"type": b.type, "text": TEXT * 50}
        return NS(content=blocks, stop_reason=stop, usage=NS(input_tokens=10, output_tokens=1))


def opened(url=PAGE, text=TEXT, id="p"):
    doc = NS(title="News", source=NS(type="text", data=text))
    return NS(type="web_fetch_tool_result", tool_use_id=id, content=NS(type="web_fetch_result", url=url, content=doc))


def failed():
    return NS(type="web_fetch_tool_result", tool_use_id="p", content=NS(type="web_fetch_tool_result_error", error_code="url_not_accessible"))


def submit(*events, album_date="2024-03-15"):
    return [NS(type="tool_use", id="1", name="submit_timeline",
               input={"album_date": album_date, "events": list(events), "notes": ""})], "tool_use"


def fails(event, why, album_date="2024-04-01"):
    try:
        t.submit_timeline({PAGE: TEXT}, album_date, [{**GOOD, **event}], "")
    except ValueError as error:
        assert why in str(error), error
    else:
        raise AssertionError(f"accepted {event}")


def main():
    # What code turns away
    fails({"source_url": "https://example.com/other"}, "didn't open")
    fails({"quote": "announced the album yesterday & shared"}, "aren't on the page")
    fails({"quote": "the album"}, "aren't on the page")  # too short to prove anything
    fails({"quote": "Test Artist announced the album today"}, "doesn't name 'Hidden'")
    fails({"about": "“”"}, "doesn't name")
    fails({"date": "March 1"}, "must be YYYY-MM-DD")
    fails({"date": "2024-05-01"}, "after the album")
    fails({"kind": "rumor"}, "kind must be")

    # Dates, in the ways pages write them
    for date, text, url, expected in [
        ("2024-03-01", "on 1 March 2024", "", True),
        ("2024-03-01", "Mar. 1st, 2024", "", True),
        ("2024-03-01", "2024-03-01T09:00", "", True),
        ("2024-03-01", "out today", PAGE, True),
        ("2024-03-01", "March 1", "", False),       # which year?
        ("2024-03-01", "March 11, 2024", "", False),
        ("2024-09-05", "Sept. 5, 2024", "", True),
        ("2024-03", "in March 2024", "", True),
        ("2024-03", "in 2024", "", False),
    ]:
        assert t.shows_date(date, text, url) is expected, (date, text)

    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        # A bad quote goes back to the model, which fixes it. A page that won't open adds nothing.
        model = ScriptedModel([
            ([failed()], "pause_turn"),
            submit(GOOD),
            ([opened()], "end_turn"),
            submit({**GOOD, "quote": "she announced a world tour today"}),
            submit(GOOD, {**GOOD, "date": "2024-02-20", "what": "Teaser"}),
        ])
        answer = t.research(model, "Test Artist", "Test Album", out=tmp)
        assert [e["what"] for e in answer["events"]] == ["Teaser", "Hidden comes out"]
        assert [e["date_on_page"] for e in answer["events"]] == [False, True]
        assert answer["titles"] == {PAGE: "News"}
        assert answer["cost"] == {"steps": 5, "searches": 0, "pages": 2, "tokens": 55, "cached": 0}
        assert model.requests[1]["messages"][-1]["role"] == "assistant"  # a paused turn goes straight back
        assert "didn't open" in str(model.requests[2]["messages"][-1])
        assert "aren't on the page" in str(model.requests[4]["messages"][-1])
        log = (tmp / "test-artist-test-album.log.jsonl").read_text()
        assert max(map(len, log.splitlines())) < 3000  # articles aren't copied into the log

        # Press mode drops a site that refuses the search, and keeps the rest.
        model = ScriptedModel([
            Refused("domains are not accessible to our user agent: ['nme.com', 'ra.co']."),
            ([opened()], "end_turn"), submit(GOOD)])
        answer = t.research(model, "Test Artist", "Test Album", "press", tmp)
        assert answer["blocked_sites"] == ["nme.com", "ra.co"]
        for tool in model.requests[1]["tools"][1:]:
            assert "thefader.com" in tool["allowed_domains"] and "nme.com" not in tool["allowed_domains"]
        # Any other error stops the run, and clears the old answer.
        assert t.research(ScriptedModel([Refused("credit balance too low")]), "Test Artist", "Test Album", "press", tmp) is None
        assert not (tmp / "test-artist-test-album.json").exists()

        # A redirected page counts under both addresses. An entry that keeps failing is dropped.
        ask = NS(type="server_tool_use", name="web_fetch", id="r", input={"url": "https://t.co/x"})
        bad = {**GOOD, "quote": "she announced a world tour today"}
        model = ScriptedModel([([ask, opened(id="r")], "end_turn")]
                              + [submit({**GOOD, "source_url": "https://t.co/x"}, bad)] * 3)
        answer = t.research(model, "Test Artist", "Test Album", out=tmp)
        assert len(answer["events"]) == 1 and len(answer["dropped"]) == 1

        # An empty stretch gets one more look. New events join the first answer, repeats don't.
        def run(*moves):
            m = ScriptedModel([([opened()], "end_turn"), submit(GOOD, album_date="2024-05-01"), *moves])
            return m, t.research(m, "Test Artist", "Test Album", out=tmp)
        tour = "Test Artist played Glasgow on April 9, 2024, her first show there."
        show = {**GOOD, "date": "2024-04-09", "kind": "show", "what": "Glasgow show", "about": "Glasgow", "source_url": PAGE + "/2",
                "quote": "Test Artist played Glasgow on April 9"}
        model, answer = run(([opened(PAGE + "/2", tour)], "end_turn"), submit(GOOD, show))
        assert "nothing from March 2, 2024 to April 30, 2024" in str(model.requests[2]["messages"][-1])
        assert [e["about"] for e in answer["events"]] == ["Hidden", "Glasgow"] and len(answer["titles"]) == 2
        assert answer["second_look"] == {"gaps": [["2024-03-02", "2024-04-30"]], "added": 1} and answer["cost"]["steps"] == 4
        assert all(r["tools"] == model.requests[0]["tools"] for r in model.requests)  # or the cache is lost
        # Whatever goes wrong the second time, the first answer survives.
        for moves in ([submit()], [Refused("overloaded")], [([], "max_tokens")], [submit(show)] * 2, [([], "end_turn")] * 10,
                      [submit(show, GOOD), submit(show, GOOD)]):
            model, answer = run(*moves)
            assert [e["about"] for e in answer["events"]] == ["Hidden"] and answer["second_look"]["added"] == 0, moves
        spans = [{"date": d} for d in ("2024-01", "2024-02-25", "2024-04-01", "2024-04-05")]
        assert [t.say(g) for g in t.quiet({"events": spans, "album_date": "2024-05-10"})] == [
            "February 26, 2024 to March 31, 2024", "April 6, 2024 to May 9, 2024"]
        # The real one behind this: the saved web run has nothing for all of November, and missed Toronto and Chicago.
        saved = json.loads((t.HERE / "results" / "timeline" / "web" / "fred-again-usb002.json").read_text())
        assert [t.say(g) for g in t.quiet(saved)] == ["November 1, 2025 to November 30, 2025"]

        # Past the budget, the model is told to stop.
        model = ScriptedModel([([opened()] * t.MAX_PAGES, "end_turn"), submit(GOOD)])
        t.research(model, "Test Artist", "Test Album", out=tmp)
        assert "budget" in str(model.requests[1]["messages"][-1])

    # Scoring: a perfect answer gets everything, and nothing gets nothing.
    albums = defaultdict(list)
    with open(t.HERE / "timeline_truth.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            assert row["source"].startswith("https://") and None not in row
            assert t.parse(row["date"])[0] <= t.parse(row["album_date"])[0]
            albums[row["artist"]].append(row)
    assert {a: len(r) for a, r in albums.items()} == {"Kaytranada": 4, "Fred again..": 23, "Tinashe": 14}
    for rows in albums.values():
        perfect = [{"date": r["date"], "kind": r["kind"], "what": r["event"]} for r in rows]
        assert len(t.pair_up(rows, perfect)) == len(rows)
        for i in range(len(rows)):  # leaving any one out costs exactly one
            assert len(t.pair_up(rows, perfect[:i] + perfect[i + 1:])) == len(rows) - 1
        assert not t.pair_up(rows, [])
        late = [{**e, "date": "2027-06-01"} for e in perfect]
        assert not t.pair_up(rows, late)
    print("all timeline checks passed")


if __name__ == "__main__":
    main()
