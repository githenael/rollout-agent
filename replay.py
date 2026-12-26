"""Plays back a saved run step by step, from its log. No key, no cost.

    python replay.py                                  the example in docs/
    python replay.py runs/web/some-album.log.jsonl    one of yours
"""
import json
import sys
import textwrap
import time
from pathlib import Path
from urllib.parse import urlparse

EXAMPLE = Path(__file__).parent / "docs" / "example.log.jsonl"


def site(source):
    return urlparse(source).netloc.removeprefix("www.") or source


def shorten(text, width):
    return text if len(text) <= width else text[:width - 1].rstrip() + "\u2026"


def looked_up(event):
    """What a tool call asked for and what came back, in one line."""
    args, output = event["input"], event["output"]
    if event["failed"]:
        return f"{event['tool']}  {shorten(output, 60)}"
    if "artists" in output:
        return f"lookup_artist   \"{args['name']}\": {len(output['artists'])} matches on Deezer"
    if "releases" in output:
        return f"lookup_artist   id {args['artist_id']}: {len(output['releases'])} releases on Deezer"
    return f"get_tracklist   {output['release']}: {len(output['tracks'])} songs"


def lines(events):
    for e in events:
        for block in e.get("content", []):
            if block["type"] == "server_tool_use":
                yield f"  web_search      {shorten(block['input']['query'], 70)}"
        if "tool" in e:
            yield f"  {looked_up(e)}"
        if "fatal" in e:
            yield f"  FAILED: {e['fatal']}"
        if "answer" in e:
            a = e["answer"]
            yield ""
            yield f"{a['album']['title']}, out {a['album']['date']}"
            for s in a["singles"]:
                yield f"  {s['date']}  {s['title']:<24}{site(s['source'])}"
            stats = a["stats"]
            if "days_last_single_to_album" in stats:
                yield f"  Last single to album: {stats['days_last_single_to_album']} days"
            yield ""
            yield from textwrap.wrap("Notes: " + a["notes"], 96)
            yield ""
            yield "{steps} steps, {searches} web searches, {tokens:,} tokens".format(**a["cost"])


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else EXAMPLE
    with open(path, encoding="utf-8") as f:
        events = [json.loads(line) for line in f]
    for line in lines(events):
        print(line, flush=True)
        if sys.stdout.isatty():
            time.sleep(0.35)


if __name__ == "__main__":
    main()
