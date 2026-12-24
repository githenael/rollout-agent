"""Check that Deezer still returns what the tools expect. Free, no API key.

    python check_live.py "Artist"
"""
import sys

import agent


def main(name):
    artists = agent.lookup_artist({}, name=name)["artists"]
    if not artists:
        sys.exit(f"Deezer has no artist called {name!r}")
    print("Matches:")
    for a in artists:
        print(f"  {a['id']}  {a['name']}  ({a['fans']} fans)")

    seen = {}
    found = agent.lookup_artist(seen, artist_id=artists[0]["id"])
    releases = found["releases"]
    print(f"\n{artists[0]['name']}: {len(releases)} releases"
          f"{' (list cut short)' if found['truncated'] else ''}")
    for r in releases[-10:]:
        print(f"  {r['date']}  {r['type']:8}  {r['title']}")

    missing = [r["title"] for r in releases if not r["type"] or not r["date"]]
    if missing:
        sys.exit(f"\nPROBLEM: no type or date on {missing[:5]}")
    if not releases:
        sys.exit("\nPROBLEM: no releases came back")
    albums = [r for r in releases if r["type"] == "album"] or releases
    tracks = agent.get_tracklist(seen, albums[-1]["id"])["tracks"]
    print(f"\n{albums[-1]['title']}: {len(tracks)} tracks")
    print("\nDeezer looks good" if tracks else "\nPROBLEM: no tracks came back")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('usage: python check_live.py "Artist"')
    main(sys.argv[1])
