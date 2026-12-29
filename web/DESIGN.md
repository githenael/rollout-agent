# Rollout Map: how it looks

A transit map for album rollouts, in the same family as
[Drake Number](https://github.com/githenael/drake-number) and
[Camelot](https://github.com/githenael/camelot-dj-engine). Flat, solid and readable.

## The idea
- **A line is a part of the campaign:** announcements, songs and videos, shows, press and posts.
- **Lines branch off as the campaign grows.** They're ordered by when each one started.
- **Every line ends at release day,** one big interchange.
- **The map is a real time axis.** Stops too close to tell apart share an interchange and sit a
  few pixels off, so the exact date is always written out when you pick one.
- **Every name says what the stop is:** a teaser, the official video, a remix and with whom. Nobody should
  have to click to tell two stops apart.
- **Teasers are small dots leading up to the real thing.** A run of them for one song shares one name.
- **Crowded lines use both sides.** Names go above the line, then below, so stops stay close to their
  real dates instead of being pushed along.
- **Quotes are highlighted like marked-up clippings,** since they're the proof.

## Rules
- Color means a line. The exceptions are the red sign on top, and amber for whatever is picked.
- Dashed stop: only the month is known. Gray stop: the agent missed it. Never hide either.
- White panels on a tinted ground, square-ish corners, thick strokes. No shadows, gradients or
  see-through layers.
- One typeface, Overpass, served from this folder.
- No album covers or photos. They belong to other people.
- Article cards are sized by how many stops they back.

## Pages
- **Find a rollout** is the front page. Maps made there are listed under the form.
- **Examples** holds the scored albums, each as a card with its real map in miniature. Gray stops
  show there too, so the score and the picture always agree.
- With no server to run searches, Examples becomes the front page.

## Compare
- Every line ends at the same release day, and distance is days before it. Your own plan is the red line.
- **A dot never moves sideways.** Crowded dots stack upward instead, because pushing them apart made a
  one-week rollout look like a month.
- Dots are small on a phone, so Earlier and Later step through them.

## Mapping a new album
- The form's two boxes are the two ends of a line, like Drake Number's From and To.
- While the agent works, each search and article is a stop on a plain ink line. The four line
  colors stay reserved for the map, and amber marks where it is now.

## On a phone
The map turns to run down the page, and a stop opens in place. Gaps between stops still follow
time, but are capped so there's less to scroll.
