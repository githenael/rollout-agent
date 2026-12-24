"""How well does clean() decide that two titles are the same song?

    python eval_titles.py           # precision / recall on titles.csv
    python eval_titles.py --show    # list every mistake

The agent uses clean() to drop duplicate singles (stores list one single
twice) and score.py uses it to compare answers with truth.csv, so a wrong
match quietly corrupts both. titles.csv is a labeled set of real-world
store variants: edits, remasters, feature credits, accents, "&" vs "and",
and versions that must NOT match (remixes, live, acoustic, sped up,
re-recordings, different parts, titles that are prefixes of others).
"""
import csv
import sys
from pathlib import Path

from agent import clean


def evaluate(match=lambda a, b: clean(a) == clean(b), path=Path(__file__).with_name("titles.csv")):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    tp = fp = fn = tn = 0
    mistakes = []
    for r in rows:
        said, truth = match(r["single"], r["album_track"]), r["same"] == "1"
        tp += said and truth
        fp += said and not truth
        fn += truth and not said
        tn += not said and not truth
        if said != truth:
            mistakes.append(("false match" if said else "missed", r["single"], r["album_track"], r["why"]))
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {"pairs": len(rows), "precision": precision, "recall": recall,
            "accuracy": (tp + tn) / len(rows), "mistakes": mistakes}


if __name__ == "__main__":
    r = evaluate()
    print(f"{r['pairs']} pairs   precision {r['precision']:.0%}   recall {r['recall']:.0%}   "
          f"accuracy {r['accuracy']:.0%}   mistakes {len(r['mistakes'])}")
    if "--show" in sys.argv:
        for kind, a, b, why in r["mistakes"]:
            print(f"  {kind:12} {a!r:45} vs {b!r:40} ({why})")
