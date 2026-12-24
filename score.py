"""Compare the agent's answers in runs/ with your hand-coded truth.csv.

    python score.py                  score runs/
    python score.py runs-baseline    score the version without get_tracklist

precision: of the singles it listed, how many were right?  (low = over-includes)
recall:    of the real singles, how many did it find?      (low = misses things)
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

from agent import HERE, slug


def clean(title):
    title = re.sub(r"[(\[][^)\]]*\b(feat|ft|with|explicit|clean)\b[^)\]]*[)\]]", "", title.lower())
    title = re.sub(r"\s(feat|ft)\.?\s.*", "", title)
    return re.sub(r"[\W_]+", " ", title).strip()


def close(a, b, days=3):
    """Stores sometimes differ by a day or so."""
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= days
    except (TypeError, ValueError):
        return False


def score_row(row, answer):
    real = {clean(s) for s in row["singles"].split(";") if s.strip()}
    got = {clean(s["title"]) for s in answer["singles"]} if answer else set()
    return {
        "right": len(real & got), "listed": len(got), "real": len(real),
        "date_ok": bool(answer) and close(answer["album"]["date"], row["album_date"].strip()),
        "exact": answer is not None and real == got,
        "missed": sorted(real - got), "extra": sorted(got - real),
    }


def percent(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def main(truth=HERE / "truth.csv", runs=HERE / "runs"):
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


if __name__ == "__main__":
    main(runs=HERE / (sys.argv[1] if len(sys.argv) > 1 else "runs"))
