#!/usr/bin/env bash
# Render a batch of new Shorts into the shared project folder.
#   ./run_batch.sh [count]
# Output: /mnt/project-files/shorts/<YYYY-MM-DD>/<id>.mp4 + <id>.json
# The idea log lives next to the videos so it survives fresh containers.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
count="${1:-2}"
root="${SHORTS_ROOT:-/mnt/project-files/shorts}"
day="$(date -u +%F)"
mkdir -p "$root/$day"
python3 -c "import cairo" 2>/dev/null || pip install -q -r "$here/requirements.txt"
export SHORTS_LOG="$root/log.jsonl"
work="$(mktemp -d)"
python3 "$here/factory.py" --count "$count" --out "$work"
cp "$work"/*.mp4 "$work"/*.json "$root/$day/"
ls -1 "$work"/*.mp4 | xargs -n1 basename
rm -rf "$work"
