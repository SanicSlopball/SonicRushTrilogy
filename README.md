# SonicRushWide: Rush Super Widescreen Trilogy Edition

SonicRushWide is a native 16:9 widescreen wrapper for the three Nintendo DS "Rush" games:

| Game | Code | ROM file name |
|---|---|---|
| Sonic Rush | ASC | `sr.nds` |
| Sonic Rush Adventure | A3Y | `sra.nds` |
| Sonic Colors (DS) | BXS | `scol.nds` |

The games are not stretched or cropped. A patched [melonDS](https://melonds.kuribo64.net/) core runs each game, and its hooks widen what
the game itself draws: object and sprite ranges, the camera view and the 3D scene. A compositor then rebuilds every frame for a 16:9 window.
It uses each game's own terrain, backdrops, sprites and 3D models, and draws the 3D at up to 4x the DS resolution.

**No game data is included. You need your own legally dumped ROMs.**

## Features

- **True widescreen in stages.** Every game gets a 16:9 view. Objects past the DS screen edge stay alive and visible, and the DS
  128-sprite limit is lifted.
- **High-resolution 3D** at 2x, 3x or 4x, drawn by an OpenGL 3.3 renderer. Menus, cut-scenes and results screens are included.
- **HUD moved to the corners** of the wide view.
- **Widescreen bosses.** In Sonic Rush and Rush Adventure, the boss takes up the full screen in a 16:9 setup. In rare cases, the screen will flip between the view of the upper and lower screens in Rush Adventure as necessary, when Sonic moves between them. In Sonic Colors, Both arena screens are widened (16:9 stacked), with the arena backgrounds taken from the game's own
  files. Toggle it in F2; it is on by default in Colors, has to be toggled on in Rush Adventure (off by default), and is the only default mode in Sonic Rush.
- **Super forms** for Sonic and Blaze in all three games (cheat menu), using the games' own Super models. They are built from your ROM
  the first time each game starts (a few seconds) and kept in `wide/supermodels`; none are shipped.
- **Menus and the touch screen** are shown as the DS screens at their own aspect ratio, and the mouse acts as the stylus.
- **Save states, press f5 to save, f9 to load the save, a launcher and gamepad support.**

## Requirements

- Windows 10/11, 64-bit.
- A GPU with OpenGL 3.3 for the high-resolution 3D. Without it the game still runs at the DS 3D resolution.
- Your own ROM dumps of the games (any of the three).

## Quick start (Windows build)

1. Download `SonicRushWide_win_<build>.zip` from Releases and unzip it anywhere.
2. Put your ROMs in the `SonicRushWide` folder as `sr.nds`, `sra.nds` and `scol.nds`. Optional cartridge saves go next to them as
   `sr.sav`, `sra.sav` and `scol.sav`.
3. Run `SonicRushWide.exe` and pick a game with the arrows, the mouse or a gamepad. Press Enter or A to start. Closing a game returns
   you to the launcher.

The Windows build comes with its own Python runtime, so there is nothing else to install.

## Controls

| Action | Keyboard | Gamepad |
|---|---|---|
| D-pad | Arrow keys | D-pad / left stick |
| A / B / X / Y | Z / X / C / V | DS layout by position: right / bottom / top / left face button |
| L / R | A / S | LB / RB (or the triggers) |
| Start / Select | Enter / Right Shift | Start / Back |
| Touch screen | Mouse | – |
| Cheat menu | F2 | Guide (or Back+Start) |
| Graphics menu | F1 | Back+LB |

Other keys: F3 shows fps and writes `wide/perf_log.txt`, F5 saves a state, F9 loads a state, F11 toggles fullscreen, F12 takes a
screenshot, and Esc quits.

## Options

**Graphics (F1)**
- *3D resolution*: Off / 2x / 3x / 4x. Restart the game after changing it. Enabled within the F1 menu's settings.
- *Display path*: Direct OpenGL (the default) or Compatible. If Direct OpenGL fails to start, the next start falls back to Compatible.

**Cheats (F2)**: level select, unlimited rings and lives, Super forms, unlock all 7 emeralds.

The Super form rules in Sonic Rush:
- Super Sonic needs the Super Forms cheat or all 7 Chaos Emeralds.
- Burning Blaze needs the Super Forms cheat **and** either the Unlock Emeralds cheat or all 7 Sol Emeralds in Blaze's save.

Settings, save states and logs are kept in the `wide` folder.

## Recommended setup

The project is tuned and tested at 1920x1080 (16:9) with 3D resolution 4x, Direct OpenGL and vsync on.

## Building from source

The source has two parts:
- `melonDS/`: the melonDS emulator core, with this project's patches (`TraceOracle`, the wide art pass in `GPU2D_Soft.cpp` / `GPU_Soft.cpp`).
- `wide/`: the worker (`wideworker.cpp`, the patched emulator process), the compositor (`wideplay.py`), the native renderer
  (`native/`), the launcher and the developer notes.

**Linux core and worker**
```sh
cmake -S melonDS -B melonDS/buildjit -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=ON \
      -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
make -C melonDS/buildjit -j8 core
cd melonDS
g++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -DJIT_ENABLED -std=gnu++17 -fPIC -fwrapv \
    -Wno-invalid-offsetof -Isrc -Ibuildjit/src -Isrc/teakra/include ../wide/wideworker.cpp ../wide/platform_stubs.cpp \
    -o wideworker buildjit/src/libcore.a buildjit/src/teakra/src/libteakra.a -lpthread
```

**Windows (cross-compiled with llvm-mingw)**
```sh
bash wide/windows/build_windows_zig_jit.sh <output dir>
```
This needs [llvm-mingw](https://github.com/mstorsjo/llvm-mingw) (20250114, ucrt). The compositor needs Python 3 with numpy, scipy,
Pillow, pygame and moderngl. It does not use OpenCV.

Developer notes are in `wide/HANDOFF.md`, the full change history is in `wide/ADDENDUM_36.md`, and debug switches are listed in
`wide/SWITCHES.md`.

## Legal

This is a fan project with no affiliation to SEGA, Sonic Team, Dimps or Nintendo. Sonic the Hedgehog and all related names are
trademarks of SEGA. No ROMs, BIOS files or other game data are part of this repository. Use dumps of cartridges you own.

The emulator core is based on melonDS, which is licensed under the GNU General Public License v3.0, and the derived work is distributed
under the same license.
