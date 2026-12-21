# SonicRushWide - environment switches (generated m240)

Every `SR_*` environment variable the compositor (wideplay.py, workerlib.py, native2d.py) and the worker (wideworker.cpp) read.
None is set in normal play. Generated from the source: name, where it is read first, and the comment on that line (truncated).

Counts (m240; m242 and m244 add SR_SCREEN_NBR_OLD, SR_R1_BOSSTAG_OLD, SR_R1_FINALPL by hand): option / test switch 444, restore old behaviour 27, debug output 187, test helper (writes game memory; compiled out of the Windows release worker) 7

Not covered here: `SR_TRACE_POKE` / `SR_TRACE_POKEADD` / `SR_TRACE_POKEFROM` (memory pokes in the melonDS core's TraceOracle.cpp) - still read in
every build; they need a core rebuild to compile out.

## test helper (writes game memory; compiled out of the Windows release worker)

| switch | read in | note |
|---|---|---|
| `SR_ANTISTUCK` | wideworker.cpp:964 |  |
| `SR_COL_POKE1` | wideworker.cpp:1178 | debug (m230): one-shot pokes frame:addr=val:size,... |
| `SR_POKE1` | wideworker.cpp:1623 | debug (m232): one-shot pokes in any game, frame:addr=val:size,... |
| `SR_R1_BOSSTAG_OLD` | wideplay.py:1818 | m242: no 'a boss needs a player' rule at all (the stale-tag character select drawn as a boss arena again) |
| `SR_R1_FINALPL` | wideplay.py:1818 | m244 (user): the Extra Zone final boss is exempt from the m242 no-player rule; set: the rule applies to it too |
| `SR_R1_NOFALL` | wideworker.cpp:1496 |  |
| `SR_FLICKER_OLD` | wideplay.py | m251: no LCD-persistence hold on alternating cut-scene / menu frames |
| `SR_COL_HUDSTRETCH` | wideplay.py | m252: Colors Unsqueezed view - HUD inside the frame again (stretched 340/256 with it) |
| `SR_COL_FLWOLD` | wideworker.cpp | m253: Colors flower group managers keep the game's self-delete margin |
| `SR_R1_RECOLD` | wideworker.cpp | m254 / m255: shared-graphics records not checked for staleness (Rush 1, Rush Adventure, Colors; old behaviour) |
| `SR_R1_NOPALANIM` | wideplay.py | m258: Rush 1 terrain drawn with the ROM palette (no cycling lights) |
| `SR_NO_BDPALANIM` | wideplay.py | m258: backdrop drawn with the ROM palette (no cycling) |
| `SR_SUPER_SFX` / `SR_SUPER_SFX_VOL` / `SR_SUPER_SFX_GAMES` / `SR_SUPER_SFXLOG` | wideplay.py | m262: Super start sound off (0) / volume / games (ASC,A3Y) / log |
| `SR_R1_BONLY261` / `SR_R1_BONLYDBG` | wideplay.py | m263: m261 stand-in rule (vine doubled) / per-entry log |
| `SR_COL_STAGEGATE_OFF` / `SR_COL_ATKGUARD_OFF` / `SR_COL_STALELOG` / `SR_COL_STALEFR` | wideworker.cpp | m270: Colors cheat / Super writes in stages without the live-player check; Super attack mods without the in-frame guard; stale-player logs |
| `SR_R1_TALLY267` / `SR_TALLY_SIMCUT` | wideworker.cpp | m269: the m267 / m268 tally rule; test: after a state load act as if cut-scenes had moved the bytes |
| `SR_R1_TP=frame:x:y,...` / `SR_TALLYLOG` | wideworker.cpp | m268 test aids: Rush 1 player teleport (all four position copies); tally flag state changes |
| `SR_R1_TALLY201` | wideworker.cpp | m267: act-clear tally flag by the m201 byte test alone (stays on through an act after the story cut-scenes) |
| `SR_VPQUEUE_OFF` / `SR_VPQLOG` | wideworker.cpp | m271: Colors transfer-queue copies into a virtual palette slot go to the real palette mirror again (far-background junk) / log every redirected copy |
| `SR_SRA_LIVES32` / `SR_LIVES_OLDHOLD` | wideworker.cpp | m271: Rush Adventure lives read as the old 32-bit word (Super survives deaths, lives cheat lets deaths through) / Colors lives cheat resets its hold while the player respawns (old) |
| `SR_BGBDUMP` | wideworker.cpp | m271 debug: engine B BG VRAM + DISPCNT + BGCNT + scroll + BG palette at SR_RAMDUMP_AT |
| `SR_WWATCH=addr:len` / `SR_WWATCH_AT` | wideworker.cpp | m271 debug: write watch on any range from a frame (SR_NOJIT=1 for full coverage) |
| `SR_PCLOGAT=pc,pc..` / `SR_PCLOGREG` / `SR_PCLOGR0=lo:hi` | wideworker.cpp | m271 debug: log r0-r7, lr and 24 stack words when the ARM9 reaches pc (filter on one register's range) |
| `SR_SRACHK=N` | wideworker.cpp | m272 debug: Rush Adventure status line every N frames (player, tag, rings, cheat flags, timer, lives, player tasks) |
| `SR_AURA_R1ANY` | wideplay.py | m273: Rush 1 aura objects matched by palette alone again (opaque enemies sharing the aura palette turn gold) |
| `SR_SUPER_MASKFALLBACK` / `SR_SMGATELOG` | wideplay.py | m274: Super frames without the model in place get the old colour masks again / log the model gate |
| `SR_VPFIX15_OFF` | wideworker.cpp | m275: slot 15 not put back after a virtual palette load (its owner drew with the virtual colours) |
| `SR_OBJPAL2_OFF` / `SR_OBJPAL2LOG` | wideworker.cpp / wideplay.py | m275: sprites below a mid-frame palette change (water line) drawn with the top palettes again / log |
| `SR_PALCHK=N` / `SR_OBJPALLINE` | wideworker.cpp | m275 debug: sprite palette slot consistency every N frames / lines where the sprite palette changes |
| `SR_VPTRUNC_OLD` | wideworker.cpp | m277: byte-cut virtual palette numbers passed to the game's release / adjust again (palette corruption) |
| `SR_VPTESTLO=n` | wideworker.cpp | m277 test: only real sprite palette slots n..15 (virtual slots early, slot 15 kept real) |
| `SR_BOXSPR_OFF` / `SR_BOXSPR_ANY` / `SR_BOXSPRLOG` | wideplay.py | m278: off-screen solid-box sprites drawn again / without the same-palette neighbour rule / log |
| `SR_PIXTRACE=x:y:f` | wideplay.py | m278 debug: every full-view buffer at one pixel at each section mark |
| `SR_PARK_GAMECAM=1` | wideplay.py | m279: parked-sprite rule measures the game camera again (old behaviour) |
| `SR_ENTCOUNT=1` | wideplay.py | m279 debug: print sprite-entry counts per frame (ENTN) |
| `SR_P2ONLOG=1` | wideworker.cpp | m279 debug: log Rush Adventure sprite-capture on/off with counts |
| `SR_COL_SUPEROFF=N` | wideworker.cpp | m280 test: Colors, end Super at frame N (end pulse tests) |
| `SR_LAUNCHER_SHOT=path` | launcher.py | m283: save one launcher frame to path and quit (preview) |
| `SR_SUPER_TIMERIDLE=1` | wideworker.cpp | m285: Rush Adventure Super model swapped out when the level timer stands 8 frames (old; now only a Start pause) |
| `SR_BOXSPR_EDGEOLD=1` | wideplay.py | m285: box sprites left out only when entirely off the DS screen (old) |
| `SR_TEXPALDUMP=frame:path` | wideworker.cpp | m285 debug: texture palette VRAM at a frame |
| `SR_PEEK=addr` | wideworker.cpp | m285 debug: a RAM word before / after the Super tick and at the frame end |
| `SR_SUPERPALCHK=1` | wideworker.cpp | m285 debug: log frames where the Super palettes are not in their slots |
| `SR_BOXSPRALL=1` | wideplay.py | m285 debug: every mostly-opaque off-screen sprite (BOXALL) |
| `SR_BOXSPR_OFFONLY=1` / `SR_BOXSPR_NEAROLD=1` | wideplay.py | m286: box sprites only off the DS screen / any same-palette neighbour exempts (old rules) |
| `SR_LOAD_AGAIN=frame` | wideplay.py | m286 test: load the F5 state (again) at this frame |
| `SR_VISLOG=frame` | wideworker.cpp | m286 debug: Rush Adventure visibility-test calls (0x02073550) in one frame |
| `SR_P2_POSTPARKOLD=1` | wideworker.cpp | m287: p2Post moves an entry by any slot jump (old; now a > 64 px jump off the DS screen hides it) |
| `SR_P2MISLOG=1` | wideworker.cpp | m287 debug: builder place vs OAM place mismatches |
| `SR_SWEEP_ALWAYS=1` | wideworker.cpp | m288: the Super / whitened palette sweeps also outside the 600-frame window |
| `SR_WFTIME=ms` / `SR_STTIME=ms` | wideworker.cpp | m288 debug: worker frame time / Super tick time (log slower frames, averages) |
| `SR_SUPER_SFX_FILE=path` | wideplay.py | m289: use this wav for the super transformation sound (else rendered from sr.nds / sra.nds and cached) |
| `SR_P2_POSTBIGOLD=1` | wideworker.cpp | m290: undo the strip rule - p2Post moves water-line (strip) pieces by any amount, as before |
| `SR_P2_POSTBIG=N` | wideworker.cpp | m290: largest p2Post move (px) a strip-object piece may make before it is hidden for the frame (default 24) |
| `SR_P2_SNAPOLD=1` | wideworker.cpp | m290: p2Post compares against the slot as captured, not the end-of-frame snapshot |
| `SR_P2_SLOTREUSEOLD=1` | wideworker.cpp | m290: turn off the p2Post slot-reuse check (a slot captured twice in one list) |
| `SR_COL_WLHOLD_OLD=1` | wideplay.py | m291: Colors water line only while the game lists it (it vanished with the surface still in view) |
| `SR_COL_HUDHOLD_OLD=1` | wideplay.py | m291: no HUD hold over frames whose OAM lacks the HUD (and the stack rule's 6-entry level off) |
| `SR_COL_STACK=N` | wideplay.py | m291: entries with N or more others within 4 px, of N or more tiles, are junk (default 12) |
| `SR_COL_STACK_OLD=1` | wideplay.py | m291: junk tile stacks drawn |
| `SR_COL_HUDSCALE=X` | wideplay.py | m291: Colors HUD size (1 = old size, default 2 = Rush's size); drawn at a whole-pixel scale |
| `SR_COL_HUDPX_OLD=1` | wideplay.py | m291: Colors HUD overlay scaled with the frame (old) |
| `SR_UNSQ_SHOT_H=rows` | wideplay.py | m291 debug: SR_UNSQ_SHOT pictures at a window height (HUD placed as on screen) |
| `SR_HUDPLLOG=1` | wideplay.py | m291 debug: HUD piece placement in SR_UNSQ_SHOT |
| `SR_COLWLDBG=1` | wideplay.py | m291 debug: Colors water-line candidates per frame (WLDBG / WLALL) |
| `SR_COLJDUMP=prefix` | wideplay.py | m291 debug: entries + junk mask of frames with junk stacks (npz) |
| `SR_COL_ART=0` | wideplay.py | m292: Colors stages back to the stretched DS picture (Unsqueezed) instead of the 640x360 art-resolution view |
| `SR_ART_NOSTRIP=1` | wideplay.py | m292: water-line rows not re-laid edge to edge in art px |
| `SR_ART_NOGROUP=1` | wideplay.py | m292: plain (non-affine) sprite groups placed piece by piece |
| `SR_COL_DUALSQ_OFF=1` | wideplay.py | m292: Colors two-screen scenes at 256x192 per screen even when squeezed (bosses) |
| `SR_ARTSHOT=dir` / `SR_ARTOUT=dir` / `SR_ARTSHOT_EVERY=N` | wideplay.py | m292 debug: 1x art mix / presented 1080-row art frame every N frames |
| `SR_ARTLOG=1` / `SR_ARTTIME=1` / `SR_ARTDUMP=dir` | wideplay.py | m292 debug: art frame log, timings, sprite layer at art width |
| `SR_SQLOG=1` / `SR_AFFLOG=1` | wideplay.py | m292 debug: per-frame squeeze bits / sprite matrices |
| `SR_PROJLOG=1` | wideworker.cpp | m292 debug: 3D projection x/y ratio per frame |
| `SR_SQ=1` | wideplay.py | m293: test only - Colors stages through the old DS-shaped path ("As on DS" is no longer a setting) |
| `SR_COL_ARTSCR_OFF` | wideworker.cpp / wideplay.py | m294: no art-width screens (Colors menus / boss arenas as the DS screens) |
| `SR_ART_TXTEXT` | GPU2D_Soft.cpp / GPU_Soft.cpp | m294: let full-screen text BGs (coverage >= 0.85) continue past the DS's 256 columns on art-width screens |
| `SR_ARTCOVLOG` | GPU2D_Soft.cpp | m294 debug: text BG coverage per engine (COV) |
| `SR_ARTSWLOG` | GPU_Soft.cpp | m294 debug: art pass engine / screen / VRAM display (ARTSW) |
| `SR_ARTDBG` | wideworker.cpp | m294 debug: art export state (ARTDBG) |
| `SR_ARTSCR_DUMP=dir` | wideplay.py | m294 debug: save the art-width screens (dir/artNNNNN_s.png, every SR_ARTSHOT_EVERY frames) |
| `SR_PASSKEYS` | wideplay.py | m294 debug: the keys of the centre worker's record every 200 frames |
| `SR_COL_BOSSHI_OFF` | wideplay.py | m295: Colors boss arenas from the 1x art pictures (no full-resolution art-geometry 3D) |
| `SR_BOSSHI_SAVE=dir` | wideplay.py | m295 debug: save the read-back arena screens every 50 frames |
| `SR_ARTEXTLOG` / `SR_ARTFLAGLOG` | GPU2D_Soft.cpp | m295 debug: art pass text-BG extension / layer flags at line 50 |
| `SR_HIRESLOG` | wideplay.py | m295 debug: two-screen arena screen_hires results per frame |
| `SR_R1_SOLO_OFF` | wideplay.py | m296: Rush 1 skip-panel cut-scenes on both screens (no single-screen view) |
| `SR_SRA_EXWIDE` | wideplay.py | m296: Rush Adventure Extra boss in the 'Widescreen bosses (beta)' view too |
| `SR_COL_BOSSHI_GPU` | wideplay.py | m296: Colors arena / opening frames shown from the art texture ring (m295 path) instead of read back |
| `SR_GLSHOT=n,...` | native3d.py | m296 debug: read the direct GL window back after the n-th present (glshot_NNNNN.png) |
| `SR_ARTPRES` / `SR_SCR2LOG` | wideplay.py / native3d.py | m296 debug: art screens per frame / scr2 items |
| `SR_ARTUND_OFF` | GPU_Soft.cpp / wideplay.py | m298: no under-the-3D art picture (old: the finished 1x frame as the under-picture) |
| `SR_N3FULL_SAVE=dir` | wideplay.py | m298 debug: full-resolution render of the list, art mask and under-picture of held-art frames (every 50 frames) |
| `SR_ART_NOEXT` | GPU2D_Soft.cpp / GPU_Soft.cpp | m300: menus' art screens keep black sides (text BGs / backdrop not continued) |
| `SR_COL_MENU_ART` | wideplay.py | m302: Colors menus as art-width screens (m294-m300) instead of the DS's own screens |
| `SR_COL_SUPERDROP=1` | wideplay.py | m303: Colors, drop translucent 3D near Super Sonic again (old shield rule) |
| `SR_SOLO_PLATE_OFF` / `SR_SOLO_BIRD_OFF` | wideplay.py | m303: keep both screens in Rush 1 grey-plate / RA brown-emblem cut-scenes |
| `SR_IMGDUMP=frames` | wideplay.py | m303 debug: composed DS pair -> /tmp/img_N.png |
| `SR_R1_SUPER_ANYMODEL=1` | wideworker.cpp | m304: Rush 1 Super model search accepts either character's model (old; rival fight bug) |
| `SR_R1_RIVALKEEP=1` | wideworker.cpp | m305: keep Super through the Dead Line rival exchange (old) |
| `SR_R1_RIVALPULSE=1` | wideworker.cpp | m306: keep the white end pulse at the Dead Line rival exchange exit (old) |
| `SR_R1_BOSSKILL_HP=N` | wideworker.cpp | m306 test aid: with SR_R1_BOSSKILL, boss HP set to N once |
| `SR_SUPER_NOVRAMSWEEP=1` / `SR_VSWLOG=1` | wideworker.cpp | m307: no texture-palette VRAM sweep of leftover Super palettes / log each fix |
| `SR_TEXPALDUMP=frames` | wideworker.cpp | m307 debug: texture-palette VRAM + main RAM -> /tmp/tpal_N.bin |
| `SR_WIDEBOSS_OFF=1` | wideplay.py | m308: Colors 'Widescreen bosses' off at start (the F2 toggle; also settings.json col_wideboss) |
| `SR_WIDEBOSS_W=N` | wideworker.cpp | m308: art width of the wide arena screens (default 684 = 16:9 stacked; 340..768) |
| `SR_WIDEBOSS_HUDSTAY=1` | GPU2D_Soft.cpp | m308: wide arenas keep the HUD at its DS place (no move to the view edges) |
| `SR_WIDEBOSS_FULLSCALE=1` | wideplay.py | m308: wide arena screens at the full 3D scale (default: the scale the window shows, 3x at 1920) |
| `SR_WIDEBOSS_PAUSE_OFF=1` | wideplay.py | m308: no wide view while paused (the DS screens after 8 frames, as m307) |
| `SR_ARENA_BGFILL_OFF=1` / `SR_ABGLOG=1` | wideplay.py | m308: no ROM-picture fill of the wide arena sides / log the placement |
| `SR_ARENA_TXTPART=1` | GPU2D_Soft.cpp | m308: wide arenas continue only full-screen text BGs (m307 rule) |
| `SR_COL_MENU_UNSQ=1` | wideworker.cpp / wideplay.py / native3d.py | m310 test: Colors squeezed menu screens unsqueezed to the DS's 256 columns (off: the DS screens) |
| `SR_WPTIME=1` / `SR_WPPROF=1` | wideplay.py | m310 debug: wide pause cost per frame / profile of slow ones |
| `SR_TWO_LAY_OFF=1` | wideplay.py | m311: Colors boss results (two-screen path, no capture) by screen matching only (old) |
| `SR_R0DUMP=frame` | wideplay.py | m311 debug: the centre worker record -> /tmp/r0_N.pkl |
| `SR_R1_BLAZE_ANYSUPER=1` | wideworker.cpp | m312: Rush 1 Burning Blaze with the Super Forms cheat alone or 7 Sol Emeralds alone (old rule) |
| `SR_EMLOG=1` | wideworker.cpp | m312 debug: Rush 1 emerald bytes on each B press |
| `SR_WBHUDLOG=1` / `SR_WPLOG=1` / `SR_WPDUMP=frame` / `SR_W3D_DUMP=dir` (+`SR_W3D_FROM`) | core / wideplay.py | m308 debug: HUD items, pause check, arena 3D list + art pickles |
| `SR_SUPERLEAK=N` | wideworker.cpp | m271 debug: every N frames, look for each Super texture palette outside its own slot (log SUPERLEAK) |
| `SR_OBJTRACE` / `SR_W2DDUMP=frame:file` / `SR_PRIOLOG` / `SR_DCLOG=N` / `SR_TALLYBYTES=N` | wideplay.py / wideworker.cpp | m267 debug: sprite-layer pixels per compose section; the drawn sprite block; BG priorities; display / view state; the tally bytes |
| `SR_R1_BOSSKILL=frame` | wideworker.cpp | m266 test aid: Rush 1 boss HP 1 and arena-sized player colliders from that frame (tools/harness/bossmx.sh) |
| `SR_HEAPGUARD_OFF` / `SR_HEAPGUARDLOG` | wideworker.cpp | m265: heap header guard off / heaps found and repairs |
| `SR_ITCMGUARD_M256` | wideworker.cpp | m265: ITCM guard with the m256 condition (Colors layout only, 300 stable frames) |
| `SR_SUPER_REC264` | wideworker.cpp | m265: Super material record buffer moved only when the Super model has more materials than the stage model, extra render objects a frame later (m264 rule) |
| `SR_A9PCLOG=N` / `SR_MATRECLOG=idx` / `SR_FREEEXTLOG` | wideworker.cpp | m265 debug: ARM9 pc / IRQ state every N frames; Rush 1 material record writes into heap buffers at index >= idx; Rush 1 heap frees of extended-RAM pointers |
| `SR_R1_STEAM_OLD` / `SR_R1_STEAMLOG` | wideworker.cpp | m264: Zone 5 steam blast with the real cameras (old, off its nozzle) / per-call log |
| `SR_REC_LR` / `SR_REC_SCR` / `SR_REC_CAM` / `SR_REC_CALLER` / `SR_ENTRECT` / `SR_ENTRECTN` | wideworker.cpp / wideplay.py | m264 debug: Rush 1 record placer probes (by caller, screen-space, camera, record) / entries in a view rect |
| `SR_R1_BONLYALL` | wideplay.py | m261: drop every Rush 1 engine-B-only sprite (m180) instead of only those on 3D |
| `SR_SRA_BD_ONEIMAGE` | wideplay.py | m261: Rush Adventure zones whose backdrop scrolls as one picture (default z2) |
| `SR_COL_HUDSTRIP` | wideplay.py | m261: Colors water line: old DS-screen strip copy, no list-row extension |
| `SR_COL_LV_OLD` | wideplay.py + worker | m261: Colors frame drawn with the planned view, sprites converted to the send view (old) |
| `SR_COL_VK_OLD` / `SR_COL_VKR` | worker | m261: Colors sprite view shift unscaled (old) / rounding 0 round 1 floor 2 ceil |
| `SR_COL_CAMLOG` / `SR_COLWLLOG` / `SR_ENTSTRIPLOG` / `SR_ENTROWS` | worker / wideplay | m261 debug |
| `SR_COL_BANDS` | wideplay.py | m260: Colors stages with band scrolling (default z21,z22,z41,z42,z32) |
| `SR_BDTCHK` / `SR_BDTREF` | wideplay.py | m260 test: drawn band positions vs the DS's BG1 X per shown row (BDTCHK2 = error px); reference-row debug |
| `SR_BD_NOROWS` | wideplay.py | m259: Rush 1 backdrop bands off (one scroll for the whole picture, m169) |
| `SR_BDLPLOG` / `SR_BDRLOG` / `SR_PALSWEEP` / `SR_BDLINELOG` | wideplay.py | m258/m259 debug: backdrop recolour, band ratios (BDT2), palette-animation sweep, per-line BG1 X/Y log (pickle) |
| `SR_ITCMGUARD_OFF` | wideworker.cpp | m256: no ITCM guard (stray writes into the VBlank handler stay) |
| `SR_ITCMPOKE=f` | wideworker.cpp | m256 test (dev builds only): writes 32 bytes over ITCM 0x00-0x1F at frame f (the user's corruption) |
| `SR_ITCMWATCH` | wideworker.cpp | m256 debug: logs any change of ITCM 0x00-0x1F |
| `SR_DTCMDUMP=file`, `SR_DTCMDUMP_AT=f` | wideworker.cpp | m256 debug: DTCM (16 KB) + base + ARM9 registers + ITCM (32 KB) at frame f |
| `SR_A7LOG` | wideworker.cpp | m256 debug: ARM7 PC / LR / halt / IE / IF every 30 frames |
| `SR_RECLOG` | wideworker.cpp | m254 debug: each stale Rush 1 record cleared (address, refs, block) |
| `SR_VGFREELOG` | wideworker.cpp | m254 debug: every sprite-graphics alloc / free with engine, size / address and caller |
| `SR_FLWLOG` | wideworker.cpp | m253 debug: flower group manager per-frame camera / range / margin / kill test |
| `SR_COL_PSB` | wideworker.cpp | m253 test: hook Colors' per-screen integer-cell builder 0x0205BCxx in the sprite capture (never reached in the tested scenes; untested) |
| `SR_LAYPICK_OLD` | wideplay.py | m253: menu 3D layer path picks the list with the exact colour test only (fails on the Rush 1 zone map) |
| `SR_LAYSAVE=dir` | wideplay.py | m253 debug: menu 3D layer path - screen / under-picture / mask and the candidate renders every 20 calls |
| `SR_UNSQ_SHOT=dir` | wideplay.py | m252 debug: the presented Unsqueezed picture (crop, stretch, HUD overlay) every SR_HIRES_EVERY frames |
| `SR_FLICKERLOG` | wideplay.py | m251 (debug): per-frame brightness / hold log of the persistence step |
| `SR_COL_SUPERAT` | wideworker.cpp | m251 (test): Colors Super on at this frame (rings >= 80), e.g. after a state load |
| `SR_PCLOG` | wideworker.cpp | m251 (debug): log registers when the ARM9 reaches the listed PCs |
| `SR_COL_ARTOFF` | wideplay.py | m250: Colors terrain from the 1x picture again (no art-resolution pass) |
| `SR_SRA_EMITWIDE` | wideworker.cpp | m249: Rush Adventure item emitters (types 122/123) use the widened spawn rectangle again (vine rings/bombs missing) |
| `SR_HOOK_SKIP` | TraceOracle.cpp | m249 (debug): lo:hi[,lo:hi] hex: register hooks at those PCs are not installed |
| `SR_HOOK_LIST` | TraceOracle.cpp | m249 (debug): print each new register hook PC |
| `SR_SPAWNLOG` | wideworker.cpp | m249 (debug): Rush Adventure object spawns (type, x, y) |
| `SR_RINGLOG` | wideworker.cpp | m249 (debug): Rush Adventure ring count / Super changes |
| `SR_LAY_OFF` | wideplay.py | m249: menu 3D by the old screen matching instead of the exported layers |
| `SR_LAYEXP_OFF` | wideworker.cpp | m249: worker does not export the under-3D picture / 3D mask |
| `SR_LAY_NOFALLBACK` | wideplay.py | m249: screens without exported live 3D stay 1x (no old matching) |
| `SR_LAY_READBACK` | wideplay.py | m249: menu hi-res frames read back even in the direct window |
| `SR_LAY_RECHECK` | wideplay.py | m249: frames between checks of which 3D list a menu screen shows (default 120) |
| `SR_COL_PA=256/340` | wideworker.cpp | m316: force Colors' stage scale (default: read from the game) |
| `SR_COL_RETAILHUD_OFF=1` | wideplay.py | m316: old HUD layout on the original Colors ROM |
| `SR_LANG=N` | wideworker.cpp / wideplay.py | m315: DS firmware language at boot (1 English, 2 French, 3 German, 4 Italian, 5 Spanish; F1 'Language', settings.json 'lang') |
| `SR_LANG_ROW=1` | wideplay.py | m315: show the F1 'Language' row for any ROM region (normally US / European ROMs only) |
| `SR_LUT_SLOW=1` | wideplay.py | m315: old per-step colour-function lookup on brightened menu / cut-scene 3D (fades stuttered) |
| `SR_LAY_KEEPFULL=1` | wideplay.py | m315: the per-frame kept-list check at full 3D scale (m313/m314; slower) |
| `SR_TOUCHLOG='x,y;...'` | wideplay.py | m315 debug: touch geometry and the DS touch for given window points, every 30 frames |
| `SR_FTIME=1` | wideplay.py | m315 debug: compose time per frame (FT lines) |
| `SR_D3ALOG=1` | wideplay.py | m315 debug: 3D layer alpha histogram every 100 frames |
| `SR_SUPERMODEL_NOGEN=1` | workerlib.py | m314: do not build missing Super model blobs from the ROM at start |
| `SR_LAY_KEEP_OLD=1` | wideplay.py | m313: no per-frame check of the kept 3D list on menu / cut-scene screens (old: RA opening screen flicker) |
| `SR_LAYDBG` / `SR_LAYCORE_DBG` | wideplay.py / GPU_Soft.cpp | m249 (debug): layer export state |
| `SR_SCR_NOVSYNC` | wideplay.py | m249: VSync off on 3D menu screens in the direct window (m187 behaviour; default now on) |
| `SR_SQ` | wideplay.py | m249 (tests): force the Colors view "As on DS" |
| `SR_COL_BDWATER` | wideplay.py | m248: Aquarium Park backdrop split at the water line again (m201) instead of one stacked picture |
| `SR_COL_APNOBLEND` | wideplay.py | m248: no fade where Aquarium Park's surface picture meets the deep one |
| `SR_COL_APBLEND` | wideplay.py | m248: rows of that fade (default 24) |
| `SR_BDPIC` | wideplay.py | m248 (debug): save each stage's backdrop picture once as PREFIX_<tag>.png |
| `SR_R1_HC_SWAP` | wideplay.py | m247: Huge Crisis backdrop swaps sea / machinery by DS screen again (m246) instead of one stacked picture |
| `SR_R1_NOPOOL` | wideworker.cpp | m246: Rush 1 object heap without the extra 1 MB free block in extended RAM (the post-boss freeze returns on fragmented heaps) |
| `SR_DBG259` | wideworker.cpp | m246 (debug): log LZ77 calls, allocator calls and the free-list link after frame 600 |
| `SR_SCREEN_BOTH_OLD` | wideplay.py:1787 | m245: no weaker-screen drop in the Rush 1 menu / cut-scene screens (the 3D ghosted on the skip panel again) |
| `SR_SCREEN_NBR_ALL` | wideplay.py:888 | m245: the m242 menu-model cleanup also for 3D scenes with a full-screen opaque backdrop (m244; blue outline on Sonic in the cut-scenes) |
| `SR_SCREEN_NBR_OLD` | wideplay.py:877 | m242: no clean-background / fringe cleanup of the Rush 1 menu and cutscene 3D models at 4x |
| `SR_TGJUMP` | wideworker.cpp:1512 |  |
| `SR_TGTELE` | wideworker.cpp:1507 |  |
| `SR_TGTELE_P` | wideworker.cpp:1504 | hold at the last ground height; x keeps its momentum |

## restore old behaviour

| switch | read in | note |
|---|---|---|
| `SR_BD_OLD` | wideplay.py:2531 | Addendum 57: backdrop on the GPU |
| `SR_BPANEL_OLD` | wideplay.py:3602 | Addendum 136: the full-resolution arena frame (m231: paused frames too; the |
| `SR_BRIGHT_OLD` | wideplay.py:874 |  |
| `SR_COL_BD_OLD` | wideplay.py:2557 | m169: Rush Adventure too (user: its backdrops scrolled top to bottom too fast at the zoom) # m167: Rush 1 / Co |
| `SR_DECOR_OLD` | wideplay.py:3149 | Addendum 124: tiled with dense ops (same pixels; the per-tile fancy indexing took ~1 ms) |
| `SR_DRAW_OLD` | wideplay.py:4161 |  |
| `SR_HUDBOX_OLD` | wideplay.py:2985 |  |
| `SR_LOOBJ_OLD` | wideplay.py:2578 |  |
| `SR_N3SUP_OLD` | wideplay.py:2940 |  |
| `SR_OLD_MAPTEST` | wideplay.py:1675 | Addendum 118: Rush 1 stages have both engines in mode 5; the world map (engine B text mode) is not a stage |
| `SR_PAUSE_OLD` | wideplay.py:3328 |  |
| `SR_R1_BANKFRONT_OLD` | wideplay.py:1589 | (Altitude Limit only: Water Palace's tinted water rows differ from the untinted entries) # m233 (Altitude Limi |
| `SR_R1_BANKHYST_OLD` | wideplay.py:1435 | m236: a palette joining an established bank palette counts after 60 |
| `SR_R1_BANKLOW_OLD` | wideplay.py:1427 | m236: on the DS screen (the laser beam's row wholly below it was taken for the bank: beam cut at the DS edges) |
| `SR_R1_BD_OLD` | wideplay.py:2557 | m169: Rush Adventure too (user: its backdrops scrolled top to bottom too fast at the zoom) # m167: Rush 1 / Co |
| `SR_R1_CVFIX_OLD` | wideworker.cpp:1656 | m238 (scan, Altitude Limit 2: a 3 px step in a laser beam): a list built across a frame |
| `SR_R1_DECOR_OLD` | wideplay.py:1420 | m162: the cloud bank is built from world sprites too; tell its |
| `SR_R1_ROWMATE_OLD` | wideworker.cpp:1694 | m238 (scan, Altitude Limit 2: |
| `SR_R1_SHIELD_OLD` | wideworker.cpp:1429 |  |
| `SR_R1_SUPEREXIT_OLD` | wideworker.cpp:1416 | m235 (user: Sonic white / mauve / orange for ~5 s after Super ended in a pit death): an exit on a frame that i |
| `SR_R1_WRAPDUP_OLD` | wideplay.py:275 |  |
| `SR_SKY_OLD` | wideplay.py:3353 |  |
| `SR_SRA_BD_OLD` | wideplay.py:2557 | m169: Rush Adventure too (user: its backdrops scrolled top to bottom too fast at the zoom) # m167: Rush 1 / Co |
| `SR_SRA_BOSSTAG_OLD` | wideplay.py:552 |  |
| `SR_UWPAL_DARK_OLD` | wideplay.py:2059 | m239: or most of its brightness gone (a fade to black on a dark palette: act start, terrain black for ~0.5 s)  |
| `SR_WSYNC_OLD` | wideplay.py:2556 |  |
| `SR_Z6_OLD` | wideplay.py:2525 |  |

## option / test switch

| switch | read in | note |
|---|---|---|
| `SR_3D_CAMSHIFT` | wideworker.cpp:1287 |  |
| `SR_3D_NOLATCH` | wideworker.cpp:1292 |  |
| `SR_3D_NOLISTCB` | wideworker.cpp:904 |  |
| `SR_3D_PREV` | wideworker.cpp:1274 |  |
| `SR_ALIGN` | wideplay.py:4207 |  |
| `SR_ARM9X2` | wideworker.cpp:1536 | Addendum 102: ARM9 at 2x clock (DSi speed) so no worker drops a frame where another does not. |
| `SR_AUDIO` | wideworker.cpp:794 | the player sends the rate its mixer actually opened |
| `SR_AUDIO_RATE` | wideplay.py/wideworker.cpp:3853 |  |
| `SR_AURA_NOOBJ` | wideplay.py:2926 | m193 (user video: blue jagged pieces trailing Super Sonic / Burning Blaze at top speed): |
| `SR_AURA_OLDCENTRE` | wideplay.py:2910 |  |
| `SR_A_HALF` | wideworker.cpp:441 | m151: SR_P2_REGLOG=file: every probe hit's registers |
| `SR_BDSHAPE` | wideplay.py:2387 |  |
| `SR_BD_FASTY` | wideplay.py:2141 | m169: never faster than 3/4 of the camera on screen (short levels: |
| `SR_BD_NOSMOOTH` | wideplay.py:2011 |  |
| `SR_BD_ONEPIC` | wideplay.py:2521 | Addendum 52: two pictures (one per DS screen): each view row takes the picture of |
| `SR_BD_SNAP` | wideplay.py:2403 |  |
| `SR_BD_WAVES` | wideplay.py:2110 | m169: no per-line offsets on the zoomed backdrops (Rush 1: water waves flipped 10-30 px frame to frame at the  |
| `SR_BGPIC` | wideplay.py:2387 |  |
| `SR_BOSSLN` | wideplay.py:3626 |  |
| `SR_BOSSPH` | wideplay.py:3499 | Addendum 99: the arenas draw 3D for both screens in alternate frames; the action frame is |
| `SR_BOSS_PYPAINT` | wideplay.py:3576 | m165: one C pass (same mix) |
| `SR_BOSS_SUPER_MASK` | wideplay.py:3531 | m160: Sonic only (Blaze's model IDs differ: her arena colours use the m158 path) |
| `SR_BOSS_SUPER_MAX` | wideplay.py:3554 |  |
| `SR_BOSS_SUPER_PIECES` | wideplay.py:3549 | m158: back to the m156 behaviour (the m157 piece filter flickered) |
| `SR_CAM_DZD` | wideplay.py:1981 | (up 40 px: jumps; down 24 px: falls are followed sooner) |
| `SR_CAM_DZU` | wideplay.py:1981 | (up 40 px: jumps; down 24 px: falls are followed sooner) |
| `SR_CAM_LOCKGAME` | wideplay.py:1990 | m212 (test, off: made it worse) (user video, Rush 1 Leaf Storm: rings / wall flowers vibrating 1 px against th |
| `SR_CAM_NOSPIKE` | wideplay.py:1968 | Addendum 124 (user video, Altitude Limit: single frames showing another place): the followed |
| `SR_CAM_RIGID` | wideplay.py:1979 | Addendum 122 (user videos: the view bounced with every jump / zipline bob): vertical dead zone |
| `SR_CAPLINE` | wideplay.py/wideworker.cpp:3856 | SR_CAPLINE=0: no line effects (A/B tests) |
| `SR_CAP_NOHUD` | wideworker.cpp:1814 | m142: bit 4 = the HUD-free sprite capture follows (both engines, sparse) // Phase 2: bit 3 = the single-pass s |
| `SR_CBPH` | wideplay.py:1781 |  |
| `SR_CB_HUDONE` | wideplay.py:1783 | HUD bands on both screens (the arenas swap them) |
| `SR_CB_LATEST` | wideplay.py:1805 | Addendum 112: pixels where the latest centre screen differs from the |
| `SR_CB_NOFILL` | wideplay.py:1837 | the 3D backdrops (star field, night sky) are screen-wide quads: past the DS |
| `SR_CB_NOHOLD` | wideplay.py:1826 | Addendum 112: a side worker shows its captured screen black every other |
| `SR_CB_POWORDER` | wideplay.py:1775 | Addendum 112: the arenas alternate the 3D screen every frame and the POWCNT |
| `SR_CB_SHIFTALL` | wideworker.cpp:1251 | boss act only (Addendum 39: special stages share the display setup) // boss mode only |
| `SR_CENTRE_ENV` | wideplay.py:3864 | test: extra env for the centre worker only |
| `SR_CHECK_SELF` | wideplay.py:3871 | (SR_CHECK_SELF: compare with the same worker's own DS screen) # real DS frames (game camera) for --check |
| `SR_CHECK_TH` | wideplay.py:4202 | debug: our picture / the DS's own / difference |
| `SR_CLIPX` | wideworker.cpp:441 | m151: SR_P2_REGLOG=file: every probe hit's registers |
| `SR_COL_BDCLAMP` | wideplay.py:2474 | Addendum 117: Colors: past the picture's bottom the last row was repeated (vertical streaks |
| `SR_COL_BDONEBAND` | wideplay.py:2167 | m201 (Colors Aquarium Park: the picture is a surface |
| `SR_COL_BLANKLS` | wideworker.cpp:1063 | Addendum 104: a real save |
| `SR_COL_BOSSWIDE` | wideplay.py/wideworker.cpp:1769 | Addendum 108: Colors boss arenas in 16:9: each worker's DS screens |
| `SR_COL_BOXNOSHIFT` | wideworker.cpp:1143 | debug (Addendum 98): box test on the game camera; did not change the Asteroid Coaster 2 desync |
| `SR_COL_CARD3DSHIFT` | wideworker.cpp:1145 | m210 (user: the act title card's 3D Sonic winding up never showed): [0x021200AC] is set |
| `SR_COL_HEAP_GROW` | wideworker.cpp:1053 |  |
| `SR_COL_HUDPAL` | wideworker.cpp:1140 |  |
| `SR_COL_HUDPIXSPLIT` | wideplay.py:3270 | m211 (user: the multi-kill bonus still split depending on Sonic's height): each HUD piece (pixels within 3 px) |
| `SR_COL_HUDSPLIT` | wideplay.py:1570 | m208 (user: the Colors multi-kill bonus drawn split in half): a sprite |
| `SR_COL_NO3D` | wideworker.cpp:1144 |  |
| `SR_COL_NOCARD` | wideplay.py:1895 | Addendum 121: Colors act title card ('ARE YOU READY' / 'AREA n ACT n', |
| `SR_COL_NOEXTHEAP` | wideworker.cpp:1047 | m191 (user: lift DS limits in all three games): Colors' object heap (128 KB from the main arena, made at |
| `SR_COL_NOGUARD` | wideworker.cpp:1126 | test: the old unguarded hooks |
| `SR_COL_NOLIVEGATE` | wideworker.cpp:1159 | m230 (user: Colors boss via Level Select + cheats + Super, white freeze after the results): in boss arenas pOK |
| `SR_COL_NOOVLFIX` | wideworker.cpp:1071 |  |
| `SR_COL_NOSPR` | wideworker.cpp:1120 | debug: no sprite camera hooks |
| `SR_COL_NOSTRIP` | wideplay.py:1501 | m170: Rush 1 strips = Water Palace's surface only (Altitude Limit's zip-line rail was cut out of the DS screen |
| `SR_COL_NOUW` | wideplay.py:2044 |  |
| `SR_COL_NOX` | wideworker.cpp:1129 |  |
| `SR_COL_NOY` | wideworker.cpp:1129 |  |
| `SR_COL_OR32` | wideworker.cpp:1177 | debug (Addendum 117): OR player u32s every frame |
| `SR_COL_POKE` | wideworker.cpp:1179 | debug: hold u16s (offset < 0x1000 = player object, else absolute) |
| `SR_COL_SPAWN` | wideworker.cpp:1138 |  |
| `SR_COL_SUPER_AA` | wideplay.py:2859 | Addendum 111: Colors' Super model: edge-antialiased pixels inside the |
| `SR_COL_SUPER_ANYTIME` | wideworker.cpp:934 |  |
| `SR_COL_SUPER_GLIDERRINGS` | wideworker.cpp:1133 |  |
| `SR_COL_SUPER_NOATK` | wideworker.cpp:1202 |  |
| `SR_COL_SUPER_NOTEX` | wideworker.cpp:1210 | Addendum 121: boss arenas (DS screens shown as they are): Super Sonic gold in the 3D renderer |
| `SR_COL_SUPER_OLDATK` | wideworker.cpp:1196 |  |
| `SR_COL_TP` | wideworker.cpp:1157 | m194 test helper: SR_COL_TP=frame:x:y,... |
| `SR_COL_TUTWIDE` | wideplay.py:3775 | Addendum 117: tutorials in 16:9 by default (SR_COL_TUTWIDE=0: DS screens) |
| `SR_COL_VIS` | wideworker.cpp:1138 |  |
| `SR_CPROF` | wideplay.py:3750 | m165 (development): cProfile of the compose thread, dumped at exit |
| `SR_CPROF_SKIP` | wideplay.py:3752 |  |
| `SR_D3ALPHA` | wideplay.py:2846 |  |
| `SR_D3BOX` | wideplay.py:2835 |  |
| `SR_D3CAM` | wideplay.py:3848 | Addendum 90: Colors: sprites 1 frame, 3D same frame as the view; comp.d3cam = bool(os.environ.get('SR_D3CAM')) |
| `SR_D3LAG` | wideplay.py:3848 | Addendum 90: Colors: sprites 1 frame, 3D same frame as the view; comp.d3cam = bool(os.environ.get('SR_D3CAM')) |
| `SR_D3SPLIT` | wideplay.py:2801 |  |
| `SR_D3SPLIT_OUT` | wideplay.py:2802 | 256, int(passes[0]['hdr'][21]) // 256, int(passes[0]['hdr'][5]), file=sys.stderr); print('D3SPLIT bldcnt', sor |
| `SR_DECOR_ANYROW` | wideplay.py:3139 | m200: only the band joined to the bank's lowest row (rows at the screen's top the bank |
| `SR_DECOR_KEEPHUD` | wideplay.py:3125 | picked up (lives icon over the bank) were repeated across the view and, |
| `SR_DECOR_MIRROR` | wideplay.py:3130 | m144: what the DS shows under the HUD (the HUD-free capture): |
| `SR_DECOR_PROPAGATE` | wideplay.py:1528 | only cloud pixels joined to the bank outside the corner |
| `SR_DENSE_PLACE` | wideplay.py:1167 |  |
| `SR_DESYNC_TEST` | wideworker.cpp:912 | only in stage play |
| `SR_DGL_ONEFAIL` | wideplay.py:1060 | console - switched the direct window off and the game ran at ~55 fps): |
| `SR_DGL_OWN` | wideplay.py:1087 | m134 |
| `SR_DGL_WAIT` | wideplay.py:1010 |  |
| `SR_DIRECT_GL` | wideplay.py:972 |  |
| `SR_FORCE_BLACK` | wideplay.py:4175 | test hook for the safety net |
| `SR_FORCE_ITEM` | wideworker.cpp:1413 | test: every monitor gives item N |
| `SR_FREEFN` | wideworker.cpp:1540 | Addendum 102: per-worker render code runs at no ARM9 cost |
| `SR_FREEFROM` | wideworker.cpp:1016 |  |
| `SR_FULLBG` | wideplay.py:4094 | Addendum 117: the centre worker skips its picture |
| `SR_FULLFRAME` | wideworker.cpp:807 |  |
| `SR_GCTIME` | wideplay.py:3743 | m183 (development): log every garbage collection over 2 ms (generation, ms, objects collected) |
| `SR_GC_DEFAULT` | wideplay.py:3735 |  |
| `SR_GIL_SWITCH` | wideplay.py:3816 | m151: compose thread gets the interpreter back within 0.5 ms after each native call (default 5 ms: ~9 ms of wa |
| `SR_GLIDER_NOFALL` | wideworker.cpp:1391 |  |
| `SR_GLIDER_OLDHOLD` | wideworker.cpp:1390 | m199 (user: Altitude Limit froze after a death): only while the player is still in the shot-down fall state; a |
| `SR_GLITCH_T` | wideplay.py:3309 |  |
| `SR_GPU` | wideplay.py:65 |  |
| `SR_GPU_CHECK` | wideplay.py:65 |  |
| `SR_HEAPCHK` | wideworker.cpp:1018 | debug (m206): object heap free list |
| `SR_HEAP_GROW` | wideworker.cpp:1033 |  |
| `SR_HEAP_L1` | wideworker.cpp:1566 |  |
| `SR_HEAP_L2` | wideworker.cpp:1566 |  |
| `SR_HIRES_EVERY` | wideplay.py:1707 | debug (m194) |
| `SR_HOLD16` | wideworker.cpp:1336 | 16-bit values held every frame (cheats/tests) |
| `SR_HOLD16R` | wideworker.cpp:1247 | debug (Addendum 90): hold a u16 over a frame range |
| `SR_HOOKS_OFF` | wideworker.cpp:792 | debug (Addendum 119): plain game + 2D/3D view shifts only |
| `SR_HUDRM_FIXED` | wideplay.py:2974 | m147: six emulators: engine A's band (as place_view): |
| `SR_HUDSCAN` | wideplay.py:2288 |  |
| `SR_HUDSCAN_DS` | wideplay.py:2281 |  |
| `SR_HUDSCAN_FR` | wideplay.py:544 | m226 scan: frames whose DS screens are saved |
| `SR_HUD_LRALL` | wideplay.py:1494 | Addendum 118: only rows where a beam reaches outside the HUD zones (the HUD's own |
| `SR_HUD_NOLAYOUT` | wideplay.py:1601 | m226: the HUD mask is kept to the game's HUD layout |
| `SR_HUD_NOMARKKEEP` | wideplay.py:1561 | m147: HUD-palette pixels inside the zones stay |
| `SR_HUD_NOTHIN` | wideplay.py:1547 |  |
| `SR_HUD_PROPAGATE` | wideplay.py:1544 |  |
| `SR_IDX` | wideplay.py:3632 |  |
| `SR_INTRO` | wideplay.py/wideworker.cpp:3858 | menu inputs replayed by the workers for Level Select |
| `SR_INTROHUD_MAX` | wideplay.py:1414 | m200 (user: stray platform fans in Altitude Limit's HUD): only while the HUD is still fading in |
| `SR_JIT_BLOCK` | wideworker.cpp:43 |  |
| `SR_JIT_FASTMEM` | wideworker.cpp:43 |  |
| `SR_JIT_LOADGUARD` | wideworker.cpp:1799 | Addendum 137: stage tag changed -> interpreter for ig_ frames |
| `SR_JIT_RESET_EVERY` | wideworker.cpp:52 | debug (Addendum 137) |
| `SR_KEEP_BMOBJ` | wideworker.cpp:1290 | Addendum 122: Rush 1 shows its 3D on the other screen through display capture (a bitmap sprite of the previous |
| `SR_KEEP_PARKED` | wideplay.py:2690 | m203 (user video, Colors: sprites stuck in the view's top-left / top-right corner): |
| `SR_KEEP_STANDIN` | wideplay.py:3017 | Addendum 123: 2D stand-ins of 3D objects. The DS has 3D on one screen only, so the games draw a |
| `SR_LAYSTAT` | wideplay.py:4196 |  |
| `SR_LIST_MARGIN` | wideworker.cpp:1329 |  |
| `SR_LIST_RINGS_ONLY` | wideworker.cpp:1329 |  |
| `SR_LOSKIP` | wideplay.py:3064 | a lower worker whose engine-A sprites |
| `SR_LS_FRAMES` | wideworker.cpp:1226 | test: stop the scripted menu path early (Rush 1 act intro visible) |
| `SR_MIDLIST` | wideworker.cpp:66 |  |
| `SR_N3SUP_MODELREC` | wideplay.py:2951 | m193 (user video: the 3D vines in Plant Kingdom turned red in a box around Super Sonic): |
| `SR_N3_CHECK` | wideplay.py:3219 | test: compare with the old probe method |
| `SR_N3_NOASYNC` | wideplay.py:2344 | m164: start the native 3D render now; its 1x layer is fetched at the 3D step |
| `SR_N3_OLDMASK` | wideplay.py:3216 | m165: RGBA under-picture; the mask is built in C |
| `SR_N3_OLDPROBE` | wideplay.py:3211 |  |
| `SR_N3_SYNC` | wideplay.py:2818 | m132: no 1x readback (no CPU/GPU stall): |
| `SR_NATIVE_CMPONLY` | wideplay.py:892 | Addendum 135: the native 3D replaces the stitched worker 3D |
| `SR_NATIVE_NOBOSS` | wideplay.py:3526 | Addendum 136: boss arenas on the native 3D (centre worker's list, whole arena) |
| `SR_NATIVE_NOSCREEN` | wideplay.py:1702 |  |
| `SR_NATIVE_SCALE` | wideplay.py:714 |  |
| `SR_NH_FULL` | wideplay.py:2316 | m165: compose reads this layer only inside the DS screen's columns (HUD / bank pixels): draw just those |
| `SR_NOHUDRM` | wideplay.py:2975 | the HUD copy was looked for in the wrong band when the game swapped |
| `SR_NOJIT` | wideworker.cpp:781 | Addendum 125 (experiment) |
| `SR_NOSUPERMODEL` | wideworker.cpp:552 |  |
| `SR_NO_3DHOOK` | wideworker.cpp:1264 |  |
| `SR_NO_ARENA_JIT1` | wideworker.cpp:45 |  |
| `SR_NO_BANKMARK` | wideplay.py:1519 | (marked) that touch it are not bank |
| `SR_NO_BANKPAL` | wideplay.py:1640 |  |
| `SR_NO_BANKTOP` | wideplay.py:1525 | Addendum 134: in the HUD corners the bank can only be at the rows where the bank is outside them |
| `SR_NO_BANNER` | wideplay.py:375 |  |
| `SR_NO_BGSKIP` | wideworker.cpp:1547 | Addendum 117: side / lower workers draw no BG picture (only their sprite / 3D capture is used) |
| `SR_NO_CANNON` | wideplay.py:3504 | Addendum 117: boss cannon (z8boss): while Sonic is in it / flies at the boss |
| `SR_NO_FBCHEAT` | wideworker.cpp:915 |  |
| `SR_NO_FIXFILTER` | wideplay.py:1147 | test: keep side-pass sprites that match the centre pass pixel for pixel |
| `SR_NO_GPU_TERRAIN` | wideplay.py:2609 | Addendum 64: terrain on the GPU (Colors: squeezed in the shader, Addendum 92) |
| `SR_NO_HUDFILL` | wideplay.py:3074 |  |
| `SR_NO_LAZYJOBS` | wideplay.py:2572 | m165: the single emulator's sprite layer replaces the placed one below, |
| `SR_NO_LISTCAP` | wideworker.cpp:1313 |  |
| `SR_NO_LOWER_OBJ` | wideplay.py:2566 |  |
| `SR_NO_MBFADE` | wideplay.py:1726 | Addendum 111: act-intro white fades are MASTER_BRIGHT per engine (hdr[24]/[25] stay 0): |
| `SR_NO_MEMGUARD` | wideworker.cpp:1569 |  |
| `SR_NO_NATIVE` | native2d.py/wideplay.py:3708 |  |
| `SR_NO_NOHUD` | wideplay.py:3868 |  |
| `SR_NO_NORENDER` | wideworker.cpp:817 | Addendum 117: bit 9 = nothing of this worker is shown (two-screen boss view): no rendering at all // Addendum  |
| `SR_NO_PALANIM` | wideplay.py:2587 | m196 (user: Coral Cave waterfalls stopped): the games animate terrain (waterfalls, lights) by |
| `SR_NO_PALDEDUP` | wideworker.cpp:1010 |  |
| `SR_NO_RESULTS2` | wideplay.py/wideworker.cpp:407 |  |
| `SR_NO_RESYNC` | wideplay.py:4116 | Addendum 126 (user: Coral Cave ghosts - old animations in wrong places): a worker |
| `SR_NO_RFBG` | wideplay.py/wideworker.cpp:3509 | Addendum 117: Rush 1 final boss: in the tunnel cut-scenes the |
| `SR_NO_SEAMFIX` | wideplay.py:2809 | Addendum 112: each band's 3D is clipped at its screen edge; the rasteriser marks the clipped |
| `SR_NO_SPRGUARD` | wideworker.cpp:1579 |  |
| `SR_NO_SPRHOOK` | wideworker.cpp:1264 |  |
| `SR_NO_TGTNEAR` | wideworker.cpp:1750 |  |
| `SR_NO_VGFX` | wideworker.cpp:245 |  |
| `SR_NO_VPAL` | wideworker.cpp:194 |  |
| `SR_NO_WATERLINE` | wideplay.py:2044 |  |
| `SR_OAMALL` | wideworker.cpp:1732 | debug (Addendum 134): every sprite of both engines, every frame |
| `SR_OAMFULL` | wideworker.cpp:1730 | debug: full OAM per engine |
| `SR_OAMFULL_ALL` | wideworker.cpp:1730 | debug: full OAM per engine |
| `SR_OBJHIST` | wideplay.py:3244 |  |
| `SR_OFF3_NOW` | wideworker.cpp:1755 | character (0 Sonic, 1 Blaze) for the Super recolour (Addendum 55) hdr[24] = nds.GPU.MasterBrightnessA; hdr[25] |
| `SR_OFF3_PREV` | wideworker.cpp:1755 | character (0 Sonic, 1 Blaze) for the Super recolour (Addendum 55) hdr[24] = nds.GPU.MasterBrightnessA; hdr[25] |
| `SR_OUT_HIRES` | wideplay.py:3297 | m133: SDL path: read back one frame later (no stall) |
| `SR_P2` | wideworker.cpp:194 |  |
| `SR_P2OVERLAP` | wideworker.cpp:1715 | debug (m176): captured engine-A sprites drawing the same graphics bytes from far apart |
| `SR_P2SYNC` | wideworker.cpp:1709 | debug: which hardware OAM (this frame / last frame) matches the captured list (tile / palette words) |
| `SR_P2_AFFLIST` | wideworker.cpp:309 | m171 test: SR_P2_AFFLIST=1 reads affine parameters from the list (the shadow list is not OAM-shaped in Rush 1: |
| `SR_P2_BOXX` | wideworker.cpp:813 | game box-tests are kept for the whole view (clip x 2.75 / y 3 x the DS screen) // Addendum 135: native 3D expo |
| `SR_P2_BOXY` | wideworker.cpp:813 | game box-tests are kept for the whole view (clip x 2.75 / y 3 x the DS screen) // Addendum 135: native 3D expo |
| `SR_P2_EXPORT` | wideworker.cpp:1813 |  |
| `SR_P2_H` | wideworker.cpp:889 |  |
| `SR_P2_NEAROBJOFF` | wideworker.cpp:1698 |  |
| `SR_P2_NOBOXWIDE` | wideworker.cpp:812 | Phase 2: 3D models the |
| `SR_P2_NOFIX` | wideworker.cpp:1650 | OAM order = the game's sort buckets (Rush Adventure / Colors), then insertion (m193: the bucket is the low byt |
| `SR_P2_NOLATEFIX` | wideworker.cpp:1640 | m194 (user: Rush 1's giant goal ring sometimes drawn in broken strips): |
| `SR_P2_NOOBJID` | wideworker.cpp:445 |  |
| `SR_P2_NOPAUSEKEEP` | wideworker.cpp:1714 | m141: paused, the game builds only the pause menu's sprites (the DS keeps showing the stage's): the last stage |
| `SR_P2_NOPOST` | wideworker.cpp:314 |  |
| `SR_P2_NOVIEWFIX` | wideworker.cpp:299 | m212: view each sprite list was built with // m212: frame each engine's completed sprite list was finished in |
| `SR_P2_NOVIEWMARK` | wideworker.cpp:1707 | m212: marker (hidden entry): the view engine A's list was built with |
| `SR_P2_OVTEST` | wideworker.cpp:413 | test: a lower limit (the overflow path) // allocator entry: engine |
| `SR_P2_OX` | wideplay.py/wideworker.cpp:3868 |  |
| `SR_P2_PLYR` | wideworker.cpp:350 |  |
| `SR_P2_PROBE` | wideworker.cpp:499 |  |
| `SR_P2_ROWWORLD` | wideworker.cpp:1669 | m215 (sweep: Altitude Limit cloud bank tiles mid-view since m212): screen-wide rows of equal tiles |
| `SR_P2_STAMPHUD` | wideworker.cpp:346 | m213 (user: junk HUD pieces since m212): HUD-rule |
| `SR_P2_VIEWLAG` | wideworker.cpp:1652 | (the compositor draws the level with the view sent vlag - 1 frames before this one: Rush 1 / Colors 0, Rush Ad |
| `SR_P2_VRAM` | wideworker.cpp:1635 |  |
| `SR_P2_VRAM_FROM` | wideworker.cpp:1634 |  |
| `SR_P2_VRAM_TO` | wideworker.cpp:1634 |  |
| `SR_P2_W` | wideplay.py/wideworker.cpp:3868 |  |
| `SR_PALDEDUP_FREE` | wideworker.cpp:265 | (SR_PAL_SPLITID: always, same id and colours only) |
| `SR_PAL_SPLITID` | wideworker.cpp:1012 |  |
| `SR_PARALLEL_JOBS` | wideplay.py:3728 | Addendum 124: serial by default: the jobs are many small numpy calls holding the GIL; threads only contended ( |
| `SR_PASSREC` | wideplay.py:893 | SR_PASSREC=file:first_frame:count (Addendum 117) |
| `SR_PCPROF` | wideworker.cpp:69 |  |
| `SR_POKES` | wideplay.py/wideworker.cpp:3840 | keep user pokes (Addendum 38) |
| `SR_POKEVAL` | wideplay.py:3839 |  |
| `SR_PYGAME_FLIP` | wideplay.py:1024 |  |
| `SR_R1_3DCLIP` | wideplay.py:2968 | (opt-in: no effect in the tested scenes; the real cause was the 3D band offset changing mid-list - fixed in GP |
| `SR_R1_BANKCAMROW` | wideplay.py:2747 | m200: the row on its DS screen from the sprite itself (OAM y), not from the camera (they disagree when the scr |
| `SR_R1_BANKDRAW` | wideplay.py:2734 | m167 (user: the cloud bank left invisible sprites that hide other layers): the bank's |
| `SR_R1_BANKDROP_ANYROW` | wideplay.py:2747 | m200: the row on its DS screen from the sprite itself (OAM y), not from the camera (they disagree when the scr |
| `SR_R1_BANKEDGE` | wideplay.py:2751 | bank rows, wholly off the DS screen, are left out too (SR_R1_BANKEDGE=1: kept) |
| `SR_R1_BANKGLOBAL` | wideplay.py:3005 | (layer value = colour + palette + priority) |
| `SR_R1_BANKHOLES` | wideplay.py:1586 | (repeated across the view): the bank's own entries drawn alone fill it |
| `SR_R1_BANKPAL` | wideplay.py:1484 | m161 (test, off: cut the bank short): the bank's own palette(s) only (those of its bottom rows): objects touch |
| `SR_R1_BANKPAL_M166` | wideplay.py:1432 | m167: and laid out as the bank is: a row of equal tiles edge to edge over the whole |
| `SR_R1_BANKROW` | wideplay.py:1427 | m236: on the DS screen (the laser beam's row wholly below it was taken for the bank: beam cut at the DS edges) |
| `SR_R1_BANKSTRICT` | wideplay.py:2739 | m171 (user: the glider / parachute broken while it moves): a bank row cut by the DS |
| `SR_R1_BDDSFLIP` | wideplay.py:2158 | m216 (user: Altitude Limit's backdrop flips between its two parts as on the DS): the DS |
| `SR_R1_BDHALVES` | wideplay.py:2114 | changes DS screen): pictures that continue |
| `SR_R1_BDLEVELY` | wideplay.py:2143 |  |
| `SR_R1_BDMID` | wideplay.py:2159 | shows the sky part on the player's screen near the |
| `SR_R1_BDSPAN` | wideplay.py:2159 | shows the sky part on the player's screen near the |
| `SR_R1_BDXCAM` | wideplay.py:2181 |  |
| `SR_R1_BDZOOM` | wideplay.py:2117 | bw)) |
| `SR_R1_CARDPRIO` | wideplay.py:2213 | sprites in front of the card only |
| `SR_R1_DECORLOW` | wideplay.py:1569 | (test only: the blobs were the bank's sprite row, see the bank drop rule) |
| `SR_R1_DECOR_M165` | wideplay.py:1582 | bursts, sparkles, jets, platforms) that the full-width-row rule took into it stay |
| `SR_R1_FXOLD` | wideplay.py:1613 | m228: the gauge's own effects (object 0x2B40, palette 1, priority 0, beside the |
| `SR_R1_GAUGECOL` | wideplay.py:572 | m226 widening (m228: off: |
| `SR_R1_GIVESHIELD` | wideworker.cpp:1439 | test: "frame:routine" (0x02342F74 barrier / 0x02342F34 magnet barrier) |
| `SR_R1_KEEPBCOPY` | wideplay.py:2759 | m171 (user: Altitude Limit fans duplicated / broken up when Sonic moves fast): objects |
| `SR_R1_KEEPBONLY` | wideplay.py:2769 | m180 (user: Huge Crisis crane drawn twice while it carries Sonic): a 3D gimmick |
| `SR_R1_KEEPHUDOVER` | wideplay.py:2782 | m200 (user: stray pieces near the top left in Altitude Limit): HUD sprites |
| `SR_R1_KEEPSWEEP` | wideplay.py:2709 | m226 (scan, every act start): the boost-gauge sweep (effect object |
| `SR_R1_NOFAST` | wideplay.py:2352 | m213 (user: the act intro flickers): single emulator: no fast path (it alternated with the full one: HUD / wid |
| `SR_R1_NOSTRIPX` | wideplay.py:2723 | m170: Water Palace only (user: Altitude Limit zip line extended forever) # m166: screen-wide sprite strips (wa |
| `SR_R1_OLDINTRO` | wideplay.py:1732 | Addendum 121 (user): the act-intro card fades from white into the stage by itself (its white |
| `SR_R1_ROWSMALL` | wideplay.py:1420 | m162: the cloud bank is built from world sprites too; tell its |
| `SR_R1_SETTIMER` | wideworker.cpp:1368 | test helper (m217): level timer (frames) at frame f (time-over death at 10:00) |
| `SR_R1_SOLOFAST` | wideplay.py:2352 | m213 (user: the act intro flickers): single emulator: no fast path (it alternated with the full one: HUD / wid |
| `SR_R1_STRIPS_ALL` | wideplay.py:1501 | m170: Rush 1 strips = Water Palace's surface only (Altitude Limit's zip-line rail was cut out of the DS screen |
| `SR_R1_STRIPX_ALL` | wideplay.py:2723 | m170: Water Palace only (user: Altitude Limit zip line extended forever) # m166: screen-wide sprite strips (wa |
| `SR_R1_STRIPZ2` | wideplay.py:1466 |  |
| `SR_R1_STRIP_DSROW` | wideplay.py:2724 |  |
| `SR_R1_SUPERHURT` | wideworker.cpp:1477 |  |
| `SR_R1_SUPEROFF` | wideworker.cpp:1436 |  |
| `SR_R1_TALLY1X` | wideplay.py:3182 | m201 (user: Rush 1's act-clear tally was small in the |
| `SR_R1_TALLYBBOX` | wideplay.py:3191 | 2)); tx_ = max(0, (W - blk_.shape[1]) // 2) |
| `SR_R1_TALLYSCALE` | wideplay.py:3187 | (m207: fixed; the box-dependent scale switched 2x / 1x between frames) |
| `SR_R1_TPDY` | wideworker.cpp:1367 | test helper (m217): move the player down d px at frame f |
| `SR_R1_WLCAM0` | wideplay.py:2730 | camera two frames earlier (and the bottom engine's row already counts its |
| `SR_R1_WLDV` | wideplay.py:344 | (test, superseded by the camera history below) m172: the game's row |
| `SR_R1_WLNOHOLD` | wideplay.py:349 | m170 (user: the water line still jumped away from the water at times): at DS screen |
| `SR_R1_Z2BDWRAP` | wideplay.py:2185 | m216 (user: check Water Palace's backdrop loops): the wall |
| `SR_R1_Z7BDWRAP` | wideplay.py:2196 | m216 (user: Dead Line's Earth repeats as the level scrolls; the picture's left and |
| `SR_R1_Z8LAPOLD` | wideplay.py:1536 | m226: Zone 8 race lap list (x < 112) |
| `SR_RALL` | wideworker.cpp:1544 | debug: every ARM9 data read of one frame |
| `SR_RALL_DIR` | wideworker.cpp:1544 | debug: every ARM9 data read of one frame |
| `SR_RALL_N` | wideworker.cpp:1544 | debug: every ARM9 data read of one frame |
| `SR_RANGE_MARGIN` | wideworker.cpp:1323 |  |
| `SR_RESYNC_FILE` | wideworker.cpp:1235 | Addendum 126: load the centre worker's |
| `SR_RES_READBACK` | wideplay.py:764 | m196 (user perf log: Rush 1 results 36 ms/frame at 4x): the results' screens stay on the GPU too |
| `SR_RF_FORCE` | wideplay.py:3523 | Addendum 117: Rush 1 final boss |
| `SR_RF_NOPAN` | wideplay.py:3575 | m141: one emulator: the rest of the width from the BG map |
| `SR_RUSH_NOIB` | wideworker.cpp:1408 | infinite-boost timer held: flashing red/yellow gauge (Addendum 38) |
| `SR_RUSH_NOINV` | wideworker.cpp:1407 | tension at the infinite-boost level (4800) |
| `SR_RYFULL` | wideplay.py:2527 |  |
| `SR_SCREEN_BRIGHTALL` | wideplay.py:813 | m203: only within 30 s after stage play (results); the menus' 3D took 40-60 ms frames (user perf log), as Rush |
| `SR_SCREEN_MATCH` | wideplay.py:813 | m203: only within 30 s after stage play (results); the menus' 3D took 40-60 ms frames (user perf log), as Rush |
| `SR_SCREEN_NOBACKOFF` | wideplay.py:738 | list (menus) is not matched every frame |
| `SR_SCREEN_NOBRIGHT` | wideplay.py:813 | m203: only within 30 s after stage play (results); the menus' 3D took 40-60 ms frames (user perf log), as Rush |
| `SR_SCREEN_NOCACHE` | wideplay.py:741 | m155: same screen picture and same 3D lists as last frame (static cut-scene |
| `SR_SCREEN_OPEN` | wideplay.py:859 | other pictures); 1-2 px speckles are the DS's own rounding |
| `SR_SCREEN_PY` | wideplay.py:793 | m165: the score in C (same sample, same test) |
| `SR_SCREEN_READBACK` | wideplay.py:763 |  |
| `SR_SEAM_EDGES` | wideworker.cpp:1056 | Addendum 122: the 3D screen edges are seams between workers (Super Sonic's line at the view centre) |
| `SR_SECT` | wideplay.py:1150 |  |
| `SR_SECTF` | wideplay.py:1159 |  |
| `SR_SHOW_SIDE_HUD` | wideworker.cpp:902 | Addendum 72: SRA HUD = OBJ priority 0 |
| `SR_SHOW_SUPER_SHIELD` | wideplay.py/wideworker.cpp:2841 | Addendum 65: shields are translucent 3D spheres around the player; Super's |
| `SR_SKYCMP` | wideplay.py:3371 |  |
| `SR_SKYTIME` | wideplay.py:3354 |  |
| `SR_SKYTIME_IN` | wideplay.py:3355 |  |
| `SR_SKY_FULLOLD` | wideplay.py:3386 | arena: one 46-75 ms search). Coarse pass on |
| `SR_SKY_M223` | wideplay.py:3422 |  |
| `SR_SKY_M224` | wideplay.py:596 |  |
| `SR_SOLO` | wideplay.py:890 | m148: the single emulator is the engine (SR_SOLO=0: the old six-emulator build, development only) # Phase 2 (P |
| `SR_SOLO_COLB` | wideplay.py:2776 | Colors stages: the bottom engine's entries are screen-fixed overlays the six-worker build drops (identical in  |
| `SR_SOLO_HOLES` | wideplay.py:2797 | m142: the layer without the HUD's own sprites (what is under the DS HUD's place) # Rush Adventure / Colors: ce |
| `SR_SOLO_NOBANK` | wideplay.py:1416 | m141: one emulator, no other pass to compare with: the |
| `SR_SOLO_NOINTROHUD` | wideplay.py:1413 | m148: act start: the HUD fades in with priority 3 -> 2 -> 0; |
| `SR_SOLO_SLAG` | wideplay.py:2681 |  |
| `SR_SOLO_TUTB` | wideplay.py:2707 | m143: Rush Adventure tutorial: Tails' dialog |
| `SR_SPAWN_WIDEN` | wideworker.cpp:1318 | default 300 (m31: user-visible pop-in at 150 outweighs the z12 centre-score cost, 0.980 -> 0.971); 0 = origina |
| `SR_SPLIT_NOMARK` | wideplay.py:1259 | m148: one emulator: the HUD palette mark (no pass to compare) |
| `SR_SPR_KILL` | wideworker.cpp:1571 |  |
| `SR_SPR_PAL1` | wideworker.cpp:1583 | m188: back to m179 (m180's 3 / 1 kept the guard on ~29% of Plant Kingdom: far objects - vine tubes, springs, p |
| `SR_SPR_PAL2` | wideworker.cpp:1583 | m188: back to m179 (m180's 3 / 1 kept the guard on ~29% of Plant Kingdom: far objects - vine tubes, springs, p |
| `SR_SPR_VRAM1` | wideworker.cpp:1584 |  |
| `SR_SPR_VRAM2` | wideworker.cpp:1584 |  |
| `SR_SRAMAP` | wideplay.py:2496 |  |
| `SR_SRATASK` | wideworker.cpp:841 |  |
| `SR_SRA_BD2` | wideplay.py:3768 |  |
| `SR_SRA_BDLINES` | wideplay.py:2423 | Addendum 81: SRA backdrop vertical = parallax over the stage height: picture top at the stage top, |
| `SR_SRA_BDNOCUT` | wideplay.py:2477 |  |
| `SR_SRA_BDNOEASE` | wideplay.py:2464 | Addendum 112: an accepted jump of the picture (anchor moved to the other DS screen: |
| `SR_SRA_BDNOHOLD` | wideplay.py:2459 |  |
| `SR_SRA_BDNOHYST` | wideplay.py:2432 |  |
| `SR_SRA_BDONEBAND` | wideplay.py:2125 | m196 (user: Coral Cave drawn with a bright cyan water band): some Rush Adventure |
| `SR_SRA_BDPARALLAX` | wideplay.py:2427 | Addendum 84: anchor to the DS: the picture row the DS shows at the middle of the screen Sonic is on |
| `SR_SRA_BDTABLE` | wideplay.py:2439 |  |
| `SR_SRA_BDXLEFT` | wideplay.py:2529 | Addendum 86: zoomed picture anchored at the DS screen's |
| `SR_SRA_BDXOLD` | wideplay.py:2518 | Addendum 119: each row's own engine's BG1 X |
| `SR_SRA_BDZ` | wideplay.py:3763 |  |
| `SR_SRA_BDZOOM` | wideplay.py:2424 | zoom as Rush's 256-wide pictures (x and y) # picture bottom at the stage bottom; never wraps vertically (sidew |
| `SR_SRA_BDZOOMED` | wideplay.py:3768 |  |
| `SR_SRA_BD_DS` | wideplay.py:2549 | m168 (user: the picture seen once, scrolling from its top-left, zoom allowed): |
| `SR_SRA_BOLD` | wideplay.py:2777 | m196 (user: Coral Cave water line floating under water): the capture places engine B's |
| `SR_SRA_BOSSWIDE` | wideplay.py:1741 | m225 |
| `SR_SRA_EXTHEAP` | wideworker.cpp:1035 |  |
| `SR_SRA_FLOATFROM` | wideworker.cpp:633 |  |
| `SR_SRA_FLOATTAILUP` | wideworker.cpp:649 |  |
| `SR_SRA_FORCE_ITEM` | wideworker.cpp:971 | test (m168): every monitor gives item N (dispatcher 0x0217428C, r2 = type: 6 barrier, 7 thunder barrier) |
| `SR_SRA_GIVESHIELD` | wideworker.cpp:984 | test: "frame:routine" (0x0200FD28 barrier / 0x0200FD78 thunder) |
| `SR_SRA_HOLD16` | wideworker.cpp:1025 | debug: hold a player u16 field |
| `SR_SRA_JUMP` | wideworker.cpp:866 | Addendum 77: the stage loader itself (table 0x0210DCC0 index), so hub/sailing entries load the chosen stage to |
| `SR_SRA_LIST` | wideworker.cpp:898 | Addendum 89: wider (320/400) desyncs workers (stage 11, deterministic): kept at 256 / 240 until the draw-side  |
| `SR_SRA_LIST16` | wideworker.cpp:899 | test: the ring list (margin 16) widened by its own amount (-1 = lm) |
| `SR_SRA_LISTCHK` | wideworker.cpp:1554 | debug: SRA overlay object list (head/tail at [[0x02189ea0]]) |
| `SR_SRA_NOFLOAT` | wideworker.cpp:633 |  |
| `SR_SRA_NOHUDIDS` | wideplay.py:2789 | m213: HUD past the DS's 128 sprites |
| `SR_SRA_NOJUMP` | wideworker.cpp:840 |  |
| `SR_SRA_NOSTRIPX` | wideplay.py:2787 | m196: Rush Adventure water surface lines across the view (as Rush 1's Water Palace) |
| `SR_SRA_NOSUPERMODEL` | wideworker.cpp:552 |  |
| `SR_SRA_OR32` | wideworker.cpp:1024 | debug: OR bits into player u32 fields |
| `SR_SRA_PAGES` | wideworker.cpp:854 |  |
| `SR_SRA_PPOS` | wideworker.cpp:911 | debug (m207) |
| `SR_SRA_SPAWN` | wideworker.cpp:893 |  |
| `SR_SRA_SUPEREDGE` | wideworker.cpp:623 |  |
| `SR_SRA_SUPEROFF` | wideworker.cpp:997 | test: end Super at this frame |
| `SR_SRA_TAILOLD` | wideworker.cpp:660 |  |
| `SR_SRA_TOMON` | wideworker.cpp:973 | test (m168): put the player on the nearest monitor (collision callback +0x23C = 0x021701EC) |
| `SR_SRA_TOMON_ANY` | wideworker.cpp:973 | test (m168): put the player on the nearest monitor (collision callback +0x23C = 0x021701EC) |
| `SR_SRA_TP` | wideworker.cpp:912 | only in stage play |
| `SR_SRA_VIS` | wideworker.cpp:898 | Addendum 89: wider (320/400) desyncs workers (stage 11, deterministic): kept at 256 / 240 until the draw-side  |
| `SR_SRA_WARP` | wideworker.cpp:966 | test helper (m176): one-shot warps X0:DX:DY,... (X0 < 0: at frame -X0) |
| `SR_STANDIN_COL` | wideplay.py:3044 |  |
| `SR_STANDIN_LOW` | wideplay.py:3049 |  |
| `SR_STANDIN_R` | wideplay.py:3020 | so both showed: a doubled object, split where it crosses the band seam. |
| `SR_STANDIN_WIN` | wideplay.py:3022 | (window: stand-ins are connected to long ropes / masts: whole band) # within 40 px of the band's 3D, in the |
| `SR_STATE_DIR` | wideplay.py/wideworker.cpp:3863 | F5/F9 save states (Addendum 38) |
| `SR_STATE_NAME` | wideworker.cpp:1239 | one file: every worker runs the same game, only the draw hooks differ |
| `SR_STATE_TAG` | wideworker.cpp:1240 | m223: written at the end of this frame (stock model) |
| `SR_STRIP_TOPCAM` | wideplay.py:3096 | Addendum 118: camera record 1 = engine A, 2 = engine B (as the backdrop |
| `SR_SUPEREDGE_IDX` | wideworker.cpp:765 |  |
| `SR_SUPERMODEL_DIR` | wideworker.cpp:99 |  |
| `SR_SUPER_ALLOWINV` | wideworker.cpp:943 |  |
| `SR_SUPER_BLUETRAIL` | wideplay.py:475 |  |
| `SR_SUPER_BOSSTIMER` | wideworker.cpp:954 | m161: boss fights pause the level timer (hits, phases) while the |
| `SR_SUPER_FLASH` | wideworker.cpp:938 |  |
| `SR_SUPER_GLIDER` | wideworker.cpp:1380 |  |
| `SR_SUPER_GREENEYES` | wideplay.py:157 | Addendum 111: Super Sonic's eyes are red (player pixels only, as Addendum 103) |
| `SR_SUPER_KEEPMATANM` | wideworker.cpp:595 |  |
| `SR_SUPER_KEEPPAUSE` | wideworker.cpp:1020 | m174: Super Sonic / Burning Blaze models (see srSuperTick) |
| `SR_SUPER_LABEL` | wideplay.py:2875 | m179: Burning Blaze's model is drawn: neither her body nor her sprites are recoloured, so no player labelling  |
| `SR_SUPER_LEAP` | wideworker.cpp:1400 | the game's own trick routine runs next frame |
| `SR_SUPER_MASK` | wideplay.py:240 |  |
| `SR_SUPER_NO2D` | wideplay.py:2923 | debug: no 2D sprite recolour |
| `SR_SUPER_NODEADPAL` | wideworker.cpp:610 | m217 (user state: Rush 1, Super Sonic / Burning Blaze died: the next life's Sonic white |
| `SR_SUPER_NOMATANM` | wideworker.cpp:695 |  |
| `SR_SUPER_NOPALSWEEP` | wideworker.cpp:554 | m223 (user state b9e1674b, Rush 1: Sonic still gold-white after a pit death): the game keeps the |
| `SR_SUPER_NORAMPAL` | wideworker.cpp:734 |  |
| `SR_SUPER_NOSHAPE` | wideplay.py:2904 | Addendum 121: per sprite shape (connected, same palette): recolour a shape only when |
| `SR_SUPER_OLDDROP` | wideplay.py:2854 | Addendum 88: the player's own model has translucent pixels (on average 68 of |
| `SR_SUPER_OLDFALLBACK` | wideplay.py:2894 | Addendum 88: only sprites touching the player (aura), not rings/enemies nearby |
| `SR_SUPER_OLDRAMP` | wideplay.py:252 |  |
| `SR_SUPER_OLDRECOLOR` | wideplay.py:2870 | m81: whole 3D layer + every sprite in a 224x160 box (recoloured nearby rings/robots) |
| `SR_SUPER_OLDSHADE` | wideplay.py:174 | Addendum 111: shaded white gloves / socks (bluish grey, e.g. 125,125,158) went khaki: |
| `SR_SUPER_PALANY` | wideworker.cpp:745 | m207 (Blaze crash: stale / freed copies were written over heap headers) |
| `SR_SUPER_PALFORCE` | wideworker.cpp:678 |  |
| `SR_SUPER_RECOLD` | wideworker.cpp:581 |  |
| `SR_SUPER_RESTOREALL` | wideworker.cpp:602 | (gSuperRO: this frame's render object; another / none = the stage was left: its memory is freed or reused) //  |
| `SR_SUPER_TINTFIX` | wideworker.cpp:686 |  |
| `SR_SUPPOS` | wideplay.py:2840 |  |
| `SR_TBOX_PY` | wideplay.py:219 |  |
| `SR_TELEPORT` | wideworker.cpp:1522 |  |
| `SR_TEXFIND` | wideworker.cpp:727 |  |
| `SR_TINT_BYSCREEN` | wideplay.py:2650 | m201 (user: Coral Cave's colours |
| `SR_TRAIL_FN` | wideplay.py:496 | Super Sonic's own gold (the colour function saturates pure blue to lemon) |
| `SR_UWPAL_ANY` | wideplay.py:2057 | m205 (user: Plant Kingdom's underwater colours white): a stage's fade-in / white flash |
| `SR_UW_CPU` | wideplay.py:2607 | Addendum 128: two live palettes on the GPU too (user: Colors Aquarium Park underwater fell back to the CPU ter |
| `SR_UW_FRAC` | wideplay.py:896 | Addendum 120: share of terrain palette entries that must differ before the live palette recolours the terrain |
| `SR_UW_ONEPAL` | wideplay.py:2607 | Addendum 128: two live palettes on the GPU too (user: Colors Aquarium Park underwater fell back to the CPU ter |
| `SR_VGCHK` | wideworker.cpp:370 | debug: is [obj + off] this sprite's graphics address? |
| `SR_VGCHK2` | wideworker.cpp:374 | debug: find the graphics address field |
| `SR_VGTEST` | wideworker.cpp:224 |  |
| `SR_VIEW_NOHOLD` | wideplay.py:1687 | another place / the DS layout) |
| `SR_VPTEST` | wideworker.cpp:159 | test: SR_VPTEST=n: only real slots below n (virtual slots used early) |
| `SR_VRAMMAP` | wideworker.cpp:1593 |  |
| `SR_W3CMP` | wideplay.py:2573 | and the native 3D the placed |
| `SR_W3D_EXPORT` | wideworker.cpp:811 |  |
| `SR_WATER_RECOLOUR` | wideplay.py:2629 | line-12 palette hash changes at the surface. The live palette (end of |
| `SR_WIDE3D` | wideplay.py:714 |  |
| `SR_WIDE_SPAWN` | wideworker.cpp:1315 |  |
| `SR_WIN_SCRIPT` | wideplay.py:3874 | (m231 debug: SR_WIN_SCRIPT=1 opens the window with a script) |
| `SR_WLWORLD` | wideplay.py:337 |  |
| `SR_WSYNC_HOLD` | wideplay.py:2093 | (m200: the level's water row is held while it is off screen) # (held half a second at most: the water left the |
| `SR_WSYNC_JUMP` | wideplay.py:2081 | the water row really changed (a new area): follow at once (m200: > 24 px; smaller runs are camera-lag readings |
| `SR_WSYNC_KEEPEDGE` | wideplay.py:335 | m200: parked at the screen edge (water off screen) and no water row yet: not drawn |
| `SR_WSYNC_LOCK` | wideplay.py:2082 | (readings within 3 px of the row keep it: lag jitter, not the level) |
| `SR_WSYNC_NOBD` | wideplay.py:2174 | m198: two-band backdrop in a water |
| `SR_WSYNC_NOLEVEL` | wideplay.py:2072 | level's water row (s16 at 0x02133B36: Coral Cave 1 = 1728, 2 = 1408, constant |
| `SR_WSYNC_NOLINE` | wideplay.py:2065 | m200: the water line first (the level's water row), then the palette edge # no palette edge on either screen:  |
| `SR_WSYNC_NOMODE` | wideplay.py:2075 | m200: the level's water row = the most common reading of the last 60 frames (rounded) |
| `SR_WSYNC_OFS` | wideplay.py:2787 | m196: Rush Adventure water surface lines across the view (as Rush 1's Water Palace) |
| `SR_WSYNC_SCRCAM` | wideplay.py:332 | m208 (user: Plant Kingdom's water line drawn ~100 px under the surface): without a known surface row the captu |
| `SR_X2` | wideplay.py:539 | resolved per game in main() (Rush 1: on; others: auto) |
| `SR_X2_OFF` | wideplay.py:540 | Addendum 102: 2x ARM9 clock: auto / on / off (Colors) |
| `SR_X2_ON` | wideplay.py:540 | Addendum 102: 2x ARM9 clock: auto / on / off (Colors) |
| `SR_Z6PIC` | wideplay.py:2223 |  |

## debug output

| switch | read in | note |
|---|---|---|
| `SR_AFFLOG` | wideworker.cpp:1737 | debug (Addendum 90): affine BG parameters |
| `SR_ANCHORLOG` | wideplay.py:2686 |  |
| `SR_ANMLOG` | wideworker.cpp:625 |  |
| `SR_AURADBG` | wideplay.py:2896 |  |
| `SR_AURALOG` | wideplay.py:895 | Addendum 121: per frame (frame, 2D sprite pixels recoloured gold, of them outside the player's reach) |
| `SR_AURAOBJLOG` | wideplay.py:453 |  |
| `SR_BANDLOG` | wideplay.py:2172 |  |
| `SR_BANKDBG` | wideplay.py:2745 |  |
| `SR_BANKLOG` | wideplay.py:3010 |  |
| `SR_BANNERLOG` | wideplay.py:401 | 2, 'bars', len(add_), 'pieces added', file=sys.stderr) |
| `SR_BCDBG` | wideplay.py:1507 |  |
| `SR_BDALOG` | wideplay.py:2436 |  |
| `SR_BDCUTLOG` | wideplay.py:2484 |  |
| `SR_BDDUMP` | wideplay.py:2510 |  |
| `SR_BDLOG` | wideplay.py:894 |  |
| `SR_BDTLOG` | wideplay.py:2164 |  |
| `SR_BDXLOG` | wideplay.py:3759 |  |
| `SR_BG1DUMP` | wideworker.cpp:1618 | debug: BG1 maps |
| `SR_BGADUMP` | wideworker.cpp:1615 | m188 (debug): engine A BG VRAM (512 KB) + DISPCNT + BGCNT[4] + scroll |
| `SR_BGDUMP` | wideplay.py:2531 | Addendum 57: backdrop on the GPU |
| `SR_BGLOG` | wideworker.cpp:1798 | debug |
| `SR_BGPALDUMP` | wideplay.py:2582 |  |
| `SR_BLDLOG` | wideplay.py:654 |  |
| `SR_BLENDLOG` | wideplay.py:2571 |  |
| `SR_BMOBJLOG` | wideworker.cpp:1057 |  |
| `SR_BOSSDBG` | wideplay.py:1768 |  |
| `SR_BOSSDUMP` | wideplay.py:3614 |  |
| `SR_BPANEL_DUMP` | wideplay.py:3617 | m231 debug |
| `SR_BPLLOG` | wideplay.py:557 |  |
| `SR_CAMSPIKELOG` | wideplay.py:1689 |  |
| `SR_CAPLOG` | wideworker.cpp:1794 | Addendum 137: display capture / VRAM display / bitmap BG setup per frame (boss arenas) |
| `SR_CARDDBG` | wideplay.py:1893 |  |
| `SR_CARDLOG` | wideworker.cpp:1146 |  |
| `SR_CBDUMP` | wideplay.py:1820 |  |
| `SR_CHECK_DUMP` | wideplay.py:4202 | debug: our picture / the DS's own / difference |
| `SR_CLSLOG` | wideplay.py:1683 |  |
| `SR_COL_SUPERDBG` | wideworker.cpp:1167 |  |
| `SR_COL_WATCHP` | wideworker.cpp:1180 | debug (Addendum 121): write watch on the live player object |
| `SR_COMPLOG` | wideplay.py:4167 | m183 (development): compose ms per frame |
| `SR_CRASHDUMP` | wideworker.cpp:1612 | Addendum 118: game crash detector (data abort / undefined instruction) |
| `SR_D3CENTLOG` | wideplay.py:3224 |  |
| `SR_D3DUMP` | wideplay.py:3257 |  |
| `SR_D3GAPLOG` | wideplay.py:2954 | debug (Addendum 112): rows inside the player's 3D box with fewer pixels than both neighbours' half |
| `SR_D3LOG` | wideplay.py:1337 |  |
| `SR_D3PASSDUMP` | wideplay.py:2663 |  |
| `SR_D3PASSDUMP_AT` | wideplay.py:2663 |  |
| `SR_DBG3DY` | wideworker.cpp:904 |  |
| `SR_DECORLOG` | wideplay.py:2675 | 256 - vy, int(huds[0][2].sum()), int(huds[1][2].sum()), int(huds[0][3].sum()), int(huds[1][3].sum()), file=sys |
| `SR_DECORROWLOG` | wideplay.py:1568 | screen's top rows looked full-width) were |
| `SR_DESCLOG` | wideplay.py:3935 | m231 debug |
| `SR_DESCSHOT` | wideplay.py:3936 | m231 debug: the drawn list as one picture (logical px) |
| `SR_DRAWLOG` | wideplay.py:2790 | debug (m218): every entry drawn into the view this frame, with the camera |
| `SR_DSDUMP` | wideplay.py:1696 | m232/m233 debug: both DS screens + header (any scene) |
| `SR_DUMP_AT` | wideworker.cpp:1856 |  |
| `SR_DUMP_FILE` | wideworker.cpp:1856 |  |
| `SR_EDGELOG` | wideworker.cpp:1784 | debug (m176) |
| `SR_ENTDUMP` | wideplay.py:2795 |  |
| `SR_ENTLOG` | wideplay.py:2682 |  |
| `SR_EXTPALDUMP` | wideworker.cpp:1608 | debug: all BG extended palettes (2 engines x 4 slots x 16 x 256) |
| `SR_EXTPALDUMP_AT` | wideworker.cpp:1608 | debug: all BG extended palettes (2 engines x 4 slots x 16 x 256) |
| `SR_FBLOG` | wideplay.py:709 |  |
| `SR_FLLOG` | wideworker.cpp:645 |  |
| `SR_FREELOG` | wideworker.cpp:1015 |  |
| `SR_GCLOG` | wideplay.py:3741 |  |
| `SR_GLITCHLOG` | wideplay.py:3302 | debug (Addendum 124): a frame that disagrees with the previous one shifted by the camera move |
| `SR_HEAPINITLOG` | wideworker.cpp:1041 |  |
| `SR_HEAPLOG` | wideworker.cpp:1606 |  |
| `SR_HIRES_SAVE` | wideplay.py:1707 | debug (m194) |
| `SR_HUDDBG` | wideplay.py:2674 |  |
| `SR_HUDFILLLOG` | wideplay.py:3083 |  |
| `SR_HUDIDLOG` | wideplay.py:2265 |  |
| `SR_INTROLOG` | wideplay.py:1715 |  |
| `SR_IRQLOG` | wideworker.cpp:1613 | debug (Addendum 118) |
| `SR_JITLOG` | wideworker.cpp:49 |  |
| `SR_KEEP_TRACE` | wideworker.cpp:1547 | Addendum 117: side / lower workers draw no BG picture (only their sprite / 3D capture is used) |
| `SR_KILLLOG` | wideworker.cpp:1045 | debug (m201): Colors enemy kill callback |
| `SR_LAYDUMP` | wideplay.py:2833 | m188 (debug): this frame's 3D / sprite layers |
| `SR_LAYDUMP_OUT` | wideplay.py:2833 | m188 (debug): this frame's 3D / sprite layers |
| `SR_LAYLOG` | wideplay.py:1610 |  |
| `SR_LINEDBG` | wideplay.py:1713 |  |
| `SR_LINEDUMP` | wideplay.py:2579 |  |
| `SR_LINEDUMP_OUT` | wideplay.py:2579 |  |
| `SR_LINELOG` | wideplay.py:655 |  |
| `SR_LODUPLOG` | wideplay.py:3067 | debug (Addendum 122): lower-worker sprite pixels filled right next to a main sprite of the same colour |
| `SR_LOGDIR` | wideworker.cpp/workerlib.py:438 |  |
| `SR_MKDBG` | native2d.py:33 |  |
| `SR_N3RECLOG` | wideplay.py:2950 |  |
| `SR_NHLOG` | wideplay.py:2314 |  |
| `SR_OAMDUMP` | wideworker.cpp:1735 | raw OAM per frame + DS camera (debug) |
| `SR_OAMDUMP_PID` | wideworker.cpp:1735 | raw OAM per frame + DS camera (debug) |
| `SR_OAMLOG` | wideworker.cpp:1734 | OAM entries in use per engine (Addendum 36) |
| `SR_OBJDUMP` | wideplay.py:2666 |  |
| `SR_OBJDUMPC` | wideplay.py:2671 |  |
| `SR_OBJDUMP_FROM` | wideplay.py:2666 |  |
| `SR_OBJMASKLOG` | wideplay.py:3246 | per-frame sprite mask (8x8 blocks) + view, for pop-in/flicker analysis (Addendum 36) |
| `SR_OBJVDUMP` | wideplay.py:3255 |  |
| `SR_OBJVRAMLOG` | wideworker.cpp:1785 | debug (m176): engine A / B OBJ VRAM: mapped 16 KB pages and 1 KB blocks in use (not all zero) |
| `SR_OWNLOG` | wideworker.cpp:1465 | debug: objects owned by the player (+0x88) |
| `SR_P2DUMP` | wideworker.cpp:1729 |  |
| `SR_P2_DBG` | wideworker.cpp:386 | 0x02032AF8: the affine group's 4 params written |
| `SR_P2_LATELOG` | wideworker.cpp:1640 | m194 (user: Rush 1's giant goal ring sometimes drawn in broken strips): |
| `SR_P2_LOG` | wideworker.cpp:1630 | Phase 2: per frame |
| `SR_P2_LOGONLY` | wideworker.cpp:888 | Phase 2: one sprite pass for the view |
| `SR_P2_LOGRAW` | wideworker.cpp:1631 | completed lists (SR_P2_LOGRAW: per emulated frame) |
| `SR_P2_OBJDBG` | wideworker.cpp:357 |  |
| `SR_P2_POSTLOG` | wideworker.cpp:330 |  |
| `SR_P2_REGLOG` | wideworker.cpp:441 | m151: SR_P2_REGLOG=file: every probe hit's registers |
| `SR_PALDBG` | wideworker.cpp:272 |  |
| `SR_PALDUMP` | wideplay.py/wideworker.cpp:2657 |  |
| `SR_PALLOG` | wideplay.py:2580 |  |
| `SR_PARKLOG` | wideplay.py:2705 |  |
| `SR_PCMLOG` | wideplay.py:4142 |  |
| `SR_PDUMP` | wideworker.cpp:970 | debug: player struct per frame |
| `SR_PLLOG` | wideworker.cpp:1777 | debug |
| `SR_PLYLOG` | wideworker.cpp:345 |  |
| `SR_POLYDUMP` | wideplay.py/wideworker.cpp:471 |  |
| `SR_PUDBG` | wideworker.cpp:1055 |  |
| `SR_R1CLIPDBG` | wideplay.py:2972 |  |
| `SR_R1DBG` | wideplay.py:3236 |  |
| `SR_R1PALLOG` | wideworker.cpp:1808 | debug (m201): Rush 1 palette table full |
| `SR_R1_BANKFRONTLOG` | wideplay.py:1594 |  |
| `SR_R1_BONLYLOG` | wideplay.py:2773 | see the whole view, so a bottom-engine world sprite with |
| `SR_R1_DECORLOG` | wideplay.py:1420 | m162: the cloud bank is built from world sprites too; tell its |
| `SR_R1_HURTLOG` | wideworker.cpp:1484 |  |
| `SR_R1_PLLOG` | wideworker.cpp:1485 | debug (m224) |
| `SR_R1_POSLOG` | wideworker.cpp:1494 | debug (m233): Rush player world px every N frames |
| `SR_R1_ROWLOG` | wideplay.py:1420 | m162: the cloud bank is built from world sprites too; tell its |
| `SR_RAMDUMP` | wideworker.cpp:1624 | debug: main RAM at one frame (m174: + the extended RAM) |
| `SR_RAMDUMP_AT` | wideworker.cpp:1615 | m188 (debug): engine A BG VRAM (512 KB) + DISPCNT + BGCNT[4] + scroll |
| `SR_RAMDUMP_DIR` | wideworker.cpp:1627 |  |
| `SR_RAMDUMP_DTCM` | wideworker.cpp:1627 |  |
| `SR_RAMDUMP_EVERY` | wideworker.cpp:1624 | debug: main RAM at one frame (m174: + the extended RAM) |
| `SR_RAMDUMP_LIST` | wideworker.cpp:1625 | debug (Addendum 90): main RAM at each listed frame -> SR_RAMDUMP_DIR/ram_<frame>.bin |
| `SR_RAMDUMP_PERW` | wideworker.cpp:1627 |  |
| `SR_RAMDUMP_VRAM` | wideworker.cpp:1627 |  |
| `SR_REALDUMP` | wideplay.py:4229 |  |
| `SR_RYLOG` | wideplay.py:2520 |  |
| `SR_SAVE` | wideworker.cpp:796 |  |
| `SR_SAVE_DS` | wideplay.py:4169 |  |
| `SR_SAVE_REF` | wideplay.py:4114 | debug: the plain DS reference worker's screens |
| `SR_SAVE_WRITE` | wideworker.cpp:796 |  |
| `SR_SCENELOG` | wideplay.py:1757 |  |
| `SR_SCNLOG` | wideworker.cpp:912 | only in stage play |
| `SR_SCRDUMP` | wideplay.py:829 |  |
| `SR_SCREENDUMP` | wideplay.py:839 |  |
| `SR_SCREENLOG` | wideplay.py:843 |  |
| `SR_SCRLOG` | wideplay.py:811 |  |
| `SR_SEAM3DLOG` | wideplay.py:2804 |  |
| `SR_SEAMLOG` | wideplay.py:897 | Addendum 89: sprite seam audit -> SR_SEAMLOG file (frame D1 D2 engine pixels mismatched) |
| `SR_SHLOG` | wideworker.cpp:1444 |  |
| `SR_SHOTAT` | wideplay.py:3982 |  |
| `SR_SHOT_EVERY` | wideworker.cpp:802 |  |
| `SR_SPRLOG` | wideworker.cpp:164 |  |
| `SR_SRADBG` | wideworker.cpp:873 |  |
| `SR_SRA_HITLOG` | wideworker.cpp:959 |  |
| `SR_SRA_SHLOG` | wideworker.cpp:972 |  |
| `SR_STANDINDUMP` | wideplay.py:3053 |  |
| `SR_STANDINDUMP_OUT` | wideplay.py:3055 |  |
| `SR_STANDINLOG` | wideplay.py:3057 |  |
| `SR_SUPERDROPLOG` | wideplay.py:2850 |  |
| `SR_SUPERLOG` | wideworker.cpp:570 |  |
| `SR_SUPER_SAVEASIS` | wideworker.cpp:1240 | m223: written at the end of this frame (stock model) |
| `SR_SUPLOG` | wideworker.cpp:1783 | debug: Super / pause transitions |
| `SR_SYNCLOG` | wideplay.py:1771 | Addendum 112: desync check in the arenas too |
| `SR_TALLYLOG` | wideplay.py:3188 |  |
| `SR_TASKLOG` | wideworker.cpp:1014 |  |
| `SR_TIMELOG` | wideplay.py:710 |  |
| `SR_TINTLOG` | wideplay.py:2658 |  |
| `SR_TRACE_DIR` | wideworker.cpp:802 |  |
| `SR_TRACE_REGADD` | workerlib.py:33 | plus test hooks from the environment |
| `SR_TRAILLOG` | wideplay.py:502 |  |
| `SR_TVLOG` | wideplay.py:3251 | terrain visibility per frame (Addendum 36): flicker finder |
| `SR_UWLOG` | wideplay.py:2608 |  |
| `SR_VDBG` | wideplay.py:4150 |  |
| `SR_VGDBG` | wideworker.cpp:227 |  |
| `SR_VIEWLOG` | wideplay.py:3869 |  |
| `SR_VPADJLOG` | wideworker.cpp:187 |  |
| `SR_VPDUMP` | wideworker.cpp:1728 | debug (m193) |
| `SR_VPLOADLOG` | wideworker.cpp:175 |  |
| `SR_VRAMDUMP` | wideworker.cpp:1619 | debug (Addendum 86): engine A BG VRAM (512 KB), DISPCNT, BG0-3CNT, BG palettes A |
| `SR_WATCH` | wideworker.cpp:1552 |  |
| `SR_WATCHA` | wideworker.cpp:1016 |  |
| `SR_WLDBG` | wideplay.py:348 |  |
| `SR_WLINELOG` | wideplay.py:3758 |  |
| `SR_WSYNCLOG` | wideplay.py:2606 |  |
| `SR_X2LOG` | wideplay.py:4131 |  |
| `SR_Z6LOG` | wideplay.py:2232 |  |
| `SR_ROM_JP` | wideworker.cpp | m316: set by workerlib for the Japanese Sonic Colors (address shifts, JA()) |
| `SR_ARENA_MATCHSPR=1` | wideplay.py | m316: old arena side-fill match (sprites included) |
