# wasm-doom

Modified [doomgeneric](https://github.com/ozkl/doomgeneric) built as a
`wasm32-wasi` reactor module for the lzcc browser demo.

## Layout

- `engine/` — doomgeneric source and WASI backend (`doomgeneric_wasi.c`);
- `engine/dg_audio.c`, `engine/dg_music.c` — engine-owned SFX/music mixer;
- `assets/build-wad.py` — builds the demo IWAD from Freedoom Phase 1 with
  remixed art and audio (`LZREQ`/`LZLLB`/`LZFLT`);
- `assets/garden-map.wad` — Requiem Garden E1M1;
- `assets/build-garden-map.py`, `assets/smooth-map.py` — regenerate and round
  map geometry with ZDBSP;
- `scripts/` — Freedoom fetch and build scripts.

## Build

Requires Python 3, a wasm32-wasi lzcc cross compiler and the Freedoom Phase 1
base WAD.

```sh
python3 scripts/fetch-freedoom.py
LZCC_WASM_BIN=../lzcc/build/cross-wasm32-wasi ./scripts/build.sh
```

Outputs `build/lzcc_doom.wasm` and `build/lzcc_doom.wad`.

## Mapping

From the pages checkout, edit `sites/lzcc/public/wasm/lzcc_doom.wad` in SLADE 3
or Ultimate Doom Builder, then extract the map into `assets/`:

```sh
python3 assets/extract-map.py edited.wad E1M1 assets/garden-map.wad
python3 assets/extract-map.py edited.wad E1M2 assets/depot-map.wad  # optional
```

Rebuild with `bun run --cwd sites/lzcc build`. Map tools (from this repo root):

```sh
ZDBSP=/path/to/zdbsp python3 assets/build-garden-map.py assets/garden-map.wad
ZDBSP=/path/to/zdbsp python3 assets/smooth-map.py input.wad output.wad
```

`smooth-map.py` rounds remaining 90-degree corners and clears stray special 15
lines. Ambient machines use thing IDs `15001`–`15005`; passive training dummies
use `15010`–`15014`.

## Licenses

- Engine/doomgeneric: GPL-2.0 (`LICENSE`, `README.doomgeneric.md`).
- Freedoom base and map: BSD-3-Clause (`third_party/freedoom/`).
- Custom remix assets: original to this project.
