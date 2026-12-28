# Shared by get_llama.sh and get_model.sh. Use: source scripts/fetch.sh

# fetch URL FILE SIZE SHA256: downloads a file, carrying on from where it stopped last time.
fetch() {
  local url="$1" file="$2" size="$3" sha256="$4" part="$2.part" try have
  if [ -f "$file" ]; then
    echo "$sha256 *$file" | sha256sum --check --status && { echo "Already have $(basename "$file")"; return 0; }
    echo "$(basename "$file") doesn't match its SHA-256. Delete it and run this again."
    return 1
  fi
  mkdir -p "$(dirname "$file")"
  for try in $(seq 1 30); do
    have="$(stat -c %s "$part" 2>/dev/null || echo 0)"
    [ "$have" -ge "$size" ] && break
    echo "Downloading $(basename "$file"): $((have / 1048576)) of $((size / 1048576)) MB so far"
    # Give up on a stalled connection after 30 seconds, then resume.
    curl --fail --location --progress-bar --connect-timeout 20 --speed-limit 1000 --speed-time 30 \
      --continue-at - --output "$part" "$url" || sleep "${FETCH_WAIT:-3}"
  done
  have="$(stat -c %s "$part" 2>/dev/null || echo 0)"
  if [ "$have" -lt "$size" ]; then
    echo "The download keeps stopping. Run this again to carry on from $((have / 1048576)) MB."
    return 1
  fi
  echo "Checking SHA-256 ..."
  if ! echo "$sha256 *$part" | sha256sum --check --status; then
    rm -f "$part"
    echo "$(basename "$file") was damaged or is not the expected file, so it was deleted. Run this again."
    return 1
  fi
  mv "$part" "$file"
  echo "Saved $file"
}
