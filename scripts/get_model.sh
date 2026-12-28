#!/usr/bin/env bash
# Downloads the models listed in models.lock.json into models/ (about 4 GB). Safe to stop and rerun.
set -eo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$root/env.sh"
source "$root/scripts/fetch.sh"

list="$(python -c '
import json, sys
for model in json.load(open(sys.argv[1], encoding="utf-8")).values():
    print(model["source"], model["file"], model["size"], model["sha256"])
' "$CAVEAT/models.lock.json" | tr -d '\r')"
while read -r source file size sha256; do
  fetch "$source" "$CAVEAT/models/$file" "$size" "$sha256" </dev/null
done <<< "$list"
echo "Both models are ready."
