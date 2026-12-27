"""Compare the agent's answers with your hand-coded truth.csv.

    python score.py              score every mode you have run, side by side
    python score.py baseline     score one mode
    python score.py --saved      score the runs kept in results/, no key needed

precision: of the singles it listed, how many were right?  (low = over-includes)
recall:    of the real singles, how many did it find?      (low = misses things)
"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

from agent import HERE, MODES, clean, slug


def close(a, b, days=3):
    """Stores sometimes differ by a day or so."""
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= days
    except (TypeError, ValueError):
        return False


def songs(title):
    """The songs on a release. Deezer names a double single "Song | Other Song"."""
    return {clean(part) for part in title.split(" | ")}


def score_row(row, answer):
    real = {clean(s) for s in row["singles"].split(";") if s.strip()}
    got = {song for s in answer["singles"] for song in songs(s["title"])} if answer else set()
    return {
        "right": len(real & got), "listed": len(got), "real": len(real),
        "date_ok": bool(answer) and close(answer["album"]["date"], row["album_date"].strip()),
        "exact": answer is not None and real == got,
        "missed": sorted(real - got), "extra": sorted(got - real),
    }


def percent(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def score_runs(truth, runs):
    with open(truth, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit("truth.csv is empty. Hand-code a few rollouts first (see README).")

    scores = []
    for row in rows:
        path = Path(runs) / f"{slug(row['artist'], row['album'])}.json"
        answer = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        s = score_row(row, answer)
        scores.append(s)
        status = "NO ANSWER" if answer is None else "exact" if s["exact"] else "off"
        print(f"{status:10} {row['artist']} - {row['album']}")
        if s["missed"]:
            print(f"           missed: {', '.join(s['missed'])}")
        if s["extra"]:
            print(f"           extra:  {', '.join(s['extra'])}")
        if answer and not s["date_ok"]:
            print(f"           album date: got {answer['album']['date']}, you have {row['album_date']}")

    total = {k: sum(s[k] for s in scores) for k in ("right", "listed", "real", "date_ok", "exact")}
    print(f"\nprecision        {percent(total['right'], total['listed'])}")
    print(f"recall           {percent(total['right'], total['real'])}")
    print(f"exact rollouts   {total['exact']}/{len(rows)}")
    print(f"album date right {total['date_ok']}/{len(rows)}")
    return total


def main(chosen):
    runs = HERE / ("results" if "--saved" in chosen else "runs")
    chosen = [m for m in chosen if m != "--saved"]
    wrong = [m for m in chosen if m not in MODES]
    if wrong:
        sys.exit(f"Unknown mode {wrong[0]!r}. Pick from: {', '.join(MODES)}")
    ran = [m for m in chosen or MODES if any((runs / m).glob("*.json"))]
    if not ran:
        sys.exit("No runs to score yet. Try: python agent.py --truth truth.csv")
    totals = {}
    for mode in ran:
        print(f"\n===== {mode} =====")
        totals[mode] = score_runs(HERE / "truth.csv", runs / mode)
    if len(ran) > 1:
        print(f"\n{'mode':12}{'precision':>10}{'recall':>8}{'exact':>7}")
        for mode, t in totals.items():
            print(f"{mode:12}{percent(t['right'], t['listed']):>10}"
                  f"{percent(t['right'], t['real']):>8}{t['exact']:>7}")


if __name__ == "__main__":
    main(sys.argv[1:])
