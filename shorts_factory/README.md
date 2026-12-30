# shorts_factory

Renders original "oddly satisfying" physics Shorts for Orbit Bliss (@orbitbliss) (1080x1920, 60 fps, synced sound) from code.
No AI video credits, no stock footage: every frame is drawn by the simulation.

```bash
pip install -r requirements.txt
python3 factory.py --count 2 --out ./out     # or ./run_batch.sh 2
```

`./run_batch.sh COUNT [UNTIL]` fills the earliest empty posting slots in `/mnt/project-files/shorts/`.
With `UNTIL` (a UTC date) it never fills a slot after that date and prints
`every slot through UNTIL is filled` when there is nothing to do. Production runs once a day
(20:07 UTC, after the daily feedback run) with `./run_batch.sh 8 "$(date -u -d tomorrow +%F)"`,
so stock never reaches past tomorrow and each day's videos follow the latest rules.
The slots come from `posting.utc_slots` in `production_rules.json` (six a day from 2026-12-10:
06:00, 10:00, 12:00, 16:00, 18:30 and 21:00 UTC; see `/mnt/project-files/shorts/SLOT_PLAN.md`).

## Mechanics

| id | what happens | payoff | weight |
|---|---|---|---|
| `split_shape` | balls multiply inside an emoji outline (tree, gift, bell, star, heart...) | the shape is revealed as a mosaic | 22% |
| `ring_tunnel` | 100 to 1000 rotating rings; the camera zooms out as each breaks, aligned gaps chain into streaks | ESCAPED! | 18% |
| `giant_ball` | a giant ball grows on every bounce and has to slip through a rotating gap | ESCAPED! or STUCK! | 12% |
| `saw_cut` | a spinning saw halves pieces of a giant ball until there are N pieces | N PIECES! | 12% |
| `color_war` | team balls repaint a grid (fixed named team colours); a ball whose square gets painted over switches sides, and the war is played out headless first so only one with a clear winner (8+ points ahead) is shown | X WINS! | 6% |
| `grow_ball` | the ball grows on every bounce, leaving outline art behind | FULL! | paused |
| `pendulum_wave`, `ring_escape`, `split_overflow` | earlier mechanics, kept but paused | | 0% |

Weights, lengths (25-35 s, 30% short 12-20 s, never over 40 s), title templates and hashtags come from
the research file (`$SHORTS_RULES`, default `/mnt/project-files/research/production_rules.json`), with
the same values built in as a fallback. Every title is checked: at most 8 words, exactly one emoji,
2-3 hashtags. In December 60% of videos get a winter skin (snow, Christmas palettes and shapes) and the
bounce-driven mechanics can play a public-domain melody one note per bounce ("Guess the song").
`song.share` in the rules file (e.g. `{"share": 0.33}`) makes that share of videos "Guess the song"
videos on a melody mechanic (ring_tunnel, giant_ball, grow_ball); without it they come up by chance (~3%).
Carols and winter skins stop with videos posted after December 25 (`--day` sets the posting date; `run_batch.sh` passes the slot's day). From then on songs come from the year-round tunes, plus Auld Lang Syne from December 29 to January 1.

Each "Guess the song" is a numbered episode: "SONG 65" stands above the question and the ending asks
viewers to follow for the next one. The number (`song_no` in the json and the log) goes on from the log.
The title stays the same, because the captions, the scheduling and the feedback run match on it.

## Adding a mechanic

Subclass `mechanics.Mechanic` (`step`, `draw`, `hud`, `finale_text`, set `done_t` at the payoff) and
register it in `MECHANICS`. To be sampled it also needs:

- `rule_category`: the research category it belongs to (for example `"crush_cut_saw"`). The category's
  weight from `production_rules.json` is split evenly between its mechanics.
- `sample_params(rng, window, short, winter)` (classmethod): returns `(params, key, N)`. `key` is the
  part of the no-repeat signature, `N` the number a title can quote (or `None`).
- `tune_knob = (param, min, max)`: the parameter that speeds the run up when raised. The tuner moves it
  until the payoff lands inside `window`.
- `title_templates`: titles with at most 8 words and one emoji; `{N}` is filled in.
- `check(t)` (optional but expected): record glitch metrics with `self.sanity.worst(...)` /
  `self.sanity.sustained(...)` (keys from `qc.PHYSICS_LIMITS`). Use the helpers in `physics.py`
  (`collide_discs` for ball-vs-ball, `ring_contact` for a ring with a gap) instead of hand-rolled
  reflections, so every mechanic has the same honest contacts.

## Physics and the quality gate

`physics.py` holds the shared contacts:

- **ball vs ball** (`collide_discs`): grid broadphase, impulses weighted by mass (r^2) plus positional
  correction. split_shape and saw_cut balls no longer pass through each other.
- **ring with a gap** (`ring_contact`): the solid part is a band, and the two gap ends are round posts that
  move with the spinning ring. A ball that does not fit hits the posts; a ball that fits slips out. This
  replaced "bounce off the full circle unless the ball fits", which made balls bounce off empty air in the
  gap and let a spinning ring slide through a ball (giant_ball, giant_escape, core_dive, core_race).

`factory.run()` draws each frame at the time of its last physics substep (a spinning ring is never drawn
behind the ball) and calls `mech.check()` every frame.

`qc.py` runs on every render before it is kept. It rejects a wrong format (size, 60 fps, streams,
length, dropped frames), bad audio levels, an empty first second, a frozen picture during the action,
single-frame flicker, a payoff shown for under 1.5 s, a black last frame, and any physics counter over
its limit (balls inside each other, outside their wall, inside a ring). A rejected render is deleted
and another one is made. Check finished videos by hand with `python3 shorts_factory/qc.py *.mp4`.

## Plug-in mechanics (`extra/`)

| id | what happens | payoff | category it shares |
|---|---|---|---|
| `cut_crush` | a laser slices a shape again and again until it is N pieces | N PIECES! | crush_cut_saw |
| `shape_fill` | balls multiply inside a tree/star/gift/snowman/heart outline and pile up until it is full | MERRY CHRISTMAS! / FULL! | split_multiply_into_shape |
| `giant_escape` | a ball grows every bounce inside 1-3 walls with one gap each | ESCAPED! / STUCK! | giant_ball_escape / stuck |
| `block_breaker` | balls smash through 500-3000 tiny blocks, splitting as they go | ALL N GONE! | ring_escape_big_count |
| `core_dive` | gravity pulls a ball inward through 5-10 rotating gap rings to a glowing core; it can bounce back out | CENTER! | spiral_reach_center |
| `core_race` | the same with 3 named balls ("Red, Green or Blue? Pick one"), live RINGS LEFT board | X WINS! | spiral_reach_center |
| `orbit_duel` | two named balls fight with orbiting satellites; hits take HP, every 3rd hit adds a satellite, the trailing ball spins faster | X WINS! | pick_a_side_battle |
| `marble_race` | 5-6 named marbles race down pegs, ramps, spinners and funnels; the camera follows the leader | X WINS! | marble_race |
| `gear_grind` | a spinning gear in the middle crushes every ball it touches, grows by that ball and spits out two new ones (fewer once the ring is crowded); live crushed counter, gear size and a balls-over-time graph | NO ROOM LEFT! | gear_crusher_multiply |
| `string_cut` | a ball bounces down a well through a stack of string layers and snaps one whole layer per bounce; each layer holds ×2 or ×3 the strings of the one above (1, 2, 4 … up to millions), counts down the left edge, snapped strands swing down from the walls, and a STRINGS LEFT countdown runs to 0 | N CUT! | string_cut_multiply |

The pick-a-side mechanics fill `{A}`, `{B}`, `{C}` in their titles from `params["title_fill"]`, and pre-run
several launches to keep the one with the most lead changes or setbacks that still lands in the length window.

Each module in `extra/` declares `NAME`, `CLASS`, `CATEGORY`, `TITLES`, `TUNE`, `sample(rng)` and
optionally `adjust(p, rng, window, short, winter)`; `extra/__init__.py` turns that into the contract
above and registers it in `MECHANICS`.

## The first two seconds

TikTok Promote data on our saw video (Dec 11): 75% of viewers left within 2 s, 7% stayed to 6 s,
nobody finished, but those who stayed liked it more than average. So every render now:

- opens on a 1.3x close-up of the action that pulls back to the full view within 1 s
  (`INTRO_ZOOM`, anchored at the top of the play area so it never runs into the counters),
- shows the question from frame 0, bigger and outlined (one line at up to 76 px when it fits,
  two lines at 52-60 px otherwise), popping in from 12% larger,
- plays an impact sound at frame 0.

Length follows `length` in the rules: 70% of videos are 15-20 s (`allowed_short_variant_s`,
`mix["12-20s"]`), and the daily feedback run moves that share only within `short_share_bounds`.

## How it avoids repeats

Each concept is a signature of mechanic, palette, instrument, scale and the main parameters.
`log.jsonl` (or `$SHORTS_LOG`) keeps every signature made, and the sampler never reuses one. It also
never makes the same mechanic twice in a row, favours the least-used mechanic and rotates hooks.

A day is the videos before this one, one per posting slot (`posting.utc_slots`, so five with six
slots). Within it, a kind (the research category, so `giant_escape` counts as `giant_ball`) shows up
once outside the song share, a song's melody mechanic at most twice, and no tune plays twice. That
keeps "Guess the song" at three or four a day, taking turns between `giant_ball` and `ring_tunnel`.
A tune is picked from the half of the remaining tunes heard longest ago, so tomorrow's songs are not
yesterday's. A mechanic never repeats its palette in a day, and the day's palettes spread out.
Whether a video is a song is a draw against `song.share`, except that a day stays near its share:
once the day's earlier videos are a song behind the next one is a song, once they are a song ahead
it is not. At 0.55 that gives every day of six slots two to four songs.

`mechanic_boost` in the rules file (`{"mechanics": [...], "factor": 2.0, "until": "YYYY-MM-DD"}`)
multiplies some mechanics' weights until that date, so new mechanics get shown before the daily
feedback run has numbers on them. After the date the research and feedback weights apply alone.

Length is tuned per video: a headless pre-run adjusts the difficulty knob (ring gap, split chance,
growth, cut chance) until the payoff lands inside the length window, then the identical run is
rendered. `giant_ball` picks its ending (escape or stuck) up front and re-throws until it gets it.

Nothing here uploads anything. Each video comes with a `.json` holding title, description and
hashtags for you to paste.

## Cross-posting to TikTok and Instagram Reels

`python platforms.py <folder>` reads every factory `.json` in a folder and writes `<id>.platforms.json`
(YouTube Shorts title, TikTok caption, Reels caption, at most 5 hashtags for Instagram, no `#shorts` on
TikTok) plus `posting_plan.md`, a checklist that puts each video in the 09:00 / 15:00 / 19:00 / 00:00
Istanbul slots, stronger mechanics first. It publishes nothing.

## Feedback loop (daily)

`feedback.py` learns from our own posts. A daily scheduled task (22:47 Istanbul) pulls the Orbit Bliss
YouTube (`YTVV*`) and TikTok (`TKPO*`) rows from Metricool analytics, plus Instagram Reels rows from
Buffer's per-post metrics (`--ig`, optional), and the script matches each post
to its video through the `schedule.json` slots, scores videos older than 48 h against the platform
median, and nudges `mechanics_priority` weights and the 12-20 s length share by the measured lift
(at least 3 videos per group, at most ±30% a day, paused mechanics stay paused, active ones keep a 5%
floor). Slot and title-template lifts are reported for now. The first clear winner (3x median and
1,000+ views) is flagged once as a paid-promotion candidate; nothing is spent. Output goes to
`/mnt/project-files/shorts/feedback/<date>/` (report.md, findings.json) with a backup of each rules
version.
