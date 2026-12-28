"""Runs the real loop with a scripted model and fake Deezer data. No key, no cost.

    python test_offline.py
"""
import csv
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import agent
import score

RELEASES = [
    {"id": 1, "title": "Old Song", "record_type": "single", "release_date": "2020-01-01"},
    {"id": 2, "title": "First (feat. Guest)", "record_type": "single", "release_date": "2024-01-05"},
    {"id": 3, "title": "Second", "record_type": "single", "release_date": "2024-02-02"},
    {"id": 4, "title": "Test Album", "record_type": "album", "release_date": "2024-03-01"},
]


def fake_fetch(url):
    if "/search/artist" in url:
        return {"data": [{"id": 77, "name": "Test Artist", "nb_fan": 1200}]}
    if url.endswith("/album/4/tracks?limit=100"):
        return {"data": [{"title": "First (feat. Guest)"}, {"title": "Second"}]}
    if "/artist/77/albums" in url:
        return {"data": RELEASES}
    raise AssertionError(f"unexpected URL: {url}")


class ScriptedModel:
    """Plays back a fixed list of moves in place of a real model."""

    def __init__(self, moves):
        self.moves, self.requests, self.tools = list(moves), [], []
        self.messages = self

    def create(self, **request):
        self.requests.append(list(request["messages"]))
        self.tools = [t["name"] for t in request["tools"]]
        # The real API rejects a conversation whose tools or system prompt change.
        fixed = json.dumps([request["tools"], request["system"]])
        assert fixed == getattr(self, "fixed", fixed), "tools or system changed mid-run"
        self.fixed = fixed
        name, args = self.moves.pop(0)
        if name in ("search", "pause"):
            return self.search(args, "pause_turn" if name == "pause" else "end_turn")
        fields = ({"type": "text", "text": args} if name == "text" else
                  {"type": "tool_use", "id": f"t{len(self.requests)}", "name": name, "input": args})
        block = SimpleNamespace(**fields, model_dump=lambda: fields)
        return SimpleNamespace(content=[block],
                               stop_reason="end_turn" if name == "text" else "tool_use",
                               usage=SimpleNamespace(input_tokens=0, output_tokens=0))


    def search(self, results, stop):
        """What a server-side web search looks like in a response."""
        usage = SimpleNamespace(input_tokens=0, output_tokens=0)
        found = ([SimpleNamespace(url=u) for u in results] if isinstance(results, list)
                 else SimpleNamespace(error_code=results))
        blocks = [
            SimpleNamespace(type="server_tool_use", name="web_search", model_dump=lambda: {}),
            SimpleNamespace(type="web_search_tool_result", content=found, model_dump=lambda: {
                "content": [{"url": "u", "encrypted_content": "x" * 999}]}),
        ]
        return SimpleNamespace(content=blocks, stop_reason=stop, usage=usage)


def web_checks(tmp):
    page = "https://example.com/singles"
    single = {"title": "Hidden", "date": "2024-02-20", "source_url": page}
    done = {"album_id": 4, "single_ids": [2, 3], "notes": ""}
    model = ScriptedModel([
        ("lookup_artist", {"artist_id": 77}),
        ("submit_rollout", {**done, "web_singles": [single]}),   # cites a page it never saw
        ("search", "unavailable"),                               # a failed search adds no pages
        ("pause", [page]),
        ("submit_rollout", {**done, "web_singles": [{**single, "date": "2024"}]}),
        ("submit_rollout", {**done, "web_singles": [{**single, "date": "2024-03-02"}]}),
        ("submit_rollout", {**done, "web_singles": [
            single, {"title": "Second", "date": "2024-02-01", "source_url": page}]}),
    ])
    answer = agent.research(model, "Test Artist", "Test Album", out=tmp)
    # Hidden is added, and the sourced date replaces Deezer's for Second.
    assert [(s["title"], s["date"], s["source"]) for s in answer["singles"]] == [
        ("First (feat. Guest)", "2024-01-05", "deezer"),
        ("Second", "2024-02-01", page), ("Hidden", "2024-02-20", page)]
    assert answer["cost"]["searches"] == 2
    assert model.requests[4][-1]["role"] == "assistant"  # a paused turn goes straight back
    for i, why in [(2, "not in any search"), (5, "ValueError"), (6, "after the album")]:
        assert why in model.requests[i][-1]["content"][0]["content"], i
    assert "xxx" not in (tmp / "test-artist-test-album.log.jsonl").read_text()

    # Past the search limit, the model is told to stop.
    model = ScriptedModel([("lookup_artist", {"artist_id": 77})]
                          + [("pause", [page])] * agent.MAX_SEARCHES
                          + [("lookup_artist", {"artist_id": 77}), ("submit_rollout", done)])
    agent.research(model, "Test Artist", "Test Album", out=tmp)
    assert "Search limit" in model.requests[-1][-1]["content"][-1]["text"]

    # Only web mode can search or submit web singles.
    for mode, names in [("baseline", 2), ("tracklist", 3), ("web", 3)]:
        _, tools = agent.setup(mode)
        assert len(tools) == names
        assert ("web_singles" in tools[-1]["input_schema"]["properties"]) == (mode == "web")


def title_checks():
    """clean() must keep its measured accuracy on the labeled title set."""
    import eval_titles
    assert agent.clean("One Night/All Night (starring Tame Impala)") == agent.clean("One Night/All Night")
    assert agent.clean("Get Lucky (Radio Edit - feat. A and B)") == agent.clean("Get Lucky")
    assert agent.clean("Song (Live - feat. A)") != agent.clean("Song")
    assert score.songs("One Night/All Night | Generator") == {"one night all night", "generator"}
    r = eval_titles.evaluate()
    assert r["precision"] == 1.0, f"false matches: {r['mistakes']}"
    assert r["recall"] >= 0.95, f"recall fell to {r['recall']:.0%}: {r['mistakes']}"


def replay_checks():
    """The example in docs/ still plays, from first lookup to final answer."""
    import replay
    with open(replay.EXAMPLE, encoding="utf-8") as f:
        shown = "\n".join(replay.lines([json.loads(line) for line in f]))
    assert "lookup_artist" in shown and "web_search" in shown
    assert "2016-04-07  Glowed Up" in shown and "hypebeast.com" in shown


def main():
    title_checks()
    replay_checks()
    agent.fetch = fake_fetch
    model = ScriptedModel([
        ("lookup_artist", {"name": "Test Artist"}),
        ("lookup_artist", {"artist_id": 77}),
        ("text", "I think I have it."),                                              # forgets to submit
        ("submit_rollout", {"album_id": 4, "single_ids": [2, 999], "notes": ""}),   # invents an ID
        ("submit_rollout", {"album_id": 4, "single_ids": [1, 2], "notes": "test"}),
    ])
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        answer = agent.research(model, "Test Artist", "Test Album", out=tmp)
        assert [s["id"] for s in answer["singles"]] == [1, 2]
        rejected = model.requests[-1][-1]["content"][0]
        assert rejected["is_error"] and "999" in rejected["content"]
        assert json.loads((tmp / "test-artist-test-album.json").read_text())["album"]["id"] == 4

        # The scripted answer adds Old Song and misses Second.
        truth = tmp / "truth.csv"
        with open(truth, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["artist", "album", "album_date", "singles"])
            w.writerow(["Test Artist", "Test Album", "2024-03-02", "First; Second"])
            w.writerow(["Nobody", "Missing", "2024-01-01", "Ghost"])
        total = score.score_runs(truth, tmp)
        assert total == {"right": 1, "listed": 2, "real": 3, "date_ok": 1, "exact": 0}

        # The full version reads the tracklist, and code works out the spacing.
        good = ScriptedModel([
            ("get_tracklist", {"release_id": 4}),   # too early: nothing looked up yet
            ("lookup_artist", {"artist_id": 77}),
            ("get_tracklist", {"release_id": 4}),
            ("submit_rollout", {"album_id": 4, "single_ids": [3, 2], "notes": ""}),
        ])
        answer = agent.research(good, "Test Artist", "Test Album", out=tmp)
        assert good.requests[1][-1]["content"][0]["is_error"]
        assert "Second" in good.requests[3][-1]["content"][0]["content"]
        assert answer["stats"] == {"singles": 2, "days_between_singles": [28],
                                   "days_first_single_to_album": 56,
                                   "days_last_single_to_album": 28}
        assert "error" in agent.campaign_stats({"date": "0000-00-00"}, [])

        # One song listed twice counts once, on its earliest date. Remixes stay.
        dupes = {i: {"id": i, "title": t, "date": d} for i, t, d in [
            (1, "SO GOOD", "2026-09-25"), (2, "So Good (feat. X)", "2026-09-04"),
            (3, "SO GOOD (Remix)", "2026-09-26"), (4, "Album", "2026-10-01")]}
        kept = agent.submit_rollout(dupes, 4, [1, 2, 3], "")
        assert [s["id"] for s in kept["singles"]] == [2, 3]

        # The baseline must not be offered the tool, or be able to use it.
        base = ScriptedModel([
            ("lookup_artist", {"artist_id": 77}),
            ("get_tracklist", {"release_id": 4}),
            ("submit_rollout", {"album_id": 4, "single_ids": [2], "notes": ""}),
        ])
        agent.research(base, "Test Artist", "Test Album", out=tmp, mode="baseline")
        assert "get_tracklist" not in base.tools
        assert base.requests[2][-1]["content"][0]["is_error"]

        web_checks(tmp)

        # A model that never submits must stop at the limit and clear the old answer.
        stuck = ScriptedModel([("lookup_artist", {"artist_id": 77})] * agent.MAX_STEPS)
        assert agent.research(stuck, "Test Artist", "Test Album", out=tmp) is None
        assert not (tmp / "test-artist-test-album.json").exists()
    print("\nall offline checks passed")


if __name__ == "__main__":
    main()
