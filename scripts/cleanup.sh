#!/usr/bin/env bash
# Removes this whole project folder from the PC.
#   bash scripts/cleanup.sh            shows what would go. Deletes nothing
#   bash scripts/cleanup.sh --delete   deletes, after you type DELETE CAVEAT
# It only ever deletes the folder it sits in.
set -uo pipefail

show_unpushed_work() {
  local root="$1" changed unpushed stashed
  echo "Work that is not on GitHub:"
  # Look for .git here, or Git would answer for a repo further up.
  if [ ! -e "$root/.git" ]; then
    echo "  WARNING: this is not a Git repo, so there may be no other copy of anything here."
    return
  fi
  if ! changed="$(git -C "$root" status --porcelain)" ||
    ! unpushed="$(git -C "$root" log --oneline HEAD --branches --tags --not --remotes)" ||
    ! stashed="$(git -C "$root" stash list)"; then
    echo "  WARNING: Git could not check this folder, so assume some work is not pushed."
    return
  fi
  if [ -n "$changed" ]; then echo "  WARNING: changes not committed:"; echo "$changed"; fi
  if [ -n "$unpushed" ]; then echo "  WARNING: commits not pushed:"; echo "$unpushed"; fi
  if [ -n "$stashed" ]; then echo "  WARNING: stashed changes:"; echo "$stashed"; fi
  if [ -z "$changed$unpushed$stashed" ]; then echo "  None found."; fi
  echo "  Files in .gitignore are never on GitHub: runs/, models/, .env files and the planning"
  echo "  documents (CLAUDE.md, PRD.md, PLAN.md, TICKETS.md). Copy any you want to keep."
}

# Everything is in one function so bash has read the whole script before deleting it.
main() {
  local root answer
  root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" || exit 1
  if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "--delete" ]; }; then
    echo "Usage: bash scripts/cleanup.sh [--delete]"
    exit 2
  fi
  if [ ! -f "$root/.caveat-root" ] || ! grep -qx '# Caveat' <(tr -d '\r' < "$root/CLAUDE.md" 2>/dev/null); then
    echo "Refused: $root does not hold both .caveat-root and Caveat's CLAUDE.md. Nothing was deleted."
    exit 1
  fi

  echo "This would be deleted: $root"
  (cd "$root" && find . -mindepth 1 -maxdepth 1 -exec du -sh {} +)
  echo
  show_unpushed_work "$root"
  echo
  bash "$root/scripts/footprint.sh" compare || echo "The check for new items outside this folder did not finish."
  echo

  if [ "${1:-}" != "--delete" ]; then
    echo "Preview only. Nothing was deleted."
    exit 0
  fi
  case "$(pwd -P)/" in
    "$root"/*)
      echo "Refused: this terminal is inside the folder. Run 'cd ..' out of it first. Nothing was deleted."
      exit 1
      ;;
  esac
  printf 'Type DELETE CAVEAT to delete it for good: '
  read -r answer || true
  if [ "$answer" != "DELETE CAVEAT" ]; then
    echo "Cancelled. Nothing was deleted."
    exit 1
  fi
  if rm -rf -- "$root" && [ ! -e "$root" ]; then
    echo "Deleted $root"
    exit 0
  fi
  echo "Some files are still in use. Run 'caveat model stop', close VS Code and Claude Code,"
  echo "then delete what is left in $root"
  exit 1
}

main "$@"
