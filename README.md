# Rollout research agent

Give it an artist and an album. It finds the singles that led up to the album
and returns them with dates. `score.py` checks its answers against yours.

![Terminal demo: title-matching scores, then the offline test running the real agent loop with a scripted model](docs/demo.gif)

*`eval_titles.py` scores title matching on 47 labeled pairs. `test_offline.py` runs the real agent loop with a scripted model and fake Deezer data, so it needs no API key. The red "FAILED" line is a scenario that tests what happens when the agent runs out of steps.*

## Setup

```
python3 -m venv .venv && source .venv/bin/activate
pip install anthropic
python test_offline.py               # no key needed
python check_live.py "Artist"        # real Deezer data, still no key
read -s "ANTHROPIC_API_KEY?Key: " && export ANTHROPIC_API_KEY   # zsh; billed per use
python agent.py "Artist" "Album"
```

Artist data comes from Deezer's public API, which needs no key. Web search runs
through the Anthropic API and aims for at most 5 searches per album.
To try another model: `export AGENT_MODEL=claude-haiku-5-5`

## Read it in this order

1. `run_agent` in `agent.py`: the whole loop
2. `TOOLS`: the descriptions are all the model knows about each tool
3. `submit_rollout`: code rejects any release or web page the model wasn't
   really shown
4. `runs/<mode>/*.log.jsonl`: every step of a run. Read these when an answer is wrong

## Score it

Hand-code 10 rollouts in `truth.csv` **before** you run the agent on them.
Separate singles with semicolons, and quote any field that contains a comma:

```
artist,album,album_date,singles
Some Artist,Some Album,2024-03-01,First Single; Second Single
```

Count only singles that came out before the album or on the same day.

Then run each version and compare them:

```
python agent.py --truth truth.csv --mode baseline
python agent.py --truth truth.csv --mode tracklist
python agent.py --truth truth.csv
python score.py
```

| Mode | Precision | Recall | Exact |
|---|---|---|---|
| baseline: Deezer releases only | | | |
| tracklist: + reads the album's tracklist | | | |
| web: + searches the web | | | |

Web mode costs more: searches are billed on top of tokens, and the results add
tokens too. Each answer lists its steps, searches and tokens under `cost`.

## Next steps

1. Read the logs of every rollout it got wrong and look for a pattern.
2. Fix the most common mistake, run again, and add a row to the table.
3. Collect more per rollout: videos, DJ premieres, label status.

## Known limits

- A web single must link to a page the search returned, but the code can't
  confirm the page gives that date. Open the link before you rely on it.
- Deezer dates can reflect a re-upload instead of the original release.
- Scores on 10 rollouts are rough. One changed answer can move them a lot.

## Matching song titles (`clean()`), measured

The agent uses `clean()` to drop a single that a store lists twice, and `score.py` uses it to compare answers with `truth.csv`. So a missed match quietly adds duplicates and marks right answers wrong. A false match merges two different songs.

`titles.csv` has 47 labeled pairs of real-world store variants:
- **should match:** radio, single and album edits; remasters with the year before or after; feature credits; explicit and clean tags; accents; curly apostrophes; "&" vs "and"; "Pt. 2" vs "Part 2"
- **should not match:** remixes, live, acoustic, sped up, instrumental, demos, re-recordings like "(Taylor's Version)", different parts, and titles that are prefixes of others

| `python eval_titles.py` | precision | recall | accuracy |
|---|---|---|---|
| before | 100% | 48% | 70% |
| after | 100% | 96% | 98% |

The fix lists the tags that name **the same recording** (`SAME_RECORDING`) and strips them whether they come in brackets or after " - ", even when stacked ("[Radio Edit] (Explicit)"). It also normalizes accents, apostrophes, "&" and "Pt.". Tags for different recordings are deliberately left alone. The one remaining miss is an ambiguous subtitle. `test_offline.py` fails if precision drops below 100% or recall below 95%.

The test set was written alongside the fix, so add any real mismatch you run into as a new row.
