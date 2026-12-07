# examples

Small inputs for every tool, in English and Turkish. The tests in `tests/` run on these, and they
are the quickest way to see what a tool prints before you feed it your own files.

| file | tool |
| --- | --- |
| `hooks.en.txt`, `hooks.tr.txt` | `skills/yt-script/hookscore.py` |
| `titles.en.txt`, `titles.tr.txt` | `skills/yt-package/title.py` |
| `transcript.en.srt`, `transcript.tr.srt` | `deadair.py`, `chapters.py`, `retention.py --transcript` |
| `retention.seconds.csv` | `retention.py`, position in seconds |
| `retention.ratio.csv` | `retention.py`, Studio-style 0-1 ratios with a header (`--duration 300`) |
| `retention.clock.csv` | `retention.py`, position as m:ss |
| `collected.json` | `skills/yt-viral/swipe.py` |

The numbers are made up for the tests. They are not anyone's real channel.
