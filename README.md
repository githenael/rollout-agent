# Rollout research agent

Give it an artist and an album. It finds the singles that led up to the album
and returns them with dates. `score.py` checks its answers against yours.

## Setup

```
python3 -m venv .venv && source .venv/bin/activate
pip install anthropic
python test_offline.py               # no key needed
export ANTHROPIC_API_KEY=...         # from the Claude Console, billed per use
python agent.py "Artist" "Album"
```

Artist data comes from Deezer's public API, which needs no key.
To try another model: `export AGENT_MODEL=claude-haiku-5-5`

## Read it in this order

1. `run_agent` in `agent.py`: the whole loop
2. `TOOLS`: the descriptions are all the model knows about each tool
3. `submit_rollout`: the model picks IDs and code fills in the facts, so it
   can't invent a release
4. `runs/*.log.jsonl`: every step of a run. Read these when an answer is wrong

## Score it

Hand-code 10 rollouts in `truth.csv` **before** you run the agent on them.
Separate singles with semicolons, and quote any field that contains a comma:

```
artist,album,album_date,singles
Some Artist,Some Album,2024-03-01,First Single; Second Single
```

Then:

```
python agent.py --truth truth.csv
python score.py
```

Write the score down, change one thing, and run it again.

## Next steps

1. **Add a `get_tracklist` tool** (`https://api.deezer.com/album/{id}/tracks`).
   Right now the agent judges campaign singles by date and title alone, so it
   can't confirm a single is on the album. See whether precision goes up.
2. Compute the days between singles in plain code. Don't ask the model.
3. Add web search for what Deezer lacks: videos, DJ premieres, press.

## Known limits

- Deezer dates can reflect a re-upload instead of the original release.
- Scores on 10 rollouts are rough. One changed answer can move them a lot.
