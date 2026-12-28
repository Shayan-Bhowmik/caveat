#!/usr/bin/env bash
# Downloads the pinned llama.cpp server for Windows and NVIDIA cards into .tools/llama (about 660 MB).
set -eo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$root/env.sh"
source "$root/scripts/fetch.sh"

# b13368 is the build behind the stable release v1.2.0. Hashes are the ones GitHub publishes.
build="b13368"
releases="https://github.com/ggml-org/llama.cpp/releases/download/$build"
server_zip="llama-$build-bin-win-cuda-13.5-x64.zip"
runtime_zip="cudart-llama-bin-win-cuda-13.5-x64.zip"
downloads="$CAVEAT/.cache/downloads"
folder="$CAVEAT/.tools/llama"

if [ "$(cat "$folder/build.txt" 2>/dev/null)" = "$build" ]; then
  echo "llama.cpp $build is already in .tools/llama"
  exit 0
fi

fetch "$releases/$server_zip" "$downloads/$server_zip" 229711961 \
  587ec596e095bfdfa796197e47a8cd7116e580bf654d853f46fa5dd6e4efe70e
fetch "$releases/$runtime_zip" "$downloads/$runtime_zip" 426314199 \
  c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba

rm -rf "$folder" || { echo "The old server is in use. Run 'caveat model stop' and try again."; exit 1; }
for zip in "$server_zip" "$runtime_zip"; do
  python -m zipfile -e "$downloads/$zip" "$folder"
done
"$folder/llama-server.exe" --version
"$folder/llama-server.exe" --list-devices
echo "$build" > "$folder/build.txt"
rm -f "$downloads/$server_zip" "$downloads/$runtime_zip"
echo "llama.cpp $build is ready in .tools/llama"
