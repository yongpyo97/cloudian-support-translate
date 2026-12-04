#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
revision=94f81b463b7617e06d873ac71323ce71644c8399
upstream="$scratch/upstream"
snapshot="$scratch/project"
mkdir "$snapshot"
git init -q "$upstream"
git -C "$upstream" fetch -q --depth=1 https://github.com/haydenschmitty/floorplan.git "$revision"
git -C "$upstream" checkout -q --detach FETCH_HEAD
skill="$upstream/skills/floorplan"

git -C "$root" archive HEAD | tar -x -C "$snapshot"
git init -q "$snapshot"
git -C "$snapshot" add .
mkdir "$snapshot/floorplan"
cp -r "$snapshot/tools/floorplan/." "$snapshot/floorplan/"

# Start with the full map. The viewer still opens the details panel on selection.
python3 - "$skill/assets/viewer.html" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
old = "isPhone() || !store.get('panel', true)"
assert source.count(old) == 1
path.write_text(source.replace(old, "isPhone() || !store.get('panel', false)"))
PY
node "$skill/scripts/scan.mjs" "$snapshot"
node "$skill/scripts/build.mjs" "$snapshot"
node "$snapshot/floorplan/serve.mjs" --export "$scratch/map.html"
python3 - "$scratch/map.html" "$root/src/resources/cloudian-floorplan.html.gz" <<'PY'
import gzip
from pathlib import Path
import sys

html, output = map(Path, sys.argv[1:])
data = html.read_bytes()
assert b'data-floorplan-policy="export"' in data
assert b'window.FLOORPLAN = ' in data
temporary = output.with_suffix(".tmp")
temporary.write_bytes(gzip.compress(data, mtime=0))
temporary.replace(output)
PY
