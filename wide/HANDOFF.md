# Rush Trilogy Handoff - SonicRushWide (Rush Widescreen Trilogy), build m316

The only developer note. Full change history: `ADDENDUM_36.md` in the source zip (one addendum per build; m316 = Addendum 329).

## What it is
The Rush Widescreen Trilogy: one widescreen (16:9) wrapper for all three games of the DS "Rush" trilogy - Sonic Rush (ASC), Sonic Rush Adventure
(A3Y, "SRA") and Sonic Colors DS (BXS). The project and its packages are named SonicRushWide; this note covers all three games.
- `wide/wideworker.cpp`: patched melonDS. One emulator runs the game with hooks that widen object/sprite ranges, capture every sprite
  the game builds (the "P2" capture, past the DS's 128-sprite limit), swap in the Super models (`srSuperTick`) and export per frame:
  header, layers, sprite list (`hdr[30]&8` block), 3D list.
- `wide/wideplay.py`: compositor (Python). Terrain/backdrops from the ROM, sprites from the worker's list (`native2d.py`), 3D by the native
  GPU renderer (`native/native3d.cpp`), HUD moved to the view corners, water lines, fades, menus as the DS screens.
- `wide/gpucomp.py`, `native/srfast.c`: GPU / C helpers. `launcher.py`: game picker. `supermodels/`: Super model blobs.

## Standing rules from the user
- Remove DS limits; never work around them (no guards that hide/delete objects).
- Use only assets from the games themselves: no new art or assets.
- Do not break what works ("STOP BREAKING THINGS"): A/B test old vs new on the same inputs before shipping.
- Only the user's own ROMs, saves and F5 states (conversation attachments). Reproduce yourself before asking for states.
- No subagents. Concise updates; work through testing without mid-round progress reports; send a build only when it has fixes.
- The user plays at 16:9, 1920x1080, 3D resolution 4x, direct OpenGL, vsync on.
- Every build: two zips in `/home/claude/proj/out` (`SonicRushWide_win_mNNN.zip`, `SonicRushWide_src_mNNN.zip`), one addendum entry,
  `BUILD = 'mNNN'` in wideplay.py, and this file updated (no new per-build handoff files).

## Build
- Linux core: `cmake -S melonDS -B melonDS/buildjit -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=ON -DENABLE_OGLRENDERER=OFF
  -DENABLE_LTO_RELEASE=OFF; make -C melonDS/buildjit -j8 core`.
- Linux worker (from `src/melonDS`): `g++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -DJIT_ENABLED -std=gnu++17 -fPIC -fwrapv
  -Wno-invalid-offsetof -Isrc -Ibuildjit/src -Isrc/teakra/include ../wide/wideworker.cpp ../wide/platform_stubs.cpp -o wideworker
  buildjit/src/libcore.a buildjit/src/teakra/src/libteakra.a -lpthread`.
- Windows (from `src`): `bash wide/windows/build_windows_zig_jit.sh /home/claude/proj/winoutNNN` (needs llvm-mingw in /opt with
  /opt/zigmingw/bin/x86_64-w64-mingw32-{clang,clang++,ar,ranlib,windres} wrappers; GitHub release mstorsjo/llvm-mingw 20250114 ucrt).
- Package: `cp -a pkg/mPREV pkg/mNNN`; copy wideplay.py / native2d.py / other changed .py into `SonicRushWide/wide`, `wideworker.exe`
  into `SonicRushWide/bin`, `SonicRushWide.exe` to the top; zip `SonicRushWide`. Source zip: copy the previous one and `zip` the changed
  files in. The win build carries no dev scripts, tools or old notes (m213 cleanup) - keep it that way.

## Test harness (`wide/tools/harness`, copy to /home/claude/runs; ROMs/saves in runs/user: sr, sra, scol .nds/.sav)
- `run.sh ROM SAV OUT JUMP FRAMES EVERY [wideplay args]` (env SCRIPT, FROM, WDIR = another wideplay dir, TMO). PNG frames in OUT.
- Jumps: Rush `100:IDX:CHAR`, Colors `100:IDX`, SRA `450:IDX:CHAR` + `SR_SRA_JUMP=1` (IDX 1 = Plant Kingdom act 2, z12). The jump skips
  the act intro; to see it boot normally (Rush 1: runs/r1nav.txt reaches Leaf Storm 1's card at ~f1370; Colors: cnav.txt).
- States: `SR_STATE_DIR=<dir with quick.mst> --load-state-at 30`. Scripts: `frame KEYS` lines (r l u d A B X Y S L R, `T x,y` touch).
  Super: srasup.txt / hold2.txt / csup.txt (A then B with >= 50 rings). `--cheats rings,lives`.
- `sheet.py DIR OUT step first count cols` for contact sheets; plain-DS reference with `--check`.
- m243-m245 additions: `--save-state-at N` (with `SR_STATE_DIR`) writes `quick.mst` at frame N; `--load-state-at 30` restarts `cur_f` at 0. `SR_NATIVE_SCALE=4` = the user's 3D scale.
  The harness PNGs of menus / cut-scenes are only the 1x DS pair (256x384): an A/B on them says nothing about the 4x hi-res pixels. `SR_HIRES_SAVE=dir SR_HIRES_EVERY=n` dumps the joined hi-res
  output (`uNNNNN.png`, 1024x1536 at 4x, top screen above the bottom, BGR channel order); compare with the 1x frames of a run at the same script (DS truth). `SR_SCREENLOG=1` logs each accepted
  screen (`SCREENHI tag list match show`), `SR_SCRLOG=1` every match score. `_shT` section marks only move when `_SECT['on']` (F3 or `SR_SECT=1`): without it 'masks' in a debug print
  is the time since the start of `_screen_hires`.
- Rush 1 Extra Zone (the final chapter): `tools/harness/r1_charselect_extra.txt` (Start, Gameplay, right x2 = EXTRA), `r1_extra_skip.txt` (Start / A: skips the cut-scenes, reaches the boss near
  frame 1,800), `r1_extra_full.txt` (A only, every cut-scene; the boss `z93` starts near frame 15,100; 4x run about 30 min on one core), `r1_extra_Aonly.txt` (A only, for a state loaded at 12040).
  Extra Zone tag is `h18 & 0xFFFF == 0x208`; Level Select index 23 is Zone 8's boss (`0x207`), not the final boss.
- Sandbox notes: a fresh sandbox had 1 CPU / 3 GB (core build ~8 min at `-j2`; start long jobs with `setsid nohup ... < /dev/null &`, plain `&` jobs die with the call). `pip install cmake`
  works. `pkill -f` / `pgrep -f` match your own shell's command line: use a bracket pattern (`[w]ideplay.py`). `/bin/sh` here has no `time` builtin and no `<( )`.
- Sprite anchoring metric: `SR_ENTLOG=file.pkl` run, then count static objects that step 1-2 px and come back (m212: Rush 1 7/23,
  Colors 8/2, SRA 4/1 of ~2-20k samples; before m212 Rush 1 was 1286/466).

## Key mechanisms (where to look first)
- Colors wide arenas (m308): core TraceOracle::ArtW / ArtWBoss (art width per frame, ARTMAXW 768), ArtScanline (EX / MG offsets, HUD
  clusters), worker sets ArtWBoss (cheat bit 128 + 'boss' tag) and sends a u16 width in the art block; compositor _held_art (render_art
  ax0 = -EX, scale from the window), _arena_bg (ROM picture placement), _wide_pause; native3d.scr2_layout fits the widest screen.
  wide/TraceOracle.h is a copy of melonDS/src/TraceOracle.h that wideworker.cpp includes first: keep them identical.
- Sprite list (worker `p2End`, export before the `hdr[30]&8` block): entry = x, y, OAM a0-a2, pad (sort bucket | virtual palette << 8),
  mgr (bits 0-7 engine, 0x100 screen-fixed, 0x200 own affine params, 0x1000 view-stamped (internal), 16-31 sprite object id), aff[4].
  m212 anchoring: world entries are stored as screen + the view of their emulated frame and converted at export with the view the level
  is drawn with (Rush 1 / Colors that frame, SRA one frame back). HUD-rule entries in the DS HUD zones are not stamped (m213), nor (Colors) sprites within 32 px of the player, which move
  with the 3D player (boost aura; m214, gPlyE / SR_P2_PLYR). Screen-wide rows of equal tiles (cloud bank, water lines) are
  snapped to one grid and kept in screen terms at export (m215; entries carry cvx/cvy = their build view, not exported; P2OUT = 28 bytes).
  A marker entry (mgr 0xFFFF0C00) carries the list's view; `native2d.read_block` strips it. Off: SR_P2_NOVIEWFIX.
- HUD: `hud_both` finds the HUD in the DS picture (HUD-rule pixels in HUD_ZONES); `solo_no_hud` removes its copy at the DS place; the
  corner drawing is at the end of `compose_view`. SRA: `sra_hud_ids` rebuilds the HUD from the list when the HUD is past 128 sprites.
  Colors: HUD pieces move whole by centroid (m211).
- Rush 1 act intro card: full compose path with one emulator (m213); `r1_card` fast path only with SR_R1_SOLOFAST.
- Water: level water row from hdr[23] (SRA) / hdr[23] >> 16 (Rush 1); underwater palette not from fades (m205).
- Super models (`srSuperTick`): swap only while the timer runs and the render object is ours (m206); material record buffer moved when
  the Super model has more materials (m208, fixed Burning Blaze death crash). Any hook reading game objects must use `mo9` / `MOff`
  (objects can live in extended RAM; Colors object heap is there by default).
- Colors title card 3D: no view shift while [0x021200AC] != 0 and engine A BG2/BG3 are off (m210, m214: the flag stays set through "GO").
- Perf: `F3` writes wide/perf_log.txt. With the direct GL window the renderer presents on its own context, so `n3.fetch` includes the
  wait for the previous vsync'd present - stage frames at 16-17 ms are normal.

## Status for the next chat (after m316)
- m316: READ ADDENDUM 329 FIRST (both parts). Colors targets are the clean US (BXSE 316d9769) and Japanese (BXSJ a2b72d02) ROMs; the zoom-out patched
  one used up to m315 is dropped. DS screen = 256 world columns (1:1). Every address constant in wideworker.cpp goes through JA() (US address inside).
  Super Sonic in the three final battles belongs to the game: never swept or replaced (gOwnSuper).
- m315: fade stutter fixed (cached per-level brightness lookups; 1x kept-list check), F1 Language (US/EU ROMs, firmware language) and
  'Restart Required' notes; side-by-side touch fixed (m308 regression: -512 fell in the arena range). Open: RA tutorial
  'palette' = DS edge anti-aliasing not reproduced (outline solid; a hi-res AA pass was tried and held back, Addendum 328) + an empty
  duplicate of Tails' dialog box mid-view in the tutorial.
- m314 (release): no Super model blobs ship; built from the player's ROM at first start (tools/supermodel/gen.py + extract.py, packaged as
  wide/supergen; byte-identical to the old blobs). Release source zip leaves out test frame captures / example frames / the test save.
  Package step for the win build: copy tools/supermodel/{romfs,extract,gen,nsbmd,ankles,floatanim,retarget,rest,vtx,build_super,
  build_r1col}.py into SonicRushWide/wide/supergen and keep wide/supermodels empty. Open: wide/pause_banner.npy is a template cut from
  Rush 1's PAUSE banner (game pixels) - could be built from the ROM too if the user wants.
- m313: RA opening screen flicker fixed (screen_hires_lay re-checks its kept 3D list every frame; SR_LAY_KEEP_OLD). RA high-speed ground
  effects measured again with the user's state: no doubling (see Addendum 326) - if the user still sees it, ask for a short video.
  GitHub: README.md (repo front page) in the source zip. wide/posters (box art, not from the ROMs) stay by the user's decision.
- m312: Rush 1 Burning Blaze = Super Forms cheat AND (Unlock Emeralds or Blaze's 7 Sol Emeralds); Sonic unchanged (cheat OR 7 emeralds).
  Test emerald rules with a real boot (tools/harness/r1blaze.txt): the Level Select jump leaves the save record blank.
- m311: boss results hi-res via the exact layers (user state). m310: boss pause at full speed; menus = the DS screens (user's screenshot
  is the target; unsqueeze is a test switch). OPEN: end-of-ACT results not checked with a state (no state yet; it already takes the
  menu path with the exact layers). User states: runs/st_res (boss results).
- m309: m308's crash on pause / death and 1x arenas came from importing cv2 (NOT in the bundled Windows Python: numpy / scipy only).
  RULE: no new Python packages; test with cv2 blocked (PYTHONPATH=/home/claude/nocv, a cv2.py stub raising ImportError).
- NEW m308, awaiting user check: Colors 'Widescreen bosses' (F2, on by default, settings.json col_wideboss). Each arena screen at 684 x 192
  art px (16:9 stacked), its own camera's 3D widened (the game submits the whole arena every frame), HUD moved to the view edges in the core's
  art pass, arena BG sides from the ROM's bg/zNboss.bbg (streaming maps), pause keeps the wide view. Ask: speed at 4x on the user's PC
  (arena screens render at 3x for a 1920 window), any arena whose sides look wrong (SR_ABGLOG), the results transition after a boss.
- Done and user-confirmed: Colors bosses render 3D at native high resolution (m301); RA final boss end screen is the DS's own art (no change).
- Fixed in m304/m305, awaiting user check: Rush 1 Dead Line rival fight - Super model on the player (was the rival); Super ends when the mid-fight exchange starts; m306 removed the white end pulse there; m307 found the real cause of the pale colours with the user's state (Super palettes left in VRAM) and sweeps them back.
- Fixed in m303, awaiting user check: Colors Super boost streak / Wisp burst rectangular gap; Rush 1 grey Sonic/Blaze plate and RA brown
  bird-emblem cut-scene screens dropped (cut-scene screen shown alone).
- Measured in m303, no change: RA Blaze / Burning Blaze dash fire trail matches the plain DS frame for frame (the wide view shows the part
  the DS camera leaves off-screen). If the user still sees doubled spawns, ask for a state plus a real-DS / plain-emulator recording.
- Done m308: the widescreen boss view (option 2 of the user's two: two screens, each widened; option 1 - one zoomed-out view - is not
  exact: the two screens are different cameras, see Addendum 321).
- Defaults: 3D resolution Off (1x) for distribution; Colors menus are the native DS screens at one uniform 1:1 scale (no extension / mirroring).
- No copyrighted game assets in the distributed build.

## Open / watch items
- m308 (Addendum 321): Colors widescreen bosses. Option off = m307 pixel for pixel (A/B). Not reached in the harness: boss defeat ->
  results with the option on. Terminal Velocity shows its shaft's near wall at the far right (real geometry). Pause panel found as the
  sprites in the screen middle while the stills match the arena.
- m224 (user confirmed): Rush 1 Super makes the player damage routines 0x023492F0 / 0x0234E984 return (boss attacks that skip the
  invincibility timer; Zone 8 wires / bombs fixed). Rush Adventure: worker hdr[30] bit 7 = player present, bits 8-15 = scene, used by
  `_sra_boss_ok` (stale boss tag in the menus: confirmed it also fixed the other back-out cases); boss sky matcher reworked (Haunted
  Ship slowdown confirmed fixed).
- m225: boss panorama prefetched on a thread (`_sky_prefetch`), full sky search progressive over frames on a blurred panorama.
- m226: HUD scan of every act (SR_HUDSCAN). HUD mask kept to the measured layout (`hud_layout.npz`, keys ASC / BXS / A3Y and *_core;
  rebuild it from a new scan if the HUD rules change), the engine without the HUD's core drops its mask, tile-box sweep only next to
  the HUD, Rush 1 gauge sweep entries (0x2B40 tile 83) not drawn. hud_layout.npz must ship next to wideplay.py.
- m227: A/B scan of every level vs m223 (Addendum 240). classify(display=False) for the 2x clock; Zone 8 race HUD zone `_z8_zones`.
- m228: stress A/B (Addendum 241). Rush 1 gauge effects (0x2B40 palette 1) = HUD by their boxes; Zone 8 lap list bottom-left.
- m229: boss stress (Addendum 242). z6boss sky is 8 x 8 px (keep the search safe for tiny panoramas); SRA arena scenes 10/11/13/14/17.
- m230: Colors boss white freeze after the results (Addendum 243). In boss arenas the player pointer stays set after the boss; cheat / Super writes now need a used heap block at P and a running (or paused) level timer. SR_COL_POKE1=frame:addr=val:size one-shot debug pokes (gauge 0x0216d948 = 10 at ~f880 ends the Sweet Mountain boss quickly: harness repro `100:5`, cheats super,boost,...).
- m231: Rush 1 boss pause panel with 3D resolution > 1x (Addendum 244): paused arena frames are full resolution too; the panel is a separate BGRA image in the window draw list (comp._bpanel). SR_BPANEL_OLD=1: old. Debug: SR_WIN_SCRIPT=1 (window with a script; under xvfb-run with SDL_VIDEO_X11_FORCE_EGL=1 the direct GL window works), SR_DESCLOG / SR_DESCSHOT=frame (direct-GL draw list).
- m251 (Addendum 264): Colors Super ring guard on the scatter routine entry 0x02147558 (call-site hook in a JIT block never fired); LCD persistence for alternating cut-scene frames (Rush 1 fly-up flicker); Colors default back to Unsqueezed; water line (Tropical Resort pool) needs a user state.
- m252 (Addendum 265): Colors HUD in the Unsqueezed view drawn as an unstretched overlay after the crop / stretch (was widened 340/256 with uneven pixel columns); water line dropped (did not come back).
- m253 (Addendum 266): Colors flower group managers (0x021860DC) get the spawn/visibility widening on their self-delete margin (flowers outlived the manager: invisible, lockable); Rush 1 zone map 3D: the m249 layer path now accepts lists by a per-pixel blend fit (map dome blends the 2D under the 3D; the exact test always failed -> old matching, stray pixels).
- m254 (Addendum 267): Rush 1 shared sprite-graphics records (acquire 0x02068434 / release 0x020683E4) and 3D texture/palette records (0x02068358 / 0x020682F0) checked against the allocators' run tables: records that outlived a pool reset (Super death on the Altitude Limit glider section) are cleared instead of handing their VRAM to new objects (broken fan tiles).
- m255 (Addendum 268): the m254 stale-record check in Rush Adventure (acquire 0x02073C0C / release 0x02073C4C) and Colors (0x0202E6F4 / 0x0202E734); stage SR_HIRES_SAVE frames saved in RGB.
- m256 (Addendum 269): ITCM guard - a stray write of <= 64 bytes into the first 1 KB of ITCM (Colors' VBlank handler at 0x01FF8000) after 300 stable frames is put back (user freeze: Planet Wisp 2 rocket, 16 orange colours over the handler); debug SR_ITCMWATCH / SR_ITCMPOKE / SR_DTCMDUMP / SR_A7LOG.
- m307 (Addendum 320): Super palettes left in texture-palette VRAM after Super (Dead Line duel: pale Blaze / Sonic, user state 85299dc1) are swept back to the stock palettes for 600 frames after Super. Worker changed.
- m306 (Addendum 319): Rush 1 Dead Line rival exchange - Super ends with an instant restore (no white end ramp / pulse) so the stock colours come back. Worker changed.
- m305 (Addendum 318): Rush 1 Dead Line rival fight - Super ends at once when the exchange after the 7th hit starts (boss HP 1 + timer stopped). Worker changed.
- m304 (Addendum 317): Rush 1 Dead Line rival fight - the Super model swap went to the rival (first model file found); now only the current character's model (0x022C4560). Worker changed.
- m303 (Addendum 316): Colors Super no longer cuts a rectangle out of translucent 3D near Sonic (boost streak, Wisp bursts); Rush 1 grey Sonic/Blaze plate and RA brown emblem screen in cut-scenes -> cut-scene screen alone; RA fireball trail and final-boss end art verified as the game's own (no change).
- m302 (Addendum 315): Colors menus = native DS screens, uniform scale (art-width menus: SR_COL_MENU_ART=1); results 3D hi-res under brightness (lay mask 2+y / 20+y + LUT); native3d default Off again. Open: RA final boss end skybox (needs state).
- m301 (Addendum 314): REAL art 3D mask fix: 3D flag byte is 0x40|alpha (0x41-0x5F); opaque 3D has bit 0x10 so m298 classed it as sprite. Mask: 3D / BG behind 3D / backdrop -> hi-res 3D over the no-3D under-picture. Sides wrap (no mirroring).
- m300 (Addendum 313): art screens fill their sides on menus too (full-screen text BGs continue: still ones mirrored, scrolling ones wrap; backdrop kept; SR_ART_NOEXT=1 old); boss results no longer show a held white screen (held pictures only while capturing). Colors results test: SR_COL_TP=f:26150:40 on 100:0.
- m299 (Addendum 312): settings.json without 'native3d' now means 4x 3D (was Off: a fresh folder ran 1x 3D everywhere). Dev wide/settings.json has native3d 0 for tests.
- m298 (Addendum 311): Colors art 3D mask was empty since m294 (3D flag byte is 0x41, test was == 0x40): bosses / opening / results showed 1x 3D scaled up. Fixed; under-picture without 3D exported; mask reaches past the 1x outline. SR_N3FULL_SAVE debug.
- m297 (Addendum 310): n3d_render_art never reset the art geometry (reset inside a comment): after any Colors stage, all plain 3D renders were 1.33x wide, so menu / results / cut-scene / boss hi-res matching failed (1x 3D). Fixed. wide/diag3d.txt = per-session 3D path diagnostics.
- m296 (Addendum 309): Rush 1 skip-panel cut-scenes shown as the cut-scene screen alone (_skip_panel); Rush Adventure Extra boss (scene 17) always two screens; Colors opening / arenas: held per-screen art pictures (_held_art), arena 3D read back (texture path showed 1x for the user), 8-frame layout hold. Test window: runs/runx.sh (Xvfb + EGL direct GL) + SR_GLSHOT.
- m295 (Addendum 308): Colors boss arenas per screen at full resolution in art geometry (this frame's own 3D list, no matching: no flicker), sides mirrored; menus / arenas fill the window at one square-pixel scale (side by side touches the sides). Worker + native3d changed.
- m294 (Addendum 307): every Colors screen at art scale: menus / two-screen scenes from art-width screens the worker draws (sprites and affine BGs 1:1, text BGs not extended), one whole-number scale for all menus (side by side or stacked); boss arenas stacked with full-resolution 3D stretched to art width and 1:1 2D over it. Open: Colors boost streak gap / flash tops, Rush Adventure dash fireballs. Worker + melonDS core changed.
- m293 (Addendum 306): Colors stages: the art renderer replaces the DS-shaped pipeline (one 3D render in art geometry, one 2D pass + readback, no DS-shaped mix / hires / 3D readback); Super no longer falls back to the stretched view; "As on DS" removed.
- m292 (Addendum 305): Colors stages drawn at the art's own resolution (640 x 360 view, whole-pixel scale; terrain, backdrop, sprites with the DS squeeze taken out, HUD from its own entries, 3D in art geometry); boss arenas' squeezed screens shown at 340 x 192. Worker + native3d + srfast rebuilt.
- m291 (Addendum 304): Colors: water line kept while the surface is in view (the game lists it only for its own DS screen); HUD held over the game's HUD-less glitch frames and their junk tile stacks dropped; Unsqueezed HUD drawn at a whole-pixel scale, twice the old size (SR_COL_HUDSCALE). Player only.
- m290 (Addendum 303): Plant Kingdom 2 woven roots: water-line pieces no longer jump to debris positions when Super Sonic breaks the roots (p2Post hides big 'moves' of strip-object pieces; SR_P2_POSTBIGOLD restores). Worker only.
- m289 (Addendum 302): super-transformation sound rendered at runtime from the user's sr.nds / sra.nds (sdat_render.py + bundled ndspy, cached in <rom folder>/cache); the shipped recording is removed; Colors plays it too. Player only.
- m288 (Addendum 301): hitch every 30 frames in all games = the Super palette sweeps scanning all RAM (15-35 ms); now only for 600 frames after Super / pulse / load, 256 KB per frame. Colors sprite stability measured (only camera back-and-forth swings show 1-2 px). Worker only.
- m287 (Addendum 300): Plant Kingdom 2 root debris stuck at the DS edge = p2Post took the game parking a piece off-screen as a move; such jumps (> 64 px to an off-DS place) now hide the entry. Worker only.
- m286 (Addendum 299): a state load drops the Super swap record (Super after loading a state showed stock colours / textures); Rush Adventure 32 x 32 box sprites left out anywhere, neighbour exemption only when surrounded on >= 3 sides. Worker + compositor.
- m285 (Addendum 298): white Sonic = Unlimited Time held the timer the invincibility flash / boost pulse read (Rush Adventure + Rush 1: those reads get the running timer); Rush Adventure / Colors boss Super model no longer swapped out when the boss stops the timer (only a Start pause); box sprites more than half off the DS screen left out. Worker + compositor.
- m284 (Addendum 297): Rush Adventure cheats dead after reloads / respawns = the player task in a pool slot past the old scan end 0x02140400; scans now run to 0x02144800 (kSraTaskEnd). Worker only.
- m283 (Addendum 296): launcher restyled: trilogy logo top-left, Exo 2 italic type with navy outlines, slanted panels, logo gradient on the selection (wide/fonts, wide/posters/logo.png). Launcher only.
- m282 (Addendum 295): the ramp to white starts with the transformation sound (RAM copies of the stock palettes, the roll ball included) and holds white until the swap; srFindRO looks every 2 frames while a transformation waits (Rush 1 swap ~30 frames sooner). Worker only.
- m281 (Addendum 294): the pulse ramps up to white over 4 frames before the swap (stock colours, slots + RAM copies) and before the end restore (Super colours); m223 palette sweep waits for the Super model to be out. Worker only.
- m280 (Addendum 293): transformation flash in all three games: the Super / Burning model starts white and fades to its colours (17 frames); at a real end the stock colours start white and fade back. Palette slots + the RAM copies the game uploads, only where they hold our colours. Worker only.
- m279 (Addendum 292): Plant Kingdom 2 flicker / sprites vanishing at the end of the act = m203 parked-sprite rule measured the game camera; while the view stood still and the game camera drifted it dropped real off-screen objects. Now measures the view (SR_PARK_GAMECAM=1: old). Compositor only.
- m278 (Addendum 291): Plant Kingdom black boxes = a vine object's 32 x 32 sprite (bead on a solid square) the game puts in OAM only off its DS screen; the wide view drew it. Compositor leaves out sprites entirely off their DS screen whose cell is a solid box with no transparent pixel, unless a same-palette piece touches it (SR_BOXSPR_OFF). Compositor only.
- m277 (Addendum 290): all Rush Adventure acts stress-tested (new SR_VPTESTLO=n keeps slot 15 a real owner's): object code passes virtual palette numbers cut to a byte to the game's release / adjust, which index their tables with them (slot 15's colours, other palettes, slot 15's owner freed). Virtual numbers re-spaced (low byte never 0x0F), release / adjust recognise byte-cut numbers and never let the game index with them (SR_VPTRUNC_OLD). 0 mismatches in all 28 act / character runs. Worker changed.
- m276 (Addendum 289): later Rush Adventure stages checked: the slot-15 bug happened in z42 (fixed by m275: 0 mismatches), the underwater sprite palette change is heavy in z72 (m275 redraw active). Handoff retitled. No code change.
- m275 (Addendum 288): (1) slot 15 kept a virtual palette's colours after a load through it (owner drew wrong): put back from the game's faded copy for 8 frames (SR_VPFIX15_OFF). (2) Underwater sprites drew with above-water colours: GPU capture keeps the sprite palette at line 191 + the change line, sprite block carries them (pal2), compositor redraws the rows below the water line with them (SR_OBJPAL2_OFF). Core + worker + compositor changed; sprite block format +1028 bytes. Debug: SR_PALCHK, SR_OBJPALLINE.
- m274 (Addendum 287): no old Super colour masks where the Super model is used (all games): a Super frame without the model in place (activation gap, strip, failed swap) is composed as non-Super once the model was drawn in that stage for that character, or for 120 frames while a model file is loaded (worker hdr[31] bit 1). Elsewhere the masks stay as fallback. SR_SUPER_MASKFALLBACK=1: old. Worker + compositor changed.
- m273 (Addendum 286): Rush 1 Dead Line Super hunt: the blue flying robot was drawn gold by m193's aura-object step (Rush 1 capture has no object IDs and the robot shares the aura's OBJ palette slot): Rush 1 now matches only semi-transparent entries by palette (SR_AURA_R1ANY=1: old). Found, not fixed: spike balls green / yellow (not the 2D step, not 3D); a green double of Sonic (polygon ID 33 partial model sampling the Super atlas with the original UVs). Cannons fine; boxes not reached. Compositor changed.
- m272 (Addendum 285): Rush Adventure "cheats stop after a respawn" not reproduced (39 scripted deaths on m271 and m270 lives handling: flags constant, player re-found, rings / timer / Super back each time). Always-on CHEATWD watchdog lines in wide/logs/worker_+0.log (flag change; player lost or rings off 2 s in a stage after the player was seen, with the task scan). SR_SRACHK=N status. Worker changed.
- m271 (Addendum 284): Colors far-background junk: the mod's virtual sprite palette slots (0x10F + 16 k) reached the Spana enemy's palette animation, which queues 0x05000200 / 0x05000600 + slot * 32 unmasked -> palette mirror = BG bank 15 of both screens. The transfer queue (0x02053B80) is hooked: copies into a virtual slot go into that virtual palette and the queued copy becomes a no-op; virtual numbers re-spaced (s & 2 never set) so A and B addresses decode to one slot. SRA: lives read as a byte (Super survived deaths), SRA / Colors lives cheat holds through the respawn. SR_VPQUEUE_OFF / SR_SRA_LIVES32 / SR_LIVES_OLDHOLD: old. Worker changed.
- m270 (Addendum 283): Colors random freezes (zone 2 act 2, all cheats, wisp): the cheat / Super writes into the player (rings +0x6F6, boost +0x654, hurt timer +0x6FA, Super attack mods +0x5xx) were gated on a live player block only in boss arenas (m230). In stages [0x02120850] keeps pointing at the freed player for 3 frames on every death / respawn (measured: block 'FR', merged 0xA10) and the old code wrote into it. Now in stages too: 'UD' block 0x700..0x4000 with the player routine 0x0201BE24 at +0xFC (COLSTALE log); the Super attack mods are switched off at the pair check itself as soon as the player is gone (COLATKGUARD); the Super ring restore only into the live player. SR_COL_STAGEGATE_OFF / SR_COL_ATKGUARD_OFF: old. Worker changed.
- m269 (Addendum 282): Rush 1 act-clear tally flag = bytes 2 / 1 AND the results task (0x0207D19C = 0x022A87A0) only: the story cut-scenes run in DispCnt mode 5 and move the bytes, so m267's 'turned on during the stage' was true when the next act began (user state 537f6110, Blaze, Huge Crisis 1: sprites 2x again). All 28 acts (14 x Sonic / Blaze) from Level Select: flag never on in play; tallies still 2x. SR_R1_TALLY267=1: m267 / m268 rule. Colors zone 2 freeze state b61b297e: saved after the crash (ARM9 already halted: Thumb-mode return into ARM code at 0x0202E0A8, the stack's return address overwritten); cause not found yet, needs a state from before the freeze. Worker changed.
- m268 (Addendum 281): m267 verified with real act clears (SR_R1_TP=frame:x:y teleports the player to the goal): on the user's path the tally never edges the bytes, so the tally now also counts while the game's task word 0x0207D19C = 0x022A87A0 (the results task, all tallies seen); 2x tally on the story path and from Level Select (Sonic / Blaze), normal sprites in play and in the next act. Worker changed.
- m267 (Addendum 280): Rush 1 sprites wrong after Level Select -> zone beaten -> story cut-scenes -> next act: the act-clear tally flag (hdr[30] bit 6: 0x0207D1D8 == 2 and 0x0207D1AF == 1) stayed on through the whole act, so the compositor drew the sprite layer as the 2x tally (objects scaled / moved). The flag now counts only when those bytes turn 2 / 1 during the stage (seen otherwise after the stage start or a state load). SR_R1_TALLY201=1: old test. Worker changed.
- m266 (Addendum 279): Rush 1 boss finishes are testable in the harness without F5 states: SR_R1_BOSSKILL=frame (worker, test only) sets the boss HP (0x02369AC8) to 1 and gives the player's colliders an arena-sized box; tools/harness/bossmx.sh runs every zone boss x Sonic / Blaze x Super on / off through the kill, cut-scenes (A every 40 frames) and score card (bmxsum.py: summary; look at the frames). m266 result: 20 / 28 reach the post-boss flow (plus 10 / 10 with Start skipping, bossskip.txt), no freeze, no heap / ITCM repair; not finished by the tool: Mirage Road boss (all 4), Altitude Limit without Super (2), Zone 7 index 20 (rival fight, 4).
- m265 (Addendum 278): freezes from heap damage, universal guards (all three games): every NitroSDK expanded heap ('EXPH', scanned every 120 frames and after a state load) has its free / used lists checked each frame; a block header broken while both neighbours still link to it (same damage on two checks in a row) is rebuilt, a broken link relinked (HEAPGUARD log). ITCM guard (m256) now in every game (IRQ vector / table entry in ITCM), 60 stable frames, re-armed after a state load. Cause in the user state (Rush 1 Altitude Limit boss): a 10th G3D material record (0x38 bytes) written past a 9-material record buffer over the next free block header -> data abort / pointer into ITCM 0x1C (IRQ storm). Super model: the material record buffer is now always moved to ours (also for extra render objects, the same frame they get the Super model). Switches SR_HEAPGUARD_OFF, SR_HEAPGUARDLOG, SR_ITCMGUARD_M256, SR_SUPER_REC264. Worker changed.
- m264 (Addendum 277): Rush 1 Huge Crisis steam blast (overlay function 0x0231A824, both acts) places its two sprite records from the real per-engine cameras, not through 0x0206B768: view camera substituted at 0x0231A87C / 0x0231A890 (column back under its nozzle). Worker changed (Windows exe rebuilt). SR_R1_STEAM_OLD=1: old.
- m263 (Addendum 276): Rush 1 engine-B-only stand-ins also dropped on the 3D screen's rows (Leaf Storm vine single again; Water Palace pole kept).
- m262 (Addendum 275): Super transformation sound - Rush 1 SE_Item (Rush Adventure has the same sequence as SE_Item_on; Colors has none): wide/sfx/super_item.wav mixed into the audio when Super starts in a stage (Rush 1 / Rush Adventure). SR_SUPER_SFX=0 off.
- m261 (Addendum 274): Rush 1 engine-B-only sprites dropped only where 3D lies (Water Palace fan poles whole again); Rush Adventure Machine Labyrinth backdrop one picture (SR_SRA_BD_ONEIMAGE); Colors water line: the list row extended across the view, the DS-screen strip copy dropped; Colors sprites converted to / drawn with the sprite list's own view and the view shift scaled 256/340 (sprite vibration). Worker changed (Windows exe rebuilt).
- m260 (Addendum 273): band scrolling also for Colors Sweet Mountain 1/2, Planet Wisp 1/2, Starlight Carnival 2 (SR_COL_BANDS); bands now DS-exact: F = the DS register each frame (unwrapped in picture widths), per-row ratio fit, one position per band synced to the DS X when shown (own drift learned), checked with SR_BDTCHK=1/2 (0 px on all band stages).
- m259 (Addendum 272): Rush 1 backdrop bands from the DS registers (bd_track: full scroll F from the lower half, each row a voted ratio of F; only Altitude Limit / Dead Line / Zone 3 have in-screen bands; m258 bd_rates removed, SR_BD_NOROWS=1 off). Rush Adventure test jump: start the title with sratitle2/3.txt, jump at 1650; palette cycling verified per stage (Coral Cave, Sky Babylon, Machine Labyrinth).
- m258 (Addendum 271): palette cycling - Rush 1 terrain on the live BG2/3 extended palette (Dead Line / Huge Crisis / Altitude Limit lights); backdrops in all games recoloured from per-pixel indices with the live standard palette (bd_live_pal); (the m258 per-band speeds were replaced in m259). Switches SR_R1_NOPALANIM / SR_NO_BDPALANIM.
- m257 (Addendum 270): Colors starts in "As on DS" (default of the view setting; a view saved by older builds is reset once, settings key colview_rev = 257).
- m250 (Addendum 263): Colors terrain at full art resolution (gpucomp art_view -> native3d n3d_set_art, hires mask bit 3; painter alpha bit 6 = terrain on top); "As on DS" default again. SR_COL_ARTOFF=1 off.
- m249 (Addendum 262): SRA vine emitters (types 122/123) exempt from the spawn widening; menu 3D from exact per-scanline layers exported by the worker (GPU_Soft.cpp extra passes, hdr[30] bit 16, screen_hires_lay -> n3d_hires on the GPU); menu VSync on; Colors scaling findings + plan (not implemented); #5/#6 checked, not reproduced.
- m248: Colors Aquarium Park 1/2 backdrop = one stacked picture, 24-row fade at the seam, no water-line split (Addendum 261). SR_COL_BDWATER=1: old split.
- m247: Huge Crisis backdrop = one stacked picture (sea over machinery, z5 in the continuous-picture list; Addendum 260). SR_R1_HC_SWAP=1: old swap.
- m246: post-boss freeze (Addendum 259): Rush 1 object heap (0x020AFF00) fragmented, 617 KB NARC alloc failed -> arena fallback -> data abort. Worker appends a 1 MB free block from extended RAM (SR_R1_POOL, before the Super area). SR_R1_NOPOOL=1 off, SR_DBG259 debug. Repro: quick_f3963f.mst, `--load-state-at 30`, idle script, ~1100 frames (STALL = bug).
- m245: the Extra Zone cut-scenes (Addendum 258). The 3D list matched the bottom 'skip' panel through its black backdrop and drew its glow / edges over it; now a screen whose coloured 3D pixels
  do not appear on it stays at the DS's 1x pixels while the other screen matches at 0.9+ (`SR_SCREEN_BOTH_OLD=1`). The m242 cleanup no longer runs on 3D scenes with a full-screen backdrop
  (`SR_SCREEN_NBR_ALL=1`). Reproduce: `tools/harness/r1_extra_full.txt` (A only, no Start), or save a state at frame 12040 and load it with `r1_extra_Aonly.txt`; `SR_HIRES_SAVE` dumps the hi-res output.
  Open: the fly-away end still differs from the DS bottom screen by 0.71 (mean); the other costs in these scenes were not separated; `native/srnbr.c` (C cleanup) is not wired in.
- m244: two m242 regressions (Addendum 257). (1) The Rush 1 final boss (Extra Zone, tag 0x208) was drawn as two DS screens: the Extra Zone never sets the camera
  target, so m242's 'a boss needs a player' rule dropped it after 30 frames; tag 0x208 is now exempt (`SR_R1_FINALPL=1` undoes that). The route is reproducible from the
  menus (character select, right x2 = Sonic & Blaze, Start / A through the cutscenes). Open: a character select after a finished final boss may carry the stale 0x208
  tag (m242's black-arena symptom would return there). (2) The m242 menu / cutscene model cleanup at 4x is batched numpy now (same pixels, ~3x faster, 8x on the worst frames).
- m243: crash in Altitude Limit 2 (user, `IndexError` in `hud_both`, `rr_[0]` of an empty row list). The m233 BANKFRONT rule can leave the
  decoration mask empty; the row range is now only set when there are rows (Addendum 256). Not reproduced on its own from the user's state
  (empty case never occurred in 3,000 Super frames); verified with a forced-empty test (m242 crashes, m243 runs). If a crash shows up
  again near this line, ask for the F5 state at that spot. Windows worker unchanged from m242.
- m242: route scan from boot (Addendum 255). Rush 1 character select drawn as a black boss arena: boss needs a player (worker
  hdr[30] bit 7; SR_R1_BOSSTAG_OLD=1). 4x menu models: blocky distortion around Sonic / Blaze cleaned (Rush 1 only; SR_SCREEN_NBR_OLD=1).
- m241: Rush 1 boost-gauge star pixels stuck mid-view (top): layout gap at DS rows 26-30 filled (Addendum 254, SR_R1_STARGAP_OLD=1).
- m240: release cleanup (Addendum 253). Memory-writing test helpers compiled out of the Windows worker (`-DSR_RELEASE`; Linux harness
  build keeps them). All SR_* switches listed in `wide/SWITCHES.md`. Long-session check: no leak, no slowdown.
- m239: all-games scan (Addendum 252). SRA act start: terrain black ~0.5 s in the fade-in (faded palette taken as the underwater one);
  fixed (SR_UWPAL_DARK_OLD=1: old). Also fixes SRA z71/z72 showing the backdrop's underwater picture at act start.
- m238 (worker): steps in rows of equal sprites (Altitude Limit beams, spike strips on rails): pieces tagged with the wrong view
  across a frame boundary take their neighbour's; off-grid pieces of a screen-terms row go with it (Addendum 251,
  SR_R1_CVFIX_OLD / SR_R1_ROWMATE_OLD=1: old). Windows worker rebuilt.
- m237: ghost pieces in the HUD corner / timer / cloud bank: objects the wide view keeps off the DS screen show on the DS at their
  wrapped OAM place, and the HUD / bank capture took them. World masks now include those wrapped places (Addendum 250, SR_R1_WRAPDUP_OLD=1).
- m236: Altitude Limit 2 laser beam missing / cut to the DS width: the cloud-bank palette finder took the beam (a row wholly below
  the DS screen) for the bank. Candidates must be on the DS screen, and a palette joining the bank's
  needs 60 frames in a row (Addendum 249, SR_R1_BANKLOW_OLD / SR_R1_BANKHYST_OLD=1: old).
- m235: Super's held timers (invincibility / infinite boost) left in the player after Super ended off-play or in a state saved while
  Super -> ~5 s of white / mauve / orange Sonic. Cleaned up (Addendum 248, SR_R1_SUPEREXIT_OLD=1: old). Windows worker rebuilt; it can
  be tested with Wine (Addendum 248).
- m234: direct OpenGL switched itself off when the window was re-made in the first second (counted as failed starts); now only a
  previous run's unfinished start counts (Addendum 247). Open: Sonic colour cycling after loading the user's Altitude Limit state.
- m233: Altitude Limit 2 scan (Addendum 246). Fixed the parachute pack copied 3x along the cloud bank (Zone 6 only, SR_R1_BANKFRONT_OLD=1:
  old). NOT scanned: Act 2 past x ~15,600 (vertical section) - ask the user for F5 states there. Test helpers (worker, Linux build only
  so far): SR_R1_NOFALL, SR_R1_POSLOG, SR_TGTELE(_P), SR_TGJUMP. run.sh: WDIR=<other wideplay dir> for A/B.
- m232: Rush 1 story-mode boss pause has a different PAUSE menu (title at DS y 66 over CONTINUE / GO BACK): the panel never showed
  (Addendum 245, `_pause_title`; SR_PAUSE_OLD=1: old). TEST BOSSES IN STORY MODE TOO (tools/harness/r1story.txt), not only via the Level Select jump. User confirmed (m232): pause panel fixed;
  the black screen after a Rush 1 boss cut-scene is also gone in play, all cheats on (never reproduced here, no code change aimed at it;
  if it returns: real boss HP u8 0x02369AC8, suspect cheat writes into the freed player as m230). New debug: SR_POKE1 (worker, Linux build only so
  far), SR_DSDUMP, N3D_WINDPY (Linux GPU-shared window tests).
- Windows build: llvm-mingw 20250114 in /opt, wrappers in /opt/zigmingw/bin (worker only needs rebuilding when wideworker.cpp changes).
- Performance options discussed with the user (not done, user chose only the arena hitch): automatic 3D scale step-down, adaptive 2x
  ARM9 clock in stages (sync risk), first-launch defaults by hardware, low-end stress test.
- RULE (m219): run tools/harness/gate.sh before every build; Rush 1 ~7/23, Colors ~10/2, SRA ~4/1. m217's parked-sprite rule broke
  this unnoticed (633/263). Never keep off-DS-window sprites in screen terms wholesale.
- Open: bars beside the Rush 1 boost gauge (user video 13:59, state b1112844, Dead Line) - not reproduced.
- m217: Rush 1 post-death Super palette restore (ramPut_ in srSuperTick restore_); Colors parked sprites in screen terms. 
- m218: Colors star = lives pip outside the worker's HUD zone (fixed). Junk scan method: SR_DRAWLOG=file.pkl, then flag entries with one
  view place for 6+ frames while the camera moves 24+ px (see Addendum 231). Keep the worker's hudLike_ zone in step with HUD_ZONES.
- m216: Rush 1 backdrops in r1_backdrop - Altitude Limit row by camera height (no DS flip), Dead Line / Water Palace town one pass
  over the level width; Colors Unsqueezed default. User to confirm in play.
- m215 sweep (Addendum 228): Rush Adventure tutorial dialog fixed; rows fix. Worker getenv() calls are cached (macro at the top of
  wideworker.cpp): an env var changed while the worker runs is not seen (none is).
- User to confirm in play: m213 Rush 1 intro (no flicker), Plant Kingdom act 2 HUD, junk HUD pieces gone; m214 Colors boost aura /
  homing effects on Sonic, Sonic after the act card. If player-attached sprites are off in Rush Adventure too, add its player to gPlyE.
- Junk HUD sprites (user, m212): cause assumed = HUD stamping (fixed m213); not reproduced in the harness - ask for a timestamp if seen.
- Dropped by the user: flame / sprite trail behind Blaze and Sonic, Burning Blaze Super colour, parked-sprite stand-still case,
  ultrawide, SRA boss spindash pose, Rush 1 results speed.
- Older user states saved with the m207 damage (c9685b78, 0cb50cb3, f0eee5d6) still crash on load: expected.

## Debug switches (env, all off by default)
SR_P2_NOVIEWFIX, SR_P2_VIEWLAG=n, SR_P2_NOVIEWMARK, SR_P2_STAMPHUD, SR_ENTLOG, SR_SRA_NOHUDIDS, SR_HUDIDLOG, SR_HUDDBG, SR_R1_SOLOFAST,
SR_R1DBG, SR_INTROLOG, SR_P2_PLYR, SR_PLYLOG, SR_CARDLOG, SR_P2_ROWWORLD, SR_P2_NEAROBJOFF, SR_BRIGHT_OLD, SR_COL_SUPER_ANYTIME, SR_SUPER_SAVEASIS, SR_SUPER_NOPALSWEEP, SR_TEXFIND, SR_BANNER_ANY, SR_R1_BDDSFLIP, SR_R1_BANKEDGE, SR_R1_Z7BDWRAP, SR_R1_Z2BDWRAP, SR_BDTLOG, SR_SUPER_NODEADPAL, SR_P2_PARKWORLD, SR_R1_SETTIMER, SR_R1_TPDY, SR_DRAWLOG, SR_RAMDUMP + SR_RAMDUMP_AT, SR_P2DUMP=f, SR_ENTDUMP=f, SR_HEAPCHK, SR_FREELOG, SR_TASKLOG, SR_SUPER_RECOLD, SR_COL_NOEXTHEAP,
SR_COL_CARD3DSHIFT, SR_COL_HUDPIXSPLIT, SR_KEEP_PARKED, SR_WSYNC_SCRCAM,
SR_R1_SUPERHURT, SR_R1_HURTLOG, SR_R1_PLLOG, SR_SRA_HITLOG, SR_SCNLOG, SR_BPLLOG, SR_SRA_BOSSTAG_OLD, SR_SKY_M223, SR_SKY_M224, SR_SKY_FULLOLD, SR_HUDSCAN, SR_HUDBOX_OLD, SR_HUD_NOLAYOUT, SR_LAYLOG, SR_R1_KEEPSWEEP, SR_R1_Z8LAPOLD, SR_R1_GAUGECOL, SR_R1_FXOLD, SR_SKYTIME, SR_RAMDUMP_EVERY. Grep the source for `getenv("SR_` / `os.environ.get('SR_` for the rest.
