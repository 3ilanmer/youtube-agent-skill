# shorts_factory

Renders original "oddly satisfying" physics Shorts for Orbit Bliss (@orbitbliss) (1080x1920, 60 fps, synced sound) from code.
No AI video credits, no stock footage: every frame is drawn by the simulation.

```bash
pip install -r requirements.txt
python3 factory.py --count 2 --out ./out     # or ./run_batch.sh 2
```

## Mechanics

| id | what happens | payoff |
|---|---|---|
| `ring_escape` | a ball bounces inside rotating rings; going through a gap breaks the ring | ESCAPED! |
| `split_overflow` | every wall hit can split a ball; at the target count the container shatters | OVERFLOW! |
| `grow_ball` | the ball grows on every bounce, leaving outline art behind | FULL! |
| `color_war` | team balls repaint a grid; most cells at the buzzer wins | X WINS! |
| `pendulum_wave` | balls with tuned speeds drift through patterns and realign | LINED UP! |

## How it avoids repeats

Each concept is a signature of mechanic, palette, instrument, scale and the main parameters.
`log.jsonl` (or `$SHORTS_LOG`) keeps every signature made, and the sampler never reuses one. It also
never makes the same mechanic twice in a row, favours the least-used mechanic and rotates hooks.

Length is tuned per video: a headless pre-run adjusts the difficulty knob (ring gap, split chance,
growth) until the action lands between 32 and 55 seconds, then the identical run is rendered.

Nothing here uploads anything. Each video comes with a `.json` holding title, description and
hashtags for you to paste.

## Cross-posting to TikTok and Instagram Reels

`python platforms.py <folder>` reads every factory `.json` in a folder and writes `<id>.platforms.json`
(YouTube Shorts title, TikTok caption, Reels caption, at most 5 hashtags for Instagram, no `#shorts` on
TikTok) plus `posting_plan.md`, a checklist that puts each video in the 09:00 / 15:00 / 19:00 / 00:00
Istanbul slots, stronger mechanics first. It publishes nothing.
