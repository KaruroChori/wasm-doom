# wasm-doom

Modified [doomgeneric](https://github.com/ozkl/doomgeneric) built as a
`wasm32-wasi` reactor module for the lzcc browser demo.

## Layout

- `engine/` — doomgeneric source plus the WASI backend (`doomgeneric_wasi.c`);
- `assets/build-wad.py` — builds the demo IWAD from Freedoom Phase 1 with a
  remixed palette, textures, flats, HUD, menu art, enemy/weapon sprites and the
  embedded soundtrack (`LZREQ`/`LZLLB` OGG lumps);
- `engine/dg_audio.c`, `engine/dg_music.c` — engine-owned SFX/music mixer;
  platform glue only supplies output and pulls `DG_AudioRender()` PCM;
- `scripts/` — Freedoom fetch and build scripts.

## Build

Requires Python 3, a wasm32-wasi lzcc cross compiler and the Freedoom Phase 1
base WAD.

```sh
python3 scripts/fetch-freedoom.py
LZCC_WASM_BIN=../lzcc/build/cross-wasm32-wasi ./scripts/build.sh
```

Outputs `build/lzcc_doom.wasm` and `build/lzcc_doom.wad`.

## Licenses

- Engine/doomgeneric: GPL-2.0 (`LICENSE`, `README.doomgeneric.md`).
- Freedoom base and map: BSD-3-Clause (`third_party/freedoom/`).
- Custom remix assets/palette/HUD/menu/enemy/weapon art: original to this project.
