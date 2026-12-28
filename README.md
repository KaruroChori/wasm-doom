# wasm-doom

Modified [doomgeneric](https://github.com/ozkl/doomgeneric) built as a
`wasm32-wasi` reactor module for the lzcc browser demo.

## Layout

- `engine/` — doomgeneric source plus the WASI backend (`doomgeneric_wasi.c`);
- `assets/build-wad.py` — builds the demo IWAD from Freedoom Phase 1 with a
  remixed palette, textures, flats, HUD, menu art, enemy/weapon sprites and the
  embedded soundtrack (`LZREQ`/`LZLLB`/`LZFLT` OGG lumps);
- `assets/build-garden-map.py`, `assets/garden-map.wad` — original Requiem
  Garden E1M1 map and its generated node/blockmap-enabled WAD (regenerate with
  `ZDBSP=/path/to/zdbsp python3 assets/build-garden-map.py`);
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

## Making your own maps

The build produces a full Doom-format IWAD-like WAD at
`sites/lzcc/public/wasm/lzcc_doom.wad` (after `bun run --cwd sites/lzcc build`).
It contains the restyled textures, flats, sprites, sounds, music, HUD and the two
maps `E1M1` (Requiem Garden) and `E1M2` (Requiem Depot).

### GUI editor workflow

1. Build once so `public/wasm/lzcc_doom.wad` exists.
2. Open `public/wasm/lzcc_doom.wad` in **SLADE 3** or **Ultimate Doom Builder**
   (choose Doom/Doom 1 format; it is a PWAD-like IWAD built from Freedoom).
3. Edit `E1M1` or `E1M2`, or create additional maps/things. The custom flats are in
   the `F_START`..`F_END` namespace, patches/textures in `P_START`..`P_END` and
   sprites in `S_START`..`S_END`.
4. Save the edited WAD, then extract the map into the source asset used by the build:
   ```sh
   python3 doom/assets/extract-map.py edited.wad E1M1 doom/assets/garden-map.wad
   python3 doom/assets/extract-map.py edited.wad E1M2 doom/assets/depot-map.wad
   ```
   `garden-map.wad` overrides E1M1; optional `depot-map.wad` overrides E1M2.
5. Rebuild: `bun run --cwd sites/lzcc build`. Do not edit textures/sprites/sounds
   directly in the WAD if you want changes to survive — those are regenerated from
   `assets/build-wad.py`.

### Python map generator

`assets/build-garden-map.py` is a self-contained map source template using a
sector grid, linedefs, things, custom ambient machine IDs (15001-15005), test
dummies (15010-15014) and automatic ZDBSP node building:

```sh
ZDBSP=/path/to/zdbsp python3 doom/assets/build-garden-map.py doom/assets/garden-map.wad
```

Edit its `SECTORS`, `fill(...)` room rectangles, `things` and exit switch block,
then run the command above and rebuild. ZDBSP can be built from
https://github.com/rheit/zdbsp (`cmake -S . -B build && cmake --build build`).

### Ambient machine and dummy IDs

- `15001` ambient POSS, `15002` ambient SPOS, `15003` ambient TROO,
  `15004` ambient SARG, `15005` ambient HEAD (wander passively, non-shootable).
- `15010`-`15014` passive high-health training dummies (POSS, SPOS, TROO, SARG,
  BRUISER); shootable but never attack.

