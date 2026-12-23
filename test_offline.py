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
    return {"data": RELEASES}


class ScriptedModel:
    """Plays back a fixed list of moves in place of a real model."""

    def __init__(self, moves):
        self.moves, self.requests = list(moves), []
        self.messages = self

    def create(self, **request):
        self.requests.append(list(request["messages"]))
        name, args = self.moves.pop(0)
        fields = ({"type": "text", "text": args} if name == "text" else
                  {"type": "tool_use", "id": f"t{len(self.requests)}", "name": name, "input": args})
        block = SimpleNamespace(**fields, model_dump=lambda: fields)
        return SimpleNamespace(content=[block],
                               stop_reason="end_turn" if name == "text" else "tool_use",
                               usage=SimpleNamespace(input_tokens=0, output_tokens=0))


def main():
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
        total = score.main(truth, tmp)
        assert total == {"right": 1, "listed": 2, "real": 3, "date_ok": 1, "exact": 0}

        # A model that never submits must stop at the limit and clear the old answer.
        stuck = ScriptedModel([("lookup_artist", {"artist_id": 77})] * agent.MAX_STEPS)
        assert agent.research(stuck, "Test Artist", "Test Album", out=tmp) is None
        assert not (tmp / "test-artist-test-album.json").exists()
    print("\nall offline checks passed")


if __name__ == "__main__":
    main()
