#!/usr/bin/env bash
# Render new Shorts into the shared project folder, filling posting slots in order.
#   ./run_batch.sh [count]
# Folders are posting dates: /mnt/project-files/shorts/<YYYY-MM-DD>/<id>.mp4 + <id>.json,
# with schedule.json mapping each video to a UTC slot from the research rules
# (06:00, 12:00, 16:00, 21:00). Each video goes to the earliest upcoming slot that has
# no video yet, so batches rendered ahead by other threads are never doubled.
# The no-repeat log lives next to the videos so it survives fresh containers.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
count="${1:-1}"
root="${SHORTS_ROOT:-/mnt/project-files/shorts}"
mkdir -p "$root"
python3 -c "import cairo" 2>/dev/null || pip install -q -r "$here/requirements.txt"
export SHORTS_LOG="$root/log.jsonl"
for _ in $(seq "$count"); do
  slot="$(python3 "$here/next_slot.py" "$root")"   # e.g. 2026-12-09T12:00:00Z
  day="${slot%%T*}"
  work="$(mktemp -d)"
  python3 "$here/factory.py" --count 1 --out "$work"
  mkdir -p "$root/$day"
  cp "$work"/*.mp4 "$work"/*.json "$root/$day/"
  python3 "$here/next_slot.py" "$root" --record "$slot" "$work"/*.json
  echo "$slot $(basename "$work"/*.mp4)"
  rm -rf "$work"
done
