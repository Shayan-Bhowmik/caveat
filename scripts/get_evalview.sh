#!/usr/bin/env bash
# Installs EvalView, which bench/ compares Caveat with. It gets its own .venv, about 15 MB of
# downloads, so its packages can't change Caveat's. Use: source env.sh && bash scripts/get_evalview.sh
set -euo pipefail
[ -n "${CAVEAT:-}" ] || { echo "Run 'source env.sh' first"; exit 1; }

place="$CAVEAT/.tools/evalview"
[ -d "$place/venv" ] || python -m venv "$place/venv"
"$place/venv/Scripts/python" -m pip install --quiet "evalview==0.9.0"
mkdir -p "$place/home"
echo "Installed in $place"
