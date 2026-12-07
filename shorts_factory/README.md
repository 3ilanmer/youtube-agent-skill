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
| `cut_crush` | a laser slices a shape again and again until it is N pieces (256-1000) | 999 PIECES! |
| `shape_fill` | balls multiply inside a shape outline (tree, star, gift, snowman, heart...) and pile up until it is full | MERRY CHRISTMAS! / FULL! |
| `giant_escape` | a ball grows on every bounce inside walls with one gap: does it escape or get stuck? | ESCAPED! / STUCK! |
| `block_breaker` | 1-3 balls smash through 1000-3000 tiny blocks; every N blocks a ball splits | ALL 2,000 GONE! |

The last four live in `extra/`, one file each. Drop a new file in there (see `extra/__init__.py`
for the interface) and the factory picks it up; new mechanics aim at 25-33 s of action.

## Christmas / winter skin

In December (`SHORTS_SEASON_P`, default 0.5 in December, 0 otherwise) about half of the concepts get the
`xmas` or `winter` palette and snowfall. Where hits are spaced out (ring escape, grow ball, giant escape,
cut/crush) most of them also play a public-domain carol one note per hit (Jingle Bells, We Wish You a
Merry Christmas, Deck the Halls, O Christmas Tree, Silent Night), sometimes with a "Guess the song!" hook.

## How it avoids repeats

Each concept is a signature of mechanic, palette, instrument, scale and the main parameters.
`log.jsonl` (or `$SHORTS_LOG`) keeps every signature made, and the sampler never reuses one. It also
never makes the same mechanic twice in a row, favours the least-used mechanic and rotates hooks.

Length is tuned per video: a headless pre-run adjusts the difficulty knob (ring gap, split chance,
growth) until the action lands between 32 and 55 seconds, then the identical run is rendered.

Nothing here uploads anything. Each video comes with a `.json` holding title, description and
hashtags for you to paste.
