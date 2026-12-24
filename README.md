# Rollout research agent

Give it an artist and an album. It finds the singles that led up to the album
and returns them with dates. `score.py` checks its answers against yours.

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
through the Anthropic API and is limited to about 5 searches per album.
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
