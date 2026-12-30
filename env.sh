# Keeps every package, cache and temp file inside this folder. Use: source env.sh
# It is sourced, so it must never call "exit" or "set -e": that would close your terminal.

_caveat_setup() {
  local root cache
  root="$(cygpath -m "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)")"
  cache="$root/.cache"
  mkdir -p "$cache/tmp" || return 1

  export CAVEAT="$root"
  export TEMP="$cache/tmp" TMP="$cache/tmp" TMPDIR="$cache/tmp"
  export XDG_CACHE_HOME="$cache/xdg"
  export PIP_CACHE_DIR="$cache/pip"
  export HF_HOME="$cache/huggingface" HF_HUB_CACHE="$cache/huggingface/hub"
  export LLAMA_CACHE="$cache/llama"
  export npm_config_cache="$cache/npm" npm_config_prefix="$cache/npm-global"
  export PLAYWRIGHT_BROWSERS_PATH="$cache/playwright"
  export NEXT_TELEMETRY_DISABLED=1  # It would also write to the user's own folders.
  export UV_CACHE_DIR="$cache/uv" UV_PYTHON_INSTALL_DIR="$cache/uv-python" UV_TOOL_DIR="$cache/uv-tools"
  export RUFF_CACHE_DIR="$cache/ruff"
  export PIP_REQUIRE_VIRTUALENV=true PYTHONNOUSERSITE=1 PYTHONUTF8=1

  if [ ! -f "$root/.venv/Scripts/activate" ]; then
    echo "Creating .venv with Python 3.12 ..."
    # "py -3.12" misses a Python that uv installed, so ask for that one by its full name.
    py -3.12 -m venv "$root/.venv" 2>/dev/null ||
      py -V:Astral/CPython3.12 -m venv "$root/.venv" || {
      echo "Not ready: Python 3.12 was not found. Run 'py -0p' to see what is installed."
      return 1
    }
  fi
  source "$root/.venv/Scripts/activate" || return 1

  # One Python call checks everything. A Windows program sees the values Git Bash really passes on.
  python - "$root" <<'PY'
import os, shutil, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
problems = []
names = """TEMP TMP TMPDIR XDG_CACHE_HOME PIP_CACHE_DIR HF_HOME HF_HUB_CACHE LLAMA_CACHE
npm_config_cache npm_config_prefix PLAYWRIGHT_BROWSERS_PATH UV_CACHE_DIR
UV_PYTHON_INSTALL_DIR UV_TOOL_DIR RUFF_CACHE_DIR""".split()
for name in names:
    value = os.environ.get(name, "")
    if not value or not Path(value).resolve().is_relative_to(root / ".cache"):
        problems.append(f"{name} points outside this folder: {value or 'not set'}")
if sys.version_info[:2] != (3, 12) or Path(sys.prefix).resolve() != root / ".venv":
    problems.append(f"python is {sys.version.split()[0]} in {sys.prefix}, not 3.12 in .venv. "
                    "If you moved this folder, delete .venv and try again")
pip = shutil.which("pip")
if not pip or Path(pip).resolve().parent != root / ".venv" / "Scripts":
    problems.append(f"pip is {pip}, not the one in .venv")
print("\n".join(f"Not ready: {p}" for p in problems) or "Ready")
sys.exit(bool(problems))
PY
}

_caveat_setup
