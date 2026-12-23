"""A bare agent loop, no framework.

    python agent.py "Artist" "Album"     research one rollout
    python agent.py --truth truth.csv    research every row in your answer key

The model decides which tool to call. This file runs the tool, hands back the
result, and repeats until the model submits an answer or runs out of steps.
"""
import argparse
import csv
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

MODEL = os.environ.get("AGENT_MODEL", "claude-sonnet-5-6")
MAX_STEPS = 10
API = "https://api.deezer.com"
HERE = Path(__file__).parent

SYSTEM = """You research how artists rolled out albums.
Find the requested album and every single that was part of its campaign.

A campaign single is a single released before the album, or on the same day,
to promote it. Leave out unrelated earlier singles, remixes and re-releases.
Count each song once, even if clean and explicit versions are both listed.

Check that you have the right artist: names are often shared. Use only IDs
returned by lookup_artist. When done, call submit_rollout. If the evidence is
weak, say why in notes instead of guessing."""

TOOLS = [
    {
        "name": "lookup_artist",
        "description": (
            "Look up an artist on Deezer. Pass name to get matching artists "
            "with their IDs and fan counts. Then pass artist_id to get that "
            "artist's releases: ID, title, type (single, ep, album) and date."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Artist name to search for"},
                "artist_id": {"type": "integer", "description": "ID from a name search"},
            },
        },
    },
    {
        "name": "submit_rollout",
        "description": "Submit the final answer. Call this once, when finished.",
        "input_schema": {
            "type": "object",
            "properties": {
                "album_id": {"type": "integer"},
                "single_ids": {"type": "array", "items": {"type": "integer"}},
                "notes": {"type": "string", "description": "Doubts or judgement calls"},
            },
            "required": ["album_id", "single_ids", "notes"],
        },
    },
]


# ---------- tools ----------

def fetch(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        data = json.load(response)
    if "error" in data:  # Deezer reports errors inside a 200 response
        raise RuntimeError(f"Deezer error: {data['error']}")
    return data


def lookup_artist(seen, name=None, artist_id=None):
    if artist_id is not None:
        url = f"{API}/artist/{artist_id}/albums?limit=100"
        releases = []
        for _ in range(3):  # up to 300 releases
            page = fetch(url)
            for r in page["data"]:
                releases.append({
                    "id": r["id"],
                    "title": r["title"],
                    "type": r.get("record_type"),
                    "date": r.get("release_date"),
                })
            url = page.get("next")
            if not url:
                break
        seen.update({r["id"]: r for r in releases})
        releases.sort(key=lambda r: r["date"] or "")
        return {"releases": releases, "truncated": bool(url)}
    if name:
        query = urllib.parse.urlencode({"q": name, "limit": 5})
        found = fetch(f"{API}/search/artist?{query}")["data"]
        return {"artists": [
            {"id": a["id"], "name": a["name"], "fans": a.get("nb_fan")} for a in found
        ]}
    raise ValueError("Pass either name or artist_id")


def submit_rollout(seen, album_id, single_ids, notes):
    """The model only picks IDs. Titles and dates come from real lookup
    results, so it can't invent a release."""
    unknown = [i for i in [album_id, *single_ids] if i not in seen]
    if unknown:
        raise ValueError(f"IDs never returned by lookup_artist: {unknown}")
    singles = sorted((seen[i] for i in dict.fromkeys(single_ids)),
                     key=lambda r: r["date"] or "")
    return {"album": seen[album_id], "singles": singles, "notes": notes}


# ---------- the loop ----------

def run_agent(client, artist, album, log):
    seen = {}  # every release the agent has really looked up
    messages = [{
        "role": "user",
        "content": f"Research the rollout of the album {album!r} by {artist!r}.",
    }]

    for step in range(1, MAX_STEPS + 1):
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=SYSTEM, tools=TOOLS, messages=messages,
        )
        log({"step": step, "stop_reason": response.stop_reason,
             "tokens_in": response.usage.input_tokens,
             "tokens_out": response.usage.output_tokens,
             "content": [b.model_dump() for b in response.content]})
        if response.stop_reason == "max_tokens":
            raise RuntimeError("Reply was cut off. Raise max_tokens.")
        messages.append({"role": "assistant", "content": response.content})

        calls = [b for b in response.content if b.type == "tool_use"]
        if not calls:
            messages.append({"role": "user",
                             "content": "Finish by calling submit_rollout."})
            continue

        results = []
        for call in calls:
            try:
                if call.name == "submit_rollout":
                    answer = submit_rollout(seen, **call.input)
                    log({"step": step, "answer": answer})
                    return answer
                if call.name != "lookup_artist":
                    raise ValueError(f"Unknown tool: {call.name}")
                output, failed = lookup_artist(seen, **call.input), False
            except Exception as error:  # the model sees the error and can recover
                output, failed = f"{type(error).__name__}: {error}", True
            log({"step": step, "tool": call.name, "input": call.input,
                 "failed": failed, "output": output})
            results.append({"type": "tool_result", "tool_use_id": call.id,
                            "content": output if failed else json.dumps(output),
                            "is_error": failed})
        messages.append({"role": "user", "content": results})

    raise RuntimeError(f"No answer after {MAX_STEPS} steps")


# ---------- command line ----------

def slug(artist, album):
    return re.sub(r"\W+", "-", f"{artist} {album}".lower()).strip("-")


def research(client, artist, album, out=HERE / "runs"):
    out.mkdir(exist_ok=True)
    name = slug(artist, album)
    result_path = out / f"{name}.json"
    result_path.unlink(missing_ok=True)  # a failed rerun must not keep an old answer
    with open(out / f"{name}.log.jsonl", "w", encoding="utf-8") as f:
        def log(event):
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
        try:
            answer = run_agent(client, artist, album, log)
        except Exception as error:
            log({"fatal": str(error)})
            print(f"FAILED  {artist} - {album}: {error}")
            return None
    result_path.write_text(json.dumps(answer, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n{artist} - {answer['album']['title']} ({answer['album']['date']})")
    for s in answer["singles"]:
        print(f"  {s['date']}  {s['title']}")
    print(f"  notes: {answer['notes']}")
    return answer


def main():
    p = argparse.ArgumentParser()
    p.add_argument("artist", nargs="?")
    p.add_argument("album", nargs="?")
    p.add_argument("--truth", help="CSV with artist and album columns")
    args = p.parse_args()

    if args.truth:
        with open(args.truth, newline="", encoding="utf-8-sig") as f:
            # Only artist and album are passed on. The agent never sees the answers.
            jobs = [(r["artist"], r["album"]) for r in csv.DictReader(f)]
    elif args.artist and args.album:
        jobs = [(args.artist, args.album)]
    else:
        p.error("give an artist and an album, or --truth truth.csv")

    import anthropic
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    for artist, album in jobs:
        research(client, artist, album)


if __name__ == "__main__":
    main()
