# SonicRushWide: Rush Super Widescreen Trilogy Edition

SonicRushWide is a native 16:9 widescreen wrapper for the three Nintendo DS "Rush" games:

| Game | Game code | ROM file name |
|---|---|---|
| Sonic Rush | ASC | `sr.nds` |
| Sonic Rush Adventure | A3Y | `sra.nds` |
| Sonic Colors (DS) | BXS | `scol.nds` |

The games are not stretched or cropped. A patched [melonDS](https://melonds.kuribo64.net/) core runs each game, and its hooks widen
what the game itself draws: object and sprite ranges, the camera view and the 3D scene. A compositor then rebuilds every frame for a
16:9 window. It uses each game's own terrain, backdrops, sprites and 3D models, and draws the 3D at up to 4x the DS resolution.

**No game data is included. You need your own legally dumped ROMs.**

## Features

<<<<<<< HEAD
- **True widescreen in stages and bosses.** Every game gets a full 16:9 view. Objects past the DS screen edge stay alive and visible,
  and the DS 128-sprite limit is lifted.
- **High-resolution 3D** at 2x, 3x or 4x, drawn by an OpenGL 3.3 renderer. This covers stages, bosses, menus, cut-scenes and
  results screens. (Restart required when changing resolution scale in the F1 settings menu)
- **HUD in the corners** of the wide view.
- **Widescreen Bosses for the 3 games.** In Sonic Rush the main boss screen becomes the default screen, while the boss health is visible when pausing. In Rush Adventure, you need to enable Widescreen Bosses from the F2 menu for this feature. In Sonic Colors, both arena screens are widened (16:9 stacked), with the arena backgrounds taken from the game's own files. Like Rush Adventure, toggle it in F2; it is on by default.
- **Super forms** for Sonic and Blaze in all three games (cheat menu), using the games' own Super models. They are built from your
  ROM the first time each game starts (a few seconds) and kept in `wide/supermodels`; none are shipped.
- **Language choice** for US and European ROMs (F1).
- **Menus, cut-scenes and special stages** show the two DS screens side by side (or stacked) at their own aspect ratio. The mouse
  acts as the stylus on the touch screen.
- **Save states, a launcher and gamepad support.**
=======
- **True widescreen in stages and bosses.** Every game gets a full 16:9 view. Objects past the DS screen edge stay alive and visible,
  and the DS 128-sprite limit is lifted.
- **High-resolution 3D** at 2x, 3x or 4x, drawn by an OpenGL 3.3 renderer. This covers stages, bosses, menus, cut-scenes and
  results screens. (Restart required when changing resolution scale in the F1 settings menu)
- **HUD in the corners** of the wide view.
- **Widescreen Bosses for the 3 games.** In Sonic Rush the main boss screen becomes the default screen, while the boss health is visible when pausing. In Rush Adventure, you need to enable Widescreen Bosses from the F2 menu for this feature. In Sonic Colors, both arena screens are widened (16:9 stacked), with the arena backgrounds taken from the game's own files. Like Rush Adventure, toggle it in F2; it is on by default.
- **Super forms** for Sonic and Blaze in all three games (cheat menu), using the games' own Super models. They are built from your
  ROM the first time each game starts (a few seconds) and kept in `wide/supermodels`; none are shipped.
- **Language choice** for US and European ROMs (F1).
- **Menus, cut-scenes and special stages** show the two DS screens side by side (or stacked) at their own aspect ratio. The mouse
  acts as the stylus on the touch screen.
- **Save states, a launcher and gamepad support.**
>>>>>>> 6866f05514699d8d42e94797d98b96084d8c99d6

## Requirements

- Windows 10/11, 64-bit.
- A GPU with OpenGL 3.3 for the high-resolution 3D. Without it the games still run, with the 3D at the DS resolution.
- Your own ROM dumps of the games (any of the three).

## Quick start (Windows build)

1. Download `SonicRushWide_win_<build>.zip` from Releases and unzip it anywhere.
2. Put your ROMs in the `SonicRushWide` folder as `sr.nds`, `sra.nds` and `scol.nds`. Optional cartridge saves go next to them as
   `sr.sav`, `sra.sav` and `scol.sav`.
3. Run `SonicRushWide.exe` and pick a game with the arrows, the mouse or a gamepad. Press Enter or A to start. Closing a game
   returns you to the launcher.

The Windows build comes with its own Python runtime, so there is nothing else to install. The first start of each game takes a
few extra seconds while its Super models are built from your ROM.

## Controls

| Action | Keyboard | Gamepad |
|---|---|---|
| D-pad | Arrow keys | D-pad / left stick |
| A / B / X / Y | Z / X / C / V | Face buttons by position, DS layout (right = A, bottom = B, top = X, left = Y) |
| L / R | A / S | LB / RB (or the triggers) |
| Start / Select | Enter / Right Shift | Start / Back |
| Touch screen | Mouse (left button) | – |
| Graphics menu | F1 | Back + LB |
| Cheat menu | F2 | Guide (or Back + Start) |

| Key | Action |
|---|---|
| F3 | Show fps (also writes `wide/perf_log.txt`) |
| F5 / F9 | Save state / load state |
| F11 | Fullscreen on/off |
| F12 | Screenshot |
| Esc | Quit |

## Options

**Graphics (F1)**
<<<<<<< HEAD

| Option | Choices |
|---|---|
| Display mode | Windowed / Borderless fullscreen |
| VSync | On / Off |
| Menu / cutscene screens | Side by side / Stacked (original) |
| Scaling filter | Sharp bilinear / Smooth (bilinear) / Pixel (nearest) |
| Compositor | GPU (OpenGL) / CPU |
| 3D resolution | Off (DS 3D) / 2x / 3x / 4x (4K) |
| Display path | Direct OpenGL (default) / Compatible (SDL) |
| Language (US and European ROMs) | English / Français / Deutsch / Italiano / Español |
=======
- *3D resolution*: Off / 2x / 3x / 4x. Restart the game after changing it. Enabled within the F1 menu's settings.
- *Display path*: Direct OpenGL (the default) or Compatible. If Direct OpenGL fails to start, the next start falls back to Compatible.

**Cheats (F2)**: level select, unlimited rings and lives, Super forms, unlock all 7 emeralds.
>>>>>>> 6866f05514699d8d42e94797d98b96084d8c99d6

3D resolution, Display path and Language are marked **Restart Required**: they apply the next time the game starts. If Direct
OpenGL fails to start, the next start falls back to Compatible by itself. Language sets the DS system language, which the game uses
for its text; if the ROM doesn't include that language, the game uses its default.

**Cheats (F2)**: Level Select (with the character to play), Super Forms, Unlock Emeralds, Unlimited Rings, Unlimited Boost,
Unlimited Lives, Unlimited Time, and Widescreen bosses (Colors only).

Super form rules in Sonic Rush:
- Super Sonic needs the Super Forms cheat or all 7 Chaos Emeralds.
- Burning Blaze needs the Super Forms cheat **and** either the Unlock Emeralds cheat or all 7 Sol Emeralds in Blaze's save.

Settings, save states and logs are kept in the `wide` folder.

## Recommended setup

The project is tuned and tested at 1920x1080 (16:9) with 3D resolution 4x, Direct OpenGL and VSync on.

## Known issues

- The 3D outlines are drawn solid. The DS anti-aliases them into the background, so thin parts of the models, such as Sonic's arms,
  look darker than on the DS.
- In the Sonic Rush Adventure tutorial, an empty copy of Tails' dialog box can appear in the middle of the view.

## Reporting issues

A console window shows the game's messages. If something goes wrong, copy that text, and if you can, save a state (F5) at the spot.
The state is written to the `wide` folder.

## Building from source

The source has two parts:
- `melonDS/`: the melonDS emulator core, with this project's patches (`TraceOracle`, the wide art pass in `GPU2D_Soft.cpp` /
  `GPU_Soft.cpp`, the 3D export in `GPU3D.cpp`).
- `wide/`: the worker (`wideworker.cpp`, the patched emulator process), the compositor (`wideplay.py`), the native renderer
  (`native/`), the Super model builder (`tools/supermodel/`), the launcher and the developer notes.

**Linux core and worker**
```sh
cmake -S melonDS -B melonDS/buildjit -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=ON \
      -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
make -C melonDS/buildjit -j8 core
cd melonDS
g++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -DJIT_ENABLED -std=gnu++17 -fPIC -fwrapv \
    -Wno-invalid-offsetof -Isrc -Ibuildjit/src -Isrc/teakra/include ../wide/wideworker.cpp ../wide/platform_stubs.cpp \
    -o wideworker buildjit/src/libcore.a buildjit/src/teakra/src/libteakra.a -lpthread
bash ../wide/native/build_native3d.sh
```

**Windows (cross-compiled with llvm-mingw)**
```sh
bash wide/windows/build_windows_zig_jit.sh <output dir>
```
This needs [llvm-mingw](https://github.com/mstorsjo/llvm-mingw) (20250114, ucrt).

The compositor needs Python 3 with numpy, scipy, Pillow, pygame and moderngl. It does not use OpenCV. When packaging the Windows
build, copy `tools/supermodel/*.py` into `wide/supergen/` and leave `wide/supermodels/` empty.

Developer notes are in `wide/HANDOFF.md`, the full change history is in `wide/ADDENDUM_36.md`, and debug switches are listed in
`wide/SWITCHES.md`.

## Legal

This is a fan project with no affiliation to SEGA, Sonic Team, Dimps or Nintendo. Sonic the Hedgehog and all related names are
trademarks of SEGA. No ROMs, BIOS files or other game data are part of this repository. Use dumps of cartridges you own.

The emulator core is based on melonDS, which is licensed under the GNU General Public License v3.0. This derived work is
distributed under the same license.
