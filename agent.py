"""A bare agent loop, no framework.

    python agent.py "Artist" "Album"     research one rollout
    python agent.py --truth truth.csv    research every row in your answer key

Add --no-tracklist to run the simpler version, for a before/after comparison.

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
from datetime import date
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

TRACKLIST_HINT = """

Before you submit, call get_tracklist on the album and check your candidate
singles against it. A campaign single's song is normally on the album. If you
keep one that isn't, explain why in notes."""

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
        "name": "get_tracklist",
        "description": (
            "List the tracks on one release. Works for albums, EPs and "
            "singles, using a release ID returned by lookup_artist."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"release_id": {"type": "integer"}},
            "required": ["release_id"],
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


def get_tracklist(seen, release_id):
    if release_id not in seen:
        raise ValueError(f"ID never returned by lookup_artist: {release_id}")
    page = fetch(f"{API}/album/{release_id}/tracks?limit=100")
    return {"release": seen[release_id]["title"],
            "tracks": [t["title"] for t in page["data"]],
            "truncated": bool(page.get("next"))}


def clean(title):
    """Reduce a title to what identifies the song, for matching."""
    title = re.sub(r"[(\[][^)\]]*\b(feat|ft|with|explicit|clean)\b[^)\]]*[)\]]", "", title.lower())
    title = re.sub(r"\s(feat|ft)\.?\s.*", "", title)
    return re.sub(r"[\W_]+", " ", title).strip()


def campaign_stats(album, singles):
    """Date arithmetic belongs in code. Models get it wrong too often."""
    try:
        days = [date.fromisoformat(s["date"]) for s in singles]
        released = date.fromisoformat(album["date"])
    except (TypeError, ValueError):  # Deezer sometimes has no real date
        return {"singles": len(singles), "error": "a release has no usable date"}
    return {
        "singles": len(singles),
        "days_between_singles": [(b - a).days for a, b in zip(days, days[1:])],
        "days_first_single_to_album": (released - days[0]).days if days else None,
        "days_last_single_to_album": (released - days[-1]).days if days else None,
    }


def submit_rollout(seen, album_id, single_ids, notes):
    """The model only picks IDs. Titles and dates come from real lookup
    results, so it can't invent a release."""
    unknown = [i for i in [album_id, *single_ids] if i not in seen]
    if unknown:
        raise ValueError(f"IDs never returned by lookup_artist: {unknown}")
    singles = sorted((seen[i] for i in dict.fromkeys(single_ids)),
                     key=lambda r: r["date"] or "")
    # Stores can list one single twice with different dates. Keep the earliest.
    first = {}
    for s in singles:
        first.setdefault(clean(s["title"]), s)
    singles = list(first.values())
    return {"album": seen[album_id], "singles": singles,
            "stats": campaign_stats(seen[album_id], singles), "notes": notes}


LOOKUPS = {"lookup_artist": lookup_artist, "get_tracklist": get_tracklist}


# ---------- the loop ----------

def run_agent(client, artist, album, log, tracklist=True):
    seen = {}  # every release the agent has really looked up
    tools = [t for t in TOOLS if tracklist or t["name"] != "get_tracklist"]
    offered = {t["name"] for t in tools}
    system = SYSTEM + (TRACKLIST_HINT if tracklist else "")
    messages = [{
        "role": "user",
        "content": f"Research the rollout of the album {album!r} by {artist!r}.",
    }]

    for step in range(1, MAX_STEPS + 1):
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=system, tools=tools, messages=messages,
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
                if call.name not in offered:
                    raise ValueError(f"Unknown tool: {call.name}")
                output, failed = LOOKUPS[call.name](seen, **call.input), False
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


def research(client, artist, album, out=HERE / "runs", tracklist=True):
    out.mkdir(exist_ok=True)
    name = slug(artist, album)
    result_path = out / f"{name}.json"
    result_path.unlink(missing_ok=True)  # a failed rerun must not keep an old answer
    with open(out / f"{name}.log.jsonl", "w", encoding="utf-8") as f:
        def log(event):
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
        try:
            answer = run_agent(client, artist, album, log, tracklist)
        except Exception as error:
            log({"fatal": str(error)})
            print(f"FAILED  {artist} - {album}: {error}")
            return None
    result_path.write_text(json.dumps(answer, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n{artist} - {answer['album']['title']} ({answer['album']['date']})")
    for s in answer["singles"]:
        print(f"  {s['date']}  {s['title']}")
    print(f"  stats: {answer['stats']}")
    print(f"  notes: {answer['notes']}")
    return answer


def main():
    p = argparse.ArgumentParser()
    p.add_argument("artist", nargs="?")
    p.add_argument("album", nargs="?")
    p.add_argument("--truth", help="CSV with artist and album columns")
    p.add_argument("--no-tracklist", action="store_true",
                   help="baseline: no get_tracklist tool, results go to runs-baseline/")
    args = p.parse_args()
    out = HERE / ("runs-baseline" if args.no_tracklist else "runs")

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
        research(client, artist, album, out, tracklist=not args.no_tracklist)


if __name__ == "__main__":
    main()
