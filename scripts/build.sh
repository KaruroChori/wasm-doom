#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
out=${1:-"$root/build"}
mkdir -p "$out"
lzcc=${LZCC_WASM_BIN:-}
if [ -z "$lzcc" ]; then
    for candidate in "$root/../lzcc/build/cross-wasm32-wasi" "$root/../test-rysana/lzcc/build/cross-wasm32-wasi"; do
        if [ -f "$candidate" ]; then lzcc=$candidate; break; fi
    done
fi
if [ -z "$lzcc" ]; then
    echo "Set LZCC_WASM_BIN to a wasm32-wasi lzcc cross compiler" >&2
    exit 1
fi
wad=${FREEDOOM_WAD:-"$root/.cache/freedoom1.wad"}
if [ ! -f "$wad" ]; then
    python3 "$root/scripts/fetch-freedoom.py" "$wad"
fi
python3 "$root/assets/build-wad.py" "$wad" "$out/lzcc_doom.wad"
files=$(find "$root/engine" -maxdepth 1 -name '*.c' | sort)
# shellcheck disable=SC2086
"$lzcc" -std=c23 -O1 -DDOOMGENERIC_RESX=320 -DDOOMGENERIC_RESY=200 \
    -mexec-model=reactor -I"$root/engine" $files -o "$out/lzcc_doom.wasm"
echo "built $out/lzcc_doom.wasm and $out/lzcc_doom.wad"
