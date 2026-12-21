# Addendum 36 (Oct 19, 2026): side-band objects fixed, ring pop-in, emerald cheat

## Objects in the side bands came from the wrong place (user clips 15:09 and 15:22)
- **Symptom.** In Leaf Storm Act 1 (first loop, the floating grass platforms), platforms, vines, rings and enemies appeared and vanished in the left/right bands, and were cut at the centre seam (view x 466).
- **Cause.** workerlib installs a per-pass ADD of D px on the camera registers (`SR_TRACE_REGADD`, used by full-frame boss mode). The worker turns that ADD off while the view is on, but its first call ran in frame 0, before TraceOracle had parsed the env list on the first scanline. That call created a second entry, so in stage view both applied: each side pass drew sprites and 3D at **2·D** (500 px) instead of D. Side bands showed objects 250 px further out; real ones were missing until they reached the centre.
- **Proof.** RAM of the three workers at the same frame: sprite screen X differed by 500 per pass (Sonic 637 / 137 / −363); after the fix 250.
- **Fix (`wideworker.cpp`).** The ADD-off calls run from frame 1 on (`if (i > 0)`), so they update the env entries instead of adding new ones. Same for the 3D camera X (0x0233B340).

## Spawn range (rings and gimmicks popping in at DS x ≈ 300)
- `SR_WIDE_SPAWN` (spawn rectangle hooks at 0x02334EE4..F28) is now **on by default** (`SR_WIDE_SPAWN=0` turns it off). It was judged useless in m24 only because of the bug above.
- The spawner also builds a rectangle per object list: camera ± a per-list margin read at 0x02334F64 (list 0 gimmicks/enemies 256, **list 1 rings 16**, list 2 decoration 256). New hook at 0x02334F68 adds `SR_LIST_MARGIN` (default 320) to r1.
- List 1 is the ring layout (2-byte entries, spawned through 0x0235B0C8). List-0 type table 0x02364998: type 158 = special spring (`ac_gmk_special`), 67-76 springs, 64-66 goal ring, 43-49 item boxes.
- **Measured, z11, 2400 frames (`popin.py`, sprite blocks appearing away from the view edges):** right band 283 → 0, centre 119 → 32 (the remainder are tiny boost effects next to Sonic).

## Emerald cheat
- The save record is mirrored in RAM at **0x022C4674** (= offset 0 of a 0x320-byte save slot; slots form a ring buffer, highest counter at +0x10 wins; checksum at +0x0C, not plain CRC32).
- Character records at +0x18 (Sonic) and +0x70 (Blaze), 0x58 bytes each: byte 0 story progress, byte 2 lives, **byte 3 emerald bits 0-6**, then 21 best times (u32 frames, 7 zones × act 1/act 2/boss).
- **Sonic's emeralds: u8 0x022C468F. Blaze's: u8 0x022C46E7.** Current character: u8 0x022C4560 (0 Sonic, 1 Blaze).
- Verified on the stage-select panel: Sonic's byte drives his Chaos Emerald display directly. Blaze's display is also derived from her story progress, so on a cleared save she always shows all 7; her byte 3 is set as well.
- F2 **Unlock Emeralds** (worker bit 16, `--cheats emeralds`) sets bits 0-6 for both; the game writes them to the save on its next save.
- Super form now unlocks with all 7 of the current character's emeralds, or with the Super Forms cheat. On a 100% save, 50 rings + a jump in the air transforms without the cheat.

## Regression (`--check`, s2.txt, 2400 frames; same script for m35 and m36)
| Stage | m35 | m36 |
|---|---|---|
| z11 | – | 0.994 |
| z12 | – | 0.989 |
| z21 | 0.730 | 0.778 |
| z31 | – | 0.974 |
| z42 | – | 0.817 |
| z51 | – | 0.969 |
| z61 | 0.750 | 0.737 |
| z71 | – | 0.984 |
| z13 boss (s_boss.txt) | – | 0.966 |
These numbers are not comparable with older tables (different scripts/lengths).

## New debug switches
- `SR_OAMLOG=prefix` (OAM entries in use per engine per frame), `SR_OAMDUMP=prefix` (raw OAM + camera per frame), `SR_DUMP_PER_WORKER=1` with `SR_DUMP_AT`/`SR_DUMP_FILE` (RAM dump of every worker), `SR_KEEP_TRACE=dir` (keep each worker's trace dir) — one file per worker, suffixed `_<D>_<A_HALF>`.
- `SR_OBJMASKLOG=file` (per-frame 8×8 sprite mask of the view) + `tools/popin.py` (appear/vanish counts per band). `SR_TVLOG=file` (terrain visibility + BG priorities per frame). `SR_NO_FIXFILTER=1` (keep side-pass sprites that match the centre pixel for pixel). `SR_OBJDUMP` now accepts `%d` for one file per frame.
- `tools/probe2.cpp`: headless runner with `SR_SAVE`, touch (`T<x>,<y>` in scripts) and `POKE8=frame:addr:val` (held from that frame).

## Open
- Special stage black screen: not reproduced yet. Likely cause: the special stage uses the same display setup as boss arenas (mode 0, BG0 = 3D, OBJ on), so `classify` sends it to the boss compositor. Next: reach one (z12 special spring at world 4264, 2184; type 158) and check the stage tag / capture register.
- Windows exe: not started.

## Rebuild
Only `wideworker.cpp` changed in C++: relink the worker (or re-run `install.sh`). Python: `wideplay.py`, `workerlib.py`.

# Addendum 37 (Oct 19, 2026): m36 collision regression fixed
- **User clips (18:08-18:13):** Sonic circled the first Leaf Storm loop endlessly; objects appeared only when running back, or vanished on return.
- **Cause:** m36 widened object *creation* (SR_WIDE_SPAWN on by default, plus +320 px per-list margin on every list) but not *removal* (0x02068E58, own margin + 360). Objects such as the loop's invisible path switchers were created outside their removal range, deleted the next frame, and only created again when they re-entered from the other side.
- **Fix:** SR_WIDE_SPAWN is off again by default. The +320 px list margin applies to the **ring list only** (conditional hook at 0x02334F68, r0 = 0x02334B34; rings are removed only past 376 px, so they stay). Game logic is now identical to m35: Sonic's path matched m35 frame for frame over 3600 frames of z11.
- **Kept from m36:** the side-pass double-shift fix (correct objects in the side bands), ring placement, emerald cheat.
- **Result, z11 2400 frames:** right-band pop-in 283 (m35) -> 32; centre fidelity 0.982.
- **Optional, untested in play:** `SR_WIDE_SPAWN=1 SR_RANGE_MARGIN=1000 bash play.sh` widens creation and removal together (right-band pop-in 1, fidelity 0.997). Objects then stay alive further from Sonic, so play differs from the DS; check loops before making it the default.

# Addendum 38 (Oct 19, 2026): Super form tweaks, save states, special-stage groundwork
## Super form
- **Monitors while Super.** Item box dispatcher 0x0230DA90 (r2 = item): 0 random rings, 1 rings +5, 2 1-up, 3 tension +4800 (infinite boost), 4 tension +1600, **5 invincibility** (timer player+0x3B4, music), 6 and 7 shields (player+0x32C bits 28/29), 8-11 special items. The m33 hook replaced 6 with 5, i.e. it turned the shield monitor into invincibility and never caught invincibility. Now, while Super, **item 5 becomes item 3**: no music, no stars.
- **Flashing gauge.** Infinite boost = u16 0x02090B76 (timer, 0x140) with tension u16 0x02090B10 at 0x12C0 (4800); set at 0x0234314C. While Super both are held, so the bar flashes red and yellow like after the monitor, for Sonic and Blaze. Cleared when Super ends. Checked by holding the same values (`SR_HOLD16`): the bar alternates red and yellow.
## Save states
- **F5** saves, **F9** loads (`wide/states/quick.mst`, about 19 MB, 1.8 MB zipped). One file serves every worker: they run the same game; only the draw hooks differ. Only worker 1 writes it. Worker statics (Super timer etc.) are not in the state.
- Test switches: `--save-state-at N`, `--load-state-at N`. Round trip checked: a load at frame 1700 of a state saved at 1500 puts every worker back at frame 1500's position.
## Fix
- `--stage` overwrote `SR_POKES`, so user pokes never applied with it; they are now appended.
## Special stages (in progress)
- Special-stage code is overlay 1 (RAM 0x022C5C80, 0x593C0 bytes); it replaces the stage overlay at the same address, and its data is `ss/ss.ssd`, `ss/ss_1..7.sst`. So it cannot be reached by poking the zone/act word: zone 8 acts 0/1/2 load the extra/battle stages (z91, z92, z93 boss), not special stages.
- The special spring (list-0 type 158, constructor 0x02316698, contact callback 0x0231630C) was not found live at the layout position read for z12 (4264, 2184); the layout coordinates need checking.
- Next: load a user save state taken just before a special spring, then trace the transition and the display setup.
## Open
- After a death, the respawn showed the stage-start "6 Sonics" silhouettes again (seen once in a test run).

# Addendum 39 (Oct 19, 2026): special stage touch, Sonic's 3D seam, intro silhouettes, HUD hole
- **Special stage was treated as a boss arena** (same display: mode 0, BG0 3D, OBJ on), so mouse touch was off (`layout == 'boss'`). Boss now also requires the boss act (zone/act word act byte == 2; special stages keep act 0/1). Also in the worker: the 3D clip shift and the cheats' `play` test. Checked with the user's save state: the special stage shows both DS screens, scene 'other'.
- **Special stage steering:** while in a special stage (3D display entered straight from a stage), left/right on keyboard, d-pad or stick slide a held virtual stylus (6 px per frame, bottom screen y 150); the mouse still works and takes priority.
- **Line through Sonic's 3D model:** 3D is perspective, so the two 3D bands (main workers rows 0-191, lower workers 192-383) never join exactly, and the join sat on Sonic. Each worker now moves both bands down by Off3 = clamp(player view-y − 96, 0, 192) rounded to 8 (hdr[27]), so the player is inside the upper band. Rows above Off3 get no 3D (rarely used in stages).
- **"6 Sonics" at stage start:** the intro silhouette is the 3D model on a white 3D panel, screen-fixed, so every side pass drew a copy. The screen-fixed filter now covers 3D too; when most side-pass 3D equals the centre (screen-fixed 3D scene), the centre's edge columns are extended so the white panel fills the width. Checked through the menu start: one silhouette, full-width panel.
- **Invisible timer box:** objects under the DS HUD position were erased; now only the HUD's own pixels are removed.
- **Debug:** `SR_SCENELOG=1` prints scene tag and DISPCNT changes.
## Open (reported 19:21)
- "6 Sonics" + slowdown at the end-of-level screen (likely the same screen-fixed 3D, to check).
- Super/Burning Blaze should end at once when a boss is defeated or the goal ring is passed.
- Boss stage crash (natural progression or Level Select): not reproduced headless with this build (z13 via --stage and via Level Select with a 100% save). Need the terminal output if it still happens.
- Slowdown at stage start.

# Addendum 40 (Oct 19, 2026): cheats and Super in boss arenas
- In boss arenas the player structure is not at 0x020907C0: the camera target is the player (z13: 0x02090D40). The cheats and the Super form wrote the stage player (HUD 000 while 0x02090B6E held 88).
- The worker now uses a player base PL = camera target (0x0236AC60) on boss acts (act byte == 2), else 0x020907C0, for rings (+0x3AE), tension (+0x350), invincibility (+0x3B4), infinite boost (+0x3B6) and the air flags (+0x2D6). Altitude Limit keeps the fixed base (its camera target is the skydiving object).
- Checked in z13 with `--cheats rings,super`: HUD holds 088; Super activates.

# Addendum 41 (Oct 19, 2026): scaling filter
- F1 menu: **Scaling filter**, saved in settings.json: *Sharp bilinear* (default; each frame is enlarged 3x with nearest-neighbour on the CPU, the window's logical size is 3x, and SDL scales the rest with bilinear: crisp pixels, no shimmer), *Smooth* (bilinear only), *Pixel* (nearest only). Set through SDL_RENDER_SCALE_QUALITY before the window is created. Touch mapping uses the prescale factor.
- FPS: game logic runs at the DS's 60 fps; the window is capped at 60 (`clock.tick(60)`). With VSync on, a frame that takes a little over 16.7 ms waits a whole refresh, so the rate drops to 30. F3 shows fps, emulation and compose times; if emu + compose is close to 16 ms, turn VSync off in F1.
- 3D resolution: the workers use melonDS's software 3D renderer and read the 3D back as a separate layer; higher-resolution 3D (melonDS's OpenGL renderer) would need that path rebuilt. Not started.

# Addendum 42 (Oct 19, 2026): crash entering a boss by natural progression
- Traceback from the user: `backdrop` on `self.bg = None` in `compose`. During the act-to-boss hand-over the act byte was not yet 2, so the m39 boss test (boss act only) failed, the frame went to the stage path, and the boss arena has no BBG backdrop.
- Fixes: a scene whose stage has no backdrop shows the DS screens instead of crashing; the boss test also accepts a stage tag `z?3` (boss arena tag) besides act byte 2. Checked: z13 via --stage (boss), z11 (stage), the special-stage save state (not boss).

# Addendum 43 (Oct 19, 2026): Super activation and exits
- **Activation:** jump, then **DS B (keyboard X)** while airborne (was: any second jump press, which also fired during spindash). Still needs 50 rings, all 7 emeralds or the Super Forms cheat (then 1 ring).
- **Air flag fixed:** the old test (u16 player+0x2D6 bit 2) never changed; Super only started by chance. Player+0xC0 bit 2 is set on the ground and clear in the air (checked on 5 samples: ground, rising, falling). Checked: z11, jump at 1500, B at 1520 → invincibility 999, infinite-boost timer running, tension 4800.
- **Exits:** Super ends (and its invincibility, flashing gauge and tension are cleared) when lives drop (any death, pits included) and when the level timer u32 0x022C4580 (frames) stops for 20 frames while the player still moves (goal ring / stage clear, boss defeated; a pause stops both, so it does not count). Also when the scene leaves stage/boss play, as before. Not yet seen in play: goal ring, boss defeat, pit.

# Addendum 44 (Oct 19, 2026): act-end slowdown, results screen, gold boost aura, filter cost
- **Act-end slowdown (user save state at the goal):** the player runs past the level's right edge, `plan_view` gave up (view None) and every frame went through the old full-frame `compose` path (~21 ms of its own per frame here). The view now stays clamped at the level edge (within 4096 px of the level). Compose time through the end sequence on the test machine: ~64 -> ~48 ms (normal play ~37 ms).
- **Results screen 3D Sonic drawn twice** (both 3D bands): when the lower band's 3D equals the upper band's 192 rows higher (screen-fixed), the lower copy is dropped.
- **Super: boost aura turns gold.** The aura is 2D sprites; while Super, blue-dominant sprite pixels within 112 px horizontally, 96 above / 64 below the player are mapped to the same gold ramp as the 3D model. Not yet seen in a test frame.
- **Scaling filter cost:** default is now *Smooth*; *Sharp bilinear* prescales 2x instead of 3x (the CPU enlarge plus a 9x larger upload slowed full-size levels, worst under WSLg).
- Debug: `SR_TIMELOG=file` writes per frame: frame, emulation wait (ms), compose (ms), scene.

# Addendum 45 (Oct 19, 2026): Level Select character
- F2 menu: new row **Level Select character** (< Sonic > / < Blaze >; left/right or Enter/Z toggles), used by the next Level Select jump.
- Sent as bit 27 of the worker cheat word (bit 11 of the level request; zone/act decoding unaffected). During the scripted reboot the worker holds u8 0x022C4560 (0 Sonic, 1 Blaze) together with the zone/act word (frames 803-891).
- Test switch: `--jump-at FRAME:INDEX[:CHAR]`. Checked: `--jump-at 300:0:1` -> Blaze in z11 (Blaze HUD, Blaze sprite).

# Addendum 46 (Oct 19, 2026): transformation leap
- On the X (DS B) press that turns Super on, outside boss arenas only, the player's state routine (+0x68) is set to 0x023548A4 with its countdown (+0x0C) at 0. The game calls that routine for the player on the next frame, and it calls 0x023547F0, the game's own trick routine (animation 0x30, sound 0x4E, trick flags), so the game plays its celebrate spin and leap. Other jumps and tricks are unchanged; a second X while Super does nothing extra. Turn off with `SR_NO_SUPER_LEAP=1`.
- Checked in z11 (normal jump, then B): the fall stops on the press, then the spin and white flash play, then the landing.
- Found on the way: spring launch state = handler 0x0234A288, state id +0x328 = 0x13, +0x32C bit 1. Writing those directly did nothing (the game enters it through 0x023547F0).
- Gold recolour: ramp floor raised (L = 0.45 + 0.55·L) so dark blues (spin ball, shading) map to deep gold rather than brown; 2D aura sprites use a brighter gain (2.4).
## Open
- Shields visible while Super (hide the visual, keep the effect).
- Water Palace: thin blue water stripe misaligned; underwater graphics/performance.

# Addendum 47 (Oct 19, 2026): Altitude Limit freeze
- **Cause (user save state, frozen at 0:13:28):** ARM9 stuck at 0xFFFF0108 (BIOS exception loop) after `blx r0` at 0x0206C5F4 (an object's draw callback, obj+0x70) with r0 = 0x640 = 1600. In Altitude Limit the camera follows the skydiving object (0x02092220), and 0x020907C0 is not the player there: the Unlimited Boost cheat (and the Super exit) wrote tension 1600 to 0x020907C0+0x350 = another object's callback.
- **Fix:** cheats and the Super form write the player structure only when the camera follows it (camera target == PL; PL = 0x020907C0 in stages, the camera target in boss arenas). Otherwise rings/boost/Super are inactive (e.g. during the Altitude Limit skydive).
- Checked: z61 with `--cheats boost,rings,super` runs 2400 frames (game code running, level timer advancing); Super still activates in z11.
- Debug: an `SR_DUMP_AT` dump also prints the ARM9 pc/lr/r0/r1.
- Note: the user's save state had 31 rings; Super needs 50 rings + all 7 emeralds, or the Super Forms cheat (then 1 ring).

# Addendum 48 (Oct 19, 2026): Super activation after a normal jump (user save state)
- From the user's state (z11, Sonic, 88 rings, all emeralds, Super Forms + rings cheats), jump then X did nothing: Sonic was airborne (y 754 -> 744) but player+0xC0 bit 2 (m43's ground flag) stayed set. It only cleared in the wall-jump tests.
- Activation is now input-based: X (DS B) press while a jump (A) was pressed within the last 45 frames and Down is not held (spindash). Same ring/emerald/cheat conditions. Checked on the user's state: jump at +20 frames, X at +35 -> Super (invincibility timer running).

# Addendum 49 (Oct 19, 2026): cheats in Altitude Limit
- m47 wrote the player only when the camera target was 0x020907C0, so cheats and Super were off for the whole zone. In Altitude Limit the player structure is 0x02092220 (its ring field matched the HUD, 9).
- PL = camera target when its state routine (+0x68) lies in player code (0x02340000-0x0235FFFF), else 0x020907C0; nothing is written when the camera follows anything else. Checked with --cheats rings,boost: user's z61 state (target 0x02092220, rings held at 88), z11 (0x020907C0), z13 (0x02090D40).

# Addendum 50 (Oct 19, 2026): Altitude Limit cloud bank
- The screen-fixed cloud bank (m35 "decoration") was placed at its DS screen's camera row and extended down the view by repeating its bottom 64 rows: broken bands with gaps, and the HUD lives digits inside them. It is now drawn once, fixed to the view's bottom edge, repeated sideways only.
- User's z61 state, 380 frames, centre window vs real DS: 0.717 -> 0.946.
## Open
- Altitude Limit: the laser and other objects the user reported, not seen in the tested stretch.

# Addendum 51 (Oct 19, 2026): F2 menu layout
- The help line ran past the panel's right edge and the panel ran off the bottom. The panel is now sized from its contents (labels, values, help), the help is split into two lines, and the title is "CHEATS" with "F2 close" in the help. Checked by rendering the menu (684x384).

# Addendum 52 (Oct 19, 2026): Water Palace backdrop
- 256-wide BBG backdrops hold two pictures, one per DS screen (Water Palace: sky on the top screen, the underwater wall on the bottom). The compositor picked one picture per stage, so under water the view showed sky where the DS shows the wall. Each view row now takes the picture of the DS screen it belongs to (`row_engine` vs the physical top engine). `SR_BD_ONEPIC=1` restores the old behaviour.
## Open (Water Palace)
- The thin water-surface line is drawn at the wrong height (seen near view y 75 while the DS shows it at the water level).
- The sky/wall join is a hard horizontal cut where the DS has its 80 px screen gap.
- Shields hidden while Super: not started.

# Addendum 53 (Oct 19, 2026): shields hidden while Super; Dead Line backdrop; Dead Line door
- **Shields:** the shield visual is a separate effect object (state routine +0x68 = 0x02330E60 for one shield type, 0x02330848 for the other; owner +0x88 = player; created by 0x02331058 / 0x02330AEC). While Super, the worker zeroes those objects' draw callback (+0x70; the game skips drawing when it is 0) and restores it when Super ends. The shield (player+0x32C bits 28/29: protection, ring magnet) is untouched. Not tested in play: no test run picked up a monitor. Test switch `SR_FORCE_ITEM=N` turns every monitor into item N.
- **Two-picture backdrops:** each view row now takes the picture that its DS screen's engine selects with its own BG1 scroll (m50 assumed top screen = first picture, which is right for Water Palace but not for Dead Line). User's Dead Line Act 2 state: the strip at the top of the view is the top DS screen's outdoor picture, as on the DS; the rest is the indoor picture.
- **Dead Line Act 2 door (user state after the rocket):** the breakable wall (list-0 type 119, `ac_gmk_wall_braek01`) is alive at (5200, 2272), object 0x02093A60. Sonic only bounces on the spring below it (5168, 2432) and cannot gain speed. Same result with the logic hooks off (`SR_RANGE_MARGIN=0 SR_SPAWN_WIDEN=0 SR_LIST_MARGIN=0`), but the state was taken after the arrival. Needs a state from before boarding the rocket (the rocket probably breaks the wall).
## Open
- Water Palace: thin water-surface line drawn at the wrong height; hard sky/wall join.
- Altitude Limit: laser / object glitches (need a state).
- Dead Line Act 2 door (need a state before the rocket).

# Addendum 54 (Oct 19, 2026): Windows build
- **Package** `SonicRushWide_win_m51.zip` (~86 MB): `SonicRushWide.exe` (launcher), `bin\wideworker.exe` (patched melonDS core + worker, MinGW-w64, static), `python\` (portable CPython 3.12.7 from python-build-standalone with numpy 2.1.3, pygame-ce, Pillow, scipy Windows wheels), `wide\` (wideplay, workerlib, inputs, sr_widescreen_viewer, intro.txt, pause_banner.npy). No install; ROM as `sr.nds` next to the exe.
- **Worker changes:** stdin/stdout switched to binary mode on Windows (`_setmode`), else the frame pipes get newline translation.
- **Launcher:** finds the folder, checks for sr.nds (message box), starts `python\python.exe wide\wideplay.py sr.nds --exe bin\wideworker.exe` plus any extra arguments, passes its console handles on, and waits for Enter if wideplay exits with an error.
- **Tested under Wine (Linux):** the Windows worker driven by the Linux compositor, z11 1500 frames: 0.993. The whole package (launcher -> Windows Python -> Windows workers), z11 1300 frames: 0.995. Under Wine, Python needs a console (run through `script`); a normal Windows console is fine. Not yet run on real Windows.
- **Rebuild:** `wide/windows/build_windows.sh` (MinGW cross-build of the core, worker and launcher; downloads Python and the wheels; assembles the folder).

# Addendum 55 (Oct 20, 2026): Super colours from the final-boss models
- **Burning Blaze:** `mod/e_blz.nsbmd` (final boss) vs `mod/blz.nsbmd`: the coat purples become deep reds (115,0,0)-(246,0,0), the fur lavenders pink-reds (246,65,65)-(246,131,131)-(255,189,189). While Blaze is Super, purple/lavender pixels (b > g+25, r > g+10) of the 3D model and nearby sprites are mapped by brightness onto a ramp built from those colours (`BLAZE_RAMP`). The worker reports the character in hdr[28].
- **Super Sonic:** the gold ramp now comes from `mod/e_son.nsbmd`: (164,148,65) -> (197,172,41) -> (222,197,41) -> (246,205,0) -> (255,213,0) (`SONIC_RAMP`), replacing the hand-made orange-leaning ramp.
- The tan pixels during the trick spin are Sonic's skin and arms (about 174,125,93), not unconverted blue.

# Addendum 56 (Oct 20, 2026): GPU compositing, step 1
- F3 on the user's i9 + 3080 Ti (Windows build): 55 fps, emulation 2 ms, compose 15 ms. Profile here (z11, 900 frames): compose_view ~21 ms, of which paint_layers ~6 ms, backdrop sampling and the rest of compose_view ~7.4 ms, place_view ~2.9 ms, HUD split ~2 ms.
- **New `gpucomp.py`:** the DS layer mixing (paint_layers: backdrop, terrain BG2/BG3, 3D with 5-bit alpha, sprites by priority) runs in an OpenGL 3.3 fragment shader in an offscreen context (moderngl); the frame is read back (683x384x3), so the HUD, fade, menus, checks and window are unchanged. On by default; `SR_GPU=0` uses the CPU. If OpenGL 3.3 or moderngl is missing, it falls back to the CPU and says so.
- **Exactness:** `SR_GPU_CHECK=1` renders both ways and compares: z11, 797 frames, 0 differing pixels (Mesa llvmpipe).
- Windows package: adds moderngl 5.12.0 + glcontext 3.1.0 wheels and gpucomp.py.
- Next: backdrop sampling and the water tint in the shader (the other ~7 ms), then placing the worker layers on the GPU.

# Addendum 57 (Oct 20, 2026): GPU backdrop + F1 Compositor switch
- Backdrop sampling and the underwater tint moved into the shader (gpucomp `_FS2`/`paint_view`); pixel-identical to the CPU path (z11/z21/z42, ~1000 frames each).
- F1 menu row "Compositor" (GPU (OpenGL) / CPU), saved in settings; SR_GPU=0 still forces CPU.

# Addendum 58 (Oct 20, 2026): Altitude Limit backdrop + Rush Dash flame (user state)
- Backdrop: 256-wide art that tiles sideways (seam test; only z61/z62) wraps instead of mirroring. When the two per-screen pictures continue each other
  (flat filler rows around the middle), they are joined into one tall picture at 1x with a 32-row crossfade; no per-screen switching. Matches the DS (sky + cloud tops over the cloud field).
- Screen-fixed detection uses a 2-of-3 vote (centre pass OR the two side passes agree), so a sprite over the cloud bank in the centre pass no longer breaks the bank
  apart; side passes also drop pixels identical between them.
- Flame pixels the bank covered on engine A are filled from the lower workers' engine B (bank-free). The lower-worker sprite fill now runs after the HUD/bank removal.
- Debug: SR_OBJDUMPC (colour OBJDUMP), SR_OBJVDUMP (final sprite layer), SR_NOHUDRM.

# Addendum 59 (Oct 20, 2026): shields, Water Palace
- Super shield hiding no longer requires the shield's owner == PL (Blaze / relocated player structs); any shield object (routines 0x02330E60/0x02330848) is hidden while Super. Scan to 0x020C0000. Debug SR_OWNLOG.
- Full-width thin screen-fixed sprite strips (Water Palace water surface) are split from the HUD and repeated across the view at their own row; the boost gauge is no longer dragged out of the HUD by them.
- Backdrop pictures that are already one continuous tall image (z21: town/sky over the wall; seam test at the middle row) are drawn as one picture at 1x: no hard sky/wall join.

# Addendum 60 (Oct 20, 2026): user states (z21 underwater, z72 door, z61 laser)
- z21: continuous backdrop row now comes from engine A's BG1 scroll (wall under water, town above); rows below the picture repeat its last 64 rows.
- Water-surface strip dropped when the rows above it are already tinted (surface off-view; the game re-drew it wrapped onto the other screen). Strips must be textured (laser core rows are one colour).
- Laser beams: long thin runs (>=24 px, >=3 stacked rows of different colours) are exempt from the screen-fixed tests (they looked identical in every pass and were cut at the centre worker's edge). Remaining: small beam start caps at worker edges.
- z72 door: breaks with the rocket in this build (both views); not reproduced.

# Addendum 61 (Oct 20, 2026): performance
- GPU path no longer computes backdrop columns on the CPU; beam detection only on candidate rows, not for the lower workers.
- With VSync on a ~60 Hz desktop, clock.tick(60) is no longer applied on top (it could oversleep past a VBlank: ~49 fps with 16 ms compose).
- Profile (z21, this machine): hud_both ~13 ms, place_view ~10 ms are the CPU hot spots; next: cache per-frame dense images, overlap compose with the display flip.
- User m56 F3: compose 9-10 ms but 52-55 fps: the frame was compose + present (VSync wait) in series. Compose now runs on one dedicated thread
  (ThreadPoolExecutor(1): the GL context stays on that thread) while the main thread presents the previous frame; +1 frame display latency.
- F3 shows prep/send/draw/flip ms too (also in the end-of-run summary).

# Addendum 62 (Oct 20, 2026): one 3D camera, screen-space worker offsets; compose caches
- Vine swing (user state): the close-up 3D model was cut at the centre worker's edge: each worker moved the 3D camera by D, and near objects
  shift more than D (perspective parallax), so the side workers drew the model elsewhere. Now every worker uses the centre camera
  (camera X = v3x - D, Y = v3y + 96) and melonDS applies the worker offset in clip space before clipping (GPU3D.cpp Shift3DX/Y on vertices and
  BoxTest): the workers together render one wide perspective image. SR_3D_CAMSHIFT=1 = old behaviour. Intro/boss frames unchanged.
- compose: per-frame memoised pass comparisons (same()) and shared dense arrays (dref()); scipy.ndimage imported once; beam detector prefilter.
- F3 compose time measured inside the compose thread (m57 included the overlapped VSync wait).

# Addendum 63 (Oct 20, 2026): HUD only in the centre worker
- User clip: the HUD (gauge, lives) drawn by the side workers at their own screen-left covered world sprites there; removing the HUD copy left
  HUD-shaped holes in enemies. HUD sprites are OAM palette 1, priority 0, 4bpp (no stage object uses it, checked by full OAM dump SR_OAMFULL).
  melonDS: TraceOracle::HideHudPal skips those sprites (side + lower workers in the view); the capture marks palette-1 pixels with bit 30, and
  hud_both seeds the HUD mask from that mark in the centre pass. SR_SHOW_SIDE_HUD=1 restores the old behaviour.

# Addendum 64 (Oct 20, 2026): compose CPU cut (all pixel-identical: 6 reference scenes, eq.sh/cmp.py, deterministic)
- pygame-ce flip releases the GIL around SDL_RenderPresent (display.c pg_flip_internal), so Addendum 61's overlap is real.
- Terrain (BG2/BG3) on the GPU: cell atlas (32 cells/row, A = mask) + R32I cell maps uploaded once per stage; shader looks up world (vx,vy)+pixel
  (gpucomp _FS3/paint_view3/set_terrain). CPU layer() only for --check/SR_BGDUMP/GPU_CHECK. SR_NO_GPU_TERRAIN=1 = old path.
- place_view works on the workers' sparse pixel lists (place_view_sparse); SR_DENSE_PLACE=1 = old.
- hud_both: labelling/beam passes only when they can change the result; the five sprite/3D jobs run on a 4-thread pool while terrain is set up.
- long_runs: run lengths in one flat pass; --check-only masks (lay/fgmask) skipped in play.
- SR_SECT=1 prints per-section compose times. Local (2 cores, software GL) Leaf Storm CPU part ~16 -> ~8 ms/frame.

# Addendum 65 (Oct 20, 2026): round of user fixes
- Shields while Super: the visible bubble is a translucent 3D model (not the shield objects' sprite callback; hooks on 0x02326744 and the
  +0x5C blink flag had no effect). melonDS GPU3D marks translucent polygons (alpha 1..30) Degenerate while melonDS::HideTranslucent3D,
  set by the worker while Super in stages (not boss acts). Super's model is opaque. SR_SHOW_SUPER_SHIELD=1 = off. Also a compositor
  fallback drops translucent 3D near the player while Super.
- Boss pause panel: is_paused compared the PAUSE banner's exact values; the HUD-palette mark bit (Addendum 63) broke it. Masked.
- Water Palace: picture row = engine A's BG1 row at its own camera, 1:1; full-width surface strips kept only with dry rows above and
  water below (z2 only).
- Dead Line: treated as one continuous picture anchored to the top DS screen's scroll (planet on top, machinery below), and its scanline
  offsets come from the top screen's table (no tears). No more indoor/outdoor flipping.
- Zone 6: no OAM overflow in play (max 55); cloud bank detection stable (toggles only at death/restart); one-frame transients found were the
  game's own animations (laser pulse, hover exhaust). hud_both: cached on identical input; bank connectivity via binary_propagation.
- All other reference scenes pixel-identical (eq.sh); z21/z13 differ by the intended fixes.

# Addendum 66 (Oct 20, 2026): groundwork for Sonic Rush Adventure (A3YE) and Sonic Colors (BXSE)
- Terrain: StageAssets decodes both (zXY_raw.narc cells/tiles + zXY_map.narc palette/layers); checked visually (SRA z11, Colors z11).
  Backdrop (bg/zXY.bbg) decodes to 0 rows in both: format differs, to do.
- Hook mapping: exact and fuzzy (opcode-shape) signature searches of every Rush hook PC over the new games' ARM9 + overlays found no
  reliable matches: struct offsets / register use changed. Each hook needs live reverse engineering per game (camera getter, sprite
  world->screen, spawn rectangles, 3D camera records, player struct, zone/act/timer/lives).
- Safety: the worker detects the game code; for non-ASC games TraceOracle::HooksOff (no register hooks), no view camera, no cheats or
  level select, ClipX off; the compositor shows plain DS screens. Save states work. RushAdventure.bat / Colors.bat in the package.
- Next: user save files + states in early stages of each game -> RAM search for camera/player/zone variables -> port the hook set.

# Addendum 67 (Oct 20, 2026): Sonic Rush Adventure - first widescreen view
- Fixed: env SR_TRACE_REGADD was overwritten by workerlib (test hooks never applied); RegAdd{} initialised.
- SRA (A3Y*): cameras 0x02133AC8/0x02133B38 (+4 X, +8 Y, 20.12); sprite camera = args of 0x02070EE4 (r0 Ax, r1 Ay, r2 Bx, r3 By): SET to the
  view. 3D: game camera untouched, worker offset applied as melonDS Shift3DX/Y. Player struct pointer 0x0213F928 (+0x64/+0x68 X/Y, 20.12).
  Stage tag from the load list pointer 0x0210DCD0 (zXY_map.narc entry). Header converted to Rush's 24.8 units.
- BBG (SRA/Colors): height u16 at 0x16, width at 0x18. z1t uses bg/z11.bbg. Stage regex accepts z1t; NUL-stripped tags.
- Rush pixel-identical (eq.sh). Known SRA gaps: HUD/dialog boxes placed as world sprites (no HUD detection yet), backdrop rows/parallax,
  object spawn range (DS width only), lower-half 3D, zone/act/lives variables, cheats.

# Addendum 68 (Oct 20, 2026): SRA stages + level select
- Stage index u16 0x021339F4 (copied at 0x020054D8 from a menu field); static table 0x0210DCC0 of (file list, count) per stage; order in
  wideplay SRA_STAGES. Stage tag now from the index (0x0210DCD0 was just table entry 2 = tutorial).
- Level select (F2) for SRA: hook 0x020054D8 r0 = chosen index; the next stage entered loads it. Verified z11 and z31.
- Player struct differs per stage (tutorial pointer 0x0213F928 is 0 elsewhere): view centred on the camera centre for now.
- To do: player pointer, rings/lives/emeralds/character variables, Super, HUD detection, backdrop rows; Colors.

# Addendum 69 (Oct 20, 2026): Trilogy launcher
- wide/launcher.py (pygame): game list + poster (wide/posters/*.jpg), keyboard/mouse/gamepad; starts wideplay.py per game with its own
  state folder; returns to the menu when the game closes. SonicRushWide.exe now starts the launcher (the .bat files are gone).

# Addendum 70 (Oct 20, 2026): SRA player, rings, lives, backdrop
- Player struct pointer 0x0213F880 (all stages): +0x64/+0x68 X/Y (20.12), +0x69E rings (u16). Lives: global u32 0x021338E0 (poke bisection on HUD).
- F2 Unlimited Rings (88) and Unlimited Lives for SRA (stage play only; pointer is stale in menus: writes there broke the boot).
- Not character: 0x020054CC r4 / 0x020054D0 r2 (stage arg / menu field). One player_lz7.narc for both characters.
- Backdrop: SRA positions BG1 with per-scanline Y scroll (row = line + Y[line], held rows above the picture): rows computed from the
  captured scanline table of the nearest engine, extended with the edge pattern.
- Known: HUD ring digits are camera-relative sprites moved by the 0x02070EE4 hook (show mid-screen); needs caller-specific hooking.

# Addendum 71 (Oct 20, 2026): SRA lockstep + spawn range
- Bug: hooking 0x02070EE4 changed the stored camera copy 0x02139620, which game logic also reads (overlay code 0x02154088.. etc.):
  workers diverged (side workers had 0 rings, collisions/items differed). Now the sprite renderer's read is overridden instead:
  0x02071E78 r3 (X) / r2 (Y), conditioned on r7 (screen index) via new TraceOracle flag 0x2000 (cond = R7 + 1). All 6 workers verified
  identical (rings, X) at two frames.
- Spawn rectangle 0x020383E0 (left/top/right/bottom from the game camera): widened by 256 px sideways, 128 px vertically (SR_SRA_SPAWN).
  Pop-in events over the same run: ~1190 -> ~80.
- Known: backdrop band repeats near the top in some spots (scanline extension), HUD timer remnants.

# Addendum 72 (Oct 20, 2026): SRA HUD, music, backdrop, sweep
- HUD = OBJ priority 0 in SRA (TraceOracle::HudAnyPal): side/lower workers skip them, centre marks them.
- Music: the stage-index copy's source (menu field u16 0x0213947C) also selects the music; synced after the copy (silent 0.5-1.0 -> 0.00).
- Backdrop: per-scanline table of the screen Sonic is on only (both screens' tables gave doubled bands); cameras: top engine = upper record.
- Sweep (18 stages via level select, 2600 frames each): no crashes, music in all (silent <= 1%). Remaining: occasional second band (Coral Cave).

# Addendum 73 (Oct 20, 2026): SRA Super form + boost
- Tension gauge = player +0x618 (u16, max 1600; verified: held at 0 the HUD gauge empties). F2 Unlimited Boost for SRA.
- Super (worker, sraSuper): A then B within 45 frames, 50 rings (1 with the cheat), Super Forms cheat or Unlock Emeralds (emerald flags
  not mapped); tension held, rings drain 1/s, ends at 0 rings / lives drop / stage change; hdr[26] -> compositor gold recolour. Verified z11.
- To do: SRA invincibility, emerald flags, celebrate leap, shields, Blaze, boss/goal end.

# Addendum 74 (Oct 20, 2026): SRA objects across the wide view; sprite lag
- Objects ahead (right side) were absent: side-region sprite blocks/frame right 0.6. Same two causes as Rush: (1) spawn loop 0x02038458 builds
  its grid range from the camera +/- a per-list margin (ldrh at 0x0203846C, 3 lists) - the m67 hooks only widened the rectangle passed to
  the callbacks; (2) objects are drawn/kept only while the visibility test 0x02073550 (DS screens + margin r2) passes. Hooks: 0x02038470 r2
  +256 (SR_SRA_LIST), 0x02073550 r2 +240 (SR_SRA_VIS). Right 0.6 -> 36.8, left 60 -> 99 blocks/frame.
- Sprite/terrain alignment: --vlag 2 is best for SRA (frames >= 0.99 fidelity: 762 at 1, 808 at 2, 721 at 3); default per game.

# Addendum 75 (Oct 20, 2026): SRA tutorial camera
- The view centre used 0x0213F880, which is not the player in the tutorial: now the candidate (0x0213F880, 0x0213F928) whose position lies near the game camera, else the camera centre. Verified on the user state.

## Addendum 76 — SRA semi-transparent sprites and foreground decor (m72/m73)
- Coral Cave water = semi-transparent OBJ (BLDCNT 0x0F40, EVA 12/EVB 14). Capture bit 29 marks them; CPU `paint_layers` and GPU shader (flag bit 6, `blend` uniform) blend `(eva*src+evb*dst)/16`. Mode-1 sprites never count as HUD.
- SRA HUD rule narrowed to priority 0 **and palette 0–2** (HUD palettes). Foreground decor (Coral Cave mushroom coral, pal 5, prio 0) was hidden in side workers and popped in at the DS edges.

## Addendum 77 — SRA hub/sailing level select: research notes (UNFINISHED, all behind SR_SRA_JUMP=1)
Problem: F2 level select only takes effect when the game itself loads a stage (menu path, hook 0x020054D8). From hub/sea nothing happens.
- Stage loader: 0x02005520 reads u16 [0x0213399C+0x58] (=0x021339F4) and indexes table 0x0210DCC0. Hook at 0x0200552C (r0) overrides it on every path.
- Scene manager S = 0x021395C0: +4 table 0x02111718 (0x2E scenes × 0x2C), +0xC cur desc, +0x10 cur idx (s16), +0x12 prev, +0x14 next desc, +0x18 next idx, +0x1C state (1 = change requested). API: 0x0206F950(n) set next, 0x0206F978() request, 0x0205CC78(n) = both.
- Scenes: 44 title, 1/2/3 menus, 28 hub, 34 sea chart/island (ov7), 40 transition (picks target from the story-event system 0x0205C00C / mode G+0x148), 8 stage dispatcher (exits 9/10/11 stage engines, 12), 9-11 init 0x02002FA8 -> task 0x0200320C(3) -> states 0x02003CC8 (wait loader 0x020054EC/0x020057F4) -> CE8 (0x020054A8: sets stage fields) -> D2C (load) -> D50 (play); 13 = 0x020073E8 load, 14 = in stage.
- Real story path: 28 -> 40 -> 34 -> 40 -> 8 -> 9 -> 13 -> 14. Scene 40's choice is made by 0x0205BFC4 from a story event record (0x0205C00C) — not a simple variable.
- Game struct G = 0x02139454: +0x28 stage index (u16 0x0213947C, also music), +0x148 mode (0x0205B9F0 setter; 3 = story stage via 0x0205CC3C, 5 = used before scene 38).
- Results: request scene 8 from hub -> stuck in scene 9 (loader 0x02003CC8 never proceeds). Same with 9/12, and with G+0x148=3. Writing task node 0x0213F88C+8 = 0x02003CE8 -> loads garbage, hub not torn down.
  Reboot (same save, saves disabled) + jump to 8 from title within ≤20 frames of title scene 44 (later = stalls in 13): stage loads (Coral Cave title card shows) but then freezes with no player; garbage backdrop. Also breaks the old sra2 menu path (terrain missing) when the jump is on.
- Next ideas: set G+0x148 mode (3/5/1) before the title jump; or drive Time Attack (scenes 15/16/29 -> 8) where stage/mode setup is self-contained; or call 0x0205CC3C with a fake stage record from the hub.
- Debug added: SR_SRATASK (scene log), SR_RAMDUMP/SR_RAMDUMP_AT, SR_REGLOG_OUT, script touch "T x,y", SR_SRA_JS / SR_SRA_MODE / SR_SRA_NORESET / SR_T44.

## Addendum 78 — SRA level select from anywhere + Blaze (m74)
- Post-game save: the hub's Menu (Tails) = scene 29 has Stage Select -> character (Sonic/Blaze) -> zone pages -> act. The worker now drives it with the stylus on an F2 level request:
  in a stage: Start, Down, A (Back to hub); in the hub: tap Menu (228,10); in scene 29: Stage Select (128,63), character (70|160,162), Act button (130,63), then (130,101) for single-act Hidden Island pages.
  The actual stage is forced by the 0x020054D8 hook and G+0x28 (0x0213947C), so any page works; bosses and Hidden Islands load too. Takes ~15 s.
- Character: G+4 (0x02139458) 0 Sonic / 1 Blaze, set by the Stage Select. F2 "Character" row selects it (jump bit 27 -> req bit 11).
- Without a post-game save (no Stage Select), the old behaviour stays: the next stage the game enters is replaced.
- Scene requests from outside (S+0x1C = 1) are only honoured by scenes that poll for them (hub yes; scene 29 no; direct 28->8 stalls the loader) — hence driving the UI.
- Sweep (15 acts, run+jump 3000 frames): no collision divergence between workers (only single 1/4-px frames); pop-in events are real animations (explosions, steam).
- Blend: semi-transparent OBJ blending (Addendum 76) also applies to Sonic Rush (BLDCNT 0x0F40, Blaze's fire boost) and matches the real DS; z61 reference rebased.

## Addendum 79 — SRA player pointer, Burning Blaze (m75)
- The player struct (update task 0x02009AF8, work at node+0x10, struct +0xC = 0x0200AD64) sits in a varying scheduler slot (0x0213F870 via the menu path, 0x0213F8A8 via the hub Stage Select). Fixed address 0x0213F880 missed it, so cheats/Super did nothing and the view followed the camera centre instead of the player in hub-launched stages. Now found by scanning the nodes 0x0213F7E4 + k*0x1C.
- hdr[28] = G+4 (Blaze) -> Super uses the Burning Blaze recolour.
- Sweep from the 100% save (15 acts, ~3900 frames each): no worker desync, no crashes, no unwanted stage exits.
- Invincibility for Super: no ring-loss hit occurred in run/jump sweeps (deaths are pits), so the hit/invulnerability fields are still unknown.
- Debug: SR_PDUMP=file (player struct per frame, per worker pid).

## Addendum 80 — SRA backdrops, underwater tint, Super invincibility (m76)
- BBG (SRA/Colors layout): width u16 at 0x16, height at 0x18 (was swapped). Stage backdrops are 256x512, not 512x256: the lower half (Coral Cave underwater, etc.) was never shown. The DS BG1 is 512x512 with the picture repeated sideways.
- Backdrop rows wrap at the picture height (DS BG wrap) instead of clamping to the edge row.
- Underwater tint: the live standard BG palette = the backdrop file's palette; the game subtracts (R10, G1) underwater as in Rush. A.bgpal now from bg/zXY.bbg -> palette_tint works. Coral Cave Act 1 fidelity 0.76 -> 0.90.
- Super: invulnerability timer player+0x6A2 (u16, 180 after a hit, blink when t%4 in {0,3}); held at 5 while Super: no hits, Sonic stays visible, jump kills still work.
- Debug: SR_BG1DUMP (BG1 maps), SR_TINTLOG, SR_PALDUMP, SR_RYLOG extended.

## Addendum 81 — SRA backdrop parallax + zoom (m77)
- Per the user: the backdrop no longer follows the DS per-scanline rows (which wrapped vertically). Picture top = stage top, picture bottom = stage bottom (vertical parallax over px_h), zoom 1.75 (as Rush's 256-wide pictures, x and y), tiles only sideways. SR_SRA_BDZOOM=z, SR_SRA_BDLINES=1 = old per-line mode.
- palette_tint: the live palette must fit "ROM minus tint" for >= 80% of entries (Sky Babylon Act 2 got a false yellow tint from Act 1's backdrop palette).
- Super contact damage / boost glow: +0x674 bits 3|11 (set while boosting) block hits but do not destroy enemies; the invincibility-item state is still unknown (needs a save next to an invincibility item).

## Addendum 82 — SRA Super = invincibility state (m78)
- Invincibility timer: player+0x6A4 (u16), set to 999 by the monitor and counted down. Held at 999 while Super (as Rush, Addendum 38): enemies are destroyed on contact. The monitor's music is started by the pickup, not by the timer, so no invincibility music plays. Cleared to 0 when the form ends.

## Addendum 83 — SRA bosses in widescreen, cheats in bosses, Chaos Emeralds, Super exits, full tension (m79)
- Boss arenas (tag zNboss, DISPCNT BG0 3D, mode 3): full-frame passes as Rush's bosses: ClipXPx = D (3D window shifted before clipping), sprite camera X + D (hook 0x02071E78 add, r7 cond), compose_boss at 342x192 doubled.
  The arenas draw 3D on both screens in alternate frames (display capture): frames with POWCNT bit 15 set show the floor in engine A; the arena frame is kept and repeated (SR_BOSSPH).
  Sky = bg/zNboss.bbg panorama (1024 wide) behind the 3D, its x/y found by matching the DS screen's sky rows (the game streams the BG map).
  HUD stays where the DS draws it; side workers hide all priority-0 sprites (HudPalMax = 15 in bosses, 2 in stages).
- Boss player task: update 0x02009C24 (stages 0x02009AF8), same struct; identified by +0x10 = 0x5544, +0x14 = 0x804. DISPCNT mode test dropped from pOK -> rings/lives/boost/Super/Burning Blaze work in bosses.
- Chaos Emeralds: save-mirror byte 0x02134CE3 bits 1-7 (Items > Emeralds). Unlock Emeralds sets them. Sol Emeralds not found (not 0x0213445C/D, 0x02134CDC-E0, 0x02135158).
- Tension max is 4800 (top-up monitor; full red gauge): Unlimited Boost and Super hold 4800 (was 1600).
- Super ends when the level timer u32 0x021338C8 stops for 20 frames while the player moves (goal ring / chest / boss defeat), as Rush (Addendum 43). Not yet seen in play.

## Addendum 84 — SRA backdrop anchored to the DS (m80)
- m79's pure stage-height parallax picked other picture bands than the DS (Plant Kingdom: beach instead of jungle). Now: zoom 1.75, anchored so the picture row the DS shows at line 96 of the screen Sonic is on sits at that line's view row; clamped to the picture (no vertical wrap). SR_SRA_BDPARALLAX=1 = m79 mode, SR_SRA_BDLINES=1 = per-line mode.
- Checked Plant Kingdom and Coral Cave against the DS: same bands (sky/jungle, cave/underwater). Rush eq identical.

## Addendum 85 — m81
- SRA stage z33 (stage index 26) was classified as a boss arena by Rush's "tag z?3 = boss" rule: black screen, doubled HUD. That rule is now Rush-only; z33 plays in widescreen.
- Still open: Sky Babylon Act 2 backdrop band slightly off.

## Addendum 86 — m82: build from the m81 sources, Windows build with llvm-mingw, SRA backdrop band tables
- The m81 sources (`SonicRushWide_src_m81.zip`) build unchanged on Linux; Rush eq z11/z13 pixel-identical to `base/`.
- Windows: Debian mingw packages are not reachable from the build machine; `windows/build_windows_llvm.sh` builds the core, worker and launcher
  with llvm-mingw (clang 19, UCRT). Package = previous package's python folder + new exes + wide/*.py.
- SRA backdrop, horizontal: the 1.75x picture was anchored at the DS screen's left edge (view column ox); now at its centre column 128
  (as the vertical anchor uses line 96). Shift 128*(1-1/1.75) = 55 px. `SR_SRA_BDXLEFT=1` = old anchor.
- SRA backdrop, repeated bands: some stages build the backdrop with per-line BG1 Y scroll that shows one band of the picture again and again:
  Sky Babylon Act 2's tower is a 32-row band of round windows repeated every 32 lines (the picture itself has no such tower); Plant Kingdom's
  shoreline repeats a 16-row sand band at the bottom of the screen. When the screen's row table (line + BG1VOFS[line]) contains a band of >= 16
  rising rows shown again right below itself, view rows are mapped through the table (zoom 1.75 around DS line 96); past the screen edges the
  band continues only on the side where the repeats reach the edge, else rows run on. `SR_SRA_BDTABLE=0` = off.
  (A first version applied the band everywhere and turned Plant Kingdom's sky into sand; caught by comparing with the m81 compositor.)
- Debug: `SR_VRAMDUMP=file` + `SR_RAMDUMP_AT=f` (engine A BG VRAM + DISPCNT + BGxCNT + palette), `SR_BDALOG=1` (anchor + band table), `SR_D3LOG=1`.

## Addendum 87 — m82: HUD holes in world sprites
- The centre worker draws the HUD where the DS does (middle of the view's top half); the compositor removes those pixels and draws the HUD
  top-left. Anything passing behind the HUD's DS position (grass fringes, vines, rings, enemies) lost a HUD-shaped piece: an "invisible HUD"
  on top of sprites (z11: up to 940 px per frame). The holes are now filled from the lower workers' engine B (top half, HUD hidden), never with a
  HUD-marked pixel. Rush eq identical (no sprite behind the HUD in those scenes). `SR_NO_HUDFILL=1` = old; `SR_HUDFILLLOG=1` = counts.
- Tool: `hudoam.py` (screen-fixed OAM entries across workers, palette-independent HUD ground truth) with `SR_OAMFULL`.

## Addendum 88 — m82: Super Sonic / Burning Blaze model stripes and colour bleed (SRA, also Rush)
- **Stripes (cause found):** while Super, `compose_view` removed every 3D pixel with alpha 1..30 within 128x128 of the player (Addendum 65:
  the shield bubble is translucent 3D). The player's own model also has translucent pixels: measured in SRA Plant Kingdom, on average 68 of
  ~420 model pixels per frame (max 117) were deleted -> broken pixel stripes through the body. Now only translucent pixels OUTSIDE the
  player's opaque silhouette (filled, dilated 2 px) are removed. `SR_SUPER_OLDDROP=1` = old rule; `SR_SUPERDROPLOG=1` logs opaque /
  translucent / inside-silhouette counts per frame.
- **Colour bleed:** the gold / Burning Blaze recolour ran over the whole 3D layer and every sprite in a 224x160 box: rings' highlights and
  nearby robots turned gold/cyan. Now: 3D = only the connected 3D blob(s) at the player's position; sprites = only those within 14 px of that
  blob (boost aura). If no blob is found (DS screen-swap frame), the m81 rule is used for that frame. `SR_SUPER_OLDRECOLOR=1` = m81.
- **Purple speckles:** dark stage lighting (SRA forests) tints the model purple/navy; the strict "blue" test skipped those pixels. On the
  player's own pixels the test accepts dim/purple blues (b > g+5, b+30 > r, r < 200); shoes, skin and eyes still fail it.
- **Backdrop flash at screen swaps:** the camera pair swaps a frame before the scroll tables; the anchor read the other band for 1-2 frames
  (Plant Kingdom: beach flashed into the forest). A picture-row jump > 48 rows must persist 3 frames (`SR_SRA_BDNOHOLD=1` = off).
- Method (see METHODS.md 4b): look at 32 consecutive frames around the player (`--every 1`), not sparse samples; the real DS shows the
  player blue, so DS-vs-ours colour checks cannot judge Super frames.

## Addendum 89 — m82: sprite integrity audit (SRA), object ranges
- Tools: `SR_SEAMLOG` (sprite pixels present in one pass but not its neighbour inside their overlap), `SR_OBJMASKLOG` + `.frames`
  + `tools/popin.py` (appear/vanish by band), `audsum.py` (one line per stage), `SR_SYNCLOG` (worker desync).
- Seams: clean outside stage-intro banners (screen-fixed, intentionally one centred copy). No worker desync with the m81 ranges.
- Vanishing behind the player: objects despawn ~260 px behind the DS camera while still inside the wide view (Plant Kingdom start
  building: 231 vanish events). Widening the visibility margin (0x02073550 r2) and list margin (0x02038470 r2) to 400 cut that to 32 and
  stays within 50 of 128 OAM entries, BUT desynced the workers on stage index 11 (tag z41; one-frame player-position
  differences at the same frames every run: 1079 / 2948). 320 and each margin alone at 400 also desynced. The test itself reads the shared
  camera record 0x021395F0 (+0x30..0x3C), so the divergence comes from code that runs only for objects that pass it (their draw path, which
  uses each worker's hooked camera, 0x02071E78). Kept at 256 / 240 for m82. Research item: find the draw-path state that differs per
  worker (anim / cull flags written from hooked screen coordinates) and keep it worker-independent; then widen again.
- Large left-band "vanish" counts in Machine Labyrinth etc. are animated effects (steam vents cycling every 12 frames), not despawns.

## Addendum 90 (m83): Sonic Colors DS, first widescreen pass
- Worker: `isColors` (game code BXS). Stage index u16 0x02120124 (copied from the selected stage u16 0x02120750 by 0x02018140 at stage load);
  load-list table 0x020F53BC (8 bytes per stage: list, count; 16-byte entries, name pointer first). Tag = the list's `/narc/<name>_map.narc`.
  Stage order: z11 z12 z1boss z21 z22 z2boss z31 z32 z3boss z41 z42 z4boss z51 z52 z5boss z61 z62 z6boss z71 z7boss exboss (0-20), tutorials 21-27,
  missions 28-45, rival/extra 46-63. Act 2 uses the act-1 backdrop (z12 -> z11.bbg) except z32.
- **The DS squeezes the world 0.75x horizontally**: BG2/BG3 are affine with pa = 340/256; a DS screen shows 340 world px. Sprite positions are
  scaled the same way; 3D too. The compositor keeps views in world px and the canvas in screen px (`XK = 340/256`): terrain column c = world
  vx + floor(c*340/256); each pass's camera = vx + round((ox+D)*XK); Shift3DX = (view - camera) * 256/340. The backdrop (BG1, text) is 1:1.
- Cameras: block 0x02163EC4 (+0 zoom 0x1000, +0x2C/+0x30 engine A X/Y, +0x34/+0x38 engine B; 20.12). Records 0x021203BC (bottom) / 0x02120444 (top).
- Sprites: projector 0x02142724 loops over the two engines (r8); camera X in r2 at 0x02142740, Y in r0 at 0x02142744: SET there per engine
  (new hook flag 0x4000 = condition R8 + 1 == cond). Writes object screen X/Y to struct +0x68/+0x6A (engine A) and +0x6C/+0x6E (engine B), read
  by the dual-screen OAM builder 0x0205C6EC and (via +8/+10) the single-screen builder 0x0205B2B8.
- Player object: pointer 0x02120850 (X/Y at +0x44/+0x48, 20.12; same layout as the visibility wrapper 0x02143F00). 0x0212A340 is the 3D model
  transform (render-side, can differ between workers: do not use for the sync check).
- HUD: engine A, OBJ priority 0, palettes 0-3 (`HudPalMax` 3). Placed in the view: rings top-left, time top-right, lives + gauge bottom-left.
- Lags: sprites 1 frame (`vlag` 1), 3D `d3lag` -1. Backdrop: DS rows exact (line-96 anchor at 1x, no top clamp).
- Level select: reboot with a blank save, replay the menu path (Start/A to 1850, Right 1960, A 1976 and 2100) holding 0x02120750 = stage.
- Visibility test 0x02143F40(x, y, margin r2, ...) checks both DS screen rects (340 x 192). Not widened yet (next step, with SR_SYNCLOG).
- Tools: `tools/colone.sh STAGE OUT [FRAMES]` (audit run), `SR_AFFLOG` (affine BG registers), `SR_HOLD16R=addr:val:f0:f1`.
- First audit (2400 frames, run right): z11 / z21 / z31 no desync; pop-in in the side bands still present (widening pending).

## Addendum 91 (m83): Super form performance
- The Addendum 88 Super step ran `nd.label` + `binary_closing` on the whole 683x384 3D layer and a 14-iteration dilation every Super frame:
  ~12 ms per frame (user: 60 -> 45-50 fps in Rush and SRA). Now all of it works in windows around the player (label 192x192, translucent drop
  128x128, aura test with one taxicab distance transform = the same 14-step dilation). Same pixels recoloured (checked on a captured frame and on
  the user's Leaf Storm state, old vs new images identical); ~3 ms.
- Rush regression z11 / z13 pixel-identical (a rounding change in `plan_view` for Colors briefly broke z11 ties; Rush/SRA keep the old rounding).

## Addendum 92 (m84): Colors terrain back on the GPU
- m83 drew Colors terrain on the CPU (the squeeze was only in the CPU path): ~8 ms per frame more than Rush/SRA, ~50 fps on the user's machine.
  The GPU terrain shader now takes `xk` (world px per 256 screen px: 256 Rush/SRA, 340 Colors) and samples world x = vx + (x * xk >> 8),
  the same columns as the CPU path. Rush/SRA pass 256 (unchanged; z11 regression identical). `SR_GPU_CHECK=1` compares GPU and CPU frames.
- Not testable here (no OpenGL in the build container): to confirm on the user's machine.

## Addendum 93 (m85): gamepad menus
- User: in Rush Adventure the F1/F2 menus do not react to the XInput pad (Rush does). The pad code is the same for every game (inputs.Pads,
  edges in the main loop); no game-specific path found. Added `logs/pads.log` (pad connections, buttons held / newly pressed, menu edges) to see
  what the pad sends in SRA. The F1 graphics menu now also works from the pad: Back + LB opens/closes it, d-pad moves, A/B/left/right change,
  Guide or Back+Start closes. F2 stays Guide or Back+Start.
- Launcher: Colors listed as "Widescreen - early".

## Addendum 94 (m86): Super ring requirement, Super cost
- User: Super could be started with 3 rings (after it had run out once). Cause: with the Super Forms cheat on, Rush and SRA only asked for 1 ring
  (`rings >= (cheat ? 1 : 50)`). Now 50 rings are always needed; the cheat only replaces the 7 emeralds. Checked on the user's state: 3 rings + cheat
  -> no Super; 88 rings -> Super.
- Super step (Addendum 91) further cut: fill-holes, labelling and the aura distance transform run on the bounding box of the pixels involved, not the
  whole window. Leaf Storm state (user): Super block 3.2 -> 1.6 ms per frame; 30 Super frames identical to m85.
- `SR_SECT=1` now also reports `lower3d` and `super` sections.

## Addendum 95 (m87): Colors object range
- Spawner 0x02028CF0: for 3 layout lists (zXY_eve sub-files 0-2, LZ10; same 256 px grid format as Rush) it walks the grid cells inside the top
  camera record's rectangle X - m .. X + 340 + m, Y - m .. Y + 464 + m (m = per-list u16, loaded into r2 at 0x02028D04).
- Kept / drawn only while the visibility test 0x02143F40 passes (x, y, r2 = object box offset/margin; both DS screen rects).
- Widening only the spawn rectangle made objects spawn and vanish again at once; widening only the visibility test did nothing. Both together
  (r2 += 320 at 0x02028D08 and at 0x02143F40, same in every worker): the Sweet Mountain capsule that popped in 90 px from the right edge (and a
  second one never seen before) is there from the start. No desync in Tropical Resort 1, Sweet Mountain 1, Starlight Carnival 1 (2400 frames).
  `SR_COL_SPAWN` / `SR_COL_VIS` override (0 = off).
- The pop-in counter also counts native blinking (the capsule light sprite is drawn every other frame) and the act title card: look at frames.

## Addendum 96 (m87): Colors cheats, Super, bosses
- Player object P = [0x02120850]: +0x44/+0x48 position, +0x6F6 rings (s16; +0x6F8 total; ring add routine 0x020197EC adds a life per 100),
  +0x6FA hurt timer (damage skipped while non-zero; blink while bit 1 set), +0x6FC a second timer checked with it (likely invincibility).
- Game struct 0x02120890: +0x0C level timer (u32 frames), +0x56 lives (u8, HUD digits at 0x0214D0CC). Selected stage u16 0x02120750, index 0x02120124.
- Cheats: Unlimited Rings (88), Unlimited Lives (no decrease). Unlimited Boost not mapped yet (gauge field not found: the run script never fills it).
- Super (Sonic, as Rush/SRA): A then B within 45 frames, 50 rings, Super Forms or Unlock Emeralds cheat. Hurt timer held at 5 (no damage, no blink),
  1 ring per second, ends at 0 rings / lives drop / stage change / goal (timer stops while moving). Gold colours from the compositor (hdr[26]).
  Tested: activates at 101 rings, drains 1/s.
- Boss arenas (zNboss): 3D on both screens by alternate-frame display capture (engine A DISPCNT display mode 2 = VRAM). The Rush Adventure boss
  path showed only the top screen; for now Colors bosses show the two DS screens (tall layout). Cheats apply there too.

## Addendum 97 (m88): act-end freeze with Super / Burning Blaze
- User state (Machine Labyrinth Act 1, Burning Blaze): the act froze at the goal (timer stopped at 1'14"00, Blaze hidden, confetti, the game
  loop running but no task progressing). Saved values: hurt 5, invincibility 999, tension 4800 = our Super holds were still active. The end test
  needed the player to move while the timer was stopped; at this goal Blaze is hidden and still, so Super never ended and the holds continued.
  The saved state stays frozen even with the holds cleared (the clear sequence had already gone wrong).
- Now (Rush, SRA, Colors): Super also ends when the level timer has been still for 30 frames without a Start pause (pause latch: Start toggles,
  any running-timer frame clears it). Not reproduced from a fresh run (needs a goal reached as Super); the user's earlier state would show it.

## Addendum 98: Colors desync investigation (Asteroid Coaster 2, open)
- Sweep (1500 frames, run right, 13 stages): no desync except Aquarium Park 1 (1 frame) and Asteroid Coaster 2 (44 frames from ~frame 355).
- Asteroid Coaster 2: caused by the sprite camera X hook (SR_COL_NOX=1 -> 0 desync; Y-only, 3D shift, box test, object range: no change).
  Per-worker RAM before the split differs only in render data (OAM shadow, sprite slot counters 0x02163EB8, OAM lists, DTCM stack), and the
  player position writes are identical up to the dump. Not solved; the player's own sprite skip (hook flag 0x8000, HookSkipR4) and box test on the
  game camera (SR_COL_BOXNOSHIFT) were tried and left off. Debug: SR_RAMDUMP_PERW (per-worker dumps), SR_RAMDUMP_DTCM, SR_COL_NOX/NOY/NOSPR/NO3D.
- The Asteroid Coaster 1 "worker died" in the sweep was memory (3 runs x 7 workers); alone it runs clean.

## Addendum 99 (m88): Rush Adventure bosses follow the fight to the other screen
- Arenas draw 3D for both screens in alternate frames (POWCNT bit 15 toggles). The compositor showed a fixed phase (SR_BOSSPH). Per-frame log of
  every boss: the phase whose engine A carries the HUD is the action screen; Coral Cave's boss moves the fight (and HUD) to the bottom screen
  about 40 s in (phase flips), which left the view on the empty top screen. compose_boss now shows the phase with the HUD (> 200 HUD-marked
  pixels on engine A), keeping the last phase on frames without HUD. Checked: Coral Cave follows to the lower arena; Machine Labyrinth unchanged.
  SR_BOSSPH=1/0 restores the old fixed rule.

## Addendum 100 (m89): Coral Cave water
- The underwater look is a mid-frame palette switch at the water surface: both the standard BG palette (backdrop) and the BG2/BG3 extended
  palette (terrain; DISPCNT bit 30) change at the surface line. The compositor drew terrain with the ROM palette everywhere, so terrain under the
  water (the purple columns) kept its dry colours. Not 3D, not blending (BLDCNT 0xF40: only semi-transparent sprites blend).
- Worker (SR_CAPLINE): also sends the BG2 extended palette 0 of both engines at the end of frame (workerlib 'extpal').
- Compositor (SRA): an engine whose end-of-frame extended palette is not the stage's own (< 50 % equal) is underwater below its palette-switch line
  (first change of the per-line palette hash, CapLine field 12; whole screen if none). Terrain rows below that world row are recoloured through the
  live extended palette (StageAssets keeps palette indices: cell_idx, layer_idx). Those frames use the CPU terrain path. SR_NO_WATERLINE=1 = off.
- Coral Cave 1 fidelity 0.70 -> 0.73, Act 2 0.80 -> 0.81; the underwater columns match the DS. Rush z11/z13 identical.
- Water-surface strips are placed at their world row (engine camera + DS row) in SRA. A stray surface line inside the water remains in one
  Coral Cave 1 sample (open).
- Tried and left off: tinting by the standard palette (SR_WATER_RECOLOUR, wrong palette), re-tinting sprites by world row (needs a water line from it).

## Addendum 101 (m90): pausing no longer ends Super
- Cause: the pause latch (Addendum 97) toggled on every Start press, menus included. After an odd number of menu presses it was inverted, so the
  in-game pause read as "not paused" and the act-end rule (timer still 30 frames, not paused) ended Super 30 frames into the pause (log: Colors
  Super on f352, Start f500, Super off f532).
- Now: Start pressed while the level timer runs sets "paused"; it clears once the timer has run 10 frames again (or the timer resets to 0).
  Start presses while the timer is stopped (menus, results screens) do nothing, so the act-end rule still ends Super at the goal.
- Checked: Rush (user state, Leaf Storm), Rush Adventure (Plant Kingdom 1), Colors (Tropical Resort 1): Super on, pause 200 frames, Super still on after.
- Debug: SR_SUPLOG=1 logs Super / pause transitions to the worker log.

## Addendum 102 (m91): Colors desync = lag frames (ARM9 at 2x)
- Asteroid Coaster 2 (Addendum 98) diverged at frame 355 (player X/Y differ by 1-4 px between workers). A full per-frame ARM9 read log
  (SR_RALL=frame, SR_RALL_N, SR_RALL_DIR; every data read as pc/addr/value) showed the workers' reads already differ at the first reads of
  frames 352-355: stack locals of the game's update, which was mid-function at the frame boundary. The game update does not finish inside one
  DS frame here. Each worker draws a different set of sprites (its own view), so the sprite projector/builders cost each worker a different
  number of ARM9 cycles, and the game drops a frame (lags) in some workers and not others -> logic out of step.
- Fix: the ARM9 can run at 2x clock (ARM9ClockShift 2, the DSi speed), so no worker lags. Always-on 2x: all 13 Colors stages desync 0
  (Aquarium Park 1's single frame gone too), but the worker cost doubled in heavy stages (the game no longer lags, so it does a full update every
  frame). So it is adaptive: each worker reports its ARM9 idle time per frame (halted cycles, hdr[29] per mille, bit 16 = 2x); when any worker's
  idle (at the 1x clock) drops under 15 % in a stage, the player sets cheats bit 6 for every worker on the same frame and 2x stays on until the
  stage is left (switching back down mid-stage left the workers' cycle remainders different: 1-frame desyncs). The worker rescales
  ARM9Timestamp / ARM9Target on a switch. SR_X2=auto (default, Colors) / on / off; SR_X2_ON threshold; SR_X2LOG=1 logs idle every 30 frames.
- Tried and dropped: charging no ARM9 cycles inside the sprite projector / builders (SR_FREEFN list, stack-depth window): more desync and slower.
- Debug added: SR_RALL / SR_RALL_N / SR_RALL_DIR (every ARM9 data read of chosen frames), SR_PCPROF (ARM9 PC sampler), SR_COL_POKE
  (hold player / absolute u16s), SR_PDUMP for Colors (player object + game struct per frame), SR_SUPLOG.
- Asteroid Coaster 2: 1449 frames, desync 0 (was 44).

## Addendum 103 (m91): Super Sonic colours from the games' own final-battle models (Rush Adventure, Colors)
- Rush Adventure: narc/pldm_66_00_lz7.narc (final battle) holds both tex_son_* and tex_sons_* (Super Sonic) textures; Colors:
  narc/player_ex_lz7.narc (Super Sonic) next to narc/player_lz7.narc. The Super palettes are re-ordered, so colours were paired texel by
  texel (same UV layout): fur blue (0,24,180) -> gold (246,205,0) (all body/face/stomach fur), highlight blues -> light gold (255,238,172),
  green eyes -> red. Both games use the identical Super model colours.
- super_recolor_tex: a lit fur pixel is split into a white share a = R/255 and a fur-blue share c = (B-R)/180 (both carry the lighting) and
  rebuilt as a * light gold + c * gold; on the player's own pixels green eye pixels become red (R = 1.2 G). Rush 1 keeps its ramp (e_son).
  SR_SUPER_OLDRAMP=1 = the old ramp in Rush Adventure / Colors.
- Colors cheat menu: no "Level Select character" entry (Sonic only).

## Addendum 104 (m92): Colors boost gauge, level select with a real save
- Boost gauge = player object +0x654 (u16, max 4800; boosting with Y drains 8 per frame). Found with the user's 100% save (the gauge only
  appears once the white wisps are unlocked). Unlimited Boost cheat holds it at 4800; Super holds it full too (as Rush / Rush Adventure).
- Level select: when the cartridge holds a real Colors save ("sonic_2010" header) it is kept (unlocks, emeralds, wisps) and the saved-game menu
  path is replayed (title -> Play Game -> world map -> act card: Start / A every 60 frames from frame 1200, selected stage u16 0x02120750 held from
  1600). A blank or missing save uses the new-game path as before. SR_COL_BLANKLS=1 forces the blank path. Saving stays off after a level select.

## Addendum 105 (m93): Rush 1 Super sweep (visual + sync)
- Sweep: every Rush act and boss (level select 0-23), Super on (cheats super,rings), run + jump, 2100 frames, close-ups around Sonic every
  30 frames (runs/rsg/rsweep.sh).
- Flashing: Super Sonic cycled white / brown / mauve / rainbow-green. The real DS does it too: the held invincibility timer (+0x3B4) makes
  the player code (0x02344744) set the model emission to white on odd frames (call 0x0206C7F0 at 0x023447BC), and the held infinite-boost
  timer (+0x3B6) pulses it (0x02344704 / 0x02344740). The gold recolour skips non-blue pixels, so those frames showed the tint. While Super the
  three calls get colour 0 (register hooks r1-r3, only when the expected instructions are at those addresses). SR_SUPER_FLASH=1 = old.
- Desyncs with Super in z12 z42 z51 z52 z72 (1-20 frames; none without Super, none with Unlimited Boost alone; not lag: idle 40-60 %). Cause:
  the activation leap (Addendum 46 forces the spring-launch trick state, handler 0x023548A4) - without it z42 = 0. The forced state lacks
  what a real spring sets up, and per-worker data leaks into the player. Now off by default; SR_SUPER_LEAP=1 restores it.
- The adaptive 2x ARM9 clock (Addendum 102) now runs in all three games (it only switches on when a worker's idle time drops under 15 %).
- Debug: SR_RUSH_NOINV / SR_RUSH_NOIB (skip the invincibility / infinite-boost holds).

## Addendum 106 (m94): Colors Super from the real Chaos Emeralds
- Emerald bits = u8 0x02120900 (game struct 0x02120890 + 0x70): 0x7F with the user's 100% save, 0 in a new game (RAM compared at the same
  stage frame). Super (A then B, 50 rings) is now allowed with all 7, without the Super Forms cheat; Unlock Emeralds sets the bits (as Rush 1).
  Checked: 100% save + rings cheat -> Super at f352; blank save + rings cheat -> no Super.

## Addendum 107 (m94): Rush Adventure Super sweep
- All 23 acts + bosses (level select, 100% save, Super, run/jump, 2000 frames): desync 0 everywhere (runs/ssg/ssweep.sh).
- Same flash as Rush 1: the held invincibility timer makes the player routine (main ARM9 code 0x020140B0, emission call 0x02014130 with
  31,31,31 on odd frames) flash the model white, and the boost state pulses it (0x02014068 / 0x020140A0). While Super / Burning Blaze the
  three calls get colour 0 (hooks only when the expected instructions are there). Coral Cave re-run: Super stays gold, desync 0.
- Colors Super sweep (user's 100% save, Super from the real emeralds, rings cheat only, 13 stages): desync 0 everywhere, Super stays gold
  (Colors holds only the hurt timer: no flash). Real-save level select: Terminal Velocity (index 18) first plays a cutscene; the route now
  presses Start every 60 frames until the stage display (mode 5) is up (at most 3600 frames).

## Addendum 108 (m95): Colors boss arenas in 16:9 (beta, F2 "Widescreen bosses (beta)", off by default)
- Arenas show 3D on both screens by display capture (engine A VRAM display + capture of the 3D only; engine B a bitmap of the previous
  capture), so both screens are 3D frames. Worker (cheats bit 7 or SR_COL_BOSSWIDE): 3D window shifted by D (ClipXPx), and a new 2D view shift
  (GPU2D_Soft Shift2DX: text BG scroll + D, affine reference + D * pa, OBJ x - D; sprites past x 255 skipped) so every layer moves with the
  worker; the RGB screens are sent by every worker in arenas (hdr[30] bit 0; workerlib reads them when set); side workers hide the HUD.
- Player: each worker's screens (physical order from POWCNT bit 15) side by side at ox + D, centre on top, both screens stacked (683 x 384).
  Real 3D geometry (arena, city, desert, forest) extends correctly. Backdrops that are screen-wide quads (star fields, skies) end at the DS
  screen: side pixels of the clear / fog colour (up to 3 dominant colours, grey >= 5 % or any colour >= 20 %, +-12; white fog greys > 200)
  are filled by mirroring the centre screen's outer 64-px band, taken from a median of the last 15 centre screens (every 4th frame; boss and
  enemies move out of it; HUD areas masked and in-filled).
- Good: zone 1, 2, 3 and 5 arenas mostly. Known issues: objects that stay in the
  backdrop band are mirrored (ships in zone 6, the final boss heads); the zone 7 tube arena mirrors into a kaleidoscope and its HUD can
  show on the top half when the screens swap; boss parts outside the DS view are culled by the game.

## Addendum 109 (m96): Rush 1 runs the ARM9 at 2x all the time
- Huge Crisis 1/2 (z51/z52) desynced 13-16 frames with or without Super; Leaf Storm 1/2 and Dead Line 2 had 1-3. The ARM9 idle time stayed
  ~50 %, so the adaptive switch (Addendum 102) never fired, but a forced 2x clock gave desync 0: the game makes timing-dependent decisions
  inside the frame (the per-worker sprite work moves them), not only on dropped frames.
- Rush 1 now has the 2x clock always on (SR_X2 default 'on' for Rush 1, 'auto' for Rush Adventure / Colors; SR_X2=off/on/auto overrides).
  It is cheaper here, not dearer: Huge Crisis 1, 900 frames: worker wait 57 -> 35 ms/f, CPU 2m53 -> 2m45.
- Checked: full Rush 1 Super sweep (all 24 acts and bosses): desync 0 everywhere (z11 z12 z51 z52 z72 were 1/1/15/16/3); user Leaf Storm state (load, Super, pause): desync 0.

## Addendum 110 (m97): Colors widescreen bosses, round 2 (still beta)
- Screen-wide backdrop quads (every vertex at x/w within +-1.06 and spanning -0.94..+0.94) keep their unshifted position in the side workers
  (GPU3D BackdropUnshift, set in Colors arenas): each worker draws the game's own sky / star field across its window instead of the clear plane.
- Bitmap BGs are not shifted by Shift2DX (the final boss shows earlier display captures, already shifted, through an engine B bitmap BG).
- Side workers hide every priority-0 sprite in arenas (HudPalMax 15, as SRA).
- Empty side pixels: black (space) on rows where the centre row is mostly dark -> the centre row's dark-sky colour + a fixed sparse star
  pattern (no mirrored copies); other clear / fog colours -> mirrored from the latest centre frame (sharp scrolling skies), with the HUD
  bands (either screen) and HUD-flagged pixels taken from the 15-frame median; rows masked end to end take the nearest clean row.
- Result: zones 1, 2 and 3 and the final boss look right; zone 4/5 can mirror boss rockets / Eggman near the screen edge; zone 6/7 show
  repeated texture and a mirrored ship. Final boss: a second Super Sonic copy on the right and thin black bands on the bottom-screen sides.

## Addendum 111 (m98): Rush 1 act-start transition, Colors Super stripe, Rush red eyes, SRA strip camera
- Rush 1 act intro: the white flash and fade are MASTER_BRIGHT per engine (per-line field 11; hdr[24]/[25] stay 0), so the wide view
  showed the level un-faded while the DS screens were white. The compositor now reads both engines' line-96 MASTER_BRIGHT and applies
  the strongest fade to the whole 16:9 canvas (SR_NO_MBFADE=1: off). Fully white / black frames are emitted as a solid frame without
  compositing; a uniform DS frame before the camera history fills stays in the wide layout (no one-frame tall DS layout); the window
  margins follow a white fade (side-by-side menu frames included).
- 2x clock for Rush 1 is now 'stage' (SR_X2 default): 2x inside stages, bosses and special stages, 1x through menus and level loads
  (switch to 1x only after 30 frames outside a stage; all workers switch on the same frame). The level load before an act was the
  slowest stretch (2x emulation of the decompression): worst frame 232 -> 155 ms here, intro total ~8 % shorter.
- Colors Super Sonic "pixelated stripe": the shaded white gloves / socks (bluish greys like 125,125,158) matched the wide blue rule and
  went khaki, and the dark navy edge outline (12,12,77, alpha 16) went olive; together they made a muddy band across the waist. Bluish
  greys are now neutral grey (white), darker fur shades lean orange (green scaled by c^0.35), and in Colors the antialiased pixels inside
  the silhouette are drawn opaque and pin holes (<= 3 px) in the body are filled (SR_SUPER_OLDSHADE / SR_COL_SUPER_AA: old behaviour).
  Checked against the user's Colors F5 state: the 3D seam between upper and lower workers at row 192 is pixel-identical to a single
  render (tested with an 8-row shifted upper worker, SR_DBG3DY), so the seam was not the cause.
- Rush 1 Super: red eyes (as the final battle; SR_SUPER_GREENEYES=1 keeps green). Rush Adventure: strip rows use the camera of the
  engine on the top screen (fidelity 0.7291 -> 0.7299).

## Addendum 112 (m99): Colors widescreen bosses round 3, Rush Adventure backdrop + Super seam, boss desync checks
- Desync check (SR_SYNCLOG) now also runs in boss arenas (Rush / SRA compose_boss and the Colors 16:9 arenas). Rush 1 all 8 bosses with
  Super (z13 z23 z33 z43 z53 z63 z73 z83): desync 0. Colors bosses z1-z7 + final (16:9 cheat): desync 0.
- Colors arenas alternate the 3D screen every frame. (1) The side workers show their captured screen black every other frame: each side
  worker's screen is held from its last drawn frame (<= 3 frames) instead of being filled, so the arenas extend with the game's own picture
  (zone 5 hexagon wall and pillars, zone 4 sky). (2) The POWCNT read did not follow the swap in the final boss (top and bottom halves flipped
  at 30 Hz); the screen order now keeps the screen that continues the previous frame's top screen on top (SR_CB_POWORDER=1: old rule).
  Remaining fill (empty clear-colour pixels): moving objects (latest vs median > 72) and per-row outliers (far from the row's median colour or
  much darker) are removed from the mirrored 64-px source bands, so boss arms / rockets / posts are no longer copied to the sides.
- Rush Adventure backdrop (user state, Plant Kingdom): the view continued past the anchor screen's first DS line into the picture's
  neighbouring band (the opening beach above the jungle sky). It now stops at a hard picture edge (row-to-row change > 40) and repeats the
  last row (SR_SRA_BDNOCUT=1: off). The anchor screen keeps while Sonic is within 32 px of it (hysteresis), and an accepted jump of the
  picture (bright jungle <-> dark forest when Sonic changes DS screen) slides over ~20 frames instead of snapping (SR_SRA_BDNOEASE).
- Super Sonic stripe (Rush Adventure, also Colors): each 3D band is clipped at its DS screen edge and the rasteriser marks the clipped edge:
  half-alpha dark outline pixels on view row 191 (upper band) and 192 (lower band) drew a line across the player. Where both neighbours
  are solid, those rows take the neighbour's pixel (SR_NO_SEAMFIX=1: off).

## Addendum 113 (m100): Colors missions / extra stages in 16:9, debug hooks compiled out
- Colors missions (mZN tags) and extra stages (rzXY) are now stages: the worker treats tags starting z / m / rz as stages (view camera,
  object range, Super, boost cheats), and the compositor's stage pattern includes them. They have no bg/<tag>.bbg: the backdrop is the
  bg/*.bbg whose palette matches the live standard BG palette (m23 -> z21.bbg, rz11 -> z11.bbg, exact match). Mission 3-3 / extra 1-1
  checked (desync 0). Tutorials (ztN) stay on the DS screens for now (the Tails dialog banner is duplicated by the side workers and the
  view is not centred on Sonic there); SR_COL_TUTWIDE=1 tries them in 16:9.
- Performance: the per-read RALL trace guard (CP15 DataRead*) and the FreeFn experiment checks in the ARM9 loop are compiled only with
  SR_DEBUG_TRACE (they ran on every ARM9 data read / instruction); the SRA backdrop's row-difference table is computed once per stage.
  The user's Rush Adventure act 2 state was measured against the m90 / m94 / m97 compositors on the CPU path: no compose regression found
  (m90 92, m94 87, m97 96, m100 84-88 ms/f here); worker vs compose split needs the F3 overlay numbers from the user's PC.

## Addendum 114 (m101): frame pacing (user Rush Adventure act 2: 55 fps, emu 1 ms, compose 10 ms, draw 1.7, flip 7.4)
- The loop was not emulation-bound: with VSync, a frame is presented on time only when compose + the main thread's serial work (draw,
  receive, prepare, send) fit before the next vblank; compose's p90 is ~1.25x its mean, so a 10 ms mean missed ~1 vblank in 10 (55 fps).
- The window draw (convert + scale + blit, ~1.7 ms) now runs right before the flip, while the next frame's compose is already running,
  instead of between compose and the next submit (SR_DRAW_OLD=1: old order). That moves ~1.7 ms off the critical path.
- HUD-hole fill (Addendum 87) places only the lower workers' sprite pixels inside the holes' box; GPU 3D upload no longer copies the layer.

## Addendum 115 (m102): compose micro-optimisations (output bit-identical)
- Benchmark: runs/perf1/bench/replay.py replays 60 recorded frames of the user's Rush Adventure act 2 state (passes.pkl) through
  Compositor.compose with no workers (SERIAL=1, stub GPU), reporting the per-frame minimum over repetitions; SR_GPU=0 saves CPU-painted
  output for bit-exact comparison (all changes below: 60/60 frames identical).
- gpucomp: sprite layer packed by a byte lookup on the top byte only (_obpack); 3D layer uploaded without a copy.
- Lower workers' engine-A sprites (Addendum 35 fill) are placed after the main sprites and only for view pixels still empty (place_view
  need=); sparse lists split once per frame record (Compositor.sp). SR_LOSKIP=1 (skip a lower list identical to its main worker's
  engine-B list) is ~20 % faster but NOT exact (holes in sprite-built mushroom stems): off.
- Measured gain so far is small (~2-5 %); the big costs are listed in HANDOFF_NEXT.md.

## Addendum 116 (m103): HUD split tuning
- hud_both reads the centre pass's sprite layer without a copy and skips the 2-of-3 vote when it changes nothing. Tried and reverted:
  connected-component removal by binary propagation (slower than label + isin; SR_HUD_PROPAGATE=1 keeps it) and a run pre-check before
  long_runs (no saving: HUD rows pass it). Replay benchmark: ~3 % faster than m101, output identical on all 60 recorded frames.

## Addendum 117 (m104): worker cost -45 %, Rush 1 final boss, Rush Adventure boss cannon, two-screen bosses option, Colors gauge / tutorials
User reports (m103): Rush 1 Water Palace slowdown underwater (F5 state), Rush Adventure z8boss: the view stays on the deck while Sonic
aims the cannon at the boss on the other screen, Colors Sweet Mountain 1: slowdown and odd sprites; request: two-screen Rush Adventure bosses by default.
- Save states saved with the ARM9 at 2x froze when loaded at 1x (the state does not store the clock shift; the user's Rush 1 state loaded at
  the title screen never moved): the worker now takes the shift the state was saved at (ARM9 vs ARM7 timestamps) and the normal switch rescales.
- Worker profile (gprof, Rush 1 state): TraceOracle::PCHook ran on every ARM instruction (141 M calls / 500 frames, 20 %) and the per-frame
  JSON trace hashed all VRAM every frame (~1 ms/frame). Now: a 64K-bit map of hooked PCs gates PCHook (HookHit in ARM.cpp); the JSON trace and
  the dump_now poll only with SR_TRACE_JSON / autodump. Side and lower workers skip BG drawing and colour compositing (TraceOracle::SkipBG;
  their RGB is never used; display capture, Colors boss arenas (RGB from every worker) and Rush Adventure arenas keep it). The centre worker
  skips it too after 30 stage-view frames (player sets cheats bit 8; hdr[30] bit 1 = picture skipped; compose() substitutes the last real DS
  picture on such a frame, the safety net ignores it). SR_NO_BGSKIP=1 / SR_FULLBG=1: off.
  Per worker frame here: Rush 1 state 17.3 -> 9.2 ms (lower) / 11.4 (centre, before the stage-view skip); Colors state lower 15.0 -> 10.3 ms.
  Windows exe under Wine, Colors: 21.6 -> 15-17 ms. Output identical (Rush 1 state, 17 frames over 1000, pixel compare; SYNC desync 0).
- Compose: line_offsets (Water Palace per-line wave) used Python sets on numpy rows and 89 np.dot per fold: now array compares and one
  np.correlate; palette_tint memoised by palette contents, tint LUTs cached. Rush 1 underwater replay 7.8 -> 6.9 ms; CPU output identical.
- Offline benchmark rebuilt: SR_PASSREC=file:first:count records compose inputs in wideplay; bench/replay.py (in the sources as
  tools/replay.py) replays them with GL rasterisation stubbed (SR_GPU=0: CPU painter, --out for bit-exact compare), tools/wbench.py times one
  worker on a state, tools/dsdump.py saves the real DS screens of a state.
- Rush Adventure boss cannon (z8boss, the mech boss with the deck cannon; the user's state): player +0x5FC bit 29 is set while Sonic is in the cannon
  and launched, depth +0x6C < 0 while he flies at the boss; neither is set in normal play of any boss (sweep of all 8 bosses). hdr[22] bit 0/1;
  compose_boss shows the other (target) screen while either is set, held 20 frames. The HUD-phase rule now counts only HUD pixels in the top /
  bottom 24 rows (the cannon's A prompt on the target screen flipped it). SR_NO_CANNON=1: off.
- Rush Adventure bosses show the two DS screens by default, as Colors; F2 'Widescreen bosses (beta)' (cheats bit 7, --cheats bosswide,
  SR_SRA_BOSSWIDE=1) turns the 16:9 arenas on.
- Colors boost gauge: HUD zone column x < 26, rows 20-168 added; drawn in one piece at the left edge under the rings (was at the DS screen's edge
  in the middle of the view).
- Colors tutorials (still off by default, SR_COL_TUTWIDE=1): the strip / screen-wide decoration HUD rules are skipped in Colors, and in
  tutorials (zt*) the long-run 'beam' exception is off, so Tails' dialog box is one centred box (its flat fill rows were kept from the side
  passes as long runs). All 7 tutorials desync 0. Left open: the box sits at the bottom DS screen's top row (middle of the view) and the
  tutorial's d-pad icons float in the sky.
- Rush 1 final boss (Extra Zone, zone byte 8 act 2, h[18] = 0x208; user video + F5 state): the wide view showed the 3D on black (the space
  backdrop is BG1 on engine A, never drawn by compose_boss), so the safety net kept flipping to the DS screens with the 'Sonic VS Eggman'
  banner. Now every worker sends its engine-A picture with BG only (TraceOracle::BGOnlyA skips BG0-3D and sprites in the picture; the
  capture is unchanged) and its BG shifted by D (Shift2DX with Shift2DObj off: the sprites are already moved by the sprite camera hooks);
  compose_boss stitches them as the backdrop. The arena is always engine A (the 3D screen; _etop0), so when the boss goes through a tunnel and
  the game swaps the screens the view follows, and the VS banner screen is never shown (no pause panel either). SR_NO_RFBG=1: old path.
  The swap itself was not reached in testing (needs boss hits); 3000 frames: desync 0, backdrop on every frame.
- Super bosses, cheats: Rush 1 final boss keeps rings / lives in its own record ([0x0231F52C] +0x4C rings u16, +0x60 lives u8; found by RAM
  search against the HUD and a forced death): Unlimited Rings holds >= 88, Unlimited Lives keeps the count (checked: rings 0 poke -> no
  death with rings; death with lives held at 2). Colors final boss (exboss): rings already held at 88. Rush Adventure's Extra boss is not in
  the stage table (0x0210DCC0 lists 46 entries, no ex boss), so it could not be reached here: needs an F5 state.
- Windows build: llvm-mingw release downloads are not reachable from this workspace; windows/build_windows_zig.sh uses zig (pip ziglang) as
  the mingw-w64 compiler (windows/zig-mingw.cmake, wrappers in /opt/zigmingw/bin). Same UCRT imports as before; tested under Wine.

## Addendum 118 (m105): Rush 1 final-boss tunnels, unlimited time, Rush Adventure Extra boss cheats, Colors Super attack, tutorials on, idle workers
- Rush 1 final boss tunnel cut-scenes (user state): the game draws 3D on both screens in alternate frames (POWCNT bit 15 flips every frame),
  so the 'always engine A' view flipped at 30 Hz. compose_boss now detects the alternation and shows one screen only for its whole length:
  the other screen than the last steady one (the fight continues there: Sonic top / Blaze bottom; a state loaded mid cut-scene: top);
  frames of the other phase repeat the last picture. Checked on the user's state: no flips, steady Sonic screen after.
- Unlimited Time (F2, cheats bit 5, --cheats time), all three games: the level timer is written back to 1 frame (Rush 1, Colors) / 0
  (Rush Adventure, which shows the timer one frame later) before each frame, so the HUD reads 0:00:01 / 0'00"01; the worker keeps the timer
  the game would have (gTimer) for the pause, act-end and Super logic.
- Rush Adventure Extra (Super) boss (user state; not in the stage table, scene manager scene 17): rings u16 0x0217865E, the counter before
  it u16 0x0217865C; Unlimited Rings holds >= 88 (checked over 2400 frames), Unlimited Lives keeps the count.
- Colors Super Sonic now destroys enemies on contact: player +0x5C4 bit 2 is the jump's attack flag (found by comparing player records in
  run / jump / boost frames); it is set every Super frame and cleared when Super ends (SR_COL_SUPER_NOATK=1: off). Checked: an Egg Pawn
  explodes on contact, player path unchanged, desync 0. (The user's Colors save does not unlock Super by itself in this test path: emerald bits
  not all set; the Super cheat was used.)
- Colors tutorials are in 16:9 by default (SR_COL_TUTWIDE=0: DS screens). Tails' dialog box (rows of >= 150 screen-fixed pixels, wherever the
  game puts it on its screen) is drawn at the view top, centred. All 7 tutorials: desync 0.
- Colors backdrop: past the picture's bottom the last row was repeated (vertical streaks under the cake city, Sweet Mountain state); the bottom
  64-row band repeats instead; the Rush Adventure hard-edge cut is not applied in Colors (SR_COL_BDCLAMP=1: old).
- Idle workers: in the two-screen boss view (Rush Adventure / Colors default) the five non-full workers render nothing (cheats bit 9,
  TraceOracle::NoRender: no 2D lines, no sprites, no 3D rasteriser; the next drawn 3D frame is drawn in full), and in 16:9 boss arenas the
  three lower workers render nothing (compose_boss never uses them). Desync check now also runs in the two-screen boss view: 0.
- Colors level select indices 28-45 with the user's save load acts, not missions (m23 check not done).

## Addendum 119 (m106): game crashes from the spawn margin, Rush Adventure backdrop X, test tooling (overnight audit, paused)
- **Rush Adventure crash found and fixed (deterministic).** Machine Labyrinth (stage 4, z21) froze at f3402 in the audit: data abort,
  BG distorted, sprites frozen (the same picture as the user's Colors freezes). Traced with new tools (crash detector registers + RAM/DTCM
  dump, write watch with registers): an object created and deleted every frame at the same heap address; its overlay delete path
  (0x021535b8) wrote a byte (x >> 12) through +0x20c into a sprite resource slot (0x021bb5d8: ptr 022cecf0 -> 022cecbb), the next user of
  that resource read through the broken pointer (0x02081424) -> abort. Cause: the spawn margin widening (SR_SRA_LIST 400, Addendum 118)
  spawned objects beyond their own despawn distance (spawn/delete thrash). Bisect on the same input: LIST 400 crashes (with or without the
  ring list widened), LIST 256 (VIS 240 or 400) does not. Default now LIST 256 / VIS 400 (keep range > spawn range). The audit also showed
  a crash in stage 12 (z42, f5105, overlay 0x02157fd4) with LIST 400: same class, not re-run yet.
- Colors uses the same engine code (spawner 0x02028CF0 = SRA 0x020383E0, same list margins 256 / 16 / 256): SR_COL_SPAWN default
  320 -> 256 (still > 200 px past the wide view). Not yet proven to be the user's freeze (the user's state is already crashed: abort at
  0x02186930 in the stage overlay); Colors hunts at Sweet Mountain 1 / Tropical Resort 1: no crash, desync 0.
- Colors overlay hook guards (Addendum 118 work): the sprite-camera / visibility hooks only run while the expected instruction words are
  at 0x02142724-44 / 0x02143F40-48 / 0x02028D08 (SR_COL_NOGUARD=1: old). Rush 1 Super item hook 0x0230daa0 only with its stage word
  (e352000b); the world map has other code there.
- Crash detector in the worker: 'CRASH fN ARM9 abort/undefined mode' + CRASHREGS (r0-r15, banked abt/svc/irq r13/r14/spsr); SR_CRASHDUMP=file
  writes main RAM (+ .dtcm). SR_WATCH=addr,... prints u32 changes per frame; SR_TRACE_WATCH=addr:len SR_WATCH_ERR=1 logs every ARM9 write
  with pc/lr/r0-r13 to the worker log. SR_LOGDIR: worker logs per run (parallel test runs no longer mix logs).
- Rush Adventure DS-style backdrop (SRA_BDDS): rows taken from the bottom-engine screen now also use that engine's BG1 X scroll (per-line
  table column 1); was engine A's X for the whole view (Leaf Storm: forest 42 px off against the DS bottom screen). GPU = CPU painter
  (2502 frames, 0 differing pixels). SR_SRA_BDXOLD=1: old.
- Post-m105 changes (from the Addendum 118 session, now in a build): Rush world map stage test (both engines mode 5), HUD long-run rows
  restricted to rows with >= 24 HUD pixels outside the HUD zones, SRA tutorial dialog centred at the view top, SRA strip per-engine camera,
  SRA DS-style backdrop (rows from the nearest DS screen, clamped to its band), X2 'stage' for all games, SR_ANTISTUCK test helper.
- Audit round 2 (Rush Adventure, 5200 frames/stage, Super + rings + lives, antistuck): stages 0 1 2 4 5 7 8 9 11 12 14 15 17 done:
  desync 0 everywhere; crashes only in 4 and 12 (LIST 400, see above); pop-in counts down vs round 1 (VIS 400). Timing numbers of this round
  are not usable (other runs were on the same 2 cores).

### Resume point (analysis paused by the user at m106)
- Re-run SRA audit with the m106 defaults: runs/ssg/sfull.sh (P=h) over 0 1 2 4 5 7 8 9 11 12 14 15 17 18 19 21 22 25 26 27, alone
  on the machine (timing). Confirm stage 4 (Machine Labyrinth) and 12 have no CRASH lines; ana.py / worst.py for panels.
- Still to look at from round 2: 1 px horizontal offset of bottom-screen terrain vs the DS in some frames (Leaf Storm); tutorial seam
  sample counts (screen-fixed sprites, expected); water lines Coral Cave (7/8/26), edge flicker, Super aura.
- Colors: cfull.sh (now SR_LOGDIR + REALDUMP) over 0 1 3 4 6 7 9 10 12 13 15 16 18 + tutorials 21-27, then chunt.sh hunts at stage
  starts (index 3 = Sweet Mountain 1) with seeds; compare SR_COL_SPAWN=320 to see if the freeze reproduces with the old margin.
  Checking spawn thrash directly: SR_TRACE_WATCH on an object's +0x20c shows per-frame re-creation.
- Then a Rush 1 pass (user's suggestion).

## Addendum 120 (m107): the freezes - Colors level select loaded the wrong zone code; Rush Adventure ran out of object memory
- **Colors freezes (user states: Sweet Mountain 1 start, Sweet Mountain 2; 'F2 level select with cheats').** Not the cheats: the F2 level
  select reboots and walks the title / world map while holding the stage u16 (0x02120750). The zone code overlay is chosen by the world
  map's zone-load scene (scene table 0x020F6368, 0x38 bytes per scene: scenes 3-8 / 9-14 = acts, overlays (0, 1, 2..7); 0x1d-0x24 =
  bosses, (0, 8, 9..16); Terminal Velocity boss 0x23 also goes to stage scene 0x10 with a larger heap 0x8c800). With the user's save the map
  cursor was on Tropical Resort, so Sweet Mountain ran with overlay 2 (Tropical Resort): the object create table (overlay 19, 0x0216158c)
  pointed into foreign code (type 0x92 -> 0x0218692c, mid-function) -> data abort, frozen picture, distorted BG, music on. Confirmed with
  ROM overlay decompression (BLZ) against RAM, and reproduced with the user's save extracted from the state (cart save inside the .mst):
  crash at the same address without the fix. My test save copy was damaged (UTF-8 mangled), so my jumps took the new-game path, which
  happened to load the right overlay.
  Fix: during the jump every zone-load scene entry is a copy of the target stage's own entry (acts, bosses, Terminal Velocity boss, Extra
  boss); restored when the stage runs. Log: 'Colors level select: stage N (zone overlay pinned)'. SR_COL_NOOVLFIX=1: old.
  Checked with the user's save: all 21 stage indices load the right overlays, no crash, desync 0 (stages 2/5/19 crashed before the boss
  part of the fix).
- **Rush Adventure freezes (Machine Labyrinth; user state + audit, since m103).** The stage's object heap (Nitro ExpHeap, handle
  [0x0213d6a8+0x20] = 0x0218d860, 112 KB) ran out: our wider spawn / keep ranges keep more objects alive (vanilla never below ~46 KB
  free here; ours fell to ~5 KB). On failure the allocator (0x0207b8dc) returns a fixed dummy block (0x02393860) every time; the stage code
  does not check, so several objects shared that block, the overlay object list (head/tail [0x02198e60], links +0x224/+0x228) linked it to
  itself and a freed object was deleted / written later (data abort or jump into palette RAM). Hooks off: no crash in 7000 frames.
  Fix: memory guard. Each frame the worker reads the heap's largest free block (SRA [0x0213d6a8+0x20]; Colors [0x02120fb0], same heap
  layout); below 32 KB the object ranges go back to the DS values (spawn rect, list margins, keep range), above 48 KB they widen again
  (all workers read the same game heap, so lockstep holds). Log: MEMGUARD. SR_NO_MEMGUARD=1: off; SR_HEAP_LO / SR_HEAP_HI bytes.
  Debug: SR_HEAPLOG=1, SR_SRA_LISTCHK=1 (overlay list consistency), SR_HOOKS_OFF=1 (no register hooks).
  Two levels (after the first audit batch): level 1 below 48 KB = no wider spawning (objects already out keep living), level 2 below
  32 KB = the DS keep range too; each level releases 16 KB above its threshold (SR_HEAP_L1 / SR_HEAP_L2). Machine Labyrinth 7000 frames:
  no crash, lowest largest-block 28 KB, 13 switches (single level: 28). Even Leaf Storm came within ~30 KB, so the wide ranges were near the
  limit in ordinary stages too.
  Audit round 3 (Rush Adventure, 5200 frames/stage, guard on): stages 0 1 2 4 5 7 8 9 11 12: no crash, desync 0.
- Brightness fades (MASTER_BRIGHT) now also in Rush Adventure / Colors (were Rush 1 only): the DS dims or whitens a screen (Machine Labyrinth
  dark-then-white flash, short bottom-screen dims in Coral Cave); in stage views each view row follows its own screen's value (row_engine),
  elsewhere the stronger screen covers the frame. Machine Labyrinth flash frames: brightness difference to the DS 45-67 -> 2-3. SR_NO_MBFADE=1: off.
- Rush Adventure live terrain palette: the terrain was recoloured through a screen's live palette only when >= 50% of its entries
  differed from the stage's reference ('underwater'); Pirates' Island 2's lower area uses a palette with 34% of the entries changed (green
  stonework on the DS bottom screen, pink / yellow in ours: fidelity 0.56 over the stage). Threshold 0.25 (SR_UW_FRAC). Replay checked.
- Audit round 3 complete (Rush Adventure, all 20 regular stages, 5200 frames each, guard on): no crash anywhere, desync 0 except Sky
  Babylon 2 (one frame: the full worker's player X 1 px off, back in step the next frame; same in every round, not visible). Worker time
  median ~1.5 ms; Coral Cave p95 8-11 ms (water effects), others ~3.5 ms. Remaining small differences: bottom-screen terrain 1 px off the
  DS in some frames (the DS rounds each screen's camera on its own; our view has one camera, so it has no seam), tutorial screen-fixed
  sprites.
- Colors underwater (Aquarium Park): the DS swaps a screen's terrain extended palette (BG2/3 ext palette slot 2, palette 0) under water
  (221 of 256 entries at the measured frame; the real bottom screen's colours come from that palette: 31% of its pixels vs 5% from the
  dry one). Our terrain kept the dry colours (white walls instead of teal). The live-palette recolour (Addendum 100) now also runs in
  Colors, including the squeezed columns (SR_COL_NOUW=1: off). Colors cycles its live palettes (4 states), so per-palette atlases were out:
  on the GPU the terrain atlas now has a palette-index twin (uploaded with the stage) and rows flagged underwater (row texture channel 4)
  take their colour from a 256-entry live-palette texture uploaded per frame. Compose 27.8 ms (CPU recolour) -> 7.95 ms (dry 7.80).
  GPU = CPU painter on both recordings (Aquarium Park 1, Pirates' Island 2): 0 differing pixels. Rush Adventure's water stages use the same
  GPU path now (they fell back to the CPU terrain before). SR_UW_CPU=1: old CPU recolour.
- Colors audit (user's real save, 3800 frames per stage, stages 0 1 3 4 6 7 9 10 12 13 15 16 18): no crash, desync 0, guard engaged a few
  times (largest free block >= 41 KB). Fidelity numbers in Colors are low by design (the 340 -> 256 squeeze shifts edges by a pixel).
- Debug: SR_EXTPALDUMP=file SR_EXTPALDUMP_AT=frame (all BG extended palettes, both engines).
- Colors tutorials with the user's save: tutorial 7 crashed at once (same cause: the world map's zone-load scene chose another zone's
  code). The level-select fix now covers tutorials too. Measured on the new-game path: tutorials 1 and 2 load overlay 2, tutorial N >= 2
  overlay N (zone max(1, N - 1)'s act scene). All tutorials checked with the user's save: right overlays, no crash, desync 0.
- Colors freeze hunts with the user's save (random input from the stage start, 1600 frames, Super + rings): stages 0 3 4 6 9 12 15 18,
  2 seeds each: no crash, desync 0.
- Rush 1 regression sweep (16 regular stages, 2600 frames, Super + rings): no crash, desync 0.

## Addendum 121 (m110, in progress): one pass over every watch item (edge vanish, slowdowns, 3D, water lines, sprites, backgrounds, freezes, aura)
- Combined audit (tools/allcheck.py over the runs of runs/ssg/sfull.sh, runs/cbw/cfull.sh, runs/rsg/rfull.sh, runs/bossheap.sh): per stage crash,
  stall (new worker detector: sprite memory unchanged for 300 frames inside the stage = soft freeze), desync, both heaps' low points, worker /
  compose timing (all, first 300, last 300 frames), pop-in by band, aura log, and per check panel (aligned to the DS frame within +-12 px, then a
  +-2 px tolerant compare): colour bands (water lines, palettes), large textured differences (background layers), compact sprite-sized
  differences away from the player (glitched sprites / objects), differences around the player (3D model), gold-where-the-DS-is-blue away from
  the player (aura leak). --sheets writes the worst panels per category for review. pos.txt now records both screens' cameras.
- Super aura leak: the gold recolour of 2D sprites took every sprite pixel within 14 px of the player's 3D body, or (when the body was not found
  that frame) every sprite in a 224 x 160 box: water splashes, fish, enemies touching Super Sonic turned gold (Colors Aquarium Park: a splash
  rising off him, fish of a ring formation). Now per sprite shape (connected, same OBJ palette: the worker stores the palette number's low 3
  bits in sprite capture bits 26-28): a shape is recoloured only when its centre lies within max(10, 0.45 x body radius) of the body's centre
  and >= 40% of it is within reach (the boost aura is centred on him: 2-4 px off; the splash 18 px). A body-sized disc stands in when the 3D
  body is not found (was: the whole box). Checked on recorded frames: Colors boost aura gold, splash blue. SR_SUPER_NOSHAPE / SR_SUPER_OLDFALLBACK:
  old; SR_SUPER_NO2D: no 2D recolour (debug); SR_AURALOG=file: per frame pixels selected.
- Colors water surface line (Aquarium Park): a full-width row of sprites at fixed screen rows (same in every worker), so it was taken for HUD
  and removed; the strip logic (Addendum 59/100) was off in Colors since the tutorial dialog fix. On again for Colors stages (tutorials keep it
  off), placed at its world row (engine 0 = camera h[3], engine 1 = h[4], as Rush Adventure) and its original copy at the worker-half place
  removed. The Rush 1 Water Palace rule for zone 2 strips no longer runs in Colors (zone 2 = Sweet Mountain). SR_COL_NOSTRIP=1: off.
- Edge vanishing: the visible cases came from the memory guard's level 2 (DS keep range) staying on for long stretches (h_0: frames 3299-4443)
  because the object heap never recovered. With the guard below level 2, the large left-side vanishes left are the stage start and the test
  helper's teleports; the rest of the counted events are small sprites (rings collected, sparkles). Fix: more object heap.
- Object heap growth (default +32 KB, SR_HEAP_GROW=bytes, 0 = off): both heaps are created once at boot; Rush Adventure's memory init takes the
  object heap size as an argument (0x1c000 at 0x0206fa4c, r2, replaced via a register hook); Colors builds both heaps from a region table
  (0x02120f90: +0 general heap start, +4 object heap end, both 0x021baf40), patched as the object heap is created (new TraceOracle hook type:
  write a word when the ARM9 reaches a PC, AddPokeAtPC). The general heap shrinks by the same amount; HEAP log now prints its free space too.
- Colors Super Sonic destroying enemies (user report: he still did not). Colors has no invincibility monitor in single player: the item box
  routine (0x0216cbe0) gives rings (random / 5) or a 1-up only; its other branch (versus mode) spawns an object. So Super uses the game's
  own collision rules. Collision boxes: player body P+0x56C, attack box P+0x5AC; fields +0x18 attr (bit 2 active), +0x24 hit callback,
  +0x2C attack strength, +0x2E defence strength, +0x30 attack mask, +0x32 defence mask. Pair check 0x02140b54 -> 0x02140b34: a hit when
  (A.attack mask & ~B.defence mask) and A.attack >= B.defence. Badniks' body box: defence 0x3F, mask 1 (anything with mask bit 1 and
  strength >= 0x3F destroys them); the enemy kill callback is 0x02144cb0 (score 800). The player's moves set the attack box with
  0x02140080 (mask 2, strengths 0x42 jump .. 0x47 boost .. 0x4D). While running the attack box is inactive, so contact did nothing
  (the old +0x5C4 bit, written between frames, was undone by the state code before the check).
  Now: new TraceOracle hook SetPcMod (OR u16 / max s16 / OR u32 at a PC): while Super, at every pair check his attack box gets mask 2,
  strength 0x47 (the boost's) and active; his body box defence 0xFF. 0xFF is what the game itself sets with the 180-frame hurt timer after
  a hit (measured: defence 0x3F/0x42 normally, 0xFF while blinking) - the held hurt timer alone did not keep it, so boss hits got through.
  Measured (reg logs at 0x02140b54 / 0x02140ba8): every badnik touched while Super is destroyed; without the change one of three in
  Sweet Mountain was passed through; no hurt-handler (0x0215ea18) call while Super in boss 1 / 2; desync 0. Music and model unchanged.
  SR_COL_SUPER_NOATK=1: off; SR_COL_SUPER_OLDATK=1: the old bit.
- Colors Super in boss arenas: the form did activate (A then B, 50 rings) and drained / held rings and boost there, but boss acts start at
  0 rings, the arena is shown as the DS screens (no compositor recolour), and boss hits got through (above). Gold now comes from the 3D
  renderer: while Super in a boss arena, texels of Sonic's model (texture VRAM below 0x3000: his model sets are loaded first - 0x00000,
  0x00200, 0x00a00, 0x01200 running, 0x01500 / 0x02500 rolling; boss textures from 0x05a00 up, checked in bosses 1-4, 6 and the Extra boss by polygon dump: no other polygon uses that range; bosses 5 and 7 barely showed Sonic in that test) go
  through a 32K-entry table with the compositor's fur-blue -> gold mapping (eyes red). The boost trail behind him (translucent untextured polygons, ID 1, inside his box +-96 x +-32 px) gets the same
  mapping (was blue-purple); the boost ball keeps the game's own colour cycle (it cycles in the normal game too). Rendering only (lockstep unaffected). The boost is held
  full while Super and with Unlimited Boost (+0x654 = 4800, same object in arenas). SR_COL_SUPER_NOTEX=1: off. SR_POLYDUMP=file: polygon
  texture / screen box list every 50 frames (debug).
- Boost in boss acts: verified by position: holding Y in the Fiery Fight arena while Super moves him 12 px / frame (boost) with the gauge
  held at 4800. Test note: level-select jumps made at frame 5 of a test run skip the save load, so the game struct byte +0x70 (0x02120900;
  the emerald / wisp bits - 0x40 is tested by the boost setup at 0x0201be34) is 0 and boost never starts; real play (the user's states:
  0x7F) and the 'emeralds' test cheat boost normally.
- tools/allcheck.py: the leak count now only uses panels inside Super (frames in the aura log); before, animated yellow gems (Coral Cave
  floor) and the moved tutorial dialog (Tails' portrait over the DS sky) counted. Chunk 1 (Rush Adventure 0 1 2 4 5 7 8 9 11 12):
  crash 0, stall 0, desync 0 in all ten; remaining leak flags are the player himself where the DS shows him blue, and the dialog box.
- Colors act title card ('ARE YOU READY' / 'AREA n ACT n', ~60 frames at every act start, act change and restart): the DS shows a flat
  blue card while our stage view stayed on (the old act's backdrop with the card's big 3D Sonic, gold when Super). The card sets a BG
  backdrop colour of saturated blue (0x7C00; 0 in play - checked over 6 zones x 900 frames, the only hits were cards): the compositor
  shows the DS screens while it is set (or while the DS picture is a > 55 % flat blue screen). The first card frame after a stage view
  has no DS picture yet (the centre worker skipped it): that frame is the card's flat colour at the current fade. Checked from a state
  80 frames before the Sweet Mountain act change: card shown, then 'GO' in the wide view. SR_COL_NOCARD=1: off.
- Rush 1 act intro (user): the white card is a full-screen white 3D quad (black Sonic model in front) on the 3D screen only, so the wide
  view showed a white band one screen high with the stage above and below it. Now, while white 3D covers > 20 % of the view, every pixel
  without 3D or a sprite takes the quad's white at the quad's opacity: the whole view is white while the model zooms out, then fades from
  white into the stage as Sonic runs. The game's MASTER_BRIGHT fade to white during / after the card (a second white fade + hold) is no
  longer drawn (user request); the start-of-act white fade before the card is kept. Speed: during the card only the centre pass's 3D is
  placed and the lower workers' 3D job is skipped: intro compose 41.5 -> 34.6 ms / frame on the software-GL test box (gameplay 26-29).
  Memory over intro + 900 frames: flat (1.38 GB for the 8 processes, sampled every 3 s) - no growth reproduced here.
  SR_R1_OLDINTRO=1: old behaviour; SR_R1DBG=1: per-frame card state. Test helper SR_LS_FRAMES=N stops the level-select replay early (it
  otherwise runs through the intro inside the jump, so level-select tests never showed it).
- Rush 1 intro speed (user video, m111: ~41 fps on the card, 60 in play; the F3 'emu' / 'compose' figures are whole-run averages, so the
  dip does not show in them). While the card's white quad is opaque the compositor now skips the stage compose entirely (r1_card): a
  white view, the non-white 3D pixels (the model, all passes) and the centre pass's sprites of priority 0-1 ('On Your Mark' / 'Ready?',
  the name ticker; the bottom screen's zone-name sprites sit behind its BG panels and stay hidden), worked on flat pixel lists instead of
  whole-view arrays. Card frames on the test box: 72 -> ~30-40 ms with two other test runs sharing the CPU (the stage compose was ~2x the
  card path). SR_R1_NOFAST=1: full compose on the card; SR_R1_CARDPRIO=n: sprite priority limit.
- Pass results (m111 + compositor changes): Rush Adventure 20 stages + 8 bosses, Colors 13 stages + 8 bosses + 7 tutorials, Rush 1 16
  stages: crash 0, desync 0 everywhere; stall flags only at boot menus (bosses) and Tails' dialog pauses (tutorials). Rush Adventure heaps:
  object min big >= 43 KB, general min free >= 79 KB. Colors general heap: 7404 bytes free from load on in Terminal Velocity and its boss
  with the +32 KB object-heap growth (40172 without it); never decreases during play - open question to the user (growth off for Colors).
  Flag review: Rush 1 / Colors 'band' and 'bg' panels (Leaf Storm, Water Palace 2, Mirage Road 2, Asteroid Coaster 2) are the backdrop
  pinned to the view while our view sits up to ~100 px from the DS camera (by design, as the DS pins it to its screen); leak flags are
  the player himself (DS shows him blue), the moved tutorial dialog, inter-screen continuation of a gold pillar, and rainbow ribbons.

## Addendum 122 (m113): PC-style memory for Rush Adventure, worker seams (Super Sonic's line, 3D band jumps), dead-zone camera
- Colors: the +32 KB object-heap growth is off (SR_COL_HEAP_GROW=1: on). Colors never used its object-heap guard; with the growth its
  general heap sat at 7404 bytes free for all of Terminal Velocity and its boss (40172 without).
- Rush Adventure object heap in extra RAM (user: "treat it like a PC version"): melonDS gets an extended ARM9 main RAM window
  (ExtMainRAM: 0x02400000 + N is its own memory - offset 0x400000 of the existing 16 MB buffer, so savestates carry it - instead of a
  mirror of the first 4 MB; ARM9 reads/writes only, the ARM7 and the 0x027FFxxx shared area keep the mirror). The ARM9 protection
  unit's main RAM region is 4 MB, so the window's pages take main RAM's permissions (CP15 UpdatePURegion). The game's memory init
  takes its object heap block from the main arena (0x1c000 bytes, r2 at 0x0206fa4c) and records its bounds at 0x0213d6a8 +0x2c / +4;
  the block is made 0 bytes and the bounds set to 0x02400000 .. +1 MB (+0x2c right after the arena call 0x0207b244; +4 just before
  the heap is built, 0x0207b30c, because 0x0207b254 rewrites it). 1 MB object heap, general heap untouched, 112 KB of main arena left
  free. Worker reads that assumed < 0x02400000 (player pointer checks, heap watch) now accept the window (inRam9 / mo9).
  Machine Labyrinth (x_4) and Blizzard Peaks (x_14), the two stages with 12 guard events in the pass: object heap min big 938708 /
  948660 bytes (most ever used ~110 KB), guard 0, crash 0, desync 0. SR_SRA_EXTHEAP=bytes (0 = old +32 KB growth).
- Super Sonic's 'distorted line' (user, Rush Adventure + Colors): the view is two 192-row bands from different workers; the 3D
  rasteriser treated the band's screen edge as a polygon edge: anti-aliasing (and edge marking) blended the model's clipped edge on
  view rows 191/192 with the background - a darker row through the player, who sits on that row with the centred camera. melonDS
  SeamNoEdge (on in workers): no top/bottom edge flag on screen rows 0 / 191 and no edge marking across them. The same Rush
  Adventure frame re-rendered: rows 191/192 (155,110,8)/(166,120,8) -> (222,177,8)/(244,200,8), line gone. SR_SEAM_EDGES=1: old.
- Rush 1 3D band offset (Off3, Addendum 39) was reported for the frame being built, while the 3D read out was built a frame earlier:
  with a still camera the model jumped ~8 px whenever the band moved (268 times in 2200 frames of Leaf Storm). The worker's band offset
  now rides with the polygons (melonDS Tag3D -> swap -> render -> frame start) and hdr[27] is the one the shown 3D was drawn with:
  jumps 7.99 -> 3.20 px (elsewhere 0.73). SR_OFF3_NOW=1: old.
- Camera (user videos: the view bounced with each jump / zipline bob): vertical dead zone in plan_view - the view follows the player's
  Y only when he is > 40 px above or > 24 px below its centre, snaps on a stage change / > 160 px jump, and settles back on him at
  2 px/frame while he is not moving vertically. SR_CAM_RIGID=1: old; SR_CAM_DZU / SR_CAM_DZD: band.
- One shift per 3D list (user videos: split / shaking / doubled objects; user state: Leaf Storm swing vine doubled). Each game submits
  a frame's 3D across the end of the emulated frame (SR_MIDLIST=1 logs the polygons already in the next list at the worker's
  per-frame update: Rush Adventure 7 / 267 alternating of ~274, Colors 100-175, Rush 1 the vine). The worker's screen-space 3D shift
  (Addendum 62) was set between frames, so one list mixed two shifts. Now:
  Rush Adventure / Colors: the shift is computed by a worker callback at the first vertex / box test of each new list (melonDS
  ListStart3D; NewList3D set at the swap) from the camera that list is built with; SR_3D_NOLISTCB=1: old.
  Rush 1: the band offset (shift + Tag3D) is latched at the swap (melonDS LatchShift3D); SR_3D_NOLATCH=1: old. User state: the 3D
  rope sat 16 px above its bumper every other frame (band 96 <-> 112 as Sonic bounced) - now on the bumper; the bumper's own 2D rope
  stub still shows for 1-2 frames after a camera jump (the DS frame is mismatched there too).
  Fidelity vs the real DS (same runs): Rush Adventure x_4 0.8100 -> 0.8114, Colors 3 0.7221 -> 0.7236.
- Not the cause (kept as options): Rush 1 3D clip to engine A's screen rows (SR_R1_3DCLIP=1, no effect in tested scenes), bitmap-OBJ
  skip (0 px found in Rush 1; SR_KEEP_BMOBJ=1 keeps them).
- The user's 'Rush Adventure trouble spot' F5 state is a Rush 1 Leaf Storm state; the Rush Adventure rail case is still unreproduced.
- Open: doubled blue grind rails (Rush Adventure Haunted Ship) - lower-half sprites come from the lower workers' engine A where the main
  workers' engine B left the view empty (engine-A-only objects such as the deck railing need it); a copy offset by a few px shows
  when both have the object at different positions. Needs a reproducible case (asked the user for a state).

## Addendum 123 (m114): 2D stand-ins of 3D objects in the lower band
- User state (Rush Adventure Haunted Ship, anchor swing): the anchor doubled / split at the band seam. The DS shows 3D on one screen; a
  3D object on the other screen (engine B: the view's lower band in the main workers) is drawn as sprites (OAM B: tiles 239+, palettes
  3/5, priority 2 - anchor, masts). The lower workers render that band's real 3D, so the composite had both, offset (the stand-in is
  not perspective-projected; a close anchor differs by 20-60 px).
- Compositor (before the lower-worker sprite fill): in rows >= 192, sprite shapes (8-connected, priority > 0, not HUD) of >= 150 px
  with >= 50% of their pixels within 40 px of the band's 3D (SR_STANDIN_R) and >= 40% of their colours (4-bit RGB) present in that 3D
  nearby (SR_STANDIN_COL) are dropped; the lower-worker fill then restores sprites engine A really draws there (grind sparks).
  SR_KEEP_STANDIN=1: off. SR_STANDINLOG / SR_STANDINDUMP=frame: debug.
- User state: single anchor through the whole swing. Rush 1 Altitude Limit: no visible change (one grind spark dropped and refilled).
- Rush 1 Altitude Limit video: the white-washed boosting Sonic and the purple rectangular trail match the real DS (same frames side by
  side); propeller rotors are flat strips on the DS too. Open: laser beam at the view's top smears the HUD (asked the user for a state).

## Addendum 124 (m114): slowdown (compose cost), single-frame camera spikes
- Compose time (offline replay of recorded frames, tools/replay.py, GPU path; same pixels as before, checked bit-exact with the CPU painter
  on Altitude Limit / Rush Adventure / Colors recordings against m113):
  Altitude Limit 11.9 -> 10.0 ms/frame (p90 12.8 -> 11.1), Colors 7.1 -> 6.8, Rush Adventure 7.3 -> 7.9 (includes the new stand-in pass).
  - Compose jobs run serially by default (SR_PARALLEL_JOBS=1: the thread pool). The jobs are many small numpy calls that hold the GIL;
    on a 2-core box threads were slower (13.8 vs 12.6 ms) and the workers need those cores.
  - hud_both: cloud-bank decor connectivity by labelling only the HUD-zone pixels' box (propagation took 3.4 ms); 16-entry result cache;
    label lookup tables instead of np.isin. long_runs: counts only candidate rows. Decor bank tiling with dense ops (1 ms -> 0.3).
  - Rush 1 intro whiteness test only when enough 3D exists (0.7 ms every frame before).
  - Stand-in pass: bincount instead of nd.sum (1 ms), the 3D neighbourhood from the 3D's box on a 4x4 block grid with strided ORs
    (reshape-max took 0.4-0.8 ms).
  Worker cost (gprof, live run): ~8 ms/frame each, ARM interpreter dominated (JIT off: the PC hooks need the interpreter).
- User video (Altitude Limit): single frames showing another place / the HUD gauge mid-screen / a torn band. The game's camera target
  (0x0236AC60, used for the view) pointed at another object for one frame: (128, 9328) -> (2112, 0) at the stage-start skydive (frame 99
  of the scripted run, the user's 0:01:18). plan_view: a jump > 96 px is taken only when the next frame confirms it (SR_CAM_NOSPIKE=1:
  old; SR_CAMSPIKELOG=1 logs). Also 1-3 frames of a stage that do not test as 'stage' keep the view and the stage composite
  (SR_VIEW_NOHOLD=1: old).
- SR_GLITCHLOG=prefix (debug): logs/saves frames that disagree with the previous one shifted by the camera move.

## Addendum 125 (m115): JIT workers, Super aura
- Workers run melonDS's JIT recompiler (was off: the widescreen PC hooks lived in the interpreter loop). Hooked ARM PCs under the JIT:
  - ARMJIT_x64 CompileBlock: a hooked instruction (TraceOracle::HookHit) is compiled as an interpreter call with a PCHook thunk before it
    (all paths: BLX / cond 0xF included);
  - ARMJIT.cpp CompileBlock runs each instruction once through the interpreter while building the block: PCHook is called there too
    (without it one-time code - Rush Adventure's boot-time heap setup at 0x0207b244 / 0x0207b30c - never saw its hooks: object heap 60 KB,
    guard events);
  - a newly marked hook PC (HookMapDirty) resets the block cache before the next frame (jitSync_ before every RunFrame);
  - idle cycles are counted under the JIT too (X2 auto mode). FastMemory stays off (ExtMainRAM / MRAM9 go through the slow path).
  SR_NOJIT=1: interpreter. Linux worker: build core in melonDS/buildjit (ENABLE_JIT=ON) and link with -DJIT_ENABLED; Windows:
  windows/build_windows_zig_jit.sh.
  Worker cost (one worker, Altitude Limit Super state, 260 frames): 8.67 -> 4.93 ms/frame (Linux); Windows exe under Wine 6.3 ms.
  Memory: ~330 MB per worker (interpreter ~220 MB).
  Checks (JIT): Rush 1 z11 / z61 / z63 boss, Rush Adventure 4 / 12 / 21, Colors 3 / 13: crash 0, desync 0 (z63: 13 frames where the
  boss-arena check compares the game's camera target, x = 269484283 vs ..84, y = 0 - not the player; same with the interpreter, 31),
  fidelity unchanged (z11 0.8860 vs 0.8881, SRA 4 0.7997, Colors 3 0.6978). Rush Adventure through the Windows JIT exe under Wine:
  object heap in extended RAM (min big 976 KB), desync 0, 44.6 fps on the 2-core test box (no --check).
- Rush 1 Super (user: the gold dash did not always stay gold): the boost aura trails the player (its centre 13-22 px behind), so the
  'centred on the body' test failed on many frames. A shape that encloses the body centre, or lies >= 50% next to the body with its
  centre within 0.8 x the body radius (<= 6000 px), counts as aura too (SR_AURA_OLDCENTRE=1: old). Aura statistics by bincount
  (nd.sum / center_of_mass took ~1.8 ms): Super compose 3.0 -> 2.1 ms.

## Addendum 126 (m116): worker resync, F3 per-frame timings
- User video (Rush Adventure Coral Cave, Burning Blaze): a second, purple (not recoloured) Blaze and her fire trail in the lower half of the
  view at older positions, score pop-ups twice - the picture of a worker whose game had diverged from the others. The desync check only
  compared the three main workers; the lower (SR_A_HALF) workers were never checked.
- Resync: every frame the compositor compares each worker's player position and game camera (hdr[20:22], hdr[2:4]) with the centre
  worker's. 3 frames in a row different (at most once a second; not during level jumps / state loads) -> the centre worker saves its
  state after its next frame (touch word bit 0x100000; file SR_RESYNC_FILE, default states/resync_<pid>.mst) and the diverged workers
  load it before the following frame (bit 0x200000), so all run that frame from the same state. Console: 'resync: ...'. SR_NO_RESYNC=1: off.
  Test (SR_DESYNC_TEST=frame pushes the lower workers' player 40 px): diverged at f123, reloaded at f125, in step for the rest of the run.
  No resync in Rush 1 z61 / z63, Rush Adventure 7 / 21, Colors 3 (no false triggers).
- The SYNC log now includes the lower workers; worker logs: worker_<D>_lo.log for the lower workers (they overwrote worker_<D>.log).
- F3 overlay: fps, worst frame time, emulator wait / compose (mean and max) over the last 60 frames; while F3 is on, per-frame times are
  appended to wide/perf_log.txt (frame, emu wait, compose, draw, flip, frame time, scene).
- Not reproduced from the user's state (it starts after the video's section): the Coral Cave scripted passes (z31 / z32) never diverged.

## Addendum 127 (m117): compose cost (user perf_log), stand-in vs Super aura
- User perf_log (Altitude Limit, Super, 4001 frames): emulator wait 1.1 ms, compose 14.1 ms (p90 16.5, max 39.6), draw 2.1, frame 17.2 ms;
  778 frames > 18 ms. The compositor, not the emulation, set the frame rate.
- Native helpers (wide/native/srfast.c -> srfast.so / srfast.dll, ctypes; SR_NO_NATIVE=1: numpy): place_view_sparse per record, long_runs,
  Super aura shape selection (per-palette 4-connected components). Bit-exact with the numpy code (CPU painter, every frame of Rush 1 Super /
  Rush Adventure / Colors recordings; the Windows DLL through the packaged Python under Wine too). HUD-mask nonzero lists memoised.
  Compose (replay, this box): Rush 1 Super on rails (user state) 14.5 -> 10.9 ms, Rush Adventure 8.1, Colors 6.8 -> 6.5.
  Build: gcc -O2 -shared -fPIC -o native/srfast.so native/srfast.c -lm; Windows: x86_64-w64-mingw32-clang -O2 -shared -o native/srfast.dll.
- Stand-in removal (Addendum 123) also removed Super Sonic's boost aura when Sonic was in the lower band (gold aura next to his gold 3D model,
  same colours): a stand-in exists only in the main workers' engine B; a shape that the centre lower worker's engine A also draws there
  (>= 30% of its pixels) is a real sprite and stays (SR_STANDIN_LOW). Anchor state: unchanged (single anchor).

## Addendum 128 (m118): underwater with two live palettes on the GPU
- User perf_log (Colors Aquarium Park act 1, z51): compose ~10 ms dry, ~21-24 ms in the underwater stretches. When the two DS engines'
  underwater terrain palettes differed (344 of 2255 underwater frames in a test run: the frames around the water line, one engine's
  palette not yet swapped), the terrain fell back to the CPU path (Addendum 120 only put one live palette on the GPU).
- The GPU terrain shader takes two live palettes (upal 256 x 2; per view row 0 = dry, 1 / 2 = palette), the row assignment as the CPU path
  (later entries win). Bit-exact with the CPU painter on a recording of those frames (60 frames, llvmpipe). Compose there 26.6 -> 8.6 ms.
  SR_UW_ONEPAL=1: old rule. Rush Adventure Coral Cave water: unchanged (one palette; one frame there differs CPU vs GPU in both old and
  new code - a scene-change frame).
- SR_UWLOG=1: per frame, number of underwater row sets and whether they go to the GPU.

## Addendum 129 (m119): active-object list overflow in Altitude Limit act 2 (user crash)
- **Symptom.** Zone 6 act 2 freezes (ARM9 abort, BIOS exception loop). The user's F5 state before the crash reproduced it 23 frames after load, with all cheats and with none, JIT on and off.
- **Cause.** The game appends every object that passes the on-screen check (0x02068E58) to a 32-slot list (count byte 0x022C4DE0, slots 0x022C4DE4, append 0x02067DB4, no capacity check). SR_RANGE_MARGIN (+360 px at 0x02068EB4) lets more than 32 qualify (34 at the crash frame). The copy at 0x02067CC8 then writes entries 32-33 over the light count at 0x022C4EE8; the light loop at 0x0206A22x runs 0x67F8 times and writes `colour | index<<30` over the 104 KB object arena 0x02085000-0x0209F000.
- **Fix.** Two register-set hooks at 0x02067DC4 (index 32 -> 31, count 33 -> 32): a full list reuses its last slot. Same in every worker. SR_NO_LISTCAP=1 turns it off.
- **Check.** User state: 0 crashes, 0 desync over 700 frames (JIT and interpreter). Not run: full scans, boss arena state (resync_18792.mst).

## Addendum 130 (m121): Super is off while on a Rush 1 Zone 6 hang glider
- **Problem.** Super holds the invincibility timer (+0x3B4 = 999). On the Altitude Limit gliders the player then survived a glider shot down by an enemy, floated over the pit and could not die, which blocked the act.
- **Detection.** Grabbing a glider (zone byte 0x022C457C == 5) switches the player handler (+0x68) to 0x0234EE38; flight uses 0x0234ECCC and 0x0234EC78.
- **Change.** On the grab Super ends (invincibility and infinite-boost timers cleared, tension 1600). While the handler is one of the three, Super cannot start. After leaving the glider Super can be started again as usual (50 rings, jump + B). (m120 locked it until a death or act change; the user wanted it back after the glider sections.) SR_SUPER_GLIDER=1: old behaviour. SR_SUPERLOG=1 logs Super on, glider grab, glider left.
- **Check.** User state quick_de7215.mst, 3000 frames: Super on f48, off at the grab f59, glider left f1084, Super on again f1098. Not tested: a glider shot down by an enemy, Blaze (same player code), other zones.

## Addendum 131 (m122): a shot-down Zone 6 hang glider now ends in a pit death
- **Problem.** An enemy hit on the glider (Altitude Limit act 1, near x 855) drops Sonic/Blaze, who then land on an invisible floor about 6 px lower and cannot die; the act cannot continue. Plain game (SR_HOOKS_OFF=1) and widescreen behave identically on the user's states, so the floor is in the emulated game logic itself, not a hook.
- **Cause.** During the glider the terrain window (map struct 0x022C4534, +0x1C/+0x20/+0x24/+0x28) is a 216 x 176 strip that scrolls 16 per frame. Below it the lookup (0x02066638 / tile fn 0x020660F4) clamps to the strip's edge tile, which is solid.
- **Fix.** After a glider exit with the hurt signature (handler 0x0234A288, +0x328 == 2, +0x32C == 1) the player's terrain flag (+0x58 bit 0x1000) is set every frame until the death handler 0x02348F58 runs, a life is lost or the act changes. The game then runs its own pit death (life lost, respawn). SR_GLIDER_NOFALL=1: off. SR_SUPERLOG=1 logs "GLIDER shot down".
- **Check.** quick_b37e57.mst (a few seconds before the hit): hit at f252, death handler f320, life 2 -> 1 at f396, respawn. Normal end of the glider route (Super run from quick_de7215, 1400 frames): no trigger, Super back on at f1098, normal landing. Not run: Blaze, other zones, whether real DS hardware kills the player here (only melonDS was available).

## Addendum 132 (m123): HUD gauge drawn mid-screen; item icon stamped onto the cloud bank (from the user's video)
- **Gauge in the wrong place (video 0:20, 0:25, 0:30).** `hud_both` removed every 8-connected screen-fixed component that reaches outside the HUD zones (so a banner touching the HUD does not drag the gauge along). When a laser beam's dashes escaped `long_runs` (beam phase with runs < 24) they touched the gauge top, the whole gauge was dropped from the HUD and then placed as a world sprite, mid-screen, for a few frames. Fix: if the part outside the zones is thin (<= 4 rows) only that part is dropped (plus the line's continuation inside the zone when >= 20 px long); thick parts (banners) behave as before. SR_HUD_NOTHIN=1: old behaviour.
- **Item icon on the clouds (video 0:35).** The boost-monitor star icon touches the screen-wide cloud bank; its colours entered the bank colour set and the icon was repeated along the bank. Fix: `_bank_filter` remembers the bank palette (colours seen in plentiful amounts); decor pixels whose colour is not in it are not decor (the icon stays a single sprite). A frame whose decor is < 70% in the palette starts a new palette; no bank for 120 frames clears it. SR_NO_BANKPAL=1: off.
- **Tests.** `wide/tests/hud_synth.py` (synthetic): gauge+dashed beam 0/1212 kept before, 1200/1212 after; icon pixels in the bank 168 before, 0 after. Stage regression: Rush 1 z61, 875 frames: 0 differing frames vs m122.
- **Not fixed / not reproduced.** The "tile flicker" at 0:10-0:12, 0:16-0:18 and 0:23: the frames I could check were scrolling or normal; needs an F5 state or a closer timestamp. The Windows exe is unchanged from m122.

## Addendum 133 (m124): three frames of the tower interior during the Altitude Limit free fall (user video 0:10, state quick_dbacba.mst)
- **Symptom.** For about three frames the picture showed the Zone 6 tower interior (terrain tiles from the top-left of the level) behind Sonic, who stayed centred.
- **Cause (SR_VIEWLOG / SR_TVLOG).** The planned view jumped to (0, 0) for three frames (frames 53-55 after loading the state): the worker header held a player position of (64, 0). Sonic fell faster than the DS cameras followed, the m34 test "target is on a DS screen" (`inA`) failed, and the fallback store 0x02090B60/64 held (64, 0). The m122 camera-spike filter confirms a jump when the next frame agrees, so a 3-frame error passed it.
- **Fix (wideworker.cpp).** A valid camera target that is within 128 px of the last good position is used even when it is off the DS screens; the fallback store is used only otherwise. SR_NO_TGTNEAR=1: old behaviour.
- **Check.** quick_dbacba.mst, 140 frames: view planned (1400, 9198..9181) continuously through frames 52-55 (was (0, 0) x3); the frame-difference spikes at the three tower frames, and a second one about 70 frames later, are gone. Stage regression (Rush 1 z61, 875 frames): 0 differing frames. The first frame after loading a state is still odd (no view history).
- **Debug.** SR_SAVE_DS=dir saves the real DS screens (centre worker) of every frame.
- **Other video reports.** The 0:16-0:18 and 0:23 flickers were not looked at separately; if they were the same 3-frame view jump they should be gone.

## Addendum 134 (m125): boost gauge, lives and score popups tiled across the width after unpausing (user video, state quick_293520.mst)
- **Symptom.** For about nine frames after unpausing (and after hitting a boost ramp) pale copies of the boost gauge, "x1" lives and "500" popups appeared at two more places along the screen.
- **Cause (SR_PASSREC replay of hud_both on the recorded frames).** The cloud bank at the bottom is built from screen-fixed sprites that `hud_both` repeats across the width (decor). The gauge (white segments = bank colours) and the lives/"500" sprites touch the bank, so in the frames where the gauge was white (hud px 4437 -> 2550, decor rows from 33) they were taken for bank. Sprite palette numbers separate them: bank pixels are palette 3 without the HUD mark (0x40000000), gauge, lives and popups are palette 1 with it.
- **Fix.** (1) The bank candidate excludes HUD-marked pixels when the bank outside the zones is mostly unmarked (SR_NO_BANKMARK=1: off). (2) In the HUD corners, bank pixels are only taken at rows from the bank's top row minus 6 down (SR_NO_BANKTOP=1: off). Marked sprites that touch the bank stay HUD (gauge, lives) or centred sprites (popups).
- **Check.** Recorded frames 40-53: hud pixels 4246-4471 in every frame (was 2522-4440), decor starts at row 134 in every frame, 0 gauge pixels in the bank. Unpause frames: no copies, one "500" next to the ring. Synthetic tests still pass. Stage regression z61 idle 875 frames: about 28 pixels per frame differ (bank-coloured halo pixels around the lives icon), nothing else.
- **Debug.** SR_OAMALL=file logs every sprite of both engines each frame (file.PID per worker); SR_OAMFULL_ALL=1 makes SR_OAMFULL log every frame.

# Addendum 135 (Oct 30, 2026, build m126): native 3D renderer, Phase 1
Full description, switches, results and next steps: `PHASE1_NATIVE3D.md`. Summary:
- **melonDS GPU3D (render-side only):** `Exp3DOn` keeps every back-face-culled polygon before the DS frustum clip (clip-space vertices with
  the worker shift, colour, 12.4 texcoords, attributes, texture/palette params, viewport), swaps the list at the buffer swap, and snapshots
  list + render registers + texture/palette VRAM at the 3D render (`Exp3DSnapshot`, called from `SoftRenderer3D::RenderFrame` before the
  NoRender skip). The snapshot is held one frame: the picture rendered at line 215 is shown in the next worker frame. First version
  without the hold was one animation frame ahead of the stitched 3D.
- **Worker:** `SR_W3D_EXPORT=1` (wideplay sets it on the centre upper worker when `SR_NATIVE_SCALE` / `SR_WIDE3D` is set): `hdr[30]` bit 2,
  then state, changed 4 KB VRAM blocks and polygons after the record.
- **`native/native3d.cpp`:** OpenGL 3.3 + texture barrier renderer, own context (EGL / WGL). DS texture formats decoded in the shader; DS
  blend, polygon IDs, shadows, edge marking, fog; output in the capture format at S x; `n3d_hires` builds the S x frame from the 1x picture,
  the 1x picture without 3D, a per-pixel mask and the native 3D (Super/Blaze recolour as a 64^3 lookup).
- **wideplay:** native layer replaces the stitched 3D after the lower-band merge (`SR_NATIVE_CMPONLY=1` keeps the stitched one); paint
  wrapped in `paint_()` and called twice more for the hi-res masks; window logical size S x; `--out` + `SR_OUT_HIRES=1` saves S x frames.
- **Bugs found while building:** texture coordinates divided by 16 twice (colours wrong); the Super code's `n3_` label count shadowed the
  module alias (renamed `N3MOD_`); the hi-res recolour mask from changed 1x pixels missed interior/quill-tip pixels (now the player blob + 6 px).
- **Checks:** default path pixel-identical (Rush 1 z11); 0 desync with export on (352 frames, Super); coverage overlap native vs stitched:
  Rush 1 0.80, SRA 0.985 (3D in the side area from the centre list), Colors 0.80 (differences: DS anti-aliased rim, 1-step lighting).
- **Not built:** Windows `wideworker.exe` and `native3d.dll` (no toolchain reachable in this session). Script lines added.

# Addendum 136 (Oct 30, 2026, build m126): boss arenas on the native 3D, Windows build, 3D resolution option
- **Rush 1 and Rush Adventure boss arenas** (`compose_boss`, 342x192 arena doubled to 16:9): the centre worker's list is drawn for the whole
  arena at 2 S (S = `SR_NATIVE_SCALE`; 4 -> 2736x1536) and replaces the stitched 3D (1x layer point-sampled from it). The arena painter is
  wrapped in `bpaint_()` and run twice more (no 3D / opaque probe 3D) for the hi-res masks. Super / Burning Blaze use the whole-layer recolour
  as a lookup (`set_lut(..., wide=False)`) on the 3D grown by 6 px. Alternate-phase frames (display capture) keep returning `_boss_last`
  and the matching hi-res frame stays. Paused frames (boss panel overlay) are 1x. `SR_NATIVE_NOBOSS=1` keeps the old arena 3D.
  - Rush 1 Leaf Storm boss: the whole arena (sky, ground, rings, boss, Sonic) is 3D. Coverage native vs stitched 1.000 over 30 frames.
  - Rush Adventure z1boss: 0.995 over 30 frames.
  - The scrambled HUD blocks seen at the very start of the Rush Adventure arena are the same with the stitched 3D (pre-existing at that frame).
- **Colors boss arenas: not converted.** They use their own compositor (each worker's finished DS screens side by side). The exported list
  matches the worker's captured 3D layer pixel for pixel, but the game shows that 3D through display capture: the boss close-up is captured
  and displayed as a VRAM bitmap / bitmap sprites, moved and on the other screen. Converting them needs the capture + bitmap display done at
  full resolution (track DISPCAPCNT source/destination banks and the VRAM display / bitmap OBJ that shows them, and draw the native capture
  in their place). Until then Colors arenas show the old picture (1x, upscaled in the S x window).
- **Screen-wide backdrop quads** (Colors arenas, BackdropUnshift): exported with flag 64 and repeated every 256 px across the view.
- **3D resolution option:** F1 menu row "3D resolution (next start)": Off / Native 2x / 3x / 4x (settings.json `native3d`). Env
  `SR_NATIVE_SCALE` still wins.
- **Fallback:** any renderer error (no OpenGL 3.3, driver problem) prints "native 3D disabled for this session" and the normal 3D is used.
- **Windows build:** llvm-mingw 20241217 (ucrt) from the GitHub release (pip/npm/apt were refused in this session; github.com was reachable),
  linked as /opt/zigmingw/bin so `windows/build_windows_zig_jit.sh` works unchanged. `wideworker.exe`, `SonicRushWide.exe`, `native3d.dll`
  import only Windows system DLLs (+ OPENGL32). Not run here (no Windows / Wine).
- **Checks:** default path pixel-identical (Rush 1 z11, after all changes); settings-file activation works; stage and arena hi-res replays.

# Addendum 137 (Oct 30, 2026, build m127): m126 black levels fixed, Rush Adventure boss HUD (JIT), arenas at full resolution in both screen modes
- **m126 black levels at 4x (user video):** native3d made its own GL context current and never gave the compositor's (moderngl) context back,
  so every GPU paint after the first native call drew nothing: black level art, only the CPU-drawn HUD, plus an upside-down HUD copy read
  back from the renderer's buffer. The Linux VM had no moderngl, so tests used the CPU painter and missed it. Fix (native3d.cpp): every API
  call saves the caller's current context and restores it on exit (`CtxGuard`; WGL and EGL; also the first `n3d_init`). Checked with a
  test program that owns a GL context, calls the renderer and draws again: m126 renderer -> caller context lost, draws black; m127 -> kept.
- **Scrambled HUD / missing READY-GO at the Rush Adventure boss start:** in the centre worker's real DS picture, so not the compositor. Not
  the extended heap (SR_SRA_EXTHEAP=0 same), not stale JIT code (block cache flushed every frame: same). JIT block size decides it: 1 =
  identical to the interpreter (correct HUD, READY, GO, same timeline), 8/16 = worse (corrupted captured screen), 32 (default) = scrambled
  HUD. The arenas swap VRAM banks and capture every frame; the game's VBlank-time copies depend on instruction-exact timing, which the JIT
  only keeps at block size 1. Fix (wideworker): while the stage tag holds "boss" in Rush Adventure or Colors, the JIT runs with block size 1
  (`gArenaJit1`; SR_NO_ARENA_JIT1=1 old). Measured 42 fps vs 35 for the interpreter and 48 for block 32 on the same run (this VM).
  `SR_JIT_LOADGUARD=N` (interpreter for N frames after a stage tag change, default off) and `SR_JIT_RESET_EVERY=N` are kept as debug options.
- **Arenas at full resolution in both screen modes (`screen_hires`, wideplay):** for each finished DS screen (two-screen view: each 256x192
  screen; Colors 16:9 arenas: each 683x192 row of the stitched screens), the exported list of the current or previous frame (display
  capture shows the older one) that matches the screen's opaque 3D best is drawn at S x. Background under translucent 3D is solved from the
  screen pixel (S = 3D a/31 + bg (31-a)/31), under opaque 3D it is the nearest solved one; mismatching opaque areas of 3x3 px or more stay
  1x (sprites, banners, HUD), 1-2 px speckles (DS rounding) are drawn native. Window: the two screens are shown side by side from the S x
  pair. Per screen the expected list is tried first (alternation), and a match >= 0.8 stops the search.
  - Rush Adventure two-screen arena: lower screen matches 0.96 (list alternates 0 / -1 every frame), upper 0.56 (banner, dithered capture);
    boss sharp at 4x, READY banner kept.
  - Colors (two-screen): the boss intro top screen matches 0.53-0.55 (live 3D over a 2D star field; the stars are recovered under the
    translucent edges). The scripted runs never reach the fight itself (the intro waits), so in-fight Colors arenas (both modes) are untested.
- **Colors boss intro frozen screens (SR_CAPLOG):** right after the level-select jump the game captures 4 frames, then shows VRAM C
  (engine A display mode 2) while the intro runs: both screens are static for a while; same with hooks off (game behaviour).
- **Debug:** SR_CAPLOG=1 (per frame: POWCNT, DISPCAPCNT, capture of this frame `fcap` = TraceOracle::FrameCapCnt latched at line 0, VRAMCNT,
  both engines' DISPCNT/BGCNT/affine/scroll), SR_SCREENLOG=1 (screen_hires choice and match), SR_JITLOG=1.
- **Checks:** default path pixel-identical (Rush 1 z11); live 4x runs: Rush 1 z11 stage, Rush Adventure two-screen arena (hi-res frames saved).
- **Performance (user: bosses at inconsistent speed at high resolution):** not addressed yet. Arena frames paint 3 times on the CPU
  (compose_boss) or render 2-4 lists per frame (screen_hires) and read the S x frame back to Python; next: present on the GPU directly.

# Addendum 138 (Oct 30, 2026, build m128): native 3D in every area (menus, cutscenes, title, results, special stages)
- `Compositor.compose` is now a wrapper around the old body (`_compose`). When the frame is the two DS screens as they are (every
  non-stage, non-arena path: menus, hub, cutscenes, title, results, special stages, loading) and no full-resolution frame was made, both
  screens go through `screen_hires` (Addendum 137) with the recent exported lists. Screens without matching 3D stay 1x. Boss alternate-phase
  frames keep their last hi-res frame (identity check, no reset in the wrapper). `SR_NATIVE_NOSCREEN=1` turns per-screen hi-res off.
- Checked: Rush Adventure boot -> intro cutscene (boat on the ocean), title, hub: 19 of 23 saved frames got a full-resolution picture
  (SR_SCREENLOG: top screen 1742 frames, bottom 419); default path pixel-identical (Rush 1 z11).
- Speed: per-screen matching renders up to 2 lists per screen at S x and reads the frame back to Python (4.6 fps on this CPU-only VM at 4x;
  not representative, but the cost is real). See the performance plan in PHASE1_NATIVE3D.md.

# Addendum 139 (Oct 30, 2026, build m129): performance pass 1 (user F3: 26-50 fps at 2x-4x, levels and arenas)
- **One paint instead of three (levels):** the GPU painter's shader has a second mode (`umode` 1) that mixes the same uploaded layers
  without 3D and writes, in alpha, whether an opaque 3D pixel would be the top layer; `GPUPaint.under()` = one extra draw + readback on the
  textures already uploaded, replacing the "no 3D" and "probe 3D" paints (each a full upload + readback). CPU painter: `paint_layers_under`
  (one pass). Checked against the old two-paint method (`SR_N3_CHECK=1`): identical on Rush 1 (18 frames), Rush Adventure and Colors stages
  (38 frames each). The GPU shaders were compile-checked in this VM's GL driver (`n3d_check_shader`, test aid); moderngl itself could not
  be installed here, so the GPU paint path is not run. `SR_N3_OLDPROBE=1` restores the old method.
- **Boss arenas (compose_boss):** the CPU arena painter builds the picture without 3D and the visibility mask in the same pass (was 3
  paints). Identical to the old method on the Rush 1 and Rush Adventure arena recordings (30 frames each).
- **Frame to the window:** the full-resolution pass now writes rows top-down and reads back 4-byte BGRA (the window's layout): no row flip
  loop, no RGB conversion, and pygame wraps the array directly (`frombuffer(..., 'BGRA')`, no `tobytes()` copy). This also fixes a one-row
  (4K) downward offset of every full-resolution frame since m126 (off-by-one in the old row flip).
- **perf_log.txt:** each line ends with `n3=` (ms in native 3D calls incl. readbacks, part of compose) and `xS` (scale).
- Not done yet (next): drawing the full-resolution frame straight to an OpenGL window (no readback / SDL upload), asynchronous readback,
  skipping 3D in the side/lower workers.

# Addendum 140 (Oct 30, 2026, build m130): performance pass 2 - full-resolution frames straight to an OpenGL window
- **Direct window (default when 3D resolution is 2x-4x):** the game window is an OpenGL 3.3 core window (pygame OPENGL). `n3d_share_current`
  (window thread) registers the window's context; the renderer rebuilds its own context sharing objects with it (`ensure_ctx`, also after
  F11 / VSync / filter changes re-create the window). Level and arena frames (`hires(..., gpu_only=True)`) stay on the GPU in one of 3
  frame textures; GPU fences order the compose thread (producer) and the window thread (consumer); a lock guards fences and rebuilds.
  At the flip the window thread draws the latest texture into the window (aspect kept, centred), then the overlay: menus, F3 text and
  messages are drawn by the old code into a transparent logical-size Surface whose non-empty part (`get_bounding_rect`) is uploaded and
  alpha-blended. Two-screen views, menus and cutscenes (screen_hires, readback) and 1x frames are uploaded as one texture each.
  Removed per 4K frame: the readback (16 MB), the pygame surface copy and SDL's texture upload.
- **Fallbacks:** sharing fails or the window cannot be made -> the SDL path as before (message in the console). F1 row "Display path
  (next start)": Direct OpenGL / Compatible (SDL). Crash safety: settings `direct_gl_pending` is set before a direct start and cleared after
  300 presented frames; a start that never got there switches the next start to the compatible path. `SR_DIRECT_GL=0` forces SDL.
- **Mouse / stylus:** window pixels are mapped back to the logical picture (`_mouse_pos`).
- **Tests (no display in this VM, pygame not installed):** C test with a stand-in window context and framebuffer: the renderer rebuilds
  shared, presented frames equal the renderer's readback over 7 frames (all 3 buffers, fences), the caller's context stays current, RGB /
  RGBA overlay blending correct (ptest). Python test: `hires(gpu_only=True)` -> GPUFrame, `shared()`, presented window pixels equal the
  frame (EGL stand-in window from ctypes). The pygame window calls (OPENGL set_mode, gl_set_attribute, get_window_size, get_bounding_rect,
  image.tobytes) follow the pygame-ce 2.5.8 API but were not run here. Compatible path: pixel-identical default frames (Rush 1 z11).
- Not done: asynchronous readback for the compatible path; skipping 3D in the side/lower workers (worker wait is ~1 ms on the user's PC).

# Addendum 141 (Oct 30, 2026, build m131): direct OpenGL window showed black (user: menus and levels)
- **Cause:** the window drew with a shader program that belonged to the renderer's context: (1) before the renderer had started (title,
  menus) it did not exist yet, so nothing was drawn; (2) if the driver did not share the two contexts, the program meant nothing in the
  window's context, so read-back frames (the fallback) were not drawn either. The m130 test only covered "renderer running and shared".
- **Fix (native3d.cpp):** presenting is self-contained in the window's context: `n3d_share_current` loads the GL functions from the window's
  context, and the window compiles its own present program, vertex array and texture (`win_prepare`). Full-resolution frames stay on the
  GPU only when sharing is confirmed (`n3d_shared`); otherwise they are read back and drawn as pictures. The renderer's hidden window now
  uses the game window's pixel format (sharing between contexts is most reliable on the same format). `n3d_present_begin` re-asserts the
  game window's context before drawing.
- **Tests:** C test (stand-in window context): picture drawn before the renderer starts; shared case: 7 frames identical to the renderer's
  readback; unshared case (`N3D_NOSHARE=1` test aid): present_hi refuses, pictures drawn identical. Python test: GPUFrame + present equal the
  frame, also after releasing the window context (re-asserted). An edit in this round briefly commented out the EGL `gShared` assignment;
  caught by the test, not shipped.
- **Diagnostics:** `wide/direct_gl_log.txt` (and the console): window GL renderer/version, sharing, GL error, at start and frames 1/60/300.
  If the window cannot draw at all, the next start uses the compatible path automatically.

# Addendum 142 (Oct 30, 2026, build m132): user 4x benchmark (direct window) - no readback stall in levels and arenas
- **User video (m131, 4x, direct OpenGL):** menus and levels draw. Levels 26-30 fps: emulator wait < 1 ms, compose 30-35 ms (max 38-39),
  draw ~1.5 ms, flip ~16 ms (VSync wait, overlapped with compose on its own thread) -> compose sets the frame rate. Menu screen 44.8 fps.
  The second, lighter Sonic seen while boosting on the vine is the game's own translucent boost afterimage, not a doubled model.
- **Change:** at 2x-4x the stage and arena passes no longer read the native 3D back at 1x (`render(..., flags=2)`): the GPU draws the
  native list in the background and the full-resolution pass picks it up; the compose logic keeps the workers' stitched 1x 3D layer (the
  same list, drawn by the DS rasteriser at the same place - what compose used before native 3D). Removes one CPU/GPU synchronisation and
  readback per frame. Output vs the m131 path: Super frame 29 of 4.2 M pixels differ, boss arena 0. Compose on this VM (software GL)
  180 -> 150 ms. `SR_N3_SYNC=1` restores the m131 behaviour; native 1x mode (scale 1) unchanged.
- **perf_log.txt:** with F3 on, each line now also ends with the display path (direct / sdl) and the compose sections of that frame
  (`| name=ms ...`, sections over 0.3 ms; same names as SR_SECT), so the next log shows where compose spends its time.

# Addendum 143 (Oct 30, 2026, build m133): user perf logs (Rush 1 4x, Rush Adventure 2x) - Super, readback stall, menu matching
- **User logs (m132, F3 on):** every session ran on the SDL display path, not the direct window. Rush 1 Leaf Storm 4x 37.6 fps (compose
  20.7 ms: native-hires 6.5, paint 4.0, pj-d3fix 2.7); first boss 4x 55 fps; Rush Adventure 2x levels 44-53 fps (compose 16 ms normal,
  20 ms as Super); arenas 55-60 fps. Super frames: +3.3 ms in pj-d3fix (the native Super masks) and +1.3 ms in super. Menu/cutscene scenes
  with exported 3D: up to 15 ms of native 3D calls per frame at 2x.
- **Super (wideplay):** the native recolour/drop masks were grown with full-view dilations (6 + 1 steps over 683x384); now on the changed
  pixels' box only (`_dilate_box`, same result, checked on 200 random masks). VM: 9.7 -> 2.0 ms per Super frame.
- **Mask building:** `(a != b).any(2)` on the 1x pictures (3 channels) replaced by a channel xor (`_rgb_same`): 4.5 -> 0.5 ms on the VM.
  Same for the arena path and screen_hires' match test.
- **SDL path readback (native3d.cpp `n3d_hires_async`):** the full-resolution frame is read into one of 3 pixel-pack buffers without
  waiting and handed over one compose later (mapped, no copy). Removes the CPU/GPU stall of the synchronous 4-16 MB readback; one frame of
  display latency on the SDL path only. Frames identical to the synchronous ones shifted by one (3 frames, 0 px). `SR_HI_SYNC=1` restores it.
- **screen_hires (menus, cutscenes, two-screen arenas):** a screen that matches no exported list (3D list exported, screen shows something
  else) was retried every frame (2 renders + readbacks per screen). After 3 misses in a row it now skips 1, 2, 4 ... up to 15 frames between
  tries; single misses never skip (capture arenas alternate lists). Paused Colors arena replay: compose 91 -> 9.5 ms on the VM.
- **Direct window:** an automatic fall-back to the SDL path (start not finished, or the window could not draw) is now tied to the build that
  made it; a new build tries the direct window once more. The start counts as finished after 1 s of frames (was 5 s: closing the game
  early switched the path off for good). The F3 line ends with the path in use and, on SDL, why the direct window was not used.
- **Checks:** Rush 1 z11, Rush 1 Super, Rush Adventure stage: 1x and 2x frames identical to m132 (12 frames, 0 px). Renderer
  presentation tests pass (shared window context, re-assert).

# Addendum 144 (Oct 30, 2026, build m134): user m133 logs - the direct window was the slow path (boss arena 27 fps)
- **User logs (m133, 4x):** SDL path, Leaf Storm: 53 fps (compose 12.9 ms; was 37.6 fps in m132). Direct OpenGL window, same stage:
  29-37 fps with the native 3D calls taking 9-12 ms per frame (`native3d` section; under 1 ms on SDL); first boss arena (direct): 26.6 fps,
  native 3D calls 44 ms per frame; menu screens with 3D: 35-50 ms. Same work, so the time was waiting, not drawing.
- **Cause (most likely, from the timings):** compose runs on its own thread (Addendum 61) and its renderer context shares objects with the
  game window's context, which the main thread uses to present and then waits for VSync in SwapBuffers. The renderer's GL calls on the
  compose thread stalled behind that wait (roughly one VSync interval per call batch: 10-12 ms per frame, more in arenas and menus that
  make several calls per frame).
- **Change (native3d.cpp, native3d.py, wideplay.py):** "own" presentation on Windows. The renderer's own context is made current on the
  game window's DC (same pixel format, Addendum 141) on the compose thread, draws the frame textures and the overlay, swaps, and gives the
  thread its moderngl context back (`n3d_present_own_begin/_end`). The presentation job is queued on the compose thread after the running
  compose, so GL is used by one thread only and nothing is shared across threads. The main thread captures the overlay pixels (F3 text,
  menus) and handles events; it no longer calls `pygame.display.flip()` on this path. VSync is set on the renderer's context
  (`wglSwapIntervalEXT`). If own presentation is refused, the session goes back to the window-context path (logged in direct_gl_log.txt).
  `SR_DGL_OWN=0` forces the old path.
- **perf_log:** on the own path the `flip` column is the presentation job's time (including the VSync wait) on the compose thread.
- **Tests:** Windows-only code: compiles (llvm-mingw); not runnable here (no Windows/GPU). Python logic tested with a stand-in pygame and
  renderer: frames presented on the compose thread, no window flip, refusal falls back to the window context the same frame. Renderer
  window tests (Linux, window-context path) pass.

# Addendum 145 (Oct 30, 2026): Phase 2 started - one emulator, natively rendered wide view (user: top priority)
- See PHASE2_SINGLE_EMULATOR.md. Rush 1 Leaf Storm, all six workers dumped at frames 1500/2500: OBJ VRAM A/B, OBJ palettes and DTCM
  identical across views; main RAM differs only in screen-position records and the shadow OAM buffers. The centre worker already holds
  every sprite tile the side views show.
- OAM builder located (engine A 0x02032960-0x02032C3C, clip at 0x02032A04 / 0x02032A1C, slot allocator 0x02036BFC, attr writes
  0x02032B68 / B88 / BDC). Worker: `SR_RAMDUMP_VRAM=1` adds OBJ VRAM/OAM/palette dumps. Tool: tools/llvmdis.sh.

# Addendum 146 (Oct 30, 2026, build m135): Phase 2 prototype - Rush 1 stages from ONE emulator (experimental)
- Details in PHASE2_SINGLE_EMULATOR.md ("Prototype 1"). Both Rush 1 OAM builders hooked (native callbacks, TraceOracle::SetPcCallback):
  clip widened to the 16:9 view, every entry recorded with its full position; both engines' sprite cameras at the view's top-left.
- Sprite layer vs the six-worker build (same input): Leaf Storm frames 2402-2419 identical (IoU 1.000, same colours), 5202-5211 IoU 0.997.
- Whole frames, single emulator (SR_SOLO=1, sprite lag 2) vs six workers: 131-158 of 262,272 pixels differ (0.05 %), frames 2402-2418;
  the rest is the 3D model's rim (native vs stitched 3D). 2x native resolution works in this mode; Rush 1's first boss arena draws.
- F1 "Engine (next start)": Six emulators / Single emulator (experimental). Rush 1 only (other games fall back to six emulators).
- New: native2d.py (sprite block reader + drawer), workerlib hdr[30] bit 3, tools/p2 (p2read, p2cmp, solocmp), tools/llvmdis.sh.

# Addendum 147 (Oct 30, 2026, build m136): single-emulator fixes - sprite flicker, rotated sprites, overlay cost
- **User (m135 single emulator):** many sprites flicker; the boost aura around Sonic is distorted at some angles on slopes. Perf log:
  the Python sprite drawer cost 3 ms (SDL) to 13 ms (direct window, 4x) per frame; the direct window was slower than SDL again.
- **Flicker:** the game sometimes builds its sprite list across two emulated frames (lag frames). The capture cut lists at the frame
  end, so such frames had half a list and the next one and a half (e.g. 38, 25, 51, 38 entries). Lists are now cut where the game
  starts a new one (the shadow-OAM slot pointer goes back), and only completed lists are sent. Count dips over 3000 frames: 1135 -> 4.
  Sprite lag retuned to 1 (frames 2402-2418 and 5202-5211 vs six workers: same 0.05-0.1 % as before).
- **Rotated (affine) sprites:** drawn unrotated before. Their 2x2 matrices are read from the engine's OAM (the game's manager flushes
  its parameter table there) and the sprites are drawn with the DS's rotation/scaling and double-size rules.
- **Sprite drawing in C** (`sr_draw_sprites` in native/srfast.c, numpy fallback): bit-identical to the numpy version on 60 random
  sprites (normal, affine, 4/8 bpp, 1D/2D mapping, both engines).
- **Direct window overlay:** each frame scanned the whole overlay surface (16 MB at 4x) for drawn pixels on the window thread, holding
  Python's lock while compose ran. The drawn rectangles (F3 line) are now tracked; menus still scan. Also fixed: with nothing drawn
  on the overlay (F3 off) the m134/m135 own-context presentation raised an error for every frame.

# Addendum 148 (Oct 30, 2026, build m137): single emulator for Rush Adventure and Colors (experimental)
- User: start the single-emulator engine for Rush Adventure and Colors too. Rush Recomp (user's attachment, Rush 1 static recomp work in
  progress): reviewed; its symbol table confirms the world->screen routine (0x0206B84C, our 0x0206B898 hook) and is a useful naming
  reference for Rush 1; not used directly.
- Details in PHASE2_SINGLE_EMULATOR.md ("Rush Adventure and Colors"). VRAM identical across views in both games (as Rush 1).

# Addendum 149 (Oct 30, 2026, build m138): single emulator - sprite graphics corrupted over time (user: distorted / invisible sprites)
- **User (m137, 2x):** sprite objects distorted in Rush 1 and Rush Adventure, invisible in Colors (single-emulator engine).
- **Cause:** the sprite graphics (OBJ VRAM) copy was one shared buffer. Compose swapped an older copy into it to draw the delayed sprite
  list while the main thread wrote the next frame's changed blocks into it; in m137 the swap-back was also cut off by an edit (a comment
  swallowed the statement). Blocks are only sent when they change, so every lost block stayed wrong: tiles garbled more and more.
- **Fix:** each received sprite block carries its own copy of the graphics (native2d.read_block), and the drawer reads that copy; no
  shared buffer is touched by compose. The native 3D block likewise keeps a texture/palette snapshot per change (it shared one buffer
  with the renderer in the same way).
- **Checks (single emulator vs six workers):** Rush Adventure 2582-2590: 1.3 % -> 0.22 % of pixels differ; Colors 1302-1310: 0.20 %;
  Rush 1 at 2x after 5200 frames: 0.12 %.

# Addendum 150 (Oct 30, 2026, build m139): single emulator - Rush 1 monitors and shatter debris
- **User (m138):** in Rush 1 the monitors' sprites are missing, and the flying debris of shattered objects (Leaf Storm tree roots)
  stays invisible.
- **Cause:** Rush 1 still used the first prototype's view-left camera, which put screen-fixed sprites at the view's left edge, so
  sprites matching the HUD rule (priority 0, palette 1) were skipped altogether. Monitors and the debris use that palette/priority.
- **Fix:** Rush 1 moved to the centre-camera scheme of Rush Adventure / Colors (`p2Profile("ASC")`): the centre worker's own sprite
  cameras, every screen test widened to the view around them (both 20.12 and integer cell builders, plus the two particle builders
  0x0206AE60 / 0x0206B5F0), engine read from the builder struct (+0). HUD-rule sprites are drawn and marked; only the copies where the
  HUD sits are removed (as the six-worker build does). New generic options: tests on 20.12 values and tests whose register is used
  afterwards (saved and put back).
- **Checks:** Leaf Storm frames 2402-2418 unchanged vs six workers (0.05 %); a monitor broken at frame ~1863: monitor base, puff and
  pieces drawn in both builds.

# Addendum 151 (Oct 30, 2026, build m140): single emulator - Colors rings at the far edges; Super Sonic's eyes; speed-ups
- **User (m139):** keep fixing the far-edge objects so the single-emulator view is filled to the edges; optimizations; in Sonic Rush,
  Super Sonic's eyes should be red (still green).
- **Colors rings at the view's edges (single emulator):** rings near the left / right edges were missing. Cause: Colors draws them with
  a third cell builder (0x0205C5xx-0x0205C970: one pass per screen with per-screen offsets, affine; x/y kept on the stack), whose own
  entry clip (0x0205C728 / 0x0205C73C, "x + w < w + 256") was not widened, so the game never built their OAM entries outside the DS
  screen. Now hooked like the other builders (XR / YR widened to the view, engine from r9; slot 0x0205C82C with x/y read from the stack).
  The stack is in DTCM, which the bus read used so far does not see: new direct DTCM read (also fixes the Rush 1 affine-group lookup).
  The earlier suspect (engine-B affine parameters 512) was the bottom-screen menu sprites, which the Colors view drops anyway.
  Check vs six workers, Tropical Resort 1302-1310: 0.13 % of pixels differ (was 0.22 %); the rings at x 500-535 now match. The rest is
  Sonic's 3D rim.
- **Other edges checked:** Rush 1 Leaf Storm 2402-2418 (0.05 %) and the shatter moment 1861-1869 (0.1-0.7 %: debris timing near Sonic);
  Rush Adventure demo play 2582-2590 (0.22-0.3 %: banner letters, confetti). No missing edge objects found there.
- **Super Sonic's eyes (Rush 1):** the eye rule (green -> red, player pixels only) required green clearly above blue; Rush 1's eyes are
  teal (24,197,180) at 1x and cyan-green (52,255,255) in the full-resolution 3D. Both now turn red (stages; the full-resolution lookup
  uses the same rule). Boss arenas recolour the whole 3D layer and keep the old rule (the bosses have green parts).
- **Speed:** the single emulator's sprite-graphics export read 96 x 4 KB through the bus each frame (98,304 calls); it now copies the
  mapped VRAM banks directly (identical output). The solo HUD-copy removal box search (8 dilations + labelling per frame) runs on 4 px
  tiles: 1.9 -> 0.9 ms per frame. Linux: the helper library no longer tries the Windows DLL first.

# Addendum 152 (Oct 30, 2026, build m141): Rush 1 final boss / Altitude Limit backdrops, Colors boss speed, Rush Adventure Super and sprites
- **User (m140):** (1) Rush 1 final boss: black bars beside the backdrop; (2) Altitude Limit's cloud layer shows mid-screen and never
  covers the bottom; (3) perf logs: Colors Wisp powers and bosses slow, Rush Adventure better; (4) Rush Adventure bosses: Super ends at
  random (e.g. when looking up); (5) Rush Adventure levels: many invisible sprites, some distorted chunks.
- **Rush 1 final boss (single-emulator engine):** the space backdrop was stitched from the six workers' engine-A pictures; with one
  emulator only the centre 256 px existed (black sides). The sides now come from the backdrop's BG map (BG1 256 / 512 px, wrapping as
  the DS draws it; a 512 px map's unseen half repeats the screen until it scrolls into view). Not reachable here without a state (checked
  on another arena with SR_RF_FORCE=1).
- **Altitude Limit cloud layer:** the joined picture (sky + cloud tops, filler cut, cloud field) was placed by the view's height in the
  stage, unrelated to what the DS shows. Now each DS screen's offset (picture row - world row, from its BG1 scroll) is used, blended
  between the two screens' centres by the view's centre: the cloud field sits where the bottom DS screen shows it and fills the view's
  bottom; past the picture its last 64 rows repeat. SR_Z6_OLD=1: old placement.
- **Perf logs:** Colors boss arenas (two-screen view at 2x) 61 % of frames over 20 ms; compose 17-22 ms, the native 3D (n3) 10-15 ms of
  it: each DS screen re-rendered every candidate 3D list with a GPU readback to find the matching one (2.8 renders per screen). Each
  list's 1x render is now kept and reused (one render + readback per list), the final render needs no readback, and the background
  recovery / speckle filter run on the 3D's bounding box only. Local (software GL): compose 77 -> 50 ms, renders 4879 -> 2135; output
  identical (30 frames compared). Colors stages: 5 % of frames over 20 ms (Wisp moments: native 3D 4.8 ms vs 2.3); Rush 1 fine.
- **Rush Adventure Super in bosses:** Super ended as soon as the player struct was not found for one frame: the search matches the
  player task by its update routine, which changes with some states, and also required x > 0 (arena coordinates can be negative). The
  last found player struct is now kept while a task still owns it, Super's own check drops the x test, and it ends only after 30 frames
  without a player. Not reproduced here (the boss needs a save state); SR_SUPERLOG=1 logs why Super ends.
- **Rush Adventure invisible / distorted sprites (single-emulator engine):** three causes found and fixed:
  - two more cell builders (objects drawn on both screens with per-screen offsets, integer 0x02081Axx and affine 0x020823xx, the same
    kind Colors' rings used) had no hooks: their sprites off the DS screen were never built. Hooked; the bottom-screen copy is skipped.
  - screen-fixed UI drawn by other routines (tutorial dialog box, menus) was never captured. Every slot the allocator hands out is now
    recorded; the ones no builder hook claimed are added at their DS place. Rush Adventure tutorial vs six workers: 6-8 % -> 2.5 %.
  - more than 128 sprites per engine (the whole view's) made the allocator return a dummy slot and the builders stop for the frame. The
    single-emulator worker now hands out extra slots in 64 KB of extra RAM (captured only; the DS's own sprite list is unchanged).
    Checked by forcing the limit to 8 (SR_P2_OVTEST=8): world sprites unchanged. Colors gets the same (allocator 0x020552D8).
  - Paused, the game builds only the pause menu's sprites: the last stage list now stays under it (stage sprites vanished while paused).
- Checks: Rush 1 Leaf Storm 0.05 %, Rush Adventure demo 0.22-0.3 %, Colors 0.13 % (unchanged).

# Addendum 153 (Oct 30, 2026, build m142): the HUD's old place no longer cuts sprites; Altitude Limit cloud bank; Colors boss arenas
- **User (m141):** the HUD's original place still shows as an invisible block over the sprite layer (all three games); the cloud line in
  Altitude Limit is still in the wrong place (video: a cloud band mid-view, above the rail, with Sonic behind it; also a ghost of the
  lives icon); Colors bosses still slow, especially with Super; Colors' view may look horizontally squeezed.
- **HUD place (single-emulator engine, all three games):** compose removes the HUD's copy at its DS place (the HUD is drawn in the view's
  corners from the real DS screen). The single pass's sprite layer has the DS HUD drawn over the world sprites there, so the removal cut
  a HUD-shaped hole into anything passing behind it. Now a second layer is drawn without the HUD's own entries (HUD-class entries centred
  in a HUD element's box) and the removed pixels take their values from it. Checked by injecting a world sprite under Rush 1's gauge:
  m141 cut it into the gauge's shape, m142 draws it whole. Remaining HUD-class pixels there (Colors' rule also matches some world
  sprites) are removed as before. SR_SOLO_HOLES=1: old behaviour. (The six-emulator build fills these holes from the lower workers in
  Rush 1 only.)
- **Altitude Limit cloud bank:** the bank is screen-fixed foreground decoration drawn along the DS screen's bottom. With one emulator it
  was never recognised (the test compares passes) and the widened pass even built it across the whole width at its DS screen rows: the
  band floated mid-view. It is now found by its shape (touches both screen edges, fills the bottom rows; full-width rows = Water Palace
  surface strips), every sprite pixel with the bank's exact values is removed (both engines) and the bank is drawn along the view's
  bottom as in the six-emulator build. Rush 1 audit (solo vs six, 8 stages x 12 frames): Altitude Limit 15 % -> 0.3-1.2 % of pixels
  differ; the other zones 0.05-1.5 % (Sonic's 3D outline, particle timing).
- **Colors boss arenas:** the match of each screen against the 3D lists is scored on a third of the opaque pixels; full arrays only for
  the chosen list. With Super the cost per frame is the same as without (measured locally: the GPU renders dominate; the user's log:
  z1boss 19 % of frames over 20 ms, was 61 %; z2boss 51 %). Further work needed (matching in C / on the GPU).
- **Colors proportions:** measured against the DS screen in the same frame: terrain, sprites and 3D in the wide view have exactly the DS's
  pixel proportions (the DS's own art is drawn with the game's 0.75 horizontal squeeze, pa = 340/256). Nothing is stretched by the build.

# Addendum 154 (Oct 30, 2026, build m143): HUD holes closed in the six-emulator engine too (all three games)
- **User (m142):** make sure the HUD hole is patched in all three games.
- m142 closed it in the single-emulator engine only. In the six-emulator engine the hole came from the centre worker's own capture: the
  DS draws the HUD over the world sprites, so removing the HUD's copy at its DS place left nothing there (Rush 1 refilled it from the
  lower workers, engine A only; Rush Adventure and Colors never).
- **Fix:** the centre worker's 2D renderer draws each sprite line a second time without HUD-class sprites (the game's HUD rule, the same
  one the side workers use to hide the HUD) and sends that layer with the frame (hdr[30] bit 4, sparse; SR_CAP_NOHUD, set by wideplay for
  the centre worker; SR_NO_NOHUD=1: off). Where compose removes the HUD's copy (both engines), the pixels now come from that layer; the
  boss-arena view of Rush 1 / Rush Adventure / Colors (16:9 arenas) does the same.
- **Checks:** a marker drawn into the HUD-free layer shows up exactly in the HUD's shape at its DS place in all three games (both
  engines); outputs vs the six-worker references otherwise unchanged (Rush 1 2402-2418, Colors 1302-1310: identical). Single emulator
  (m142 method): a sprite placed under the HUD is drawn whole in Rush 1, Rush Adventure and Colors (m141 cut it).

# Addendum 155 (Oct 30, 2026, build m144): Rush Adventure tutorial dialog (single emulator); Colors boss arenas lighter
- Rush Adventure tutorial, single-emulator engine: when the game puts Tails' dialog box on the bottom screen it is now drawn at the view's
  top (as the six-emulator build does), not in the lower half. SR_SOLO_TUTB=1: old placement.
- Colors boss arenas (two-screen view at 2x-4x): after the list match, the background recovery, speckle filter and mask work on the 3D's
  bounding box (+26 px) instead of the whole screen. Output identical (30 frames). Remaining cost per screen: the GPU render + readback of
  each new 3D list and ~5 ms of Python per screen; moving that matching into the native renderer is the next step.

# Addendum 156 (Oct 31, 2026, build m145): no HUD shapes in Altitude Limit's cloud bank; smoother cloud field
- **User (m144 video):** invisible HUD elements still show in the cloud layer below.
- **Cause:** the cloud bank (screen-wide decoration repeated along the view's bottom) is taken from the DS screen, where the lives icon /
  gauge sit over it. The pixels under the HUD were made up from mirrored columns 64-127: in the six-emulator build the side workers'
  vote mostly hid that, but with one emulator every frame showed a patch in the HUD's outline (and HUD pixels that joined the bank were
  repeated across the width; the bank is semi-transparent, so they showed as faint ghosts).
- **Fix:** the bank's pixels under the HUD now come from the centre worker's HUD-free capture (m143, now on in the single-emulator engine
  too): exactly what the DS has there. HUD-marked pixels inside the bank are replaced from a clean column a fixed step away when no
  HUD-free value exists; the mirror fill stays only as the last resort (SR_DECOR_MIRROR=1 / SR_DECOR_KEEPHUD=1: old behaviour). Checked at
  the user's spot (Act 1, U-bend): the single-emulator bank under the lives icon is now identical to the six-emulator one.
- **Cloud field below the picture:** its last 64 rows were repeated, leaving horizontal seams and white blocks; they now run down and back
  up (mirrored), so there are no seams.
- Checks: Rush 1 Leaf Storm six emulators identical, single 0.05 %; Colors 0.13 %; Rush Adventure demo 0.22 %.

# Addendum 157 (Oct 31, 2026, build m146): Colors / Rush Adventure arena screens: per-screen work in C
- The full-resolution version of each DS screen in the two-screen arena view (screen_hires) recovered the background under translucent
  3D, filled unknown pixels from the nearest known one (scipy distance transform), filtered speckles (binary opening) and grew the
  silhouettes, all in numpy: ~7-14 ms per screen here (two screens per frame). Now one C pass (native/srfast: sr_screen_masks; the nearest
  known pixel by a breadth-first fill instead of the exact distance transform). Locally: per screen 14 -> 6.6 ms besides the GPU render;
  compose 48 -> 39 ms per frame (software OpenGL). Output: < 0.1 % of pixels differ (the nearest-pixel fill). SR_SCREEN_PY=1: numpy path.
- Left: each new 3D list's GPU render + 1x readback, and the full-resolution readback of each screen (synchronous). Next step: keep the
  two screens on the GPU (direct presentation) and read the 1x layer back asynchronously.

# Addendum 158 (Oct 31, 2026, build m147): Colors audit; lives icon mid-view in the six-emulator engine
- Audit, Colors single emulator vs six emulators (Sweet Mountain, Starlight Carnival, Planet Wisp, Aquarium Park, Asteroid Coaster,
  Terminal Velocity act 1, frames 1000-1500): 0.03-0.13 % of pixels differ (Sonic's 3D outline), except Terminal Velocity at a beam
  row: there the six-emulator build was wrong, the single emulator right.
- **Six emulators, Terminal Velocity:** the lives icon was drawn mid-view (its DS place) and missing bottom-left. A long periodic beam row
  looks the same in all three passes, so it counted as screen-fixed, joined the lives icon in one component reaching outside the HUD
  zones, and the whole component (icon included) stopped being HUD. HUD-palette pixels inside the HUD zones now stay HUD in that case.
  The HUD copy removal also looks in the band where each engine's screen really is (engine A's band from hdr[19], as the placement), not
  always engine A on top. SR_HUD_NOMARKKEEP=1 / SR_HUDRM_FIXED=1: old behaviour.
- Not fixed: in that six-emulator scene the beam row itself shows seams between the passes (the single emulator draws it whole).
- Checks: six-emulator Rush 1 2402-2418 and Colors 1302-1310 identical to the references; Rush Adventure demo 0.06 % (banner letters).

# Addendum 159 (Oct 31, 2026, build m148): the single emulator is the engine; sweep fixes
- **User:** make the six-emulator build unnecessary (the single emulator has progressed far enough); sweep and fix remaining visual bugs.
- **Engine:** the single emulator is now always used (all three games, every scene). The F1 'Engine (next start)' row is gone and
  settings.json 'solo' is ignored. SR_SOLO=0 still starts the old six-emulator build for comparisons (development only).
- **Sweep (single emulator vs six emulators as reference):** Rush 1 act 1 of all zones (Addendum 153 audit), the seven zone bosses
  (frames 900-1500), Colors act 1 of all zones and the act starts. Fixes:
  - **Rush 1 boss arenas:** the HUD stayed at its DS place (offset from the corner, duplicated) - the arena's HUD test compares passes;
    with one pass it now uses the HUD palette mark. The rest of the arena differences are the native 3D's own rasterisation.
  - **Rush 1 act starts:** while the HUD fades in (priority 3, then 2, then 0) it was drawn at its DS place for ~1 s beside the
    view-corner HUD. Palette-1 sprites inside the HUD zones now count as HUD at any priority (the corner copy and the removal).
  - Colors act starts: correct.
- SR_SPLIT_NOMARK=1 / SR_SOLO_NOINTROHUD=1: old behaviour of the two fixes.

# Addendum 160 (Oct 31, 2026, build m149): the 4K frame-time stall; Unsqueezed Colors view; Colors boss sharpness
- **User logs (4x, direct window, all three games, Super forms on):** native3d 10.8-14.5 ms of every frame (Rush 1 10.8, Rush Adventure
  13.6, Colors 14.5), compose 22-25 ms, ~40 fps. The same work is 0.7-1.5 ms on the compatible (SDL) path, and the geometry is tiny
  (Colors stage: ~400 polygons covering ~60 000 px at 1x, ~1 M px at 4x - well under 1 ms of GPU work on any recent card). So it is a
  wait, not rendering: the renderer's GL context presents the frame on the game window (own presentation, m134) and was then switched
  back to its hidden window; every next native 3D call switched it to the hidden window again and the driver waited for the VSync'd
  swap still pending on the game window first.
- **Fix:** the context now stays current on the game window between frames (all rendering is to off-screen targets anyway). The
  present status line in the log shows 'own keep 1' when this path is active. N3D_OWN_RESTORE=1: old behaviour.
- **Also:** translucent / depth-equal / shadow polygons whose screen boxes do not overlap are drawn in one batch (one texture barrier per
  batch instead of one per polygon): identical output (381 Colors frames compared, 0 pixels differ), fewer GPU pipeline drains in
  scenes with many effects. SR_N3_NOBATCH=1: one draw per polygon. SR_N3_STATS=1: polygon / batch / area counts every 60 frames.
- Not verifiable here (no Windows GPU in this workspace): please send a 4x perf log from this build; native3d should drop to ~1-2 ms.
- **New F1 row 'Colors view (stages)': As on DS / Unsqueezed.** Colors DS squeezes a 340 px wide world slice into 256 px (BG affine
  pa = 340/256; sprite positions scaled the same). The 16:9 view keeps the DS proportions. Unsqueezed shows the centre W x 256/340
  columns (514 of 683) stretched to the full frame: world proportions as designed, the HUD moved inward so it stays at the corners
  (it is stretched with the frame). Stages only; bosses, menus and cutscenes are unchanged. SR_UNSQ=1 forces it on.
- **Colors boss arenas (pixelated 3D in hi-res):** the per-screen match between the native 3D and the DS screen now uses a symmetric
  3x3 neighbourhood test (texel rounding differs between the two rasterisers); pixels that match nowhere near stay 1x (keeps the HUD
  text and screen effects intact). Matched share 46-60 % -> 80-87 %; some 1x patches remain on the boss shield and parts of the floor.
- Investigated, not fixed yet: Rush Adventure Plant Kingdom, a few frames at the GO! banner without the palm trees (seen once in a
  sprite check; did not reproduce in this session's runs).
- Super model swap (question): the final-boss Super Sonic / Burning Blaze models (mod/e_son, mod/e_blz in Rush 1) have a 24-joint
  skeleton whose joint names are all in the 36-joint stage skeleton (no ankles, toes, tail tip, extra face / hand poses). A name-based
  retarget of the stage animations is possible in principle, but needs the animation files rewritten for the smaller skeleton and the
  game's model / animation binding patched; feet and hand poses would lose detail. Not started.

# Addendum 161 (Oct 31, 2026, build m150): native 3D phase timing; Rush Adventure Plant Kingdom findings
- **User log (Rush Adventure Plant Kingdom 1, 4x, Super on):** native3d still ~10.9 ms per frame, compose 21.6 ms, ~40 fps. The log does
  not say which build wrote it, so the m149 change cannot be judged from it.
- **Perf log now records:** the build and the renderer / window status (incl. 'own keep') in its header line, and per frame
  'n3t=ctx/upload/verts/draws/final/readback' - the milliseconds of each phase of the native 3D call. The next 4x log shows exactly
  which GL step waits (context switch, VRAM upload, vertex upload, draw submission, or the 1x readback).
- **Rush Adventure, Plant Kingdom 1 (user save state + video, from ~1:31):** reproduced from the save. Findings:
  - The dark blocks in the water are the game's own reflection of the pillars above (same in the six-emulator reference): not a bug.
  - The diagonal vines near the vine loops (video ~1:36-1:38): in the single emulator the vine pieces left of the DS screen are not
    built by the game (frames 645-650 of the test: 1-3 sprite entries left of view x 64 against a full vine in the reference). Not the
    object keep range (SR_SRA_VIS 800: worse). This object type has its own screen cull before its sprite builder; next step is to
    find and widen it (as done for the other builders).
- Super model swap: not part of this build (see the reply to the user).

# Addendum 162 (Oct 31, 2026, build m151): Rush Adventure vine sprites; the 4x frame-time wait is the Python thread switch
- **Rush Adventure, Plant Kingdom 1 (user save state, vines from ~1:36 in the user video):** the diagonal vines lost their body left of the
  DS screen (only the slope's tile outline showed, stair-stepped). Cause: one hook of the main sprite builder's object test sat on the
  instruction before the compare (0x02080738, a sub, instead of 0x0208073C, the compare), so for horizontally flipped objects the left
  edge test was never widened and every flipped vine piece left of the DS screen was dropped. The other 7 edge hooks of that builder were
  on their compares. Frames 20-22 of the test run: 2.0-2.6 % of pixels different from the six-emulator reference -> 0.05-0.24 %.
- Checked every edge hook of all three games' tables against the game code: all others land on their compare instructions.
- **4x perf log (m150, Plant Kingdom 1 + boss 1):** the native 3D calls themselves take ~1.9 ms per frame on the RTX 3080 Ti (context
  0.9, readback 0.8, everything else < 0.1), but the 3D section costs 11.3 ms. The ~9 ms gap is the compose thread waiting to get the
  Python interpreter lock back after each native call (default switch interval 5 ms, two calls per frame), not the GPU. The interpreter's
  switch interval is now 0.5 ms (SR_GIL_SWITCH=seconds to change it). The log header also shows the presentation path
  ('own' / 'window' / 'sdl') and the switch interval.
- The same log shows 'own keep 0': on that machine the frames are presented by the window context (window thread), not the renderer's
  own context, so the m149 change was not in effect. wide/direct_gl_log.txt says why.
- Debug tools (development): SR_P2_OBJDBG=1 records each sprite's object in the P2 log; SR_P2_REGLOG=file logs registers and object
  fields at SR_P2_PROBE addresses.

# Addendum 163 (Oct 31, 2026, build m152): the direct window's VSync wait no longer blocks the compose thread
- **User logs (m151):** native3d still 11.5 ms per frame at 4x (the C calls themselves ~1.9 ms); direct_gl_log.txt: own-context
  presentation was tried on frame 1, before the renderer existed (renderer ok 0, GL error 0x502), refused, and switched off for the
  session -> frames presented by the window context with pygame.display.flip() on the main thread. That call waits for VSync while
  holding the Python interpreter lock, so the compose thread stalled at its next native call (the 0.5 ms switch interval of m151 could
  not help: the lock is not released at all during the wait).
- **Fixes:** (1) a refused own-context frame before the renderer is initialised no longer switches own presentation off (it is retried;
  off only after 30 refusals with the renderer running). (2) The window path swaps through SDL directly (SDL_GL_SwapWindow via ctypes,
  which releases the interpreter lock while the driver waits). SR_PYGAME_FLIP=1: the old pygame flip.
- Rush Adventure Plant Kingdom (second user save state): single emulator vs six-emulator reference from the save, 80 frames forward:
  <= 0.56 % of pixels differ (timing); the 4x frame vs the 1x frame at the save: 0.04 % (Sonic's 3D model only). The distortion the
  user still sees there is not reproduced without the exact inputs: a screenshot / video timestamp from m152 is needed.

# Addendum 164 (Oct 31, 2026, build m153): direct window from the first frame
- **User (m152):** faster; logs show the run was on the compatible (SDL) path: 17.9 ms per frame in Plant Kingdom 1 (native3d 1.6 ms,
  compose 13.5 ms), 17.3 ms in the boss arena. direct_gl_log.txt: the own-context frames 1-60 were refused because the native 3D
  renderer did not exist yet (it was created with the first 3D list), the window context could not draw them either, and the
  'window cannot draw' guard switched the direct path off for the next start (settings.json direct_gl false, direct_gl_auto m152).
- **Fix:** the renderer is created when the direct window is set up, so own presentation works from frame 1; the 'cannot draw' guard
  no longer fires while own presentation is still being tried. A settings.json switched off automatically by m152 tries the direct
  path again on this build's first start (existing rule).
- Seen in the user video, not fixed yet: the blue blocky trail behind Super Sonic while boosting; gaps at the bottom of the vine loop
  (Plant Kingdom); missing strips on the act-clear results screen; the opening cutscene below 60 fps (two DS screens, each rendered
  and read back at full resolution synchronously).

# Addendum 165 (Oct 31, 2026, build m154): Colors 'Unsqueezed' view flicker
- **User (m153 video):** Colors with 'Colors view: Unsqueezed' distorted badly while running. Frame by frame the picture switched between
  the cropped-and-stretched view and the full view (HUD rings icon at x 3 / x 62 in alternate frames of the video). Cause: the crop
  was a compositor attribute reset at the start of every compose, and the display (on another thread) read it while the next frame was
  being composed. The crop now travels with its frame (taken only when the displayed picture is the one it was made for).
- **User perf log (m153, direct window, own presentation from frame 1):** Plant Kingdom 1 at 4x: 17.6 ms per frame on average,
  12 % of frames over 18 ms; compose 13.8 ms (paint 3.0, native3d 3.4, native-hires 1.0, super 0.9, pre 0.8, lower3d 0.7, layers 0.4).
- Open (user list): sprites shake and flicker while invincibility is active, and invincibility should not start while Super;
  the blue blocky boost trail behind Super Sonic; black blocks / broken pieces at the bottom of the vine loop (Plant Kingdom, video
  ~1:23); act-clear results screen strips; opening cutscene speed. The third save state (Oct 31 09:07) loads but the scene is not a
  stage view here (compose does not run after the load): to be checked.

# Addendum 166 (Oct 31, 2026, build m155): two-screen scenes: unchanged screens are not redrawn; timing in the perf log
- Menus, cut-scenes and arena screens with 3D (two DS screens, each matched against the exported 3D lists, drawn at full resolution
  and read back synchronously) cost the most in the user's opening-cutscene frames. A screen whose 1x picture, 3D lists (identity and
  VRAM generation) and kept pixels are the same as in the last frame now reuses its last full-resolution result: no GPU render, no
  readback. SR_SCREEN_NOCACHE=1: always redraw.
- The perf log (F3) now lists 'scr-hires' (time in the per-screen full-resolution path) and 'scr-cached' (screens reused) per frame,
  so the cut-scene cost can be broken down from a user log.
- Super Sonic test runs (cheat + jump, B): Super starts as expected; with scripted input the runs did not reach the vine loop / boost
  sections, so the Super-only glitches (blue boost trail, vine-loop blocks, invincibility shaking) still need user save states taken
  while they are on screen. Likely cause of 'invincibility while Super': the Super mode holds the game's invincibility timer (its damage
  immunity, Addendum 107).

# Addendum 167 (Oct 31, 2026, build m156): Rush Adventure: no invincibility monitor while Super Sonic / Burning Blaze
- **User:** the invincibility monitor must not activate while Super is active (Sonic and Blaze); Super's own invincibility (the held
  timer, Addendum 82/107) stays exactly as it is.
- The monitor's start routine is 0x0200FCCC (jingle, effect, then the player's invincibility timer +0x684 = 999 from the literal at
  0x0200FD24; found by watching the timer's writes from the user's save state and scanning the code for stores to that field). While
  Super / Burning Blaze is active its first instruction is replaced by 'bx lr' (written through the bus, so the JIT drops the compiled
  block); the original instruction (push {r4, lr}) is put back as soon as Super ends. Guarded by the routine's signature (the 999
  literal and the add r1, r4, #0x600 before the store). SR_SUPER_ALLOWINV=1: old behaviour. Verified: patched while Super in a test run.
- Not yet: Rush 1 (Super Sonic / Burning Blaze): its invincibility timer is player +0x3B6; the stores found in the code only clear it,
  so the monitor sets it another way (to be found with a write watch during a monitor pickup). The sprite shaking during invincibility is
  still to be reproduced.

# Addendum 168 (Oct 31, 2026, build m157): two-screen boss arenas on the GPU; Super colours no longer flood the boss arenas
- **User perf log (m155, Colors bosses at 4x):** the per-screen full-resolution path (scr-hires) cost 13.7-20 ms of every frame
  (Planet Wisp boss 17.7 ms, 98 % of frames over 18 ms; Terminal Velocity boss ~40 ms frames). Locally (Terminal Velocity save, sub-
  timers 'sh-...' now in the perf log): per frame both screens re-render lists, read the 1x layer back, match, build masks, and read
  each 4x screen back (3 MB each), then Python joined them and the window uploaded the result again.
- **Fix (direct window):** each screen's 4x frame now stays on the GPU: the frame-texture ring grows from 3 to 6 (two screens per frame),
  n3d_hi_latest() tells which texture a screen went to, and the window draws both screens straight from their textures
  (n3d_present_hi_k; 'hik' frame items). No 4x readback, no join, no upload. Screens without native 3D still go as pictures. Compatible
  (SDL) path unchanged. SR_SCREEN_READBACK=1: the old readback path.
- **User:** the Super colour mask leaked onto skyboxes / the boss in most arenas. Cause: in the arenas the WHOLE 3D layer went through
  the Super colour function (1x) and the 4x lookup mask covered every 3D pixel; anything with Sonic-like blues turned gold (Rush 1 Leaf
  Storm boss test: 57-90 % of the frame recoloured, sky included). Now only pixels the colour function changes, in connected pieces at
  most 64 x 64 px (player-sized), are recoloured, at 1x and in the 4x mask. Sky fixed in the test; still recoloured: medium Sonic-blue
  parts of a boss (Leaf Storm boss glass dome). A per-polygon rule (the player's texture, as the Colors arenas' worker already does)
  is the proper fix: next. SR_BOSS_SUPER_ALL=1: old behaviour; SR_BOSS_SUPER_MAX=px: the size limit.
- Open (user): Rush 1 pause screen should show the boss health in the corner during boss fights (broken for many builds).

# Addendum 169 (Oct 31, 2026, build m158): Rush 1 arenas: 4x restored
- **User (m157):** the full-resolution rendering in the Rush 1 boss arenas broke, and the Super colours flickered.
- The GPU-resident screens of m157 are now used only for the Colors / Rush Adventure two-screen arenas (tags two*/cbw*). In the Rush 1
  arenas the renderer also draws per-screen pictures (pause, frames without an arena frame) at the screen size: a screen frame left on
  the GPU then lost its texture and the 4x arena broke in the direct window.
- The m157 arena recolour filter (player-sized pieces) is off again (it flickered); the arenas recolour as in m156.
  SR_BOSS_SUPER_PIECES=1: the m157 filter (test only).
- Dropped from the list (user): Rush 1 invincibility monitor while Super (works correctly).

# Addendum 170 (Oct 31, 2026, build m159): Rush 1 arenas: the Super colours stay on the player (per polygon), no flicker
- **User:** the Super colour mask leaked onto skies / the boss in the arenas and flickered; the 4x arena rendering must stay intact.
- The exported 3D lists show the player model always with polygon IDs 32 and 33 in Rush 1 (stages: the only 3D; Leaf Storm and Huge
  Crisis arenas: the arena, boss and sky use IDs 0, 1, 2, 3, 16, 24, 26). The native 3D renderer now applies the recolour lookup inside
  the polygon shader to polygons with those IDs only (n3d_set_super_ids + n3d_render flags bit 5), so the 1x layer and the 4x frame
  are both correct and no screen mask is needed in the Rush 1 arenas (no leak onto other 3D, no frame-to-frame flicker).
  Test (Leaf Storm boss, Super, 4x): sky, glass dome and boss keep their colours; the arena renders at full resolution.
  Burning Blaze uses the same player model IDs (same path, her lookup). SR_BOSS_SUPER_MASK=1: the old screen mask.
- Rush Adventure / Colors arenas: unchanged (Colors' worker recolours the player texture itself).

# Addendum 171 (Oct 31, 2026, build m160): Burning Blaze's arena colours restored
- **User (m159):** Burning Blaze's colours did not activate in the Rush 1 boss arenas (her invincibility still did); correct in stages.
  Cause: m159's per-polygon recolour uses the player model's polygon IDs measured for Sonic (32, 33); Blaze's model uses others, so
  nothing was recoloured and the old mask was skipped. The per-polygon path is now used for Sonic only; Blaze uses the m158 arena path.
- Altitude Limit (Rush 1 zone 6), single emulator only: whole-act runs (scripted input, frames 900-2500). Sprite layer vs the same
  emulator's DS screens: 2.9 % mean mismatch, the worst frames are respawn transitions (one frame of lag at the reset). Cross-screen
  duplicates: ~2 entries per frame (builder 0x...30D0). Lead: engine A sprite entries only reach view rows -8..176 (one DS screen) while
  the view is 384 rows: the vertical range of the Rush 1 sprite hooks in tall scenes (objects vanish / pop in at the top and bottom).

# Notes (Oct 31, 2026, after m160; no build): investigations in progress
- **Rush Adventure, Super ending in boss fights:** headless level jumps into the boss (with the user's cartridge save) stall on a white
  screen before the fight, so the fight could not be reproduced here. The worker now logs every Super start attempt (SR_SUPERLOG: pOK,
  rings, tag) and, while the player is not found, where any player structure (0x5544 / 0x804) sits and which task points to it.
  Needed: a save state taken during an RA boss fight with Super active.
- **Rush 1 water surface (Water Palace act 1, frame ~1311):** a light water-surface strip shows at the top of the view (view columns
  ~250-410, rows 0-35) while the water line is at row ~110. It is not a sprite (the only sprite entries there are the HUD, palette 1
  priority 0): it is a background piece taken from the DS top screen and placed at DS-screen coordinates. Next: the compositor's
  backdrop / strip handling for Rush 1 water.
- **Altitude Limit:** the worker's view height for the sprite hooks is 384 rows (gP2W 704, gP2H 384), so the per-cell vertical clips
  allow the full view; the cut seen in the logs (engine A entries only within rows -8..176) happens at the object level. Next: the
  object visibility / spawn ranges for Rush 1 in tall scenes.
- **Altitude Limit (user video 0:27-0:31):** thin white lines across the whole view, a beam continuing left of its emitter, three identical
  jet flames along the bottom: all look like the single-emulator screen-fixed decoration rule (full-width sprite rows and the bottom
  bank are found by shape and repeated across the view) catching wide world objects. A first fix (full-width rows only in Water Palace;
  the bank limited to its bottom rows' palettes) made a test frame worse (a line left across the view, the cloud bank cut short), so it
  is off (test switches SR_R1_STRIPZ2=1, SR_R1_BANKPAL=1). Next: tell beams / jets from the bank by the sprite entries themselves
  (builder, size, world position) instead of by the picture's shape.
- Rush 1 water surface (Water Palace): the strip at the view top is not one of the repeated strips (moving the strip rows to their
  world row changed nothing); likely part of the backdrop picture. Needs the user's pointer to the exact element.

# Addendum 172 (Oct 31, 2026, build m161): Rush Adventure: Super no longer ends mid boss fight
- **User:** in Rush Adventure boss fights the Super state itself switches off at random points.
- Super's end-of-act rule (Addendum 97: the level timer stopped 20 frames while the player moved, or 30 frames without a pause) also
  fired in boss fights, where the game stops the level timer during hits and phase changes while the player keeps moving. In boss
  arenas (stage tag '...boss') that rule is now off (leaving the arena still ends Super through the stage-tag rule), and the player
  must be missing for 180 frames instead of 30 before Super ends (arena states change the player task briefly). Rings at 0 and a
  lives drop still end it. SR_SUPER_BOSSTIMER=1: the old rule.
- Every time Super ends, the frame and the reason are now written to wide/states/super_log.txt (always on), so any other cause shows.
- Test (user's boss save, 2,100 frames of randomised input in the arena): Super stays on; no end events.

# Addendum 173 (Oct 31, 2026, build m162): Altitude Limit: world objects no longer swallowed by the cloud bank
- **User video (Altitude Limit, single emulator):** objects broken, duplicated or repeated across the view, pieces at the bottom.
- In the single emulator the Altitude Limit cloud bank is found by its shape (a band touching both screen edges along the bottom) and
  repeated across the view; platforms, propeller platforms and effects touching the clouds were taken into the bank and came out as
  fragments or copies. The bank is built from world sprites too, so the sprites themselves now decide: per DS screen, the palettes with
  >= 4 sprites in the lower part of the screen spread over >= 160 px are the bank's; the other world sprites are drawn as the layer draws
  them and every screen pixel of the same colour is a world object, left out of the bank.
- Test (randomised run through the act, 82 frames compared with m161): platform fragments gone (frames 68/69: broken pieces around a
  platform), propeller platform drawn whole (frame 74); one frame worse (frame 30: part of a propeller platform near the HUD missing);
  Water Palace unchanged (10 frames identical). SR_R1_DECOR_OLD=1: m161 behaviour.
- Not yet: beams / thin lines across the view and effects repeated along the bottom come from the full-width row rule; excluding small
  sprite groups there (SR_R1_ROWSMALL=1, test) removes repeated sparkles but brings back a line across the view: next.

# Addendum 174 (Oct 31, 2026, build m163): Rush 1 boss pause panel back
- **User:** the pause screen in Rush 1 boss fights should show the boss health panel in the corner; broken for many builds.
- Cause: the pause test matched the PAUSE banner in the DS sprite capture, which the single emulator (the engine since m148) does not
  send complete in the boss arenas (the region was empty or held other sprites), so the game was never seen as paused and the panel
  never drawn. When the sprite match fails the banner is now matched in the DS screen picture (colour tolerance 16: the picture's 5-to-8
  bit colour expansion differs slightly from the template's). Test (Leaf Storm boss, Start in the fight): paused from the first frame of
  the banner, no false pause before; the boss panel (zone, boss, health bars) shows bottom right.
- Altitude Limit full-width rows: excluding small sprite groups there removes the repeated sparkles but leaves the bank's top edge as a
  line across the view in some frames: still off (SR_R1_ROWSMALL=1, test). The m162 bank rule stays on.

# Addendum 175 (Oct 31, 2026, build m164): native 3D readback overlapped with the CPU work
- **User logs (m153 stages, m155 bosses):** of the native 3D call, only the 1x readback still costs time (3.4 ms / 3.1 ms per frame;
  every other GL step < 0.2 ms): the CPU waited for the GPU to finish the 4x render before copying the 1x layer.
- The stage frame now starts the native 3D render at the top of compose with an asynchronous 1x readback (pixel-pack buffer + fence,
  n3d_render flags bit 6); the CPU builds the sprite jobs, layers and HUD meanwhile and collects the layer at the 3D step
  (n3d_render_fetch). Output identical to the synchronous path (Rush 1 stage, 1x and 4x frames compared). SR_N3_NOASYNC=1: old path.
  The perf log's 'readback' figure now shows only the remaining wait.

# Addendum 176 (Nov 1, 2026, build m165): compose CPU cost cut by a third to two thirds (4K, all scenes); garbage collector at scene changes
- **Method:** compose inputs recorded for seven scenes (SR_PASSREC; Rush 1 Leaf Storm 1 Super, Rush Adventure Plant Kingdom 1 Super, Colors
  Tropical Resort 1 Super, Rush 1 / Rush Adventure / Colors first bosses, Rush Adventure opening cut-scene) and replayed offline:
  tools in /home/claude/proj/tools (hashrep.py: md5 of every 1x and 4x frame, cpubench.py: compose time minus the time inside GL
  rasterisation / readback calls = the CPU side, gcbench.py, lp.sh: line profile). wideplay SR_CPROF=file (+ SR_CPROF_SKIP=frames):
  cProfile of the compose thread, dumped at exit.
- **Result (CPU ms per frame on the 2-core build VM, mean, m164 -> m165; the user's i9 is ~2x faster per core):**
  Rush 1 stage 22.0 -> 14.5, Rush Adventure stage 14.1 -> 8.7, Colors stage 12.9 -> 7.9, Rush 1 boss 9.9 -> 4.7, Rush Adventure boss
  (two screens) 27.7 -> 11.0, Colors boss (two screens) 24.4 -> 12.3, Rush Adventure opening cut-scene 28.5 -> 9.8.
  Every 1x and 4x frame of the seven recordings is identical to m164 (md5, 420 frames).
- **Changes (all bit-identical):**
  - GPU painter (gpucomp.py): the shader draws top-down, so readbacks go straight into a new array (no flip copy); the sprite layer is
    uploaded as it is (the shader reads the semi-transparent bit itself; the per-frame packing pass is gone); the 'under' picture is read
    as RGBA and handed to the native renderer as it is (native3d.cpp n3d_hires: useLut bit 1 = RGBA under-picture, n3d_caps() bit 0).
    The uniform H, now unused, is set only when the driver kept it (a strict driver dropped it: the painter failed to start in testing).
  - The hi-res mask (3D may show / recolour / drop) in one C pass (srfast sr_hires_mask) instead of five full-view numpy passes.
  - Single emulator: the placed sprite layer (replaced by the single pass's own layer) is no longer built; the placed 3D layer is built
    only when the native 3D is not used (fallback). SR_NO_LAZYJOBS=1: old behaviour.
  - HUD element boxes (single-emulator HUD removal / no-HUD layer) cached on the 4 px tile mask and computed in C (sr_tile_boxes); the
    old per-pixel key missed every frame while the timer ran. The no-HUD sprite layer is drawn only for the DS screen's columns (the only
    place compose reads it; SR_NH_FULL=1: whole view).
  - Rush 1 decoration test (hud_both): the world-sprite draws for the cloud-bank test only when a bank is possible, drawn for the DS
    screen only (native2d.draw crop=), sprite sizes by table lookup; capture palettes cached per sprite block.
  - Backdrop scroll tables: _fold memoised (4 calls per frame, same tables frame after frame).
  - Super frames: the opaque mask for the hi-res drop bits only on the drop box.
  - Two-screen scenes (menus, cut-scenes, Rush Adventure / Colors arenas): the list match score in C (sr_match_score: same sample, same
    3x3 test, clamped coordinates); sr_screen_masks stops a neighbourhood search once the answer's bucket is known and runs its fill
    without divisions or bounds tests inside the screen (same visiting order). SR_SCREEN_PY=1: numpy.
  - Rush 1 arenas: the layer mix in C (sr_boss_paint; SR_BOSS_PYPAINT=1: numpy), HUD colours only for HUD pixels, 2x upscale columns first.
- **Frame pacing:** three frames into each new scene the garbage collector runs once and freezes what is alive (gc.freeze): later
  automatic collections only walk objects made since (a full collection over the ROM tables, assets and caches stalled the compose thread
  for several ms at random moments). SR_GC_DEFAULT=1: Python's default; SR_GCLOG=1 prints each freeze.
- Windows build: zig 0.17 as the mingw compiler refuses -std=gnu++17 for glad.c and turns '-shared -static' into a static archive:
  windows/build_windows_zig_jit.sh now compiles glad.c as C and links native3d.dll without -static; srfast.dll is built by the script too.

# Addendum 177 (Nov 1, 2026, build m165): Super Sonic's boost trail gold and whole (user: blue blocky boost trail)
- **Reproduced** (Rush Adventure Plant Kingdom 1, Super cheat, jump + B, then Y held; 2x and 4x frames): behind Super Sonic the game's
  boost trail stayed dark blue, and near him it ended in a hard vertical cut.
- **Cause:** the trail is a strip of ~20 untextured, translucent, modulated polygons (polygon ID 0, vertex colour 5,5,31, alpha 4-18)
  in the exported 3D list. It is not part of the player's model, so the Super recolour never touched it, and the Super step's shield
  rule (translucent 3D within 64 px of the player is dropped) cut the part next to him; at full resolution the drop follows the 1x
  pixels, which gave the stair-stepped cut.
- **Fix (wideplay _super_trail):** while Super Sonic is on (not Burning Blaze), those polygons (untextured, modulate, translucent, every
  vertex colour blue-dominant) get Super Sonic's gold (GOLD_T 246,205,0 as a vertex colour) before the native renderer draws the list,
  so the trail is gold and sharp at 1x and full resolution, and the shield rule skips pixels of exactly the trail's colour. The block is
  rewritten once per frame record (numpy, no per-polygon Python loop). Other scenes are unchanged (no such polygons in the Rush 1 /
  Colors / boss / cut-scene recordings: their frames stay identical). SR_SUPER_BLUETRAIL=1: old behaviour; SR_TRAIL_FN=1: the body's
  colour function instead of the flat gold (it saturates pure blue to lemon yellow); SR_TRAILLOG=1 logs the polygons changed.
- Rush 1 / Colors stages: their boost effects are sprites (the aura recolour, Addendum 44/121) - no polygons of this kind were found.

# Notes (Nov 1, 2026, m165): open items looked at
- **Altitude Limit lines:** a scripted run through the act (frames 1300-2500, 2x hi-res) showed the propeller platforms' rotor blades
  (legitimately wide thin sprites) and no line across the view; the run did not reach the section in the user's video (0:27-0:31).
  A save state taken just before the lines appear is needed.
- **Water Palace strip at the view top:** reproduced (act 1, frames ~1370-1400 of rs.txt): the continuous backdrop (town and sky over the
  wall, 512 rows) puts the view's top rows at picture rows ~190-200 when Sonic is low on the wall: the bottom of the town picture (pale
  roof silhouettes and a flat blue block) shows as a band above the hills. On the DS that band belongs to the other screen's picture.
  Not changed in this build (a rule for it needs the DS screens of those frames to confirm what the top screen shows there).

# Addendum 178 (Nov 1, 2026, build m166, interim - saved before the usage limit): per-polygon Super colours in stages; Altitude Limit / Water Palace sprite fixes
- **Super colours (user: the mask leaked onto nearby objects, blue patches returned on the body):** in stages of all three games the
  Super Sonic / Burning Blaze colours are now applied by the native renderer to the player model's own polygons (polygon IDs 32-63:
  the player in every stage list checked; scenery uses lower IDs), at 1x and full resolution, like the Rush 1 arenas (m159). The
  screen-space blob, its dilations and the full-resolution recolour mask are no longer used there, so nothing near the player is tinted.
  The model's edge-marking outline takes the same lookup (dark blue -> brown-orange). The 2D boost-aura sprite rule is unchanged.
  Fixes found on the way: the lookup was marked uploaded when set before the renderer existed (native3d.set_lut now waits; init()
  forgets it). SR_SUPER_MASK=1: old path. Checked: Rush Adventure Plant Kingdom (boost) and Rush 1 Leaf Storm Super frames at 4x.
- **Altitude Limit (user state, sliding hooks):** the hook spark / bursts near the cloud bank were taken into the bank and repeated across
  the view bottom (and missing at Sonic). The repeated decoration now keeps only the bank's own palettes (from its sprite entries);
  the holes those sprites left in the captured bank are filled from the bank's entries drawn alone (never under the HUD).
  SR_R1_DECOR_M165=1 / SR_R1_BANKHOLES=1: old behaviour.
- **Water Palace water line:** the game draws it as a row of identical 32x8 tiles over its DS screen; with one emulator it stopped at
  ~310 of 683 columns. Rows of >= 8 edge-to-edge equal sprites covering the whole DS screen are continued to both view edges with the
  game's own tiles (_extend_strips). SR_R1_NOSTRIPX=1: off.
- **Not done yet (next):** Huge Crisis backdrop; backdrop zoom so 256/512-wide pictures do not repeat across the view (Altitude Limit
  cloud field shows repeats and blank blocks from the joined-picture row mapping); importing the Super models (see the reply: the
  e_son / e_blz models need the stage animations retargeted to a 24-joint skeleton and the game's model binding patched).
- Not re-verified with the full identity suite after these changes (Super frames are expected to differ; non-Super frames should not).

## Addendum 179 - build m167

- **Backdrops start at the top-left and are zoomed to fit (Rush 1 and Colors).** New r1_backdrop: the picture is scaled by
  Z = ceil(view width / picture width) (256-wide pictures x3, 512-wide x2), so a picture is never shown one and a half times across
  the view. Vertically the picture's top row is the level's top row and the picture's bottom is reached at the level bottom
  (scroll speed set from the level height), so nothing above the art is ever sampled and no stretched rows appear. Rush 1 pictures
  stacked as two halves (Altitude Limit) choose the half from the game's own scroll, with a 2-frame hold to stop flicker. Altitude
  Limit's earth curve is now seen once. SR_R1_BD_OLD=1 / SR_COL_BD_OLD=1: previous mapping. SR_R1_BDZOOM=n forces the zoom.
- **Water Palace water line** is drawn at the water's world row (moves with the camera, only over the water), checked against the
  real DS picture. SR_R1_STRIP_DSROW=1: old rule.
- **Cloud bank / decoration rows (Rush 1)**: rows that make the bank are taken out of the sprite draw, so the invisible copies no
  longer cover other sprites (platforms, enemies). Only palettes used by screen-wide rows count as bank palettes. SR_R1_BANKDRAW=1 /
  SR_R1_BANKPAL_M166=1: old rules.
- Super Sonic in the Rush 1 boss arenas is gold at full resolution (per-polygon colour); the rest is identical to m166 on the
  Rush Adventure, Colors and Rush Adventure intro recordings.
- **Still open:** electric shield staying invisible while Super (no save state with the shield yet; Rush 1 already hides the plain
  shield effects); Rush Adventure backdrops still use the old mapping; 3D Super models (final phase).

## Addendum 180 - build m168: shields invisible while Super (Rush and Rush Adventure)

- **Reproduced** with a new test switch that gives the player a shield without a monitor (one-shot call of the game's own shield
  routine from the player task): Rush 1 Altitude Limit (user's state) with the magnet barrier, Rush Adventure Plant Kingdom 1 with
  the thunder barrier, before and during Super.
- **Shield routines found.** Rush 1: item dispatcher 0x0230DA90, item 6 = 0x02342F74 (barrier), item 7 = 0x02342F34 (magnet barrier);
  they set player +0x32C bits 28 / 29 and call the visual makers 0x02331058 / 0x02330AEC (objects with state 0x02330E60 / 0x02330848,
  owner +0x88, end flag +0x54 bit 2). Rush Adventure: dispatcher 0x0217428C (r2 = type), 6 = 0x0200FD28 (barrier), 7 = 0x0200FD78
  (thunder barrier); flags player +0x5D8 bits 28 / 29; makers 0x02030DA8 / 0x02031088 (objects with state +0xF4 = 0x02030EEC /
  0x020311D4, owner +0x11C, end flag +0x18 bit 2).
- **Fix (worker):** while Super Sonic / Burning Blaze is on, both games' makers return at once (patched to `bx lr` through the bus, put
  back when Super ends) and any shield object already there gets its own end flag (what the game does when the shield is lost). The
  player's shield bits are never touched, so the ring magnet and the protection stay. When Super ends with a shield still held, the
  game's maker is called once from the player task (Rush 1: the task's `mov r0, r4` at 0x023441D0; Rush Adventure: `ldr r1, [pc]` at
  0x02009B00, each turned into `bl maker` for one frame, registers restored by callbacks), so the bubble comes back. Checked: Rush 1
  magnet barrier visible before Super, gone during Super with the bits still set, back after Super; Rush Adventure: object removed
  during Super, rebuilt after.
- Rush 1's earlier rule (draw callback zeroed) is replaced; SR_R1_SHIELD_OLD=1 restores it. SR_SHOW_SUPER_SHIELD=1: shields shown.
- Test switches: SR_R1_GIVESHIELD=frame:routine, SR_SRA_GIVESHIELD=frame:routine, SR_R1_SUPEROFF=frame, SR_SRA_SUPEROFF=frame,
  SR_SHLOG=1 / SR_SRA_SHLOG=1 (shield objects every 30 frames), SR_SRA_FORCE_ITEM=n.
- **Seen, not fixed:** in Rush Adventure a shield given this way is not drawn around Sonic even without Super (the thunder barrier's
  polygons come out of the game's geometry far off-screen, which shows as a thin diagonal line in the wide view). Not checked yet with
  a shield from a real monitor; a save state next to a shield monitor in Rush Adventure would settle it.
- Rush Adventure backdrops: unchanged (the new top-left / zoom rule covers the Rush 1 and Colors backdrops).

## Addendum 181 - build m169: Rush Adventure backdrops shown once, from the picture's left edge

- **Found:** every Rush Adventure act-1 backdrop (Plant Kingdom, Machine Labyrinth, Coral Cave, Haunted Ship, Blizzard Peaks, Sky
  Babylon, Pirates' Island) is a 256 x 512 picture drawn 1:1 (DS rows per view row), so the 683-wide view showed it 2.7 times across
  (islands, clouds and ships repeated side by side). Logged with SR_BDSHAPE=1.
- **Fix (wideplay, DS-row mode):** the picture is zoomed by the smallest whole factor that makes it at least as wide as the view
  (SRA_BDZ: 3 at 683), the same rule as the Rush 1 / Colors backdrops (Addendum 179). Rows: view rows map to DS lines around the view
  centre at 1/3 px per row, still through the DS's own per-line BG1 Y table (parallax bands and the band continuation kept). Columns: each
  row's own DS BG1 X divided by the zoom, from the picture's left edge (column 0 at scroll 0, on-screen speed as the DS), so it starts at
  the top-left and repeats only past its right edge. SR_SRA_BDZ=1: the m168 1:1 picture.
- Surveyed all seven act-1 stages at three points each (frames 2800-4300): no repeats across the view, no seams or empty rows.
  Rush Adventure boss and intro recordings: unchanged (identical frames).

## Addendum 182 - build m170: backdrops scroll smoothly (no snaps), all three games

User videos (m169): Leaf Storm 0:12 and Night Carnival backdrops snapped sideways; Water Palace flipped between the town and the wall
pictures and Dead Line's Earth jumped as Sonic went up and down; Coral Cave (Rush Adventure) scrolled top to bottom far too fast;
Colors (Sweet Mountain) snapped from place to place.
- **Causes:** (1) the zoomed backdrops (Addenda 179 / 181) took their column straight from the DS BG1 X of the screen Sonic is on; the two
  DS screens scroll the picture differently, so every screen swap jumped it (the old easing offset was bypassed). (2) Rush 1 two-picture
  stages showed the picture of Sonic's DS screen, flipping at each swap. (3) Rush Adventure kept the DS's per-line rows at 3x zoom: its
  vertical parallax ran 3x faster on screen. (4) Per-line tables (waves / picture bands) applied to the zoomed picture made rows jump
  10-30 px from frame to frame and glitch for one frame at screen swaps.
- **Fixes (wideplay):** bd_smooth_x: per picture row the column is accumulated from the frame-to-frame change of the DS X (wrap-aware); a
  change bigger than the camera's move + 3 px is a jump and is ignored, so the picture keeps moving at the DS's speed and never snaps
  (rows entering the view take the offset of their neighbours). Pictures that continue each other (Water Palace town over the wall,
  Dead Line Earth over the machinery, Altitude Limit sky over the cloud field) are one tall picture; the remaining two-picture stage
  (Huge Crisis sea / machinery, an indoor/outdoor change) switches only after 30 frames on the new picture. Vertical position: picture
  top at the level top, never faster on screen than 3/4 of the camera (short levels crop the bottom of the picture instead).
  Rush Adventure now uses this same rule (picture top-left, zoom 3) instead of the DS per-line rows. No per-line offsets on the zoomed
  backdrops (SR_BD_WAVES=1 brings them back).
- **Test:** SR_BDXLOG=file logs the backdrop column / row each frame; snapchk.py flags any frame where the backdrop moves more than the
  camera (+ one zoomed pixel + 3 px). Surveys (level select, run right with jumps and a turn back, 1800-2600 frames each):
  Rush 1 acts 1+2 of all 8 zones, Rush Adventure acts 1+2 of all 7 zones + tutorial, Colors acts 1+2 of zones 1-6 + Terminal Velocity:
  0 snaps, except the Huge Crisis sea <-> machinery switch (indoor/outdoor). Before the fix the same check found snaps in Leaf Storm,
  Night Carnival, Water Palace, Huge Crisis, Dead Line, Coral Cave, Sky Babylon, Sweet Mountain, Starlight Carnival, Aquarium Park.
- Switches: SR_BD_NOSMOOTH=1 (raw DS columns), SR_R1_BDHALVES=1 (per-screen pictures), SR_BD_FASTY=1 (no vertical speed cap),
  SR_SRA_BD_DS=1 (Rush Adventure per-line rows, m169), SR_BD_WAVES=1.
- **Open (user video, Dead Line):** spike rows ahead of Sonic appearing in pieces outside the DS area - next.

## Addendum 183 - build m171: Rush 1 pop-in, Colors breaking blocks, Altitude Limit lines / zip line, Water Palace line

- **Rush 1 objects slow to appear (user: Dead Line spikes and others).** The game creates objects from per-list rectangles (camera +-
  a per-list margin read at 0x02334F64); only the ring list was widened (Addendum 37), so spikes, springs, enemies etc. appeared about
  100 px past the DS screen, inside the wide view. All lists now get the +320 px margin (worker, SR_LIST_RINGS_ONLY=1: old rule).
  Pop-in audit (tools/popin.py, object mask log, 2400 frames): Leaf Storm 1 right side 39 -> 0, Dead Line 1 46 -> 3 (left 39 -> 0),
  Water Palace 1 right 35 -> 0, Huge Crisis 1 right 196 -> 11. Sonic's path is unchanged in Leaf Storm, Dead Line, Water Palace,
  Altitude Limit and Huge Crisis (same end position); in Night Carnival 1 the run differs from the old rule (the scripted run got
  further). Creation and removal margins together (SR_WIDE_SPAWN) are still off (they changed the play path).
- **Colors breakable blocks (user: never shattered, stayed, then vanished seconds later).** Reproduced (Tropical Resort Act 2, block
  over a gap, DS comparison). The game shatters a block by moving its own sprite entries in its sprite list after the builder wrote
  them; the wide capture kept the builder's place, so the pieces stood still where the block was. Now, when the game finishes a sprite
  list, every captured slot is read again: an entry the game moved takes the same move, a hidden one is dropped (worker p2Post; same
  tile required; SR_P2_NOPOST=1: off). The pieces now fly as on the DS. Measured: entries are moved only while a block breaks (8
  entries, ~40 frames); none in normal Colors, Rush Adventure or Rush 1 play.
- **Altitude Limit (user states):** the thin line across the whole view where Sonic crosses the DS screens' join and the zip line that
  ran out forever were the Water Palace "full-width strip" rule (Addenda 59/60, m166): a zip-line rail / beam row spanning the DS
  screen was cut out of the screen and repeated across the view at its DS row. The strip rule (detection, sprite-row extension and the
  repeat) is now Water Palace only in Rush 1 (SR_R1_STRIPS_ALL=1 / SR_R1_STRIPX_ALL=1: old). The bank rows are taken out of the sprite
  layer only near the view's bottom (a zip-line rail higher up was dropped). Checked with both states: rail continuous from its post,
  no line.
- **Water Palace water line underwater (user):** logged the line's world row every frame (SR_WLINELOG): at DS screen swaps it landed
  192 px off for a few frames (camera / screen mismatch). The line now keeps to the place nearest its last world row among the two
  cameras' places (+-192): Water Palace 2: world rows 1972-1985 only (wave bob), was 1979 / 2171 mixed.
- **Not reproduced yet:** fan pieces scattered when Super Sonic moves fast (user video, Altitude Limit): in a recorded back-and-forth
  run the fan's cells stayed together on both engines; needs a state at that spot. The hanging character on the Altitude Limit carrier
  switching between Sonic's and Blaze's colours is the same on the DS.

## Addendum 184 - build m172: Altitude Limit cloud blobs, fan copies, glider check

- **Cloud blobs across the middle of the view (found in a test run, Altitude Limit loops):** the cloud bank's own sprite row (64 x 64,
  bank palette) on the top DS screen was left in the sprite layer at its DS place (mid-view) since m171 limited the bank rule to the
  view's bottom. The bank rows are now recognised by their place on their own DS screen (row minus that engine's camera place >= 48),
  and rows of >= 3 bank tiles count even when the DS screen's edge cuts them (fewer than 8 / not edge to edge). The zip-line rail
  higher on the screen stays (checked with the user's state).
- **Fans duplicated / broken up at speed (user video):** every Rush 1 object on both DS screens comes once per engine; the two copies
  share one place in the view, but the bottom engine's copy can be placed with the other screen's camera when the camera moves fast,
  giving a second, shifted fan. A bottom-engine entry with the same tile / palette / size / shape as a top-engine entry within 48 px is
  now left out (SR_R1_KEEPBCOPY=1: old). In recorded fast runs the two copies agreed, so the user's exact case is not reproduced; this
  removes the second copy whenever it appears.
- **Glider / "parachute":** compared with the DS at 1x and full resolution through the user's state (turning, rising): it matches. A
  test change (affine parameters from the game's own list) broke it badly and is off (SR_P2_AFFLIST, test only; that list is not
  OAM-shaped in Rush 1). If the distorted object is a different one, a state next to it is needed.
- Plant Kingdom: the hard edge between the dark forest and the jungle picture is the level's forest BG layer ending (the backdrop
  picture itself is beach over jungle), not a backdrop seam.
- Rush Adventure shields from a real monitor: no monitor object could be found / reached in the scripted Plant Kingdom runs (test
  switches SR_SRA_TOMON / SR_SRA_TOMON_ANY added); still open.

## Addendum 185 - build m173: Rush Adventure shield after Super, Water Palace line while the camera moves

- **Rush Adventure shields (user state next to a thunder-barrier monitor):** the item dispatcher passes the player object = the player
  task's work struct + 0x20 (r1 0x024072A0 vs our P 0x02407280). The m168 code read the shield bits at P + 0x5D8 (the wrong word), so
  the shield was not given back when Super ended (and the m168 test shield, called with P, was not a real one: it drew the stray line).
  Now P + 0x20 for the bits, the owner test and the one-shot call. Checked with the state: Super on, the monitor taken (bits 0xB0000001,
  nothing drawn), Super off -> the game's thunder-barrier maker called once, same state as a normal pickup (Rush Adventure's thunder
  barrier shows as Sonic flashing white).
- **Water Palace line displaced when Sonic drops underwater (user):** logged every frame (both acts, 2400 frames): the line's row is
  computed by the game two frames before the camera values we read, and the bottom engine's row already counts its screen's 192 px.
  The line is placed with the camera of two frames earlier (bottom engine - 192): Water Palace 2 1337 of 1339 lines at the water row
  (was 1221; up to 20 px off while falling). Act 1: all at the surface except a second water surface. SR_R1_WLCAM0=1: old.

## Addendum 186 - build m174: Super Sonic and Burning Blaze models in Rush Adventure

- **What changes:** while Super, Rush Adventure now draws the game's own Super Sonic and Burning Blaze models (the extra-stage models,
  extra/ex.bb: ex_son / ex_blz, read from the user's ROM at build time) in place of the normal ones. The old colour recolouring of the
  body is no longer used for them; the gold boost trail and the boost aura stay as before. When Super runs out (or the stage changes)
  the normal model, textures and palettes are put back the same frame.
- **Joints:** the Super models have the stage models' skeleton (same joint names and rest positions). Super Sonic lacks only the two
  ankle joints, Burning Blaze lacks the ankles and carries her own tail joints. Each Super model is given the stage model's node table,
  and its draw commands are renumbered to the stage joint numbers, so every stage animation (run, jump, trick, grind, boost, ...) drives
  it unchanged. Feet follow the shin (the ankle joints have nothing to move in the Super models). The matrix stack was checked so no
  kept polygon reads a slot written by a left-out joint.
- **Burning Blaze:** her stage tail is a separate model with its own animation; that stays, drawn with the Burning tail texture. The
  Super model's own tail shape is left out (it would double up). Her flame texture goes into the spin ball's fourth texture slot (same
  size and format). Her head texture has 9 colours where the stage slot has 8 (the next palette followed): its colours are packed
  down to fit (index 0 unused), so nothing spills over the mouth palette (it gave black hair).
- **Palettes:** the game re-sends the player's palettes to VRAM every frame from copies in RAM. Both copies are found (searched across
  RAM, matched by the stage palette's bytes) and get the Super colours too; Blaze's copies lie after her model file, which the m174
  test build missed.
- **Seamless return:** all saved bytes are put back in reverse order (palette slots overlap), which fixed a white Blaze after Super.
  Checked: normal Sonic / Blaze from the next frame on, and the swap again after spinning (the spin ball has its own model).
- **Files:** wide/supermodels/sra_super_son.bin, sra_super_blz.bin (made by tools/supermodel/build_super.py from the ROM's
  narc/player_lz7.narc and extra/ex.bb). The worker reports the swap in hdr[31] bit 0. SR_SRA_NOSUPERMODEL=1: old behaviour
  (recoloured normal models). SR_SUPERLOG=1: log.
- Next: Rush 1 and Colors Super forms (the user's model packs).

## Addendum 187 - build m175: Super forms in Rush Adventure: ankles, gold spin ball, outline, top-speed float

- **Ankle joints (user: leg joints):** the Super shoes were modelled pointing down (the boss fight's flying pose) and hung from the
  knees, so in the stages Super Sonic / Burning Blaze stood on tiptoe with the shoes sunk into the ground. Each shoe is now moved into
  its stage ankle joint's space in the stage shoe's pose (a pitch about the ankle plus an offset, fitted to the stage shoe's own
  vertices: Sonic -50 deg, Blaze -43 deg; soles on the stage soles), with its normals turned too, and bound to a new matrix slot that
  the stage ankle joint fills, so the game's run / walk / stand animations bend the feet like the normal model's.
- **Spin ball / spindash gold (user):** the Super models have no ball, so the ball kept Sonic's blue. Its two palettes are now
  recoloured to his Super model's gold (blue shades rebuilt as light gold + gold) and swapped in with the body; back to blue when Super
  ends. Blaze's ball is left as it is (she is in flames there).
- **Blue on Super Sonic's back at speed (user):** the 3D outline (edge marking) colour of the player's polygons is navy for Sonic and
  purple for Blaze in the stages; on the gold / red Super models it showed as blue edges, most against the boost aura. While the Super
  model is drawn that outline is dark gold (Sonic) / dark red (Blaze); put back after. SR_SRA_SUPEREDGE=0: kept.
- **Top-speed float (user):** at the two fastest run speeds the boss fight's flight loop (ex_son_fw / ex_blz_fw) plays instead of the
  run: rewritten for the stage skeleton (joints renumbered, the hip at the stage hip height + 0.45, the ankles held in the shoes'
  pointed pose). Standing, walking and the slower runs, jumps, tricks, the ball etc. stay the game's own. SR_SRA_FLOATFROM=n: float
  from run speed n (1 = at every run speed); SR_SRA_NOFLOAT=1: off. (A blended fade was tried: the game takes its animation object
  out of the list when it changes animation, which left the added one alone; the loop is swapped directly instead.)
- **Burning Blaze's tail while floating (user: move it up, keep its place):** her stage tail (its own model and loop) is raised
  1.6 units while she floats (SR_SRA_FLOATTAILUP), so it sits on her instead of below her; back after.
- Not re-checked in a boss arena this build (the spin ball colour change goes wherever the Super model is drawn).

## Addendum 188 - build m176: Super colours no longer leak; Super models in Rush and Colors; Plant Kingdom sprites

- **Super colours on other objects (user, Rush Adventure):** with the real Super model drawn, the per-polygon recolour is off (m174);
  but when the compositor could not find the player's 3D shape in a frame (boost aura, flame dash, screen edge) it fell back to the old
  rule and recoloured the *whole* 3D layer - blue / purple 3D scenery (leaves, plants) turned gold / red for that frame. The fallback
  now never runs while the Super model is drawn (and the Rush boss-arena per-polygon path is off for it too). The palette copies in RAM
  that get the Super colours must now also match the stage model's other palettes at their places (a lone match - another object's
  identical palette - is left alone).
- **Super models in Rush and Colors (user: same method, stages and bosses):** one code path for all three games (srSuperTick):
  - The player render object is found from the stage model file in RAM (its first 32 bytes, stored in the blob) and the word holding
    its model in a render object (followed by the three blend-function pointers); Rush Adventure keeps its player-struct route.
  - Rush: mod/e_son / mod/e_blz on the stage son / blz skeleton. The two skeletons orient their joints differently (the stage joints
    carry rest rotations, the Super ones none), so every Super vertex and normal is carried from its Super joint's rest frame into the
    stage joint's rest frame (both rest poses put the joints at the same places - checked joint by joint). Shoes fitted onto the stage
    shoes (ankle + toe) and bound to the stage ankles. The stage shows face / hand variants 0a-0d by visibility animation; the Super
    model has 0a and 0c: 0b-0d draw the nearest Super variant. The Super shoe texture (256 colours) is converted to the stage slot's 16.
  - Colors: narc/player_ex son_ex on narc/player son (neck = head; it already has ankles).
  - Spin ball gold in all three games (Rush / Colors: same SS / SS03 palettes); the top-speed float in all three: the boss flight loops
    (Rush ex_com_fw, Colors son_ex_fw) re-posed for the stage skeletons (joint poses carried through the same rest-frame change,
    one sample per frame, written with the game's 5-value rotation format, whose last value's bit 0 was found to be the sign of the
    computed sixth element), raised to the stage hip height + 0.45.
  - Rush / Colors keep their stage outline colour; the Colors boss-arena texture recolour (SuperTex3D) is off while the model is drawn.
  - 128 KB at the top of the extended main RAM now hold the Super data (Rush / Colors get extended RAM for it; savestates are
    unaffected - they hold the whole 16 MB buffer).
- Tools: tools/supermodel/retarget.py, animtool.py, rest.py, build_r1col.py (blobs sr_super_son/blz.bin, col_super_son.bin).
- **Plant Kingdom 1 distorted sprites after the water run / vine tunnel (user): not reproduced.** Scripted runs (boost, anti-stuck,
  position warps) did not get past the pits at x 10800 / 14000 to the water section. What was checked on the way:
  - engine-A sprite graphics: the game maps 64 KB of OBJ VRAM in the stages and uses 54-60 KB of it in the first half of the act
    (SR_OBJVRAMLOG=1 logs it every second), so a busier part (water spray + the tunnel's objects, all kept alive across the wide
    view) could run it out; the DS cannot address more without the game's own allocator changing.
  - no two captured sprites from different places draw the same graphics bytes (SR_P2OVERLAP=1 logs any), and affine sprites use
    few groups, none shared far apart (same log) - so far no sign of reused graphics or shared rotation matrices.
  - Next: a quick-save (F5) just before the vine tunnel would let these logs show which of the two it is there.

## Addendum 189 - build m177: Super Sonic's float in Rush and Colors; Burning Blaze in Rush; Plant Kingdom findings
- **User (m176): Super Sonic's top-speed float distorted in Rush and Colors.** Cause: the boss fight's flight loop had been rewritten
  for the stage skeleton (new rest frames, rotations re-encoded in the game's 5-value form); the re-encoded rotations were wrong in the
  game. Fix: the loop is now copied unchanged, and a second copy of the Super model is built with the Super model's own joint frames
  at the stage joint indices ('MDL2' section in the blob, retarget.build(exframes=True)). While the float plays, the player's render
  object draws that second model (+0x9000); otherwise the normal one (+0). The after-image render objects follow the same model.
  Checked: Rush 1 Leaf Storm (Sonic), Colors Tropical Resort (Sonic): clean flight pose, no stretching.
- Reserved extended RAM for the Super data grows to 192 KB in all games (SR_SUPER_AREA): model +0, float model +0x9000, float loop
  +0x12000, Burning Blaze tail joint record +0x2F000. Blobs larger than their slots are refused (logged) instead of overrunning.
- **User: Burning Blaze's model did not show in Rush; the old colour change was still there.** Checked with the level select (stages
  0, 3, 6, 9, 12, bosses 2 and 5) and with the user's own save: the swap happens in all of them. Burning Blaze's palettes now go into
  the game's RAM copies found by the stage file's own palette bytes ('PLO2'); in m176 the older VRAM-bytes search could match a wrong
  place, so the game kept sending its own (stage-Blaze, flashing) colours. Her fire sprites are no longer recoloured by the old 2D
  colour mask while her model is drawn (wideplay: h[31] bit 0 with h[28] == 1). Easy-difficulty model blobs (sr_super_*_easy.bin)
  are shipped too.
- **White outline in Rush:** the Super models carry the stage material's polygon ID (m176), so the outline is the stage colour
  table entry recoloured (Sonic dark gold, Blaze dark red); verified in the Rush runs above.
- **Plant Kingdom 1 sprites (user's F5 state 8b3518b0, before the water run):** played on from the state with right + boost + jumps
  (organic, no warps) through the water run, the vine section and the sky / loop part. Findings:
  - engine-A sprite graphics memory: 61-63 KB of the 64 KB the game maps is in use from the water run on (SR_OBJVRAMLOG=1).
  - sprites' palettes come from the sprite object (+0x50, read by the builder at 0x020807F0); different mushrooms with the same
    graphics using different palettes (orange / lilac / green) are the game's own variants - the same in an unmodified run
    (SR_HOOKS_OFF=1) of the same input.
  - the leaves in the user's video (same leaf shape, colours changing between passes) were not reached on these routes; new debug log
    SR_P2OVERLAP=1 -> 'P2PAL' lines list the palette banks in use and any graphics drawn with several banks (with positions).
  - Next: an F5 state taken while the wrong-coloured leaves are on screen (it holds the palette and object state as it is).
- Debug: SR_P2OVERLAP adds P2PAL; tools/supermodel updated (build_super.pack mdl2=, retarget exframes=, floatanim relocation).

## Addendum 190 - build m178: Super Sonic's eyes; Plant Kingdom sprite palettes and graphics; Burning Blaze diagnostics
- **User (m177): Super Sonic's eyes drawn with a black ring ("eyeliner") in Rush.** The stage models give the eyes their own polygon
  ID (Sonic 33, Blaze 49 against 32 / 48 for the body); m176 copied the ID per material, so edge marking outlined the Super eyes.
  Rush / Colors now give every Super material one ID (the stage body's, the lowest of the bound materials); Rush Adventure unchanged.
  Checked: Rush Leaf Storm, Super Sonic standing: white eye with the red pupil, no ring.
- **Plant Kingdom 1 (user's two F5 states, 'first wrong mushroom' and 'tunnel'): cause found.**
  - The big mushroom drew with sprite palette 15, which holds the ring / item colours. Rush Adventure's engine-A sprite palettes
    are handed out per palette id from 13 slots (3-15; table 0x021399aa: id + reference count per slot, allocator 0x02075124, release
    by slot 0x02074fc4). With the objects the wide view keeps alive the table fills up, and a full table returns slot 15 without
    loading the colours. The game itself fills 10-13 of the slots there (several ids carry identical colours: the small mushrooms
    used three slots with one palette).
  - Sprite graphics (1024 blocks of 64 bytes, run table 0x0213a99c, first-fit allocator 0x02078c74) were also checked: 223 / 466
    blocks free in the two states, but 15-17 live sprite objects point into freed blocks (objects whose graphics were given back
    while the object stays) - the broken vine pieces in the tunnel state are of this kind.
  - Fixes: (1) a freshly loaded sprite palette equal to one already in a used slot gets that slot (its count +1, the new slot freed
    again) while 4 or fewer slots are free (SR_PALDEDUP_FREE, -1 off); (2) the memory guard also watches the sprite resources: with
    one free palette slot or under 48 free graphics blocks in one run, no wider spawning; with none / under 24, the DS keep range
    (far objects end and give their slots / blocks back), with hysteresis (SR_NO_SPRGUARD=1 off; SR_SPRLOG=1 logs SPRGUARD /
    PALDEDUP / PALFULL lines). A 3000-frame organic run from the user's earlier state through the water run, the vines and the forest
    had no full palette table.
  - Objects that already hold slot 15 in a saved state keep it until they respawn.
- **Burning Blaze in Rush (user: still the old colour change).** In every test here (level select stages 0-12, bosses 2 / 5, the
  user's save) the swap happens once she lands after the Super jump (the jump ball is its own model). The
  user's run never swapped. The worker now always logs the swap ("SUPERMODEL ... render object ...") and, while Super is on without
  a known player model, the model files it sees ("no player model found"); the file start is compared without its size word.
- Debug: SR_P2DUMP=frame (every captured sprite entry), SR_PALDUMP (palettes + OAM at SR_RAMDUMP_AT), SR_PALDBG.

## Addendum 191 - build m179: handoff; perf log header; Plant Kingdom state cec409d2
- User (m178): everything Super works in all three games. Open: in Rush Adventure boss arenas Super Sonic's spindash shows the
  spin ball, not the angled spindash pose (possibly the arena's normal behaviour - to be checked against plain Sonic).
- User perf log (m178, Rush Adventure boss 1, x4): about 58 fps. Compose alternates ~2.5 ms / 12-15 ms (3D every second frame);
  the presentation was the SDL path. The log header's status call crashed (glGetError without a current GL context on that
  thread): fixed in native3d.cpp. The header now also says whether the direct window is off in the settings and why.
- Burning Blaze's model drawn: the Super-step player labelling is skipped (nothing of hers is recoloured); Super Sonic keeps it
  (his 2D boost aura uses the body mask). SR_SUPER_LABEL=1: old behaviour.
- Plant Kingdom state cec409d2 (user: still broken): 6 palette slots free at load (no full table); the lilac / green mushrooms use
  slots 9 / 6 with palettes the game loaded for ids 0x1a / 0x1b (same stem, different caps) - the game's own variants as far as
  can be told. Theories and the plan for the next agent: HANDOFF_M179.md.
- New file HANDOFF_M179.md: state, Plant Kingdom theories, graphics sweep plan, optimisation plan, build / package steps.

## Addendum 192 - build m180: final QA pass (launcher, Colors boss toggle, Rush Adventure sprite palettes, sweep)
- **Launcher:** all three games now read "Widescreen - full support".
- **Colors bosses (user):** the F2 entry "Widescreen bosses (beta)" is removed from the Colors cheat menu, so Colors boss arenas always
  use the two-screen layout (the 16:9 arena could not show both screens' content continuously at 60 fps). Nothing else in the boss
  code changed: the vertical / horizontal screen layout option and the full-resolution two-screen path (up to x4) work as before.
  The old 16:9 arena code is still there (SR_COL_BOSSWIDE=1 or `--cheats bosswide`, test only). Rush Adventure keeps its F2 toggle.
- **Rush Adventure sprite palettes (Plant Kingdom wrong colours):** an organic Plant Kingdom run with m179 filled the engine-A sprite
  palette table once (PALFULL: an object drew with slot 15, the ring colours). The sprite guard acted too late (level 1 at 1 free slot,
  level 2 at 0; several objects spawn in one frame). New defaults: level 1 (no wider spawning) at 3 or fewer free slots, level 2 (the DS
  keep range) at 1 or fewer (SR_SPR_PAL1 / SR_SPR_PAL2 still override). Same run with m180: no full table.
- **Stale sprite graphics (handoff theory 1) measured:** with SR_SPRLOG=1 every captured Rush Adventure world sprite is checked against
  the graphics run table (object = r10 at the slot hook, +0x44 graphics address, +4 engine; block = ((addr - base) / 32 >> shift) -
  offset, tables in the literal pool at 0x02078D58). The SPRGUARD line now ends with "stale-graphics entries N of M"; STALEGFX lines
  name the first 40. Two Plant Kingdom runs (5000 frames, ~2000-3300 entries per second): 0 entries in freed blocks.
- **Rush 1 Huge Crisis crane drawn twice (user state 48ab61f7 at the crane):** while the crane carries Sonic its 3D model
  (mod/gmk_crane.nsbmd) swings on the 3D engine (A) and a flat 2D crane arm with hook (act/ac_gmk_crane.bac, palettes 5 / 6) stayed
  behind it. Rush 1 shows 3D on one DS screen only, so the game draws its 3D gimmicks (crane, glider, hand, rope, slide, table, wheel)
  as 2D stand-ins on the other screen's engine (B). Both engines see the whole view in the capture, so an engine-B world sprite whose
  tile / palette / size key has no engine-A copy anywhere is such a stand-in and is now left out (after the m171 rule that drops
  B copies of A objects). Act-start / respawn banner frames are excluded (the name row on the white card is an engine-B-only row from
  the 20.12-cell builder 0x2B40). Checked: the crane state (one crane, no flat copy), Leaf Storm 1 (nothing dropped), Altitude Limit 1
  (only the cloud-bank rows, which are drawn from the DS screen anyway: frames identical). SR_R1_KEEPBONLY=1: old behaviour;
  SR_R1_BONLYLOG=1 logs what is dropped.
- **Test helper:** SR_TELEPORT=frame:x:y,... (Rush 1) puts Sonic at a world position (same four position copies as SR_ANTISTUCK).
- **Scripted Rush Adventure level jump without a Stage Select save:** script runs/sramenu.txt (Start, then A through the hub into the
  Stage Select) plus SR_SRA_JUMP=1 and --jump-at 450:IDX:0 loads act IDX (checked: 0 -> z11, 7 -> z31). Forcing a boss index this way
  crashes the game while loading (the menu chose an act): use the worker's own touch route for bosses.
- **Sweep (all three games, every act from its start, Sonic, anti-stuck, rings / lives cheats; Rush 14 acts, Rush Adventure 14,
  Colors 13):** no crashes. Rush Adventure: no full palette table, no stale-graphics entries in any act; fewest free palette slots
  per act 2-12 (level 1 briefly in 5 acts, level 2 never). Contact sheets showed no broken sprites. Checked and found to be the games'
  own: the cracked grey column beside the Wisp capsule in Tropical Resort 1 (a breakable block, 8 affine entries), Blizzard Peaks'
  white sky, Coral Cave's light water band.
- **Speed:** the Colors boss arenas now always take the two-screen path (no wide arena compose). The new build number makes the game
  try the direct OpenGL window again if an older build had switched it off automatically (the m178 perf log ran on the SDL path:
  flip 11.9 ms of a 17.2 ms frame). No other CPU-side change was measurable here (the VM has no GPU: native 3D is software GL and the
  GPU compositor falls back to the CPU path, so the user's 4K path cannot be profiled here).
- **Package cleanup:** old development scripts the game never imports are left out of the Windows package (armdis, dbg_live,
  findwin2, fit_par, make_clip 1-3, objaudit, probe_cam, rendermaps, sr_play, sr_play2, sr_wide, verify_bg1_vram, verify_layers);
  they stay in the source zip.

## Addendum 193 - build m181: frame pacing (user perf logs, direct window)
- User logs (m180, RTX 3080 Ti, x4): the direct OpenGL window now starts by itself on every launch (no F1). Flip fell from 10-12 ms
  (SDL) to ~1.3 ms in the stage frames. Rush Adventure Dino boss with Super: still 57.7 fps, frames alternating ~14 / ~20 ms
  (3D every second frame), not quantized to 16.7 ms: the loop was paced by pygame's clock.tick(60), used whenever the desktop is not
  exactly ~60 Hz (or VSync is off). tick(60) pads a short frame to 16.7 ms but never gives back what a long frame took, so a 20 + 10 ms
  pair cost 36.7 ms instead of 33.3.
- New pacer (_pace60): each frame ends at its slot on a fixed 60 Hz schedule (sleep, then a short spin for the last ~1.5 ms); a light
  frame makes up for the heavy one before it; more than 2 frames behind restarts the schedule (no burst after loading / a hitch).
  Simulated with busy work: 20/10 ms and 20/6 ms alternation 59.9 fps (tick(60): 54.5), steady 12 ms 60.1 fps, 21/15 ms 55.1 (53.1).
  The ~60 Hz desktop + VSync path (VSync paces the loop) is unchanged.
- Rush Adventure Dino boss spindash (user state 41120db7): the state is already Super, so plain Sonic cannot be compared from it;
  Super Sonic charges as a gold spin ball with the white dust cloud.
- Open (not changed, needs a GPU to verify): in the Rush Adventure hub's two-screen frames the per-screen hi-res match reads the 1x 3D
  render back every second frame (~8 ms stall, sh-render1x); an asynchronous readback one frame late would remove it.

## Addendum 194 - build m182: pacing rollback with VSync on; refresh rate in the perf log header
- User log (m181, Dino boss with Super): 46.9 fps (m180: 57.7). Present ("flip") took a steady 23-24 ms on light frames with 40-60 ms
  spikes. Either the m181 deadline pacer fought the VSync swap (two clocks), or the session itself differed: it opened as a 1632x916
  window and became borderless 1920x1080 three seconds later; after that re-creation the renderer's context no longer shared objects
  with the window (direct_gl_log: "shared 0 (share gen 2/2)"; frames still drawn through the own context).
- m182: with VSync on the loop paces exactly as m180 did (VSync alone on a ~60 Hz desktop, else clock.tick(60)); the deadline pacer is
  used only with VSync off, where nothing else paces the loop.
- The perf log header now names the desktop refresh rate(s), VSync and the pacing used ("pacing vsync / tick60 / deadline60"), so the
  next log tells which path ran.
- User (m181): the Rush Adventure boss spindash is the same with and without Super in all three games: closed.

## Addendum 195 - build m183: perf log names the cause of long frames
- User logs (m182, 60 Hz desktop): VSync on = "pacing vsync"; Dino boss 57.3 fps, flip (own-context present) 21.5 ms average, ~31 ms
  even in the hub (the driver holds ~2 frames). VSync off ("pacing deadline60"): flip ~1 ms, hub exactly 60.0 fps, boss 90% of
  frames on time (p90 17.6 ms) but one compose of ~73 ms every 60 frames exactly (118 of 7126 frames, 7.0 s of 124 s: all of the
  missing 2.7 fps). n3 (native 3D) is ~0.5 ms in those frames and no logged section covers the time.
- Ruled out here: Python garbage collection (SR_GCTIME: two collections over 2 ms in a 700-frame boss replay, not periodic), the Super
  lookup rebuild (SR_LUTLOG: none in either boss mode), anything in the code on a 60-frame period. Not reproducible in this VM (software
  GL: every boss frame 75-240 ms).
- m183: while F3 records, each perf log line also lists per-function times ('f-<name>=ms': _compose, compose_boss, compose_view,
  place, place_view, hud_split, fade, is_paused, sra_boss_sky, dense, col_match_bg, screen_hires, join_screens, paint_layers, and
  native3d render / fetch / hires / present / overlay / set_lut / up_bgra) and garbage collections per generation ('gc0/gc1/gc2=ms').
  Off when F3 is off (one flag test per call).
- Development switches: SR_COMPLOG=1 (compose ms per frame), SR_GCTIME=1 (every collection over 2 ms), SR_LUTLOG=1 (lookup rebuilds).

## Addendum 196 - build m184: m183 crash fixed
- User (m183): the game crashed while the Dino boss loaded, with F3 recording. Cause: the perf log line (main thread) walked the
  section table with a generator while the compose thread added keys to it; m183's per-function keys are first added when a new code
  path first runs (the boss), so "dictionary changed size during iteration" ended the game. Confirmed with a two-thread test (8 errors
  in 2000 walks; 0 with a snapshot).
- Fix: the line walks a snapshot (list(items)), every m183 key is created before the game runs, the compose thread's own SECT prints
  use snapshots too, and the whole F3 overlay / perf line is guarded: an error there is printed once and ignored.

## Addendum 197 - build m185: Rush Adventure boss sky search (the 60-frame hitch)
- User log (m183, Dino boss, 16:9 arena on, Super, VSync off): every long frame (~73 ms, every 60 frames) was spent in sra_boss_sky
  (f-sra_boss_sky=69-76). The sky behind the 16:9 Rush Adventure arenas is placed by matching the DS screen's sky rows against the
  zNboss panorama: every arena frame tried all 512 horizontal places (~4 ms on the user's PC) and every 30th arena frame every vertical
  place too (17 in the Dino arena = ~71 ms; Blizzard Peaks 65 and Pirates' Island 81 places: ~260-340 ms hitches there). In the Dino
  arena the sky never matches at all (difference ~187000 against the limit 76800): all of that work changed nothing.
- New search (SR_SKY_OLD=1: the old one): tracked. Each arena frame tries the current vertical place plus ceil(N/30) others in
  rotation (all covered every 30 arena frames, as before), each within +-32 px of the current horizontal place. Loss (no match, or 4x
  worse than the locked level): one full search right away. Never matched (Dino): one vertical place with all horizontal places every
  4th arena frame. First arena frame of a scene: the full search (load / fade).
- Checks: user state (Dino, 16:9, Super, 174-224 calls): same placement as the old search on every call; time 11.6 -> 3.7 ms mean here,
  calls over 20 ms 8 -> 1 (the scene's first). Synthetic arenas from every panorama (random horizontal drift, a 40 px vertical jump):
  new 1.4-3.7 ms mean, no calls over 20 ms except one full search right after the jump in Pirates' Island (old: 13 per 400 calls, up
  to 373 ms); right place 379-400 of 400 (old 390); the new place is found 0-21 frames after the jump (old 10).
- Also: only the sampled screen pixels are converted (was the whole screen every call).

## Addendum 198 - build m186: direct window not switched off by a quick quit; Colors backdrop palettes cached
- User (m185): rock-solid 60 fps through the whole Dino boss fight (log: SDL path, VSync on: hub 59.8 fps, boss 59.0 over 10170 frames,
  2 frames over 30 ms). The sky search was the whole hitch.
- That session ran on the SDL path: settings had direct_gl false / direct_gl_auto m185. The first m185 start logged only frame 1 in the
  direct window, and the next start took that for a failed start (direct_gl_pending still set) and switched the direct window off.
  Now a normal exit after at least one direct frame clears the pending mark (atexit), so only a native crash or a killed hang falls
  back to SDL. The new build number also makes the game try the direct window once more.
- The sky fix only applies to Rush Adventure (its 16:9 arenas are the only place a backdrop position is searched). Rush 1's final boss
  backdrop is copied from the screen (no search); Colors bosses use the two screens. Colors' tutorial / mission / extra-stage backdrop
  match (col_match_bg) decompressed every zone backdrop's palette on every frame while the stage faded in (up to 120 frames): the
  palettes are now decompressed once per file. Checked: the same backdrop is chosen for z11-z51 test palettes.

## Addendum 199 - after m186: direct-window log; Plant Kingdom vine tubes (findings, not fixed)
- User log (m186, direct window, VSync on, 60 Hz): Dino boss 59.9 fps (9502 frames); hub 54.5 fps (SDL: 59.8). The hub's remaining
  cost is the per-screen hi-res match: the hub shows 3D every second frame and alternates newest / previous list 50/50 (SR_SCREENLOG:
  ds0 161/161, ds1 285/286), so on half the frames the list that arrived this frame must be read back at once (sh-render1x ~8 ms,
  no earlier frame to prefetch in). Removing it needs the match on the GPU. Not done (SDL path already 59.8 there).
- Plant Kingdom 1, diagonal vine tubes after the vine loop (user's earlier video: broken pieces at the bottom of the vine loop;
  reproduced in the sweep run s0, view x ~9250, y ~630 at frame ~4030): the tube is cut by a vertical line and a staircase gap shows
  the sky beside it. The tubes are not in the ROM terrain: zXY_map layers 2/3 have only the bare diagonal slopes there (rendered with
  the viewer). The game builds the tubes at run time into the DS BG map around its own screen, so the wide view has them only inside the
  DS screen (in the measured frame the cut sits at the DS screen's right edge, view x ~500; DS screen = view x 246-502). z11_map.narc
  sub-file 4 is a BAC (sprite animation) file, sub-file 0 a sparse 366x35 table: candidates for how the tubes are placed. Fix (not
  started): find the tube gimmick (object type / its BG writes) and draw the tubes for the whole view.

## Addendum 200 - build m187: hub / menu screens in the direct window at 60 fps
- User logs: in the direct window the Rush Adventure hub ran 54.5 fps with VSync on, but 60.0 fps with VSync off (m182 log), and
  59.8 on the SDL path. The two-DS-screen picture (hub, menus, cut-scenes: the 'ds' screens path) reads a 3D render back every second
  frame; with own-context presentation the swap is in the same GL context, and a read after a VSync swap waits for the display
  refresh (the ~8 ms sh-render1x stalls).
- m187: frames composed through the 'ds' path are presented without VSync (the swap interval is set per present, changed only when it
  differs) and the loop paces them with the 60 Hz deadline pacer; stages and boss arenas (also the two-screen arenas: fast motion,
  tearing would show) keep VSync. Only in the direct window (the SDL path never had the stall). SR_SCR_VSYNC=1: VSync on these screens too.
- Not measurable here (no GPU / no Windows); needs a user log of the hub with VSync on.

## Addendum 201 - build m188: Plant Kingdom vine tubes complete again (m180 guard thresholds reverted)
- m187 hub check (user log, direct window, VSync on): hub 60.3 fps over 5554 frames.
- Plant Kingdom vine tubes (Addendum 199): the tubes are sprites, not BG. Each 32-px tube segment is its own object with two sprite
  entries (palette 13; SR_LAYDUMP=frame saves the frame's 3D / sprite layers; P2E dump lines now end with the builder's object pointer
  when SR_P2_OBJDBG=1). The missing segments were objects that did not exist: the sprite guard was at level 1 (no wider spawning) and
  briefly 2 (DS keep range: far objects ended) - m180's thresholds (level 1 at <= 3 free palette slots, level 2 at <= 1) kept the guard
  on in ~29% of Plant Kingdom samples (m179's 1 / 0: 4%). Replays from one state (SR_STATE_DIR, the same inputs): with 3 / 1 the tube is
  cut and a spring, plants and a mushroom item are missing; with 1 / 0 all are there. The PALFULL that motivated m180's change happened
  once, in the attract demo; none on this route with 1 / 0. The defaults are back to 1 / 0 (SR_SPR_PAL1 / SR_SPR_PAL2 override);
  palette dedup and the stale-graphics counter stay. Addendum 199's "built at run time into the BG" conclusion was wrong.
- Debug: SR_BGADUMP=file with SR_RAMDUMP_AT=frame writes engine A's BG VRAM (512 KB) with DISPCNT / BGCNT / scroll.
- Re-sweep of the 14 Rush Adventure acts with m188 (same route and script as the m180 sweep): no full palette table, no stale-graphics
  entries, no crashes in any act. Guard active (level 1+) in 60-frame samples: Plant Kingdom 1 3/77 (m180: 19), Coral Cave 2 5/77 (13),
  Haunted Ship 1 / 2 0 (2 / 6), Sky Babylon 2 0 (1), all others 0. Fewest free palette slots: 1 (Plant Kingdom 1, Coral Cave 2), never 0.

## Addendum 202 (m189): Rush Adventure objects missing / not working (Plant Kingdom 1, user video)

- Root cause: the sprite guard (m177) raised the memory guard to level 2 whenever the engine-A palette table was full. Level 2 shrinks the
  keep range to the DS one, so every object past the DS screens was deleted. Deleting an object puts its layout entry back (x byte 0xFF ->
  original), but the SRA spawner (0x020383CC, flag 4) skips every entry inside the camera rect it already covered, so the deleted springs,
  vine tubes and gimmicks were never created again: no sprite and no collision until the player left and re-entered that area.
- Evidence (same script, wide vs no-widening reference): reference has the type-74 object at (9408,1448) at f4445 (entry 0xFF); m188 had no
  object (entry 0xC0) after "MEMGUARD f4388 level 2 ... palette slots free 0, largest free graphics run 249". Every level-2 trigger in the
  act came from the palette table, never the graphics runs or the heap.
- Fix: the sprite guard is capped at level 1 (no new wider spawning; objects already alive are kept). Only the heap guard can still reach
  level 2, and now only after 2 low-heap frames in a row (a one-frame 8-byte reading mid-act, 1 MB free the next frame, used to trigger it).
  SR_SPR_KILL=1 restores the old behaviour. MEMGUARD log lines now give the reason (palette slots free, largest free graphics run).
- Check: RAM dumps every 150 frames over Plant Kingdom 1 (51 dumps), layout entries inside the view that have no live object:
  reference 175 (gimmick list 35), m188 213 (41), m189 157 (37). No crashes, no full-palette visual breakage.

## Addendum 203 (m190): wide views beyond 16:9 (user video, 21:9): sprites drawn away from their objects; sprite palettes without a limit

- Root cause of "objects missing / not working" at 21:9: the single-emulator worker captured sprites for a fixed 704 px view with the DS
  screen at x 213 (the 16:9 layout); nothing passed the real view to it. At 910 px (21:9) the DS screen sits at x 327, so every world
  sprite was drawn 114 px left of its object (springs, capsules, rings, vines: touching the picture did nothing, the real object was
  elsewhere), the DS HUD showed a second time at x 213, and sprites in the outer ~100 px each side were never captured. Rush, Rush
  Adventure and Colors all used it. wideplay.py now passes SR_P2_OX = the view's DS x and SR_P2_W = view width + 21 (16:9: 213 / 704,
  unchanged). Rush Adventure's spawn range follows the view (max(256, XL + 32)), keep range 144 beyond it (16:9: 256 / 400, unchanged).
- Virtual sprite palette slots (Rush Adventure): the 13 engine-A palette slots no longer limit objects. A palette that finds the table
  full is loaded through slot 15 (saved and restored at once), kept in the worker (64 slots), and the object gets slot number
  0x10F + 16 k (low bits 15: the DS's own OAM and any unhooked write only touch slot 15). Allocator, release (0x02074fc4) and colour
  adjust (0x02075488) are hooked; only callers that keep the slot in their sprite get one (strh r0 -> [obj + 0x50], and the generic
  helper 0x02074030). The capture marks such entries (pad high byte = k + 1) and the drawer (srfast.c / native2d.py) uses the virtual
  palette sent after the OBJ palettes. With them free, the sprite guard no longer stops spawning on palettes (graphics runs stay
  >= 190 free blocks at 21:9). SR_NO_VPAL=1: off. SR_VPTEST=n: real slots below n only (test; colours checked equal to the normal run).

## Addendum 204 (m191): user's F5 state + video (Plant Kingdom water section): sprite graphics memory limit lifted; palette fixes

- From the user's state, Rush Adventure's engine-A sprite graphics pool (allocator 0x02078c74: 1024 runs of 64 bytes = the whole
  64 KB of bank E, the only bank mapped for engine-A sprites) ran down to 24 free blocks around the water / rail; the guard then stopped
  wider spawning, and a failed allocation returns 0x020E5A28(0) (not 0) as the graphics address: objects without their graphics.
  Lifted: melonDS keeps engine-A sprite pages with no bank mapped (0x06410000-0x0643FFFF) in AObjExtMem (GPU.h read / write), and a failed
  engine-A allocation is placed there (blocks 1024-4095, own run table; free 0x02078d6c and reset 0x02078c54 handled). The capture passes
  the tile's high bits (mgr bits 10-11, from the sprite's graphics address [obj + 0x44]); srfast.c / native2d.py read 256 KB. The guard
  counts the extra blocks, so it no longer fires on graphics either. Test SR_VGTEST=500 (own pool 500 blocks): 33 extra allocations,
  frames identical to the normal run. SR_NO_VGFX=1: off.
- Virtual palette slots: the table now lives in the emulator's RAM buffer (0xF00000; graphics run table 0xF10000, pages 0xF20000), so
  F5 / F9 states and resyncs keep it. In m190 it was outside the state: after loading a state, sprites using a virtual slot drew black
  (the user's state: the vine-end bud, the propeller enemy). States saved with m190 keep that until the object is created again.
- Colors: the same virtual palette slots (allocator 0x0213F85C in its overlay, same code as Rush Adventure; hooks checked every call).
  Test SR_VPTEST=6: 16 virtual slots, frames equal to the normal run except animation timing.
- Not yet: Rush 1 palettes (different allocator 0x0206CCCC, palette kept in the sprite as attr2 bits), Rush / Colors sprite graphics,
  Colors' heap (its heap guard still fires at < 48 KB free: Colors' object heap is not in extra RAM yet).
- From the user's state, wide and plain-DS ranges gave the same play (A/B, 4 input patterns, identical paths).

## Addendum 205 (m192): sprite graphics limit lifted in Rush and Colors, Colors palettes, Super palette leak

- Sprite graphics beyond the 64 KB bank (m191's Rush Adventure fix) now in all three games, one code path (VGCfg):
  Rush Adventure allocator 0x02078C74, Colors 0x02059248 (same code, overlay), Rush 0x02039C18 (one pool struct per engine: runs +0x98,
  off +0x898, cap +0x89A, shift +0x94). The sprite's graphics address (for the tile's high bits): [obj + 0x44] (Rush Adventure,
  Colors) / [obj + 0x34] (Rush) - found by scanning the builder structs (100% matches). Free: the game's "no graphics" value is
  OS arena lo ([0x027FFDA0]), not 0 (m191 wrote a run entry at a wild index on free: fixed). A per-frame check clears the extra run
  table when the game's own table is empty (scene change). Tests SR_VGTEST (own pool cut to 300-500 blocks): Colors 46, Rush 175 extra
  allocations, frames identical to the normal runs.
- Colors palette slots: as Rush Adventure (m191). Rush 1: NOT done - its allocator (0x0206CCCC) differs (palette kept as attr2 bits in the
  sprite [+0x44 / +0xD8]; fades work on per-object palette structs that may index buffers by slot). PALUSE log (SR_SPRLOG) watches it.
- Colors object heap in extended RAM: built (0x02052EC4 hook, 1 MB at 0x02410000) but OFF by default (SR_COL_EXTHEAP=1): an A/B in
  Planet Wisp 1 with identical player paths left an Egg Pawn standing that the plain build destroyed - objects in the window may not
  collide in Colors. Colors' heap guard (< 48 KB free) therefore still fires (3 times in 2600 frames of Planet Wisp 1).
  Fixed on the way: Colors' player pointer check (inRam9) and rdC (mo9) for pointers in the window, affine parameters from the window.
- Super palette leak (user video, Rush Adventure: a 3D arch striped red next to Super Sonic): the Super palettes were forced into
  their VRAM slots every frame whenever the slot differed from them. Now only when the slot holds the stage palette again (the game
  re-sent the player's colours); other colours there belong to another model (the game re-laid its palettes out). SR_SUPER_PALFORCE=1:
  old. Not reproduced (scripted runs do not reach that 3D section); normal Super play is pixel-identical to the old rule.

## Addendum 206 (m193): sprite draw order with virtual palettes; Super colours bound to the player's own sprites; boost dust

- **Sprite layering (all games with virtual palettes, Rush Adventure / Colors):** the worker sorts each captured list by the game's sort
  bucket (P2Ent pad), but since m190 the pad's high byte also carries the virtual palette (k + 1). Sprites drawn with a virtual palette
  were therefore sorted behind every other sprite of the same priority (found with a forced-limit A/B, SR_VPTEST=4 SR_VGTEST=150,
  Plant Kingdom 1: a plant drawn in front of a tree trunk it should sit behind). Now sorted on the low byte only. Plant Kingdom 1:
  forced-limit and normal runs are frame-identical again (were 25 frames different).
- **Engine-B pieces of a virtual-palette object** (Machine Labyrinth mine cart: one slot number for both engines) drew black with the
  B slot 15; srfast.c / native2d.py now give them the virtual palette too.
- **Super 2D colours by identity, not distance (user: Super colours must never bleed onto other objects):** the old Super step recoloured
  sprite shapes touching the player's 3D body (grass, a ring's inside, splashes turned half gold) and missed aura pieces and the dust
  trail behind him (user video: blue jagged pieces trailing Super Sonic after a boost). The worker now puts the sprite object (low 16
  bits) in P2Ent mgr bits 16-31 for Rush Adventure / Colors (Rush keeps the builder PC there). The compositor (_aura_objects) learns the
  player's effect palette (slot + virtual palette) from the semi-transparent object hugging the body (the boost aura: 4-6 rotated pieces,
  one object), votes per scene, and recolours whole objects drawn with that palette near the player (aura, boost burst, the dust left
  after a boost) - nothing else. Burning Blaze with her own model is still left alone (m177). SR_AURA_NOOBJ=1: old rule; SR_AURAOBJLOG=1.
- **Launch pad (user screenshot, act start):** its yellow / magenta / grey rings are the game's own: the plain-DS reference worker
  (--check, SR_SAVE_REF) at the same frame shows the same colours with normal Sonic, and with the Super model files removed
  (SR_SUPERMODEL_DIR=empty) ours is unchanged. Not a leak. The 3D side was audited: with the Super model drawn (hdr[31] & 1) no 3D pixel
  is recoloured (the whole-layer fallback and the per-polygon recolour both skip), the texture palettes are only rewritten while the slot
  still holds the stage player's own palette (m192), and the boost trail recolour touches only untextured translucent blue polygons.
- **Found and NOT changed (the game's own):** Plant Kingdom 2 vine trunks drawn pink/purple. The allocator shares a palette slot by id
  alone and that id carries other colours elsewhere in the act; the plain DS game draws them the same way (reference worker, 0'38).
  SR_PAL_SPLITID=1 splits slots by colours (experiment, off).
- **Open (forced-limit tests only):** with SR_VPTEST=4 the "GO!" banner and a Machine Labyrinth rail draw with wrong colours: palettes
  the game animates by writing the slot directly are not followed by a virtual slot. At 16:9 virtual palettes are rare (2 loads in a
  Plant Kingdom 2 run) and act-start palettes are always real.
- **Tools / debug:** SR_CHECK_SELF, SR_CHECK_DUMP (DS-window compare dumps), SR_SAVE_REF (reference worker screens), SR_BLENDLOG,
  SR_P2SYNC (captured list vs hardware OAM: identical every frame), SR_P2DUMP=a-b (range, prints affine params), SR_VPDUMP=frame
  (real / virtual palette tables), SR_VPLOADLOG, SR_P2_NOOBJID. SR_RAMDUMP_LIST now includes the extended RAM (object heap).
- **Build:** the Windows cross build now uses llvm-mingw 20250114 (zig was not reachable); the zig script works with wrappers in
  /opt/zigmingw/bin pointing at llvm-mingw. native3d.dll is linked -static (llvm-mingw otherwise imports libc++.dll / libunwind.dll).

## Addendum 207 (m194): Super colours on the 3D vines (user video + F5 state, Plant Kingdom 3D vine section)

- **Cause:** the full-resolution native 3D path (only active at 3D scale > 1, the user's 4x) still received the Super step's screen-space
  recolour mask while the Super model was drawn: n3st['rec'] = the player's 3D "blob" = every 3D pixel joined to him in his window box -
  the vine he stood on - and the hi-res pass ran the Super colour function over it (a red box around Super Sonic). The 1x path had
  already skipped it (m174), so 1x test runs never showed it. Reproduced from the user's state with SR_NATIVE_SCALE=2 and
  SR_HIRES_SAVE (new debug: saves the full-resolution picture every SR_HIRES_EVERY frames; channels are BGR).
- **Fix:** with the Super model drawn (hdr[31] bit 0, all three games) the hi-res recolour mask and its colour function are cleared:
  no 3D pixel is recoloured anywhere. The shield drop is unchanged. SR_N3SUP_MODELREC=1: old; SR_N3RECLOG=1 logs the mask per frame.
- **Checked:** the user's state at 2x: vines keep their colours; Rush Leaf Storm 1 and Colors Tropical Resort 1 with Super at 2x: no
  recolour outside the model (Colors rail identical with Super off).
- **Test note:** Super in all three games turns on with A then B within 45 frames, 50+ rings (harness csup.txt); Super is not in a
  state file, so after --load-state-at use hold3.txt.

## Addendum 208 (m195): act-clear results in all three games, Rush 1 goal ring, Super rings on Colors' glider, Rush 1 Super sprites

- **Results screens -> the DS's two-screen layout (Rush 1, Rush Adventure; Colors already did):** they were composed into the 16:9 stage
  view, where their screen-fixed sprites and BGs from both screens landed on the stage picture (Rush Adventure: bars, bonuses and the
  material banner scattered; Rush 1: the panel over the sky with half bars). The results phase is now classified 'other', so the two
  DS screens are shown as they are (as the user called Colors' layout fine). Detection (_results_scene): Rush 1 - worker hdr[30] bit 5
  = act-clear state byte 0x022C4581 == 6 and engine A's BG set-up changed since (the results scene; the run-out after the ring stays in
  the stage view); Rush Adventure - engine A shows only BG0/BG1 and engine B turns its OBJ window on. SR_NO_RESULTS2=1: old.
  (_extend_banners, stretching the bars to the view, is kept but is not reached any more: the bars' bodies are BG, not sprites.)
- **Colors results, Sonic's screen:** the screen shows its 3D brightened (BLDY / master brightness, c + (255 - c) x 0.25), so no
  exported 3D list matched it (score ~0.21 < 0.35) and that screen stayed 1x / blurry at 4x while the other was full resolution.
  _screen_hires now fits the brightening on the opaque pixels when the plain match fails, re-scores (0.96), and applies the same
  brightening to the hi-res 3D pixels (_bright_hi). SR_SCREEN_NOBRIGHT=1: off; SR_SCRLOG=1 logs scores.
- **Rush 1 giant goal ring broken into strips** (and any sprite on a late frame): when the game finished a sprite list after the
  emulated frame ended, the capture still had the previous list while the hardware OAM and the just-uploaded graphics were the new
  frame's. If the list in progress matches the hardware OAM entry for entry, it is taken as complete. Goal ring: 80 of 80 frames clean
  (2 broken before). Triggers ~15% of frames in Rush 1, ~3% in Colors, never in Rush Adventure. SR_P2_NOLATEFIX=1: off; SR_P2_LATELOG.
- **Slowdown at the goal / results:** none measured here (compose 25 ms in play and on the results; single 100+ ms spikes occur
  anywhere in this VM). To confirm with the user's perf log.
- **Super Sonic lost his rings to mines on Colors' hang glider (user state):** the glider's hit handler scatters the rings (bl
  0x02147558 at 0x0218AE00) past the Super body defence. While Super no rings are scattered and the count is restored after the call.
  Checked with the user's state: 88 -> 87 (normal drain) instead of 0 and a ring burst. SR_COL_SUPER_GLIDERRINGS=1: old.
- **Rush 1 Super sprites by identity:** the m193 rule (only the player's effect palette turns gold, no sprite touching him) now also
  in Rush 1, with each captured entry as its own object (Rush's capture carries the builder PC in those bits).
- Test helpers: SR_COL_TP=frame:x:y (Colors teleport); SR_HIRES_SAVE also writes two-screen hi-res frames (t/u*.png); SR_CLSLOG.

## Addendum 209 (m196): Rush 1 results slowdown; Coral Cave findings (not fixed yet)

- **Rush 1 act-clear results at 4x ran at ~27 fps** (user perf log, frames 13227-13600: compose 36 ms, n3 0). Since m195 the results
  are a two-screen scene; its 3D (Sonic posing) goes through screen_hires with tags 'ds0'/'ds1', which were never GPU-resident: every
  frame read the 4x frame back, joined and re-uploaded it (here 14-16 ms at 4x on llvmpipe). _scr_gpu now keeps 'ds' screens on the
  GPU while _RESNOW (results scene) is set, in all games. Rush 1 arenas are unchanged (m158). Untested on a real GPU here;
  SR_RES_READBACK=1 restores the readback. SR_TIMELOG is now line-buffered.
- **Coral Cave (Rush Adventure zone 3, user video + state 969e03fa, frame 1340 after load):** a bright cyan band with a stair-shaped
  top edge and dark blue checker areas fill the cave where the plain-DS reference shows the teal cave backdrop; a stray water-surface
  line crosses the floor underwater. Ruled out: the backdrop rows (SR_RYLOG: rows 214-314, all cave picture), SR_BD_ONEPIC,
  SR_NO_WATERLINE, SR_SRA_BDXOLD (all identical). Next: dump the terrain layers (SR_LAYDUMP / paint_layers) - the cyan and checker
  are probably the stage's water / fill BG drawn from ROM data while the game has that layer off or scrolled elsewhere (check BG
  enable bits / BGCNT per engine at that frame against what the terrain painter draws). Backdrop picture: 256x512, cave 0-289,
  dark band 290-319, underwater picture 320-511.

## Addendum 210 (m197): Coral Cave water layer, water lines and waterfalls (user video + state 969e03fa)

- **Cyan water band over the cave:** Rush Adventure's Coral Cave backdrop file is two pictures stacked (cave rows 0-319, underwater rows
  320-511, split by a hard row edge). The m169 level-height parallax ran the 16:9 view into the underwater picture while the DS showed the
  cave. r1_backdrop now (Rush Adventure) keeps the view inside the band of the picture that engine A shows at its centre line (bands split
  at row-to-row changes > 60, at least 64 rows); parallax within that band. Deep water still shows the underwater picture (the DS's band
  there). SR_SRA_BDONEBAND=1: old.
- **Water surface line floating under water / in the air:** the capture places engine B's world sprites 192 px below engine A's, but the
  game shows its screens apart (272 px) or swapped (Coral Cave: B above A). Engine B world sprites are now placed by engine B's own camera
  (DS row + camB - view top); screen-fixed entries unchanged. Plant Kingdom 1: frames identical. SR_SRA_BOLD=1: old. The surface line
  is also extended across the view (the m166 strip rule, now in Rush Adventure too; SR_SRA_NOSTRIPX=1: off).
- **Waterfalls not animating (user):** the games animate terrain (waterfalls, the cave's blinking lights) by cycling a few entries of the
  live terrain palette (Coral Cave: 65-72, 98-121); the terrain was drawn with the ROM palette. A dry engine's live palette (fewer than
  UW_FRAC entries differ) now colours the terrain (first entry of the live-palette rows; underwater rows still override). Rush Adventure
  and Colors. SR_NO_PALANIM=1: off.
- Debug: SR_PALLOG, SR_LINEDUMP / SR_LINEDUMP_OUT (per-line registers), SR_RYFULL (backdrop row map).
- Not done: above the water surface in deep-water areas the view still shows the underwater picture (the DS shows the cave there).

## Addendum 211 (m198): water line and underwater colours move together (all three games)

- **Measured** (SR_WSYNCLOG: per frame the water-line rows, the underwater palette edge, the tint edge): the line and the underwater
  colouring came from different rules and drifted apart: Rush Adventure up to ~50 px (one screen fully underwater coloured from its screen
  edge), Colors ~220 px (its line was drawn at the DS row without the screen's camera), Rush 1 Water Palace 50-100+ px (tint by DS screen,
  row_engine, instead of by the surface).
- **One surface per frame.** Rush Adventure / Colors (_water_surface): W = the scanline where an engine's live palette changes inside its
  screen + that screen's camera; without one, the water line's own row (DS row + its screen's camera + 4); held up to 30 frames; jumps
  > 24 px only after 3 frames. The underwater palette: an engine whose end-of-frame palette is the underwater one, else the last one seen
  in the stage. Terrain rows below W take it. The water line (8 px strip rows, _water_line_rows) is drawn at its DS row + its own screen's
  camera (the same camera the palette edge uses), extended across the view. Rush Adventure's two-band backdrops (Coral Cave) switch band
  at W (cave above, underwater below, as the DS). Rush 1: W from the line (DS row + camera two frames earlier, the m172 placement); rows
  below W take the underwater tint.
- **Result:** |line - palette edge| <= 4 px in 25/25 moved frames (Coral Cave 1), 366/370 (z72); Water Palace 1/2 within 8 px in 39/40 and
  101/106 frames (was mostly >= 96 px); Colors Aquarium Park 2: line on the DS row, underwater colours from the line (checked vs DS).
  Plant Kingdom's water (its own layer) and Blizzard Peaks' 64 px ice rows are not touched.
- SR_WSYNC_OLD=1: old rules; SR_WSYNC_NOLINE, SR_WSYNC_NOBD, SR_WSYNC_TARGET (move to W instead of the DS row). Colors shape-3 entries no
  longer break the strip rule.
- Not done: Colors Aquarium Park's backdrop picture has a surface part and a deep part; the DS shows the deep part below the surface, the
  view keeps the level-height parallax.

## Addendum 212 (m199): Altitude Limit backdrop blocks, death freeze candidate, Rush Adventure intro stutter

- **Altitude Limit white blocks with stepped edges (user video):** the m169 level-height parallax showed the joined sky picture's nearly
  white bottom rows (zoomed x3: large flat white areas with stair edges) while the DS showed blue sky / cloud tops. r1_backdrop (Rush 1,
  joined pictures with bgj_gap) now places the picture row the DS screen nearest the view centre shows at its centre line (jm mapping of
  joined_rows_ds) at that screen's centre in the view, zoomed around it, smoothed (35% per frame, jumps > 40 px taken at once).
  SR_R1_BDLEVELY=1: old.
- **Altitude Limit freeze after a death (user state 626e0f81 - saved after the freeze: ARM9 loops at 0x02007AC8, game state 0):** the
  worker's glider "shot down" rule (Addendum 117) kept writing the ignore-terrain flag (+0x58 |= 0x1000) into the player structure until
  the death handler ran or a life was lost; with unlimited lives and a death other than the glider fall it could stay set across the
  death / respawn. Now the flag is written only while the player is in the shot-down fall state (+0x68 == 0x0234A288).
  SR_GLIDER_OLDHOLD=1: old. Not reproduced here (no scripted death in z61); likely cause only.
- **Rush Adventure intro stutter at 4x (user perf log, 70-80 ms frames 194-1242):** the m195 brightness fit in _screen_hires (made for
  Colors' results screen) also fired on the intro's fading screens, forcing a 4x readback and CPU brightening every frame. Colors only now.

## Addendum 213 (m200): water row fixed to the level, Altitude Limit leftover cloud layers

- **Water line moving with the background (user video, Coral Cave state 3241bccc):** the surface row W was read from the water-line
  sprite's screen row plus the current camera; the game draws with a 2-frame display lag, so every camera move shifted W. _water_surface
  now adds the camera from 2 frames earlier (exactly constant over a run), uses the water line first and the palette edge only as a
  fallback, ignores lines parked at the screen edges (the game's clamp), and takes the most common rounded reading of the last 60
  frames. A new row is followed at once only when 8 readings agree and it differs by more than 24 px (SR_WSYNC_JUMP); readings within
  3 px of the held row keep it (SR_WSYNC_LOCK); the row is held while the water is off screen (600 frames). _extend_strips places the
  lines on that row (never their own scrolled row). Coral Cave left run: 1726 for 1749 frames (only the first 45 frames before the
  history fills differ); Colors Aquarium Park 2: 1729 throughout. SR_WSYNC_NOMODE / SR_WSYNC_NOLINE: old rules.
- **Altitude Limit invisible objects (user: old cloud sprites hiding objects):** the cloud-bank removal cleared the bank's colours over the
  whole view (about 18k sprite pixels per frame of real objects); it now touches only the bank's rows (SR_R1_BANKGLOBAL=1: old).
  The bank rows the m185 drop missed (pal 3, 64x64 at DS rows 132/164: the mid-view cloud band hiding Sonic) are found by their OAM
  row (>= 48) instead of a camera place (SR_R1_BANKCAMROW=1: old). Decor paste only for the band joined to the bank's lowest row.
- **Altitude Limit stray pieces (fans / platform parts in the HUD area, user state 90bda7d7):** the m148 intro-HUD palette rule pasted
  level sprites sharing the HUD palette into the HUD; it now applies only while the HUD layer is small (SR_INTROHUD_MAX, 150 px), the
  second site not when 6+ palette-1 priority-0 entries exist, and Rush 1 drops HUD-class entries hanging left of the view
  (SR_R1_KEEPHUDOVER=1: old).

## Addendum 214 (m201): water rows from the level, Coral Cave colours only below the surface, Rush 1 tally 2x, Altitude Limit 2 pass

- **Level water row (Rush Adventure, Rush 1):** both games keep the stage's water row in the camera / level struct (Rush Adventure s16
  at 0x02133B36: Coral Cave 1 = 1728, 2 = 1408; Rush 1 u16 at 0x0236AB3A: Water Palace 1 = 2112, 2 = 1982; constant over the act).
  The worker sends it (Rush Adventure hdr[23]; Rush 1 hdr[23] high half) and the surface W is that row while the stage has water: the
  palette, the line strips and the backdrop band all switch there. Readings were 1-12 px off (camera lag) and sometimes another sprite
  taken for the line (1786 / 1338 / 1087 in Coral Cave 1). Coral Cave 1 / 2: one row for 3990 frames each; Water Palace 1: 2112 for
  2397 frames. Colors keeps the m200 reading rule. SR_WSYNC_NOLEVEL=1: readings only.
- **Coral Cave colours before the water (user):** Rush Adventure's / Colors' underwater tint (Addendum 35: backdrop + sprite tint) still
  went by DS screen (up to 130 px above the line). It now uses the same W (tint row = line row in 844 / 1277 checked frames, Coral Cave
  1 / 2). The sprite re-tint by world row (Addendum 100) runs again (its r0_ was shadowed). SR_TINT_BYSCREEN=1: old.
- **Rush 1 act-clear tally (user: small in the 16:9 view):** worker hdr[30] bit 6 = tally on screen (0x0207D1D8 == 2 and 0x0207D1AF == 1;
  found from the user's story-mode state 372e74cd; the m194 state byte 0x022C4581 is 0 in story mode, so bit 5 never fired there).
  While set, the sprite layer except full-width frame bars is drawn 2x centred (SR_R1_TALLYSCALE, SR_R1_TALLY1X=1: old). Sonic's 3D
  pose keeps its place, so the numbers can overlap him.
- **Altitude Limit 2 pass (7000 frames, 26 frames checked, plain-DS reference at two points):** no leftover cloud layers or hidden
  objects found. The pale area seen at 0:05 is the DS picture's own white cloud region at x3; the pale Sonic in the updraft is the
  game's translucent wind over him (DS: same, darker sky behind). Act 1: the gauge piece of state 90bda7d7 is not there any more.
- **Colors Aquarium Park:** the backdrop's two bands (0-165 surface, 166-511 deep) switch at W as Coral Cave's (SR_COL_BDONEBAND=1:
  off); the deep part already showed underwater, so the change is only near the surface.
- Super shield drop: a Super run (237 frames) has no translucent 3D but the boost trail (already kept); no shield polygons to tie the
  drop to. Left as is.

## Addendum 215 (m202): Colors object heap in extended RAM by default; Rush 1 palette slots measured

- **Colors object heap (DS limit):** the guard (largest free block < 48 KB: no wider spawning, objects appear at the DS screens' edge) fired
  in Sweet Mountain 1 (from frame 384 on, largest block down to 41 KB) and Aquarium Park 1 (44 KB). The m191 move of the object heap to
  1 MB of extended RAM (0x02410000) is now on by default (SR_COL_NOEXTHEAP=1: off). Checked: Planet Wisp 1, 2500 frames pixel-identical
  with and without it (objects in extended RAM collide / hit / are destroyed the same); Sweet Mountain 1 / Aquarium Park 1 4000 frames:
  the same play, the objects the guard held back (wisp capsules, ring rows, balloons, Egg Pawns) now spawn; Tropical Resort boss, Terminal
  Velocity act and boss: no crash, no stall. The m192 "Egg Pawn left standing" A/B is explained by that difference in spawning.
- **Rush 1 palette slots (allocator 0x0206CCCC, table full test 0x0206CD90; debug SR_R1PALLOG=1/2):** act 1 of all seven zones and Leaf
  Storm 2, 4000 frames each: the table never filled (highest slot used 9 of 3-15). Not a limit in play; left as it is.
- Virtual palettes and direct palette writes: still only seen in the forced-limit test (SR_VPTEST); not changed.
- Debug hooks: SR_KILLLOG (Colors kill callback / pair checks; did not fire from this place, inert).

## Addendum 216 (m203): Super Sonic destroys enemies again with the Colors object heap in extended RAM; Colors menu 3D speed

- **User: Super Sonic no longer destroyed enemies on contact (m202).** Cause: our own hook, not the game. Super's contact rule writes the
  player's attack / body boxes at every pair check (TraceOracle SetPcMod at 0x02140b54, Addendum 121); SetPcMod and AddPokeAtPC masked
  the address to 4 MB (addr & 0x3FFFFE), so with the object heap in extended RAM (player object 0x024170CC) the writes landed in main
  RAM at 0x020170CC instead. Now MOff(): extended main RAM is its own memory (as NDS.cpp's MRAM9). The worker's two remaining 4 MB reads
  (3D list helper, Colors stage tag) use mo9 too. Checked: Super run in Sweet Mountain 1 with the heap in extended RAM, the writes land on
  the player (0x0241713C ...), enemies killed through the kill callback 0x02144CB0: 2 of 2, all objects in extended RAM (same count as with
  the heap in main RAM). The object heap in extended RAM stays on (SR_COL_NOEXTHEAP=1: off).
- **User perf log: Colors menu with 3D at 40-60 ms frames** (screen_hires): the m194 brightness fit for Colors' results screen ran on every
  unmatched two-screen 3D frame (as Rush Adventure's intro in m199). It now runs only within 30 s after stage play (_COLSTG; results come
  right after the stage). SR_SCREEN_BRIGHTALL=1: old.
- Debug: SR_KILLLOG=1 logs Colors kills (KILL2) once Super is on.

## Addendum 217 (m204): Plant Kingdom underwater colours / beach backdrop, sprites parked in the view's corners

- **Plant Kingdom (user video): white-washed forest, beach in later sections, colours wrong at a stage start then correcting.** Cause: the
  water surface (m200) was held for 600 frames after the water left the screen, and the underwater palette is kept for the whole stage
  (also across a restart of the same stage), so a stale surface row coloured later sections underwater and switched the two-band
  backdrop (beach over jungle) at that row. The hold is 30 frames again (SR_WSYNC_HOLD), and the level's water row (m201) is used only
  once a water line was seen at that row in the stage (Coral Cave: yes; Plant Kingdom: its water is its own layer, no line). Plant
  Kingdom 1, 3000 frames: no white wash; beach only in the opening section.
- **Colors (user video): sprites appearing in the view's top-left / top-right corner.** The game parks unused sprites off its DS screen
  (seen: DS x -67 / y -2, 16x16 affine double size, kept for 221 frames in Tropical Resort 1, captured as view x 658). Invisible on the DS,
  in the wide view they show. An entry off the DS screen at the same view place and tile for 20+ frames while the camera moved 24+ px is
  now left out (all three games; SR_KEEP_PARKED=1: kept).
- Not done: Plant Kingdom's dark forest BG layer ending in the wide view (scale / sync to the screen top), Colors' "Are you ready" card,
  Rush Adventure stage start / exit freezes (not reproduced in 13 stage starts; a log or state is needed).

## Addendum 218 (m205): Plant Kingdom underwater colours as before m198

- **User: Plant Kingdom's underwater colours wrong (were right before).** The underwater palette (_water_surface 'pal', kept for the stage)
  was taken from the first frame whose engine palette differed from the stage palette: in Plant Kingdom that was the act-start fade (a
  whitened palette), so the water section below the surface was drawn white. A whole-screen palette change without an in-screen palette
  edge is now taken only when its brightness is close to the stage palette's (-60 .. +30 of 255); with an edge, as before (SR_UWPAL_ANY=1:
  old). Plant Kingdom 1 at 0'16"05: the same picture as m197's (blue water, plants), 3000 frames: no white wash. Coral Cave 1 (user's
  state, 2000 frames): surface row 1728 constant, line and colours together (2 px lower than m201's 1726 reading).
- Colors "Are you ready / Area 2 Act 1": the card is drawn as the two DS screens as they are (256 x 384, as the DS); the "tiled" look was
  only my contact sheet stretching those frames. Not changed.
- Not done: Plant Kingdom's dark forest BG layer still ends inside the wide view (frame 0'04"69); Rush Adventure freeze not reproduced.

## Addendum 219 (m206): Rush Adventure black-screen freeze reproduced (Super model across a stage change); Colors parked sprites by OAM place

- **Freeze reproduced** (stress test: Plant Kingdom 1 as Blaze, Super at once, pause, leave, re-enter, 4 cycles, SR_SRA_JUMP=1): the screen
  went black for good on the third entry. ARM9 looping at 0x020CD288 (expanded-heap allocation, NNS FndAllocFromExpHeap) over a free list
  with a cycle in the object heap (0x02400000, extended RAM). The heap check (SR_HEAPCHK=1) shows the list broken ~140 frames after the
  stage change; just before it the game freed a block whose header held 0x7FFF and another already free (SR_FREELOG=1: frees of
  0x020CD084). With SR_SRA_NOSUPERMODEL=1 no freeze: the cause is the Super Sonic / Burning Blaze model swap (m174) still in the player's
  render object while the stage is torn down, and our restore writing into the old stage's memory after it was freed / reused.
- Fixes: (1) the swap is only kept while the level timer runs (gTimerIdle < 8: pause, the quit fade, act end and death restore the stock
  model before any teardown; SR_SUPER_KEEPPAUSE=1: old); (2) RAM restores (render object pointer, palette copies, tail record, float
  object) are made only while this frame's render object is still the swapped one (gSuperRO); after a stage change they are dropped.
- Still failing in the test helper's own path (a stage load forced while Super runs, not reachable in play): left as is; the pause / quit
  path restores first. User F5 state still welcome.
- Colors parked sprites (m204 rule): judged by the entry's own OAM place (y 192-255 = above the DS screen, x 256-511 = left of it) so
  engine-B entries placed in the view are no longer taken for parked ones (m204 dropped some screen-fixed engine-B pieces).

## Addendum 220 (m207): Rush 1 tally steady, Colors bonus sprite whole, Burning Blaze pit death (open)

- Rush 1 act-clear tally (user: flickers / shakes): it was re-centred on each frame's sprite box and its scale chosen per box (2x / 1x
  flips). Now a fixed 2x transform about the DS screen's centre (SR_R1_TALLYBBOX=1: old centring).
- Colors multi-kill bonus cut in half (user): the parked-sprite rule (m204/m206) dropped the part of the bonus sprite past the DS screen's
  top-right edge. Only sprites wholly off the DS screen (OAM rect with shape / size / double size) count as parked now.
- Shield-maker patch ('bx lr' at 0x02030DA8 / 0x02031088 while Super) is put back also when an F5 state was saved with it in place.
- **Open: user's F5 state c9685b78 (Coral Cave 1, Burning Blaze falling into a pit): ARM9 abort at frame 324 of the replay (task callback
  r1 = 6 called from 0x0200AD58; task 0x02401C60 in the extended-RAM object heap).** It also happens with the Super model, virtual palettes,
  virtual graphics, palette dedup and the shield patch off, so the cause is not found yet; the state may already hold the damage.

## Addendum 221 (m208): Burning Blaze death crash FIXED (Super model material record overflow)

- **Cause (found with a watch on the corrupted heap header):** the Super model swap points the player's render object at our Super model.
  Burning Blaze's Super model has 12 materials, her stage model 11 (Super Sonic's has fewer than his stage model, so Sonic never broke).
  The render object's material record buffer (NNS G3D recMatAnm, model field + 0x34) is allocated by the game for the stage model's
  count; with 12 materials the 12th result (diffuse 0x7FFF ...) was written past it, over the next heap block's header (0x02401710 in the
  repro: 0x08005544 -> 0x00007FFF at the swap frame). At her death the game freed that block -> broken heap -> task callback 6 / abort
  (black or white screen freeze). Exactly the user's report: only with Super, only Blaze, at death / stage changes.
- Fix: a render object holding a Super model with more materials than its stage model gets a material record buffer of our own in the
  reserved Super area (MA_ + 0x28000 + 0x800 k, contents copied); the game's buffer is put back with the stock model (only while the
  stage is still loaded). SR_SUPER_RECOLD=1: old.
- Checked (fresh runs, no states): Plant Kingdom Burning Blaze -> death by falling (was CRASH f6679, now none); deaths in acts 2, 4, 7, 8,
  10, 11, 13, 16 of the jump list as Burning Blaze: no crash, heap intact (SR_HEAPCHK); the 4-cycle enter / Super / pause / reload stress
  test (14800 frames, previously crashing on the 3rd entry): no crash, no heap damage, no stall.
- Also: the tail render object is re-validated each frame (only a live heap block; stale ones from a previous stage are dropped), and the
  Super palette copies into RAM are only written inside one live heap block (SR_SUPER_PALANY=1: old).
- Note: F5 states saved after a Burning Blaze session on m207 or older can already hold the damaged heap and still crash when loaded.

## Addendum 222 (m209): Plant Kingdom water line back on the surface; Colors split bonus sprite

- **Plant Kingdom water line ~100 px under the surface (user video + state 76f9fbb9):** without a known surface row (Plant Kingdom: no
  underwater palette edge since m205) the m198 rule moved the line to "OAM row + its screen's camera", which is wrong there (the captured
  place is already right). That move now needs SR_WSYNC_SCRCAM=1; the user's state renders pixel-identical to m197. Coral Cave (user state
  3241bccc, 2000 frames): pixel-identical to m205 (level-row path unchanged).
- **Colors multi-kill bonus split in half (user):** a sprite in the HUD's palette crossing the edge of the HUD zone had its inside part
  taken as HUD and its outside part left in the stage view. Pieces of the HUD palette connected to pixels outside the zones are no longer
  HUD (SR_COL_HUDSPLIT=1: old). Tropical Resort 1 run: frames identical to m206 (HUD unchanged). The bonus itself was not reproduced here
  (no two-enemy combo in the scripted runs).
- Colors act title card 3D Sonic (user): not reproduced - the stage-select jump skips the card; the mid-act "Area 2" card has no 3D in the
  DS output either. Needs a state at the act title card.

## Addendum 223 (m210): Colors act title card 3D Sonic

- **User: the 3D Sonic winding up on the act title card ("Area / Act / Are you ready?") never appeared.** Reached from a normal boot (Play
  Game, world map, Tropical Resort Act 1; test script runs/cnav.txt with touch input). The stage below the card already has DISPCNT mode 5,
  so the worker's 3D view shift was on and moved the card's 3D model out of the DS screen. [0x021200AC] is non-zero while the card runs
  (0 in play); no 3D shift then (SR_COL_CARD3DSHIFT=1: old). The model now shows; it is drawn as a white silhouette, exactly as with every
  hook off (plain game), so that look is the game's own.

## Addendum 224 (m211): Colors HUD pieces move whole; forced stage load during Super re-tested

- **Colors multi-kill bonus still split depending on Sonic's height (user):** the Colors HUD placement moved each HUD pixel by its own
  place (x >= 128 -> view right, y >= 96 -> view bottom), so a bonus sprite crossing either line was cut in two. Pixels within 3 px now form
  pieces that move as one by their centre; the left column (gauge, lives) keeps the per-pixel rule (SR_COL_HUDPIXSPLIT=1: old). Tropical
  Resort 1 (10 sampled frames): identical to m210.
- **Forced stage load while Super (test helper):** the 4-cycle stress test that stalled at f8424 in m206: 14800 frames, five Burning
  Blaze sessions, no crash, no stall, heap intact. Closed (was the m208 material record overflow).
- Burning Blaze's Super model colour: the Super model's own palettes are in VRAM every frame (no tint found) and the worker's own 3D shows
  the same colours, so the salmon look is the model as built. Paused, the stock model with the game's glow is drawn (m206). Test switches
  left in, off: SR_SUPER_NOMATANM (detach material animation), SR_SUPER_TINTFIX.
- Super palette copies into RAM: each copy must sit in a used heap block (m208 required one block for all).

## Addendum 225 (m212): sprite position anchoring (all three games)

- **Sprites vibrating 1-2 px against the level at speed (user):** the game builds its sprite list across an emulated-frame boundary, so
  part of a list was placed with one frame's camera and part with the next, while the level was drawn with one view. Every captured
  world sprite (not screen-fixed HUD) is now kept in world terms (+ the view it was placed with) and converted with the single view the
  level is drawn with when the list is sent (Rush 1 / Colors that frame's view, Rush Adventure one frame back). Works for affine sprites
  too (Colors). Static-object 1-2 px bounces, same inputs: Rush 1 Leaf Storm 1286 x / 466 y -> 6 / 23 (of 19192), Colors Tropical
  Resort 117 / 131 -> 7 / 0, Rush Adventure (already ~0) unchanged 4 / 1. HUD unaffected. SR_P2_NOVIEWFIX=1: old; SR_P2_VIEWLAG=n: lag.

## Addendum 226 (m213): Rush 1 act intro flicker, Rush Adventure HUD past 128 sprites, HUD kept out of the m212 anchoring; docs condensed

- **Rush 1 act intro (white "On Your Mark / Ready / Go" card) flickered every frame (user video):** the Addendum 121 fast path
  (r1_card: centre pass only) alternated with the full compose - its own 20 % white test failed on the next frame - so every other frame
  had no HUD and a DS-width name bar, and the native 3D render started for it was never fetched (the next fetch waited for two). With
  one emulator the full path is used for the card (SR_R1_SOLOFAST=1: old). Harness: 300 steady frames, HUD and the full-width bar in all.
- **Rush Adventure Plant Kingdom act 2: HUD drawn at its DS place mid-view (gauge, timer) instead of the corner (user video):** with many
  sprites (block debris) the HUD's entries fall past the DS's 128 hardware sprites, so the DS picture has no HUD and nothing was moved.
  sra_hud_ids learns the HUD's sprite objects per stage (object id, mgr bits 16-31, whose HUD-rule entries lie in the DS HUD mask in
  >= 90 % of >= 20 frames); when any is missing from the DS picture the whole HUD mask is drawn from the list (one source, no doubled
  pieces). Act 2, 4000 frames: HUD in the corner in every sampled frame; act 1: never triggers. SR_SRA_NOHUDIDS=1: off.
- **Junk HUD pieces since m212 (user):** the worker's view stamping also moved HUD-rule entries in the DS HUD zones (Rush 1's HUD is not
  flagged screen-fixed), so a list spanning two frames could shift the HUD off its exact DS place, where the compositor removes it.
  HUD-rule entries (Rush: priority 0, palette 1, 4 bpp; Rush Adventure palettes 0-2; Colors 0-3) at DS y < 26 or x < 64 stay in screen
  terms (SR_P2_STAMPHUD=1: m212). Anchoring metric unchanged: Rush 1 7 / 23, Colors 8 / 2, Rush Adventure 4 / 1.
- Perf log (user, m212): stage frames 16-17 ms (vsync), compose's n3.fetch is the wait for the previous vsync'd present on the same
  context; the 28 ms frames were the intro card alternation (fixed above).
- Docs: the Windows build keeps README.txt (current) and HANDOFF.md (one consolidated developer note); the per-build HANDOFF_M*.md,
  session summaries, phase notes and dev scripts / tools were removed from it. The source zip keeps HANDOFF.md and this file.

## Addendum 227 (m214): Colors - 3D Sonic placement after the act card, boost aura on Sonic

- **3D Sonic in the wrong place for a while after the card's fade to white (user video, Tropical Resort 1):** the m210 card rule (no 3D
  view shift while [0x021200AC] != 0) also covered the ~45 frames of "GO" after the card, because the flag stays set. The card itself
  has engine A BG2/BG3 off (DISPCNT 0x1135D; stage 0x11F5D), so the rule now also needs (DISPCNT & 0xC00) == 0. Harness (cnav.txt):
  Sonic stands on the ground through "GO"; the card's 3D Sonic still shows. Debug: SR_CARDLOG.
- **Boost aura behind Sonic since m212 (user):** the aura is built in the part of the sprite list that belongs to the previous emulated
  frame; m212 moved it by the camera's motion (world place), but it moves with the player, as the 3D Sonic drawn with this frame. Sprites
  whose centre is within 32 px of the player (Colors: P+0x44/+0x48 - view + (183, -16), sprite space) keep the screen place they were
  built with (m211 behaviour); everything else stays world-anchored. Boost frames match m211; anchoring metric Colors 10 / 2 (m213 8 / 2).
  Rush 1 (2D player, aura stamped the same way) and Rush Adventure (Blaze fire boost) checked: unchanged / aligned. SR_P2_PLYR=n (0: off).

## Addendum 228 (m215): final sweep - Rush Adventure tutorial dialog, screen-wide sprite rows, worker clean-up

Sweep: Rush 1 acts 1-2 of zones 1-7, Rush Adventure acts of zones 1-7 (via the menus, incl. the Plant Kingdom tutorial), Colors acts of
zones 1-7, contact sheets every 100 frames, plus A/B against m214 where something looked off.
- **Rush Adventure tutorial: Tails' dialog broken (text copied across the top bar, Tails' portrait in the HUD corner) since m194:** the
  m194 results-bar stretcher (_extend_banners) took the dialog box (left cap / text pieces / right cap across the DS screen) for a
  results bar. Results are two-screen since m195, so the stretcher is off (SR_BANNER_ANY=1: on). Dialog as in m193 again.
- **Screen-wide sprite rows since m212 (Altitude Limit cloud bank tiles mid-view, Aquarium Park water line DS-wide only and at its DS
  row):** the rows are screen decorations the compositor finds by their DS rows; m212 converted them to the world view, and a row the
  game built across a frame boundary came out in two pieces 1-3 px apart (or partly left in screen terms next to the player), so it no
  longer formed a row. At export the worker finds rows (>= 4 equal tiles edge to edge over the whole DS screen, any entries not
  screen-fixed), snaps all pieces onto one grid and keeps them in screen terms (m211 behaviour for rows). Each entry now carries the
  view it was built with (cvx / cvy, not exported). Aquarium Park / Altitude Limit as m211; anchoring metric unchanged (Rush 1 7 / 23,
  Colors 10 / 2, Rush Adventure 4 / 1); Rush Adventure Plant Kingdom 1 / Coral Cave 1: frames identical to m214. SR_P2_ROWWORLD=1: off.
- **Worker performance:** getenv() was called ~160 times per emulated frame from the hooks (sprite capture per entry, per-frame
  checks), each a scan of the environment. Every call site now reads its variable once (srEnvAt / getenv macro).
- Not changed (seen, pre-existing): a cloud-bank fragment can stay mid-view for up to 20 frames in Altitude Limit (parked-sprite
  rule's delay); Colors act-card bars slide in from the sides (the game's animation).

## Addendum 229 (m216): Rush 1 backdrops (Altitude Limit, Dead Line, Water Palace), cloud-bank pieces, Colors unsqueezed by default

- **Altitude Limit backdrop flipped between its sky and cloud-field parts (user):** m199 placed the joined picture by the row the DS
  screen nearest the view centre showed; the DS shows the sky part on one screen and the cloud field on the other and swaps them as the
  player changes screen, so the view flipped (top row 70-100 <-> 230-250 within frames). The picture row now follows the camera height
  only: sky part near the level top, cloud part below, sliding smoothly over vy 350-1350 (SR_R1_BDMID / SR_R1_BDSPAN; SR_R1_BDDSFLIP=1:
  m199). Acts 1 and 2, 1500 frames: no step over 3.7 rows per frame (was 150+).
- **Altitude Limit cloud-bank pieces mid-view:** bank tiles the game leaves past the DS screen's edge (invisible on the DS; rows of 2,
  under the 3-tile bank-row rule) were drawn at their place in the view. Tiles seen in bank rows that lie wholly off the DS screen are
  left out of the sprite layer (SR_R1_BANKEDGE=1: kept).
- **Dead Line Earth repeated as the level scrolled (user):** one pass of the picture over the level's width - its left column at the
  level's left end, its right column at the right end, zoom unchanged, no wrap (SR_R1_Z7BDWRAP=1: m169 DS-speed scroll with wrap).
- **Water Palace (user: check its loop):** the wall rows tile sideways and wrap seamlessly; the town / sea picture above them does not,
  and past its right edge its left edge (the green hill) came back next to the sea. Rows above the wall (found as the first row from
  which every row repeats every half width) get one pass over the level's width as Dead Line; the wall keeps the DS-speed scroll
  (SR_R1_Z2BDWRAP=1: old). Other Rush 1 zones: single 512-wide pictures that tile (no seam seen in the m215 sweep).
- **Colors view: Unsqueezed is the default** (F1 graphics menu still switches; an existing settings.json keeps its choice).

## Addendum 230 (m217): Rush 1 colours after dying as Super Sonic / Burning Blaze; Colors parked sprites

- **Rush 1: after a death as Super Sonic or Burning Blaze the next life was white / pale (user state 4857d7b9 + video):** while Super
  the Super palettes are written into the game's RAM palette copies (the game re-uploads them every frame). The copies are put back
  only while the player's render object is still ours (m206: a torn-down stage's memory may be reused). A death replaces the render
  object, so the copies kept the Super colours for the next life. Now each copy that still lies in a used heap block and still holds
  exactly the Super palette written is restored even then; anything else is left alone (the m206 crash case). The trigger is the
  model change, not the kind of death (pit, crusher, time-over, enemy). Checked with a time-over death (SR_R1_SETTIMER): Sonic blue,
  Blaze purple after the respawn (pale before). SR_SUPER_NODEADPAL=1: old. Test helpers: SR_R1_SETTIMER=f:frames, SR_R1_TPDY=f:px.
- **Colors parked sprites since m212:** sprites the game parks wholly off its DS screen are kept in screen terms again, so the m203
  parked-sprite rule (same view place while the camera moves) can find them (SR_P2_PARKWORLD=1: m216). The small star in the user's
  12:42 video was not reproduced here; this may or may not be its cause.

## Addendum 231 (m218): Colors star = HUD lives pip; junk-sprite scan of all three games

- **Colors "star" stuck in the view (user state 13cc86a2):** the entry is the 5th red pip of the lives row (tile 0x16, palette 1,
  priority 0, DS place x 67 y 179). The m213 rule that keeps HUD-rule entries in screen terms only covered DS y < 26 or x < 64, so this
  pip (x 67) was converted to level terms by the m212 anchoring and drifted over the level as the camera moved. The worker's HUD zone
  now also covers the bottom-left HUD row (y >= 150, x < 96). The user's state: the pip at its HUD place in 350 of 350 frames.
- **Scan (SR_DRAWLOG, new debug: every drawn entry per frame):** Rush 1 zones 1-7, Rush Adventure zones 1-7, Colors zones 1-7, 1200-2300
  frames each, Super on; flagged every non-screen-fixed entry that keeps one view place for 6+ frames while the camera moves 24+ px,
  excluding HUD-rule entries in the HUD zones. Only the Colors pip was junk; the rest are the player and effects on him, water / bank
  rows, bonus texts beside the player and the Rush Adventure act title card - all correctly screen-anchored.
- **Rush 1 Dead Line bumpers at the view's top-right (user video):** traced through the capture, both engines' copies and the OAM: the
  rows are real bumpers above and right of the view (a staircase), entering at the top edge while the launcher carries Sonic up-right;
  their positions are consistent from frame to frame and with both DS screens. Not changed. (A cell-offset hypothesis was tested and
  ruled out: the integer-cell builder's cells there have zero offsets.)

## Addendum 232 (m219): two regressions undone - sprite vibration (m217), display path fallback

- **Sprite vibration back in Rush 1 (user, m218) - my regression from m217:** the m217 "parked sprite" rule kept every sprite outside
  the DS's own 256 px window in screen terms. In the 16:9 view most sprites are outside that window, so they lost the m212 anchoring
  and vibrated again (Rush 1 Leaf Storm metric 633 x / 263 y, as before m212; m215: 7 / 23). The rule was not re-measured when it was
  added. Removed; metric back to Rush 1 7 / 23, Colors 10 / 2, Rush Adventure 4 / 1; the Colors HUD pip (m218) stays fixed.
  New: tools/harness/gate.sh runs the metric in all three games; it is run before every build from now on.
- **Slowdown (user perf log m218, also Colors):** the log header shows "presentation: sdl (direct window off in settings)": one start
  at 13:58 did not reach one second of frames, so the game switched itself to the slower compatible display path for the rest of
  that build (settings.json: direct_gl false, direct_gl_auto m218). Stage frames 18 ms instead of 16.7. The direct window is now
  switched off only after two unfinished starts in a row (st direct_gl_fails), and a new build tries it again as before.
- Not reproduced yet: the bars beside the boost gauge in the user's 13:59 Dead Line video (state b1112844): from the state the gauge
  refills normally in this harness; the run diverges from the recording.

## Addendum 233 (m220): Colors boost (dash) aura split into pieces

- **Colors boost aura distorted (user):** the aura is one object drawn as 4 double-size affine cells around Sonic. m214 keeps sprites
  within 32 px of the player in screen terms (they move with the 3D Sonic); cells whose centre was farther went to world terms. While
  the camera moved the two groups drifted apart: a seam / gap through the aura, Sonic visible through it. Now when any piece of an
  object (sprite object id, mgr 16-31; Colors / Rush Adventure) is next to the player, all its pieces keep screen terms (P2Ent nearP,
  not exported). Boost frames: one coherent aura as on the DS. SR_P2_NEAROBJOFF=1: m219.
- Gate (tools/harness/gate.sh): Rush 1 7 / 23, Colors 12 / 3, Rush Adventure 4 / 1 (unchanged).

## Addendum 234 (m221): Colors act-clear results slowdown

- **Colors results ~53 ms / frame at 4x (user perf log, state 6d634cb5):** f-screen_hires 49 ms, of which ~36 ms was _bright_hi: the
  results screen shows Sonic brightened (m194 fit), and the brightening was applied to the hi-res 3D pixels in numpy, per pixel, every
  frame (a 4x boolean mask built by repeat + float32 maths). Now a 256-entry table applied in C (srfast sr_bright) on the 3D's
  bounding box: 36 ms -> ~1 ms here; output bit-identical to the old code (tested on random frames, three e values). SR_BRIGHT_OLD=1:
  old. The numpy fallback (no srfast) uses the same table without the repeat.

## Addendum 235 (m222): Super could start on the results screens (Colors boss-results freeze)

- **Colors: froze after the boss results faded to white, after Sonic turned gold on the results screen (user state c358fdf9):** the
  Super trigger (A then B with 50 rings) was accepted on the act / boss results screen, where the player object still exists, so the
  Super model was swapped in while the stage was being torn down. Super now starts only while the level timer runs (gTimerIdle < 8:
  play; Unlimited Time counts as running), in all three games. Not on results, act-clear run-outs, title cards or the pause screen.
  Checked: Colors results (state) - B on the results screen, no Super, results -> map as normal; Colors / Rush 1 / Rush Adventure
  stage play (Unlimited Time on and off) - Super starts as before. The harness had not frozen (no direct window here), so the freeze
  itself is unconfirmed; with no Super on the results there is no model swap during the teardown. SR_COL_SUPER_ANYTIME=1: old.
- Gate: Rush 1 7 / 23, Colors 12 / 3, Rush Adventure 4 / 1.

## Addendum 236 (m223): Super colours after a death when the state was saved while Super

- **User state b9e1674b (Rush 1, Dead Line): Sonic stayed gold / white after a pit death.** The state was saved while Super Sonic was
  on: the game's RAM palette copies, the texture VRAM and the model pointer all held the Super model. Loaded in a new session the
  worker had no record of the stock data (the stock textures are not in RAM any more; the game releases them after upload), so the
  m217 death restore never ran. Not a regression of the in-session death fix (Super + time-over death in Dead Line: blue as m217).
  Two fixes:
  - F5 while Super: the state is written after the stock model, textures and palettes are put back (end of that frame); the Super
    model is swapped in again the next frame. States saved from m223 on load with the normal Sonic / Blaze (the game's own
    invincibility flashing runs out as usual). SR_SUPER_SAVEASIS=1: old.
  - While not Super, every 30 frames: a set of RAM palette copies that still holds the Super palettes (all copies at their places,
    in used heap blocks, outside the reserved Super area) gets the file palettes back (catches a death that copies the Super-coloured
    copy into the next life's block). SR_SUPER_NOPALSWEEP=1: off.
  States already saved while Super (like b9e1674b) still carry the Super textures in VRAM: re-save them in m223.
- Gate: Rush 1 7 / 23, Colors 12 / 3, Rush Adventure 4 / 1.

## Addendum 237 (m224): Super immune to Rush 1 boss attacks; Rush Adventure boss sky cost; menus after a boss

- **Super Forms cheat alone (user's question, Rush Adventure in particular):** checked, no change needed. With only `Super Forms` on
  (no Unlock Emeralds, the user's saves): Rush Adventure Sonic and Blaze (Plant Kingdom act 2) and Burning Blaze in the Haunted Ship
  boss (user state) all turn Super on A then B with 50 rings (SR_SUPERLOG: `unlocked 1`, `on`). Rush 1 (Zone 8 boss) the same. In all
  three games the cheat stands in for the emeralds; without the cheat Rush 1 / Colors also accept a save with all 7 emeralds.
- **Rush 1: boss attacks scattered Super Sonic / Burning Blaze's rings (user: Zone 8 boss electric wires / rolling bombs).** The held
  invincibility timer (+0x3B4 = 999) is only checked by the hits that test it. The player's damage routines 0x023492F0 (hit by an
  object: shield lost / rings scattered (0x0235AEA8) / death) and 0x0234E984 (a hit box callback of the same kind) are called directly
  by boss objects (z83 boss code 0x022F6DB0, 0x02310BF8: no timer test). While Super both routines return at once ('bx lr', written
  through the bus, put back when Super ends and when an F5 state carries it; signature-checked). Pits, crushes and time-over use other
  paths. Checked: z83 boss with Super's invincibility timer off (SR_RUSH_NOINV, every contact hit reaches the routine): m223 5 ring
  scatters, m224 none (the routine is entered 11 times and returns); after SR_R1_SUPEROFF the original instructions are back; Leaf
  Storm Super run pixel-identical to m223. The wire / bomb phase itself was not reached in the harness (the boss takes no damage from
  the scripted input). SR_R1_SUPERHURT=1: old. Debug: SR_R1_HURTLOG, SR_R1_PLLOG. Rush Adventure: Burning Blaze through ~55 s of the
  Haunted Ship boss (user state) took no hit (SR_SRA_HITLOG), nothing changed there.
- **Rush Adventure boss slowdown (user perf log, Haunted Ship with Widescreen bosses on):** `sra_boss_sky` averaged 4.1 ms with 77
  calls of ~280-330 ms (full panorama searches, several in a row at every death / retry fade); the fog sky made the tracked match a
  tie, so the place slid 32 px per frame and lost the lock. Now: no matching while the screen fades or the sampled sky rows are flat
  (place kept); a tie keeps the current place; the full search is coarse to fine (8 px / half the columns, then the best 8 places
  refined); after a full search finds nothing, no other for 30 frames. User state, 2000 arena frames: mean 14.0 -> 2.3 ms, frames over
  8 ms 36 -> 3 (max 74 ms: the first frame of the arena). Pictures the same. SR_SKY_M223=1 / SR_SKY_FULLOLD=1: old. SR_SKYTIME: log.
- **Rush Adventure: one screen in the menus after leaving a boss (user).** The stage tag stays the last stage's in the menus, so a 3D
  screen there (tag zNboss, BG0 3D + OBJ) tested as a boss arena; with Widescreen bosses on it was drawn as the one-screen arena view
  (user state: the boss results were). The worker sends hdr[30] bit 7 (player task present) and bits 8-15 (scene, u16 0x021395D0: 10
  arena load / card, 13 / 14 arena, 15 results, 17 Extra boss, 29 Stage Select). A boss tag is an arena while the player exists or
  the scene is an arena scene; otherwise after 3 frames the DS screens. Checked: user state, results -> Stage Select -> boss, deaths
  and retries: arena frames classified exactly as m223, the results screen now two screens; Plant Kingdom act 2 pixel-identical.
  (A rule for stale act tags was tried and dropped: the player task appears after the act's first frames.) SR_SRA_BOSSTAG_OLD=1: old.
- Gate: Rush 1 7 / 23, Colors 12 / 3, Rush Adventure 2 / 1 (Plant Kingdom act 2 by level select; the m219 SRA gate state is not in
  this session).

## Addendum 238 (m225): no hitch at the first frame of a Rush Adventure boss arena (Widescreen bosses)

- m224 still did one full panorama search on an arena's first frame: decode of bg/zNboss.bbg (~16 ms on the 448-row Haunted Ship
  panorama) plus the coarse search (47 ms there, 57 ms Pirates' Island). An offline test (40 random places with noise, every SRA
  boss panorama, against the exhaustive m223 search) also showed m224's 8 px coarse pass picking the wrong place on z5boss (15 / 25
  wrong) and z2boss (1 / 25).
- Now: the panorama is decoded and box-blurred (8 px) on a thread as soon as the boss tag appears with Widescreen bosses on (Stage
  Select / loading, well before the arena). The full search runs on the blurred panorama and screen rows (4 px steps), spread over
  frames (at least 2 vertical places and ~3 ms per frame, the current height first), the best place so far shown meanwhile; when done
  the best 24 places are refined at full detail. Offline: same place as the exhaustive search in 40 / 40 on all seven panoramas.
  Also before the first place no matching during a fade / flat sky rows. A tracking loss uses the same progressive search.
- User state (Haunted Ship), whole run: sky time max 84.2 ms -> 9.7 ms, mean 2.2 ms (unchanged); pictures the same.
  SR_SKY_M224=1: m224 search; SR_SKY_FULLOLD=1: m223 exhaustive.

## Addendum 239 (m226): HUD scan of every act; invisible HUD boxes and stray HUD pieces cleaned out

- **Scan (user: broken HUD pieces / invisible HUD boxes, every level).** SR_HUDSCAN=file.pkl logs per stage-view frame the HUD mask
  of both engines, the sprite pixels the HUD / bank removal took away at the DS place, and the entry list (SR_HUDSCAN_DS +
  SR_HUDSCAN_FR: the DS sprite layers of chosen frames). Every act of the three games was run 1600 frames (Rush 1 16 acts, Colors 13,
  Rush Adventure 20 stages incl. tutorial / special stages; level select, run right, anti-stuck). Bosses use other paths (no corner HUD).
  Flagged per act: HUD-mask pieces outside that act's stable HUD ("junk", drawn in the view corner) and removed pixels outside it
  ("holes"). Findings and causes:
  - Invisible boxes: inside the HUD's 4 px tile boxes every HUD-rule pixel was erased, including world sprites drawn with a HUD-like
    palette (Colors: the act-start GO banner lost its G in every act; Rush 1 / SRA objects passing the gauge).
  - Stray corner pieces: world sprites with a HUD-like palette in the DS HUD zones became HUD: copied into the view's corner and cut
    out of their place (Night Carnival star wheel on the gauge, Huge Crisis pipe / pole over the gauge and top bar, ...). Mostly from
    the engine that did not carry the HUD that frame.
  - Rush 1 act start: the boost-gauge sweep (effect object 0x2B40, palette 1, tile 83, 32x8) slides off the DS screen's left edge;
    the list copies were drawn mid-view / in the left margin for ~20 frames in every act.
- **Fixes.** (1) The tile-box sweep removes only HUD-rule pixels within 2 px of the HUD mask; the rest of the box keeps its sprites
  (mark bit cleared). SR_HUDBOX_OLD=1: old. (2) HUD layout per game (`hud_layout.npz`, measured by the scan: pixels that are HUD in
  >= 25% of an act's frames in any act, plus pixels HUD in >= 1% of the frames of half the acts; 3 px margin; Rush 1 + the whole gauge
  column rows 26-149 x < 60, Zone 8 races + the rival timer top right): only HUD-mask pixels inside it are HUD. The HUD is on one
  screen at a time: when one engine's mask holds >= 80% of the HUD's core (pixels HUD in >= 25% of the frames of 75% of the acts),
  the other engine's mask (< 30%) is world sprites. SR_HUD_NOLAYOUT=1: old; SR_LAYLOG: drops. (3) Rush 1: the sweep's list entries
  are not drawn (its DS-visible part is in the HUD capture, drawn in the corner). SR_R1_KEEPSWEEP=1: old.
- **Result (rescan, same input):** Rush 1 engine-B junk frames per act 0-486 -> 0 (Huge Crisis 1: 29, small); Colors holes 45-96 ->
  8-18 frames per act (max 1162 -> 39 px: the GO banner is whole), junk max 1499 -> 179 px; Rush Adventure unchanged (already clean:
  remaining flags are the gauge's own boost effects). Remaining Rush 1 flags are the act-start gauge sweep and death / restart cards
  (HUD itself). Checked: HUD contact sheet over 16 acts of the three games complete; Blaze HUD (Rush 1) complete; gate 7 / 23,
  12 / 3, 2 / 1; Rush Adventure tutorial runs.
- Not changed: Rush 1 Zone 8 act 2 lap-time list is BG text, drawn with the DS screen's place (not a sprite HUD).

## Addendum 240 (m227): A/B visual scan of every level against m223; three regressions found and fixed

- **Method.** Every level-select entry of the three games (Rush 1 24 incl. bosses, Colors 21 incl. bosses, Rush Adventure 28 incl.
  tutorial, special stages and the bosses the level select reaches) was run 1800 frames twice with the same input: the m223 build
  (its own worker and compositor) and the current one; Super turned on at ~700 (Rush Adventure ~1250) with the Super Forms cheat,
  Rush 1 Super ended at 1300 (SR_R1_SUPEROFF: palette restore). Every 4th frame compared pixel for pixel (tools: abscan.sh /
  abcmp.py / abreview.py in the session, not shipped). All Rush 1 and Colors bosses: pixel-identical to m223. Stages: every
  difference reviewed.
- **Differences that are the m226 fixes (wanted):** world-object copies no longer drawn in the HUD corner (Leaf Storm Egg Pawn,
  Water Palace orb / bubbles / red object at the lives, Night Carnival clown and SONIC-sign piece, Huge Crisis pipe ends, Altitude
  Limit spikes, Leaf Storm 2 dust behind the clock, Colors drill object and wisp-capsule sparkles, Rush Adventure Super-transform
  star); the Colors GO banner whole; Rush 1 act-start gauge-sweep strays gone; objects in the HUD boxes no longer cut (Colors
  Asteroid Coaster drill now whole).
- **Regressions found and fixed:**
  1. Rush Adventure boss intros ran a few frames late (m224): the stale-boss-tag rule also fed the 2x-clock decision, so arena loads
     ran at 1x. The 2x clock uses the m223 rule again (`classify(..., display=False)`); Hidden Island boss now pixel-identical to m223.
  2. Rush 1 restart / act-start HUD pieces (lives, star, timer outline) left mid-view (m226 box rule): inside the HUD layout and in
     the top bar HUD-rule pixels are removed as before; the "keep" rule applies only elsewhere (the GO banner fix stays).
  3. Rush 1 Zone 8 races: the lap-time list sits on the other screen than the HUD's core, so the m226 one-screen rule dropped it
     mid-view. The rule is off in z81 / z82, and their HUD zone and layout now reach x < 112 over rows 104-189, so the whole list
     goes to the corner (m223 cut it at x 60 and left a column of digits mid-view).
- No background, water-line, palette or distortion differences anywhere outside these. Gate 7 / 23, 12 / 3, 2 / 1.

## Addendum 241 (m228): stress test (boost + jumps + Super in every act, m223 A/B); Rush 1 HUD-zone refinements

- **Method.** Every act of the three games (Rush 1 16, Colors 13, Rush Adventure 20 + tutorial / special stages), 2200 frames,
  boost held (R + Y) with a jump every 90 frames and Super from ~700 (Rush Adventure ~1250; Rush 1 Super off at 1500), Super Forms +
  Unlimited Rings + lives cheats: the most objects, effects, ring scatters, explosions and sprite-graphics streaming the scripted
  input reaches (Plant Kingdom 2 block debris past the 128-sprite limit included). m223 and m228 run on the same input; every 4th
  frame compared pixel for pixel and every difference reviewed; SR_GLITCHLOG (frame vs previous frame shifted by the camera) counted
  on both: equal in every act (Zone 8 races excepted: the lap list's new place). The flagged frames are parallax backgrounds during
  boost (detector noise), checked by eye. An automatic DS-vs-view sprite comparator was tried and dropped (sprite placement in the
  view is not a whole-screen shift of the DS picture).
- **Results.** No background, water-line, palette or distortion differences; Super palettes restore; no sprite corruption under
  load. Differences are the m226-m227 HUD fixes. Found and fixed in this pass (Rush 1):
  1. The m226 widening of the HUD layout to the whole gauge column (x < 60) took world objects beside the gauge (Altitude Limit
     rail-end blocks: copied into the corner, cut from their place). Removed (SR_R1_GAUGECOL=1: m226). The gauge's own effects
     (object 0x2B40, palette 1: act-start sweep, boost arrow, any priority) count as HUD layout by their boxes each frame instead,
     and their list copies at x < 64 are not drawn (m227: tile 83 only; the boost arrow tile 87, affine, was left mid-view).
     SR_R1_FXOLD=1 / SR_R1_KEEPSWEEP=1: old.
  2. Zone 8 races: the lap list (the screen without the HUD's core) is drawn bottom-left of the view, as on the DS's other screen,
     no longer over the gauge and lives. SR_R1_Z8LAPOLD=1: old.
- Gate 7 / 23, 12 / 3, 2 / 1.

## Addendum 242 (m229): boss stress test; Rush Adventure boss fixes (crash in Zone 6 boss, arena scene, sky search)

- **Method.** Every boss the level select reaches: Rush 1 z13-z83 (8), Colors bosses (6: the Zone 7 and Extra Zone bosses are not reached by the level select), Rush
  Adventure z1boss-z8boss (8) with Widescreen bosses on. 2600 frames, left / right every 80 frames with boost and jumps, Super from
  ~700 (Rush Adventure ~1250), rings / lives cheats; m223 and current on the same input, every 4th frame compared and reviewed;
  SR_GLITCHLOG and SR_SKYTIME (sky search time) logged.
- **Results.** Rush 1: 6 bosses and all 6 Colors bosses pixel-identical to m223. Rush 1 Mirage Road (z33) and Dead Line (z73) bosses
  diverge when the boss hits Super Sonic: m223 scatters the rings, m224+ does not (the m224 fix, confirmed in two more bosses).
  Rush Adventure differences are the 16:9 sky: m223's sky search never locked on the Blizzard Peaks (z5boss), Sky Babylon (z7boss)
  and Zone 8 skies (sky left at its default place); m229 places them (Sky Babylon's spires now show). Frame-to-frame glitch counts:
  0 in every boss on both builds.
- **Fixed:**
  1. Crash (m225-m228) entering the Coral Cave / Zone 6 boss (z6boss) with Widescreen bosses on: its sky panorama is 8 x 8 px; the
     progressive search asked for 3 best places out of 2. Fixed.
  2. Zone 7 / 8 bosses (m224 rule): their arena loads with scene 11 (not 10), so the first ~55 frames showed the DS screens. Scene 11
     added to the arena scenes.
  3. Sky search: final refine also +-4 / 8 px in y for the best 3 places; tie tolerance tightened (rs.size / 2 or 2.5%: the aurora
     sky kept a place 8 px off). Sky time per frame on the bosses: mean 1.0-3.2 ms, max 12.4 ms (one frame), no crash.
- Gate unchanged (7 / 23, 12 / 3, 2 / 1).

## Addendum 243 (m230): Colors boss white freeze after the results screen (Unlimited Boost writing into the freed player)

- **Report.** Colors boss picked with the level select, other cheats on, Super, boss beaten: the screen froze to white after the results.
- **Reproduced** in the harness on the Sweet Mountain boss (`100:5`; boss gauge 0x0216d948 set to 1% once at f880 with the new
  SR_COL_POKE1 helper so the scripted fight ends it). Bisected by cheat: the freeze needs **Unlimited Boost**; Super, rings, lives, time and
  emeralds without it pass (Super had already ended when the timer stopped). Frames 2900+ stayed pure white with the cheat on; without it the story scene loaded.
- **Cause.** In boss arenas the player check (pOK) passed on the boss stage tag alone (the DS display-mode test is for stages), and the
  game leaves the player pointer 0x02120850 set after the boss. So on the results screen and during the teardown the cheats kept writing
  into the freed player object (boost gauge +0x654 = 4800 every frame), which corrupted the heap, and the next scene never loaded.
- **Fix (worker).** In boss arenas the player counts only while its heap block is in use ('UD' header at P-0x10, player-sized) and the
  level timer has run within 120 frames, or the game is paused with the same block (Super is kept through a pause: tested 300 frames).
  SR_COL_NOLIVEGATE=1: old.
- **Checked.** The repro now goes results -> story -> next scene with all cheats; Super still starts / swaps the model in the Asteroid
  Coaster boss; pause keeps Super. Gate 7 / 23, 12 / 3, 2 / 1.

## Addendum 244 (m231): Rush 1 boss pause panel with the 3D resolution above 1x

- **Report.** Rush 1 bosses: the pause screen's boss box (zone, boss, health bars) is gone. Settings: Direct OpenGL on, 3D resolution > 1x.
- **Found.** The harness (1x 3D) showed the box in all 8 bosses, same as m223. In the full-resolution window path (now testable: SR_WIN_SCRIPT=1
  under xvfb-run with EGL, direct GL window up) paused arena frames were left at 1x so the box could be pasted into them (Addendum 136), but
  with the native 3D that 1x frame has no 3D at the sides (black bars) and it went to the window as a 684-wide RGB image, the one frame type
  the window draws only while paused.
- **Fix.** Paused arena frames are made at full resolution like every other arena frame, and the box is drawn over them as its own BGRA image
  (direct GL draw list; the SDL path blits it). The 1x output still has the box pasted in. SR_BPANEL_OLD=1: old.
- **Checked.** Direct GL at 4x and the SDL window at 2x, Leaf Storm boss paused: full arena at full resolution, box bottom right. Gate 7 / 23, 12 / 3, 2 / 1.

## Addendum 245 (m232): Rush 1 boss pause panel in story mode; black screen after a boss cut-scene (open)

- **Report (user, m231).** The Rush 1 boss pause screen still shows no boss health panel. Also: after a boss act's cut-scene ends, the
  screen goes black.
- **Pause panel: found.** Every earlier test entered the boss with the Level Select jump. In story mode (user's save: Gameplay -> Sonic ->
  zone panel -> VS BOSS; tools/harness/r1story.txt reaches the Zone 1 boss fight at ~f2000 with sr.sav; D = down) the game pauses with a smaller menu: the PAUSE title
  over CONTINUE / GO BACK, the title 24 px higher (DS y 66) than in the Level Select pause (y 90, with the bracket banner the template was
  cut from). The banner match never passed, so the game was never seen as paused and no panel was drawn at any 3D resolution.
- **Fix (wideplay `_pause_title`, Rush 1 only).** When the banner match fails, the PAUSE title box (rows 20-31, columns 30-73 of the
  existing pause_banner.npy = DS x 110-153; no new asset) is looked for at any height y 40-120. Prefilter on three pixels down its left
  edge, full test (colour tolerance 16, > 90 %) only on those rows. SR_PAUSE_OLD=1: old.
- **Checked.** Story Leaf Storm boss paused: panel bottom right (1x harness, both layouts of the pause). Level Select pause unchanged.
  No false pause in 5000 unpaused story-boss frames (fight, deaths, act restarts). Gate 7 / 23, 12 / 3; Rush Adventure (Level Select
  jump, no state here) 0 / 0.
- **Black screen after the boss cut-scene: not reproduced.** The harness could not defeat a Rush 1 boss: real boss HP is u8 0x02369AC8
  (8 = full; the AR 'one-hit' code writes 1 there and at [0x0209121C]+0x38) but it only drops on a hit; scripted fights, Super + boost
  runs and teleporting Super Sonic (player 0x02090D40 +0x10/+0x14, 1/4096 px units) onto the boss column (0x020900C0: x 14, y 32) landed
  no hit in ~30 runs. Suspect (same class as m230): the Rush 1 cheat / Super writes are gated only on display mode + boss-act byte
  0x022C457D == 2 + camera target 0x0236AC60 with a player-code handler, which may all stay set after the boss while the player is freed.
  Asked the user for an F5 state shortly before the last hit.
- **Debug added.** SR_POKE1=frame:addr=val:size,... (worker, any game; Linux worker only until the next Windows worker rebuild);
  SR_DSDUMP=frames (wideplay: both DS screens + header of boss frames to /tmp/ds_<f>.png); N3D_WINDPY=1 (Linux native3d.so: the
  renderer shares with the xvfb window through its display, so the GPU-resident direct-GL path (shared 1, 'hi' frames) runs in tests).
  Note: reading the window back on xvfb/llvmpipe is not reliable once the native renderer runs (stale buffer); judge with SR_DESCSHOT.
- **User (after m232):** both fixed in play: the story-mode pause panel shows, and the black screen after the boss cut-scene no longer
  happens, with all cheats on. The black screen was never reproduced and m232 has no change aimed at it; reopen with an F5 state if seen again.

## Addendum 246 (m233): Altitude Limit 2 scan (Sonic, Super Sonic, Blaze, Burning Blaze); parachute pack copied along the cloud bank

- **Request.** Full scan of Rush 1 Zone 6 Act 2 as Sonic and Blaze, Super on and off, without regressing the backgrounds, the cloud
  bank or the boss fixes.
- **Runs.** Level Select jump `100:16:CHAR`, scripts z6n (hold right + boost, jump every 75 frames) / z6s (same + A, B at f170-182 for
  Super), rings + lives cheats. New worker test helpers so the act can be crossed: SR_R1_NOFALL=lo-hi,... (world x ranges; the
  camera-target player is held at the height it last stood level for 8 frames when it sinks 100 px below it), SR_R1_POSLOG=N,
  SR_TGTELE=frame:x:y, SR_TGJUMP=x0-x1:tx:ty (+ SR_TGTELE_P = the real position copy; in Altitude Limit 2: 020950b0, y + 18).
  `SR_R1_NOFALL=3200-14500,15200-60000` reaches x ~15,500 (about 0:48, past the first star post) for Sonic and Blaze. NOT covered: the
  vertical section after x ~15,600 (jet sled / bridge; every teleport target tried walled or killed the player) and, for the Super
  runs, the stretch after their first stop (Super Sonic held at a pillar at x 9,206; Burning Blaze at 12,278).
  Note: SR_ANTISTUCK writes fixed addresses (0x2090b60...) that are not the player in this act: do not use it here.
- **Fixed: parachute pack copied 3x along the bottom of the view (Super Sonic, 0:05-0:07).** On the DS one pack sits on a rail on the
  bottom screen. It is not in the world-sprite list and has the bank's 3 palette bits, and its colours were learned into the bank's
  colour memory on the first bank frame, so it was taken into the screen-wide decoration and repeated every 256 px. Now (hud_both,
  Altitude Limit only): decoration pixels whose colour the bank's own entries never draw (+ 2 px of neighbours that differ from the
  bank there) are in front of the bank: the decoration takes the bank entries' pixel there, and the pixel stays in the sprite layer
  (the copy-erase only removes exact bank values). SR_R1_BANKFRONT_OLD=1: old; SR_R1_BANKFRONTLOG=1 logs it. Fires only frames
  407-503 of the Super run.
- **Seen and left (native or by design):** the grey tile fragments falling in columns under the big frame at ~0:46 (the plain reference
  worker shows them too; with the limits removed more stay visible); the rail looking dashed where it passes behind the bank's cloud
  tops (bank pinned to the screen bottom in front of the level, as on the DS); Super Sonic's translucent boost aura pale pink over
  white cloud (m193 turns the aura gold; the DS shows the game's cyan); the doubled 'SONIC THE HEDGEHOG' strip on the death card;
  Blaze's fire boost / spin flames.
- **Check mode is no use in this act:** the DS screens show another vertical slice than the view (own camera), so SR_CHECK_SELF scores ~0.5.
  Use SR_DSDUMP (now any scene; with --check also the plain reference worker's screens as /tmp/dsref_<f>.png) and SR_FULLBG=1.
- **A/B vs m232 (same worker, WDIR=m232 wideplay; run.sh now takes WDIR):** Altitude Limit 1 and 2, all 4 variants, 2600 frames:
  identical except the 10 pack frames. Water Palace 1 / 2 identical (first version also changed the view's last row there: limited to
  Zone 6). Bosses 2, 5, 8, 11, 14, 17, 20 identical. Story-mode boss pause panel still shown. Gate 7 / 23, 12 / 3.

## Addendum 247 (m234): Direct OpenGL switched itself off at startup (user perf regression, m233)

- **Report.** Slower in m233, most with Super Sonic dashing on rails. User files: perf_log.txt, direct_gl_log.txt, settings.json, an
  Altitude Limit F5 state.
- **Found.** Every perf-log line says `sdl`: the direct OpenGL window was off (settings: direct_gl false, direct_gl_auto m233). The
  direct_gl_log shows the window made several times within one second of starting (windowed 1632x916, then borderless 1920x1080, then
  again at +5 s). Each time the startup check found its own "pending" flag (set by this run, cleared only after 60 frames) and counted a
  failed start; after two it switched direct OpenGL off for this build. The compose code is not slower: the user's state, m232 vs m233,
  same worker: compose identical (f-compose 40.7-41.5 ms here on llvmpipe both).
- **Fix.** A pending flag this run set is not a failed start (DGL['pend_here']); only a previous run's unfinished start counts, as meant
  (m185/m186/m219). Checked in the xvfb direct-GL window: fresh start keeps direct GL (pending cleared at frame 60); a previous unfinished
  start + 1 earlier failure still falls back. The user's settings (off by m233) are tried again automatically by m234 (line 956 rule).
- **Seen in the user's state (not changed):** standing Sonic cycles blue / purple / orange / white every few seconds, also without the
  Super cheat and with SR_SUPER_NOPALSWEEP=1; the worker's own DS picture shows the same, live Super runs stay gold. Likely a state saved
  while Super, loaded by a fresh worker. Ask the user if it happens in play.
- Gate 7 / 23, 12 / 3.

## Addendum 248 (m235): Sonic white / mauve / orange for ~5 s after Super (user state, Altitude Limit 2)

- **Report.** Super Sonic's colours broke once after the glider (parachute) section; like the old colours-after-a-pit-death bug.
- **Found (user state, Zone 6 Act 2 at the star post x ~15,480, level timer just restarted).** The cycling is the game's own player
  effects: the invincibility flash (+0x3B4, white on odd frames, 0x023447BC) and the infinite-boost pulse (+0x3B6, palette blend at
  0x0206C7F0 called from 0x02344744). While Super the worker holds both (999 / 0x140) and hooks the three colour calls to neutral. The
  state held 937 / 258 counting down with the gauge at 4800: Super's values with no Super. With unlimited lives a death does not end
  Super, so it was saved while Super; the worker that loads it is not Super (no hold, no hooks) and the timers ran down with the game's
  colours. Also: an exit on a frame that is not play (death, respawn) skipped the exit clean-up (Addendum 43 block needed playS).
- **Fix (worker).** (1) An exit on a non-play frame is cleaned up at the next play frame (only values still at Super's levels).
  (2) After the worker starts or loads a state, the first play frame clears the three values when they are exactly Super's pattern
  (invT 900-999, +0x3B6 0x100-0x140, gauge 4800) and Super is off. SR_R1_SUPEREXIT_OLD=1: old (both).
- **Checked.** User state: blue Sonic from the load on (Linux worker and the new Windows worker under Wine; the m231 Windows worker
  cycles). Super runs (time-over death, jet-sled fall after the star post, pillar stall): clean-ups logged, game values unchanged
  otherwise. Windows worker rebuilt (zig 0.17.1 via pip, wrappers in /opt/zigmingw/bin; 3.4 MB vs 5.6 MB): old vs new exe under Wine
  identical on the Zone 1 boss, Altitude Limit 2 Super and Colors Planet Wisp. Gate 7 / 23, 12 / 3; bosses 2, 8, 17 identical.
- Windows test path: `apt-get install wine64`; a wrapper script `exec /usr/lib/wine/wine64 X.exe "$@"` passed as `--exe` to run.sh
  (extra args come last) runs the harness on a Windows worker.

## Addendum 249 (m236): Altitude Limit 2 laser beam missing / cut to the DS screen's width (scan past the star post at x 15,600)
- **Seen.** Scan from the user's state (hold right past the jet sled, floating platforms at x ~20,000): the emitter's horizontal laser
  (palette 10, 32x8 pieces, a world-fixed row at world y ~3,325 that the player lands on) was missing for ~40 frames, then drawn only
  over the DS screen's columns: a free left end mid-view and a gap to the emitter at the right wall.
- **Cause.** The cloud-bank palette finder (m162/m167) takes palettes with many entries along the DS screen's lower rows and a
  screen-wide row. The beam's row lay wholly below the DS screen (DS row ~330) but counted: no lower bound on the row. Palette 10 was
  taken for the bank, the beam row dropped as a bank row, its tiles kept as bank tiles, and later the m216 bank-edge rule cut every
  piece past the DS screen's edges.
- **Fix (wideplay).** (1) Bank palette candidates must be on the DS screen (DS row < 192); SR_R1_BANKLOW_OLD=1: old. (2) The beam
  also passes low through the DS screen (DS rows 171-189 on the second life, 18 frames) and was taken then; the bank tile memory then
  cut it for the rest of the act. A palette joining an established bank palette now counts only after 60 frames in a row (the bank's
  own palette 3 holds for thousands of frames; joiners seen: 5, 7, 10, 11 for 18-33 frames), and the bank-edge cut only applies to
  tiles of the current bank palettes. SR_R1_BANKHYST_OLD=1: old.
- **Checked.** User state 2,500-2,640 and the second life 4,060-4,200: beam continuous from the view's edge to the emitter (left
  emitter at 2,540 too, absent before).
  Gate 7 / 23, 12 / 3. Altitude Limit 1 and Water Palace 1 (Sonic / Super / Blaze / Burning Blaze, 2,600 frames each) and bosses
  2, 8, 17 identical old vs new. Altitude Limit 2: 3 of 1,040 frames differ, all a beam now drawn whole (old: missing at the view's
  bottom, or jumped to another row for one frame in a death fade).
- Debug used: SR_ENTDBG=f:y0,y1 (entries + header + lview of one frame) and SR_BANKROWLOG=1 - not shipped. Open (old and new alike):
  a 2-4 px step in the beam near its emitter on some frames (the pieces' list rows agree; not traced). The far side of the floating
  platforms (x ~20,300, wall with the emitter) is not reached by the scan scripts yet.

## Addendum 250 (m237): ghost pieces by the HUD and in the cloud bank (Altitude Limit; item box after the parachute drop)
- **Seen.** Scan of Altitude Limit 2 past x 20,300 (rails, parachute drop, door, glider section): after the parachute landing an item
  box sat cut up against the boost gauge (icon, base) while the real box was on the floor below. A/B over the act starts showed the
  same class elsewhere: platform / jet / ring fragments beside the gauge, behind the timer, and ring outlines inside the cloud bank.
- **Cause.** The wide view keeps objects the DS has off its screen (below / beside it). Their OAM place is 8-bit y / 9-bit x, so the
  DS shows them wrapped: an object 326 px below the screen top appears at row 70. The HUD / cloud-bank capture takes DS-screen pixels
  that no world sprite of the list explains; the list has the object at its true place, so the wrapped copy counted as HUD / bank and
  was drawn in the HUD corner or in the bank (the real object stays where it belongs).
- **Fix (wideplay).** The world-sprite masks of the bank / HUD capture also draw, for each entry whose view place differs from its
  OAM place by whole wraps (y 256, x 512, within 24 px), a copy at the OAM place, from the list the DS screen shows (one frame older).
  SR_R1_WRAPDUP_OLD=1: old.
- **Checked.** Gate 7 / 23, 12 / 3. Water Palace 1 (4 runs) and bosses 2, 8, 17 identical to m236. Altitude Limit 1 / 2 (8 runs):
  101 of 2,080 frames differ, every one checked a ghost removed (HUD corner, timer, bank); no world sprite lost.
- **Open.** The step in a beam between two emitters is in the worker's lists: the pieces of one emitter's half land 3 px apart (OAM
  76 / 79 for the two halves, list rows 332 / 335 for pieces of the same half) - the per-entry view rebase (m212 / m215), not traced.
  Route notes (user state): SR_TGJUMP=20150-20400:20300:1600 SR_TGTELE_P=020950b0 drops onto the rails / parachute part; holding
  right + boost (y) breaks the door at x 21,174; the glider part past x 22,000 ends at a wall at 22,198 (not passed yet).

## Addendum 251 (m238): steps in Altitude Limit laser beams (worker)
- **Seen.** (1) A beam fired between two emitters (glider part, x ~22,100-22,400) showed a 3 px step: two 32 px pieces higher and
  4 px to the right of the rest while the camera moved. (2) A one-emitter beam (floating platforms, x ~20,100-20,700) showed its last
  two pieces next to the emitter 2 px lower on frames with vertical camera motion.
- **Cause.** (1) The game computed the pieces' places with the old view, but the capture hook tagged two of them with the new one
  (list written across a frame boundary): their world row came out 3 px off (their screen row equals their old-view mates'). (2) The
  m215 row rule put the beam's pieces on its 32 px grid in screen terms (a row across the DS screen); the end pieces (16 px off the
  grid) stayed in world terms, 1-3 px apart while the camera moved.
- **Fix (worker, Rush 1 only).** (1) In a row of >= 4 equal pieces, a piece off the row's most common world row takes the view of its
  edge-to-edge neighbour on its own screen row (SR_R1_CVFIX_OLD=1: old). (2) Pieces on a row's line that are off its grid go with
  the row (SR_R1_ROWMATE_OLD=1: old). A first version of (1) without the neighbour test moved separate decorations in Leaf Storm
  (gate y 23 -> 30); with it the gate is unchanged.
- **Checked.** Beam steps: 2 of 30 frames -> 0 (glider part), 5 of 79 -> 0 (floating platforms). Gate 7 / 23, 12 / 3 (unchanged).
  Old vs new worker (same wideplay): Altitude Limit 1, Water Palace 1 and 2 (Sonic / Super / Blaze / Burning Blaze, 2,600 frames each),
  Leaf Storm 1 and bosses 2, 8, 17 identical; Altitude Limit 2: 10 of 1,040 frames differ, all a stepped row made straight (spike
  strips on rails had the same step: two pieces 3-4 px off) or the beam in a death fade. Windows worker rebuilt (zig, as m235) and
  run under Wine: beam steps 5 -> 0 on the user state, like the Linux worker.
- Scan notes: Burning Blaze teleported with SR_TGTELE crashes the game (ARM9 abort; the helper writes the wrong structure for the
  Super Blaze model) - a test-helper limit, not a game bug.

## Addendum 252 (m239): long-form scan of all three games; Rush Adventure terrain black at act start
- **Scan.** Level Select runs (2,600 frames, Sonic, hold right + boost / jumps) of Rush 1 Leaf Storm 1-2, Water Palace 1-2, Mirage Road
  1-2, Night Carnival 1-2, Huge Crisis 1-2, Dead Line 1-2, extra zone 1-2; Colors Tropical Resort, Sweet Mountain, Starlight Carnival,
  Planet Wisp, Aquarium Park, Asteroid Coaster (acts 1-2); Rush Adventure every act (Plant Kingdom to Sky Babylon, extra stages) and the
  boss arenas 6-8. Frames picked by visual distance (scan/pick.py), suspicious ones compared with both DS screens (SR_DSDUMP).
- **Found and fixed.** Rush Adventure, acts with a water palette path (e.g. stage 19 / z92): at act start, during the fade-in, the
  terrain was drawn as a black silhouette for ~0.5 s. The underwater-palette finder took the faded (near-black) live palette as the
  stage's underwater palette: the m205 fade test allowed up to 60 levels darker, and a dark terrain palette (mean ~54) faded to black is
  only 54 darker. A palette that lost more than 65% of the stage palette's brightness is now a fade too. SR_UWPAL_DARK_OLD=1: old.
- **A/B (m238 vs m239 wideplay).** Gate 7 / 23, 12 / 3. Rush Adventure Plant Kingdom 1-2, Machine Labyrinth 1-2, Coral Cave 1-2
  and Colors Aquarium Park 1-2 identical; z91 / z92: 2 of 200 frames each differ, both the act-start terrain now coloured.
- **Blaze pass.** Rush 1 Burning Blaze (Leaf Storm, Water Palace, Mirage Road, Night Carnival, Huge Crisis, Dead Line, extra zone)
  and Rush Adventure Blaze (Plant Kingdom, Machine Labyrinth, Coral Cave, Haunted Ship, Blizzard Peaks, Sky Babylon, Pirates' Island):
  no new defects; z71 act start now shows the Venice picture.
- **Checked, native (DS shows the same).** Dead Line 2 Sonic doubled ball (two jump-ball frames on the two screens), Colors Planet
  Wisp 1 grey band / zoomed columns (the DS's own rotated BG), SRA z8 boss floor hole, Huge Crisis tank seams.
- **Also fixed by it.** Rush Adventure z71 / z72 (stages 21, 22): the first ~30 frames after the white fade showed the backdrop file's
  lower (underwater, pillars) picture with a grey floor: the same faded palette made the water code treat the whole view as underwater.
- The junk-in-corners detector (scan/junk.py) gave only false hits (twinkling stars with the camera still); the frame review found no
  junk sprites in corners in any game.

## Addendum 253 (m240): release cleanup (test helpers compiled out, switch inventory) and long-session check
- **Test helpers.** The worker helpers that write game memory (SR_ANTISTUCK, SR_COL_POKE1, SR_R1_NOFALL, SR_TGTELE, SR_TGJUMP,
  SR_TGTELE_P, SR_POKE1) now read their variable through `srDevEnv`, a macro that is `getenv` in the Linux / harness build and a null
  pointer in a release build (`-DSR_RELEASE`, added to windows/build_windows_zig_jit.sh): the Windows worker contains none of them.
  A first version as an inline function crashed the Linux worker in the Leaf Storm gate run (SR_ANTISTUCK; segfault in the m233
  fall-catch block under -O2); the macro is identical to the old code. Core-side TraceOracle pokes (SR_TRACE_POKE*) are unchanged.
- **Switch inventory.** `wide/SWITCHES.md` (generated from the source): all 665 `SR_*` variables read by wideplay / workerlib /
  native2d / the worker, grouped as test helpers (7), restore-old switches named *_OLD (27), other options / test switches (444) and
  debug output (187), with where each is read and the comment on that line. All `_OLD` switches are kept.
- **Checked.** Gate 7 / 23, 12 / 3. Windows worker rebuilt (release): under Wine identical to m238's on Altitude Limit 1, Coral Cave 1
  and Sweet Mountain 1 (450 frames compared).
- **Long session.** Rush 1 Huge Crisis 1 loop, 45,000 frames (28 min, time-over deaths and respawns): 27.1 fps average (compose
  33 ms/f, as in short runs), compositor memory 365.0 -> 368.6 MB, worker constant (275 MB); no crash, no stall. Colors Sweet Mountain 2,
  30,000 frames (17 min): 28.6 fps (compose 31 ms/f), compositor 356.1 -> 358.1 MB; no crash, no stall.

## Addendum 254 (m241): Rush 1 boost-gauge star pixels stuck mid-view (top)
- **Seen (user).** A few pixels of the spinning star at the top of the boost gauge stayed at the DS screen's place (upper middle of
  the view) instead of moving to the view's left edge with the gauge. Reproduced with Blaze / Burning Blaze in every Rush 1 act (42 of
  185 sampled frames in Leaf Storm 1); with Sonic the star sits lower and was not affected.
- **Cause.** The m226 HUD layout (hud_layout.npz, measured) has a gap at DS rows 26-30 between the top bar and the gauge. The star's
  tips reach into it (its sprite starts at row 26), so those pixels were not HUD and were drawn as a world sprite at the DS place.
- **Fix (wideplay).** Rush 1 layout: rows 22-30, x 0-20 (the star's box) count as HUD. SR_R1_STARGAP_OLD=1: old.
- **Correction.** Super Sonic was affected too (his star is taller), and Sonic in Altitude Limit 1 on some frames.
- **Checked.** Stuck pixels 42 -> 0 frames. Gate 7 / 23, 12 / 3. A/B vs m240 (Leaf Storm 1, Water Palace 1, Altitude Limit 1, Dead Line
  1; Sonic / Super / Blaze / Burning Blaze; bosses 2, 8): every difference lies in DS rows 26-32 at the gauge corner and the star's
  DS place (the star's tips moved); Sonic and Blaze in other acts and the bosses identical.

## Addendum 255 (m242): route scan from boot; Rush 1 character select drawn as a boss arena; 4x menu models cleaned
- **Route scan.** All three games run from boot through the menus with four menu paths each (A / down + A variants; 9,000 frames;
  pause / unpause and back-presses in play), plus the Rush 1 story route to a boss. Menus, title screens and the story boss
  path: no defects except the two below.
- **Character select as a boss arena (Rush 1).** The character select before a story act (Extra Zone here) has 3D on and the last
  stage's zone / act tag (act 3): it tested as a boss arena and was drawn as one wide screen - black, only the 3D model and the
  banner; the background, portrait, ring and name plate were missing. Fix: the worker sends hdr[30] bit 7 for Rush 1 (camera
  target 0x0236AC60 set = a player exists; 0 in the menus); a boss tag with no player for 30 frames is not a boss (as m224 for
  SRA). SR_R1_BOSSTAG_OLD=1: old. Story boss route A/B: identical except 4 white-fade frames leaving the character select (now
  the two DS screens, white, as on the DS).
- **Distortion behind the menu models at 4x (user).** Sonic / Blaze on the character select showed blocky 1x pieces around and
  inside the hi-res model: (1) opaque 3D the DS shows a few levels off (lighting rounding) or 1 px apart (model turning) counted as
  'not shown' and stayed 1x; (2) the background behind the model was filled from the nearest known pixel - the DS's outline /
  edge-blend pixels - leaving navy / blue streaks in every gap the 4x model leaves; (3) the DS's edge-blend fringe just outside the
  model stayed 1x. Fix (_screen_hires, Rush 1 only): (1) a pixel matching the 3D or a 3x3 neighbour within 40 is 3D; (2) the
  background comes from pixels >= 2 px clear of the 3D; (3) fringe pixels whose colour lies between the background and the model
  take the background. 2D whose colour continues outside the model within 4 px (the black ring in front of the shoes) is kept.
  SR_SCREEN_NBR_OLD=1: old. Colors and SRA unchanged (their large 3D screens cost +75% time with it; untouched). Cost on the
  Rush 1 character select ~7 ms / frame (software GL, loaded).
- **Not changed.** The 4x model outline is thinner than the DS's 1x outline (the renderer's edge marking); the dotted look on some
  edges is the DS's own 1x outline meeting the thinner one.
- **Checked.** Gate 7 / 23, 12 / 3. 4x A/B: Rush 1 boot -> menus -> character select (327 frames): 48 differ, all the character
  select's models (cleaner; the Sonic + Blaze 'Extra' pick lost its blocky smears); bosses 2 and 8 at 4x and Colors menus at 4x
  identical. Windows worker rebuilt (one line: the player bit); Wine is broken in this environment since its
  restart (wine64 crashes in `cmd /c echo`), so the m242 Windows worker was not run here.
- Debug: SR_OUT_HIRES dump made robust (a non-picture hires at boot crashed it).

## Addendum 256 (m243): crash in `hud_both` in Altitude Limit 2 (IndexError on an empty decoration mask)
- **User report.** Rush 1 Altitude Limit 2 (stage z62), about frame 21,000: `IndexError: index 0 is out of bounds for axis 0 with size 0`
  at `rows_[rr_[0]:rr_[-1] + 1] = True` in `hud_both` (traceback through `compose_view` -> `_jt` -> `hud_both`; the thread pool only
  re-raised it). Only an F5 state from shortly before the spot was available.
- **Cause.** The m233 rule (Zone 6 only) takes the pixels that are 'in front of' the cloud bank out of the decoration:
  `d_ = d_ & ~(fr_ & (bi_ == 0))`. The `d_.any()` test at the top of the block runs before that line, so when every remaining
  decoration pixel was 'in front' and the bank's own entries draw nothing there, `d_` is empty by the next line and
  `np.flatnonzero(d_.any(1))` has no rows. m233 introduced the case; Zone 6 only because the rule is.
- **Fix (wideplay).** `rows_` is only filled when there is a first / last row; with no rows the bank fill (`fl_`) is empty and the
  decoration stays empty, which is what the frame is. No switch (the old behaviour is the crash).
- **Not reproduced naturally.** The user's state loaded here (Super, all cheats, 3,000 frames through the vertical section): the rule
  fired 74 times (frames 970-1150) but `d_` never had fewer than 11,195 pixels, the 'in front' part at most 6% of it, so the empty
  case did not occur. The user's exact inputs / Super form / frame were not known. Verified instead with a forced test
  (temporary hook, not shipped): `d_` set empty on frames 1000-1099 of that run. m242: the same `IndexError` on the first forced
  frame; m243: all 1,300 frames run, forced frames included.
- **Checked.** Gate (SRA from the jump `450:1:0`, 3,500 frames; the SRA state is not in the zips): Rush 1 7 / 23, Colors 12 / 3,
  SRA 0 / 0. A/B m242 vs m243 on the user's state (Super + all cheats, 3,000 frames, a frame every 25): 120 frames, 0 differ.
  Windows worker unchanged (no worker source change), so `wideworker.exe` is the m242 one. The Windows package itself was not run
  here (no Windows / Wine); only `wideplay.py` and `HANDOFF.md` differ from m242 in it.

## Addendum 257 (m244): Rush 1 final boss drawn as two DS screens; slow character select / 3D cutscenes at 4x (both m242 regressions)
- **User report (m243 perf_log + direct_gl_log).** (1) The Rush 1 character select ran slow; the Sonic & Blaze Extra Zone cutscenes slower; (2) then the
  final boss was the two DS screens (the 'SONIC vs EGGMAN' card and the fight), where m241 drew one wide screen.
- **Reproduced from the menus, not from a state.** Boot, Start, Gameplay, character select (right x2 = EXTRA, Sonic & Blaze), then A / Start through the cutscenes
  (`/home/claude/runs/sbD.txt`: S at 300 / 420 / 540, A 700 / 780, r 880 / 920, A 1000, then S + A every 60 frames until 1760).
- **Cause of the boss.** The whole Extra Zone carries tag `h18 & 0xFFFF == 0x208` and the camera target (`0x0236AC60`, hdr[30] bit 7) is never set in it,
  not in the cutscenes and not in the fight. The m242 rule 'a boss needs a player within 30 frames' (added for the stale-tag character select)
  dropped `boss` 30 frames after the fight began (frame 1800 `boss=True`, 1830 `nopl=38 boss=False`); the run then stayed on the VS card as two stacked screens.
  `SR_R1_BOSSTAG_OLD=1` on the same route: the fight runs and is one wide screen (m241). Level Select's Zone 8 boss (`0x207`) does have a player, which is why the
  m242 route scan missed this; the Extra boss is not in Level Select.
- **Fix (boss).** The no-player rule skips tag `0x208` (`SR_R1_FINALPL=1`: apply it to the final boss too). Same route, m244 vs `SR_R1_BOSSTAG_OLD=1`: 60 frames, 0 differ.
  Residual risk: a character select reached after the final boss in the same session may still carry tag `0x208` (stale) and would then be drawn as a boss arena again
  (the m242 symptom); no worker bit separates the two (hdr[30] bit 0 is set in both, bit 6 is the act-clear tally).
- **Cause of the slowness.** The m242 clean-background / fringe cleanup in `_screen_hires` (`nbr_`, Rush 1 only) ran 81 / 25 / 9 offset passes of fancy-indexed numpy over every
  candidate pixel: about 2,000 small numpy calls per screen (the perf log's `sh-masks` 41 ms of a 55 ms compose; here 27 ms mean, 173 ms worst on the large cutscene screens).
- **Fix (speed).** `_contd_vec` (one batched gather, candidates with no clean pixel within 4 px skipped), the 3x3 and 5x5 steps as one gather each on edge-padded arrays
  (`np.pad` 'edge' = the old `np.clip`), channel-wise `np.maximum` instead of reducing a 3-wide axis, EDT indices only. Same result: bit-identical to the loops on two real
  character-select frames and on 120 synthetic scenes (full-screen models, translucent rims, border contact, empty). Same stretch on the large 3D screens, same 4x route:
  m243 26.8 ms mean / 173 worst, m244 9.2 mean / 21 worst (m241 had none of this, about 2.5 ms for the rest of the stretch). `SR_SCREEN_NBR_OLD=1` still switches the cleanup off.
- **Checked.** Gate (SRA from the `450:1:0` jump): Rush 1 7 / 23, Colors 12 / 3, SRA 0 / 0 (same as m243). A/B m243 vs m244 at 4x, character select + all Extra Zone cutscenes
  up to the boss (1,780 frames, one in 20): 89 frames, 0 differ; whole-route compose 21 -> 17 ms/frame (Linux, CPU path).
  **Correction (Addendum 258):** those 89 frames were the 1x DS pair the harness saves, not the 4x hi-res output, so that A/B did not cover hi-res pixels. The cleanup block itself
  is bit-identical to the loops on real frames and on 300 synthetic cases, which is what the speed fix rests on; Addendum 258 compares real hi-res dumps.
- **Not checked.** The Windows package (no Windows / Wine here), the GPU compositing path (no `moderngl` here), the fight past the first minute of the final boss, and the
  stale-tag character select after a completed final boss. `wideworker.exe` unchanged (m242's).

## Addendum 258 (m245): ghost of the 3D on the skip panel in the Extra Zone cut-scenes; blue outline on Sonic; the cut-scenes' cost
- **User report (three clips, 60 fps 1080p).** The Sonic + Chaos Emeralds, Blaze + Sacred Emeralds and transformation / fly-away cut-scenes before the final boss: outlines of the emeralds, glow
  clouds and Sonic on the bottom screen (the 'PRESS START TO SKIP' panel), slowdown; the menus are close to full speed again after m244.
- **Reproduced.** Boot, Start, Gameplay, right x2 (EXTRA), then A every 45 frames through every cut-scene, 4x (`tools/harness/r1_extra_full.txt`; the boss, tag `z93`, starts near frame 15,100). The
  scenes are at about frames 12,030-12,430 (Sonic), 12,990-13,430 (Blaze), 14,080-14,440 (fly-away). For fast tests: `--save-state-at 12040` at 1x once (`SR_STATE_DIR`), then
  `--load-state-at 30` with `tools/harness/r1_extra_Aonly.txt` (that script has no Start presses: Start skips cut-scenes). `SR_HIRES_SAVE=dir SR_HIRES_EVERY=n` dumps the joined hi-res output
  (1024 x 1536 at 4x, top screen above the bottom, channels in BGR order); the harness PNGs of these scenes are only the 1x DS pair.
- **Cause (ghost).** The 3D list of the scene is matched against both screens (`_screen_hires`, accepted from a 0.35 match). The scene has a full-screen opaque black backdrop, so the black-ish bottom
  screen matched it at 0.35-0.72 while the top matched at 0.95-0.98; the glow / sparkle / edge layers were then drawn over the panel (21-35k pixels). In the fly-away the game alternates the
  3D between the two screens every frame: the screen without it showed the list at 0.55-0.89 through the backdrop, a black-only list at 1.0 on the other. In every one of these frames the
  non-dark opaque 3D pixels (the coloured ones) matched the weaker screen by 0.00-0.06; on a screen that really shows the 3D they match by 0.9 and up (0.17 -> 0.96 while the scene fades in).
- **Cause (outline).** The m242 menu-model cleanup (`nbr_`) ran on these 3D scenes too (opaque backdrop everywhere) and put a blue outline round Sonic and made the cloud shapes worse
  (`SR_SCREEN_NBR_OLD=1` showed it).
- **Fix.** (1) `_screen_hires` keeps the match score and, below 0.95 for a Rush 1 `ds` screen, the match of the 3D's non-dark opaque pixels (`_SCRI`, `_SCRS`, kept with the per-screen cache).
  At the menu / cut-scene call site: when the other screen scores 0.9 or more, this one scores lower and its non-dark match is under 0.15, this screen stays at the DS's own 1x pixels
  (`SR_SCREEN_BOTH_OLD=1`: m244). The same screen dropped 3 frames in a row is not matched for the next 3 (counted per screen: the alternating fly-away frames never trigger it; an earlier
  version of this counter did, and skipped the real screen). (2) The cleanup only runs when under 90% of the 3D is opaque (`SR_SCREEN_NBR_ALL=1`: m244).
- **Checked (4x hi-res dumps, one in 8 frames, from the saved state; DS truth = the 1x frames of the same run).** Mean |bottom screen - DS pixels|, m244 -> m245: Sonic emeralds 5.64 -> 0.00,
  Super Sonic 0.00 -> 0.00, Blaze emeralds 5.53 -> 0.02, Burning Blaze 0.00 -> 0.00, fly-away start 0.50 -> 0.02, fly-away end 4.37 -> 0.71. Top screen, same measure: 3.69 -> 3.04, 3.92 -> 3.42,
  3.79 -> 2.89, 7.83 -> 5.14, 0.75 -> 0.17, 3.85 -> 3.31 (lower = nearer the DS; the hi-res image differs from the 1x by design). Menus (boot to the character select to the first cut-scene, 19 hi-res
  frames): byte-identical to m244. Compose time over 1,300 frames from the state, runs alternated: m244 128 / 131 ms, m245 101 / 101 ms per frame (Linux, CPU path, software GL: compare, do not read).
  Gate (SRA from the `450:1:0` jump): Rush 1 7 / 23, Colors 12 / 3, SRA 0 / 0 (as m244).
- **Not checked / open.** The Windows package (no Windows / Wine here) and the GPU compositing path (no `moderngl`). The fly-away end still differs from the DS bottom screen by 0.71 on average:
  frames not looked at one by one. Only every 8th frame was dumped, so a one-frame flicker between hi-res and 1x on the alternating frames is not excluded (the per-frame decisions were logged and
  alternate as intended). The speed-up is the dropped screen's work; what else costs in these scenes was not separated. The Blaze scene was checked by the numbers above, not frame by frame.
- **Not shipped.** `native/srnbr.c`: a C port of the m242 cleanup, bit-identical to the numpy loops on 7 real frames and 300 synthetic cases (0.7-2 ms against 3-12 ms), not wired in and not built for
  Windows (the numpy version from m244 runs). Kept for a later build; if wired in it must stay a separate library with the numpy path as the fallback.


## Addendum 259 (m246): Rush 1 black screen / freeze after the boss cut-scene (Blaze Super form) - object heap fragmentation

- **Report (user, m245; F5 state quick_f3963f).** Blaze, Zone 1 boss, Super form on: the boss explodes, Eggman's escape cut-scene plays, the screen fades to black and the game stops (the cheat menu still loads other
  levels). The score card never comes. User: it was fixed before, so probably a regression.
- **Reproduced** from the state with the harness (`--load-state-at 30`, no input; the worker prints `STALL f1046`). Same with `SR_HOOKS_OFF=1`, `SR_NO_MEMGUARD=1`, `SR_ARM9X2=0`, JIT off, cheats off: not one of our hooks.
- **Cause (the game's own heap, not a hook).** After the cut-scene the game loads the next scene's NARC with one function (0x0204E940): it reads the LZ77 file to the tail of the object heap (expanded heap header
  0x020AFF00, free blocks 0x020AFF38..0x0224FF00, 1.7 MB), allocates the decompressed size (here 0x96BC0 = 617 KB) as ONE block (wrapper 0x02034A40) and decompresses into it (LZ77 0x02008648). In this state the free
  space is 950 KB but split: the character's resident NARC (0x4EE20, at 0x02142890), four 0x220 blocks and the 410 KB compressed file at the tail leave 600 KB, 374 KB and smaller gaps. The allocator fails; the
  wrapper then returns the main arena low mark (0x0236ACA0, via 0x02006ABC, OS arena table 0x027FFDA0); the decompressor runs to 0x0240182C, past the no-access area at 0x023E0000, takes a data abort at 0xFFFF0108
  and the ARM9 never comes back. (The earlier "LZ77 at f813 with a 0xCC source" reading was a frame too early: the file is complete at 0x021ECC40 by f811.) Not Super specific as such; the Super boss kill, the
  Level Select entry and the boss act's own allocations just left the NARC in the middle. The Blaze story state (quick_1) loads smaller blocks afterwards and does not hit it. Whether m241 or older froze on
  this state was NOT run (no old build here): the m232 black screen that "went away in play" and Addenda 221 / 243 were other causes (writes into freed memory).
- **Fix (worker, Rush 1 only).** The extended RAM (melonDS `ExtMainRAM`, the window the Super models use) gets 1 MB in front of the Super area (`SR_R1_POOL`). Each frame the worker checks the object heap
  (`EXPH` at 0x020AFF00, end 0x0224FF00): if neither its free list nor its used list holds a block at 0x02400000 or above, one more free block (1 MB - 16, signature `FR`, linked after the last free block, free-list
  tail field +0x28 updated) is appended. The allocator then finds the 617 KB in it; a free of that block merges like any other. Done at boot and again after an F5 load (the state's heap has no such block).
  `SR_R1_NOPOOL=1`: off (m245 layout). Debug: `SR_DBG259=1` (worker): LZ77 calls, allocator calls and the free-list link from frame 600.
- **Checked.** quick_f3963f.mst, 1,500 frames idle: cut-scene, then the "VS BOSS CLEAR!" score card (time bonus 45000, ring bonus 88000, total 383000), no STALL (m245: STALL f1046). Gate: Rush 1 7 / 23,
  Colors 12 / 3 (Rush Adventure untouched: the pool is Rush 1 only). Story route to the Zone 1 boss (3,000 frames) and the Extra Zone route (6,000 frames): no stall.
- **Not checked.** The Windows package on Windows; Sonic's equivalent (the same code path, no F5 state of it here); what the game puts into the pool block afterwards beyond this score card (the next
  scene was not played through).

## Addendum 260 (m247): Huge Crisis backdrop stacked (sea over machinery), no indoor / outdoor swap

- **Request (user).** Huge Crisis's widescreen backdrop switched between the sea picture and the machinery picture (the DS's two screens) as Sonic changed screen. Instead: one stacked picture, the
  outdoor sea on top leading down into the machinery, scrolling top to bottom with the level (like the other two-picture zones). User: which part reads as exterior or interior is subjective in 2D,
  so the height-based view is fine as long as the vertical scroll is natural.
- **Change (wideplay, backdrop layout).** Zone 5 (`z5`) joins Water Palace (`z2`) and Dead Line (`z7`) in the "already one continuous picture" list: the two 256 x 256 pictures are one 256 x 512
  picture (sea rows 0-255, machinery 256-511), zoom 3, top at the level's top, vertical speed capped at 3/4 of the camera (the m169 rule); the 30-frame swap no longer runs here. The DS shows the
  same arrangement (top screen sea, bottom screen machinery). Palette animation (the cycling red / orange lights) still comes from the live palette. `SR_R1_HC_SWAP=1`: the m246 swap.
- **Checked.** Level Select acts 1 and 2 (`100:12:0`, `100:13:0`, run right, 2,400 frames each, every 60th frame looked at): backdrop snaps (snapchk) act 1 0 / 0, act 2 0 / 0 (m246 act 2: 2 vertical
  snaps, the swaps). The sea horizon meets the machinery's top rail; outdoor stretches show the sea, low sections the machinery. Gate Rush 1 7 / 23, Colors 12 / 3.
- **Seen, not new.** Act 2 after a time-over restart: a few frames of sky with no level tiles around "Go!" - identical with SR_R1_HC_SWAP=1. Not checked: Act 2's vertical section past x ~15,600
  (the scripted run does not reach it) and the user's GPU path.

## Addendum 261 (m248): Aquarium Park (Colors, acts 1 and 2) backdrop = one stacked picture

- **Request (user).** Aquarium Park's backdrop did not show its layers right; make it one stacked picture with the same method as the other levels, and check act 2 too.
- **Before.** Since m201 the Colors water rule split the backdrop at the water line: the picture's surface part (dome, town, wall, seabed; rows 0-247) above the
  frame's water surface, its deep part (sunken town, seabed plants; rows 248-511) below, each band with its own height parallax. The view jumped whenever the surface
  crossed it: snapchk act 1 3 vertical snaps, act 2 4. Both acts use the same 512 x 512 picture.
- **Change (wideplay `r1_backdrop`).** Aquarium Park (`z5`) skips the water-line split: the whole 512-row picture scrolls with the level's height like every other stage
  (top at the level top, zoom 2 here, <= 3/4 of the camera's speed). The surface part's last 24 rows fade into the deep part's first row (seam = the first row from 64 that
  starts 8 flat rows; 248 in this picture), so the seabed runs into the depth instead of a hard edge. SR_COL_BDWATER=1: the m201 split; SR_COL_APNOBLEND=1: no fade;
  SR_COL_APBLEND=rows. Debug: SR_BDPIC=prefix saves each stage's backdrop picture once.
- **Checked.** Level Select acts 1 and 2 (`100:12`, `100:13`, run right, 2,400 frames, every 60th frame looked at): snaps act 1 3 -> 0, act 2 4 -> 0. Gate Rush 1 7 / 23,
  Colors 12 / 3.
- **Not checked.** The rest of either act past the scripted run, the GPU path, the Windows package on Windows.

## Addendum 262 (m249): Rush Adventure vine items; menu 3D from exact layers (rush05-recomp comparison); VSync on the menus; Colors scaling findings

User list (6 items) with a Plant Kingdom 1 F5 state (quick.mst, Burning Blaze, Unlimited Time on) and the rush05-recomp source (Prototype3LT).

- **1. Plant Kingdom 1, the three vines: no rings, no spiked bombs (FIXED).** The DS screen of our worker showed neither; with SR_HOOKS_OFF=1
  they were there. Bisected the 12 Rush Adventure hook PCs (new debug switch SR_HOOK_SKIP=lo:hi,... and SR_HOOK_LIST=1, TraceOracle.cpp):
  the spawn-rectangle widening of Addendum 71 (0x020383F8 / 0x02038430 / 0x02038410 / 0x02038450). The per-cell spawn callback (0x020385B8)
  creates an object only while it is in the list range but OUTSIDE that rectangle (the game's 'visible' area; compares at 0x020386E8 left,
  0x02038714 right, 0x02038740 top, 0x0203876C bottom; r7 = rectangle, r4 = layout entry, type = u16 entry+2, create = blx at 0x020387B8).
  Types 122 / 123 are the vine section's emitters: called every frame while off the DS screen, they launch the rings and bombs. Inside the
  widened rectangle they were never called. Now those two types see the DS-sized rectangle again (PC callbacks undo the widening on r1);
  every other object keeps the wide spawn. SR_SRA_EMITWIDE=1: old. Checked frame by frame against SR_HOOKS_OFF (DS screens, frames 280-640:
  same rings, same bomb), and in the wide view. Debug: SR_SPAWNLOG=1 (every spawn: type, x, y).
- **2. Menu 3D: stray pixels, slowdown (rush05-recomp comparison).** The recomp does not upscale its menus differently: its 2D engine
  records, per scanline, BLDCNT / master brightness / 3D position / BG0 priority (g_pc_layers) and composites the high-resolution 3D layer
  through the game's own layer order (melonDS compute renderer, 'pc raster'); 2D stays 1x (plus an edge-aware scale2x). Our menus did the
  reverse: match the 3D lists against the finished DS screen, guess which pixels are 3D, rebuild the background under it (m242-m245 clean-up).
  New (same idea, our renderer): melonDS's SoftRenderer::DrawScanline (GPU_Soft.cpp) draws engine A's line twice more before the real pass
  when engine A shows 3D (DISPCNT bits 3 + 8, display mode 1) and the worker's picture is used: with the 3D line empty (= the picture under
  the 3D, master brightness applied) and with an opaque marker (mask = 1 where the marker arrives untouched: no 2D in front, no blend, no
  brightness change; master brightness on -> 0, the line stays 1x). Worker: hdr[30] bit 16, per screen u8 on + RGB 192x256 + mask + 192
  line flags (TraceOracle LayU / LayM / LayLine, LayExpOn). wideplay `screen_hires_lay`: the existing GPU compositor n3d_hires gets fin =
  the DS screen, und = the exported under-picture, mask = the exported mask; the full-resolution 3D is blended by its own alpha. The list the
  screen shows is checked every 120 frames on the mask pixels (SR_LAY_RECHECK). In the direct window the result stays on the GPU (no
  readback). A screen without live 3D (display-captured 3D in cut-scenes) or without a list match falls back to the old path (m245 rules
  intact). Switches: SR_LAY_OFF=1 (old path), SR_LAYEXP_OFF=1 (worker export off), SR_LAY_NOFALLBACK, SR_LAY_READBACK, SR_LAYDBG,
  SR_LAYCORE_DBG. Checked (CPU harness, 4x): Rush 1 character select (Extra): stray dotted outline pixels gone, 49.6 -> 54.0 fps (compose
  14 -> 12 ms); emerald cut-scene (Extra route): the old path's blocky 1x fragments in the dark scenery gone.
- **3. VSync on the menus again.** m187 turned VSync off on 3D menu / hub / cut-scene screens in the direct window (the menu 3D was read back
  after a VSync swap, which waits for the display). With item 2 the menu 3D stays on the GPU, so VSync stays on everywhere (all three games).
  SR_SCR_NOVSYNC=1: m187 behaviour (replaces SR_SCR_VSYNC).
- **4. Colors 2D scaling (findings, not changed yet).** DS: BG2 / BG3 affine pa = 340, pd = 256 (horizontal squeeze only; logged in z11).
  In our build the 2D planes are composed at 1x already squeezed (one world column in four dropped, as on the DS) and only blown up by
  whole steps (4x run lengths: 4, 8, 12, ... px; 3D is the only real full-resolution layer). 'Unsqueezed' then crops the centre 75 % of
  that frame and stretches it by 1.33 at presentation: the pixel art is resampled twice and sprites / HUD are stretched too. Proper
  implementation (next build, proposed to the user): compose Colors' 2D in world columns (no dropped columns) and sample them at the output
  resolution in the hi-res shader (As on DS: x * 340 / (256 * scale), texels 3-4 px at 4x; Unsqueezed: whole steps, no second stretch),
  sprites placed at the matching x but never stretched, 3D x-scaled in the native renderer instead of the picture.
- **5. Super + bombs on rails / gliders.** Rush Adventure vines (this state, Burning Blaze): a bomb hit while Super costs no rings (only the
  1/s drain). Colors' Zone 1 hang glider: the m195 fix (glider hit handler 0x0218AE00, rings kept while Super) is still installed. Rush 1
  Altitude Limit gliders: Super is off by design while a glider is held (m120). No change.
- **6. Rush Adventure Super after a pit death: not reproduced.** This state, Burning Blaze, Super / Lives / Rings / Time / Boost cheats, pit
  under the vines (test warp SR_SRA_WARP now works without SR_ANTISTUCK): Super ends at the death (lives drop), the respawn has normal
  colours, no invincibility, Super stays off. (A first run showed a ring burst at READY: the anti-stuck helper had moved Blaze into the
  armadillo next to the start - test artefact.) Re-activation by jump + B after the respawn is the normal Super start (rings >= 50 with
  Unlimited Rings). Asked the user for a state if it differs. Debug: SR_RINGLOG=1.
- Also: SR_HIRES_SAVE wrote BGRA frames as RGB (red / blue swapped in the debug pictures only); fixed. SR_SQ=1 forces Colors 'As on DS'
  (tests). wide/TraceOracle.h is now the same file as melonDS/src/TraceOracle.h (the worker includes the wide copy first).

## Addendum 263 (m250): Colors terrain at its full art resolution; "As on DS" is the default view again

- **Request (user):** let Colors' 2D assets render properly and in full (items 5 / 6 of m249 dropped for now).
- **What the game does (measured):** the sprite projector (0x02142724) stores each object's camera-relative position in world units at
  +0x68 with zoom 1.0 (camera block 0x02163EC4 +0 / +4 = 0x1000): game logic, objects, sprites, the BG1 backdrop and the 3D all live in
  screen-sized units. Only the terrain layers BG2 / BG3 are affine with pa = 340 / 256 (pd = 256): the terrain ART has 340 columns per 256
  units, i.e. a third more horizontal detail than the DS can show (one art column in four is never displayed). Compared shapes: in the DS's
  geometry the round enemies and the backdrop domes are right; widened by 1.33 they are fat. So the DS geometry is the correct one and
  the loss is the dropped terrain columns. Until now our compositor did the same: Colors' 2D was composed at 1x already squeezed and only
  enlarged in whole steps (4x run lengths 4 / 8 / 12 px); "Unsqueezed" then cropped and stretched that frame by 1.33 (a second resample,
  sprites / HUD / 3D stretched too).
- **Change:** the GPU painter (gpucomp) draws, after the normal 1x paint, BG2 / BG3 only at one art column per pixel (`art_view`, Wa =
  W * 340 / 256 + 2 columns, same cells / priorities / underwater palettes / water tint; ~1.4 MB) and its under-picture pass reports in
  alpha bit 6 where terrain is the top of the mix without 3D (bit 7 = the 3D flag as before; the C mask builder's threshold 127 unchanged).
  The full-resolution compositor (native3d n3d_hires) gets it through `n3d_set_art` (valid for one call) and samples it wherever the mask
  has the new bit 3 (terrain on top and nothing drawn after the mix: HUD, fades stay 1x): art column = output column * 340 / (256 * S).
  Under translucent / edge 3D the art is the under-colour too. 4x: terrain steps every ~3 output px (3.01 px per art column) instead of 4,
  no column dropped. Sprites, backdrop, 3D unchanged. SR_COL_ARTOFF=1: off.
- **Default view: "As on DS"** (F1 'Colors view (stages)'; Unsqueezed stays selectable; a settings file that stored 'unsqueeze' keeps it).
  In Unsqueezed the terrain now arrives at ~4 output px per art column after the 1.33 stretch (much closer to whole pixels); sprites,
  HUD and 3D are still widened there.
- **Checked:** Tropical Resort 1 at 4x (As on DS), art on / off: same frame layout, finer terrain detail (ferns, grass, pillar edges);
  run-length histogram 3 px dominant (was 4 / 8 / 12). Unsqueezed (SR_UNSQ=1) still runs. Gate Rush 1 7 / 23, Colors 12 / 3.
- **Not checked:** the user's Windows / GPU path (the art texture goes through the shared native3d context); performance on the user's
  machine (one extra small draw + 1.4 MB readback / upload per Colors stage frame at full resolution).

## Addendum 264 (m251): Super keeps rings on the Colors glider again; Rush 1 fly-up flicker (LCD persistence); Colors view default

- **1. Colors glider mine took all rings while Super (user state 5079cc09, Tropical Resort 1 hang glider; FIXED).** Reproduced with a test
  switch that turns Super on after the state load (SR_COL_SUPERAT=frame; rings set to >= 80): f45 rings 88 -> 0. The ring-scatter routine
  0x02147558 (r0 = player, r1 = rings to scatter) was entered from the glider handler (lr 0x0218AE04), but the m195 guard at the call site
  0x0218AE00 never ran: that PC is inside a JIT block (SR_PCLOG=pc,... logs show the routine's entry fires, the call site does not). The
  guard is now on the routine's entry (signature push {r4-r11, lr}; sub sp, sp, #12): while Super r1 = 0 (nothing scattered) and the count is
  put back right after the frame (colGlRestore). Covers every caller (glider mine 0x0218AE00, 0x0215EAC0 / 0x0215EAD0). Checked from the
  state: 88 -> 87 -> ... (1/s drain, pick-ups), no burst. SR_COL_SUPER_GLIDERRINGS=1: off. Debug: SR_RINGLOG=1 now also for Colors.
- **2. Colors water line drawn below the water (user video, Tropical Resort 1 pool): not reproduced yet.** The video shows the backdrop's
  water band and tint switching at the pool surface and a second screen-wide line with the small red markers ~70 DS px lower. The scripted
  route / teleports did not reach that pool; asked the user for an F5 state there. Aquarium Park 2 frames look consistent.
- **3. Rush 1 fly-up before the boss acts flickered (user video, FIXED).** The worker's own DS picture (SR_SAVE_DS) shows the glow and the
  characters only every other frame, with hooks off, ARM9 x2 off and every render skip off too: the game's effect (the DS LCD's slow
  response blends it into one steady, half-transparent picture). 60 Hz output on a modern display shows black / outline frames in between
  (the outlines were the old screen matching on the empty frames). The rush05-recomp blends frame history for the same reason. New
  `_persist` (two-screen pictures only: menus, cut-scenes; never stage views): when the picture's brightness turns direction twice or more
  within 6 frames by > 15 % (a zig-zag), the dim frame of the pair is replaced by the last bright frame, 1x and the full-resolution frame
  together. Fly-up (skip route, frames 1555-1640): 0/4/0/5 and 12/18/12/18 / 28/34/28/34 alternation -> 4 4 5 5 ... and 12 18 18 18 28
  34 34 34 (the last ~5 % steps near the white-out stay). SR_FLICKER_OLD=1: off. SR_FLICKERLOG=1: per-frame log.
- **Colors view default back to Unsqueezed** (m250 had switched it): Tropical Resort's loops measure ~0.73 wide / tall in the DS geometry,
  i.e. the terrain art is drawn 1:1 and squeezed by the DS (the m250 'sprites and backdrop look right squeezed' observation still holds:
  sprites, BG1 and 3D are drawn for the squeezed screen). Neither mode is exact; the exact one would place sprites / 3D at unsqueezed
  positions without widening their shapes (planned). The m250 art-resolution terrain helps both modes.
- Debug: SR_PCLOG=hex,... (log when the ARM9 reaches those PCs).

## Addendum 265 (m252): Colors HUD in the Unsqueezed view

- **User: the HUD's resolution scaling looks messy.** Measured at 4x on Tropical Resort 1. "As on DS": the HUD is pasted into the 1x frame
  and enlarged in whole steps - square pixels, same shapes as the DS picture. "Unsqueezed": the whole frame (HUD included) was cropped to the
  centre W*256/340 columns and stretched 340/256 = 1.33x by nearest scaling, so the HUD came out a third wider than on the DS with pixel
  columns alternating between 5 and 6 px at 4x (2 and 3 px at 2x) - the uneven look.
- **Fix:** in the Unsqueezed view the HUD is not pasted into the frame. It goes into an RGBA overlay at the DS's own margins (rings / gauge /
  lives at the left edge, time at the right edge, bottom pieces at the bottom), faded with the frame (master brightness), cut into one small
  piece per frame quarter (_hud_pieces), enlarged in whole steps (_hud_up) and drawn after the crop / stretch: direct OpenGL window as new
  'ovl' items (native3d.present: RGBA, blended; no DLL change), SDL window blitted over the frame. The world now shows where the stretched
  HUD used to be. Checked (SR_UNSQ_SHOT, f200-f500): rings, time, gauge, lives match the DS picture pixel for pixel in shape; As on DS
  unchanged. SR_COL_HUDSTRETCH=1: old behaviour.
- Still open (design, m251): sprites and 3D are stretched with the frame in the Unsqueezed view (correct positions, widened shapes).
- Water line (m251 item 2): did not come back for the user; dropped.

## Addendum 266 (m253): Colors invisible flowers; Rush 1 zone map 3D stray pixels

- **1. Colors: 2 of 3 flowers invisible but lockable until passed and approached again (user state 91e26a07, Tropical Resort 1 ~x 14600; FIXED).**
  Plain-DS reference from the state (--check): invisible there too, the homing reticle on an empty spot - the object state itself was
  broken. RAM: three flower objects (0x390 blocks, position at +0x90 of the object) at x 14592 / 14712 / 14816; the visible one runs handler
  0x021862F0, the two invisible ones wait in 0x021866C0 for table 0x0218D980[idx] = their group manager, and the table was empty. Manager
  update 0x021860DC deletes the manager when camX >= max + m or camX + 256 <= min - m (m = [+0x17C], 776 here; min / max = flower x range,
  registered by each flower once camX + 380 > its x). With the spawn range (+256) and the visibility test (+320) widened, the flowers outlive a
  manager the game deletes: camera back to <= 13560 after the first flower woke -> manager gone, flowers kept, the other two never wake
  (reproduced: teleports 13800 -> 13600 -> 14100, SR_COL_FLWOLD=1: manager killed at cam 13470, never back, 1 flower drawn). Fix: PC hook on
  the manager update's entry (code words checked) adds max(spawn, visibility widening) to the manager's margin once per manager (map of
  widened values): same route, manager kept, 2 flowers drawn. The state as sent keeps its dead manager (the fix applies to managers the game
  creates); going far enough away and back resets that area. SR_COL_FLWOLD=1: off. SR_FLWLOG=1: log.
  Also found while looking: Colors' per-screen integer-cell builder 0x0205BCxx-0x0205BF90 (Rush Adventure's m141 one) is not in the sprite
  capture; hooks added but opt-in (SR_COL_PSB=1) - never reached in these scenes, untested.
- **2. Rush 1 zone map: Sonic / Blaze 3D with stray pixels (user state 4024ece4, Zone 2 on the map; FIXED for Sonic, Blaze not tested).**
  The m249 layer path (exact per-scanline under-picture + mask) never ran here: its list pick compares the screen with the 1x render on the
  mask's opaque-3D pixels and wants >= 50 % within 12; the map blends the glass dome under the 3D (fitted alpha per pixel 7..31), so the
  right list scored ~43 % every time -> fallback to the old screen matching every frame (its 1x edge blocks: the stray pixels; plus a list
  re-check every frame). The pick now also accepts a pixel when the screen fits under + a * (3D - under) for some a in [0, 1] (within 12):
  0.57, layer path on, the model clean at 4x (frames 40-110). SR_LAYPICK_OLD=1: old test. Debug: SR_LAYSAVE=dir, SR_LAYDBG prints LAYPICK.
  The composite still uses the 3D's own alpha (the dome glass shows through less over Sonic than on the DS).

## Addendum 267 (m254): Rush 1 broken sprites after a Super death (stale shared-graphics records)

- **User:** Super forms still "leak" colours / break sprites in all three games; video (Altitude Limit: Super Sonic on the hover
  platforms, shot down, death, respawn) and a state after the respawn with the fan under the start platform broken (grey bars).
- **Found (state 16f8fd89):** the left fan's engine-A sprites (tiles 307-338) are fine in the allocator but other graphics are written
  into the same blocks: a global effect sprite (struct at 0x02094068) takes its address from record 0x0236A7C0 = A 0x06405100 (block
  324, inside the fan's run) / B 0x06605740 (block 349, not allocated at all). Rush 1 shares sprite graphics through records
  {u32 addr; u16 refs} per engine: acquire 0x02068434 (addr == 0 -> alloc; refs++), release 0x020683E4 (refs--; free + addr = 0 at 0).
  Six records (0x7C0, 0x850, 0x880, 0x890, 0x8A0, 0x910) still held refs (26, 11, 1, 1, 4, 5) and pre-death addresses while the act
  reload had reset the pool's run tables, so new users re-used the stale address (refs++ without an alloc) and the pool handed the same
  blocks to the fan. A normal death (pit, teleport test, with and without Super) releases every record (all records valid after the
  respawn, checked); the leaked refs come from the glider-section death path (not reproduced from a clean start; the user's earlier
  state reaches the parachute route instead).
- **Fix (wideworker, with the VGFX pool code):** acquire / release first check their record: an address inside the game's pool whose block
  is not the start of a run in that engine's table is stale -> record cleared (acquire then allocates fresh blocks; release returns as
  for an empty record). Same for the 3D records {tex; refs; pal; refs} (acquire 0x02068358 / release 0x020682F0), judged by the texture
  palette's run table ([0x020395E4], 2 banks x 512): 3D objects would draw with another object's palette. Code words checked at install.
- **Checked:** user state: 4 records cleared at f30 (the fan clean from then on; grey-bar pixels per frame 552-1044 -> fan shape only),
  4 more at f465 when their users re-acquired. No false clears: Super 900 frames, Super + pit death + respawn, normal death (0 each).
  Gate Rush 1 7 / 23, Colors 12 / 3. SR_R1_RECOLD=1: off; SR_RECLOG=1 / SR_VGFREELOG=1: logs.
- **Not covered here:** Rush Adventure / Colors (different allocators; same check to be built if their states show it); the hover
  platform's red / blue jet in the video was not compared with the DS (that section is not reachable from the states sent).

## Addendum 268 (m255): stale shared-graphics records in Rush Adventure and Colors; stage hi-res saver colours

- **All three games (user, m254 follow-up):** the allocators' call sites were scanned for the record pattern (alloc, str r0,[rN], refs
  at +4): one acquire / release pair per game, the same code as Rush 1's: Rush Adventure acquire 0x02073C0C / release 0x02073C4C,
  Colors 0x0202E6F4 / 0x0202E734 (r0 record, r1 engine). Both now run the m254 check (an address in the pool that is not a run start ->
  record cleared). Installed only when the code words match (log line "REC: <game> shared-graphics record check on").
- **Checked:** no clears in normal play (0 in 6 runs: Rush Adventure Plant Kingdom 1 state forward and with Super, Colors Tropical
  Resort 1, Aquarium Park 1, the laser state); gate Rush 1 7 / 23, Colors 12 / 3. No Rush Adventure / Colors state with broken sprites
  after a death was available to see a clear happen.
- **Debug:** the stage SR_HIRES_SAVE frames (h*.png) were BGRA written as RGB (red / blue swapped); now converted like the menu savers.

## Addendum 269 (m256): Colors Planet Wisp 2 freeze on a wisp (ITCM VBlank handler overwritten)

- **User:** F5 state of a freeze in Colors Zone 4 Act 2 when the rocket wisp was used; test the level independently.
- **The frozen state:** ARM9 idles in the idle thread (0x020DCA04 halt, lr 0x020DAD20); the main thread (0x021386D4, stack in DTCM) waits in
  OS_WaitVBlankIntr (0x020DC6B4 -> OS_WaitIrq 0x020D9A70) for the VBlank check flag. VBlank is pending (IF bit 0) and enabled, but the
  flag is never set: the IRQ table (DTCM +0) sends VBlank to 0x01FF8000 = ITCM start, and ITCM 0x00-0x1F holds 16 colours (orange
  BGR555, bit 15 set) instead of code. The same 32 bytes sit twice in a 3D animation file at 0x02232878 / 0x02232A54, referenced by an
  effect object in the object heap (0x02426720: model 0x02230174, animations ... 0x02232728 'BVA0') - the rocket effect. A 32-byte
  palette copy aimed at address 0 (ITCM is mirrored at 0x00000000) wiped the handler's first instructions. The write itself was not
  caught in a fresh run (rocket capsules at layout type 164 parameter 0x0100, e.g. x 12320; drill = 0x0400); the source is still open.
- **Fix (wideworker, every frame):** a copy of ITCM's first 1 KB is kept; when it changes by at most 64 bytes, below 0x340 (the OS IRQ
  handler), after 300 unchanged frames and with the IRQ table's VBlank entry at 0x01FF8000 (Colors), the bytes are put back and the JIT's
  ITCM blocks invalidated (log ITCMGUARD with PC / LR). Larger or other changes are taken as the game's own (new copy).
- **Checked:** SR_ITCMPOKE=600 (the user's corruption, 32 bytes, JIT invalidated) in Planet Wisp 2: without the guard the game hangs in
  the IRQ path (PC 0xFFFF0108, VBlank pending) like the user's state; with it the bytes are put back the same frame and the run matches the
  unpoked one. Planet Wisp 2 with wisps used every 150 frames, 3 x 3000 frames from x 0 / 5300 / 11900: no freeze, 0 guard actions. Gate
  Rush 1 7 / 23, Colors 12 / 3, Rush Adventure Plant Kingdom 1500 frames: 0 guard actions. The user's state itself stays frozen (the
  handler was already gone when it was saved).

## Addendum 270 (m257): Colors "As on DS" by default

- **User:** make "As on DS" the default view for Colors at launch.
- The view setting (gfx 'unsqueeze', Graphics menu item 8) now defaults to off = "As on DS" in all four places it is read (menu label,
  the two toggles, the stage view). load_settings drops a saved 'unsqueeze' once (settings key colview_rev = 257), so a copy that had
  saved "Unsqueezed" under m251-m256 also starts in "As on DS"; a choice made from then on is saved and kept. SR_UNSQ=1 still forces
  Unsqueezed, SR_SQ=1 "As on DS" (tests). Checked: settings with unsqueeze = true -> off on load; toggled again -> kept; no file -> off.

## Addendum 271 (m258): palette cycling on terrain and backdrops; per-band backdrop scroll speeds

- **User:** tiles with cycling light colours (Dead Line above all) are static in the port; check foreground and background in all three
  games (flashing red lights etc.). Also: parts of a backdrop scroll at different speeds on the DS (per level, Dead Line clearest).
- **Findings (Dead Line, jump 100:18:0):** the DS output animates (top screen every frame, bottom 424 px per 6 frames); the wide picture
  was static in those rows with or without GPU / BG-skip. Both stage layers are drawn from data decoded once with the ROM palette:
  * terrain (BG2/BG3, cell atlas): the game cycles 23-25 entries of the BG2/3 extended palette (161-166, 177-183, 225-237). The m196
    live-palette terrain (shader aidx/upal) was only switched on for Rush Adventure / Colors.
  * backdrop (BG1 picture): the game cycles standard BG palette entries 154-156 = the station band's red lights. The picture was an RGB
    image only (no indices), so no live colours ever reached it, in any game.
  * no tile animation: engine A BG VRAM was identical over 12 idle frames (SR_VRAMDUMP at 400/403/406/412).
  * scroll: per-line BG1 X (worker 'lines') shows bands: Earth rows 0-~180 fixed (X 0), station band ~1/27 of the camera, machinery
    (rows 256+, bottom screen) ~1/13.5. The r1_backdrop rule moved the whole picture with one X (Dead Line: the m216 one-pass pan).
- **Sweep (SR_PALSWEEP, every Rush 1 / Colors level select entry, goright 700 frames; Rush Adventure: the stage jump no longer reaches a
  stage from the save, Plant Kingdom 1 state only):** Rush 1 terrain cycling in Huge Crisis (z4, 55 entries), Altitude Limit (z5, 8), Dead
  Line (z7, 25); backdrop cycling in z4 (37), z5 (3), z7 (3); Water Palace changes the whole palette (underwater tint, unchanged path).
  Colors terrain cycling in z1/z3/z4/z6/z7 (already live since m196); backdrop cycling in Tropical Resort (8), Sweet Mountain (27 / 43),
  Asteroid Coaster (32) - all static before.
- **Fixes (wideplay / gpucomp / viewer):**
  * Rush 1 terrain uses the live extended palette when < UW_FRAC of its entries differ from the ROM (same GPU path as m196).
    SR_R1_NOPALANIM=1 off (SR_NO_PALANIM=1 all palette animation off).
  * decode_bbg returns the per-pixel palette index (Stage.bg_idx / StageAssets.bg_idx); bd_live_pal recolours the backdrop pixels of the
    changed standard-palette entries with the live colours (joined pictures: filler / crossfade rows excluded; pixels that do not match
    their index's ROM colour are left). Memoised per (picture, live entries). SR_NO_BDPALANIM=1 off; debug SR_BDLPLOG.
  * gpucomp: a changed backdrop of the same size is written into the existing texture (no new texture per cycle step).
  * bd_rates: per picture row, the DS BG1 X change against the camera's on the lines that show it (both screens) gives that row's speed;
    rows never shown take the nearest row's; median over 9 rows, >= 96 px of camera travel per row. Used when the rows differ by
    >= 0.03 and are not per-screen parallax (rows both screens showed at different speeds -> off). Dead Line: fixed rows keep the m216 pan,
    moving rows move at their own speed from the level's left edge; other stages: rows move relative to the band engine A's top line shows.
    SR_BD_NORATES=1 off; debug SR_BDRLOG (+ SR_BDRSTEP).
- **Checked:** Dead Line grid-light rows: 0 -> ~1000-1130 px changed every 6 frames (as the DS); backdrop red lights cycle; band /
  machinery speeds 0 / 0.037 / 0.073; Huge Crisis (backdrop cycling, no bands after the noise limit), Colors Sweet Mountain / Asteroid
  Coaster backdrop cycling; gate Rush 1 7 / 23, Colors 12 / 3.

## Addendum 272 (m259): Rush 1 backdrop bands redone from the DS's scroll registers; Rush Adventure palette sweep

- **User:** the m258 parallax for Rush 1 was not accurate and broke the layers in many scenes; keep the palette cycling (all stages),
  reassess the backgrounds. Also: test Rush Adventure level by level for palette cycling.
- **What was wrong with m258:** per-row speeds were learned statistically and applied relative to the band engine A's top line showed;
  when Sonic changed DS screen the reference band changed and every other band jumped by (speed difference x camera X / zoom); per-line
  shimmer (Mirage Road, Zone 8) and transition frames produced false bands; rows of one band drifted apart. m258's bd_rates is removed.
- **The DS (per-line BG1 X / Y logged in every Rush 1 act, SR_BDLINELOG):** most stages scroll the backdrop with one X per screen
  (z1, z2 apart from waves, z4, z6, z8). In-screen bands only in Altitude Limit (z5) and Dead Line (z7): the upper picture fixed
  (X 0, rows = screen lines), a strip at exactly half the scroll, the lower half (rows 256-511, repeating every 256 rows) at the full scroll;
  Zone 3 has a strip (rows ~208-239) at 0.42 of the scroll for part of act 1. Zone 3 / Zone 8 also have +-2-3 px per-line shimmer.
- **New rule (bd_track, Rush 1 only, not Water Palace):** the full scroll F is tracked from the lines showing the lower half (jumps
  absorbed as m169; reset from the DS value at stage start / respawn); every picture row gets a speed ratio = its run's X / F, voted in
  1/64 steps only while the tracked F equals the DS value (24-500 px, no wrap); unvoted rows take the nearest voted row's. Row position =
  ratio x F. Active only after 20 frames with bands inside one screen (runs of >= 16 lines whose X differ by >= 8 px). Dead Line's fixed
  rows keep the m216 one-pass pan. SR_BD_NOROWS=1 off; SR_BDRLOG prints the ratios (BDT2). One-speed stages: pixel-identical to m257.
- **Rush Adventure stage jump fixed for tests:** the save starts at the title; script sratitle2/3.txt presses Start (frames 1300-1600,
  hub at ~1590), jump at 1650 (SR_SRA_JUMP, index 0-27). Sweep (SR_PALSWEEP, all 28 entries; bosses are 3D arenas, no BG cycling):
  cycling in Machine Labyrinth (z2: terrain 209-212), Coral Cave z3 acts 1-3 (terrain 32 entries, backdrop 22), Sky Babylon (z6: terrain 14, backdrop 6);
  none in z1, z4, z5, z7, z9x. Idle camera, changed px per 2 frames with vs without palette animation: Coral Cave 3 8848 vs 364, Coral
  Cave 1 977 vs 523; backdrop recolour fires in z31 / z33 (34848 px) and z61 (52-134 px); z2's 4 entries were not on screen at the test spot.
- **Checked:** Dead Line grid lights still animate (0 -> ~1000-1130 px per 6 frames); Rush 1 z4 one-speed stage identical with and
  without the rule; gate Rush 1 7 / 23, Colors 12 / 3.

## Addendum 273 (m260): band scrolling for Colors Sweet Mountain / Planet Wisp / Starlight Carnival 2; DS-exact band positions

- **User:** add the per-band scrolling to the three Colors stages whose DS backdrop has parts at different speeds; it must stay DS
  accurate with no layer scrolling wrong. (Aquarium Park keeps its custom stacked picture, m248; all other Colors stages one picture.)
- **DS logs (SR_BDLINELOG, every Colors act):** Sweet Mountain / Planet Wisp: picture rows 0-~175 (~199) at ~0.18-0.19 of the full
  scroll, the rest at full; Starlight Carnival 2: rows ~136-255 full, 256-319 ~0.21, 320-375 ~0.46, 376-440 ~0.10, and these layers
  also drift on their own (camera still: +7 / +2 / 0 px). Each layer is its own floor(camera x k), not an exact fraction.
- **Accuracy test added (SR_BDTCHK=1/2):** every frame, every picture row a DS line shows is compared with the DS's own BG1 X (mod the
  picture width) - BDTCHK2 = the drawn position. It showed the m259 rule was off: 7-14 px in Colors, 128 px on Dead Line's half-speed
  strip after a respawn, 20-200 px in Starlight Carnival 2. Causes fixed, in order:
  * jumps were absorbed against the view's x (which moves unlike the DS camera) -> F is now the DS register every frame, unwrapped by
    continuity in units of the picture width (Rush 1's full layer wraps at 256, not 512); after a respawn the wrap count that fits the
    slower bands is chosen;
  * Colors' fastest rows: picked by camera-delta speeds (90th percentile, a bootstrap) and then by the voted ratio 1 rows;
  * ratios: least-squares X = a F + b per row in its voted bin (1/64 bins were too coarse); X 0 votes ignored in Colors (card frames);
  * bands, not rows: rows are grouped by ratio bin (median 15 rows; bins within 3 of a band join it); rows a DS line run shows at one X
    join that run's band when >= 70 % of its measured rows agree (edge rows; a death frame showing all layers at one X is ignored);
    never-measured rows the DS shows join the band whose position matches their X;
  * each band has one position = the DS's X while any line shows it (a new band starts at the DS value), moved by ratio x dF plus its
    learned own drift per frame while off both screens; a band re-shown after drifting is eased in (no snap).
- **Result (goright 1400 frames, BDTCHK2):** Dead Line 1 / 2, Altitude Limit 1 / 2, Zone 3 act 1, Sweet Mountain 1 / 2, Planet Wisp 1 / 2:
  0 px on every frame; Starlight Carnival 2: 0 px except the one death frame where the DS itself shows every layer at one X. Stages not
  listed (Rush 1 one-speed stages, Tropical Resort, the rest of Colors, Aquarium Park) are pixel-identical with the rule off. Stage list:
  SR_COL_BANDS (default z21,z22,z41,z42,z32); SR_BD_NOROWS=1 off. Gate Rush 1 7 / 23, Colors 12 / 3.

## Addendum 274 (m261): Water Palace fan poles, Machine Labyrinth one-picture backdrop, Colors water line, Colors sprite vibration

- **1. Rush 1 Water Palace fan poles cut off (user video + state 0ae75ca9):** the fan and pole are 3D on the DS screen that has 3D; on the
  other screen the game draws the pole's continuation and the next fan up as 2D sprites (engine B only). m180's rule (Huge Crisis crane
  drawn twice) dropped every engine-B-only sprite as a "stand-in of a 3D gimmick" - but the pole above / the upper fan are not in the
  3D list, so the view showed a 3D stub with its ends cut. Now an engine-B-only sprite is dropped only when >= 25 % of its box lies on 3D
  (previous frame's 3D on an 8 px grid, `_d3cov8`); elsewhere it is the only picture of that part and stays. State: pole continuous top
  to bottom, frames while swimming past checked. SR_R1_BONLYALL=1: old rule.
- **2. Rush Adventure Machine Labyrinth backdrop flipping (user):** its file is one scene (sky 0-205, arcade 205-330, machinery 330-512).
  The m196 band rule (for Coral Cave's two stacked pictures) split it at the hard row edges and showed the band engine A's screen shows:
  it swapped like the old two-screen view. Zones in SR_SRA_BD_ONEIMAGE (default z2) skip the band rule: the whole picture scrolls with
  the level height. Acts 1 / 2 checked (continuous arcade -> machinery while climbing / falling); Coral Cave keeps its rule.
- **3. Colors water line again (user video + state c14588c0, Aquarium Park; the m24x 'second screen-wide line ~70 px under the pool
  surface' case, now reproduced):** the DS screen capture's full-width strip (Addendum 121) was pasted at its DS row + the screen camera,
  ~105 px under the surface (and its erase step removed parts of the real line); the sprite list already holds the line as a world-placed
  row. The list's row (16x8 / 32x8 tiles every 24 px, overlapping) was only built for the DS screen's width (left part missing as the
  camera moves, sometimes in two pieces from consecutive frames up to ~10 px apart). Now (Colors, one emulator) that row is found
  (pieces chained by a one-step gap, <= 16 px apart, snapped onto the leftmost = newest piece), extended to both view edges with the
  game's tiles, and the DS-screen strip copy is neither drawn nor erased that frame. User state: 667 / 667 frames recognised, no second
  line, line on the surface while diving / surfacing. SR_COL_HUDSTRIP=1: old; debug SR_COLWLLOG, SR_ENTSTRIPLOG, SR_ENTROWS=y0:y1.
- **4. Colors level sprites vibrating against the level (user):** new measure (scratchpad cjit3.py on SR_ENTLOG): a static object moves
  exactly with the squeezed terrain (canvas column c = world vx + floor(c*340/256)) iff x + vx*256/340 stays inside a 1 px window.
  Tropical Resort 1: 33 % of static-object frames outside it, growing with camera speed. Two causes:
  * worker m212 send step: stored x = sprite SCREEN x (squeezed) + view in WORLD px, then minus the send view: a view change of d moved
    sprites by d screen px where the level moves d*256/340 (25 % off). Colors now adds (build view - target view) * 256/340, rounded
    (SR_COL_VK_OLD=1: old; SR_COL_VKR=0/1/2 round / floor / ceil).
  * the frame was drawn with the planned view while the sprite list shown was built with the previous one: every sprite needed a
    re-rounded shift. Colors (one emulator) now converts sprites to the view engine A's list was built with (worker) and draws the frame
    with that view (wideplay compose_view: the list's lview, if within 24 px of the planned view); sprites keep the game's own screen x.
    SR_COL_LV_OLD=1: old.
  Result (frames outside the window, old -> new): Tropical Resort 33 -> 15 %, Sweet Mountain 32 -> 11 %, Planet Wisp 7.2 -> 1.8 %,
  Asteroid Coaster 37 -> 19 %; what is left no longer depends on camera speed (10-27 % at every speed: object animation / bobbing,
  which the DS shows too). Gate jitter Colors x 12 / y 3 -> 7 / 0; band scrolling still 0 px (BDTCHK2); Rush 1 7 / 23 unchanged.
- Not checked against a user state: Huge Crisis crane (m180) - the drop still applies where the crane's 3D is.

## Addendum 275 (m262): Super transformation sound (Rush 1 SE_Item)

- **User:** Rush 1's SE_Item (recording supplied) - check whether it exists in the three ROMs and, where it does, play it when a character
  turns Super in a level.
- **ROMs (scratchpad sdat.py / sdat2.py: SDAT symbol / INFO / FAT, SSAR sequences, SBNK instruments):**
  * Rush 1: Game_SE (every stage's SDAT) entry 223 SE_Item, bank 1: a PSG sequence (programs 84 / 68, square-wave instruments, no
    samples): 81 54 48 64 03 5b 5a 03 65 5a 03 81 44 c9 3c cf 03 ca 5a cb 5a cc 02 6c 6e 0f ff.
  * Rush Adventure: the identical sequence and identical PSG instruments as Game_SE entry 53 SE_Item_on, in every stage's SDAT.
  * Colors: not present (688 sequences scanned: no exact copy, none starting with the same notes; its SDATs carry no names).
- **Played:** wideplay mixes `wide/sfx/super_item.wav` (the user's recording, trimmed to 1.75 s, resampled to the mixer rate once) into the
  game audio on the first Super frame (hdr[26], both games) in a stage after >= 10 frames without it (a state loaded already Super stays
  quiet; boss arenas excluded). Rush 1 / Rush Adventure only. Checked: trigger on the activation frame (Rush 1 Leaf Storm f413, Plant
  Kingdom state f53); mix = game + effect sample for sample, clipped, game alone after it. Switches: SR_SUPER_SFX=0 off,
  SR_SUPER_SFX_VOL (1.0), SR_SUPER_SFX_GAMES (ASC,A3Y; add BXS to use it in Colors anyway), SR_SUPER_SFXLOG.

## Addendum 276 (m263): Leaf Storm vine doubled again (m261 regression)

- **User (state 236811dd):** when Sonic / Blaze grab a Leaf Storm vine the duplicate vine is back (fine before m261). The m261 change kept
  every engine-B-only sprite (3D stand-in, builder 0x30d0) not lying on 3D. The vine's stand-in rope is a stale entry the game leaves in
  engine B's list, placed on the rows of engine A's (3D) DS screen and pointing where the player was earlier - the DS never shows it
  (that screen shows the 3D vine). It barely overlaps the 3D rope, so it was kept: a second rope.
- **Rule now:** an engine-B-only stand-in is dropped when >= 25 % of its box is on 3D (m261) or its centre is on the rows of engine A's DS
  screen (camera h[3]); it is kept on engine B's screen rows and the gap between the screens (Water Palace pole continuation / upper fan).
  Checked: vine state - one vine as on the DS (the hanging vine after letting go is the DS's own); fan state - pole whole. Gate Rush 1
  7 / 23, Colors 7 / 0. SR_R1_BONLY261=1: m261 rule; SR_R1_BONLYALL=1: m180 rule; SR_R1_BONLYDBG: per-entry log.


## Addendum 277 (m264): Rush 1 Zone 5 steam off its pipe (both acts)

- **User (state a6f2d608):** the steam in Rush 1 zone 5 is desynced from the pipe that shoots it, both acts. In the wide view the blast
  column was drawn (camera A row - view) rows above its ceiling nozzle (105 px in the state, varying as the camera moved), i.e. going up
  into the ceiling instead of down.
- **Cause:** the nozzle object (record obj+0x94) goes through the sprite-record placer 0x0206B768, whose camera loads are set to the view
  (0x0206B898 / 0x0206B914). The blast is a second pair of records (obj+0x20C, engines A/B, stride 0x48) written by the overlay function
  0x0231A824 itself (write watch on the record: pc 0x0231A8A8), from the real cameras [0x0236AAD8 + 4 + k*0x64] - so its engine-B y was
  A + 272 (the real screen offset) instead of A - 192, and on the wide view it sat camA rows too high. Act 1 runs the same overlay code
  (checked in a Zone 5 act 1 RAM dump); it is the only world->screen write of this form in the Zone 5 overlay.
- **Fix (worker):** PC callbacks set r0 at 0x0231A87C to the view x and r1 at 0x0231A890 to the view y of engine A (r7 = 0) / B (r7 = 1),
  only while the view is on and the two instructions are the expected ones (0xE0490440 / 0xE0481441); registered once that code is loaded.
- **Checked:** state - blast record A y 120 / B -72 (A - 192), steam piece y - nozzle y = 64 on every frame (was -40 .. +2 with the camera),
  frames show the column blasting down from the ceiling nozzles. Gate Rush 1 9 / 20 (deterministic; with SR_R1_STEAM_OLD 7 / 23 - the hook
  is registered in Zone 1 too, never called there, recompiled JIT blocks shift timing), Colors 7 / 0. SR_R1_STEAM_OLD=1: old.

## Addendum 278 (m265): freezes from heap damage - universal heap header guard and ITCM guard

- **User (state af9df367, Rush 1 Altitude Limit boss, Blaze):** total freeze for no reason; Blaze boss fights still mostly freeze after
  the fade-to-black cut-scene. Check for the same problem as before, and make the fix universal.
- **Reproduced:** about 75 frames after the load (f105) the game dies. With JIT: ITCM 0x1C (the IRQ dispatcher's `ands r1, r1, r2`) holds
  0x0224D5F0, a heap block address, so the dispatcher runs the VBlank handler for ever (IRQ storm, picture frozen). Interpreter: data
  abort in the expanded-heap free / merge (0x02020A60 walking the free list, lr 0x02020AD0).
- **Cause, already in the saved state:** in the Rush 1 object heap (EXPH 0x020AFF00) the free block 0x020EA0A0 (size 0, right after a used
  0x220 block) has a header of 16-bit colours (7FFF 0000 0087 301F 2100 0E40 0013 0000). The used block before it is a G3D material record
  buffer (records of 0x38 bytes at 0x020E9EA0, written by 0x02024740.. from render object 0x020913C4 + 0x38). It holds 9 records (Blaze's
  stage model, 9 materials), and a 10th record (material 9) was written into the next block's header. The broken links then send a free /
  merge through garbage: a pointer written to address 0x1C (ITCM is mirrored at 0) or a data abort. The same kind of damage as before
  (Addenda 219 / 243 / 259 / 269: writes into the heap or ITCM after something went wrong), so the guards are now general.
- **Where the 10th record can come from (Super model, more materials than the stage model):** (1) the extra render objects (after-images)
  were switched to the Super model by the 20-frame scan and their record buffer was moved only on the next frame - one frame drawing 10
  materials into a 9-material buffer; (2) the record buffer was moved only when the Super model had more materials than the main stage
  model, which says nothing about the size of another render object's buffer. Both closed: the buffer is always moved to ours (36 records)
  whenever a render object holds a Super model, in the same frame. The overflow itself was not caught in a fresh run (Altitude Limit 1 / 2
  with Super for 7,000 frames, this boss with Super and boost: no record >= 9 into a heap buffer), so the guards below are the safety net.
- **Heap guard (worker, all three games):** NitroSDK expanded heaps are found by their 'EXPH' header (scan every 120 frames and right after a
  state load; found: Rush 1 0x0208FF00 / 0x020AFF00, Colors 0x021BAF40 / 0x02410000, Rush Adventure 0x0218D860 / 0x02400000). Each frame
  the free ('FR') and used ('UD') lists are walked (signature, prev link, size inside the heap; the Rush 1 extra pool block counts as
  inside). If a block is broken while the block before it links to it and the backward walk from the list tail reaches a block whose prev
  is it, and the damage is identical on two checks in a row (never a list the game is in the middle of updating), the header is rebuilt:
  signature, size up to the next block in memory (minus its alignment padding), prev / next, and the neighbours' links. If the backward
  walk shows the forward link itself is garbage, it is relinked. Log HEAPGUARD. SR_HEAPGUARD_OFF=1: off; SR_HEAPGUARDLOG=1: heaps found.
- **ITCM guard (m256) universal:** used when the BIOS IRQ vector (DTCM + 0x3FFC) or IRQ table entry 0 points into ITCM (all three games),
  after 60 stable frames (was 300, Colors layout only; the Rush 1 write came 74 frames after a load), copy re-taken after a state load.
  SR_ITCMGUARD_M256=1: the m256 condition.
- **Checked:** the user's state - the free block header rebuilt on the first frame after the load (size 0, prev 0x020E9E60, next
  0x020EA200), no ITCM write, no abort, the boss fight goes on (1,500 frames JIT, 1,000 interpreter; m264: frozen at f105 in both). Without
  the heap guard the ITCM guard alone also keeps the picture running (three put-backs) but the heap stays broken. quick_f3963f (Zone 1 boss
  as Blaze Super): score card, no stall. Altitude Limit 2 as Burning Blaze 3,000 frames: no repair. Gate Rush 1 9 / 20 (as m264), Colors
  7 / 0; Rush Adventure Level Select jumps (two stages, 4,500 frames): heaps found, no repairs. SR_SUPER_REC264=1: the old record rule.
- **Not checked:** a fresh Rush 1 boss finished as Blaze Super through the fade (the harness still cannot defeat a Rush 1 boss); Windows.

## Addendum 279 (m266): Rush 1 boss finishes tested without F5 states (boss-kill test aid)

- **User:** find a way to test that boss finishes reach the score card (with and without cut-scenes) without an F5 state per boss.
- **How the harness now beats a boss:** the shared boss status block 0x02369AC0 (+8 HP, +0xA max HP, set by each boss overlay at the
  start; the overlays' damage routines decrement +8 and run the defeat on 0, e.g. Zone 1 0x022C6BC0) gets HP 1; the player's colliders
  (records with the owner at +0x18, routine +0x1C, box +0xC / +0x10 as s16 pairs; the player's is the one whose routine is the damage
  routine 0x023492F0) get a box of the whole arena, so the next contact while attacking is the killing hit. SR_R1_BOSSKILL=frame (worker,
  test only, off by default). Super on (invulnerable) or rings cheat (no death from the bigger body box).
- **Matrix (tools/harness/bossmx.sh, 6,500 frames each, Level Select jump to every zone boss, Sonic / Blaze, Super on / off, A every
  40 frames to advance the cut-scenes; bmxsum.py + contact sheets):**
  * Zone 1, 2, 4, 5 - all four variants: kill, escape cut-scene, fade, VS BOSS CLEAR score card / map, next scene. No freeze.
  * Altitude Limit (Zone 6) with Super, both characters: kill, score card, next stage. Without Super the player cannot reach the airborne
    boss (falls, restarts): not finished by the tool.
  * Mirage Road (Zone 3) boss: never takes the hit (all four variants); Zone 7 (index 20, the rival fight and its dialogue): not finished.
  * All 28 runs: no crash, no stall outside the cut-scene / dialogue waits, 0 heap-guard and 0 ITCM-guard repairs.
- **Skip variant (tools/harness/bossskip.txt: Start + A every 40 frames from f1600), Zones 1, 2, 4, 5, 6 x Sonic / Blaze with Super:**
  all 10 reach the score card / map (where Start skips the cut-scene, the fade goes straight to VS BOSS CLEAR); no crash, no repairs.
  (The Start presses also open the pause / quit prompts at times; two runs went on to the title and a new stage.)
- **Not covered:** Mirage Road, Zone 7 / Extra Zone final fights, Rush Adventure and Colors bosses (other HP blocks; Colors has the m230
  gauge poke), the "Skip cut-scene" path (Start), story mode entry (Level Select jumps only).
- **Re-run with every cheat on (m266, user request; tools/harness/bossall.sh: super, emeralds, rings, boost, lives, time, bosswide,
  Super activated, play and skip scripts, 28 runs):** Zones 1, 2, 4, 5, 6 - all 20 runs (both characters, both scripts) reach the VS BOSS
  CLEAR card / map and the next scene; Mirage Road (4) and the Zone 7 rival fight (4) again not finished by the tool. No crash, no
  freeze, 0 heap-guard and 0 ITCM-guard repairs, the Super model in every run.

## Addendum 280 (m267): Rush 1 sprites broken in the act after the story cut-scenes (Level Select start)

- **User (state f4258052):** after picking a level with the Level Select cheat, beating the zone, watching the cut-scenes and starting the
  next act (Water Palace 1), all the sprite layers are misplaced.
- **Found:** the sprite list itself was right (rings, springs, capsules at their view places; the same list drawn offline shows them). The
  compose trace (SR_OBJTRACE) showed the layer intact until the post-jobs step, where the m201 act-clear tally rule took it: while the
  worker reports the tally (hdr[30] bit 6) every sprite not on a full-width row is drawn 2x about the screen centre. The worker's test
  (0x0207D1D8 == 2 and 0x0207D1AF == 1, from the m201 state: 1 / 0 in play and menus, 2 / 1 on the tally) is 2 / 1 for the whole act
  on this path (Level Select start, story cut-scenes), so the act was drawn as a tally: rings / objects scaled and moved to the lower part.
- **Fix (worker):** the bit is set only when those bytes turned 2 / 1 during the stage - they must have been seen otherwise after the stage
  (DispCnt mode 5) began or after a state load. A stage entered with them already set is play, not the tally. SR_R1_TALLY201=1: old.
- **Checked:** the state - rings, spring, capsule and Go! at their places, normal size (f598: three rings at y 190 under the arch). Gate
  Rush 1 9 / 20, Colors 7 / 0 (as m265 / m266).
- **Not checked:** a real act-clear tally (no state with one; the harness could not finish an act). If an act on this path ends while the
  bytes never left 2 / 1, its tally shows at 1x (the pre-m201 look) instead of 2x.

## Addendum 281 (m268): the m267 tally fix verified with real act clears (and completed)

- **User:** do your own tests to verify m267.
- **How:** new test aid SR_R1_TP=frame:x:y (worker; the four player position copies as SR_ANTISTUCK) puts the player just before an act's end
  (positions from the stage's object layout: Leaf Storm 1 20300,1600; Water Palace 1 20900,1950); the act clears and the tally runs.
- **Found with m267:** on the user's path (state f4258052, Water Palace 1) the bytes are 2 / 1 for the whole act, so the tally never turned
  them on and showed at 1x. Level Select acts (bytes 1 / 0 in play) went 2 / 1 at the act end: 2x as before.
- **Completed:** the game's current task word 0x0207D19C is the results task 0x022A87A0 for the whole tally (from the clear to the fade:
  Leaf Storm 1 as Sonic and as Blaze, Water Palace 1 from Level Select and on the story path) and 0x02250600 in play. The tally bit is now
  bytes 2 / 1 and (turned on during the stage or that task).
- **Checked (frames + TALLYST log):** story path - Water Palace 1 play: rings / spring / capsule normal (bit off); its act clear: tally 2x
  (bit on f1093 .. f1955); then Water Palace 2 starts with normal sprites (bit off). Level Select Leaf Storm 1 as Blaze: tally 2x. Gate
  Rush 1 9 / 20, Colors 7 / 0.

## Addendum 282 (m269): Rush 1 sprites 2x after Blaze's boss cut-scenes (the tally flag, for good) / Colors zone 2 freeze state

- **User (state 537f6110):** after the long cut-scene when a boss is beaten in Blaze's story, the next level (Huge Crisis 1) has the 2D sprite
  layer broken again; make sure it cannot repeat in any level.
- **Cause:** m267 counted the tally when the bytes 0x0207D1D8 / 0x0207D1AF turned 2 / 1 "during the stage" (DispCnt mode 5). The story
  cut-scenes and the zone map run in mode 5 too and flip those bytes (boss-kill run, Zone 4 Blaze: the bit followed them for thousands of
  frames of dialogue), so the act began with 'seen otherwise' already true and the bytes set: the act was drawn as the 2x tally. Loading the
  user's state reset that history, which is why it then looked fine; with the history simulated (SR_TALLY_SIMCUT) the m268 rule draws the
  springs / rings 2x exactly as reported, the new rule draws them normally.
- **Fix (worker):** the tally bit = bytes 2 / 1 and the game's task word 0x0207D19C = the results task 0x022A87A0 (m268: present for the
  whole tally, never in play). No history any more. SR_R1_TALLY267=1: the m267 / m268 rule.
- **Checked:** tools/harness/actsweep.sh - all 14 acts x Sonic / Blaze from Level Select, 1,400 frames of play each: the bit never on.
  Tallies (teleport to the goal): Water Palace 1 on the story path, Water Palace 1 Level Select, Leaf Storm 1 as Blaze - bit on, 2x tally.
  User state with simulated cut-scene history: normal sprites. Gate Rush 1 9 / 20, Colors 7 / 0.
- **Colors zone 2 freeze (user state b61b297e):** the state was saved after the crash - the ARM9 is already in the undefined-instruction
  handler at load (BIOS 0xFFFF0108; SPSR Thumb, system mode): a return popped an odd address and ran ARM code at 0x0202E0A8 in Thumb. The
  call there (0x0202DF94, writing a 60-entry sine table through a buffer pointer kept in the caller's stack slot) returned through an
  overwritten return address. ITCM is intact (same as a healthy Sweet Mountain 2 run), both heaps are intact with room (0x21BAF40:
  0x15E08 largest free; 0x02410000: 0xE9CD8). The cause cannot be seen after the fact: a state from before the freeze is needed.
- **Colors Sweet Mountain 2 with Super (user request after m269):** six playthroughs from the Level Select start, Super on from f1012
  to the end (never off; cheats rings, lives, super, boost; random right / jump / boost / back inputs + antistuck): 3 x 12,000 and 3 x
  15,000 frames, ~78,000 frames in all. No crash, no stall, 0 heap-guard and 0 ITCM-guard repairs.
- **Common cause, checked against the earlier Colors freezes:** (1) m107 wrong zone overlay - the crash state's overlays are 0, 1 and 3,
  identical (decompressed ROM) to a healthy Sweet Mountain 2 run; (2) m230 cheat / Super writes into a freed player - guarded since m230,
  heaps intact; (3) m256 ITCM IRQ code overwritten - ITCM identical to a healthy run. New: in b61b297e the ARM9 took an undefined
  instruction in Thumb state at 0x0202E0AA (ARM code), i.e. a jump / return to an odd address. 0x0202E00C is a stage-effect setup
  (table 0x020FF4F0 by stage u16 0x02120750; this entry belongs to stages 0x3A-0x3C, not Sweet Mountain 2 = 4), so the address is most
  likely a garbage return value near that code, not a call of it. The user / system stack is in DTCM (0x027E3xxx). A state from
  before the crash is still needed to see what overwrote the return.

## Addendum 283 (m270): Colors random freezes - cheat / Super writes into a dead player, closed in stages

- **User:** the freeze is random; known: Act 2 (Sweet Mountain), the red (rocket) wisp in use, all cheats on. Find the cause.
- **Playthroughs (this build's predecessor, all cheats incl. emeralds / time / boss-wide, random run / jump / boost / back / A / B / X / Y
  inputs plus stylus taps on the wisp panel, antistuck):** 6 x 20,000 frames of Sweet Mountain 2 (+ the 6 Super runs of Addendum 282):
  no crash. The harness never picked up a wisp capsule (the capsule objects were located in RAM - e.g. heap objects at x 7904 - but the
  teleported player never broke one), so the wisp itself is still untested.
- **Common factor with the earlier freezes:** m230 (Colors boss white freeze) was the cheats writing every frame into the player object
  after it was freed (Unlimited Boost +0x654 = 4800 corrupting the heap). Its fix, a live-player gate, was only applied in boss arenas.
  In stages pOK was just 'pointer in RAM + stage tag + display mode 5'. Measured with a death (teleport into a pit): [0x02120850] keeps
  the dead player's address for 3 frames per death / respawn while its block is already free ('FR', merged to 0xA10) - the old code
  wrote rings 88 (+0x6F6), boost 4800 (+0x654), hurt timer 5 (+0x6FA) and the Super attack mods (+0x584 / +0x59A / +0x5C4 / +0x5D8 /
  +0x5DC, written at every collision pair check 0x02140B54) into freed memory. Whatever the game allocates there in that window (effect
  objects - a wisp's effects included) gets those values: the random-crash mechanism of m230, now possible in every stage with the
  cheats on. In the death test the freed region was not reused within the window, so no damage showed; the wisp path could not be run.
- **Fix (worker, Colors):** in stages the player must be a used heap block ('UD' at P-0x10, 0x700..0x4000 bytes) with the player
  routine 0x0201BE24 at +0xFC (constant in every state seen) before any cheat / Super write (log COLSTALE). The Super attack mods are
  checked at the pair check itself (callback before the mods): if [0x02120850] is no longer that live player they go off in that frame
  (log COLATKGUARD). The Super ring restore writes only into the live player. Rush Adventure already requires the player task's 'UD'
  block of size 0x804; Rush 1's player is a static object.
- **Checked:** 6 deaths in Sweet Mountain 2 with all cheats + Super: 18 stale frames skipped (3 per death), cheats / Super back on the
  new player at once; rings 88 and Super normal in play. Gate Rush 1 9 / 20, Colors 7 / 0. SR_COL_STAGEGATE_OFF=1 /
  SR_COL_ATKGUARD_OFF=1: old behaviour.
- **Not proven:** that this is the user's freeze (not reproduced). A state from before a freeze is still the way to confirm.

## Addendum 284 (m271): Colors far-background junk (virtual palette slots through an unmasked palette animation) / SRA Super surviving deaths

- **User report (state 12696d3d, Sweet Mountain act 2):** junk tiles in the background, no crash. Reproduced from the state: the junk
  is in the DS output itself (both screens), in BG1, the far backdrop (text 4bpp, 512x512, prio 3). Tiles and map are identical to a
  clean load of the act; the difference is the BG palette: bank 15 of both engines (259 map entries use it) holds a sprite-style
  palette instead of the backdrop's colours.
- **Source:** the game's transfer queue (enqueue 0x02053B80: r0 source, r1 colours, r2 queue, r3 destination; 0x02053BC8 calls it)
  copied the frames of /bpa/ene_spana.bpa (resource at 0x022B30D4, 6 frames of 16 colours) every frame to 0x050025E0 and
  0x050029E0 - palette mirrors of 0x050005E0 / 0x050001E0, BG bank 15 of B and A. The caller is the Spana enemy's palette animation
  (object code 0x0216A8D0): dest = 0x05000200 / 0x05000600 + [sprite + 0x90] * 32, not masked. The Spana objects carried slot
  0x11F; other objects 0x10F / 0x13F.
- **Those numbers are ours:** m190 / m191's virtual sprite palette slots (VP_B 0x10F + 16 k, low 4 bits 15) - handed out when all real
  slots are taken (the wide view keeps more objects alive: 16 real slots in use in the user's state, 10 in a clean load at the same
  place). The design relied on the game masking the slot (OAM attribute 2 keeps 4 bits); the Spana animation does not, and its
  copies landed on the backdrop's bank. Reproduced from a clean jump with SR_VPTEST=6 (virtual slots early): BG bank 15 of both
  engines overwritten by frame 3900 (screenshot: same junk).
- **Fix (worker, Colors):** the enqueue is hooked (signature checked). A destination inside a virtual slot (either engine's OBJ base)
  puts the colours into that virtual palette (orig and adj, what the renderer draws the sprite with - so the enemy's animation shows)
  and the queued copy is turned into source -> source (the entry is already linked when the fields are written, so it cannot be
  dropped). Virtual numbers are now VP_B + 16 s with s = 4 (k / 2) + (k & 1): engine B's base is engine A's + 32 slots, and with
  every s allowed B's slot k decoded as A's slot k + 2 (both in use in the user's state); with bit 1 of s never set each address
  decodes to one slot. (States saved with m270 may hold old numbers 0x12F / 0x13F-style for k 2 / 3: those objects fall back to
  slot 15 until they respawn.)
- **Checked:** clean jump to Sweet Mountain 2 with SR_VPTEST=6 and all cheats: hook off -> BG bank 15 of A and B overwritten, junk
  on screen; hook on -> both banks equal to the clean palette, backdrop clean, VPQUEUE log shows the copies taken into virtual
  slots 0 and 1. The user's state keeps its already-damaged bank 15 (the backdrop palette is loaded once per act) - a fresh act load
  is clean. Rush Adventure Plant Kingdom 1 / 2 with SR_VPTEST=6: BG palettes identical to the run without virtual slots.
- **Rush Adventure Super through a death (found in the Plant Kingdom Super runs):** Super Sonic stayed on after a death and respawn.
  The lives counter was read as a 32-bit word at 0x021338E0, but only the low byte is lives; byte +1 gets set in play (99 -> 355), so
  'lives < lives at activation' never held again. Now the byte (SR_SRA_LIVES32=1: old). The SRA lives cheat also lost a life per
  death (its hold reset while the player was respawning); it now holds through the respawn, and Colors' hold the same way
  (SR_LIVES_OLDHOLD=1: old). Checked: Super off at the death (f5652, lives 98 < 99) and lives back to 99 the next frame.
- **Plant Kingdom Super leak hunt (user request):** 4 x 10,000 frames (acts 1 / 2, Super Sonic / Burning Blaze, all cheats, random
  run / jump / boost, Super re-activation): no texture-palette leak (SR_SUPERLEAK scan of texture palette VRAM every 30 frames: 0
  hits), no wrong colours on enemies, HUD or terrain against a run without Super (pink tank enemies, purple flame trail, black defeat
  smoke are the game's own). No freeze.
- Debug switches added: SR_BGBDUMP, SR_WWATCH / SR_WWATCH_AT, SR_PCLOGAT / SR_PCLOGREG / SR_PCLOGR0, SR_SUPERLEAK, SR_VPQLOG.
- Gate: Rush 1 9 / 20, Colors 7 / 0.

## Addendum 285 (m272): Rush Adventure cheats stopping after a respawn - tested, not reproduced; watchdog log added

- **User report:** sometimes after a respawn in Rush Adventure with the cheats on, they stop working for the rest of the act (rings
  000, Super will not start, the timer runs).
- **Tested (all cheats, random run / jump / boost / Super, SR_SRACHK status every 30 frames):** 6 acts x 11,000 frames on m271
  (Plant Kingdom 1, and stages 2 / 4 / 6 / 8 / 10 of the stage list, Sonic and Blaze): 30 deaths and respawns, the cheat flags
  constant, the player found again within one sample after every respawn, rings 88, timer held, Super re-activated by the script.
  The same three busiest acts with the m270 lives handling (SR_SRA_LIVES32=1): lives dropped 99 -> 90 (the old hold bug fixed in
  m271), but the cheats still came back after every respawn. The player search handles the player block in the extended heap
  (0x024xxxxx) and a second player-routine task with no work block (seen after deaths). Not reproduced.
- **What all three cheats share:** only the cheat flags themselves - the timer hold reads no player state at all - so either the flags
  stopped arriving or the user's case is a respawn the scripted deaths did not cover (drowning, crush, boss, checkpoint, game over).
- **Watchdog (worker, always on, at most 40 lines):** wide/logs/worker_+0.log gets a CHEATWD line when the cheat flags change, and
  when, in a stage where the player was already found, the player is not found / not valid for 2 s or the rings are not 88 for 2 s -
  with P, tag, scene, x, rings, timer, lives, Super and every player-routine task with its work block. The next report's log (or an F5
  state right after it happens) shows which part failed.
- Debug switch: SR_SRACHK=N (status line every N frames). Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 286 (m273): Rush 1 Dead Line 1 Super Sonic leak hunt - blue flying robot drawn gold (fixed); spike balls / green double (found)

- **User request:** play Dead Line act 1 as Super Sonic and look for objects turning yellow that should not (pushable boxes, cannons).
- **Run:** level-select jump to Dead Line 1, all cheats, Super from frame 812, random run / jump / boost with Super re-activation, frames
  every 20, plus a run with the same inputs and no Super as the baseline. The random inputs died at the same pit 3 times (frames up
  to ~3800 of the act), so the pushable boxes were not reached. The capsule cannons Sonic is shot out of kept their white / red / blue
  in every Super frame.
- **Leak 1 - flying robot (fixed, compositor):** blue / white in the baseline, solid gold with Super. Not in the DS picture: with
  SR_AURA_NOOBJ=1 it stayed blue. m193's _aura_objects turns every sprite object drawn with the boost aura's palette near the player
  gold; Rush 1's capture has no object IDs (each OAM entry its own object) and the robot draws with the same OBJ palette slot as the
  aura (6). Rush 1 now: palette-matched entries only when semi-transparent (the aura pieces are), opaque pieces only through the
  pixel test (shapes hugging the body). SR_AURA_R1ANY=1: old. Checked: the robot blue at 2960 / 3000; the rest of 2400-3200
  pixel-identical to the old build (aura still gold).
- **Leak 2 - blue spike balls (found, not fixed):** green / yellow with Super, blue in the baseline. Not the 2D Super step
  (SR_SUPER_NO2D=1: still green / yellow), not 3D (the worker's polygon list holds only the player), not a virtual palette (Rush 1 has
  none). With SR_NOSUPERMODEL=1 both turn yellow. To trace next: the side workers' OBJ palettes / the P2 capture entries for the balls.
- **Leak 3 - green double of Sonic (found, not fixed, worker / DS picture):** in the baseline a second blue Sonic appears beside him at
  times (polygon ID 33, a partial copy of the model: textures 0x2800 / 0x6800, palettes 0x40 / 0x80). With the Super model swap those
  slots hold the Super textures and palettes, but this copy keeps the original model's texture coordinates: it samples the wrong
  places of the Super atlas (the green eyes among them) and shows as a green / cyan Sonic in the DS picture itself.
- Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 287 (m274): no old Super colour masks where the Super model is in use (all three games)

- **User:** with the Super / Burning Blaze models, the old masking is no longer needed in levels; remove it there, in all three games.
- **What already happened with the model drawn (hdr[31] bit 0):** no body recolour, no whole-layer fallback, no per-polygon Super
  table, no Rush 1 arena table, Burning Blaze's sprites untouched. Still on: Super Sonic's 2D aura / burst / dust (separate blue
  sprites the model does not cover) and the boost-trail polygons - kept (m273 narrowed the Rush 1 aura match).
- **What still masked:** every Super frame without the model in place got the whole old path back - the ~40 frames between the
  activation and the swap (Dead Line: Super on 812, model 852; Plant Kingdom: 4409 -> ~4430), strips for saves, a failed swap. That
  path (blob labelling, whole-layer recolour when the body is not found, per-polygon IDs >= 32) is where gold reached other objects.
- **Change (compositor + worker):** worker hdr[31] bit 1 = a Super model file is loaded for this character (sra / sr / col blobs,
  Sonic / Blaze; off with SR_NOSUPERMODEL). The compositor latches "model drawn" per stage name + character. A Super frame without
  the model in place is composed with the Super flag cleared (copies of the records; the main loop's Super sound still sees it)
  when that stage + character has had the model, or within 120 frames of the start of the gap while a model file is loaded. The
  frame shows the game's own colours (stock player for those frames). Where the model is never drawn (no model file, scenes /
  forms it does not reach - e.g. Colors' Red Burst form: the stock model is not there), the masks come back after 120 frames.
  SR_SUPER_MASKFALLBACK=1: old; SR_SMGATELOG=1: log.
- **Checked:** Dead Line 1 (Rush 1): gap 812-851 skipped, no other gap after the first sighting; with SR_NOSUPERMODEL the masks
  stay (bit 1 off). Plant Kingdom 1 (Rush Adventure): Super Sonic's gap skipped (stock blue spin ball at 4410, model gold from
  4430); Burning Blaze's model lands on her first Super frame. Colors: fresh Sweet Mountain 2, model on the first Super frame; the
  user's Red Burst state: no model, 120 frames skipped, masks after. Gate Rush 1 9 / 20, Colors 7 / 0.
- Not changed by this: the Dead Line spike balls and the green model double (Addendum 286) happen with the model in place.

## Addendum 288 (m275): sprites below the water with above-water colours (Rush Adventure / Colors); slot 15 left with a virtual palette's colours

- **User:** random sprites and objects discoloured in Plant Kingdom, maybe not Super - an older palette overload problem; inspect and
  find a better solution.
- **Checks added (debug):** SR_PALCHK=N (every N frames: each sprite palette slot's owner id / reference count against the game's two
  RAM copies and palette RAM; OAM entries on slots nobody owns), SR_OBJPALLINE (lines where a frame's sprite palette changes).
- **1. Slot 15 after a virtual load (fixed, worker):** Plant Kingdom 1 with the cheats: from the first virtual slot (f9482, id 0x12)
  on, slot 15's palette RAM matched neither copy of its owner (id 0x74) for the rest of the run - every sprite of that palette drew
  with the virtual palette's colours. m190 loads a virtual palette through slot 15 and puts slot 15's two RAM copies back, but the
  load had already sent the new colours to palette RAM, and the game sends slot 15 again only on its next fade / flash. Now for 8
  frames after such a load the shown colours are set from the game's own faded copy (VPFIX15; Colors: both engines). Checked: put
  back one frame after the load, no mismatch after; with SR_VPTEST=8 (virtual slots all the time, both acts): no real slot mismatch,
  no VPDENY. SR_VPFIX15_OFF=1: old.
- **2. Underwater sprite colours (fixed, core + worker + compositor):** the game changes the sprite palettes mid-frame at the water line
  (HBlank: the underwater set below it; Plant Kingdom 1: one change per frame at a line that moves with the camera, ~40 % of
  frames). The capture sent one sprite palette per engine, taken at the frame's end after the game had put the top set back, so
  every sprite in the wide view drew with the above-water colours - also under the water (seaweed / flowers bright yellow-green,
  Coral Cave corals orange / pink where the DS shows olive / grey). The GPU line capture now keeps each engine's sprite palette at line
  191 and the first line where it differs from line 0 (TraceOracle CapObjPalBot / CapObjPalLine); the worker adds both to the sprite
  block (native2d 'pal2'). The compositor draws the sprite layer again with those palettes (virtual slots: the median per-channel
  change of the real ones) and takes the rows under the change line (that engine's camera two frames earlier + line + 1 - the view's
  camera, m198's water row rule; the view's rows are not the DS lines one to one, and Plant Kingdom's water is not a terrain palette
  change, so m198's own W is empty there). Rush Adventure / Colors. Checked against the DS picture: Plant Kingdom 1 seaweed,
  Coral Cave 2 corals / cave rock below the water now as the DS draws them; sprites above the water unchanged (pixel-equal).
  SR_OBJPAL2_OFF=1: old; SR_OBJPAL2LOG: log.
- Block format: the sprite block has 4 + 1024 more bytes (worker and compositor of the same build). Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 289 (m276): later Rush Adventure stages checked for the m275 bugs; handoff retitled

- **User:** check whether the bug happened in later Rush Adventure levels too; next build + handoff marked "Rush Trilogy Handoff".
- **Runs:** stage list 10-24 (even = act starts reached: z42, z51, z62, z72; the odd-index entries landed in non-stage scenes), Sonic /
  Blaze alternating, cheats, 8,000 frames each, with the old slot-15 behaviour (SR_VPFIX15_OFF=1) and SR_PALCHK every 30 frames.
- **Slot 15 left with a virtual palette's colours (m275 fix 1):** happened in z42 (one virtual load; slot 15's owner drew with wrong
  colours in 26 checks after it). With the m275 fix on: put back 3 times, 0 mismatches. No virtual loads in z51 / z62 / z72.
- **Underwater sprite colours (m275 fix 2):** z72 has the mid-frame sprite palette change on screen in 877 sampled frames (a water
  stage); z51 / z62 a few frames. The m275 redraw is active there.
- Handoff title: "Rush Trilogy Handoff". No code change (BUILD string only).

## Addendum 290 (m277): every Rush Adventure act stress-tested; virtual palette numbers cut to a byte corrupted palettes (fixed)

- **User:** find another way to test the later stages so the palette fixes are confirmed properly.
- **Stage map:** the jump index is the stage table 0x0210DCC0 (entries of 6 files = acts, 8-14 = bosses). Acts: 0/1 (zone 1),
  4/5 (2), 7/8 (3), 11/12 (4), 14/15 (5), 17/18 (6), 21/22 (7). The m276 batch had hit bosses on 10 / 16 / 20 / 24 and skipped every
  later act 1.
- **Stress mode:** SR_VPTEST=n caps the real slots below n, so slot 15 is never owned and the m275 slot-15 path never runs. New
  SR_VPTESTLO=n: only real slots n..15 (virtual slots early, slot 15 a real owner's). With the m275 fix off it reproduces the bug in
  zone 4 act 1 (19 owner mismatches).
- **Sweep 1 (m276 code, SR_VPTESTLO=10, PALCHK every 30 frames, 14 acts x Sonic / Blaze, 7,000 frames):** mismatches left in zone 1
  (1-4), zone 4 act 1 (12, 1), zone 5 act 1 (16). Two kinds: one colour of slot 15 frozen (the faded copy changing, palette RAM not),
  and slot 15 reassigned to a new owner whose colours never reached palette RAM.
- **Cause (write watch on the faded copy):** the game's release 0x02074FC4 is called with the slot from a byte (generic routine
  0x02071544, object routine 0x0215341C): virtual 0x19F arrives as 0x9F. The release range-checks slot & 15 but indexes its table
  with the full value: 0x9F -> 159 entries on = slot 15's last faded colour, decremented on every release (0x1F, 0x4F, 0x5F, 0xCF...:
  other halfwords in the faded copy / tables). 0x10F (virtual 0) & 0xFF = 0x0F = real slot 15: its owner's reference count went down,
  slot 15 was freed and given to another palette while still in use. The adjust 0x02075488 does not mask at all (32 * slot on).
- **Fix (worker):** virtual numbers never have s % 16 == 0 (low byte never 0x0F; usable s per 16: 1, 4, 5, 8, 9, 12, 13 - still no
  s & 2, so Colors' A / B queue addresses decode to one slot). Release / adjust with a value 16..255 that is not a virtual number: the
  live virtual slot with that low byte is released / adjusted when exactly one matches, and the game's own code is never run with it
  (release: slot 0 -> returns; adjust: empty range). SR_VPTRUNC_OLD=1: old; VPTRUNC log with SR_SPRLOG.
- **Sweep 2 (same 28 runs, the fix on):** 0 owner mismatches in every act; 4,000+ byte-cut releases caught (1-2 match each).
  Zone 5 act 2, zone 6 act 1, zone 7 acts 1 / 2 load no virtual palette even in the stress mode (few palettes there). Rechecks:
  zone 1 act 1 / zone 3 act 2 0 mismatches with the adjust guard; Colors Sweet Mountain 2 with SR_VPTEST=6: BG bank 15 of both
  engines clean (queue copies decode to virtual 0). Underwater sprites: zone 3 / zone 7 water acts redraw active; zone 7 act 2's
  water line sits at the player's feet with almost no sprites under it (same picture as the DS).
- Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 291 (m278): Plant Kingdom's black boxes (a sprite the game parks off its DS screen)

- **User (video + state 1a2850e5):** small black boxes for a frame or two at the same spots of Plant Kingdom, seen before, never fixed.
- **Found:** in the video a dark 32 x 32 square with a green bead in the middle, at a vine tip and on top of a tree trunk. The state
  reproduces it in 3-frame bursts every 80-100 frames (the same 6 places in turn). The DS picture never has it. One sprite entry (engine
  A OAM slot 71/72: 32 x 32, tile 454, palette 9, priority 2; object 0x0240FD0C, a vine object's sprite record) is in the real OAM in those
  frames at (360,123) -> (91,217) -> (349,41), (351,26) -> (91,201) -> (360,106): every time off the top screen (y >= 192 or x >= 256),
  so the DS clips it. Its graphics are a bead on a solid colour-1 square (no transparent pixel). The wide view draws the DS's
  off-screen area, so the box showed there.
- **Fix (compositor, any game):** before the sprite layer is drawn, an entry entirely off its engine's DS screen whose 4-bit cell has no
  transparent pixel and one colour on >= 85 % of it is left out, unless a piece with its palette on its engine touches it (Coral Cave
  2's air bubble: a solid middle piece - the first version cut a square out of it; kept now). Affine / 256-colour / window sprites and
  2D-mapped tiles are not checked. SR_BOXSPR_OFF=1: off; SR_BOXSPR_ANY=1: without the neighbour rule; SR_BOXSPRLOG: log.
- **Checked:** the state, 600 frames: all 21 appearances left out, no box left (frame scan). Drops elsewhere (log): Rush 1 zones
  1 / 3 / 5 / 7 act 1, Colors 4 stages, Rush Adventure stages 1 / 4 / 8 / 12 / 14 / 18 / 22: none (Coral Cave 2 / Plant Kingdom 2 after
  the neighbour rule). Gate Rush 1 9 / 20, Colors 7 / 0.
- Debug added: SR_PIXTRACE=x:y:frame (each full-view buffer's value at a pixel at every compositor section mark).

## Addendum 292 (m279): Plant Kingdom 2 sprite flicker / sprites gone at the end of the act (parked-sprite rule measured the wrong camera)

- **User (video + state 84e5ece8):** late in Plant Kingdom 2 and around the mushrooms, sprites flicker; at the end of the act many sprites
  disappear entirely.
- **Found:** the worker captured the same 81 sprite entries every frame, but the compositor drew only 47 from frame ~205 on. The m203
  "parked sprite" rule (an entry that stays off its DS screen at the same view place and tile for 20+ frames while the camera moves 24+ px
  is a stale park and is dropped) measured the camera move with the GAME camera (h[2]/h[3]). At the end of the act the wide view stands
  still while the game camera keeps drifting, so every real off-screen object (which stays put in the view, as it should) looked parked
  and was dropped; in moving play the two cameras briefly disagree, which dropped sprites for single frames (the flicker).
- **Fix (compositor, any game):** the rule measures the view's own movement (vx/vy). A truly parked sprite moves with the view, so it is
  still caught. SR_PARK_GAMECAM=1: the old measure.
- **Checked:** the state: 81 entries kept, 0 parked drops. Plant Kingdom 2 (6000 frames moving): frames with drops 49 -> 0. Colors stage
  100:4: 70 -> 5 (the old drops were real objects; frames 640-720 compared old vs new). Gate Rush 1 9 / 20, Colors 7 / 0.
- Debug added: SR_ENTCOUNT (compositor sprite-entry counts per frame, ENTN), SR_P2ONLOG (worker, Rush Adventure sprite-capture on/off).

## Addendum 293 (m280): transformation flash - Super / Burning forms pulse through white (all three games)

- **User:** when Super Sonic / Burning Blaze starts, pulse the model to white and then to the Super colours (blue -> white -> gold; Blaze
  with her colours), one pulse, in all three games, and pulse back when the form ends. No off switch (like the transformation sound).
- **How (worker, srSuperTick):** the Super palettes are written into the player's palette slots and the game's RAM copies of them when
  the Super model swaps in. For the start pulse those writes are the Super colours mixed with white: white on the swap frame (the frame
  before shows the stock colours), held 3 frames, then fading to the Super colours over 14 (17 frames). The end pulse: when the form
  ends while the render object still draws the Super model (a real end - not a death, a pause or a save-state strip), the restored
  stock palettes start white and fade back over 14 frames. Each slot / RAM copy is only written while it still holds the Super palette,
  the stock palette or our last pulse colours (heap-checked), so nothing else is painted. A save state taken mid-pulse gets the plain
  colours; any restore first puts the plain Super colours back (the m217 death restore matches copies by them).
- **Trigger:** the game's own Super flag (Rush 1 superOn, Rush Adventure sraSuper, Colors colSuper; gSuperFlag) turning on after >= 10
  frames off; armed for 120 frames until the model swaps in (Rush 1 swaps ~40 frames after the flag). A state loaded in Super, a pause
  (Rush Adventure shows the stock model while the timer stands) and the save-state strip do not pulse.
- **Checked (frame sheets):** Rush 1 Super Sonic and Burning Blaze (Dead Line 1), Rush Adventure Burning Blaze (Plant Kingdom state),
  Colors Super Sonic (Tropical Resort): blue / purple -> white -> gold / Burning on the swap, and back through white at the end.
  Gate Rush 1 9 / 20, Colors 7 / 0.
- Test switch added: SR_COL_SUPEROFF=frame (Colors: end Super at that frame, like SR_R1_SUPEROFF / SR_SRA_SUPEROFF). SR_SUPERLOG logs
  SUPERFLASH lines.

## Addendum 294 (m281): transformation pulse - gradual change to white

- **User:** the change to white must be gradual (blue -> white, purple -> white), not one frame.
- **Start:** when the Super model is ready to swap in, the swap waits 4 frames while the STOCK colours go up to white (20 / 40 / 60 /
  80 %) - in the palette slots and in the RAM copies the game uploads them from every frame (found the way the swap finds them; VRAM
  alone was overwritten by the game's upload). The stock colours are put back just before the swap saves them, then the swap starts
  white and fades to the Super colours as in m280.
- **End:** at a real end the Super model stays 4 more frames (its render object kept on it) while the Super colours go up to white, then
  the stock model comes back white and fades to its colours. Super again during those frames puts the Super colours back.
- **Fixed on the way:** the m223 palette sweep (every 30 frames while not Super) ran on the end frame and put the stock colours into the
  RAM copies mid-ramp (blue patches on the Super model); it now waits until the Super model is out.
- **Note (game behaviour, also in m278):** Rush Adventure and Colors blink the player out for ~2 frames right after Super ends (and
  Rush Adventure shows its own short white flash after that); the blink lands on the end ramp, so there the ramp is partly hidden.
- **Checked (frame sheets):** Rush 1 Super Sonic / Burning Blaze, Rush Adventure Burning Blaze, Colors Super Sonic: blue / purple
  ramps to white over 4 frames, white fades to gold / Burning; at the end gold ramps to white (Rush 1 fully). Gate Rush 1 9 / 20,
  Colors 7 / 0.

## Addendum 295 (m282): the pulse starts with the transformation sound (option 2: white held through the roll)

- **User:** start the transformation when the sound plays, even while the player is in the rolling animation; try holding white.
- **Before:** the ramp waited for the Super model swap, which needs the player model found: Rush 1 ~40 frames after the sound, Colors
  ~3-30, Rush Adventure ~13.
- **Now:** on the frame the game's Super flag turns on (the sound's frame), the game's RAM copies of the player's stock palettes (found
  by the stock file palettes of any of the game's blobs, outside the model file; the game uploads them every frame, the ball uses them)
  go 25 / 50 / 75 / 100 % white and stay white until the swap. At the swap the copies and the player's VRAM slots get the stock
  colours back (the swap saves them), the Super model comes in white and fades to its colours as before. If nothing is found at the
  sound, the m281 4-frame ramp at the swap is the fallback.
- **Rush 1 swap delay found:** srFindRO looked for the player model every 20 frames; the first look (on the sound frame, still a ball)
  failed and the next was 20 frames later. While a transformation waits, it now looks every 2 frames: Rush 1's swap lands as soon as
  Sonic uncurls (frame 822 instead of 852 in the test), so the Super ball after that is gold too.
- **Checked (frame sheets):** Rush 1 Super Sonic (blue ball -> white ball -> white Sonic -> gold -> gold ball), Rush 1 and Rush Adventure
  Burning Blaze (white inside the fire spin, then Burning), Colors (blue ball -> white -> gold). End pulse unchanged. Gate Rush 1
  9 / 20, Colors 7 / 0.

## Addendum 296 (m283): launcher - trilogy logo and a game-styled menu

- **User:** put the Sonic Rush Trilogy logo (their PNG) in the launcher's corner in place of the plain "Sonic Rush DS Trilogy" text,
  respace the text and use type that fits the games' fonts / menus.
- **Done (launcher.py only):** logo top-left (wide/posters/logo.png, 430 px wide). Font Exo 2 (SIL OFL 1.1, wide/fonts with OFL.txt):
  Black Italic game names, SemiBold Italic status lines, Bold Italic hints, every line with a dark-navy outline and drop shadow (the
  logo's / Rush menus' lettering). Slanted panels; the selected one is a blue gradient with a yellow edge, orange / yellow accent
  slashes and the name in the logo's yellow -> orange gradient. Background: deep-blue gradient with diagonal speed stripes and a
  bottom bar holding the button hints. Poster framed white / navy on the right. Window title "Sonic Rush Trilogy". The background is
  drawn once (cached). SR_LAUNCHER_SHOT=path: save one frame and quit (preview).

## Addendum 297 (m284): Rush Adventure cheats dead after a reload / respawn - player task outside the scanned pool

- **User (state 20362447, super_log "off: player 0 ... rings -1"):** sometimes after entering a level or recovering from a pit / crush
  death the cheats do nothing (rings 000, no Super, timer running), although they are on.
- **Found:** with the state, the cheat code's player search (task pool from 0x0213F7E4, 0x1C per task, update 0x02009AF8 / 0x02009C24,
  work +0x10 with 0x5544 / 0x804) saw two stale player tasks with work 0 and no player. The live player task was at 0x02140478 (work
  0x02400780, the player struct in the extended RAM), past the scan's end 0x02140400: when many tasks are alive (a reload / respawn
  allocates new ones while old slots are still taken) the player lands in a later slot. Pool pointers reach 0x021437D8.
- **Fix (worker):** every Rush Adventure player-task scan (cheats, Super, watchdog, SR_SRACHK, compositor header) runs to kSraTaskEnd =
  0x02144800. This was very likely the long-standing "cheats stop after some respawns" report (m272 watchdog).
- **Checked:** the state: player found from the first stage frame (rings 88, timer held, lives 99), Burning Blaze starts with the
  transformation pulse. Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 298 (m285): white Sonic (Unlimited Time vs the invincibility flash), boss Super model swaps, box sprites at the DS edge

- **White Sonic (user state 3e0bf1d4; also 84e5ece8 earlier):** Sonic drawn pure white the whole time. Found with a write watch on his
  palette buffer: the game's palette effect 0x020755F8 (fill toward r1-r3) wrote 31,31,31 every frame, called from 0x02014130 - the
  invincibility flash: white while (level timer & 14) == 0 and the global 0x021338BC is odd. Unlimited Time holds the timer at 0 / 1,
  so the test passed on every frame and Sonic stayed white for the whole invincibility (timer +0x684 = 968 in the state). The boost
  pulse above it (0x0201402C) also takes its colour from the timer (frozen tint). Rush 1 has the same two reads (0x02344790 flash,
  0x023446C8 pulse; timer 0x022C4580). Fix (worker): with the timer held, those reads get the running timer (gTimer) via register
  hooks (signature-checked). Colors has no such pattern. Also: a set of the player's palette copies left whitened (5-97 %) by a
  transformation pulse is put back by the m223 sweep, and a save taken during a pending pre-swap ramp gets the stock colours.
- **Boss Super model (user: model flips between normal and Super in bosses):** Rush Adventure kept the Super model only while the level
  timer had run within 8 frames (m206, for pause / quit); boss fights stop the timer at hits and phases, so the stock model came back
  each time. Now only a Start pause (gPause) restores it (SR_SUPER_TIMERIDLE=1: old). Colors: in boss arenas the model also stays while
  the player block is the same live block (gColSameBlk), not only while the timer ran in the last 120 frames. Tested: Rush 1 bosses 1 /
  3 / 5 (Sonic, Blaze), Rush Adventure bosses 3 / 6 / 10 (Blaze): one swap, no restore, Super palettes in place every frame
  (SR_SUPERPALCHK); pause in a stage: stock model while paused, Super back after.
- **Black boxes:** the user's state shows the m278 vine box (32 x 32, tile 276 pal 3) twice in 700 frames, both left out; Plant Kingdom 1
  / 2 runs (2000 frames each, with Super) showed no other box sprite. The rule now also leaves out a box sprite that is MORE THAN HALF
  off its DS screen (it was: entirely off) - a box poking over the DS edge for a frame was drawn whole (SR_BOXSPR_EDGEOLD=1: old).
- **Wooden roots debris:** not reached in scripted runs; waiting for a user state.
- Debug added: SR_TEXPALDUMP=frame:path, SR_PEEK=addr, SR_SUPERPALCHK, SR_BOXSPRALL; BOXKEEP lines in SR_BOXSPRLOG. Gate Rush 1 9 / 20,
  Colors 7 / 0.

## Addendum 299 (m286): Super after a state load; the vine box in the DS part of the view

- **User (state cf7c72df):** "the underwater palette was broken and inverted when Sonic was falling underwater for the first few seconds
  while the Super form was enabled". Reproduced by going Super, then loading the state (SR_LOAD_AGAIN=frame: a second F5-style load):
  Super Sonic drawn with the stock colours / textures. The loaded state holds the stock model, textures and palettes (saved stripped),
  but the worker's swap record (roA_, palKeep_, RAM copies ...) was from before the load: the render object was kept on the Super model
  with nothing re-sent. Fix: a state load drops the swap record (no writes - the memory is the state's) and every pulse / ramp state;
  the next frame swaps anew (log "state loaded: swap record dropped"). Underwater gold is then the game's normal darkening; blue specks on
  him are the air-bubble sprites.
- **Black boxes (user: still seen around the same spot):** with random movement in state 3e0bf1d4 the 32 x 32 vine box (tiles 276 /
  240, palette 3) showed (a) inside the DS part of the view (frames 38-42, mid-screen: the position rule could not catch it) and (b)
  62 times next to other palette-3 pieces (the Coral Cave bubble exemption kept it). Now in Rush Adventure a 32 x 32 box sprite is left
  out wherever it is, and the neighbour exemption needs same-palette pieces on >= 3 sides (the bubble's middle piece is surrounded; the
  vine box touches 1-2). Same run after: 84 drops, 0 kept, no box in the frames. SR_BOXSPR_OFFONLY=1 / SR_BOXSPR_NEAROLD=1: old rules.
- **Wooden roots (act 2):** scripted runs from the act start fall into the shaft pit and restart; the light-blue claw shape that stays on
  the left in state 3e0bf1d4 is a real 3D object (a branch arm on a teal tree, same colours on the DS screen), not junk. Waiting for a
  state at the roots.
- Debug: SR_LOAD_AGAIN=frame (wideplay), SR_VISLOG=frame (Rush Adventure visibility-test calls), SR_BOXSPR_ONLOG. Gate Rush 1 9 / 20,
  Colors 7 / 0.

## Addendum 300 (m287): Plant Kingdom 2 root debris - a parked piece stuck at the DS screen's left edge

- **User (state 27a59b30, before the breakable wooden roots):** after breaking through, one bit of the scattering pieces stays on the left.
- **Found:** the root pieces (tiles 316-331, palette 6, 6 objects) fly off; a frame log showed every piece of an object drawn at view
  (213 / 221, 186 / 192) - the DS screen's left edge - for ~10 frames while the camera moved: one small root chunk standing still in the
  view. The worker's builder places were right (moving off to the left); m170's p2Post (the game edits slots after the builder: a moved
  slot moves the entry) took the game's parking of a finished piece (slot moved far off the DS screen: OAM x 257, y 156) as a move, and
  the 9-bit wrap put it inside the view. SR_P2_NOPOST=1 removed it.
- **Fix (worker):** in p2Post a slot that jumped > 64 px to a place the DS does not show (x <= -32 or >= 256, y <= -32 or >= 192) is
  hidden (dropped), not moved. Pieces in flight move a few px per frame and keep following. SR_P2_POSTPARKOLD=1: old.
- **Checked:** the state, boosting through: the pieces scatter as before, no piece left at the edge (frames 60-106 compared). No object
  colour change seen around the break in this run. Gate Rush 1 9 / 20, Colors 7 / 0.
- Debug: SR_P2MISLOG (builder place vs OAM place).

## Addendum 301 (m288): Colors sprite check; frame pacing - the palette sweeps' 15-35 ms hitch every 30 frames

- **User:** test Colors' sprites against the DS placement / pixel stability in levels; check all 3 games for frame drops (60 fps as
  smoothly as possible).
- **Colors sprites:** 5 stages (z11, z22, z31, z42, z51; 1800 frames each, run right + antistuck) with the jit6 static-object test
  (a static object 1-2 px off for one frame): z11 30/4 of 4820, z22 99/239 of 36307 (nearly all tile 0 - many identical small entries,
  the matcher pairs wrong ones), z31 1/3 of 37344, z51 88/32 of 7438 (scattered, ~1 per frame at most), z42 1512 of 33199 - all inside
  473 frames where the antistuck input made the camera swing back and forth every frame (view +-6 px, DS camera +-11 px): sprites then
  move 1-2 px against the level (m261's 256/340 view correction rounds against the DS camera's own swing). Not seen in normal movement.
  Placement checked on frame sheets (objects on their platforms). --check (real-DS comparison) is out of date for Colors (realpos):
  the DS screens are the bottom screen and the view camera differs, so whole-frame matching only measures parallax.
- **Frame pacing:** per-frame timing (SR_TIMELOG; new SR_WFTIME worker frame time, SR_STTIME Super-tick time) showed the worker taking
  15-35 ms extra on every 30th frame in all games, also without Super: the m223 Super-palette sweep and m285's whitened-set check scan
  the whole RAM (4+ MB per blob, 4 blobs) each time. Fix: they run only for 600 frames after Super / a pulse / a state load or save
  (when stale copies can exist), and as a 256 KB slice per frame (a full pass every ~20 frames): < 1 ms per frame here, nothing after.
  Colors z31 after: compose median 35 -> 24 ms, p95 50 -> 31 ms, no periodic spikes in compose or wait (this machine: 2 cores, software
  GL; absolute numbers are not the user's). Rush 1 / Rush Adventure: no periodic spikes left; worker avg 7-10 ms. SR_SWEEP_ALWAYS=1:
  sweeps outside the window. Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 302 (m289): super-transformation sound made from the user's ROM (no game audio shipped); Colors gets it

- **User:** use Rush / Rush Adventure's super transformation sound in Colors (it has none) without putting it into the build.
- **Found:** builds since m262 shipped wide/sfx/super_item.wav (the user's recording of Rush 1's SE_Item). Removed from the source and
  the package.
- **Now:** wide/sdat_render.py renders the sound effect from the ROM the user supplies: the Nitro SDAT (ndspy, GPL-3.0, bundled as
  wide/ndspy with its LICENSE), Rush's Game_SE sequence archive / SE_Item (Rush Adventure: SE_Item_on), played by a small NNS
  sequence player (notes / rests / instrument switch, portamento, pitch sweep, vibrato, volume / expression / pan / tempo / transpose,
  envelope attack-decay-sustain-release at the 5.21 ms update, PSG square / noise and PCM / ADPCM instruments). SE_Item is one track:
  PSG square 50 % (notes 72, 91, 101, 3 ticks each) then 25 % (note 108 with portamento from 60): checked against the recording -
  same pitches (524 / 1568 / 2794 / 4186 Hz), same decay curve from the peak, the main note ~20 ms earlier, the three lead notes a
  little quieter. Level matched to the recording.
- At start wideplay renders it in a background thread from sr.nds (else sra.nds) in the ROM folder and caches
  <rom folder>/cache/super_transform_sfx.wav (later runs load the cache). Played as before on Super start in Rush 1 / Rush Adventure,
  and now Colors (SUPER_SFX_GAMES = ASC, A3Y, BXS). No ROM -> no sound (logged). SR_SUPER_SFX_FILE=path: use that wav.
- Checked: Colors with Super: made from sr.nds (Game_SE/SE_Item), SUPERSFX on the Super frame. Gate Rush 1 9 / 20, Colors 7 / 0.

## Addendum 303 (m290): Plant Kingdom 2 woven roots - water-line pieces jumping to wrong places after Super Sonic breaks the roots

Report (state 898e305d + video): after Super Sonic smashes the woven roots above the water and jumps in, light-blue dashes of the water line appear scattered in wrong places and the water line looks broken.

Cause: the water line is one object (0x0241122c) that builds a row of 32x8 pieces (tiles 289/291, palette 5) edge to edge at one height. p2Post (m170) re-reads each captured sprite-list slot when the next list starts and moves the entry if the slot moved. When the roots break, the game reuses those slots within the same frame for root debris (same tiles) or parks them at (0,192); p2Post read that as the water-line pieces moving 24-77 px, so the water line was drawn in pieces at debris positions. Neither a slot-reuse rule (SR_P2_SLOTREUSEOLD) nor an end-of-frame slot snapshot (SR_P2_SNAPOLD) catches it: the slots are already rewritten before the frame ends.

Fix (wideworker.cpp p2Post): an object whose captured pieces form a strip (6+ pieces, same y, edge to edge at the piece width) never moves its pieces after building them, so a 'move' of more than 24 px (SR_P2_POSTBIG=N) of a strip piece means the slot now holds another sprite: that entry is hidden for the frame instead of moved. Debris and every other object keep the m170 behaviour (they do move by large steps). SR_P2_POSTBIGOLD=1 turns the rule off. The SR_POSTTILE/LISTT debug prints used for this were removed.

Checked: user's state, roots broken at f259: misplaced dash pixels 36-111 per frame before, 15 (the steady water line) after; scattering brown root debris unchanged. Gate: Rush 1 x9/y20, Colors x7/y0 (unchanged).

## Addendum 304 (m291): Colors - water line kept while the surface is in view; HUD drop-outs and junk frames; HUD at a whole-pixel scale, twice as large

Report (state 36d6a7f4 + video, Aquarium Park): the water line disappeared while the water surface was still on screen; the HUD "desynced" (in the video whole HUD missing for single frames, e.g. video frames 174, 333); the HUD's pixels were uneven; asked for a whole-pixel HUD, then twice the size (as large as Rush / Rush Adventure's).

1. Water line (wideplay.py, before _extend_strips). The game lists its line (32x8 pieces, two alternating tiles, laid from its DS screen's left edge) only while the surface is on its own DS screen. When the camera drops below it the DS draws the line on the other screen and the list is empty, but the 16:9 view (two DS screens tall) still shows the surface for ~45 rows: the line vanished at the splash of the waterfall. The last pieces seen in the act are kept; with none listed and the level's water row (_wsurfW) inside the view they are laid across the view at that row. SR_COL_WLHOLD_OLD=1: off. Checked: state run, line now follows the surface until it leaves the view top (DS: same frame); 13 levels: only Aquarium Park acts use it.

2. HUD drop-outs. On some frames (state run: f43, f114; the same without cheats, without JIT and with 2x clock - the game's own) the DS OAM lacks the HUD (and rings) while the game's sprite list holds it, plus stacks of dozens of entries at one place with consecutive tiles (an item-box sized block of wrong tiles, bits of a waterfall). The HUD mask was empty: the HUD was dropped / left at its DS place. Now: an empty HUD mask with a HUD (>= 1000 px) one to three frames ago reuses that HUD (SR_COL_HUDHOLD_OLD=1: off). Entries with 12 or more others within 4 px, of 12 or more different tiles (6 on a frame whose HUD is held), are not drawn (SR_COL_STACK=N, SR_COL_STACK_OLD=1); a burst of one particle tile (Starlight Carnival, 32 copies of tile 0) is kept. 13 levels: no trigger outside the two glitch frames.

3. HUD scale (wideplay.py _hud_scale / _hud_place, native3d.py 'hudw'). The Unsqueezed view's HUD overlay was scaled with the frame: Colors' view is 384 rows (two DS screens), so at 1080 rows a DS pixel was 2.8125 px (3,3,3,2... columns) and filtered when smoothing is on, and the HUD was half the size of Rush / Rush Adventure's (192-row view, 5.625 px). The overlay pieces are now drawn in window pixels at ONE whole-number scale n, nearest filtering: n = round(frame scale x SR_COL_HUDSCALE) (default 2 = Rush's size), reduced while two pieces would overlap (1080 rows: 5.625 -> 6 overlaps the gauge and the lives -> 5). Edge pieces keep their DS margins x n from their corner; a piece away from the edges keeps its centre's place. Same rule in the SDL path and the SR_UNSQ_SHOT debug picture (SR_UNSQ_SHOT_H=rows: at a window height). SR_COL_HUDSCALE=1: old size, whole pixels; SR_COL_HUDPX_OLD=1: old drawing. "As on DS" view: unchanged (the HUD is in the frame there).

Rush / Rush Adventure (compared, unchanged): their HUD is part of the 192-row frame, so at 1080 rows a DS pixel is 5.625 window px (not whole; nearest prescale, then the window filter).

Gate: Rush 1 x9/y20, Colors x7/y0 (unchanged). Worker unchanged (m290 exe).

## Addendum 305 (m292): Colors drawn at its art's own resolution - single-screen 16:9, 640 x 360, whole-pixel; two-screen scenes at art aspect

Request: compare with the ripped tilesets / sprite sheets, make Colors show its art 1:1, pixel-perfect up to 4K; base resolution chosen by the user: 640 x 360 (exactly 3x at 1080p, 6x at 4K). Later: the two-screen scenes had the wrong aspect too.

Findings (measured on DS-shaped frames, before display): Colors shows a 340-column world slice on a 256-column screen. Terrain (BG2 / BG3 affine, pa = 340/256): the tileset's 64x64 blocks match only at 0.753 width (Aquarium Park block 101: error 119 at 0.753 vs 1759 at 1:1). Sprites: every stage sprite is affine with pa = 340, pd = 256 (Spinner 407 vs badly at 1:1; monitors 2674 vs 7354). The HUD too: the empty-Wisp gauge icon matches the Wisp sheet at 0.753 (59 vs 2151), the gauge is 20 px wide for the art's 27. The 3D: projection x / y = 0.5648 = 192 / 340. The backdrop (BG1, text layer) is NOT squeezed. So the old Unsqueezed view (stretching the DS picture by 340/256) had terrain / sprites / 3D at the right shape but uneven 1-3 px columns (lost columns cannot come back), the backdrop 33 % too wide and the HUD (m252 / m291 overlay of DS pixels) 25 % too narrow.

New (Unsqueezed on, Colors stages z.. / m.. / rz.. / zt.., not bosses): wideplay._art_frame mixes a 640 x 360 view on a second GPU painter (gpucomp.GPUPaint(640, 360, ctx=the main painter's context); a second standalone context broke the native renderer's) with the canvas's priority / blend / underwater / fade rules:
- terrain from the cell atlas, one art column per pixel (xk = 256);
- the backdrop picture 1:1 around the view centre (x0 per row + (W/2 - rc) + (ax0 - W/2 * XK));
- sprites: native2d.draw_art / srfast sr_draw_sprites_art: an entry at screen x goes to art x = x * 340/256 - ax0, its matrix loses the squeeze (pa, pc * 256/340) - a sprite whose matrix is only the squeeze maps one art pixel to one texel; centres rounded to whole art pixels. Rows of pieces across the whole view (the water line, laid every 32 screen px, drawn 1:1) are laid again edge to edge in art px (artx flag: x already in art px). Plain (non-affine) pieces (the pause menu) keep their 1:1 layout around the centre of each touching group;
- the HUD: entries of the HUD rule whose box lies on the canvas HUD mask (12 %+) are drawn separately (DS screen at art width 340) into an overlay at the view corners (m252 rule per pixel for the left column), placed by _hud_place at a whole-number scale (SR_COL_HUDSCALE, default 2);
- the 3D: native3d n3d_render_art draws the same list into a second target set (art geometry: X * xk - x0, rows - 12; TSlot swap under the renderer lock), n3d_hires_art builds the full-resolution frame from the art 1x picture + mask, n3d_present_hia presents it. The window shows the 640 x 360 frame at the largest whole-number scale (centred, nearest): each art pixel is an exact n x n block (also when the render scale differs: floor(floor(p*S/n)/S) = floor(p/n)).

Checked against the rips at 1:1: Aquarium Park block 107 error 0.5 (exact up to colour rounding), the Wisp gauge icon 1.0. Levels z11 / z21 / z31 / z41 / z62 / z51 checked by eye; pause menu whole; boss arenas keep the two-screen path.

Two-screen scenes (boss arenas): worker hdr[29] bit 28 / 29 = engine A / B shows a squeezed world (BG2/3 affine pa = 340, or 3+ affine sprites with pa = 340 and at least half of them), bit 30 = the 3D projection x / y < 0.66. A physical screen counts as squeezed if its engine showed it in either of the last two frames (the arenas swap the 3D screen every frame); the 3D bit only counts while some sprite / BG squeeze was seen in the last 4 frames (the title's 3D planet uses a squeezed projection, its logo does not). Squeezed screens are shown 340 x 192 (side by side or stacked; GL, img and SDL paths). Menus, title and cutscenes: unchanged (not squeezed). The arenas' 2D comes from the DS captures there (no sprite list outside stages), so their 2D pixels are stretched, not redrawn.

Switches: SR_COL_ART=0 (old Unsqueezed stretch), SR_ART_NOSTRIP, SR_ART_NOGROUP, SR_COL_DUALSQ_OFF=1; debug SR_ARTSHOT=dir (1x art mix), SR_ARTOUT=dir (presented 1080-row frame with HUD), SR_ARTSHOT_EVERY=N, SR_ARTLOG, SR_ARTTIME, SR_ARTDUMP=dir (sprite layer at art width), SR_SQLOG, SR_AFFLOG, worker SR_PROJLOG.

Cost (llvmpipe, 2 cores): +24 ms art mix (18 of it the software GPU painter), +6 ms art 3D / frame; on a real GPU a few ms. The DS-shaped hires frame is still made (fallback).

Gate: Rush 1 x9/y20, Colors x7/y0 (unchanged). Worker, native3d.dll, srfast.dll rebuilt.

## Addendum 306 (m293): the art-resolution renderer replaces the Colors stage pipeline (not drawn on top of it); Super aspect; "As on DS" dropped

Reports (user, m292): the graphics changed aspect when Super started; gameplay dropped to ~50 fps (perf_log: settings had "As on DS", compose ~16 ms, 3D readback stalls 11-16 ms). Request: the art renderer is THE Colors renderer, as fast as the other modes; drop "As on DS".

1. Super aspect: _art_frame took the sprite block from the variable b_, which the Super step reuses for a tuple: TypeError every Super frame -> silent fallback to the old stretched view (different HUD / backdrop shapes). The block is now kept as self._sprblk right after the sprites are drawn (tagged with the frame number).
2. m292 ran the whole DS-shaped pipeline and then the art one. Now, in Colors stages (z.., m.., rz.., zt..):
   - the 3D is drawn once, in art geometry, at the top of compose (n3d_render_art, no readback); the DS-shaped native render, its 1x readback (the 11-16 ms stalls) and its full-resolution frame are not made; the compositor's DS-shaped steps use the worker's own 1x 3D;
   - the canvas layer mix (paint), its HUD steps and the DS-shaped hires are skipped: compose returns the 640 x 360 art frame;
   - the art mix is one GPU pass + one readback (the mix without 3D, alpha = "3D shows here"; gpucomp paint_view3 under_only), which is the whole 2D frame; the hires mask is that alpha (the C mask only with a Super recolour mask or while fading); while the frame fades the 3D stays in the 1x mix (full paint), as before;
   - fades: per-row factors first (_fade_art), no full-frame int32 copies when nothing fades;
   - the HUD: entries picked with a summed-area table of the HUD mask (no per-entry loop), each moved to its corner by its centre and drawn once at art resolution (no labelling pass).
   Headless (llvmpipe, 2 cores): compose_view 56 ms art vs 73 ms "As on DS" path (was 75 vs 74 in m292). On a GPU the art path has one 640x360 readback per frame and no 3D readback.
3. "As on DS" removed from the F1 menu; Colors stages always use the art renderer (SR_SQ=1: test only; SR_COL_ART=0: old stretched path). Bosses / menus: unchanged (m292 two-screen aspect).
4. native3d: n3d_render_art passes flag 64 (asynchronous readback) through; n3d_render's readback no longer needs an out buffer for it.

Gate: Rush 1 x9/y20, Colors x7/y0 (unchanged).


## Addendum 307 (m294): every Colors screen at the art's own scale - menus, two-screen scenes, boss arenas

User: "make this new scale resolution the default for ALL screens in Colors, including dual screen setups, as menu sprites are still not
scaling properly"; "you don't have to extend the view on the menus, just make sure the pixels scale correctly at the correct 1:1 ratio"; "make
sure the menus do NOT change in size depending on what's on screen"; "resolution scaling has NOT been improved at all for the bosses. HUD
sprites for example are not scaling at 1:1"; example picture: the two menu screens side by side at a whole-pixel scale.

What the DS does: on planet select, act select, the title cards and the boss arenas Colors fits a 340-column picture into the 256 screen
columns the same way as in stages (affine sprites / BGs with pa = 340); text BGs (backdrops, dialog boxes) are 256 columns, unsqueezed.

melonDS (GPU_Soft.cpp, GPU2D_Soft.cpp; worker exe): for each engine that squeezes (an enabled affine BG with pa = 340, or at least 3 affine
sprites with pa = 340 and at least half of the affine ones), every scanline is drawn twice more before the real pass, as art columns 0-255 and
256-339: affine BG and sprite matrices lose the squeeze (pa, pc * 256 / 340) with the reference point of the pass; affine sprites keep their
centre at its art place (double-size boxes); plain sprites keep their 1:1 layout around the centre of each touching group (UI text and
buttons); text BGs are drawn 1:1, centred (art columns 42-297), and NOT extended (user's choice): columns outside 42-297 that only show
the backdrop are black. SR_ART_TXTEXT=1: the old test that let full-screen text BGs continue. The window mask is remapped by column; engine
A's 3D line column-wise (nearest). Engine A in VRAM display (Colors boss arenas: 3D on both screens by display capture) is drawn as in
normal display for the art picture (the scene being captured, not the old capture). Worker: hdr[30] bit 17 = per screen 192 x 340 RGB,
192 x 340 mask (1 = the 3D shows), 192 line flags (out['art'] in workerlib). SR_COL_ARTSCR_OFF=1: none (old DS screens).

Presentation (wideplay.py, native3d.py 'scr2'): every Colors two-screen picture uses one layout: squeezed screens at 340 x 192, the others
at 256 x 192, side by side (menus setting 'side', the default) or stacked, at ONE whole-number scale for all of them - the largest at
which two 340-wide screens fit the window (1080p: 2x, 1440p: 3x side by side / 3x stacked, 4K: 5x) - nearest filtering for the 2D, the
3D-only full-resolution frames (title planet) as before. The pixel size never changes with what is on screen. Touch maps through the
bottom screen's art width (inputs.mouse_to_touch frame_w -340 / -256).

Boss arenas (two-screen, default): stacked at the same rule (stacked, 340 x 384 continuous arena). Per screen: the 3D at full resolution
(screen_hires, as before) stretched to the art width (the 3D projection is squeezed too), and over it the art-width 2D (HUD, Sonic, rings,
boss bar) where the mask says no 3D shows. Engine A draws the scene its own screen shows two frames later (VRAM bank written = bank shown),
so each screen's art picture is held and shown from the next frame on (matches the capture the 3D comes from). SDL window: the same layout
on the CPU. Wide boss view (cheat 'bosswide') unchanged.

Test: colboot4.txt (boot, planet select, act select, act card), bossjump.txt at 100:5 (Sweet Mountain boss) in the SDL window
(SR_WIN_SCRIPT=1 SR_SHOTAT=...); scr2 layout and items checked with a stub library. Gate unchanged (Rush 1 x9/y20, Colors x7/y0).
Open: Colors boost streak gap / tops of circular flash effects (user video 3bd1c22c: the translucent streak and the homing / wisp rings look
like 3D polygons; not reproduced by script yet); Rush Adventure dash fireball sprites spawned too often (user videos 03cf2eab / a3137b53).
Debug switches: SR_ARTCOVLOG (text BG coverage per engine), SR_ARTSWLOG (art pass engine / screen / VRAM display), SR_ARTDBG (worker art
export), SR_ARTSCR_DUMP=dir (+ SR_ARTSHOT_EVERY) saves the art screens.

## Addendum 308 (m295): Colors boss arenas drawn per screen at full resolution in art geometry (no flicker); menus / bosses fill the window

User (video, 4K): menus, bosses and the results screen should cover as much of the screen as possible with square pixels; boss 3D at full
resolution ("4K in 4x"); flicker in boss gameplay; white junk at the corners of the bottom screen; "menus scale 1:1 but still touch the
sides of the screen when side by side".

Layout (native3d.scr2_layout): one scale for every Colors two-screen scene, the largest at which two 340-wide screens fill the window
(side by side: window width / 680; stacked and boss arenas: min(width / 340, height / 384)); screens adjacent and centred; square pixels,
not a whole number (filter as set). Squeezed menus (planet / act select) touch the sides; the pixel size never changes with the scene.

Boss arenas: the flicker came from screen_hires (matching the 3D lists to the captured screens): about 15 % of frames found no match and
that screen fell back to 1x for a frame. Now no matching: in the arenas engine A draws one screen's scene per frame (the bank it writes is
the one its screen shows); the worker always makes that scene's art-width picture (engine A in VRAM display with 3D = art pass, forced),
and the compositor draws this frame's own 3D list in art geometry (render_art, xk 340/256, 340 x 192 at the 3D scale: the 3D is drawn
unsqueezed, not stretched) and mixes it with the 2D on the GPU (hires_art, mask = where the 3D shows). The result is held per screen
(art frame texture ring index, native3d n3d_present_hia_k; caps bit 4) until engine A draws that screen again; screen_hires is skipped
there. Without a shared GL window the frame is read back; without native 3D the 1x art picture is shown.
Sides (art columns 0-41 / 298-339) in the arenas: full-screen text BGs continue (coverage rule) and a 256-wide picture (256-wide map, or a
512-wide map whose right page holds only the scroll slice) is mirrored about the DS's screen edges - no seam, no wrap-around moon; the
backdrop is not blacked (the white junk was the backdrop showing beside the starfield).
Switches: SR_COL_BOSSHI_OFF (1x art pictures in the arenas), SR_BOSSHI_SAVE=dir (debug: read-back arena screens). Debug: SR_ARTEXTLOG,
SR_ARTFLAGLOG, SR_HIRESLOG. Test: bossjump.txt at 100:2 (Tropical Resort) and 100:5 (Sweet Mountain), colboot4.txt; gate unchanged.

## Addendum 309 (m296): Rush 1 skip-panel cut-scenes on one screen; Rush Adventure Extra boss stays two screens; Colors boss / opening fixes

1. Rush 1 cut-scenes with the 'PRESS START TO SKIP' panel (user: show only the cut-scene's screen). The panel is the game's fixed picture
   (Sonic Rush plate, yellow bar at rows 124-138, columns 67-188, black elsewhere; the text blinks, the bar stays, it fades with the scene).
   Compositor._skip_panel finds it on either screen (yellow-bar pixels >= 600 in rows 120-141 / columns 60-195, 97 % black above row 48
   and below row 150); the other screen is then shown alone at 4:3 filling the window (direct window: its full-resolution 3D frame; SDL
   window: the read-back hi-res half or the DS screen). Held 20 frames past the last sighting (fades). Checked on every saved Rush 1 frame
   set here (491 two-screen frames): hits are only skip-panel scenes (3D emerald / Super scenes, the 2D 'Eggman: I won't forget this!'
   scene). SR_R1_SOLO_OFF=1: both screens.
2. Rush Adventure Extra (final) boss: with F2 'Widescreen bosses (beta)' it flickered between the screens; scene 17 (hdr[30] bits 8-15)
   now always takes the two-screen boss view (SR_SRA_EXWIDE=1: the beta view there too). Not reproduced here (no state of that boss).
3. Colors opening (planet intro, 3D on both screens by display capture): the art pictures came for one screen per frame, so each screen
   alternated between 340 and 256 wide. Worker hdr[30] bit 18 = engine A in VRAM display; such scenes go through the boss arenas' held
   per-screen pictures (Compositor._held_art, layout 'menu': side by side / stacked as the menus setting; arenas 'boss': stacked).
4. Colors boss arenas (user video: still 1x, flicker to the side-by-side layout): (a) the arena 3D frame is read back (hires_art) and drawn
   as an image by default - the m295 texture-ring path showed the 1x picture on the user's GPU (SR_COL_BOSSHI_GPU=1: texture path);
   checked in a real GL window (Xvfb + EGL, runx.sh, SR_GLSHOT=n debug read-back): 3D at the 3D scale in art geometry. (b) a frame that
   took another compose path keeps the arena layout and held screens for up to 8 frames (_boss_held) - the one-frame switches to the side
   by side layout were those frames. Also: the direct window's overlay surface is cleared after the level-select loading text.
Gate unchanged (Rush 1 x9/y20, Colors x7/y0).

## Addendum 310 (m297): why 3D stayed 1x outside levels on the user's PC (bosses, menus, results, cut-scenes)

Found: native3d.cpp n3d_render_art set the art geometry (gGeoXk = 340/256, gGeoX0) for its render and meant to put it back, but the reset
had ended up inside the line's comment, so it never ran. After the first Colors stage frame every later plain render kept the art
geometry: 3D drawn 1.33x wide and shifted. All two-screen hi-res frames (menus, results, cut-scenes, boss screens via screen_hires) are
made by matching the plain render against the DS picture, so the match failed and those screens stayed at the DS's 1x 3D for the rest of
the session. In this workspace's tests the game was booted straight into menus / bosses (no stage first), so the bug never showed; on the
user's PC every session that had visited a level had it. Fixed (reset after the render).
Also: held-art frames (arenas / opening) skip the DS-pair hi-res matching (it was done and thrown away); diagnostics file wide/diag3d.txt
(each session, at most 600 lines: held-art results and failures with traceback, DS-pair matching results and scores, the arena draw
items every 120 frames) for the case it still shows 1x on the user's PC.

## Addendum 311 (m298): the real cause of the 1x 3D in Colors bosses / opening / results (user's diag3d.txt)

The user's diag3d.txt (m297) showed every boss / opening frame going through the art hi-res path ('hi', 1360 x 768 at 4x) - yet it looked
1x. Dumping the inputs (SR_N3FULL_SAVE=dir: the list rendered alone at full resolution, the art mask, the under-picture) showed: the
full-resolution render was sharp, but the art 3D mask was EMPTY. GPU2D_Soft's art pass marked a pixel as 3D when its layer flag byte was
0x40; melonDS flags 3D pixels 0x41 (3D | BG0 bit), so the test never matched (since m294). n3d_hires lays the hi-res 3D only where the
mask is set, so every art hi-res frame was just the 1x picture scaled up. My earlier checks looked at 2x frames, where the difference is
small; the 4x dump made it plain.
Fixed: flag & 0x90 = sprite (0), else flag & 0x40 = 3D (1), else BG / backdrop (2). And (m298) the under-picture is now the art line drawn
again with the 3D layer empty (worker exports it after the line flags: u8 has + 192 x 340 RGB; workerlib art tuple (rgb, lines, mask,
und)), and the mask reaches one cell past the 1x silhouette where a BG is on top, so the 3D's own edges show, not the 1x outline.
Squeezed menu screens with 3D (results screen) take the same path for this frame (no hold). A screen without art in those layouts keeps
its 256 width. SR_ARTUND_OFF=1: old under-picture.

## Addendum 312 (m299): 3D resolution default 4x when the setting is missing

The user's m298 diag3d.txt read 'scale 1' and their settings.json had no 'native3d' key (a fresh folder: the package carries no
settings.json): the 3D resolution defaulted to Off, so everything (stages too) ran the DS's 1x 3D - the m298 fix could not show.
A missing 'native3d' (or a missing / unreadable settings.json) now means 4x; 0 (Off) only when chosen in F1 > '3D resolution'. The F1
menu shows the default the same way. (The workspace's own wide/settings.json sets native3d 0 so the test runs stay at 1x.)

## Addendum 313 (m300): menus' sides filled (act card, results), boss results screen

User (m298, 4x on, sharp now): the results screen after the boss had one screen blank white; the level results' extended space looked
distorted with improper scrolling; check the act card ('ARE YOU READY' with the white 3D Sonic) for distortion.
1. Art screens no longer leave the DS's text BGs at 256 columns with black sides on menus (the act card's blue card, the results'
   cityscape and banners stood over black): full-screen text BGs (coverage >= 0.85) continue past the DS's columns on every art screen
   and the backdrop too; a BG whose X scroll has not changed for 30 frames (and whose map holds only the screen's picture) is mirrored
   about the DS's screen edges (no seam, no repeat); a scrolling BG wraps as the DS's tilemap does (so its sides scroll with it).
   SR_ART_NOEXT=1: the m294 black sides on menus. (Boss arenas as m295.)
2. After a Colors boss, the results run without the capture scheme; the arena path kept showing the last held (white flash) picture for
   the screen engine A no longer drew. The held arena pictures are used only while hdr[30] bit 18 (engine A in VRAM display) is set;
   afterwards the frames take the menus' path (DS-pair hi-res for the 3D screen) after 8 frames.
Checked: act card (both screens blue to the edges, the white Sonic in proportion), Tropical Resort Act 1 results reached with
SR_COL_TP (x 26150 y 40, the goal) - cityscape and banners to the edges, Sonic's screen at full-resolution 3D. Boss results not reached here.

## Addendum 314 (m301): the art 3D mask was STILL almost empty (3D flag byte 0x40 | alpha); BG sides wrap, never mirror

User (m300 video, 4x on): boss, intro Wisps and results 3D still blocky; the star background must not be mirrored.
Found by dumping the mask (SR_N3FULL_SAVE): all zeros in the intro and nearly so in the boss. melonDS's 3D pixels carry 0x40 | their
alpha (0x41 .. 0x5F) in the layer flag byte. m298 tested 'flag & 0x90' (sprite) first, and opaque 3D (0x5F) has bit 0x10 set, so nearly
every 3D pixel counted as a sprite: the hi-res frame was the 1x picture again (only low-alpha 3D pixels passed - why m298 looked right
in a few spots). Now: (flag & 0xC0) == 0x40 -> 3D; else flag & 0x90 -> sprite; else a BG behind the 3D layer (priority above BG0's, or
equal with a higher number) or the backdrop -> 2; a BG in front of the 3D -> 0. The hi-res 3D is laid over the under-picture (line drawn
with the 3D empty) wherever the mask is not 0 - no 1x silhouette anywhere. Checked at 4x: intro Wisp / Sonic edges and the Tropical
Resort boss crisp (dumps), floor and HUD as before.
Sides of art screens: a 512-wide map whose right page holds only the scroll slice wraps at its used width (as the map repeats when it
scrolls), a 256-wide map wraps as the DS does; the m299 / m295 mirroring is removed (it scrolled the wrong way at the sides).

## Addendum 315 (m302): Colors menus as the DS's own screens; results 3D at full resolution; 3D resolution default 1x again

User (m301: bosses now right): (1) default 3D resolution back to 1x for distribution; (2) results screen still low-res and its extended
score view broken; (3) menus should be the native DS design scaled 1:1 (square pixels) up to 4x - no extended / repeated BGs, no
squeezed-together screens with wide bars; (4) Rush Adventure final boss end: 3D skybox wrong (video; not reproduced, no state).
1. settings.json without 'native3d' means Off (1x) again (m299 reverted); F1 '3D resolution' raises it.
2. Colors menus (title, planet / act select, act card, results, dialog screens): the two DS screens as they are, 256 x 192 each, side by
   side (or stacked) at one uniform scale filling the window - the art-width menu screens (m294-m300) and the m292 340-wide stretch are
   off (SR_COL_MENU_ART=1: back on). Boss arenas and the capture-drawn opening keep their art-width screens.
3. Results 3D (Sonic on the act-clear screen) stayed 1x: the m249 layer export marked no 3D pixel while the screen is brightened
   (BLDY / master brightness - the whitened Sonic), and the old matching fails there. The worker now classifies the 3D marker as
   brightened / darkened by y/16 (mask 2+y / 20+y); screen_hires_lay picks the screen's main factor, matches the candidate list against the
   brightened render, and passes those pixels through the recolour lookup (bit 1) at full resolution. Checked at 4x on Tropical Resort 1's
   results: Sonic sharp, colours as on the DS.
   Also: the stage art path's 'no under picture' error line on fading frames is gone (those frames keep the 3D in the 1x mix as intended).

## Addendum 316 (m303): Colors Super - no rectangular hole in translucent 3D; idle second screens dropped in Rush 1 / Rush Adventure cut-scenes

User (videos 3bd1c22c, 730b5c3b): a rectangular gap of varying size in Super Sonic's boost streak and the Wisp light burst (translucent 3D);
Rush 1 cut-scenes with the grey Sonic / Blaze plate (spinning icons) and Rush Adventure cut-scenes with the brown bird-emblem screen should
show the cut-scene's screen alone; RA final boss end skybox: the original DS art (dropped); RA dash fireballs (see below).
1. The Addendum 65 shield rule dropped every translucent 3D pixel in a box around the player (-64..+64 x, -72..+56 y) while Super, minus
   the silhouette: in Colors that cut the boost streak and Wisp effects. Colors has no shields: nothing is dropped there now (the Addendum
   111 opaque-silhouette fix stays). SR_COL_SUPERDROP=1: old rule. Reproduced at 4x in an Xvfb GL window (Tropical Resort 1 Super boost):
   the streak now runs into the aura as on the DS.
2. _skip_panel (m296) also recognises Rush 1's grey plate (black screen, grey-only band in rows 50-118) and Rush Adventure's brown emblem
   screen (>= 97 % one dark brown, low spread, also while fading); both games then show the cut-scene's screen alone (same 20-frame hold
   in non-stage scenes). SR_SOLO_PLATE_OFF / SR_SOLO_BIRD_OFF: off. Checked on the user's frames (screenshot / video stills).
3. RA dash fireballs (task 24): measured, not changed. The fire trail behind Blaze / Burning Blaze is the game's own: the widescreen view and
   a separate plain DS instance show the same flames frame for frame where they overlap, and a stock-ROM-id worker from the same state matches
   the patched one. The DS camera leads the runner, so most of the trail is normally off-screen; the wide view shows all of it.
4. RA final boss end (task 26): the user's state reproduces the scene; it matches the DS (user confirmed the art is original). No change.
Debug: SR_IMGDUMP=frames (the composed DS pair -> /tmp/img_N.png); SR_SCRDUMP path may contain NNN (frame number).
Gate unchanged (Rush 1 x9/y20, Colors x7/y0).

## Addendum 317 (m304): Rush 1 Dead Line boss (Sonic vs Blaze / Blaze vs Sonic): Super model on the player, not the rival

User: in the rival fight, Super / Burning made the player invincible but the RIVAL changed model and colours. srFindRO looked for the first
model file in RAM matching any of the four Rush Super blobs (Sonic, Blaze, and their easy-mode models); in the rival fight both characters'
files are loaded and the rival's came first. Rush 1 now only accepts the blobs of the current character (u8 0x022C4560: 0 Sonic, 1 Blaze).
Checked: Sonic vs Blaze (jump 100:20:0) -> Super Sonic, Blaze stays purple (old: Burning Blaze, Sonic blue); Blaze vs Sonic (100:20:1)
-> Burning Blaze, Sonic stays blue; Leaf Storm 1 Super Sonic as before. SR_R1_SUPER_ANYMODEL=1: old search. Gate unchanged. Worker changed.

## Addendum 318 (m305): Rush 1 Dead Line rival fight - Super ends when the mid-fight exchange starts

User: after the 7th hit the dialogue exchange starts, the player's colours go back to normal but the Super model stays (before the final
head-on rush). The only Super exit there was the 'timer stopped 30 frames without a Start pause' rule, which came late (and can be held off
if the exchange is taken for a pause). Now, in Dead Line's boss act (zone byte 6, act 2) with the boss status HP (0x02369AC8) at 1 of >= 2,
the level timer standing 2 frames ends Super at once (no pause test). Checked with SR_R1_BOSSKILL: Sonic vs Blaze, Super off and stock
model back at the exchange's first frames (f1251 / model f1255; was f1279); Blaze vs Sonic the same (f2049). SR_R1_RIVALKEEP=1: off.
Gate unchanged. Worker changed.

## Addendum 319 (m306): Rush 1 Dead Line rival exchange - Super ends without the white end pulse

User (m305): the model now swaps back at the 7th hit, but Sonic stays white / pale instead of blue. Super's normal end (m280/m281) ramps
the Super colours up to white over 4 frames, restores, then fades a white pulse back to the stock colours over 16 frames, writing both
the VRAM palette slots and the game's RAM palette copies. At the rival exchange the game stops its usual per-frame palette handling
(the hit, then the dialogue: m304's 'colours back to default' came from the game reloading them there), so a white-blended copy can be
the one it keeps. The rival-exchange exit now restores at once: no end ramp, no end pulse (gSuperQuiet, set only by the m305 rule;
SR_R1_RIVALPULSE=1: with the pulse). Log: 'SUPERFLASH quiet end' and the restore on the same frame (Sonic f1251, Blaze f2049).
Not reproduced here: in the harness the white did not stay (the exchange was reached with SR_R1_BOSSKILL, HP preset to 1, not through
the 7th hit). Test aid: SR_R1_BOSSKILL_HP=N sets the boss HP to N once (the arena collider only lands hits at 1 in this fight).
Gate unchanged. Worker changed.

## Addendum 320 (m307): Super palettes left in texture-palette VRAM (Rush 1 Dead Line duel: pale / wrong-coloured Blaze or Sonic)

User (m306, state 85299dc1 during the exchange before the duel): Blaze still pale after the de-transformation. Reproduced from the state:
Blaze tan / whitish in the pre-duel stand-off, normal again only after a lost duel's restart. Texture-palette VRAM dumps (new debug
SR_TEXPALDUMP=frames -> /tmp/tpal_N.bin: 128 KB palettes + main RAM) showed all five Burning Blaze palettes (sr_super_blz.bin copies) still
in the player's slots (0xD0-0x14F) while the game's RAM copies held the stock ones: this fight does not upload the player's palettes again
every frame as stages do, so a Super palette left in VRAM at the end stays until the scene reloads (here the 7th-hit timing left them).
Fix: the post-Super sweep window (600 frames after Super / a state load) now also scans texture-palette VRAM every 4 frames for each Super
palette copy of the game's blobs (>= 16 bytes, not one flat colour, not identical to the stock palette) and writes the stock (file) palette
there. From the user's state: 5 palettes fixed on the first scan, Blaze purple in the stand-off and the duel. Normal Super ends (Leaf Storm,
SR_R1_SUPEROFF) and the harness rival exit find nothing to fix. SR_SUPER_NOVRAMSWEEP=1: off; SR_VSWLOG=1: log each fix. Gate unchanged.

## Addendum 321 (m308): Colors 'Widescreen bosses' (F2) - every boss arena in 16:9

User: full widescreen for the Colors bosses, both screens visible (no screen swap), restore the F2 'Widescreen bosses' toggle. Two options
offered: (1) zoom out to one continuous view, (2) keep the two screens and extend each sideways. Measured first (Tropical Resort, every
arena): each frame the game submits the WHOLE arena (~960 polygons, clip x up to +-9), so 3D past the DS edges exists; but the two screens
are two different cameras (a 4x4 fit of one screen's clip coordinates to the other's needs a depth term: different eye positions, ~1 px
residual), so one continuous view cannot reproduce either screen and would shrink Sonic. Chosen: (2), each screen's own camera with a
wider field of view - exact, same 3D path as m295-m301, both screens stay playable.

- Core (GPU_Soft / GPU2D_Soft / TraceOracle): the art screens have a width per frame, TraceOracle::ArtW: 340, or ArtWBoss (worker: 684 =
  16:9 for two stacked 192-row screens; SR_WIDEBOSS_W) while a Colors boss arena captures (engine A in VRAM display). 3 passes of 256
  columns; world centred (EX = (AW-340)/2 extra art columns each side: sprites, affine BGs, the reference points); text BGs 1:1 centred
  (MG = (AW-256)/2). HUD: priority-0 plain-sprite groups AND affine sprites (the Colors HUD is pa = 340 affine sprites) inside the DS HUD
  bands, joined into clusters (vertical overlap, gap <= 24 px: Eggman icon + bar, the Wisp row), move by -EX when the cluster starts in the
  left 64 columns, else +EX: rings / gauge / lives to the left edge, timer and boss bar to the right. Wide arenas also continue every text
  BG (not only full-screen ones). Buffers sized 768.
- Worker: ArtWBoss from cheat bit 128 + a 'boss' stage tag; the art block carries a u16 width. The old multi-worker 16:9 arenas
  (Addendum 108, colBossNow / ClipXPx) only with SR_COL_BOSSWIDE now.
- Compositor: _held_art renders each screen's own 3D list at the art width (render_art ax0 = -EX), scale = what the window shows (3x at
  1920 wide: the same pixel count as a 340-wide screen at 4x; SR_WIDEBOSS_FULLSCALE). scr2_layout fits the widest screen (684 x 384 fills
  16:9). Touch maps the wide bottom screen's middle 340 columns.
- Arena backgrounds (user's sheets: every boss BG tiles at its map width): the BG maps stream into VRAM (the DS holds only its slice; past
  it the map is empty or old columns: Planet Wisp's 264-px repeat, Starlight Carnival's green backdrop). _arena_bg: the game's own full
  picture bg/zNboss.bbg (ROM, decoded once; 1024x256 / 512x512 / 1024x512 = the sheets) is located under the DS columns each frame
  (grayscale TM_CCOEFF_NORMED in a window around the last place + velocity, quarter-scale search when lost, >= 0.85, 20-frame hold),
  per-row gain / offset fitted on the DS columns (horizon fog, fades) and laid into every non-sprite side pixel. ~3.5 ms on this sandbox
  CPU. When it cannot place the picture the core's used-width repeat (m301) stays. Only for wide screens.
- Pause: the arena stops capturing; while a pause panel shows (sprites in the screen middle) and the stills are the arena's scene, the
  last wide pictures stay up with the panel laid over them (unsqueezed, at its art place). Otherwise (fades, results) the m307 route.
- F2: 'Widescreen bosses' (Colors), on by default, remembered in settings.json (col_wideboss); SR_WIDEBOSS_OFF.

Checked: all eight arenas (Tropical Resort, Sweet Mountain, Starlight Carnival, Planet Wisp, Aquarium Park, Asteroid Coaster, Terminal
Velocity, Nega-Mother Wisp) at 2x hi-res; direct-GL window under Xvfb (fills 16:9, HUD in the corners); pause + continue. A/B vs m307
(baseline build from the m307 sources): option off = identical DS frames and hi-res arena screens (Tropical Resort, Planet Wisp); option on =
identical DS frames (no emulation change); Colors Tropical Resort 1 identical (DS + hi-res). Gate: Rush 1 9/20, Colors 7/0 (Rush
Adventure gate needs a state; its paths are untouched). Not reached in the harness: a boss defeat -> results with the option on (route
unchanged: held pictures only while capturing). Terminal Velocity shows the shaft's near wall at the far right (real geometry).
Worker + melonDS core + compositor changed.

## Addendum 322 (m309): m308 fixes - no OpenCV in the bundled Python (1x arenas, rainbow sides, crash on pause / death)

User (m308): (1) the arena 3D fell back to low resolution with 4x on; (2) the widened bottom screen showed a mesh of rainbow pixels, not
scenery; (3) pausing a boss crashed; (4) dying in a pit on the Zone 5 boss crashed. One cause: m308's arena code (_arena_bg, _wide_pause)
imported cv2 - the bundled Windows Python has numpy / scipy only (the Linux harness has OpenCV, so the tests passed). In the hi-res path
the ImportError was caught: no hi-res picture, the 1x art picture shown instead (1), and at 1x the wide sides are the DS edge columns
stretched (2: the rainbow streaks). _wide_pause runs on every arena frame without capture - pause AND the death fade / respawn - and
was not guarded: the ImportError ended the game (3, 4).
Fixes: _NPCV - the five cv2 calls in numpy (block-mean resize, nearest resize, grayscale, normalised template match by scipy.fft float32
with integral-image variance, minMaxLoc, saturating convert); checked against OpenCV on the arena data (same argmax, 3e-6 max NCC diff),
1.2 ms per match. Wide arena screens render their 3D at any 3D resolution, Off (1x) included (m308 needed scale > 1, so at 1x the wide
screens were always the stretched picture). A wide screen whose 3D render fails shows black sides, never stretched columns; after 30
failures, or with no 3D renderer at all, the worker is not asked to widen. _wide_pause is guarded (an error turns it off for the session:
the m307 pause view).
Tested with cv2 blocked (PYTHONPATH stub raising ImportError): Tropical Resort at 1x (wide scenery) and 4x (3x render for a 1920 window,
hi-res), pause + continue at 4x (no crash, panel over the wide arena), ROM background fill in Sweet Mountain / Starlight Carnival / Planet
Wisp. Not reproduced: a pit death on the Zone 5 boss (the scripted runs never fell off the bridge); it takes the same no-capture path as
pause. Compositor only.

## Addendum 323 (m310): boss pause at 60 fps; menus stay the DS screens (checked); results-screen 3D needs user states

User (m309): resolution boost works, arenas 60 fps at 4x. (1) Pausing a boss halves the frame rate. (2) Menus: keep the aspect ratio and
1:1 pixels as in the user's screenshot (Tails panel + Tropical Resort map), no extensions. (3) The end-of-act / end-of-boss score results:
the left screen's Sonic / Wisps do not scale like the other 3D.
(1) _wide_pause did all its work every paused frame: thumbnails of 12 stored arena screens, the sprite layer, ~9 MB of hi-res copies and
the panel paste (~31-37 ms on this sandbox). Now: the patched pictures are reused while the stills do not change (0.12 ms median), stored
screens carry their thumbnails, a panel change patches only its rectangle on one working copy per pause (~9 ms while the panel slides in).
(2) Measured first: the map is NOT squeezed - the DS draws it as a 192 x 192 picture with black bars (round planet); in the user's
screenshot both screens are at one scale (~5.0 window px per DS px), the DS's own look. Tried and kept as a test switch only
(SR_COL_MENU_UNSQ=1): unsqueezing squeezed menu screens to the centre 256 art columns (core ArtPlainDS: plain sprites / text at their DS
place; per-screen count of squeezed pixels past the DS columns, art tuple [4]; 3D extent from the list) - screens laid out in the 340-column
space (the Tails panel's medals / digits / portrait) get cut or would overlap, so menus stay as m309 (A/B: boot -> menus -> map identical).
(3) Not reproduced: the act goal could not be reached by script or teleport here (teleports past ~x 25000 kill Sonic: camera zone), and a
16,000-frame Super Sonic run did not beat the Tropical Resort boss. m299 notes the boss results show engine A's captured still (no live 3D
list), the likely reason they stay 1x. Asked the user for F5 states at both results screens.
Core: ArtOvf / ArtOvfLine, ArtPlainReq / ArtPlainDS / ArtBossTag (inactive by default); worker art block + u32 overflow per screen.
A/B vs m307: boss with the option off, Tropical Resort 1 (DS + hi-res), boot -> menus -> map: identical. Worker + core + compositor changed.

## Addendum 324 (m311): boss results screen - Sonic / Wisps at full resolution (user state, Tropical Resort boss results)

User (state 7754c0b7 quick.mst, results after the first boss): make the results render cleanly at the 3D scale. Found: the top screen is
engine A's live 3D (462 polygons: Sonic, the Wisps, light rays, city), brightened as a whole (BLDY +4: the white mist) over a star BG;
the worker's exact layers (lay: under-picture + mask, every pixel '3D under brightness 4') are exported. But a boss tag sends the frame
through the two-screen boss path, whose hi-res came only from screen_hires (matching the render against the finished screen): the
brightened / blended pixels did not match and stayed 1x - jagged DS-pixel outline on Sonic, blocky Wisps and mist. Now that path uses
screen_hires_lay first for Colors frames without capture (results / anything after the arena), the matching path as fallback; arenas
(capture) and Rush Adventure unchanged. Checked with the state: harness hi-res and the direct-GL window (clean outline, the Wisps' own
texels crisp); cv2 blocked. A/B vs m307: boss with the option off, Tropical Resort 1 identical. SR_TWO_LAY_OFF=1: old. Compositor only.

## Addendum 325 (m312): Rush 1 Burning Blaze needs the Super Forms cheat AND (Unlock Emeralds or all 7 Sol Emeralds)

User: Burning Blaze must not turn on unless (1) Super Forms + Unlock Emeralds are on, or (2) Super Forms is on and Blaze's save has all 7
Sol Emeralds. Old rule (Addendum 36 / 94): Super Forms cheat OR the current character's 7 emeralds - so the cheat alone gave Burning Blaze
with no Sol Emeralds, and a full set gave it with no cheat. Blaze now: (cheats & 8) && ((cheats & 16) || Blaze record byte 3 (RAM
0x022C46E7) & 0x7F == 0x7F). Sonic unchanged. SR_R1_BLAZE_ANYSUPER=1: old rule. Debug SR_EMLOG=1 (emerald bytes on each B press).
Checked by a real boot with the user's save (file loaded: Blaze record 7F; the harness Level Select jump starts a blank record, so it cannot
test this): Super Forms only + 7/7 -> on; no cheat + 7/7 -> off; Super Forms + 6/7 (poked 3F) -> off; both cheats + 6/7 -> on.
Script tools/harness/r1blaze.txt (Start x3, Gameplay, Blaze, then A / B pairs). Worker only.

## Addendum 326 (m313): Rush Adventure opening - a screen flickering to the other screen's shot; RA high-speed ground effects measured

User (video, opening cut-scene, side-by-side layout): one screen showed its own shot and the other screen's shot on alternate frames.
Reproduced in the harness (opening frames ~360-575, bottom screen at 2x; identical in m307, so older than this round). Cause: the menu /
cut-scene path takes each screen's hi-res from the worker's exact layers (screen_hires_lay); which exported 3D list a screen shows was picked
once and then kept for 120 frames. In this cut-scene the two screens are drawn on alternate frames (capture), so the kept list was the right
one only every other frame: the other frames drew the top screen's 3D (sky) into the bottom. Now the kept list is scored against the
screen's live-3D pixels every frame (same test as the pick; renders cached), and when its score falls below 0.6 x its score at the pick,
the pick is made again at once. (A fixed 0.8 floor re-picked every frame on Colors' whitened boss results, ~0.7 throughout, and drew a
slightly different list: not shipped.) Checked: opening frames 540-600 every frame at 2x - no alternation on either screen (was 75
alternating frames); hi-res opening 0-1500 differs from m312 only in the flicker frames (now the screen's own shot); Colors boss results
(user state st_res) and Rush 1 boot -> menus -> zone map byte-identical to m312; gate R1 9/20, Colors 7/0. SR_LAY_KEEP_OLD=1: old.

RA ground effects at high speed (user state, Plant Kingdom 1, Super Sonic / Burning Blaze floating at top speed without boosting), measured
again: per-frame sprite count DS = worker OAM = drawn; positions and the per-frame alternation (white puff / blue arc on alternate frames,
the game's own) match the plain DS in d-frame crops, at 2x / 4x and in the direct-GL window, with the X2 clock on and off (same timer at the
same frame, no lag). No doubling found; the 'junk' look is the game's alternating effect sprites at 60 fps. Compositor only (worker = m312).

## Addendum 327 (m314): Super models built from the player's own ROM (none shipped); release packages without game material

User: the Super models must come from the game's own assets in the public build. Until now wide/supermodels/*.bin (made once by
tools/supermodel/build_super.py / build_r1col.py from ROM files) were shipped in both packages. Now no blob ships: on a game's first start
workerlib (before the worker starts) runs tools/supermodel/gen.py (packaged as wide/supergen): extract.py reads the inputs from that ROM
(Rush Adventure: narc/player_lz7.narc son / blz / plycom, extra/ex.bb entries 3 / 4 (ex_son / ex_blz models) and entry 1's NARC (ex_son /
ex_blz animations); Rush: mod/son, blz, e_son, e_blz, son_easy, blz_easy, narc/player_lz7.narc son.nsbca, narc/extra_act_lz7.narc
ex_ply_ca.nsbca; Colors: narc/player_lz7.narc son / plycom, narc/player_ex_lz7.narc son_ex), the build scripts run in a child Python in a
temporary folder, and the blobs are moved into wide/supermodels only when the whole build succeeded (a failure is logged, the game runs
with the old recoloured forms, retried next start). build_r1col.py builds each game's part only when its inputs are there. Time: ~2-5 s
per game, first start only. Checked: blobs built from the user's three ROMs are byte-identical to the shipped ones (all 7); Rush Adventure
Super run (user state, Super cheat, cv2 blocked) with an empty model folder: built at start, frames identical to the shipped blobs.
Release source zip: also without tools/tests/base (game frame captures), examples/boss_16x9_frames.png and tools/tests/sra_midgame.sav;
.gitignore added (ROMs, saves, built Super models, logs, settings). SR_SUPERMODEL_NOGEN=1: no build at start. Compositor-side only.
Still from the game in both packages: wide/pause_banner.npy (55 x 100 px template of Rush 1's PAUSE banner, used to detect the pause).

## Addendum 328 (m315): fades to white stutter fixed; F1 'Language' (US / European ROMs); 'Restart Required' notes; RA tutorial / Colors special stage findings

Fades (user: stutter / slowdown on fades to white between scenes, Rush Adventure and Colors). Measured on the RA opening fade (frames
1318-1348) and Colors boot: the menu / cut-scene hi-res path (screen_hires_lay) brightens the 3D with an uploaded colour lookup per master
brightness level. The two screens fade at different levels, so the one lookup slot was rebuilt twice every frame (46 rebuilds in one fade,
69 in Colors' boot), each a per-pixel colour function over 262,144 entries (~7 ms here, two per frame). Now: native3d.set_lut_chan builds
the lookup from a 256-entry channel table by broadcasting (0.3 ms) and keeps every built level (cache <= 48), so each level is built once per
run; tables checked identical to the old ones for all 32 levels (SR_LUT_SLOW=1: old). Also from m313: the per-frame check of the kept list
rendered the list at full 3D scale (a 4x render + readback per screen per frame, ~a third of the fade's compose time in the profile); it now
renders at 1x and compares with the list's 1x score at the pick (SR_LAY_KEEPFULL=1: old). Checked: RA opening flicker still none (frames
540-600 every frame, both screens); Colors boss results identical; gate unchanged (R1 9/20, Colors 7/0).

F1 'Language' (user): shown for US (E) and European (P) ROMs; English / Français / Deutsch / Italiano / Español = DS firmware language
1-5 (settings.json 'lang', SR_LANG for the workers; wideworker sets the firmware user settings' language bits before boot and updates the
checksums). Checked on the user's US Rush Adventure: the character select reads 'Sélectionne un personnage' (2) / 'Seleccionar personaje'
(5). Languages a ROM lacks fall back to its default. 'Restart Required' in small orange text under 3D resolution, Display path and Language
(the '(next start)' labels dropped). Windows worker rebuilt (only the language lines changed).

RA tutorial (user: Sonic's palette looks wrong; no state - reproduced with the level select, z1t index 2): the plain DS draws the 3D with
anti-aliasing + edge marking (DISP3DCNT 0xB9): the outline pixels are blended about half with what lies behind, so thin limbs keep their
peach. In the wide view every 3D pixel is opaque (1x worker layer: alpha 31 only) and the hi-res renderer draws the outline solid and scale
px thick: arms / chest / muzzle read navy. Same in Plant Kingdom (not tutorial-only). A DS-style edge AA in the hi-res final pass was
tried (edge mixed half with the pixel behind it / the 2D under it) - it matches the DS rule but changes every model's outline in all three
games, so it is NOT in this build (native3d.cpp = m314); left for the user to decide. Also seen: in the tutorial an empty copy of Tails'
dialog box sits mid-view (Addendum 118 left-over).

Touch off-centre (user: special stages; the mouse hit the right spot in earlier builds; side-by-side, right screen; state: Rush 1 special
stage): my m308 regression in inputs.mouse_to_touch. The Colors wide-arena range (-768 <= frame_w < -340) was tested before the side-by-side
code -512, which it contains, so the right (touch) screen of every side-by-side screen (special stages, menus, cut-scenes, all games) was
mapped as an arena: the right screen's centre gave DS x 224 instead of 128. -512 is tested first again. Checked in the direct-GL window
(Xvfb) on the user's state: right screen centre / quarter / three-quarter / corner -> x 128 / 64 / 192 / (255, 191); the other frame codes map
as before. SR_TOUCHLOG='x,y;x,y' (debug): touch geometry and the DS points for those window points every 30 frames.

## Addendum 329 (m316): GitHub issue 2 (Colors "collision broken"): the port was built on a zoom-out patched Colors ROM

The user's scol.nds (CRC32 350da0bc) is NOT the retail game (US retail: 316d9769, 64 MiB). Against the main RAM in the reporter's state (retail):
37 changed places in the ARM9 program, a code block over the wireless error strings at 0x020FCDAC-0x020FD2D0 and jumps to it from the main
program and overlays 0, 1, 8, 13, 16, 19, 20, 21, 23. The patch zooms stages out: BG2 / BG3 pa 340 instead of 256, sprites, HUD and 3D scaled by
256/340 (0x021203DC = 0x1540, retail 0x1000). Everything here called "the DS squeezes the world" (Addenda 90, 263, 305 ...) is that patch. On
retail the terrain was drawn right, but sprites and 3D were spread 1.33x about the view: Sonic inside walls, springs inside the brickwork.
Physics were never wrong: hook-free run, our worker and retail give the same positions frame by frame (Tropical Resort 1: 895, loop 5335).
The loop at x ~5700 / y ~440: its exit is down through the pink floor in the original game too.

Fix: wideworker gColPa (340 / 256) read from the engine A BG2 / BG3 pa in stages, used by the 3D shift and the kept-sprite step; hdr[29] bit 31 =
1:1. wideplay sets XK = 1.0 then (the Rush / Rush Adventure path: 683 x 384 view, no art-resolution renderer needed), HUD zones / layout for
the original HUD (_col_zones, _col_layout), gauge and lives told apart as connected pieces, lives icon rows past the DS edge erased.
SR_COL_PA=256/340 forces the scale, SR_COL_RETAILHUD_OFF=1 the old HUD layout.
Test ROM (never ship): the patch undone in a copy of the user's ROM from the reporter's RAM (main program, overlays 0-2; the other overlays keep it).
Checked: Tropical Resort 1, Sweet Mountain 1, Planet Wisp 1 and the reporter's state on it; user's ROM byte-identical to m315 (104 frames).
Open: bosses, special stages, map on a real retail ROM. The sandbox needs moderngl, else Colors runs a fallback whose captures hide this.
Debug: SR_COL_PLOG, SR_COL_VEL, SR_COL_PALOG (dev builds only).

### Addendum 329, second part (m316 final): clean US and Japanese ROMs are the targets

User sent the clean US ROM (316d9769) and the Japanese one (a2b72d02, BXSJ). The patched ROM (350da0bc) is no longer supported (its scale is
still recognised: RAM word 0x020127EC = 0x1C54, original 0x1555). That patch is an anamorphic one: besides the stages it squeezes sprites,
fonts, menu tiles and layouts to 3/4 width (16 data files: ayk/tkdm*, bb/*, bg/dmcmn_*, fnt/*, narc/act_com*).
- Hook audit: no address used by the worker holds a word the patch changed (all overlays compared).
- Arenas: the core's art pass had 340 built in and the compositor learned the scale only in a stage, so a boss started first was drawn 1.33x too
  wide. Now one value from boot: gColPa -> TraceOracle::ArtWW (core), _WW() (wideplay), inputs.COL_WW (touch). Default 256.
- Japanese ROM: same program with constant shifts (0 below 0x020374EC, -4 below 0x020FCAD8, -0x20 above; ov19 / ov20 = menus have -0x44 / -0x1C
  islands, not hooked). JA() wraps every address constant of wideworker.cpp (new constants: write the US address inside JA()); JBL() for BL words;
  workerlib sets SR_ROM_JP from the header. Data differing: sound, movies, title, logo, staff roll. F1 Language: Japanese added, 'lang_jp'.
- Final Boss (Extra), Super Sonic grey-green (user state 0d19758a): m307's sweep of left-over Super palettes also hit the game's own
  Super Sonic (player_ex). gOwnSuper: no sweeps in the three final battles; no F2 Super on top there; states saved with the wrong colours are repaired.
- Arena side fill: sprites left out of the match (Starlight Carnival boss after a retry: green bars), rows at the picture's wrap keep their
  own mean (Sweet Mountain boss: thin line). Arena clock is a group of its own (Aquarium Park boss: moved with the 'Down + B' hint).
Checked: 21 stages / bosses x 600 frames US vs JP: same pictures (two frames differ by the game's afterimage, Terminal Velocity by one frame of timing);
title, menus, world / act map, tutorial, title cards, act clear, special stage 1 entry on both; Super Sonic, arena pause, 'Widescreen bosses' off;
Rush 1 / Rush Adventure pixel-identical to m315 (84 pictures); gate R1 9/20, Colors 4/0 (gate.sh uses the clean ROM now). Not run: the Windows exe itself.
