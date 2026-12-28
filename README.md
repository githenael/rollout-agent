# Rollout research agent

Give it an artist and an album. It finds the singles that led up to the album
and returns them with dates. `score.py` checks its answers against yours.

**[See whole rollouts drawn as transit maps](https://rollout-agent-web.vercel.app)**, with the article behind every stop.

![The agent looks up KAYTRANADA, reads the album's tracklist, runs five web searches, then lists four singles with dates and sources and explains what it left out](docs/demo.gif)

*A real run on KAYTRANADA's 99.9%, played back from its saved log and sped up. `python replay.py` plays it for you, with no key needed.*

## Setup

```
python3 -m venv .venv && source .venv/bin/activate
pip install anthropic
python test_offline.py               # no key needed
python replay.py                     # play back a real run, no key needed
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

`truth.csv` is the answer key: 10 dance albums and the 39 singles that led up to
them, written **before** the agent ran on any of them. Each row links its source,
and says why when a song was a close call. The agent only ever sees the artist and
album.

Only singles that came out before the album or on the same day count. To add an
album, separate singles with semicolons and quote any field that contains a comma.

Run each version and compare them:

```
python agent.py --truth truth.csv --mode baseline    # Deezer releases only
python agent.py --truth truth.csv --mode tracklist   # + reads the album's tracklist
python agent.py --truth truth.csv                    # + searches the web
python score.py
```

Results on December 26, 2026, with `claude-sonnet-5-6`, one run per album:

| Mode | Precision | Recall | Exact albums | Tokens per album |
|---|---|---|---|---|
| baseline: Deezer releases only | 100% | 74% | 6 of 10 | 7,000 |
| tracklist: + reads the album's tracklist | 100% | 74% | 6 of 10 | 14,000 |
| web: + searches the web | 97% | 97% | 8 of 10 | 50,000 |

`python score.py --saved` works these out from the answers in `results/`. No key needed.

- **Web search is what helps.** Deezer has no separate entry for many singles. It had
  none for Caribou's *Honey*, and the web found all four.
- **The tracklist tool didn't change which singles it found,** and doubled the tokens.
- **The two albums it got wrong.** Kaytranada's Stuntin came out as a double single that Deezer
  names only after Lover/Friend. The agent says so in its notes, but it can only answer
  with whole releases. It also counted Peggy Gou's I Go (2021), a close call the key
  leaves out.
- **One wrong album date.** Deezer doesn't list the original *Settle*, so the agent used
  a 2014 edition.

**The scoring was fixed after the run.** The first scores were 93% precision and 67%
recall for baseline and tracklist, and 92% and 90% for web. Two right answers had been
marked wrong: "Get Lucky (Radio Edit - feat. ...)", and "One Night/All Night |
Generator", which is two songs on one release. The agent and its answers didn't change.

## See it as a map

**Live at [rollout-agent-web.vercel.app](https://rollout-agent-web.vercel.app).**

![Popstar's rollout drawn as a transit map: four colored lines branch off as the campaign grows, and all of them end at release day](docs/map.png)

`web/` draws the timelines as transit maps. Each part of the campaign is a line, each event is a
stop at its real date, and all the lines end at release day. Pick a stop to see the quote and
the article behind it, or pick an article to see every stop it backs. Gray stops are events the
agent missed.

```
python build_web.py                      # rebuild from the saved answers
python build_web.py --from timelines     # or from your own runs
python -m http.server -d web 8000        # then open http://localhost:8000
```

The page is plain HTML, CSS and JavaScript, so any static host can serve the `web` folder. On
its own it only shows the saved maps.

### Compare rollouts

The Compare tab lines up several albums by days before release, with a table of who announced, released
and played shows when. Add your own rollout by typing its dates. It's saved only in your browser
and never sent to the server.

### Map a new album from the browser

`server.py` adds the "Find a rollout" page, which becomes the front page. The three scored albums
are under Examples. Type an artist and an album, watch each search and
article come in, and the map draws itself at the end.

```
pip install -r requirements.txt
read -s "ANTHROPIC_API_KEY?Key: " && export ANTHROPIC_API_KEY   # zsh; about $0.50 to $1 a run
python server.py             # opens http://localhost:8000, only on your computer
python test_server.py        # the whole thing against a pretend API, no key needed
```

To put it online, run `python server.py --online` with these set:

| Setting | What it does |
|---|---|
| `ANTHROPIC_API_KEY` | Pays for runs. It stays on the server and is never sent to the page |
| `PASSCODE` | Needed to start a run, at least 12 characters. The server won't start online without it |
| `YOUTUBE_API_KEY` | Optional. Adds the exact day each video and teaser went up. Lookups are free |
| `DAILY_RUNS` | Most runs in any 24 hours, 5 unless set. Failed and stopped runs count too |
| `DATA_DIR` | Where finished maps are saved. Point it at a disk that survives a redeploy |

**How the passcode is protected**

- It's only ever sent inside an encrypted request, never in an address, and the page forgets it when
  you reload or close it.
- The server keeps a fingerprint of it, not the passcode, and logs nothing about requests.
- Ten wrong tries in 15 minutes locks everyone out until it passes, however many come at once.
- There's no database and nothing typed is ever run as a command, so there's nothing to inject into.
- `test_server.py` tries to break in, then searches every reply, log, saved file and model request
  for the passcode and the API key.

What code can't protect: the hosting account itself, or a passcode that's easy to guess or shared.
Use a long random one (`openssl rand -base64 18`), and seal it and the API key in Railway.

Anyone can look at finished maps and follow a run in progress. Only one run goes at a time,
each stops after 20 minutes, and an album that's already mapped opens for free. New maps say
"not checked", because only the first three were scored against an answer key.

`railway.json` has what Railway needs. The live site is on Vercel, and `web/vercel.json` passes its
`/api` requests to the Railway server. If you deploy your own, put your server's address there. Also set a monthly spending limit in the Anthropic
Console, so a leaked passcode can't cost more than that.

## Timeline: the whole campaign, not just the singles

`timeline.py` builds a dated timeline: announcements, singles, videos, previews at shows,
tour news, interviews and social posts that got covered. It searches, opens articles, and
must back every entry with words copied from a page it opened.

```
python test_timeline.py                                  # no key needed
python timeline.py "Artist" "Album"                      # anywhere on the web
python timeline.py "Artist" "Album" --mode press         # only the music press listed in PRESS
```

**What code checks:** the page was really opened, the quoted words are on it, the quote names
the song, city or show it's about, and nothing is dated after the album. Anything that fails goes back to the model to fix. After two tries,
entries that still fail are dropped. If the page doesn't show the date, the entry is marked
"check the date".

**A second look at gaps.** Once a timeline is accepted, code finds the longest stretches of three weeks or
more with nothing in them, two at most, and sends the agent back to search only those dates. New events
pass the same checks. An empty answer is fine, and if anything goes wrong the first timeline is kept.

**What it doesn't check:** that the quote means what the entry says. Read the quote.

`timeline_truth.csv` is the answer key: 41 events across three rollouts, written before
the agent ran on them. To score both versions:

```
python timeline.py --truth timeline_truth.csv
python timeline.py --truth timeline_truth.csv --mode press
python timeline.py --score
```

Each entry can match only one event in the key, within three days. Entries that aren't in
the key are listed to read, since the key can't hold every interview or post.

Results on December 27, 2026, with `claude-sonnet-5-6`:

| Mode | Kaytranada | Fred again.. | Tinashe | Key events found | Page shows the date | Tokens per album |
|---|---|---|---|---|---|---|
| web: anywhere | 4 of 4 | 14 of 23 | 13 of 14 | 31 of 41 (76%) | 45 of 48 | 333,000 |
| press: music outlets only | 4 of 4 | 17 of 23 | 13 of 14 | 34 of 41 (83%) | 39 of 49 | 315,000 |

`python timeline.py --saved` works these out from the answers in `results/timeline/`, which
keep the first 90 characters of each quote.

- **Scores move between runs.** An earlier run the same day, with the first scorer and key,
  found 38 of 41 on the web and 31 of 41 in the press. So this doesn't show that either mode is better.
- **Short campaigns come back nearly complete.** USB002, with a new city or song almost every
  week for ten weeks, is where it falls short. Neither mode found Toronto or Chicago in November.
- **Together they found 36 of 41.** Each caught things the other missed.

**These scores are from before quotes had to name the event, and before the second look at gaps.**
Neither has been scored yet. The second look was built after seeing the missing November on USB002, so a
better score there won't prove much. An album it hasn't seen would be a fairer test.

**The key and scorer were fixed after the run.** The first scores were 30 (web) and 33 (press).
The key had USB002's announcement on September 30, the date of an article. It was September 25.
The scorer also rejected a correct album announcement because the agent called it "social".
The agent and its answers didn't change.

### Exact dates from YouTube

Articles often cover a video a day or two late, or never. With a `YOUTUBE_API_KEY`, web runs in the browser also list
the artist's uploads around the release, Shorts included. Each video counts as a page: the entry has
to quote its title, and code checks its date is within a day of the upload.

- `youtube.py` is all of it, and `python test_youtube.py` checks it without a key.
- YouTube doesn't let its data be kept over 30 days without checking it again. The server does that
  daily, and removes entries for videos that are gone.
- `python timeline.py` never uses YouTube, so the saved answers and scores here don't either. How much
  it helps hasn't been scored.
- The agent picks the channel, and code can't tell whether it's the official one.

Instagram, TikTok and X aren't read directly. Those posts only show up if an article covered them.

## Next steps

1. Let the agent name the songs on a release, so a double single counts in full.
2. Drop the tracklist tool, or find an album where it helps.
3. Score 10 albums it hasn't seen, since these results shaped the scoring.

## Known limits

- A web single must link to a page the search returned, but the code can't
  confirm the page gives that date. Open the link before you rely on it.
- Deezer dates can reflect a re-upload instead of the original release.
- Scores on 10 rollouts are rough. One changed answer can move them a lot.
- Most of the answer key comes from Wikipedia, which the agent can also find, so web
  mode is partly tested on finding and reading the same page.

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
