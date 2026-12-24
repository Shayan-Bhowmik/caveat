#!/usr/bin/env bash
# Records what exists on this PC outside the project, so clean-up can show what is new.
#   bash scripts/footprint.sh save      once, before installing anything
#   bash scripts/footprint.sh compare   list what has appeared since
set -euo pipefail
export LC_ALL=C.UTF-8

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
record="$root/.footprint/before.txt"

list_folders() {
  local appdata localappdata programs programdata folder
  appdata="$(cygpath -u "$APPDATA")"
  localappdata="$(cygpath -u "$LOCALAPPDATA")"
  programs="$(cygpath -u "$PROGRAMFILES")"
  programdata="$(cygpath -F 35)"  # Git Bash does not set PROGRAMDATA
  for folder in \
    "$HOME" "$HOME/.cache" "$HOME/.config" "$HOME/.local" "$HOME/.local/bin" "$HOME/.local/share" \
    "$localappdata" "$localappdata/Programs" "${localappdata}Low" "$appdata" \
    "$programs" "$programs (x86)" "$programdata" /c "$(dirname "$root")"; do
    if [ -d "$folder" ]; then
      # Some Windows folders can't be read; the rest of the listing is still good.
      find "$folder" -mindepth 1 -maxdepth 1 -printf 'folder   %p\n' 2>/dev/null || true
    fi
  done
  # Read npm's global folders directly, because env.sh changes npm's own idea of "global".
  for folder in "$appdata/npm/node_modules" "$programs/nodejs/node_modules"; do
    if [ -d "$folder" ]; then
      find "$folder" -mindepth 1 -maxdepth 1 -not -name '@*' -printf 'npm      %p\n'
      find "$folder" -mindepth 2 -maxdepth 2 -path '*/@*' -printf 'npm      %p\n'
    fi
  done
}

list_python_packages() {
  local python
  py -0p | tr -d '\r' | grep -oE '[A-Za-z]:\\.*\.exe' | while read -r python; do
    case "$(cygpath -u "$python")" in "$root"/*) continue ;; esac
    # -E ignores env.sh settings but still sees packages added with "pip --user".
    "$python" -EP -c 'import importlib.metadata as m, sys
for d in m.distributions(): print("python  ", sys.executable, d.metadata["Name"])' </dev/null
  done
}

list_windows_settings() {
  # Variable names only: their values could be secrets.
  powershell -NoProfile -Command '
    $ErrorActionPreference = "Stop"
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $keys = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    foreach ($key in $keys) { if (Test-Path $key) { Get-ChildItem $key | ForEach-Object {
      $name = $_.GetValue("DisplayName"); if ($name) { "program  $name" } } } }
    foreach ($scope in "User", "Machine") {
      [Environment]::GetEnvironmentVariables($scope).Keys | ForEach-Object { "variable $scope $_" } }'
}

snapshot() {
  { list_folders; list_python_packages; list_windows_settings; } | tr -d '\r' | sort -u
}

case "${1:-}" in
  save)
    if [ -e "$record" ]; then
      echo "Kept the first record ($(date -r "$record" '+%Y-%m-%d %H:%M')). It is never overwritten."
      exit 0
    fi
    mkdir -p "$root/.footprint"
    # Finish in a separate file first, so a failure can't leave a half-made record.
    snapshot > "$record.partial"
    mv "$record.partial" "$record"
    echo "Saved $(wc -l < "$record") entries to .footprint/before.txt"
    ;;
  compare)
    if [ ! -e "$record" ]; then
      echo "No footprint record, so new items can't be listed. Run: bash scripts/footprint.sh save"
      exit 1
    fi
    now="$(snapshot)"
    new="$(comm -13 "$record" <(printf '%s\n' "$now"))"
    if [ -z "$new" ]; then
      echo "Nothing new outside this project since $(date -r "$record" '+%Y-%m-%d %H:%M')."
    else
      echo "New outside this project since $(date -r "$record" '+%Y-%m-%d %H:%M')."
      echo "Other apps add things too, so check each one before removing it:"
      printf '%s\n' "$new"
    fi
    ;;
  *)
    echo "Usage: bash scripts/footprint.sh save | compare"
    exit 2
    ;;
esac
