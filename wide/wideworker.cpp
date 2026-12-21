#include <chrono>
#include <set>
#include <cmath>
#include <algorithm>
// Minimal headless runner for the trace oracle: boots a ROM (FreeBIOS, direct boot) and runs N frames.
// Usage: headless rom.nds frames [script]   script lines: "<frame> <keys>" with keys from A B s(elect) S(tart) R L U D r l
#include <unistd.h>
#include <signal.h>
#ifndef _WIN32
#include <sys/time.h>
#endif
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>
#include <sstream>
#include <memory>
#include <map>
#include <cstring>
#include <string>
#include "NDS.h"
#include "Savestate.h"
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif
#include "TraceOracle.h"
#include "NDSCart.h"
#include "Args.h"
// m215 (performance): every getenv() call site reads its variable once and keeps the answer (the worker never changes its environment).
// Hot paths (sprite capture per entry, hooks, per-frame checks) called getenv() ~160 times per frame, each a scan of the environment.
template <int N> static inline const char* srEnvAt(const char* k) { static const char* v_ = ::getenv(k); return v_; }
#define getenv(k) srEnvAt<__COUNTER__>(k)
static inline bool colStageTag(const char* t) { return t[0] == 'z' || t[0] == 'm' || (t[0] == 'r' && t[1] == 'z'); }   // Addendum 113: Colors stage tags: zXY / ztN (tutorials) / mZN (missions) / rzXY (extra)
extern int ClipXPx; extern bool BackdropUnshift;
// m316: the Japanese Sonic Colors (BXSJ) is the US program (BXSE) with three constant shifts: up to 0x020374EC the same, -4 up to
// 0x020FCAD8, -0x20 above (code, data, bss and every overlay; level / model / graphics files are identical). Every address constant in this
// file is a US one and goes through JA(); SR_ROM_JP is set by workerlib from the ROM header, so tables built before main() are right too.
static const bool gJp = getenv("SR_ROM_JP") != nullptr;
static inline uint32_t JA(uint32_t a) { return !gJp || a < 0x020374ECu || a >= 0x021A0000u ? a : a < 0x020FCAD8u ? a - 4 : a - 0x20; }
static inline uint32_t JBL(uint32_t at, uint32_t w) { if (!gJp) return w; const uint32_t t_ = at + 8 + (uint32_t)((int32_t)(w << 8) >> 6); return (w & 0xFF000000u) | (((JA(t_) - JA(at) - 8) >> 2) & 0xFFFFFFu); }   // a US BL / B word at US address 'at'
namespace melonDS { extern int Shift2DX; extern bool Shift2DObj; extern bool HideTranslucent3D; extern bool SuperTex3D; extern bool SeamNoEdge; extern bool LatchShift3D; extern bool NewList3D; extern void (*ListStart3D)(); extern int PendShift3DY, PendTag3D; extern int ShownShift3DY; extern int Tag3D; extern u32 ExtMainRAM; extern u8* AObjExtMem; extern int Shift3DX, Shift3DY; extern bool BoxTestNoShift; extern int BoxTestWideX, BoxTestWideY; namespace TraceOracle { extern u32 FrameCapCnt; extern bool CapNH; extern u32 CapObjNH[2][192*256]; extern bool HookMapDirty; extern bool SkipBitmapObj; extern u32 BitmapObjPx; extern bool SkipBG; extern bool BGOnlyA; extern bool NoRender; extern FILE* RAllFile; extern u32 FreeFn[8]; extern int FreeFnN; extern u64 FreeCycles; extern u32 FreeSP; extern u64 IdleCycles; extern bool HideHudPal; extern bool HudAnyPal; extern int HudPalMax; extern bool HooksOff; extern u32 HookSkipR4; void AddPokeAtPC(u32 pc, u32 addr, u32 expect, u32 value); void SetWatch(u32 addr, u32 len); void SetPcMod(u32 pc, u32 addr, u32 value, int mode); void SetPcCallback(u32 pc, void (*fn)(u32*, u32)); } }
static int Off3 = 0, Off3Shown = 0;   /* Addendum 122: the 3D read after a frame was drawn with the previous frame's geometry (1-frame 3D latency) - and so with the previous Off3 */   // 3D band offset in view rows (Addendum 39)
using namespace melonDS;
static int gInterpLeft = 0; static bool gArenaJit1 = false;   // Addendum 137: display-capture boss arenas need instruction-exact JIT timing (block size 1)   // Addendum 137: frames left on the interpreter after a stage / arena load (JIT timing scrambled the Rush Adventure boss HUD)
static inline void jitSync_(melonDS::NDS& n_) {   // Addendum 125: a newly hooked PC must leave compiled code: recompile before the frame
#ifdef JIT_ENABLED
    if (melonDS::TraceOracle::HookMapDirty) { if (n_.IsJITEnabled()) n_.JIT.ResetBlockCache(); melonDS::TraceOracle::HookMapDirty = false; }
    { static JITArgs ja0_; static bool have_ = false; static int mode_ = 0;   // mode: 0 normal JIT, 1 JIT block size 1 (arenas), 2 interpreter (load guard)
      if (n_.IsJITEnabled() && !have_) { have_ = true; ja0_.FastMemory = getenv("SR_JIT_FASTMEM") != nullptr; ja0_.MaxBlockSize = getenv("SR_JIT_BLOCK") ? atoi(getenv("SR_JIT_BLOCK")) : 32; }
      if (have_) {
        int want_ = gInterpLeft > 0 ? 2 : ((gArenaJit1 && !getenv("SR_NO_ARENA_JIT1")) ? 1 : 0);
        if (want_ != mode_) {
            if (want_ == 2) n_.SetJITArgs(std::nullopt);
            else { JITArgs a_ = ja0_; if (want_ == 1) a_.MaxBlockSize = 1; n_.SetJITArgs(a_); n_.JIT.ResetBlockCache(); }
            if (getenv("SR_JITLOG")) fprintf(stderr, "JIT mode %d -> %d\n", mode_, want_);
            mode_ = want_; }
        if (gInterpLeft > 0) gInterpLeft--; } }
    { static const int ev_ = getenv("SR_JIT_RESET_EVERY") ? atoi(getenv("SR_JIT_RESET_EVERY")) : 0; static int c_ = 0; if (ev_ > 0 && ++c_ % ev_ == 0 && n_.IsJITEnabled()) n_.JIT.ResetBlockCache(); }   // debug (Addendum 137)
#else
    (void)n_;
#endif
}
static melonDS::NDS* g3N_ = nullptr; static int g3Mode_ = 0; static bool g3On_ = false; static s32 g3vx_ = 0, g3vy_ = 0;   // Addendum 122: 3D shift per display list
u32 gGsP_ = 0, gGsR1_ = 0, gGsOn_ = 0, gGsCall_ = 0, gR1Call_ = 0, gR1On_ = 0;   // m168: one-shot game routine call from the SRA player task
static inline u32 mo9(u32 a) { u32 o = a & 0xFFFFFF; return (o - 0x400000u < melonDS::ExtMainRAM) ? o : (o & 0x3FFFFF); }   // offset into nds.MainRAM as the ARM9 sees it
// m316 (GitHub issue 2): world px per 256 screen px in Colors' stages. The unmodified game draws its stages 1:1 (BG2 / BG3 affine pa = 256). The
// ROM this port was made with carries a zoom-out patch (pa = 340, sprites and 3D scaled to match), and 340 was built in here: with the
// original ROM every sprite and 3D model was drawn off its place against the terrain. Read from the game's own BG registers in stages.
static int gColPa = 256;   // (set from the ROM's code at the first frame; the original game is 1:1)
static void listStart3D_() {   // first vertex of a new list: view minus the camera this list is built with (the list straddles frame ends: SRA had 267 of ~274
    if (!g3N_ || !g3Mode_) return;   // polygons submitted before the worker's per-frame update, so half of a frame's 3D was shifted for the previous camera: split / doubled objects)
    if (!g3On_) { melonDS::Shift3DX = 0; melonDS::Shift3DY = 0; return; }
    auto rd_ = [](u32 a) -> s32 { return *(s32*)(g3N_->MainRAM + (mo9(a) & ~3u)); };
    if (g3Mode_ == 1) { s32 cx = rd_(JA(0x02133ACC)) >> 12, cy = rd_(JA(0x02133AD0)) >> 12; melonDS::Shift3DX = g3vx_ - cx; melonDS::Shift3DY = g3vy_ - cy; }
    else { const u32 CB = JA(0x02163EC4); s32 cx = rd_(CB + 0x2C) >> 12, cy = rd_(CB + 0x30) >> 12; melonDS::Shift3DX = (g3vx_ - cx) * 256 / gColPa; melonDS::Shift3DY = g3vy_ - cy; }
    { static const bool d_ = getenv("SR_MIDLIST") != nullptr; if (d_) fprintf(stderr, "LISTCB s %d %d\n", melonDS::Shift3DX, melonDS::Shift3DY); } }
static melonDS::NDS* gProfNDS = nullptr; static std::map<unsigned, unsigned>* gProf = nullptr; static volatile int gProfOn = 0;   // debug: SR_PCPROF ARM9 PC sampler
#ifndef _WIN32
#define PROF_SETUP() if (getenv("SR_PCPROF")) { gProfNDS = &nds; gProf = new std::map<unsigned, unsigned>(); signal(SIGPROF, profTick); itimerval it_{{0, 500}, {0, 500}}; setitimer(ITIMER_PROF, &it_, nullptr); }
#else
#define PROF_SETUP() if (getenv("SR_PCPROF")) { gProfNDS = &nds; gProf = new std::map<unsigned, unsigned>(); }
#endif
static void profTick(int) { if (gProfNDS && gProfOn) { unsigned pc = gProfNDS->ARM9.R[15] & ~3u; (*gProf)[pc | (gProfNDS->ARM9.Halted ? 1 : 0)]++; } }
static inline bool inRam9(u32 a) { return (a >= 0x02000000 && a < 0x023FF000) || (melonDS::ExtMainRAM && a >= 0x02400000 && a - 0x02400000 < melonDS::ExtMainRAM); }   // Addendum 122: main RAM incl. the extended window
static u32 gHeapFree = 0xFFFFFFFF, gHeapBig = 0xFFFFFFFF; static bool gMemLow = false; static int gMemLvl = 0; static u32 gHeap2Free = 0xFFFFFFFF, gHeap2Big = 0xFFFFFFFF;   // gMemLow: memory guard (Addendum 119): object ranges back to the DS values while the game heap is low   // Addendum 119: game heap (free bytes, largest free block), previous frame
// ---------------------------------------------------------------- Phase 2 (PHASE2_SINGLE_EMULATOR.md): one sprite pass for the whole view
// Rush 1 engine-A OAM builder (0x02032960..0x02032C3C): the clip against the DS screen is widened to the view (W x H) by masking the
// compared register around the two compares, and every emitted entry is recorded with its full-precision position (no 9-bit X, no
// 128-entry limit). SR_P2=1 on the centre top worker only (SR_CLIPX=0, SR_A_HALF=0); the engine-A sprite camera becomes the view's top-left.
struct P2Ent { s32 x, y; u16 a0, a1, a2, pad; u32 mgr; s16 aff[4]; s32 cvx = 0, cvy = 0; bool nearP = false; s32 ccx = 0; };   // aff: pa pb pc pd (8.8) of an affine entry; cvx/cvy (m215, not exported): the view the entry was built with
static const size_t P2OUT = 28;   // exported entry size (x .. aff)
static void p2Pack(const std::vector<P2Ent>& v, std::vector<u8>& o) { o.resize(v.size() * P2OUT); for (size_t k = 0; k < v.size(); k++) memcpy(o.data() + k * P2OUT, &v[k], P2OUT); }
// m194 (user state: Super Sonic lost his rings to a mine in Colors' hang-glider section): the glider's hit handler scatters the rings
// (bl 0x02147558 at 0x0218AE00, r0 = player, r1 = rings) and zeroes the count, past the Super body defence. While Super: no rings are
// scattered and the count is put back after the call. The overlay code is checked every call. SR_COL_SUPER_GLIDERRINGS=1: off.
static bool gColSuperNow = false; static melonDS::NDS* gColN = nullptr; static int gColRingSave = -1; static u32 gColRingAt = 0;
static bool colGlOK() { return gColN && *(const u32*)(gColN->MainRAM + (JA(0x0218adfc) - 0x02000000)) == 0xe1d11ff6u && *(const u32*)(gColN->MainRAM + (JA(0x0218ae00) - 0x02000000)) == JBL(0x0218ae00, 0xebfef1d4u); }
static bool colScOK() { return gColN && *(const u32*)(gColN->MainRAM + (JA(0x02147558) - 0x02000000)) == 0xe92d4ff0u && *(const u32*)(gColN->MainRAM + (JA(0x0214755c) - 0x02000000)) == 0xe24dd00cu; }   // push {r4-r11, lr}; sub sp, sp, #12
static void colGlHit(u32* R, u32) { if (!gColSuperNow || !colScOK() || R[0] < 0x02000000 || R[0] >= 0x02800000) return; if (gColRingSave < 0) { gColRingAt = R[0] + 0x6F6; gColRingSave = *(u16*)(gColN->MainRAM + ((gColRingAt - 0x02000000) & 0xFFFFFF)); } R[1] = 0; }
// m251 (user state 5079cc09: Super Sonic lost all rings to a glider mine again): the call-site hook at 0x0218AE00 sits inside a JIT block and no
// longer fired; the scatter routine's entry 0x02147558 (r0 = player, r1 = rings to scatter) does. While Super: nothing scattered (r1 = 0) and the
// count saved here is put back by the worker right after the frame (colGlRestore). Any caller is covered (glider mine 0x0218AE00, 0x0215EAC0 / 0x0215EAD0).
static s32 gColSpW = 0; static std::map<u32, u32> gColFlwW;   // m253: Colors spawn widening (px) and the group managers already widened
static void colFlwMgr(u32* R, u32) {   // m253 (user: 2 of 3 flowers invisible but lockable): flower group manager update 0x021860DC. The manager deletes itself
    // when the game camera x is past its flowers' x range by its margin [+0x17C] (camX >= max + m, camX + 256 <= min - m), and the flowers wait
    // (handler 0x021866C0) for table 0x0218D980[idx] = their manager. With the spawn range widened the flowers outlive the manager (or the
    // manager is spawned early and deletes itself at once): flowers alive, never activated, invisible (still homing targets). The margin
    // gets the same widening as the spawn range, once per manager.
    if (!gColN || R[0] < 0x02000000 || R[0] >= 0x02400000 + melonDS::ExtMainRAM) return;
    u8* M_ = gColN->MainRAM;
    if (*(u32*)(M_ + 0x1860dc) != 0xe92d4008u || *(u32*)(M_ + 0x1860ec) != 0xe590e17cu || *(u32*)(M_ + 0x186104) != 0xe15c0002u) return;
    u32* m_ = (u32*)(M_ + (mo9(R[0] + 0x17c) & ~3u));
    static const bool lg_ = getenv("SR_FLWLOG") != nullptr;
    if (lg_) { const s32 cx_ = *(s32*)(M_ + 0x1203bc), mn_ = *(s32*)(M_ + (mo9(R[0] + 0x174) & ~3u)), mx_ = *(s32*)(M_ + (mo9(R[0] + 0x178) & ~3u)), mg_ = (s32)*m_;
        static int fc_ = 0; fprintf(stderr, "FLWMGR n%d obj %08x cam %d min %d max %d margin %d kill %d\n", fc_++, R[0], cx_ >> 12, mn_ >> 12, mx_ >> 12, mg_ >> 12, (int)(cx_ >= mx_ + mg_ || cx_ + 0x100000 <= mn_ - mg_)); }
    if (gColSpW <= 0 || getenv("SR_COL_FLWOLD")) return;
    auto it_ = gColFlwW.find(R[0]); if (it_ != gColFlwW.end() && it_->second == *m_) return;
    *m_ += (u32)gColSpW << 12; gColFlwW[R[0]] = *m_; }
static u32 gColAtkP = 0;   // m270: the player the Super attack mods (SetPcMod at 0x02140B54) write into
static void colAtkGuard(u32*, u32) {   // m270: runs before those mods at every pair check: if the player died / was freed inside the frame, the mods go off at once
    if (!gColAtkP || !gColN) return; u8* M_ = gColN->MainRAM; const u32 P_ = gColAtkP;
    const bool ok_ = *(u32*)(M_ + 0x120850) == P_ && *(u16*)(M_ + ((P_ - 0x10 - 0x02000000) & 0xFFFFFF)) == 0x5544 && *(u32*)(M_ + ((P_ + 0xFC - 0x02000000) & 0xFFFFFC)) == 0x0201BE24u;
    if (!ok_) { for (u32 o_ : {0x5DCu, 0x5D8u, 0x59Au, 0x5C4u, 0x584u}) melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P_ + o_, 0, 0); gColAtkP = 0; static int n_ = 0; if (n_++ < 5) fprintf(stderr, "COLATKGUARD player %08x gone: Super attack mods off\n", P_); } }
static u32 gPcLogLo = 0, gPcLogHi = 0xFFFFFFFF;   // m271 (debug): SR_PCLOGAT=pc[:r0lo:r0hi] logs r0-r3, lr and the stack top when the ARM9 reaches pc
static void pcLogAt(u32* R, u32 pc) { static const int rg_ = getenv("SR_PCLOGREG") ? atoi(getenv("SR_PCLOGREG")) : 0; if (!gColN || R[rg_] < gPcLogLo || R[rg_] >= gPcLogHi) return; static int n_ = 0; if (n_++ > 400) return; u8* M_ = gColN->MainRAM; const u32 sp_ = R[13];
    fprintf(stderr, "PCLOG pc %08x r0 %08x r1 %08x r2 %08x r3 %08x r4 %08x r5 %08x r6 %08x r7 %08x lr %08x sp %08x stk", pc, R[0], R[1], R[2], R[3], R[4], R[5], R[6], R[7], R[14], sp_);
    for (int k_ = 0; k_ < 24; k_++) { u32 a_ = sp_ + 4 * k_; auto& c9_ = gColN->ARM9; u32 v_ = ((a_ & c9_.DTCMMask) == c9_.DTCMBase) ? *(u32*)(c9_.DTCM + (a_ & 0x3FFC)) : (a_ >= 0x02000000 && a_ < 0x02400000) ? *(u32*)(M_ + (a_ - 0x02000000)) : 0; fprintf(stderr, " %08x", v_); } fprintf(stderr, "\n"); }
static void colGlRestore() { if (gColRingSave >= 0 && gColN) { *(u16*)(gColN->MainRAM + ((gColRingAt - 0x02000000) & 0xFFFFFF)) = (u16)gColRingSave; gColRingSave = -1; } }
static void colGlRet(u32*, u32) { if (gColRingSave >= 0 && gColN) { *(u16*)(gColN->MainRAM + (gColRingAt - 0x02000000)) = (u16)gColRingSave; gColRingSave = -1; } }
static bool gP2ObjId = false;   // m193: Rush Adventure / Colors: mgr bits 16-31 = the sprite object (low half), so the compositor can treat an object's pieces as one (Super aura)
static u32 gP2Mgr = 0, gP2Obj = 0;   /* m151: builder's object (r10), debug SR_P2_OBJDBG */ static void p2Mgr(u32* R, u32) { gP2Mgr = R[0]; }
static u32 gP2Cnt[8] = {0}; static u32 gP2Bucket = 0; static bool gP2LogOnly = false; static u32 gP2SlotPC = 0; static bool gP2Fixed = false; static s32 gP2XL = 213; static bool gP2Centre = false;   // centre-camera mode: captured x += XL, engine B y += 192
static int gFrameI = 0; static s32 gSraSpW = 0; /* m249: current Rush Adventure spawn-rectangle widening (px) */   static bool gP2StaleOn = false; static int gP2StaleN = 0, gP2StaleTot = 0, gP2StaleLog = 0;   // m180: Rush Adventure stale-graphics counter (SR_SPRLOG)   // m151: worker frame number (debug probes)
static int gGuardWhy[2] = {-1, -1};   // m189: last sprite-guard inputs (palette slots free, largest free graphics run)

// m174: in-game Super model swap (Rush Adventure). Blobs from tools/supermodel/build_super.py (SRSM, see there).
struct SrSuperBlob { std::vector<std::vector<u8>> plb; std::vector<u32> plof; std::vector<u8> sig; bool ok = false; u32 stageModelOfs = 0; u32 tailModelOfs = 0; std::vector<u32> tailCmds; std::vector<std::pair<u32, u32>> tailDL; std::vector<u8> anim; std::vector<std::vector<u8>> sigs; std::vector<u8> model, model2; std::vector<std::pair<u32, u32>> binds, binds2; struct Copy { u32 smat, fmt; std::vector<u8> tex, pal; }; std::vector<Copy> copies; };
static bool srLoadBlob(SrSuperBlob& b, const char* name) {
    std::vector<std::string> dirs; if (getenv("SR_SUPERMODEL_DIR")) dirs.push_back(getenv("SR_SUPERMODEL_DIR")); dirs.push_back("supermodels"); dirs.push_back("wide/supermodels"); dirs.push_back("../wide/supermodels");
    FILE* f = nullptr; for (auto& d : dirs) { f = fopen((d + "/" + name).c_str(), "rb"); if (f) break; }
    if (!f) { fprintf(stderr, "supermodel: %s not found\n", name); return false; }
    std::vector<u8> d; { u8 buf[65536]; size_t n; while ((n = fread(buf, 1, sizeof buf, f)) > 0) d.insert(d.end(), buf, buf + n); } fclose(f);
    auto r32 = [&](size_t o) { u32 v; memcpy(&v, &d[o], 4); return v; };
    if (d.size() < 16 || memcmp(d.data(), "SRSM", 4)) return false;
    b.stageModelOfs = r32(8); u32 ms = r32(12); size_t o = 16; b.model.assign(d.begin() + o, d.begin() + o + ms); o += ms; o = (o + 3) & ~3u;
    u32 nb = r32(o); o += 4; for (u32 k = 0; k < nb; k++) { b.binds.push_back({r32(o), r32(o + 4)}); o += 8; }
    u32 nc = r32(o); o += 4;
    for (u32 k = 0; k < nc; k++) { SrSuperBlob::Copy c; c.smat = r32(o); c.fmt = r32(o + 4); u32 ts = r32(o + 8), ps = r32(o + 12); o += 16;
        c.tex.assign(d.begin() + o, d.begin() + o + ts); o += ts; c.pal.assign(d.begin() + o, d.begin() + o + ps); o += ps; o = (o + 3) & ~3u; b.copies.push_back(c); }
    if (o + 8 <= d.size() && !memcmp(&d[o], "ANM1", 4)) { u32 as = r32(o + 4); o += 8; b.anim.assign(d.begin() + o, d.begin() + o + as); o += as; o = (o + 3) & ~3u;   // m175: float animation
        u32 ns = r32(o); o += 4; for (u32 k = 0; k < ns; k++) { b.sigs.emplace_back(d.begin() + o, d.begin() + o + 48); o += 48; } }
    if (o + 12 <= d.size() && !memcmp(&d[o], "TAIL", 4)) { b.tailModelOfs = r32(o + 4); u32 nt = r32(o + 8); o += 12; for (u32 k = 0; k < nt; k++) { b.tailCmds.push_back(r32(o)); o += 4; } if (o + 4 <= d.size()) { u32 nd = r32(o); o += 4; for (u32 k = 0; k < nd; k++) { b.tailDL.push_back({r32(o), r32(o + 4)}); o += 8; } } }   // m175: Burning Blaze's own tail (float)
    if (o + 8 <= d.size() && !memcmp(&d[o], "MDL2", 4)) { u32 m2 = r32(o + 4); o += 8; b.model2.assign(d.begin() + o, d.begin() + o + m2); o += m2; o = (o + 3) & ~3u;   // m177: the float model (the Super model's own joint frames: the boss loop plays on it unchanged)
        u32 n2 = r32(o); o += 4; for (u32 k = 0; k < n2; k++) { b.binds2.push_back({r32(o), r32(o + 4)}); o += 8; } }
    if (o + 8 <= d.size() && !memcmp(&d[o], "PLO2", 4)) { u32 n = r32(o + 4); o += 8; for (u32 k = 0; k < n; k++) { const u32 f_ = r32(o), m_ = r32(o + 4); o += 8; b.plof.push_back(f_); b.plb.emplace_back(d.begin() + o, d.begin() + o + m_); o += m_; o = (o + 3) & ~3u; } }   // m176: the copies' stage palettes (file offset, bytes)
    if (o + 36 <= d.size() && !memcmp(&d[o], "SIG1", 4)) { b.sig.assign(d.begin() + o + 4, d.begin() + o + 36); o += 36; }   // m176: start of the stage model file
    b.ok = true; fprintf(stderr, "supermodel: %s model %u bytes, %u materials, %u textures, float animation %u bytes, float model %u bytes\n", name, ms, nb, nc, (u32)b.anim.size(), (u32)b.model2.size()); if (b.model2.size() > 0x9000u || b.model.size() > 0x9000u || b.anim.size() > 0x1D000u) { fprintf(stderr, "supermodel: %s too large\n", name); b.ok = false; } return true; }
static u8* srTexPtr(melonDS::GPU& g, u32 a, int& bank) {   // texture image VRAM byte (first mapped bank A-D)
    u32 m = g.VRAMMap_Texture[(a >> 17) & 3]; for (int k = 0; k < 4; k++) if (m & (1u << k)) { bank = k; return &g.VRAM[k][a & 0x1FFFF]; } return nullptr; }
static u8* srPalPtr(melonDS::GPU& g, u32 a, int& bank) {   // texture palette VRAM byte (E / F / G)
    u32 m = g.VRAMMap_TexPal[(a >> 14) & 7]; for (int k = 4; k < 7; k++) if (m & (1u << k)) { bank = k; return &g.VRAM[k][(k == 4 ? (a & 0xFFFF) : (a & 0x3FFF))]; } return nullptr; }
// m177 (user's Plant Kingdom F5 states): Rush Adventure's engine-A sprite palette slots. The allocator (0x02075124) gives each sprite
// palette id a slot 3-15 (table 0x021399aa: id, reference count per slot; release by slot, 0x02074fc4) and copies the palette into the
// shadow (0x02139c2a + 32 x slot; faded copy 0x02139a2a). With the objects the wide view keeps alive the 13 slots fill up, and a full
// table returns slot 15 without loading (the big mushroom drew with the ring palette). Many ids carry the very same colours (the
// mushroom variants: 3 slots of one palette), so a freshly loaded palette equal to one already in a used slot is given that slot
// instead (its reference count +1; the new slot is freed again). Only while 4 or fewer slots are free (SR_PALDEDUP_FREE; 16: always,
// -1: off), so the game's own palette animations normally keep their own slots.
static bool gPalIdShare = false;   // m193 (see srPalIdCmp)
static melonDS::NDS* gPalN = nullptr; static int gPalMerged = 0, gPalFull = 0, gPalNew = 0;
// m190 (user: "expand the game's limits so the number of objects never becomes a limit"): virtual sprite palette slots. When all 13 real
// slots are taken, a new palette no longer gets slot 15 without its colours (nor does the guard stop objects spawning): it is loaded through
// slot 15 (saved and put back at once), its colours are kept here, and the object gets a virtual slot number VP_B + 16 k (low 4 bits 15, so
// the DS's own OAM / any unhooked palette write lands on slot 15 only). The renderer draws such sprites with the virtual palette (entry pad
// high byte k + 1). Hooked: allocator (0x02075124 entry, 0x02075204 full test, 0x02075210 / 0x02075298 returns), release 0x02074fc4,
// colour adjust 0x02075488 (fades / flashes of the slot). Only for callers that store the slot in their sprite (strh r0 -> [obj + 0x50]).
// SR_NO_VPAL=1: off (old behaviour).
struct SrVPal { u16 id; s16 ref; u16 orig[16]; u16 adj[16]; };
// m191: per-game addresses (Rush Adventure / Colors share the allocator code; Colors keeps lo / hi bytes the other way round)
struct VPCfg { u32 lo, hi, ids, orig, faded, entry, full, popge, loadEnd, ret, release, adjust, clear; u32 helperLR[2], helperChk; bool needSrc; };
static const VPCfg VPC_SRA = { JA(0x021399a8), JA(0x021399a9), JA(0x021399aa), JA(0x02139c2a), JA(0x02139a2a), JA(0x02075124), JA(0x02075204), JA(0x02075210), JA(0x02075294), JA(0x02075298), JA(0x02074fc4), JA(0x02075488), JA(0x02074f94), {JA(0x02074064), JA(0x02074080)}, JA(0x0207409c), false };
static const VPCfg VPC_COL = { JA(0x02163765), JA(0x02163764), JA(0x0216376c), JA(0x021639ec), JA(0x021637ec), JA(0x0213f85c), JA(0x0213f938), JA(0x0213f944), JA(0x0213f9c8), JA(0x0213f9cc), JA(0x0213f734), JA(0x0213fba8), JA(0x0213f704), {0x0202ebfc, 0x0202ebfc}, 0x0202ec18, true };
static VPCfg gVC = VPC_SRA;
static const int VP_N = 64; static const u32 VP_B = 0x10F; static SrVPal gVPDummy[VP_N]; static SrVPal* gVP = gVPDummy; static bool gVPOn = false;   // m191: the table lives in the emulator's RAM buffer (offset 0xF00000, never mapped for the game) so F5 / F9 states and resyncs keep it
static u32 gVPLR = 0; static u16 gVPId = 0; static int gVPLoad = -1, gVPMatch = -1; static u32 gVPRet = 0; static bool gVPRetSet = false; static u8 gVPSv[68]; static int gVPAllocs = 0, gVPShared = 0, gVPReal = 0, gVPDeny = 0;
// m271: virtual numbers VP_B + 16 s with s = 4 (k / 2) + (k & 1) (s & 2 never set): engine B's palette base is engine A's + 32 slots, so an
// unmasked base + slot * 32 address decodes to one virtual slot only (with s & 2 allowed, B's slot k read as A's slot k + 2).
// m277: and never s % 16 == 0 - some object code keeps the slot in a byte (Rush Adventure: release called with 0x9F = virtual 0x19F),
// and 0x10F & 0xFF = 0x0F is real slot 15 (its owner's reference count went down; the game's release indexes its table with the full
// value, 0x9F -> 159 entries on = slot 15's last faded colour). Usable s per 16: 1, 4, 5, 8, 9, 12, 13 (low byte never 0x0F).
static const u8 kVPS16[7] = {1, 4, 5, 8, 9, 12, 13};
static inline u32 vpNum(u32 k) { return VP_B + 16 * (16 * (k / 7) + kVPS16[k % 7]); }
static inline int vpIdx(u32 v) { if (v < VP_B || ((v - VP_B) & 15)) return -1; const u32 s = (v - VP_B) >> 4; int p = -1; for (int q = 0; q < 7; q++) if (kVPS16[q] == (s & 15)) p = q; if (p < 0) return -1; const u32 k = 7 * (s >> 4) + (u32)p; return k < (u32)VP_N ? (int)k : -1; }
static inline int vpUsed() { int n = 0; for (int k = 0; k < VP_N; k++) n += gVP[k].ref > 0; return n; }
static inline u8* vpM(u32 a) { return gPalN->MainRAM + (a - 0x02000000); }
static inline bool vpValid() { return gVPOn && gPalN && *(const u32*)vpM(gVC.full) == 0xe1540000u && *(const u32*)vpM(gVC.release) == 0xe59f1050u; }   // (Colors: the code is in an overlay)
static u32 vpRd32(u32 a) { auto& c_ = gPalN->ARM9; if ((a & c_.DTCMMask) == c_.DTCMBase) return *(u32*)(c_.DTCM + (a & 0x3FFC)); return gPalN->ARM9Read32(a); }
static bool vpCallerOK(u32 lr) {   // the caller keeps the slot in its sprite: strh r0, [rN, #0x50] (or mov rM, r0 then strh rM, [rN, #0x50])
    if (!gPalN || lr < 0x02000000 || lr >= 0x023FFFF8) return false; const u8* M = gPalN->MainRAM;
    if (lr == gVC.helperLR[0] || lr == gVC.helperLR[1]) return *(const u32*)(M + gVC.helperChk - 0x02000000) == 0xe1c035b0u;   // the generic sprite helper: slot -> [[obj + 0x128 / 0x12C] + 0x90 / 0x92 / 0x50]
    const u32 w0 = *(const u32*)(M + lr - 0x02000000), w1 = *(const u32*)(M + lr + 4 - 0x02000000);
    if ((w0 & 0xFFF0FFFF) == 0xE1C005B0) return true;
    if ((w0 & 0xFFFF0FFF) == 0xE1A00000) { const u32 rm = (w0 >> 12) & 15; if ((w1 & 0xFFF00FFF) == 0xE1C005B0 && ((w1 >> 12) & 15) == rm) return true; }
    return false; }
static void vpAllocIn(u32* R, u32) { if (!vpValid()) return; gVPLR = R[14]; gVPLoad = -1; gVPMatch = -1; gVPRetSet = false;
    static const int t_ = getenv("SR_VPTEST") ? atoi(getenv("SR_VPTEST")) : 0; if (t_ && gPalN) { s8& hi_ = *(s8*)vpM(gVC.hi); if (hi_ == 16) hi_ = (s8)t_; }
    static const int tl_ = getenv("SR_VPTESTLO") ? atoi(getenv("SR_VPTESTLO")) : 0; if (tl_ && gPalN) { s8& lo_ = *(s8*)vpM(gVC.lo); if (lo_ == 3) lo_ = (s8)tl_; } }   // m277 test: SR_VPTESTLO=n: only real slots n..15 (virtual slots early, slot 15 still a real owner's)   // test: SR_VPTEST=n: only real slots below n (virtual slots used early)
static void vpClear(u32*, u32) { if (!vpValid()) return; for (int k = 0; k < VP_N; k++) gVP[k].ref = 0; }   // the game clears its slot table (new scene): the virtual ones too
static void vpFull(u32* R, u32) {   // cmp r4, r0 after the free-slot search (r4 >= r0: no free slot)
    if (!vpValid() || (s32)R[4] < (s32)R[0] || (R[5] & 0x800) || (gVC.needSrc && !R[7])) return;
    const s8 lo_ = *(s8*)vpM(gVC.lo);
    if (lo_ < 1 || !vpCallerOK(gVPLR)) { gVPDeny++; if (getenv("SR_SPRLOG")) fprintf(stderr, "VPDENY f%d id %04x lo %d lr %08x %08x %08x\n", gFrameI, (u32)R[5] & 0xFFFF, lo_, gVPLR, gPalN->ARM9Read32(gVPLR), gPalN->ARM9Read32(gVPLR + 4)); return; }
    const u16 id_ = (u16)R[5];
    if (gPalIdShare) for (int k = 0; k < VP_N; k++) if (gVP[k].ref > 0 && gVP[k].id == id_) { gVP[k].ref++; gVPMatch = k; return; }   // returned at popge (m193: only with SR_PAL_IDSHARE; else after the load, by id and colours)
    int fk_ = -1; for (int k = 0; k < VP_N; k++) if (gVP[k].ref <= 0) { fk_ = k; break; }
    if (fk_ < 0) { gVPDeny++; return; }
    memcpy(gVPSv, vpM(gVC.orig + 0x1E0), 32); memcpy(gVPSv + 32, vpM(gVC.faded + 0x1E0), 32); memcpy(gVPSv + 64, vpM(gVC.ids + 60), 4);
    gVPLoad = fk_; gVPId = id_; R[4] = 15; R[0] = 16; }   // load it through slot 15
static void vpRetMatch(u32* R, u32) { if (gVPMatch >= 0) { R[0] = vpNum((u32)gVPMatch); gVPMatch = -1; gVPShared++; } }
static int gVPFix15 = 0;   // m275: frames left to put slot 15's shown colours back (see vpFix15)
static void vpLoaded(u32* R) {   // after a load through slot 15: keep the colours, put slot 15 back
    const int k = gVPLoad; gVPLoad = -1; if (!getenv("SR_VPFIX15_OFF")) gVPFix15 = 8; SrVPal p_{}; p_.id = gVPId; p_.ref = 1;
    memcpy(p_.orig, vpM(gVC.orig + 0x1E0), 32); memcpy(p_.adj, p_.orig, 32);
    if (getenv("SR_VPLOADLOG")) fprintf(stderr, "VPLOAD f%d id %04x k %d loaded-equals-saved %d new %04x %04x %04x saved %04x %04x %04x\n", gFrameI, gVPId, k, (int)!memcmp(p_.orig, gVPSv, 32), p_.orig[2], p_.orig[3], p_.orig[4], *(u16*)(gVPSv + 4), *(u16*)(gVPSv + 6), *(u16*)(gVPSv + 8));   /* the load's own faded copy is (-10, -1, 0); the game sets the shown one with the adjust call */
    memcpy(vpM(gVC.orig + 0x1E0), gVPSv, 32); memcpy(vpM(gVC.faded + 0x1E0), gVPSv + 32, 32); memcpy(vpM(gVC.ids + 60), gVPSv + 64, 4);
    for (u32 t = 3; t < 16; t++) { s16& rf_ = *(s16*)vpM(gVC.ids + 2 + 4 * t); if (rf_ <= 0) continue;   // the same colours in a real slot: share it
        if (!memcmp(p_.orig, vpM(gVC.orig + 32 * t), 32)) { rf_++; gVPRet = t; gVPRetSet = true; gVPReal++; return; } }
    for (int q = 0; q < VP_N; q++) if (gVP[q].ref > 0 && gVP[q].id == p_.id && !memcmp(gVP[q].orig, p_.orig, 32)) { gVP[q].ref++; gVPRet = vpNum((u32)q); gVPRetSet = true; gVPShared++; return; }   // m193: same id, same colours
    gVP[k] = p_; gVPRet = vpNum((u32)k); gVPRetSet = true; gVPAllocs++;
    if (getenv("SR_SPRLOG")) fprintf(stderr, "VPAL f%d id %04x -> virtual %d (%d in use)\n", gFrameI, p_.id, k, vpUsed()); }
// m275 (user: random sprites discoloured in Plant Kingdom; SR_PALCHK): vpLoaded puts slot 15's two RAM copies back (colours, faded colours)
// but the load had already sent the new colours to palette RAM, and the game sends slot 15 again only on its next fade / flash - so the
// slot's real owner (Plant Kingdom 1: id 0x74, from the first virtual load at f9482 on) drew with the virtual palette's colours. For 8
// frames after a load through slot 15 the shown colours are set from the game's own faded copy (a queued transfer may land a frame
// later). Engine A (the allocator's engine); Colors' object palettes too (its table layout is the same). SR_VPFIX15_OFF=1: off.
static void vpFix15(melonDS::NDS& nds) { if (gVPFix15 <= 0 || !vpValid()) return; gVPFix15--;
    const s16 rf_ = *(const s16*)vpM(gVC.ids + 2 + 4 * 15); if (rf_ <= 0) return;
    const u16* fd_ = (const u16*)vpM(gVC.faded + 0x1E0); int d_ = 0;
    for (u32 base_ : {0x200u, 0x600u}) { if (base_ == 0x600 && &gVC != &VPC_COL && memcmp(&gVC, &VPC_COL, sizeof gVC)) break;   // Colors' sprites use both engines
        u16* pr_ = (u16*)&nds.GPU.Palette[base_ + 0x1E0]; for (int c_ = 0; c_ < 16; c_++) if (pr_[c_] != fd_[c_]) { pr_[c_] = fd_[c_]; d_++; } }
    if (d_ && getenv("SR_SPRLOG")) fprintf(stderr, "VPFIX15 f%d %d colours of slot 15 put back\n", gFrameI, d_); }
static void vpLoadEnd(u32* R, u32) { if (gPalN && gVPLoad >= 0) vpLoaded(R); }   // (Colors; Rush Adventure: through srPalDedup at the same place)
static void vpRet(u32* R, u32) { if (gVPRetSet) { R[0] = gVPRet; gVPRetSet = false; } }
static void vpRelease(u32* R, u32) {   // release (r0 = slot)
    if (!vpValid()) return; const int k = vpIdx(R[0]);
    if (k >= 0) { if (gVP[k].ref > 0) gVP[k].ref--; R[0] = 0; return; }   // slot 0 < the range: the game's own code returns at once
    if (R[0] > 15 && R[0] <= 0xFF && !getenv("SR_VPTRUNC_OLD")) {   // m277: a virtual number cut to a byte: never let the game index its table with it
        int hit_ = -1, n_ = 0; for (int q = 0; q < VP_N; q++) if (gVP[q].ref > 0 && (vpNum((u32)q) & 0xFF) == R[0]) { hit_ = q; n_++; }
        if (n_ == 1 && gVP[hit_].ref > 0) gVP[hit_].ref--;   // one live virtual slot with that low byte: its release (several: left in use, cleared with the scene)
        if (getenv("SR_SPRLOG")) fprintf(stderr, "VPTRUNC f%d release %02x lr %08x -> virtual %d (%d match)\n", gFrameI, R[0], R[14], n_ == 1 ? hit_ : -1, n_);
        R[0] = 0; } }
static void vpAdjust(u32* R, u32) {   // colour adjust (r0 slot, r1..r2 colours, r3 red, stack: green, blue)
    if (getenv("SR_VPADJLOG") && gPalN) fprintf(stderr, "VPADJ f%d slot %x %u-%u d %d %d %d lr %08x\n", gFrameI, R[0], R[1], R[2], (s32)R[3], (s32)vpRd32(R[13]), (s32)vpRd32(R[13] + 4), R[14]);
    if (!vpValid()) return; int k = vpIdx(R[0]);
    if (k < 0 && R[0] > 15 && R[0] <= 0xFF && !getenv("SR_VPTRUNC_OLD")) {   // m277: a virtual number cut to a byte (the game's adjust does not mask: it would write 32 * slot on)
        int n_ = 0; for (int q = 0; q < VP_N; q++) if (gVP[q].ref > 0 && (vpNum((u32)q) & 0xFF) == R[0]) { k = q; n_++; }
        if (getenv("SR_SPRLOG")) fprintf(stderr, "VPTRUNC f%d adjust %02x lr %08x -> virtual %d (%d match)\n", gFrameI, R[0], R[14], n_ == 1 ? k : -1, n_);
        if (n_ != 1) { R[0] = 15; R[1] = 1; R[2] = 0; return; } }
    if (k < 0) return;
    const s32 dr = (s32)R[3], dg = (s32)vpRd32(R[13]), db = (s32)vpRd32(R[13] + 4); auto cl_ = [](s32 v) { v = (s16)v; return v < 0 ? 0 : v > 31 ? 31 : v; };
    for (u32 c = R[1]; c <= R[2] && c < 16; c++) { const u16 o = gVP[k].orig[c]; gVP[k].adj[c] = (u16)(cl_((o & 31) + dr) | (cl_(((o >> 5) & 31) + dg) << 5) | (cl_(((o >> 10) & 31) + db) << 10)); }
    R[0] = 15; R[1] = 1; R[2] = 0; }   // the game's code then only re-sends slot 15's own colours
// m271 (user's Colors Sweet Mountain act 2 state: junk tiles in the far background): a virtual slot number (VP_B + 16 k) is only safe where
// the game masks it to 4 bits. The Spana enemy's palette animation (/bpa/ene_spana.bpa, object code 0x0216a8d0) queues each frame to
// 0x05000200 / 0x05000600 + slot * 32 unmasked: 0x050025E0 / 0x050029E0, palette mirrors = BG bank 15 of both screens, which the far
// background uses. The transfer queue (0x02053b80: r0 source, r1 colours, r2 queue, r3 destination; the 0x02053bc8 variant calls it too)
// is hooked: a destination inside a virtual slot puts the colours in that virtual palette (what the renderer draws the sprite with) and
// the queued copy becomes source -> source. SR_VPQUEUE_OFF=1: off.
static int gVPQHits = 0;
static void vpQueueIn(u32* R, u32) {
    if (!vpValid() || R[3] < 0x05000400 || R[3] >= 0x06000000) return;
    for (u32 base_ : {0x05000200u, 0x05000600u}) { if (R[3] < base_ + 0x200) continue; const u32 off_ = R[3] - base_; const int k = vpIdx(off_ >> 5); if (k < 0) continue;
        const u32 c0_ = (off_ & 31) >> 1; const u32 n_ = R[1] & 0xFFFF;
        if (R[0] >= 0x02000000 && R[0] + 2 * n_ <= 0x02400000) for (u32 c = 0; c < n_ && c0_ + c < 16; c++) { const u16 v_ = *(const u16*)vpM(R[0] + 2 * c); gVP[k].orig[c0_ + c] = v_; gVP[k].adj[c0_ + c] = v_; }
        if (gVPQHits++ < 8 || getenv("SR_VPQLOG")) fprintf(stderr, "VPQUEUE f%d dest %08x -> virtual %d colours %u+%u (copy made a no-op)\n", gFrameI, R[3], k, c0_, n_);
        R[3] = R[0]; return; } }
static bool vpInstall(melonDS::NDS& nds, const VPCfg& c, bool loadEndHook, const char* name) {   // m191: verify the code, then hook it (single-emulator worker only)
    auto w_ = [&](u32 a) { return *(const u32*)(nds.MainRAM + (a - 0x02000000)); };
    if (getenv("SR_NO_VPAL") || !getenv("SR_P2")) return false;
    if (w_(c.full) != 0xe1540000u || w_(c.popge) != 0xa8bd80f8u || w_(c.ret) != 0xe8bd80f8u || w_(c.release) != 0xe59f1050u || w_(c.adjust) != 0xe92d4ff8u || w_(c.loadEnd) != 0xe204000fu) return false;
    static_assert(sizeof(SrVPal) * VP_N < 0x10000, "vpal table"); gVC = c; gPalN = &nds; gVP = (SrVPal*)(nds.MainRAM + 0xF00000); gVPOn = true; for (int k = 0; k < VP_N; k++) gVP[k].ref = 0; using namespace melonDS::TraceOracle;
    SetPcCallback(c.entry, vpAllocIn); SetPcCallback(c.full, vpFull); SetPcCallback(c.popge, vpRetMatch); SetPcCallback(c.ret, vpRet);
    SetPcCallback(c.release, vpRelease); SetPcCallback(c.adjust, vpAdjust); SetPcCallback(c.clear, vpClear); if (loadEndHook) SetPcCallback(c.loadEnd, vpLoadEnd);
    if (&c == &VPC_COL && !getenv("SR_VPQUEUE_OFF") && w_(JA(0x02053b80)) == 0xe92d43f8u && w_(JA(0x02053b84)) == 0xe1a07002u && w_(JA(0x02053bbc)) == 0x15859010u) SetPcCallback(JA(0x02053b80), vpQueueIn);   // m271
    fprintf(stderr, "VPAL: %s virtual sprite palette slots on (%d)\n", name, VP_N); return true; }
// m191 (user's Plant Kingdom F5 state + video: dash pad / objects missing near the water): Rush Adventure's engine-A sprite graphics pool
// (allocator 0x02078c74: 1024 runs of 64 bytes = the whole 64 KB bank E) runs out there (largest free run 24 blocks); a failed allocation
// returns 0 and the object has no graphics, and the guard then stopped wider spawning. Virtual graphics: engine-A pages 0x06410000-0x0643FFFF
// (no bank mapped) are kept by melonDS in AObjExtMem; a failed engine-A allocation is placed there (blocks 1024-4095, own run table), the
// free / reset calls are handled for them, and the capture passes the tile's high bits (mgr bits 10-11) so the renderer reads 256 KB.
// Run table and memory live in the emulator's RAM buffer (0xF10000 / 0xF20000: saved with states). SR_NO_VGFX=1: off.
// m191: per game. kind 0 (Rush Adventure / Colors): pool fields through literal words (cap, runs, off, shift, vram base: arrays per
// engine); kind 1 (Rush): one struct per engine ([tbl] + 4 e): runs +0x98, off +0x898, cap +0x89A, shift +0x94; vram base [vb] + 4 e.
struct VGCfg { u32 alloc, fail1, fail2, free_, reset; u32 failWord, freeWord; int kind; u32 capL, runsL, offL, shL, vbL; u32 runsVal; const char* name; };
static const VGCfg VGC_SRA = { JA(0x02078c74), JA(0x02078cd0), JA(0x02078d54), JA(0x02078d6c), JA(0x02078c54), 0xe8bd80f8u, 0xe92d4038u, 0, JA(0x02078d58), JA(0x02078d5c), JA(0x02078d60), JA(0x02078d64), JA(0x02078d68), JA(0x0213a99cu), "Rush Adventure" };
static const VGCfg VGC_COL = { JA(0x02059248), JA(0x020592a4), JA(0x02059328), JA(0x02059340), JA(0x02059228), 0xe8bd80f8u, 0xe92d4070u, 0, JA(0x0205932c), JA(0x02059330), JA(0x02059334), JA(0x02059338), JA(0x0205933c), JA(0x0212796cu), "Colors" };
static const VGCfg VGC_R1  = { JA(0x02039c18), JA(0x02039c78), JA(0x02039cfc), JA(0x02039bb0), 0, 0xe12fff1eu, 0xe92d4070u, 1, JA(0x02039d00), JA(0x02039d00), JA(0x02039d00), JA(0x02039d00), JA(0x02039d04), JA(0x02072c78u), "Rush" };
static VGCfg gVC2 = VGC_SRA;
static melonDS::NDS* gVGN = nullptr; static bool gVGOn = false; static u32 gVGEng = 0, gVGN_ = 0; static int gVGAllocs = 0, gVGFail = 0;
static inline u16* vgRuns() { return (u16*)(gVGN->MainRAM + 0xF10000); }
static inline u32 vgR32(u32 a) { return *(const u32*)(gVGN->MainRAM + ((a - 0x02000000) & 0xFFFFFC)); }
static inline u16 vgR16(u32 a) { return *(const u16*)(gVGN->MainRAM + ((a - 0x02000000) & 0xFFFFFE)); }
static inline bool vgValid() { return gVGOn && gVGN && vgR32(gVC2.runsL) == gVC2.runsVal && vgR32(gVC2.alloc) == (gVC2.kind ? 0xe92d40f0u : 0xe92d40f8u); }   // (overlay code: checked every call)
struct VGPool { u32 runs, cap, off, sh, vb; };
static VGPool vgPool(u32 e) { VGPool p{};
    if (gVC2.kind == 0) { p.runs = vgR32(gVC2.runsL) + e * 2048; p.cap = vgR16(vgR32(gVC2.capL) + 2 * e); p.off = vgR16(vgR32(gVC2.offL) + 2 * e); p.sh = vgR16(vgR32(gVC2.shL) + 2 * e); p.vb = vgR32(vgR32(gVC2.vbL) + 4 * e); }
    else { const u32 ip = vgR32(vgR32(gVC2.capL) + 4 * e); p.runs = ip + 0x98; p.cap = vgR16(ip + 0x89a); p.off = vgR16(ip + 0x898); p.sh = vgR16(ip + 0x94); p.vb = vgR32(vgR32(gVC2.vbL) + 4 * e); }
    return p; }
static int vgLargestFree() { if (!vgValid()) return 0; int best = 0, run = 0; for (u32 k = 1024; k < 4096; ) { const u16 n = vgRuns()[k]; if (n) { run = 0; k += n; } else { best = std::max(best, ++run); k++; } } return best; }
static void vgAllocIn(u32* R, u32) { gVGEng = R[0]; gVGN_ = R[1]; { static const bool fl_ = getenv("SR_VGFREELOG") != nullptr; if (fl_) fprintf(stderr, "VGALLOC f%d eng %u n %u lr %08x\n", gFrameI, R[0], R[1], R[14]); } static const int t_ = getenv("SR_VGTEST") ? atoi(getenv("SR_VGTEST")) : 0;
    if (t_ && gVGN && R[0] == 0 && vgValid()) { const VGPool p = vgPool(0); const u32 ca_ = gVC2.kind ? vgR32(vgR32(gVC2.capL)) + 0x89a : vgR32(gVC2.capL); (void)p; *(u16*)(gVGN->MainRAM + (ca_ - 0x02000000)) = (u16)t_; } }   // test: SR_VGTEST=n: the game's own pool has n blocks
static void vgAllocFail(u32* R, u32) {   // the pool is full (the game returns OS arena lo, not 0)
    { static int dn_ = 0; if (getenv("SR_VGDBG") && dn_ < 20) { dn_++; fprintf(stderr, "VGDBG fail eng %u n %u r0 %08x valid %d\n", gVGEng, gVGN_, R[0], (int)vgValid()); } }
    if (!vgValid() || gVGEng != 0 || !gVGN_ || gVGN_ > 3072) return;
    u16* rt = vgRuns(); u32 k = 1024, found = 0;
    while (k + gVGN_ <= 4096) { u32 j = 0; for (; j < gVGN_; j++) if (rt[k + j]) break; if (j == gVGN_) { found = 1; break; } k += j + (rt[k + j] ? rt[k + j] : 1); }
    if (!found) { gVGFail++; return; }
    rt[k] = (u16)gVGN_; for (u32 j = 1; j < gVGN_; j++) rt[k + j] = 0;   // run length at its first block (as the game's table)
    const VGPool p = vgPool(0); R[0] = p.vb + (((k + p.off) << p.sh) << 5); gVGAllocs++;
    if (getenv("SR_SPRLOG")) fprintf(stderr, "VGFX f%d %u blocks -> virtual block %u (%08x)\n", gFrameI, gVGN_, k, R[0]); }
static void vgFree(u32* R, u32) {   // free (r0 engine, r1 address)
    { static const bool fl_ = getenv("SR_VGFREELOG") != nullptr; if (fl_) fprintf(stderr, "VGFREE f%d eng %u addr %08x lr %08x\n", gFrameI, R[0], R[1], R[14]); }
    if (!vgValid() || R[0] != 0 || !R[1]) return;
    const VGPool p = vgPool(0); if (R[1] < p.vb) return; const u32 k = (((R[1] - p.vb) >> 5) >> p.sh) - p.off; if (k < 1024 || k >= 4096) return;
    vgRuns()[k] = 0; R[1] = *(const u32*)(gVGN->MainRAM + 0x3FFDA0); }   // = the game's 'no graphics' value (OS arena lo, 0x027FFDA0): its code returns at once
// m254 (user: Rush 1 fan with broken tiles after a Super death on the glider section): shared sprite graphics go through records {u32 addr;
// u16 refs} (acquire 0x02068434: addr == 0 -> alloc, refs++; release 0x020683E4: refs--, free at 0). The act reload after that death
// reset the pool's run table while six records still held refs and addresses from before; new users took the stale address (refs++,
// no alloc) and the pool gave the same blocks to the fan: two objects in one VRAM block. Each acquire / release now first checks its
// record: an address inside the pool that is not the start of a run in the engine's table is stale -> record cleared (acquire then
// allocates, release returns at once, as for an empty record). Blocks past the game's pool (VGFX extras) are left alone. SR_R1_RECOLD=1: off.
static int gR1RecFix = 0;
static void r1RecChk(u32* R, u32) {
    if (!vgValid() || R[1] > 1 || R[0] < 0x02000000 || R[0] + 8 > 0x02400000 + melonDS::ExtMainRAM) return;
    static const bool off_ = getenv("SR_R1_RECOLD") != nullptr; if (off_) return;
    u8* M = gVGN->MainRAM; const u32 o_ = (R[0] - 0x02000000) & 0xFFFFFF; u32& ad_ = *(u32*)(M + o_); if (!ad_) return;
    const VGPool p = vgPool(R[1]); if (ad_ < p.vb || !p.cap || p.cap > 1024) return;
    const u32 b_ = ((ad_ - p.vb) >> 5) >> p.sh; if (b_ < p.off) return; const u32 k_ = b_ - p.off; if (k_ >= p.cap) return;
    if (vgR16(p.runs + 2 * k_)) return;   // a run starts here: the record's blocks are allocated
    if (getenv("SR_SPRLOG") || getenv("SR_RECLOG")) fprintf(stderr, "REC f%d stale record %08x eng %u addr %08x refs %u (block %u not allocated) cleared\n", gFrameI, R[0], R[1], ad_, *(u16*)(M + o_ + 4), k_);
    ad_ = 0; *(u16*)(M + o_ + 4) = 0; gR1RecFix++; }
// m254: the same for the 3D records {u32 tex; u16 refs; u16; u32 pal; u16 refs} (acquire 0x02068358 / release 0x020682F0, record in r1):
// a texture palette address (allocator 0x02039428: ((bank + 4) << 14) + unit * 32, run table [0x020395E4] 2 x 512 u16) that is not a run
// start means the record outlived a reset -> both halves cleared (3D objects drawing with another object's palette / texture).
static void r1Rec3Chk(u32* R, u32) {
    if (!vgValid() || gVC2.kind != 1 || R[1] < 0x02000000 || R[1] + 16 > 0x02400000 + melonDS::ExtMainRAM) return;
    static const bool off_ = getenv("SR_R1_RECOLD") != nullptr; if (off_) return;
    u8* M = gVGN->MainRAM; const u32 o_ = (R[1] - 0x02000000) & 0xFFFFFF; u32& tx_ = *(u32*)(M + o_); u32& pl_ = *(u32*)(M + o_ + 8);
    if (!tx_ || !pl_ || pl_ < 0x10000 || pl_ >= 0x18000 || (pl_ & 31)) return;
    const u32 tb_ = vgR32(JA(0x020395e4)); if (tb_ < 0x02000000 || tb_ >= 0x02400000) return;
    const u32 bk_ = (pl_ >> 14) - 4, ix_ = (pl_ >> 5) & 0x1FF; if (vgR16(tb_ + bk_ * 1024 + ix_ * 2)) return;
    if (getenv("SR_SPRLOG") || getenv("SR_RECLOG")) fprintf(stderr, "R1REC3 f%d stale 3D record %08x tex %08x pal %05x refs %u cleared\n", gFrameI, R[1], tx_, pl_, *(u16*)(M + o_ + 4));
    tx_ = 0; pl_ = 0; *(u16*)(M + o_ + 4) = 0; *(u16*)(M + o_ + 12) = 0; gR1RecFix++; }
static void vgReset(u32* R, u32) { if (vgValid() && R[0] == 0) memset(vgRuns() + 1024, 0, 3072 * 2); }
static void vgFrame() {   // every frame: the game's own engine-A table empty (new scene, pool reset without a hooked call): the extra blocks go too
    if (!vgValid()) return; const VGPool p = vgPool(0); if (!p.cap || p.cap > 1024) return; const u16* r_ = (const u16*)(gVGN->MainRAM + (p.runs - 0x02000000));
    for (u32 k = 0; k < p.cap; k++) if (r_[k]) return; u16* rt = vgRuns(); for (u32 k = 1024; k < 4096; k++) if (rt[k]) { memset(rt + 1024, 0, 3072 * 2); return; } }
static bool vgInstall(melonDS::NDS& nds, const VGCfg& c) {
    auto w_ = [&](u32 a) { return *(const u32*)(nds.MainRAM + (a - 0x02000000)); };
    if (getenv("SR_NO_VGFX") || !getenv("SR_P2")) return false;
    if (w_(c.alloc) != (c.kind ? 0xe92d40f0u : 0xe92d40f8u) || w_(c.fail1) != c.failWord || w_(c.fail2) != c.failWord || w_(c.free_) != c.freeWord || w_(c.runsL) != c.runsVal || (c.reset && w_(c.reset) != 0xe59f1010u)) return false;
    gVC2 = c; gVGN = &nds; gVGOn = true; melonDS::AObjExtMem = nds.MainRAM + 0xF20000; using namespace melonDS::TraceOracle;
    SetPcCallback(c.alloc, vgAllocIn); SetPcCallback(c.fail1, vgAllocFail); SetPcCallback(c.fail2, vgAllocFail); SetPcCallback(c.free_, vgFree); if (c.reset) SetPcCallback(c.reset, vgReset);
    { struct RecA { const VGCfg* c; u32 acq, rel, relW; }; static const RecA ra_[] = { {&VGC_SRA, JA(0x02073c0c), JA(0x02073c4c), 0xe5940000u}, {&VGC_COL, 0x0202e6f4, 0x0202e734, 0xe5942000u} };   // m255: Rush Adventure / Colors (same records)
      for (const auto& q_ : ra_) if (q_.c->alloc == c.alloc && w_(q_.acq) == 0xe92d4010u && w_(q_.acq + 8) == 0xe5940000u && w_(q_.rel) == 0xe92d4010u && w_(q_.rel + 8) == q_.relW) { SetPcCallback(q_.acq, r1RecChk); SetPcCallback(q_.rel, r1RecChk); fprintf(stderr, "REC: %s shared-graphics record check on\n", c.name); } }
    if (c.kind == 1 && w_(JA(0x020683e4)) == 0xe92d4010u && w_(JA(0x020683ec)) == 0xe5940000u && w_(JA(0x02068434)) == 0xe92d4010u && w_(JA(0x0206843c)) == 0xe5940000u) { SetPcCallback(JA(0x020683e4), r1RecChk); SetPcCallback(JA(0x02068434), r1RecChk); }   // m254
    if (c.kind == 1 && w_(JA(0x020682f0)) == 0xe92d4010u && w_(JA(0x020682f8)) == 0xe5941000u && w_(JA(0x02068358)) == 0xe92d4070u && w_(JA(0x02068368)) == 0xe5940000u && w_(JA(0x020395e4)) >= 0x02000000u) { SetPcCallback(JA(0x020682f0), r1Rec3Chk); SetPcCallback(JA(0x02068358), r1Rec3Chk); }   // m254
    fprintf(stderr, "VGFX: %s sprite graphics beyond 64 KB on (256 KB)\n", c.name); return true; }
static u32 gColHeapAt = 0;
static void colHeapCreate(u32* R, u32) {   // 0x02052EC4 (cmp r0, r1: object heap start / end from the region table)
    if (!gColHeapAt || R[4] != JA(0x02120f90u)) return;
    R[0] = gColHeapAt; R[1] = gColHeapAt + 0x100000; fprintf(stderr, "COLHEAP object heap created in extended RAM %08x .. %08x\n", R[0], R[1]); }
// m193 (Plant Kingdom 2: vine trunks drawn pink): the allocator shares a slot by palette id alone (0x02075184: id == table id -> reference +1),
// but the game reuses ids for different colours in different parts of an act. On the DS the earlier objects are gone before the later ones
// load; the wide view keeps them alive, so the later objects drew with the earlier colours. The id test is made to fail (the palette is
// loaded into its own slot) and srPalDedup below merges it back into a slot holding the same id with the same colours (the game's sharing).
// NOT the default: the plain DS game (reference worker, Plant Kingdom 2 at 0'38) draws those trunks pink too - the id sharing is the game's
// own look. SR_PAL_SPLITID=1: split by colours (experiment).
static void srPalIdCmp(u32* R, u32) { if (!gPalIdShare && !(R[5] & 0xFC00) && R[2] == R[5]) R[2] = R[5] ^ 0x7FFF; }
static void srPalDedup(u32* R, u32) {
    if (gPalN && gVPLoad >= 0) { vpLoaded(R); return; }   // m190: a virtual slot's load
    if (!gPalN) return; u8* M = gPalN->MainRAM; const u32 s_ = R[4]; gPalNew++;
    if (s_ < 3 || s_ > 15) return;
    static const int lim_ = getenv("SR_PALDEDUP_FREE") ? atoi(getenv("SR_PALDEDUP_FREE")) : (gPalIdShare ? 4 : 16);   // (SR_PAL_SPLITID: always, same id and colours only)
    static const bool anyId_ = gPalIdShare;   // m178 rule: any id with equal colours (default)
    auto ref_ = [&](u32 k) -> s16& { return *(s16*)(M + JA(0x021399ac) + 4 * k - 0x02000000); };
    auto id_ = [&](u32 k) -> u16& { return *(u16*)(M + JA(0x021399aa) + 4 * k - 0x02000000); };
    int free_ = 0; for (u32 k = 3; k < 16; k++) free_ += ref_(k) == 0;
    if (free_ > lim_) return;
    const u8* a_ = M + JA(0x02139c2a) + 32 * s_ - 0x02000000; const u8* af_ = M + JA(0x02139a2a) + 32 * s_ - 0x02000000;
    if (getenv("SR_PALDBG")) { fprintf(stderr, "PALNEW slot %u id %04x:", s_, id_(s_)); for (int q = 0; q < 8; q++) fprintf(stderr, " %02x", a_[q]); fprintf(stderr, " |"); for (int q = 0; q < 8; q++) fprintf(stderr, " %02x", af_[q]); fprintf(stderr, "\n"); }
    for (u32 t = 3; t < 16; t++) { if (t == s_ || ref_(t) <= 0) continue;
        if (!anyId_ && !gPalIdShare && id_(t) != id_(s_)) continue;   // m193: the game's own sharing (same id), now only with the same colours too
        if (memcmp(a_, M + JA(0x02139c2a) + 32 * t - 0x02000000, 32) || memcmp(af_, M + JA(0x02139a2a) + 32 * t - 0x02000000, 32)) continue;
        ref_(t)++; ref_(s_) = 0; id_(s_) = 0; R[4] = t; gPalMerged++;
        if (getenv("SR_SPRLOG")) fprintf(stderr, "PALDEDUP slot %u -> %u (same colours; %d free before)\n", s_, t, free_);
        return; } }
static void srPalFull(u32* R, u32) { if (gVPMatch >= 0 || gVPLoad >= 0) return; if (R[4] >= R[0]) { gPalFull++; if (getenv("SR_SPRLOG")) fprintf(stderr, "PALFULL sprite palette slots full (id %04x): slot 15 without its colours\n", R[5]); } }
static bool gStateJustLoaded = false; static u32 gStateLoads = 0; static bool gSuperFlag = false; static bool gOwnSuper = false; /* m316 (user state 0d19758a): the games' own Super battles (Colors 'exboss', Rush zone 8, Rush Adventure scene 17): those Super colours are the game's, never swept */ static bool gColSameBlk = false;   // m280: the game's own Super / Burning flag this frame (set before srSuperTick: transformation flash)
   // m265: set by a state load, cleared after the heap / ITCM guards saw it
static const u32 SR_R1_POOL = 0x100000u; static u32 gR1PoolAt = 0;   // m246: Rush 1 spare block for the object heap (extended RAM)
static const u32 SR_SUPER_AREA = 0x30000u;   // m176: extended RAM kept for the Super models (top)
static bool gSraModelSwap = false;   // m174: the Super / Burning Blaze model is in place (hdr[31] bit 0: no colour recolour of the body)
// m177: the stage model file's start compared without its size word (+8): a file whose texture data the game let go of keeps the rest
static bool srSigOK(const u8* m, const std::vector<u8>& sig) { return sig.size() >= 32 && !memcmp(m, sig.data(), 8) && !memcmp(m + 12, sig.data() + 12, 20); }
static bool srVramCopy(melonDS::GPU& g, bool pal, u32 a, const u8* src, u8* save, u32 n) {
    for (u32 i = 0; i < n; i++) { int bk = -1; u8* p = pal ? srPalPtr(g, a + i, bk) : srTexPtr(g, a + i, bk); if (!p) return false;
        if (save) save[i] = *p; *p = src[i]; g.VRAMDirty[bk][(bk == 4 ? ((a + i) & 0xFFFF) : bk > 4 ? ((a + i) & 0x3FFF) : ((a + i) & 0x1FFFF)) / 512] = true; }
    return true; }
struct P2Sl { u32 slot, base; u16 bx, by; u16 sn[3] = {0, 0, 0}; bool snap = false; }; static std::vector<P2Sl> gP2CurS[2], gP2DoneS[2];   // m170: each captured entry's slot and the DS x/y it had when built
static s32 gPlyE[2] = {0, 0}; static bool gPlyOK = false;   // m214: player position in sprite-entry space (this emulated frame)
#include <unordered_set>
// m240: test helpers that write game memory (teleports, pokes, fall catch, anti-stuck) are harness-only: a release build
// (-DSR_RELEASE, the Windows package) compiles them out, so no environment variable can change a player's game.
#ifdef SR_RELEASE
#define srDevEnv(n) ((const char*)nullptr)
#else
#define srDevEnv getenv   // (a macro: an inline wrapper function made the m233 fall-catch block misbehave under -O2 - worker crash in the Leaf Storm gate run)
#endif
static int gGameK = 0;   // m213: 0 Rush, 1 Rush Adventure, 2 Colors
static int gP2DoneF[2] = {0, 0}; static const bool gP2CapVOff = getenv("SR_P2_NOVIEWFIX") != nullptr; static s32 gViewNow[2] = {(s32)0x80000000, (s32)0x80000000}, gP2CurV[2][2] = {}, gP2DoneV[2][2] = {};   // m212: view each sprite list was built with   // m212: frame each engine's completed sprite list was finished in
static std::vector<P2Ent> gP2Ents, gP2Last, gP2Cur[2], gP2Done[2], gP2Fix[2]; static std::vector<u32> gP2CapSl[2]; static std::vector<std::pair<u32, u32>> gP2AllSl[2];   /* m141: every slot the allocator gave (slot, bucket) and the builder-captured ones: the rest are screen-fixed UI */ static u32 gP2LastSlot[2] = {0, 0}; static u32 gP2AffBase[2] = {0, 0}, gP2AffPend = 0, gP2CycBase[2] = {0, 0}; static bool gP2On = false; static s32 gP2W = 704, gP2H = 384;
static s32 gP2SaveX = 0, gP2SaveY = 0; static bool gP2MaskX = false, gP2MaskY = false, gP2Pend = false; static s32 gP2X = 0, gP2Y = 0; static u32 gP2Slot = 0; static melonDS::NDS* gP2N = nullptr; static melonDS::NDS* gHeapN = nullptr; static int gTimerIdle = 0; static bool gSraPl = false;   /* m224: Rush Adventure player task found this frame (hdr[30] bit 7) */ static u32 gSuperRO = 0;   // m206: frames since the level timer last advanced
static u32 p2Rd32(u32 a) { auto& c_ = gP2N->ARM9; if ((a & c_.DTCMMask) == c_.DTCMBase) return *(u32*)(c_.DTCM + (a & 0x3FFC)); return gP2N->ARM9Read32(a); }   // m140: the stack is in DTCM (not on the bus)
static u16 p2Rd16(u32 a) { auto& c_ = gP2N->ARM9; if ((a & c_.DTCMMask) == c_.DTCMBase) return *(u16*)(c_.DTCM + (a & 0x3FFE)); return gP2N->ARM9Read16(a); }   // m218
static void p2ClipX(u32* R, u32) { gP2Cnt[0]++; if (!gP2On) return; gP2SaveX = (s32)R[5]; R[5] = ((s32)R[5] < (gP2W << 12)) ? 0 : 0x7FFFFFFF; gP2MaskX = true; }   // at cmp r5, #256<<12
static void p2ClipXEnd(u32* R, u32) { gP2Cnt[1]++; if (gP2MaskX) { R[5] = (u32)gP2SaveX; gP2MaskX = false; } }                                                     // fall-through after bge
static void p2ClipY(u32* R, u32) { gP2Cnt[2]++; if (!gP2On) return; gP2SaveY = (s32)R[4]; R[4] = ((s32)R[4] < (gP2H << 12)) ? 0 : 0x7FFFFFFF; gP2MaskY = true; }   // at cmp r4, #192<<12
static void p2Draw(u32* R, u32) { gP2Cnt[3]++; if (!gP2On) return; if (gP2MaskY) { R[4] = (u32)gP2SaveY; gP2MaskY = false; } }                  // 0x02032A5C: the entry is drawn
static void p2Slot(u32* R, u32) { gP2Cnt[4]++; if (!gP2On) return; gP2X = (s32)R[5]; gP2Y = (s32)R[4]; gP2Slot = R[0]; gP2Pend = true; }                        // 0x02032B40: slot in r0, x/y full
static const bool gP2AffOff_ = getenv("SR_P2_AFFLIST") == nullptr;   // m171 test: SR_P2_AFFLIST=1 reads affine parameters from the list (the shadow list is not OAM-shaped in Rush 1: off)
static void p2Post(u32 e) {   // m170 (user: Colors breakable blocks never shattered, then vanished seconds later): the game moves the pieces of a broken block
    // (and hides sprites) by editing their slots in its sprite list after the builder wrote them; the capture kept the builder's place. When the
    // list is complete (the next one starts), each captured slot is read again: a moved entry takes the same move, a hidden one is dropped.
    // (Slot = same tile; the slot the new list just took is skipped.) SR_P2_NOPOST=1: off.
    static const bool off_ = getenv("SR_P2_NOPOST") != nullptr; if (off_ || !gP2N || gP2CurS[e].size() != gP2Cur[e].size()) return;
    std::vector<P2Ent> k_; k_.reserve(gP2Cur[e].size()); int nm_ = 0, nh_ = 0;
    // wrote other sprites (the root debris, same tiles) into slots the water line had just taken in the same list - the line was gone from the
    // list the DS showed, the capture kept it and moved it by the debris' places. A slot taken again later in the same list: the earlier entry is
    // overwritten (left out). SR_P2_SLOTREUSEOLD=1: old.
    std::unordered_map<u32, size_t> lastAt_; static const bool reuseOld_ = getenv("SR_P2_SLOTREUSEOLD") != nullptr; int nr_ = 0;
    if (!reuseOld_) for (size_t j_ = 0; j_ < gP2CurS[e].size(); j_++) lastAt_[gP2CurS[e][j_].slot] = j_;
    // strip objects (the water line): >= 6 pieces built on one row, edge to edge - normally never moved after the builder; a big 'move' of one = its slot now
    // holds another sprite (m290). Debris objects (pieces built at one anchor, moved apart by the game) are not strips: they keep following the moves.
    std::unordered_set<u32> stripObj_;
    { static const u8 W_[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}; std::unordered_map<u32, std::vector<std::pair<s32, s32>>> rows_; std::unordered_map<u32, s32> wd_;
      for (size_t j_ = 0; j_ < gP2Cur[e].size() && j_ < gP2CurS[e].size(); j_++) { const P2Ent& q_ = gP2Cur[e][j_]; const u32 ob_ = q_.mgr >> 16; if (ob_ == 0xFFFFu || ((q_.a0 >> 14) & 3) == 3) continue;
          s32 bx_ = gP2CurS[e][j_].bx; if (bx_ >= 256) bx_ -= 512; rows_[ob_].push_back({gP2CurS[e][j_].by, bx_}); wd_[ob_] = W_[(q_.a0 >> 14) & 3][(q_.a1 >> 14) & 3]; }
      for (auto& kv : rows_) { auto& v = kv.second; if (v.size() < 6) continue; bool same_ = true; for (auto& p : v) same_ &= p.first == v[0].first; if (!same_) continue;
          std::vector<s32> xs_; for (auto& p : v) xs_.push_back(p.second); std::sort(xs_.begin(), xs_.end()); bool ok_ = true; for (size_t k = 1; k < xs_.size(); k++) ok_ &= (xs_[k] - xs_[k - 1]) == wd_[kv.first];
          if (ok_) stripObj_.insert(kv.first); } }
    for (size_t j_ = 0; j_ < gP2Cur[e].size(); j_++) { P2Ent n_ = gP2Cur[e][j_]; const P2Sl& sl_ = gP2CurS[e][j_];
        if (!reuseOld_ && sl_.slot >= 0x02000000 && lastAt_[sl_.slot] != j_) { nr_++; continue; }
        if (sl_.slot != gP2Slot && sl_.slot >= 0x02000000 && sl_.slot < 0x02400000 + melonDS::ExtMainRAM && !(n_.mgr & 0x100)) {
            static const bool snapOld_ = getenv("SR_P2_SNAPOLD") != nullptr; const u16* o_ = (sl_.snap && !snapOld_) ? sl_.sn : (const u16*)(gP2N->MainRAM + ((sl_.slot - 0x02000000) & 0xFFFFFE));   // m290: the slot as the frame left it
            if ((o_[2] & 0x3FF) == (n_.a2 & 0x3FF)) {
                if ((o_[0] & 0x300) == 0x200) { nh_++; continue; }
                s32 dx_ = (s32)((o_[1] & 0x1FF) - sl_.bx) & 0x1FF; if (dx_ >= 256) dx_ -= 512;
                { static const int pt_ = getenv("SR_POSTTILE") ? atoi(getenv("SR_POSTTILE")) : -1; if (pt_ >= 0 && (int)(n_.a2 & 0x3FF) == pt_) { const u32 k_ = (sl_.slot - sl_.base) / 8; const u16* h_ = (const u16*)&gP2N->GPU.OAM[e * 1024 + (k_ & 127) * 8]; fprintf(stderr, "POSTT f%d e%u tile %d built %d,%d now %d,%d a0 %04x a1 %04x k %u oam %04x %04x %04x\n", gFrameI, e, pt_, (int)sl_.bx, (int)sl_.by, (int)(o_[1] & 0x1FF), (int)(o_[0] & 0xFF), o_[0], o_[1], k_, h_[0], h_[1], h_[2]); } }
                s32 dy_ = (s32)((o_[0] & 0xFF) - sl_.by) & 0xFF; if (dy_ >= 128) dy_ -= 256;
                { static const bool pk_ = getenv("SR_P2_POSTPARKOLD") != nullptr;   // m287 (user state 27a59b30, Plant Kingdom 2 roots: one debris piece stuck at the DS screen's left edge):
                  // the game parks a finished piece by moving its slot far off the DS screen (OAM x 257 / y 156); taken as a move (9-bit wrap) it landed
                  // inside the view. A jump of > 64 px to a place the DS does not show = hidden.
                  if (!pk_ && (std::abs(dx_) > 64 || std::abs(dy_) > 64)) { s32 ox_ = o_[1] & 0x1FF; if (ox_ >= 256) ox_ -= 512; s32 oy_ = o_[0] & 0xFF; if (oy_ >= 192) oy_ -= 256;
                      if (ox_ <= -32 || ox_ >= 256 || oy_ <= -32 || oy_ >= 192) { nh_++; continue; } }
                  // m290 (user video + state 898e305d, Plant Kingdom 2: water-line pieces scattered at several heights after Super Sonic broke the woven
                  // roots): with the root debris (same tiles 289 / 291 as the water line) the game's list was reordered between the builder and this
                  // read-back - a slot then holds ANOTHER sprite (same tile), and its place became this entry's 'move' (24-77 px). Pieces in flight move
                  // a few px per frame: a jump > 24 px means the slot is not this sprite any more - the entry is left out (the DS showed no line there).
                  static const bool big_ = getenv("SR_P2_POSTBIGOLD") == nullptr; static const int lim_ = getenv("SR_P2_POSTBIG") ? atoi(getenv("SR_P2_POSTBIG")) : 24;
                  if (!pk_ && big_ && (std::abs(dx_) > lim_ || std::abs(dy_) > lim_) && stripObj_.count(n_.mgr >> 16)) { nh_++; continue; } }
                if (dx_ || dy_) { nm_++; n_.x += dx_; n_.y += dy_; } } }
        if ((n_.a0 & 0x100) && sl_.base >= 0x02000000 && !gP2AffOff_) {   // m171 (user: the Altitude Limit glider / parachute distorted while it moves and turns): an
            // affine sprite's parameters were taken from the engine's OAM, which can hold another frame's list (its rotation group then belongs to a
            // different sprite or angle); read them from this list itself (group n at list start + n * 32 + 6, 14, 22, 30) as the slot's attributes.
            const u32 g_ = sl_.base + ((n_.a1 >> 9) & 31) * 32;
            if (g_ >= 0x02000000 && g_ + 32 < 0x02400000 + melonDS::ExtMainRAM) { const u8* m_ = gP2N->MainRAM + ((g_ - 0x02000000) & 0xFFFFFE); for (int k = 0; k < 4; k++) n_.aff[k] = *(const s16*)(m_ + 6 + 8 * k); n_.mgr |= 0x200u; } }
        k_.push_back(n_); }
    { static const bool lg_ = getenv("SR_P2_POSTLOG") != nullptr; if (lg_ && (nm_ || nh_ || nr_)) fprintf(stderr, "POST f%d e%u moved %d hidden %d reused %d of %d\n", gFrameI, e, nm_, nh_, nr_, (int)gP2Cur[e].size()); }
    gP2Cur[e].swap(k_); }
static bool srHeapUsed(melonDS::NDS& nds, u32 ad_, u32 len_) {   // m207: [ad_, ad_+len_) inside ONE used NNS expanded-heap block ('UD' header, size covering it)
    for (u32 b_ = (ad_ & ~3u) - 0x10u; b_ + 0x2000u >= ad_ && b_ >= 0x02000000u; b_ -= 4) { const u16 sg_ = *(u16*)(nds.MainRAM + mo9(b_));
        if (sg_ == 0x5544 || sg_ == 0x4652) { const u32 sz_ = *(u32*)(nds.MainRAM + mo9(b_ + 4)); if (sz_ < 0x400000u && ad_ >= b_ + 0x10 && ad_ + len_ <= b_ + 0x10 + sz_) return sg_ == 0x5544; } }
    return false; }
static void srE4Watch(u32* R, u32 pc) { if (gFrameI < 280 || gFrameI > 286 || !gHeapN) return; const u32 w_ = *(u32*)(gHeapN->MainRAM + (pc & 0x3FFFFF)); const u32 rn_ = (w_ >> 16) & 15, rd_ = (w_ >> 12) & 15; const u32 a_ = R[rn_] + 0xE4;
    if ((a_ >= 0x02400a84 && a_ < 0x02400a84 + 0x140)) fprintf(stderr, "E4STR f%d pc %08x addr %08x val %08x lr %08x\n", gFrameI, pc, a_, R[rd_], R[14]); }
static u32 gWatchA = 0; static u32 gWatchV = 0xFFFFFFFFu;
static void srWatchChk(const char* where, u32 pc) { if (!gWatchA || !gHeapN) return; const u32 v_ = *(u32*)(gHeapN->MainRAM + (gWatchA & 0xFFFFFF)); if (v_ != gWatchV) { fprintf(stderr, "WCHG f%d %s pc %08x [%08x] %08x -> %08x\n", gFrameI, where, pc, gWatchA, gWatchV, v_); gWatchV = v_; } }
static void p2End(u32* R, u32) { srWatchChk("p2End", 0); gP2Cnt[5]++; if (!gP2On || !gP2Pend) return; gP2Pend = false; if (gP2Slot < 0x02000000 || gP2Slot >= 0x02400000 + melonDS::ExtMainRAM) { gP2Cnt[7]++; return; }   // 0x02032C3C (both attr2 paths end here)
    const u16* o_ = (const u16*)(gP2N->MainRAM + ((gP2Slot - 0x02000000) & 0xFFFFFE));   /* (m141: + the extended RAM: overflow slots) */ const u32 e_ = gP2Mgr & 1;
    if (gP2AffPend) { gP2AffBase[e_] = gP2AffPend; gP2AffPend = 0; }
    P2Ent n_{(gP2X >> 12) + (gP2Centre && !gP2LogOnly ? gP2XL : 0), (gP2Y >> 12) + (gP2Centre && e_ && !gP2LogOnly ? 192 : 0), o_[0], o_[1], o_[2], (u16)gP2Bucket, (gP2Mgr & 0xFF) | (gP2Fixed ? 0x100u : 0u) | ((gP2SlotPC & 0xFFFF) << 16), {256, 0, 0, 256}};   // mgr bits 16-31: the builder (slot PC low half, debug)   // eng bit 8: screen-fixed sprite (DS screen coordinates)
    { if (gP2ObjId) n_.mgr = (n_.mgr & 0xFFFF) | ((gP2Obj & 0xFFFF) << 16); }
    if (getenv("SR_P2MISLOG")) { const s32 cx_ = gP2X >> 12, cy_ = gP2Y >> 12; const bool mx_ = ((cx_ - (s32)(o_[1] & 0x1FF)) & 0x1FF) != 0, my_ = ((cy_ - (s32)(o_[0] & 0xFF)) & 0xFF) != 0;
        static int nm_ = 0, nt_ = 0; nt_++; if ((mx_ || my_) && !(o_[0] & 0x300) ) { nm_++; if (nm_ < 400) fprintf(stderr, "P2MIS f%d cap %d,%d oam %d,%d tile %d pal %d fixed %d\n", gFrameI, cx_, cy_, (int)(o_[1] & 0x1FF), (int)(o_[0] & 0xFF), (int)(o_[2] & 0x3FF), (int)(o_[2] >> 12), (int)gP2Fixed); } if (nt_ % 20000 == 0) fprintf(stderr, "P2MIS total %d mismatched %d\n", nt_, nm_); }   // m287 debug
    static const bool plyLog_ = getenv("SR_PLYLOG") != nullptr; if (plyLog_) fprintf(stderr, "ENT %d %d %04x %04x %04x %08x\n", n_.x, n_.y, o_[0], o_[1], o_[2], n_.mgr);
    const bool hudLike_ = [&]() { static const bool sh_ = getenv("SR_P2_STAMPHUD") != nullptr; if (sh_) return false; const u32 a2_ = o_[2], pr_ = (a2_ >> 10) & 3, pl_ = a2_ >> 12; if (pr_ != 0 || ((o_[0] >> 10) & 3) == 1) return false;   // m213 (user: junk HUD pieces since m212): HUD-rule
        if (gGameK == 0 ? (pl_ != 1 || (o_[0] & 0x2000)) : pl_ > (gGameK == 2 ? 3u : 2u)) return false;   // entries (Rush: priority 0, palette 1, 4 bpp; Rush Adventure palettes 0-2, Colors 0-3)
        s32 x_ = o_[1] & 0x1FF; if (x_ >= 256) x_ -= 512; s32 y_ = o_[0] & 0xFF; if (y_ >= 192) y_ -= 256;   // in the DS HUD zones (top rows, left column) stay in screen terms: the
        return y_ < 26 || x_ < 64 || (y_ >= 150 && x_ < 96); }();   // m218 (user state, Colors: the lives row's 5th pip at DS x 67 moved with the level): + the bottom-left HUD row                                                                     // compositor finds the HUD at its exact DS place
    static const int plyR_ = getenv("SR_P2_PLYR") ? atoi(getenv("SR_P2_PLYR")) : 32;
    const bool nearPly_ = gPlyOK && plyR_ > 0 && [&]() { static const u8 W_[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}, H_[3][4] = {{8, 16, 32, 64}, {8, 8, 16, 32}, {16, 32, 32, 64}};
        const u32 sh_ = (o_[0] >> 14) & 3, sz_ = (o_[1] >> 14) & 3; if (sh_ == 3) return false; const s32 db_ = ((o_[0] & 0x300) == 0x300) ? 2 : 1;
        const s32 cx_ = n_.x + W_[sh_][sz_] * db_ / 2, cy_ = n_.y + H_[sh_][sz_] * db_ / 2;   // m214 (user: Colors boost aura behind Sonic since m212): effects that move with the
        return std::abs(cx_ - gPlyE[0]) < plyR_ && std::abs(cy_ - gPlyE[1]) < plyR_; }();                // player keep the screen place they were built with (as the 3D player), not the world place
    n_.nearP = nearPly_;   // m220: a piece next to the player (all pieces of its object keep screen terms at export)
    { static const int wt_ = getenv("SR_ENTWHY") ? atoi(getenv("SR_ENTWHY")) : -1; if (wt_ >= 0 && (int)(o_[2] & 0x3FF) == wt_) fprintf(stderr, "ENTWHY f%d x %d y %d capvoff %d fixed %d hud %d near %d view %d,%d slotpc %08x obj %08x\n", gFrameI, n_.x, n_.y, (int)gP2CapVOff, (int)gP2Fixed, (int)hudLike_, (int)nearPly_, gViewNow[0], gViewNow[1], gP2SlotPC, gP2Obj); }
    if (!gP2CapVOff && !gP2Fixed && !hudLike_ && !nearPly_ && gViewNow[0] != (s32)0x80000000 && gViewNow[1] != (s32)0x80000000) { n_.x += gViewNow[0]; n_.y += gViewNow[1]; n_.mgr |= 0x1000u; n_.cvx = gViewNow[0]; n_.cvy = gViewNow[1]; if (gGameK == 2) n_.ccx = (s32)p2Rd32(JA(0x02163EC4u) + 0x2C); }   // m261: + the DS camera X (20.12) the game placed it with (Colors)   // m212: kept in world terms (+ the view it was placed with) until the list is sent
    { static const bool od_ = getenv("SR_P2_OBJDBG") != nullptr; if (od_ && !(o_[0] & 0x100)) { n_.aff[0] = (s16)(gP2Obj & 0xFFFF); n_.aff[1] = (s16)(gP2Obj >> 16); } }
    if (gP2Slot <= gP2LastSlot[e_] || !gP2CycBase[e_]) gP2CycBase[e_] = gP2Slot;   // first slot of this list = the shadow OAM buffer's start
    const u32 ab_ = gP2AffBase[e_] ? gP2AffBase[e_] : gP2CycBase[e_];
    if ((o_[0] & 0x100) && ab_) { u32 g_ = ab_ + ((o_[1] >> 9) & 31) * 32; if (inRam9(g_) && inRam9(g_ + 31)) for (int k = 0; k < 4; k++) n_.aff[k] = *(s16*)(gP2N->MainRAM + (mo9(g_ + 6 + 8 * k) & ~1u));   /* m191: extended RAM too */ }
    if (gP2Slot <= gP2LastSlot[e_]) { p2Post(e_); gP2DoneF[e_] = gFrameI; gP2DoneV[e_][0] = gP2CurV[e_][0]; gP2DoneV[e_][1] = gP2CurV[e_][1]; gP2CurV[e_][0] = gViewNow[0]; gP2CurV[e_][1] = gViewNow[1]; gP2Done[e_].swap(gP2Cur[e_]); gP2Cur[e_].clear(); gP2CurS[e_].clear(); }   // the game started a new sprite list for this engine: the last one is complete
    if (gP2CapSl[e_].size() > 8192) gP2CapSl[e_].clear(); gP2CapSl[e_].push_back(gP2Slot);   // (games without the allocator hooks: bounded)
    if (gP2StaleOn && !(n_.mgr & 0x100) && gP2Obj >= 0x02000000 && gP2Obj + 0x60 < 0x02400000 + melonDS::ExtMainRAM) {   // m180 (SR_SPRLOG, Rush Adventure): sprite objects whose graphics block is free (stale)
        const u8* M_ = gP2N->MainRAM; auto r32_ = [&](u32 a) { return *(const u32*)(M_ + ((a - 0x02000000) & 0xFFFFFC)); }; auto r16_ = [&](u32 a) { return *(const u16*)(M_ + ((a - 0x02000000) & 0xFFFFFE)); };
        const u32 en_ = r32_(gP2Obj + 4) & 1, ad_ = r32_(gP2Obj + 0x44), cap_ = r16_(r32_(JA(0x02078d58)) + 2 * en_), rb_ = r32_(JA(0x02078d5c)) + en_ * 2048;
        const u32 off_ = r16_(r32_(JA(0x02078d60)) + 2 * en_), sh_ = r16_(r32_(JA(0x02078d64)) + 2 * en_), vb_ = r32_(r32_(JA(0x02078d68)) + 4 * en_);
        if (ad_ >= vb_ && cap_ <= 1024) { const s32 k_ = (s32)(((ad_ - vb_) >> 5) >> sh_) - (s32)off_; bool used_ = false;
            for (u32 j_ = 0; j_ < cap_ && (s32)j_ <= k_; ) { const u16 n2_ = r16_(rb_ + 2 * j_); if (n2_) { if (k_ >= (s32)j_ && k_ < (s32)(j_ + n2_)) { used_ = true; break; } j_ += n2_; } else j_++; }
            gP2StaleTot++; if (!used_ && k_ >= 0) { gP2StaleN++; if (gP2StaleLog < 40) { gP2StaleLog++; fprintf(stderr, "STALEGFX f%d obj %08x eng %u block %d at %d,%d\n", gFrameI, gP2Obj, en_, k_, n_.x, n_.y); } } } }
    if (getenv("SR_VGCHK") && !(n_.mgr & 0x101) && gP2Obj >= 0x02000000 && gP2Obj + 0x48 < 0x02400000 + melonDS::ExtMainRAM) {   // debug: is [obj + off] this sprite's graphics address?
        static int ok_[4] = {0}, tot_ = 0; static const int offs_[4] = {0x44, 0x48, 0x40, 0x3c}; tot_++;
        for (int q = 0; q < 4; q++) { const u32 ad_ = *(const u32*)(gP2N->MainRAM + ((gP2Obj + offs_[q] - 0x02000000) & 0xFFFFFC)); if (ad_ >= 0x06400000 && ad_ < 0x06440000) { const u32 b_ = (ad_ - 0x06400000) / (32u << ((gP2N->GPU.GPU2D_A.DispCnt >> 20) & 3)); if (((n_.a2 & 0x3FF) - b_ & 0x3FF) < 128) ok_[q]++; } }
        if (tot_ % 5000 == 0) fprintf(stderr, "VGCHK %d: +44 %d +48 %d +40 %d +3c %d\n", tot_, ok_[0], ok_[1], ok_[2], ok_[3]); }
    if (getenv("SR_VGCHK2") && !(n_.mgr & 0x101) && gP2Obj >= 0x02000000 && gP2Obj + 0x200 < 0x02400000 + melonDS::ExtMainRAM) {   // debug: find the graphics address field
        static int ok_[128] = {0}, tot_ = 0; tot_++;
        for (int q = 0; q < 128; q++) { const u32 ad_ = *(const u32*)(gP2N->MainRAM + ((gP2Obj + 4 * q - 0x02000000) & 0xFFFFFC)); if (ad_ >= 0x06400000 && ad_ < 0x06440000) { const u32 b_ = (ad_ - 0x06400000) / 64; if ((((n_.a2 & 0x3FF) - b_) & 0x3FF) < 128) ok_[q]++; } }
        if (tot_ % 5000 == 0) { fprintf(stderr, "VGCHK2 %d:", tot_); for (int q = 0; q < 128; q++) if (ok_[q] > tot_ / 10) fprintf(stderr, " +%x=%d", 4 * q, ok_[q]); fprintf(stderr, "\n"); } }
    if (gVGOn && !(n_.mgr & 1) && gP2Obj >= 0x02000000 && gP2Obj + 0x48 < 0x02400000 + melonDS::ExtMainRAM) {   // m191: graphics in the extended sprite VRAM: the tile's high bits (the sprite's graphics address: [obj + 0x44], Rush [obj + 0x34])
        const u32 ad_ = *(const u32*)(gP2N->MainRAM + ((gP2Obj + (gVC2.kind ? 0x34 : 0x44) - 0x02000000) & 0xFFFFFC)), vb_ = 0x06400000;
        if (ad_ >= vb_ + 0x10000 && ad_ < vb_ + 0x40000) { const u32 bnd_ = 32u << ((gP2N->GPU.GPU2D_A.DispCnt >> 20) & 3), base_ = (ad_ - vb_) / bnd_, t_ = n_.a2 & 0x3FF;
            const u32 real_ = base_ + ((t_ - base_) & 0x3FF); if ((real_ >> 10) && (real_ >> 10) < 4) n_.mgr |= (real_ >> 10) << 10; } }
    if (gVPOn && !(n_.a0 & 0x2000) && ((n_.a2 >> 12) & 15) == 15 && gP2Obj >= 0x02000000 && gP2Obj + 0x94 < 0x02400000 + melonDS::ExtMainRAM) {   // m190: a sprite drawn with a virtual palette slot
        const u8* M_ = gP2N->MainRAM + ((gP2Obj - 0x02000000) & 0xFFFFFC); int k_ = vpIdx(*(const u16*)(M_ + 0x50)); if (k_ < 0) k_ = vpIdx(*(const u16*)(M_ + 0x90));
        if (k_ >= 0) n_.pad = (u16)((n_.pad & 0xFF) | ((k_ + 1) << 8)); }
    gP2LastSlot[e_] = gP2Slot; gP2Cur[e_].push_back(n_); gP2CurS[e_].push_back({gP2Slot, gP2CycBase[e_], (u16)(o_[1] & 0x1FF), (u16)(o_[0] & 0xFF)}); gP2Ents.push_back(n_); }
static void p2Aff(u32* R, u32) { { static int dn_ = 0; if (dn_ < 6 && getenv("SR_P2_DBG")) { dn_++; fprintf(stderr, "P2AFF on %d r0 %08x sp %08x\n", (int)gP2On, R[0], R[13]); } } if (!gP2On || !gP2N) return; u32 idx_ = p2Rd32(R[13] + 0x30) & 31;   /* (the stack is in DTCM) */ gP2AffPend = R[0] - idx_ * 32; }   // 0x02032AF8: the affine group's 4 params written

// Phase 2 generic profile (Rush Adventure, Colors): actions at hooked PCs, one handler. BOXW/BOXH: R[reg] = R[reg] < W/H ? 0 : big
// (whole-cell box tests vs 256/192); ADDW/ADDH: R[reg] += W-256 / H-192 (entry clip "origin + 256" limits); PRE: engine = R0, sort bucket
// = R1 (before the slot allocator call); SLOT: slot = R0, x = R[a], y = R[b] (after the call); END: the entry is complete.
enum P2Act { P2_BOXW, P2_BOXH, P2_ADDW, P2_ADDH, P2_PRE, P2_SLOT, P2_END, P2_OBJ, P2_CAM, P2_XR, P2_YR, P2_XLO, P2_XHI, P2_YLO, P2_YHI, P2_ZERO, P2_MH, P2_RST, P2_SLOTS, P2_OVE, P2_OVF, P2_OVR, P2_OVT, P2_ALL };   // MH: save R[a], mask it against W (b 0) / H (b 1); RST: put saved registers back   // ZERO: R[a] = 0 (a test that must fail)   // OBJ: an object's draw starts (screen-fixed until CAM: the camera is applied)
struct P2Hook { u32 pc; int act, a, b; int c = 0, d = 0; u32 hits = 0, pass = 0; };   // c: shift of the compared value (12 = 20.12), d: save the register (put back by RST)
static bool gP2SkipB = false; static bool gP2OvFull = false; static u32 gP2OvBase = 0, gP2OvE = 0, gP2OvB = 0, gP2OvN[2] = {0, 0}; static std::vector<P2Hook> gP2Gen; static u32 gP2Sv[16]; static u16 gP2SvMask = 0;
static s32 p2YL(const u32* R, int how = -1) { if (how >= 0) return how; if (how <= -100) return (R[-100 - how] & 1) ? 192 : 0;   /* -100 - reg: the engine is in a register */ return gP2N && (gP2N->ARM9Read32(R[10] + (how == -2 ? 0 : 4)) & 1) ? 192 : 0; }   /* builder struct r10: engine at +4 (Rush Adventure / Colors) or +0 (Rush 1, how -2) */
static void p2FixList(u32 e) {   // m141: the allocator starts engine e's next list: its slots no builder hook captured are screen-fixed UI (dialog boxes,
    std::vector<P2Ent> f_;           //  menus): kept at their DS place (view x + XL, engine B + 192), same as the screen-fixed sprites the hooks capture
    if (gP2N && gP2Centre && !gP2LogOnly) for (auto& sb : gP2AllSl[e]) {
        if (std::find(gP2CapSl[e].begin(), gP2CapSl[e].end(), sb.first) != gP2CapSl[e].end()) continue;
        if (sb.first < 0x02000000 || sb.first >= 0x02400000 + melonDS::ExtMainRAM) continue;
        const u16* o_ = (const u16*)(gP2N->MainRAM + ((sb.first - 0x02000000) & 0xFFFFFE)); if ((o_[0] & 0x300) == 0x200) continue;
        s32 x_ = o_[1] & 0x1FF, y_ = o_[0] & 0xFF; if (x_ >= 256) x_ -= 512; if (y_ >= 192) y_ -= 256;
        P2Ent n_{x_ + gP2XL, y_ + (e ? 192 : 0), o_[0], o_[1], o_[2], (u16)sb.second, e | 0x100u | (0xFFFFu << 16), {256, 0, 0, 256}}; f_.push_back(n_); }
    gP2Fix[e].swap(f_); gP2AllSl[e].clear(); gP2CapSl[e].clear(); }
static void p2Gen(u32* R, u32 pc) {
    if (!gP2On) return;
    for (auto& h : gP2Gen) if (h.pc == pc && ++h.hits) { if (gP2LogOnly && h.act != P2_PRE && h.act != P2_SLOT && h.act != P2_SLOTS && h.act != P2_END) continue; switch (h.act) {
        case P2_BOXW: R[h.a] = ((s32)R[h.a] < gP2W) ? 0 : 0x7FFFFFFF; break;
        case P2_BOXH: R[h.a] = ((s32)R[h.a] < gP2H) ? 0 : 0x7FFFFFFF; break;
        case P2_ADDW: R[h.a] += (u32)(gP2W - 256); break;
        case P2_ADDH: R[h.a] += (u32)(gP2H - 192); break;
        case P2_PRE: gP2Mgr = R[0] & 1; gP2Bucket = R[1]; gP2SkipB = h.b == 1 && (R[0] & 1); break;   // b 1: engine A only (per-screen builders: the B copy is the same object on the bottom screen)
        case P2_OVE: gP2OvE = R[0] & 1; gP2OvB = R[1]; break;
        case P2_OVT: { static const int lim_ = getenv("SR_P2_OVTEST") ? atoi(getenv("SR_P2_OVTEST")) : 0; if (lim_ && (int)R[h.a] >= lim_) R[h.a] = 200; gP2OvFull = R[h.a] >= 128; } break;   // test: a lower limit (the overflow path)                                                         // allocator entry: engine
        case P2_OVR: if (R[h.a] == 0) { gP2OvN[gP2OvE] = 0; p2FixList(gP2OvE); } break;                 // normal path, count 0: a new list (the last one's screen-fixed sprites)
        case P2_ALL: if (gP2AllSl[gP2OvE].size() < 8192) gP2AllSl[gP2OvE].push_back({R[0], gP2OvB & 31}); break;   // every slot handed out
        case P2_OVF: if (gP2OvBase && !gP2LogOnly && gP2OvFull) { gP2OvFull = false; R[0] = gP2OvBase + gP2OvE * 0x8000 + (gP2OvN[gP2OvE]++ & 0xFFF) * 8; gP2Cnt[3]++; if (h.b && gP2AllSl[gP2OvE].size() < 8192) gP2AllSl[gP2OvE].push_back({R[0], gP2OvB & 31}); } break;   // full: an extra slot
        case P2_SLOTS: if (gP2SkipB) { gP2SkipB = false; gP2CapSl[1].push_back(R[0]); break; } gP2Cnt[4]++; gP2X = (s32)p2Rd32(R[13] + h.a) << 12; gP2Y = (s32)p2Rd32(R[13] + h.b) << 12; gP2Slot = R[0]; gP2SlotPC = pc; gP2Obj = R[10]; gP2Pend = true; break;   // x / y on the stack (DTCM)
        case P2_SLOT: if (gP2SkipB) { gP2SkipB = false; gP2CapSl[1].push_back(R[0]); break; } gP2Cnt[4]++; gP2X = (s32)R[h.a] << (12 - h.c); gP2Y = (s32)R[h.b] << (12 - h.c); gP2Slot = R[0]; gP2SlotPC = pc; gP2Obj = R[10]; gP2Pend = true;
            break;
        // Centre-camera mode (Rush Adventure / Colors): the sprite cameras stay the centre worker's (screen-fixed sprites keep their DS place);
        // the tests accept the whole view around it: x in [-XL, W-XL), y in [-YL, H-YL) with YL = 0 (engine A, top band) / 192 (engine B).
        case P2_XR: case P2_YR: { const bool x_ = h.act == P2_XR; const s32 base_ = x_ ? 256 : 192, org_ = (s32)R[h.b] - base_, v_ = (s32)R[h.a] - org_;
            const s32 lo_ = x_ ? gP2XL : (h.d ? p2YL(R, h.d) : p2YL(R)), hi_ = (x_ ? gP2W : gP2H) - lo_; const bool ok_ = v_ >= -lo_ - org_ && v_ < hi_; h.pass += ok_; R[h.a] = ok_ ? 0 : 1; R[h.b] = ok_ ? 1 : 0; break; }
        case P2_XLO: if (h.d) { gP2Sv[h.a] = R[h.a]; gP2SvMask |= (u16)(1u << h.a); } R[h.a] = ((s32)R[h.a] > -(gP2XL << h.c)) ? 1 : 0; break;
        case P2_ZERO: R[h.a] = 0; break;
        case P2_MH: gP2Sv[h.a] = R[h.a]; gP2SvMask |= (u16)(1u << h.a); R[h.a] = ((s32)R[h.a] < (h.b ? gP2H : gP2W)) ? 0 : 0x7FFFFFFF; break;
        case P2_RST: for (int r_ = 0; r_ < 16; r_++) if (gP2SvMask & (1u << r_)) R[r_] = gP2Sv[r_]; gP2SvMask = 0; break;
        case P2_XHI: if (h.d) { gP2Sv[h.a] = R[h.a]; gP2SvMask |= (u16)(1u << h.a); } R[h.a] = ((s32)R[h.a] < ((gP2W - gP2XL) << h.c)) ? 0 : 0x7FFFFFFF; break;
        case P2_YLO: if (h.d) { gP2Sv[h.a] = R[h.a]; gP2SvMask |= (u16)(1u << h.a); } R[h.a] = ((s32)R[h.a] > -(p2YL(R, h.b) << h.c)) ? 1 : 0; break;   // b: YL (0 / 192), -1 / -2 = from the builder's engine
        case P2_YHI: if (h.d) { gP2Sv[h.a] = R[h.a]; gP2SvMask |= (u16)(1u << h.a); } R[h.a] = ((s32)R[h.a] < ((gP2H - p2YL(R, h.b)) << h.c)) ? 0 : 0x7FFFFFFF; break;
        case P2_OBJ: gP2Fixed = true; break;
        case P2_CAM: gP2Fixed = false; break;
        case P2_END: p2End(R, pc); break; } } }
static std::map<u32, u32> gP2Probe;   // debug: SR_P2_PROBE=pc,pc,... hit counts (with the worker's frame-end report)
static std::map<u64, u32> gP2ProbeLR;
#include <cstdarg>
static void superOffLog(const char* fmt, ...) {   // m161: every time Super ends and why -> SR_LOGDIR/super_log.txt (or the working folder)
    static FILE* f_ = nullptr; if (!f_) { const char* d_ = getenv("SR_LOGDIR") ? getenv("SR_LOGDIR") : getenv("SR_STATE_DIR"); std::string p_ = std::string(d_ ? d_ : ".") + "/super_log.txt"; f_ = fopen(p_.c_str(), "a"); if (!f_) return; }
    va_list ap; va_start(ap, fmt); vfprintf(f_, fmt, ap); va_end(ap); fputc('\n', f_); fflush(f_); }
static void p2ProbeCb(u32* R, u32 pc) { if (gP2On) { gP2Probe[pc]++; gP2ProbeLR[((u64)pc << 32) | R[14]]++; }
    static FILE* rl_ = getenv("SR_P2_REGLOG") ? fopen((std::string(getenv("SR_P2_REGLOG")) + "." + (getenv("SR_CLIPX") ? getenv("SR_CLIPX") : "0") + "_" + (getenv("SR_A_HALF") ? getenv("SR_A_HALF") : "0")).c_str(), "w") : nullptr;   // m151: SR_P2_REGLOG=file: every probe hit's registers
    if (rl_) { fprintf(rl_, "%d %08x", gFrameI, pc); for (int k = 0; k < 15; k++) fprintf(rl_, " %08x", R[k]);
        if (gP2N && R[0] >= 0x02000000 && R[0] < 0x02400000 + melonDS::ExtMainRAM - 0x100) { const u8* m_ = gP2N->MainRAM + (R[0] - 0x02000000); fprintf(rl_, " | %d %d %08x %d %d %d %d %08x", *(s16*)(m_ + 8), *(s16*)(m_ + 10), *(u32*)(m_ + 0x3C), *(s16*)(m_ + 104), *(s16*)(m_ + 106), *(s16*)(m_ + 108), *(s16*)(m_ + 110), *(u32*)(m_ + 0x64)); }
        fputc('\n', rl_); } }
static void p2Profile(const char* game) { gP2ObjId = strcmp(game, "ASC") != 0 && !getenv("SR_P2_NOOBJID");
    using namespace melonDS::TraceOracle; gP2Gen.clear();
    if (!strcmp(game, "ASC")) {   // Rush 1 (m139: centre-camera scheme as Rush Adventure / Colors; engine = [r10])
        gP2Centre = true;
        gP2Gen = {
            // 20.12 cells 0x02032960-0x02032C3C: x r5, y r4 (20.12); entry tests 0x020329FC (x + w > 0), 0x02032A04 (x < 256), 0x02032A14 (y + h > 0), 0x02032A1C (y < 192)
            {0x020329fc, P2_XLO, 0, 0, 12, 0}, {0x02032a04, P2_XHI, 5, 0, 12, 1}, {0x02032a0c, P2_RST, 0, 0},
            {0x02032a14, P2_YLO, 0, -2, 12, 0}, {0x02032a1c, P2_YHI, 4, -2, 12, 1}, {0x02032a24, P2_RST, 0, 0}, {0x02032a5c, P2_RST, 0, 0},
            {0x02032b3c, P2_PRE, 0, 0}, {0x02032b40, P2_SLOT, 5, 4, 12, 0}, {0x02032c3c, P2_END, 0, 0},
            // integer cells 0x02032DC0-0x020331DC: box 0x02032E74 / E8C (x) and EA4 / EBC (y); entries x r8, y r9: 0x02033064 / 306C, 307C / 3084
            {0x02032e74, P2_XLO, 1, 0}, {0x02032e8c, P2_XHI, 1, 0}, {0x02032ea4, P2_YLO, 1, -2}, {0x02032ebc, P2_YHI, 1, -2},
            {0x02033064, P2_XLO, 0, 0}, {0x0203306c, P2_XHI, 8, 0, 0, 1}, {0x02033074, P2_RST, 0, 0},
            {0x0203307c, P2_YLO, 0, -2}, {0x02033084, P2_YHI, 9, -2, 0, 1}, {0x0203308c, P2_RST, 0, 0}, {0x020330c4, P2_RST, 0, 0},
            {0x020330cc, P2_PRE, 0, 0}, {0x020330d0, P2_SLOT, 8, 9}, {0x020331c0, P2_END, 0, 0},
            // shatter pieces / particles 0x0206AE60-0x0206B1F4 (x r5, y r4) and 0x0206B5F0-0x0206B700 (x r11, y r8)
            {JA(0x0206b044), P2_XLO, 0, 0}, {JA(0x0206b04c), P2_XHI, 5, 0, 0, 1}, {JA(0x0206b054), P2_RST, 0, 0}, {JA(0x0206b058), P2_YLO, 0, -2}, {JA(0x0206b060), P2_YHI, 4, -2, 0, 1}, {JA(0x0206b068), P2_RST, 0, 0}, {JA(0x0206b078), P2_RST, 0, 0},
            {JA(0x0206b120), P2_PRE, 0, 0}, {JA(0x0206b124), P2_SLOT, 5, 4}, {JA(0x0206b1bc), P2_END, 0, 0},
            {JA(0x0206b618), P2_XLO, 0, 0}, {JA(0x0206b620), P2_XHI, 11, 0, 0, 1}, {JA(0x0206b628), P2_RST, 0, 0}, {JA(0x0206b62c), P2_YLO, 0, -2}, {JA(0x0206b634), P2_YHI, 8, -2, 0, 1}, {JA(0x0206b63c), P2_RST, 0, 0}, {JA(0x0206b64c), P2_RST, 0, 0},
            {JA(0x0206b654), P2_PRE, 0, 0}, {JA(0x0206b658), P2_SLOT, 11, 8}, {JA(0x0206b6f0), P2_END, 0, 0} }; }
    if (!strcmp(game, "A3Y")) {   // Rush Adventure: integer cells 0x020806xx-0x02080B3C, 20.12 / affine cells 0x02080E00-0x020812B4; slot allocator 0x0207D578 (r0 engine, r1 bucket)
        gP2Centre = true;
        gP2Gen = { {JA(0x0208073c), P2_XLO, 1, 0} /* m151: was 0x02080738 (the sub before the compare: flipped objects left of the DS screen were cut) */, {JA(0x02080750), P2_XHI, 1, 0}, {JA(0x02080768), P2_XLO, 1, 0}, {JA(0x0208077c), P2_XHI, 1, 0},
                   {JA(0x020807a0), P2_YLO, 1, -1}, {JA(0x020807b4), P2_YHI, 1, -1}, {JA(0x020807cc), P2_YLO, 1, -1}, {JA(0x020807e0), P2_YHI, 1, -1},
                   // per-screen visibility of a sprite (0x020815D0: screen 0 = top / engine A at [+104], screen 1 at [+108]; r4)
                   {JA(0x02081648), P2_XLO, 4, 0}, {JA(0x02081658), P2_XHI, 4, 0}, {JA(0x02081670), P2_XLO, 4, 0}, {JA(0x02081680), P2_XHI, 4, 0},
                   {JA(0x020816a4), P2_YLO, 4, 0}, {JA(0x020816b4), P2_YHI, 4, 0}, {JA(0x020816cc), P2_YLO, 4, 0}, {JA(0x020816dc), P2_YHI, 4, 0},
                   {JA(0x02081714), P2_ZERO, 4, 0}, {JA(0x0208173c), P2_ZERO, 4, 0},   // screen 1 (bottom): hidden - screen 0 covers the whole view (one pass, engine A)
                   {JA(0x020809b8), P2_XR, 2, 1}, {JA(0x020809cc), P2_YR, 1, 0}, {JA(0x02080a24), P2_PRE, 0, 0}, {JA(0x02080a28), P2_SLOT, 8, 9}, {JA(0x02080b14), P2_END, 0, 0},
                   {JA(0x02081058), P2_XR, 1, 0}, {JA(0x0208106c), P2_YR, 1, 0}, {JA(0x02081198), P2_PRE, 0, 0}, {JA(0x0208119c), P2_SLOT, 11, 9}, {JA(0x02081294), P2_END, 0, 0},
                   // m141: the two per-screen cell builders (objects drawn on both screens with per-screen offsets [obj+104 + 4 * screen], loop r9 =
                   //  engine; entry clip only when obj [+0x3C] & 0x800): integer cells 0x02081Axx-0x02081CF4 (x r11, y r8) and affine cells
                   //  0x020823xx-0x02082704 (x [sp+0x1C], y [sp+0x18]). Not hooked before: their sprites vanished off the DS screen (user: invisible sprites).
                   {JA(0x02081b54), P2_XR, 1, 0}, {JA(0x02081b6c), P2_YR, 1, 0, 0, -109}, {JA(0x02081bcc), P2_PRE, 0, 1}, {JA(0x02081bd0), P2_SLOT, 11, 8}, {JA(0x02081ce0), P2_END, 0, 0},
                   // m141: more than 128 sprites per engine (the whole view's): the allocator's full path (0x0207D594 .. bx lr 0x0207D5A4) returns a
                   //  dummy slot and the builders stop drawing. In the single-emulator worker it hands out slots in extra RAM instead (captured only;
                   //  the DS's own OAM list is unchanged).
                   {JA(0x0207d578), P2_OVE, 0, 0}, {JA(0x0207d58c), P2_OVT, 2, 0}, {JA(0x0207d5a4), P2_OVF, 0, 1}, {JA(0x0207d5a8), P2_OVR, 2, 0}, {JA(0x0207d610), P2_ALL, 0, 0},
                   {JA(0x020824a4), P2_XR, 1, 0}, {JA(0x020824bc), P2_YR, 1, 0, 0, -109}, {JA(0x020825dc), P2_PRE, 0, 1}, {JA(0x020825e0), P2_SLOTS, 0x1c, 0x18}, {JA(0x020826fc), P2_END, 0, 0} }; }
    if (!strcmp(game, "BXS")) {   // Colors: one builder 0x0205B1xx-0x0205B580 (x r11, y r9; entry clip 0x0205B364 / 0x0205B374), slot allocator 0x020552D8 (r0 engine, r1 bucket);
        gP2Centre = true;           //  per-screen visibility 0x0205B8F0 (r6; screen 0 [+104], screen 1 [+108])
        gP2Gen = { {JA(0x0205b364), P2_XR, 1, 0}, {JA(0x0205b374), P2_YR, 1, 0}, {JA(0x0205b46c), P2_PRE, 0, 0}, {JA(0x0205b470), P2_SLOT, 11, 9}, {JA(0x0205b560), P2_END, 0, 0},
                   {JA(0x0205b92c), P2_XLO, 6, 0}, {JA(0x0205b93c), P2_XHI, 6, 0}, {JA(0x0205b954), P2_XLO, 6, 0}, {JA(0x0205b964), P2_XHI, 6, 0},
                   {JA(0x0205b984), P2_YLO, 6, 0}, {JA(0x0205b994), P2_YHI, 6, 0}, {JA(0x0205b9a8), P2_YLO, 6, 0}, {JA(0x0205b9b8), P2_YHI, 6, 0},
                   {JA(0x0205b9ec), P2_ZERO, 6, 0}, {JA(0x0205ba14), P2_ZERO, 6, 0},
                   // integer cells 0x0205AA04-0x0205AE94 (x r8, y r9)
                   {JA(0x0205aac0), P2_XLO, 1, 0}, {JA(0x0205aad4), P2_XHI, 1, 0}, {JA(0x0205aaec), P2_XLO, 1, 0}, {JA(0x0205ab00), P2_XHI, 1, 0},
                   {JA(0x0205ab24), P2_YLO, 1, -1}, {JA(0x0205ab38), P2_YHI, 1, -1}, {JA(0x0205ab50), P2_YLO, 1, -1}, {JA(0x0205ab64), P2_YHI, 1, -1},
                   // m140: affine cells of objects with per-screen offsets 0x0205C5xx-0x0205C970 (rings; loop r9 = engine 0 / 1, x [sp+0x1C], y [sp+0x18];
                   //  entry clip 0x0205C728 / 0x0205C73C when obj [+0x3C] & 0x800; slot allocator call 0x0205C828)
                   {JA(0x0205c728), P2_XR, 1, 0}, {JA(0x0205c73c), P2_YR, 1, 0, 0, -109}, {JA(0x0205c828), P2_PRE, 0, 0}, {JA(0x0205c82c), P2_SLOTS, 0x1c, 0x18}, {JA(0x0205c94c), P2_END, 0, 0},
                   // m141: allocator 0x020552D8 as Rush Adventure's: extra slots past 128 (single-emulator worker), every slot recorded (screen-fixed UI)
                   {JA(0x020552d8), P2_OVE, 0, 0}, {JA(0x020552ec), P2_OVT, 2, 0}, {JA(0x02055300), P2_OVF, 0, 1}, {JA(0x02055304), P2_OVR, 2, 0}, {JA(0x02055368), P2_ALL, 0, 0},
                   {JA(0x0205ad28), P2_XR, 2, 1}, {JA(0x0205ad38), P2_YR, 1, 0}, {JA(0x0205ad84), P2_PRE, 0, 0}, {JA(0x0205ad88), P2_SLOT, 8, 9}, {JA(0x0205ae6c), P2_END, 0, 0} };
        // m253 (user: 2 of 3 flowers invisible until passed and approached from the other side): the per-screen integer-cell builder
        //  0x0205BCxx-0x0205BF90 (Rush Adventure's 0x02081Axx, hooked there in m141) was never hooked: loop r9 = engine, x r7, y r8, entry clip
        //  0x0205BE04 / 0x0205BE14 when obj [+0x3C] & 0x800, slot allocator call 0x0205BE68, loop end 0x0205BF70. Its sprites were missing from the view.
        if (getenv("SR_COL_PSB")) {   /* opt-in: never reached in the flower scene (the cause was the group manager, below); untested */ const P2Hook ps_[] = { {JA(0x0205be04), P2_XR, 1, 0}, {JA(0x0205be14), P2_YR, 1, 0, 0, -109}, {JA(0x0205be68), P2_PRE, 0, 1}, {JA(0x0205be6c), P2_SLOT, 7, 8}, {JA(0x0205bf70), P2_END, 0, 0} };
            for (const auto& h_ : ps_) gP2Gen.push_back(h_); } }
    for (auto& h : gP2Gen) SetPcCallback(h.pc, p2Gen);
    if (getenv("SR_FREEEXTLOG")) {   // m265 debug: Rush 1 heap frees (0x020CD084) of blocks outside main RAM (the Super area / pool)
        SetPcCallback(JA(0x020cd084), [](u32* R, u32) { if (R[1] >= 0x02400000u) fprintf(stderr, "FREEEXT f%d heap %08x ptr %08x lr %08x\n", gFrameI, R[0], R[1], R[14]); }); }
    if (getenv("SR_MATRECLOG")) {   // m265 debug: Rush 1 G3D material record writes (0x0202473C: r4 record, r6 material index) into buffers outside the Super area
        SetPcCallback(0x0202473c, [](u32* R, u32) { static int n_ = 0; if (R[4] >= JA(0x020AFF00u) && R[4] < 0x02250000u && R[6] >= (u32)atoi(getenv("SR_MATRECLOG")) && n_++ < 300) fprintf(stderr, "MATREC f%d rec %08x idx %u r8 %08x\n", gFrameI, R[4], R[6], R[8]); }); }
    if (getenv("SR_REC_LR")) {   // m264 debug: every record placed from one caller (lr)
        static u32 lrw_ = strtoul(getenv("SR_REC_LR"), nullptr, 16);
        SetPcCallback(JA(0x0206b768), [](u32* R, u32 pc) { (void)pc; if (!gP2N || R[14] != lrw_) return; static int n_ = 0;
            if (n_++ < 4000) fprintf(stderr, "RECLR f%d r0 %d r1 %d r2 %08x r3 %08x rec %08x flags %04x\n", gFrameI, (s32)R[0] >> 8, (s32)R[1] >> 8, R[2], R[3], p2Rd32(R[13]), R[3] ? p2Rd32(R[3] + 92) & 0xFFFF : 0); }); }
    if (getenv("SR_REC_SCR")) {   // m264 debug: callers placing screen-space records (flag 0x80 in [r3+92]) through 0x0206B768
        SetPcCallback(JA(0x0206b768), [](u32* R, u32 pc) { (void)pc; if (!gP2N || !R[3]) return; const u32 f_ = p2Rd32(R[3] + 92) & 0xFFFF; static int n_ = 0;
            if ((f_ & 0x80) && n_++ < 400) fprintf(stderr, "RECSCR f%d lr %08x r0 %d r1 %d obj %08x rec %08x flags %04x\n", gFrameI, R[14], (s32)R[0] >> 8, (s32)R[1] >> 8, R[3], p2Rd32(R[13]), f_); }); }
    if (getenv("SR_REC_CAM")) {   // m264 debug: the camera registers after the view hook (0x0206B898) for every record placed
        SetPcCallback(JA(0x0206b8a8), [](u32* R, u32 pc) { (void)pc; static int n_ = 0; if (n_++ < 4000) fprintf(stderr, "RECCAM f%d rec %08x r4 %d r12 %d r6 %04x lr? obj %08x\n", gFrameI, R[8], (s32)R[4], (s32)R[12], R[6] & 0xFFFF, R[9]); }); }
    if (const char* sd_ = getenv("SR_REC_CALLER")) {   // m264 debug: callers of Rush 1's sprite-record placer 0x0206B768 for one record ([sp] at entry)
        static u32 rec_ = 0; rec_ = (u32)strtoul(sd_, nullptr, 16);
        SetPcCallback(JA(0x0206b768), [](u32* R, u32 pc) { (void)pc; if (gP2N && p2Rd32(R[13]) == rec_) fprintf(stderr, "RECCALL f%d lr %08x r0 %08x r1 %08x r2 %08x r3 %08x sp4 %08x sp8 %08x\n", gFrameI, R[14], R[0], R[1], R[2], R[3], p2Rd32(R[13] + 4), p2Rd32(R[13] + 8)); }); }
    if (const char* pr_ = getenv("SR_P2_PROBE")) { const char* q_ = pr_; while (*q_) { u32 a_ = (u32)strtoul(q_, nullptr, 16); if (a_) { gP2Probe[a_] = 0; SetPcCallback(a_, p2ProbeCb); } const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } }
    fprintf(stderr, "P2: %s profile, %d hooks\n", game, (int)gP2Gen.size()); }
static bool gR1SteamOn = false; static s32 gR1SteamV[3] = {0, 0, 0}; static melonDS::NDS* gR1SteamN = nullptr;   // m264: Zone 5 steam view camera
static void p2Skip(u32* R, u32) { gP2Cnt[6]++; if (gP2MaskX) { R[5] = (u32)gP2SaveX; gP2MaskX = false; } if (gP2MaskY) { R[4] = (u32)gP2SaveY; gP2MaskY = false; } }                           // 0x02032A24: skipped entry

// Builder 2 (0x02032DC0..0x020331DC: integer cells, most world sprites): box tests 0x02032E8C (x, r1 vs 256) / 0x02032EBC (y, r1 vs 192),
// per-entry x = r8 (cmp 0x0203306C), y = r9 (cmp 0x02033084), slot r0 at 0x020330D0, loop end 0x020331C0.
static s32 gB2SX = 0, gB2SY = 0; static bool gB2MX = false, gB2MY = false;
static void b2BoxX(u32* R, u32) { if (gP2On) R[1] = ((s32)R[1] < gP2W) ? 0 : 0x7FFFFFFF; }
static void b2BoxY(u32* R, u32) { if (gP2On) R[1] = ((s32)R[1] < gP2H) ? 0 : 0x7FFFFFFF; }
static void b2ClipX(u32* R, u32) { if (!gP2On) return; gB2SX = (s32)R[8]; R[8] = ((s32)R[8] < gP2W) ? 0 : 0x7FFFFFFF; gB2MX = true; }
static void b2ClipXEnd(u32* R, u32) { if (gB2MX) { R[8] = (u32)gB2SX; gB2MX = false; } }
static void b2ClipY(u32* R, u32) { if (!gP2On) return; gB2SY = (s32)R[9]; R[9] = ((s32)R[9] < gP2H) ? 0 : 0x7FFFFFFF; gB2MY = true; }
static void b2Restore(u32* R, u32) { if (gB2MX) { R[8] = (u32)gB2SX; gB2MX = false; } if (gB2MY) { R[9] = (u32)gB2SY; gB2MY = false; } }   // 0x0203308C skip / 0x020330C4 draw
static void b2Slot(u32* R, u32) { gP2Cnt[4]++; if (!gP2On) return; gP2X = (s32)R[8] << 12; gP2Y = (s32)R[9] << 12; gP2Slot = R[0]; gP2Pend = true; }
// m265 (user F5 state af9df367, Rush 1 Altitude Limit: "total freeze for no reason"; Blaze boss fights freezing after the fade): the
// object heap's free list held a block header overwritten by 0x18 bytes of a G3D material result (a render object's material record buffer,
// sized for 9 materials, got a 10th record), so the next free / merge walked garbage: data abort (interpreter) or a pointer written into ITCM
// 0x1C = the IRQ dispatcher (JIT: IRQ storm, frozen). Universal guard, all three games: every NitroSDK expanded heap ('EXPH', found by a scan
// every 120 frames) has its free and used lists checked each frame; a block header that is broken while both neighbours still link to it
// (seen broken the same way on two checks in a row, so a list update the game is in the middle of is never touched) is rebuilt: signature,
// size (up to the next block in memory), prev / next. A broken link whose target the backward walk from the list tail finds is relinked.
// SR_HEAPGUARD_OFF=1: off. SR_HEAPGUARDLOG=1: heaps found / checks.
struct SrHeapInfo { u32 h, lo, hi; };
static void srHeapGuard(melonDS::NDS& nds, int i, u32 poolLo, u32 poolHi) {
    static const bool off_ = getenv("SR_HEAPGUARD_OFF") != nullptr, lg_ = getenv("SR_HEAPGUARDLOG") != nullptr; if (off_) return;
    static std::vector<SrHeapInfo> heaps_; static int next_ = 0; static int fixes_ = 0;
    static u32 pendKey_ = 0, pendSig_ = 0; static int pendN_ = 0;
    auto rd = [&](u32 a) -> u32 { return *(u32*)(nds.MainRAM + (mo9(a) & ~3u)); };
    auto wr = [&](u32 a, u32 v) { *(u32*)(nds.MainRAM + (mo9(a) & ~3u)) = v; };
    if (i >= next_ || gStateJustLoaded) { next_ = i + 120; std::vector<SrHeapInfo> nh_;
        const u32 top_ = 0x02400000u + melonDS::ExtMainRAM;
        for (u32 a = 0x02000000u; a + 0x40 < top_; a += 4) { if (a >= 0x023FF000u && a < 0x02400000u) continue; if (rd(a) != 0x45585048u) continue;   // 'EXPH'
            const u32 lo = rd(a + 0x18), hi = rd(a + 0x1C); if (!inRam9(lo) || !inRam9(hi - 1) || lo >= hi || lo < a || hi - lo > 0x01000000u) continue;
            bool ok = true; for (u32 o : {0x24u, 0x28u, 0x2Cu, 0x30u}) { const u32 v = rd(a + o); if (v && !((v >= lo && v < hi) || (v >= poolLo && v < poolHi))) ok = false; }
            if (ok) nh_.push_back({a, lo, hi}); }
        if (lg_ && nh_.size() != heaps_.size()) { fprintf(stderr, "HEAPGUARD f%d %zu heap(s):", i, nh_.size()); for (auto& x : nh_) fprintf(stderr, " %08x [%08x..%08x)", x.h, x.lo, x.hi); fprintf(stderr, "\n"); }
        heaps_.swap(nh_); }
    for (auto& H : heaps_) {
        if (rd(H.h) != 0x45585048u) continue;
        auto plaus = [&](u32 v) { return (v & 3u) == 0 && ((v >= H.lo && v + 0x10 <= H.hi) || (v >= poolLo && v + 0x10 <= poolHi)); };
        for (int L = 0; L < 2; L++) {   // 0 free ('FR'), 1 used ('UD')
            const u16 sg = L ? 0x5544 : 0x4652; /* "UD" / "FR" as stored */ const u32 hd = H.h + 0x24 + 8u * L;
            auto good = [&](u32 b, u32 pv) { return plaus(b) && (rd(b) & 0xFFFFu) == sg && rd(b + 8) == pv && rd(b + 4) <= (b >= poolLo && b < poolHi ? poolHi - b : H.hi - b) - 0x10u; };
            u32 pv = 0, n = rd(hd); int k = 0;
            while (n && k < 8192 && good(n, pv)) { pv = n; n = rd(n + 0xC); k++; }
            if (!n || k >= 8192) continue;
            // broken at n (reached from pv; pv == 0: the list head). Backward walk from the tail.
            u32 sc = 0, c = rd(hd + 4); int kb = 0; bool found = false;
            if (c == n && plaus(n)) found = true;   // the broken block is the tail
            while (!found && c && kb < 8192 && plaus(c) && (rd(c) & 0xFFFFu) == sg) { const u32 cp = rd(c + 8); if (cp == n || cp == pv) { sc = c; found = true; break; } c = cp; kb++; }
            if (!found) continue;
            const u32 key = (H.h ^ (u32)L << 31) ^ n, sig = rd(n) ^ rd(n + 4) * 3u ^ rd(n + 8) * 5u ^ rd(n + 0xC) * 7u ^ pv;
            if (key != pendKey_ || sig != pendSig_) { pendKey_ = key; pendSig_ = sig; pendN_ = 1; continue; }
            if (++pendN_ < 2) continue;
            pendKey_ = 0; pendN_ = 0;
            if (sc && rd(sc + 8) == pv) {   // the link itself is garbage: pv -> sc (the blocks in between are lost to the list, not overwritten)
                if (pv) wr(pv + 0xC, sc); else wr(hd, sc);
                if (fixes_++ < 30) fprintf(stderr, "HEAPGUARD f%d heap %08x %s list: link %08x -> %08x (bad) relinked to %08x\n", i, H.h, L ? "used" : "free", pv, n, sc);
                continue; }
            if (!plaus(n) || n >= poolLo && n < poolHi) continue;
            // size: up to the next block header in memory (both lists, plus their alignment padding)
            u32 nx = H.hi;
            for (int M = 0; M < 2; M++) { u32 q = rd(H.h + 0x24 + 8u * M), qp = 0; int kq = 0;
                while (q && kq < 8192 && plaus(q) && q != n) { const u32 pad = (rd(q) >> 24) & 0x7Fu; if (q > n && q - pad < nx) nx = q - pad; qp = q; q = rd(q + 0xC); kq++; }
                (void)qp; }
            if (nx > H.hi || nx < n + 0x10u) continue;
            const u32 sz = nx - n - 0x10u, oh = rd(n), os = rd(n + 4), op = rd(n + 8), on = rd(n + 0xC);
            wr(n, sg); wr(n + 4, sz); wr(n + 8, pv); wr(n + 0xC, sc);
            if (pv) wr(pv + 0xC, n); else wr(hd, n);
            if (sc) wr(sc + 8, n); else wr(hd + 4, n);
            if (fixes_++ < 30) fprintf(stderr, "HEAPGUARD f%d heap %08x %s block %08x header rebuilt (was %08x %08x %08x %08x -> size %08x prev %08x next %08x)\n", i, H.h, L ? "used" : "free", n, oh, os, op, on, sz, pv, sc);
        } } }
static SrSuperBlob* srBlobs(int game) {   // m176: the Super model blobs of this game (loaded once)
    static SrSuperBlob all_[3][4]; static bool ld_[3] = {false, false, false};   // [son, blz, son (Rush easy model), blz (Rush easy model)]
    if (!ld_[game]) { ld_[game] = true; static const char* pre_[3] = {"sra", "sr", "col"}; srLoadBlob(all_[game][0], (std::string(pre_[game]) + "_super_son.bin").c_str()); if (game != 2) srLoadBlob(all_[game][1], (std::string(pre_[game]) + "_super_blz.bin").c_str());
        if (game == 1) { srLoadBlob(all_[game][2], "sr_super_son_easy.bin"); srLoadBlob(all_[game][3], "sr_super_blz_easy.bin"); } }
    return all_[game]; }
// m176 (Rush / Colors): the player render object found from the stage model file: the file is found in RAM by its first 32 bytes (the
// blob's SIG1), then the word holding its model's address inside a render object (the three blend-function pointers after it are code).
// Returns the address of that word (NNSG3dRenderObj.resMdl), 0 if not found; searched again at most every 20 frames.
static const u32 kSraTaskEnd = JA(0x02144800u);   // m284 (user state 20362447: cheats dead after a reload): Rush Adventure's task pool (0x1C per task from 0x0213F7E4) runs past
// 0x02140400 (the old scan end); with many tasks alive the player task sat at 0x02140478 and was never found. Pointers in the pool reach 0x021437D8.
static bool gFlashArmed = false; static bool gSuperQuiet = false;   // m306: the next Super end restores at once (no white end ramp / pulse)   // m282: a transformation is waiting for its Super model swap (the player model is looked for every 2 frames, not 20)
static u32 srFindRO(melonDS::NDS& nds, int i, int game) {
    static u32 ro_ = 0, f_ = 0, fsz_ = 0; static int next_ = 0;
    auto rd = [&](u32 a) -> u32 { return *(u32*)(nds.MainRAM + (mo9(a) & ~3u)); };
    const u32 MA_ = 0x02400000u + melonDS::ExtMainRAM - SR_SUPER_AREA;
    if (ro_) { const u32 v = rd(ro_); if ((v - f_ < fsz_ || v == MA_ || v == MA_ + 0x9000u) && rd(f_) == 0x30444D42u) return ro_; ro_ = 0; }
    { static int last_ = -100; if (gFlashArmed ? i - last_ < 2 : i < next_) return 0; last_ = i; next_ = i + 20; }
    SrSuperBlob* bs = srBlobs(game);
    const u32 top_ = 0x02400000u + (melonDS::ExtMainRAM > SR_SUPER_AREA ? melonDS::ExtMainRAM - SR_SUPER_AREA : 0u);
    auto isCode = [](u32 v) { return v >= 0x02000000u && v < JA(0x02100000u); };
    for (u32 a = 0x02000000u; a + 64 < top_; a += 4) {
        if (a >= 0x023FF000u && a < 0x02400000u) continue;
        if (rd(a) != 0x30444D42u) continue;
        for (int k = 0; k < 4; k++) {
            if (!bs[k].ok || !srSigOK(nds.MainRAM + mo9(a), bs[k].sig)) continue;
            if (game == 1 && !getenv("SR_R1_SUPER_ANYMODEL") && (u32)(k & 1) != (u32)(nds.MainRAM[0x022C4560 - 0x02000000] & 1)) continue;   // m304 (user: Dead Line boss, Sonic vs Blaze: the rival turned Super): only the current character's model (0 Sonic, 1 Blaze)
            const u32 mdl = a + bs[k].stageModelOfs;
            for (u32 h = 0x02000000u; h + 0x20 < top_; h += 4) {
                if (h >= 0x023FF000u && h < 0x02400000u) continue;
                if (rd(h) == mdl && isCode(rd(h + 8)) && isCode(rd(h + 0x10)) && isCode(rd(h + 0x18))) { ro_ = h; f_ = a; fsz_ = rd(a + 8); fprintf(stderr, "SUPERMODEL g%d f%d render object %08x (file %08x, blob %d)\n", game, i, h, a, k); return ro_; } } } }
    { static int miss_ = 0, said_ = 0; if (++miss_ % 15 == 0 && said_ < 4) { said_++;   // m177: Super on, no known player model found (every 300 frames, 4 times): the model files in RAM
        fprintf(stderr, "SUPERMODEL g%d f%d no player model found; model files:", game, i);
        for (u32 a = 0x02000000u; a + 64 < top_; a += 4) { if (a >= 0x023FF000u && a < 0x02400000u) continue; if (rd(a) != 0x30444D42u) continue; fprintf(stderr, " %08x:", a); for (int q = 0; q < 32; q++) fprintf(stderr, "%02x", nds.MainRAM[mo9(a + q)]); }
        fprintf(stderr, "\n"); } }
    return 0; }
// m174 / m176: the Super model swap, for all three games (see the m174 notes inside). RO = address of the player render object's resMdl
// (NNSG3dRenderObj + 4), 0 when there is none; game 0 = Rush Adventure, 1 = Rush, 2 = Colors.
static bool gR1PostLoad = true;   // m235: worker start / state load: check once for Super values left in the player (state saved while Super)
static int gSuperStrip = 0; static bool gSuperOn = false; static std::string gSuperSaveFn; static int gSuperStripAt = 0;   // m223 (user state saved while Super: the next session showed Sonic gold / white after a death - the state held the
// Super textures and palettes and no record of the stock ones): a save while the Super model is in is written after the stock model, textures and
// palettes are put back (gSuperStrip 1 -> 2 in srSuperTick, the save at the end of that frame); the next frame swaps the Super model in again.
static void srSuperTick2(melonDS::NDS& nds, int i, int game, bool superNow, u32 RO);
static void srSuperTick(melonDS::NDS& nds, int i, int game, bool superNow, u32 RO) {   // m288: timing wrapper (SR_STTIME=ms: log ticks slower than that)
    static const double lim_ = getenv("SR_STTIME") ? atof(getenv("SR_STTIME")) : -1; if (lim_ < 0) { srSuperTick2(nds, i, game, superNow, RO); return; }
    const auto t0_ = std::chrono::steady_clock::now(); srSuperTick2(nds, i, game, superNow, RO); const double ms_ = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0_).count();
    if (ms_ > lim_) fprintf(stderr, "STTIME f%d %.2f ms super %d\n", i, ms_, (int)superNow); }
static void srSuperTick2(melonDS::NDS& nds, int i, int game, bool superNow, u32 RO) {
    auto rdS = [&](u32 a) -> s32 { return *(s32*)(nds.MainRAM + (mo9(a) & ~3u)); };
    static const bool off_ = getenv("SR_SRA_NOSUPERMODEL") != nullptr || getenv("SR_NOSUPERMODEL") != nullptr; SrSuperBlob* bs_ = srBlobs(game);
    static u32 roA_ = 0, roOrig_ = 0; static int which_ = -1; static int edgeE_ = -1; static u16 edgeSave_ = 0; static std::vector<u32> extraRO_; static int extraNext_ = 0; static bool flCopied_ = false; static bool fl2_ = false; static u32 flObj_ = 0, flOrig_ = 0; static int flW_ = 0; static u32 tailRo_ = 0, stageF_ = 0; static u32 tailE0_ = 0; static bool tailUp_ = false; static std::vector<std::pair<u32, const std::vector<u8>*>> palKeep_; static std::vector<std::pair<u32, std::vector<u8>>> ramSave_; static std::vector<const std::vector<u8>*> ramPut_; static std::vector<std::vector<u8>> saveT_, saveP_; static std::vector<std::pair<u32, u32>> savePos_;
    { static const bool swOff_ = getenv("SR_SUPER_NOPALSWEEP") != nullptr;   // m223 (user state b9e1674b, Rush 1: Sonic still gold-white after a pit death): the game keeps the
      static int last_ = -1000;                                                    //  player's palettes in RAM copies and re-uploads them every frame; a death can copy the
      static int swUntil_ = 600; static u32 swLd_ = 0; if (swLd_ != gStateLoads) { swLd_ = gStateLoads; swUntil_ = i + 600; } if (superNow || roA_ || gStateJustLoaded || gSuperStrip) swUntil_ = i + 600;   // m288: the sweeps cost 15-35 ms (4+ MB scans per blob) -
      //  only for 600 frames after Super / a pulse / a state load / a save (when stale Super or white copies can exist), not all the time (a hitch every 30 frames)
      if (game == 1) gOwnSuper = nds.MainRAM[0x022C457C - 0x02000000] == 8 && nds.MainRAM[0x022C457D - 0x02000000] == 2;
      else if (game == 0) gOwnSuper = (*(u16*)(nds.MainRAM + (JA(0x021395D0) - 0x02000000)) & 0xFF) == 17;
      if (gOwnSuper && game == 2 && i < swUntil_ && (i & 3) == 0) { SrSuperBlob& B = bs_[0];   // m316: a state saved after the m307-m316 sweep holds the stock colours in Super Sonic's slot (0xC0; the stage Sonic's own is 0): the game's come back
          if (B.ok && B.copies.size() && B.plof.size() == B.copies.size() && B.plb.size() == B.copies.size()) for (size_t k = 0; k < B.copies.size(); k++) { const auto& sp_ = B.copies[k].pal; const u32 n_ = (u32)std::min(sp_.size(), B.plb[k].size()), a_ = 0xC0u + B.plof[k] - B.plof[0];
              if (n_ < 8 || a_ + n_ > 0x130u || !memcmp(sp_.data(), B.plb[k].data(), n_)) continue; bool ok_ = true; for (u32 q = 0; q < n_ && ok_; q++) { int bk_; u8* p_ = srPalPtr(nds.GPU, a_ + q, bk_); ok_ = p_ && *p_ == B.plb[k][q]; }
              if (ok_) { srVramCopy(nds.GPU, true, a_, sp_.data(), nullptr, n_); fprintf(stderr, "SUPERMODEL f%d final battle: Super palette %zu back at %05x\n", i, k, a_); } } }
      if (!swOff_ && !gOwnSuper && !superNow && !roA_ && i - last_ >= 1 && (i < swUntil_ || getenv("SR_SWEEP_ALWAYS"))) {   /* m281: not while the Super model is still in (the end ramp) */                               //  Super-coloured copy into the next life's block (new address), and a save state taken
        last_ = i; int fixed_ = 0; static u32 swCur_ = 0x02000000u; const u32 swTop_ = 0x02400000u + melonDS::ExtMainRAM - SR_SUPER_AREA;   // m288: a 256 KB slice per frame (a full pass ~20 frames)
        const u32 swLo_ = swCur_, swHi_ = std::min(swTop_, swCur_ + 0x40000u + 0x400u); swCur_ = (swCur_ + 0x40000u >= swTop_) ? 0x02000000u : swCur_ + 0x40000u;                                                 //  while Super carries the Super colours with it. While not Super, every 30 frames: a set
        for (int w_ = 0; w_ < 4; w_++) { SrSuperBlob& B = bs_[w_];                 //  of copies that holds the Super palettes (all of them, at their file-relative places,
          if (!B.ok || B.copies.empty() || B.plof.size() != B.copies.size() || B.plb.size() != B.copies.size()) continue;   //  inside used heap blocks) gets the file palettes
          const u32 p0_ = B.plof[0]; const auto& s0_ = B.copies[0].pal; const u32 n0_ = (u32)std::min<size_t>(s0_.size(), 32);   //  back. SR_SUPER_NOPALSWEEP=1: off
          if (n0_ < 8) continue; u32 k0_; memcpy(&k0_, s0_.data(), 4);
          const u32 top_ = 0x02400000u + melonDS::ExtMainRAM - SR_SUPER_AREA;   // (not the reserved Super area: its own model / material records)
          for (u32 a_ = swLo_; a_ + 0x400 < top_ && a_ < swHi_; a_ += 4) {
            if (a_ >= 0x023FF000u && a_ < 0x02400000u) continue;
            if (*(u32*)(nds.MainRAM + mo9(a_)) != k0_ || memcmp(nds.MainRAM + mo9(a_), s0_.data(), n0_)) continue;
            bool all_ = true; for (size_t k = 0; k < B.copies.size() && all_; k++) { const u32 at_ = a_ + B.plof[k] - p0_; const u32 n_ = (u32)std::min<size_t>(B.copies[k].pal.size(), 32);
              if (at_ < 0x02000000u || at_ + B.copies[k].pal.size() > top_ || (n_ && memcmp(nds.MainRAM + mo9(at_), B.copies[k].pal.data(), n_)) || !srHeapUsed(nds, at_, (u32)B.copies[k].pal.size())) all_ = false; }
            if (!all_) continue;
            for (size_t k = 0; k < B.copies.size(); k++) { const u32 at_ = a_ + B.plof[k] - p0_; memcpy(nds.MainRAM + mo9(at_), B.plb[k].data(), std::min(B.plb[k].size(), B.copies[k].pal.size())); }
            if (getenv("SR_SUPERLOG")) fprintf(stderr, "SWEEP f%d blob %d at %08x n %zu sizes %zu/%zu\n", i, w_, a_, B.copies.size(), B.copies[0].pal.size(), B.plb[0].size());
            fixed_++; } }
        if (!getenv("SR_SUPER_NOVRAMSWEEP") && (i & 3) == 0) {   // m307 (user state 85299dc1, Rush 1 Dead Line rival duel: Blaze pale / wrong colours after Super ended): the
          // Super palettes stayed in texture-palette VRAM (the player's slots) - this fight does not upload the player's palettes again each frame
          // as stages do, so nothing replaced them. Any Super palette (each blob copy, >= 16 bytes) still found in texture-palette VRAM gets its
          // stock (file) palette, while not Super. SR_SUPER_NOVRAMSWEEP=1: off.
          const u8* fl_ = nds.GPU.VRAMFlat_TexPal; int vf_ = 0;
          for (int w_ = 0; w_ < 4; w_++) { SrSuperBlob& B = bs_[w_]; if (!B.ok || B.plb.size() != B.copies.size()) continue;
            for (size_t k = 0; k < B.copies.size(); k++) { const auto& sp_ = B.copies[k].pal; const u32 n_ = (u32)std::min(sp_.size(), B.plb[k].size()); if (n_ < 16) continue;
              bool flat_ = true; for (u32 q = 2; q < n_ && flat_; q++) if (sp_[q] != sp_[q & 1]) flat_ = false; if (flat_ || !memcmp(sp_.data(), B.plb[k].data(), n_)) continue;   // (one colour: too common; Super = stock: nothing to do)
              for (u32 a_ = 0; a_ + n_ <= 0x18000u; a_ += 8) { if (memcmp(fl_ + a_, sp_.data(), n_)) continue;
                bool ok_ = true; for (u32 q = 0; q < n_ && ok_; q++) { int bk_; u8* p_ = srPalPtr(nds.GPU, a_ + q, bk_); ok_ = p_ && *p_ == sp_[q]; }
                if (!ok_) continue; srVramCopy(nds.GPU, true, a_, B.plb[k].data(), nullptr, n_); vf_++; if (getenv("SR_VSWLOG")) fprintf(stderr, "VSW f%d blob %d copy %zu at %05x n %u\n", i, w_, k, a_, n_); } } }
          if (vf_ && getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL f%d VRAM sweep: %d Super palette(s) back to the file palettes\n", i, vf_); }
        // m285 (user state 3e0bf1d4: Sonic white for good): a set of the player's palette copies left WHITENED (stock colours mixed toward white
        // by the transformation pulse and kept - saved into a state). Found like the Super sets, by every palette being the file palette
        // mixed with white by one common amount (5..97 %; fully white is the game's own invincibility flash); the file palettes go back.
        for (int w_ = 0; w_ < 4; w_++) { SrSuperBlob& B = bs_[w_];
          if (!B.ok || B.copies.empty() || B.plof.size() != B.copies.size() || B.plb.size() != B.copies.size() || B.plb[0].size() < 8) continue;
          const u32 p0_ = B.plof[0]; const u32 top_ = 0x02400000u + melonDS::ExtMainRAM - SR_SUPER_AREA;
          auto whiter_ = [&](const u8* r_, const std::vector<u8>& st_, float& tl_, float& th_) {   // r_ = st_ mixed with white by t in [tl_, th_]?
            for (size_t k = 0; k + 1 < st_.size(); k += 2) { const u16 v_ = (u16)(st_[k] | (st_[k + 1] << 8)), w2_ = (u16)(r_[k] | (r_[k + 1] << 8)); if ((v_ ^ w2_) & 0x8000) return false;
              for (int c_ = 0; c_ < 15; c_ += 5) { const int a_ = (v_ >> c_) & 31, b_ = (w2_ >> c_) & 31; if (b_ < a_) return false; const int rm_ = 31 - a_; if (rm_ < 4) continue;
                const float lo_ = (b_ - a_ - 0.6f) / rm_, hi_ = (b_ - a_ + 0.6f) / rm_; tl_ = std::max(tl_, lo_); th_ = std::min(th_, hi_); if (tl_ > th_) return false; } }
            return true; };
          for (u32 a_ = swLo_; a_ + 0x400 < top_ && a_ < swHi_; a_ += 4) {
            if (a_ >= 0x023FF000u && a_ < 0x02400000u) continue;
            const u8* r0_ = nds.MainRAM + mo9(a_); if (!memcmp(r0_, B.plb[0].data(), B.plb[0].size())) continue;   // (stock: fine)
            float tl_ = 0.05f, th_ = 1.0f; if (!whiter_(r0_, B.plb[0], tl_, th_)) continue;
            bool all_ = true; for (size_t k = 1; k < B.copies.size() && all_; k++) { const u32 at_ = a_ + B.plof[k] - p0_; const u32 n_ = (u32)B.plb[k].size();
              if (at_ < 0x02000000u || at_ + n_ > top_ || !n_ || !whiter_(nds.MainRAM + mo9(at_), B.plb[k], tl_, th_)) all_ = false; }
            if (!all_ || tl_ >= 0.97f) continue;   // (fully white = the game's own invincibility flash output: not ours)
            bool heap_ = true; for (size_t k = 0; k < B.copies.size() && heap_; k++) heap_ = srHeapUsed(nds, a_ + B.plof[k] - p0_, (u32)B.plb[k].size()); if (!heap_) continue;
            for (size_t k = 0; k < B.copies.size(); k++) memcpy(nds.MainRAM + mo9(a_ + B.plof[k] - p0_), B.plb[k].data(), B.plb[k].size()); if (getenv("SR_PEEK")) fprintf(stderr, "PEEK after memcpy %08x\n", *(u32*)(nds.MainRAM + mo9(a_)));
            fprintf(stderr, "SWEEP f%d whitened palette set at %08x (blob %d, %.0f-%.0f %% white): file palettes back (n %zu, plb0 %zu: %02x%02x%02x%02x, offs %x %x)\n", i, a_, w_, tl_ * 100, th_ * 100, B.copies.size(), B.plb[0].size(), B.plb[0][0], B.plb[0][1], B.plb[0][2], B.plb[0][3], B.plof[0], B.copies.size() > 1 ? B.plof[1] : 0); } }
        if (fixed_ && getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL f%d palette sweep: %d Super palette set(s) back to the file palettes\n", i, fixed_); } }
        const u32 MA_ = 0x02400000u + melonDS::ExtMainRAM - SR_SUPER_AREA;   // reserved 192 KB at the top of the extended RAM: model +0, float model +0x9000, float loop +0x12000, tail joint record +0x2F000
    const u32 FA_ = MA_ + 0x12000u, M2_ = MA_ + 0x9000u;
    // m207 (user: Rush Adventure crashed when Blaze died after Burning Blaze; never with Sonic): the Super model has more materials than
    // the stage model (Blaze 12 vs 11; Sonic 5 vs more), and the render object's material record buffer (recMatAnm, RO + 0x38 = model
    // field + 0x34) is sized by the stage model: the 12th material's result (diffuse 0x7FFF ...) was written over the next heap block's
    // header -> double free / broken heap at her death. Render objects holding the Super model get a record buffer of our own in the
    // reserved area (MA_ + 0x28000 + 0x800 k), the original put back with the stage model. SR_SUPER_RECOLD=1: old.
    static std::vector<std::pair<u32, u32>> recOrig_;   // (model field address, original recMatAnm)
    auto recFix_ = [&](u32 h) { if (getenv("SR_SUPER_RECOLD")) return; const u32 v = (u32)rdS(h); if (v != MA_ && v != M2_) return;
        const u32 rm_ = (u32)rdS(h + 0x34); if (!inRam9(rm_) || roOrig_ == 0) return;
        if (getenv("SR_SUPER_REC264") && nds.MainRAM[mo9(v + 0x18)] <= nds.MainRAM[mo9(roOrig_ + 0x18)]) return;   /* (numMat: model info +0x18) */   // m265: always moved - the buffer of an extra / re-initialised render object can be smaller than the main stage model's (SR_SUPER_REC264=1: m264 rule)
        size_t k_ = 0; for (; k_ < recOrig_.size(); k_++) if (recOrig_[k_].first == h) break;
        const u32 nb_ = MA_ + 0x28000u + 0x800u * (u32)std::min<size_t>(k_, 7);
        if (rm_ == nb_) return;
        if (k_ == recOrig_.size()) recOrig_.push_back({h, rm_}); else recOrig_[k_].second = rm_;
        memcpy(nds.MainRAM + mo9(nb_), nds.MainRAM + mo9(rm_), 0x800); *(u32*)(nds.MainRAM + mo9(h + 0x34)) = nb_;
        if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL f%d material record of %08x moved %08x -> %08x\n", i, h, rm_, nb_); };
    // m211 (user: a pink colour mask over Burning Blaze's Super model; correct while paused): the game's material animation (her glow:
    // per-material diffuse / emission, render object anmMat = model field + 4) drives the stage model's material indices; on the Super model
    // (other materials) it tinted the whole body pink. While the Super model is drawn that list is detached (kept, put back with the stock
    // model while the stage is loaded). SR_SUPER_KEEPMATANM=1: old.
    static std::vector<std::pair<u32, u32>> manm_;
    auto manmOff_ = [&](u32 h) { if (getenv("SR_SUPER_KEEPMATANM")) return; const u32 v = (u32)rdS(h); if (v != MA_ && v != M2_) return; const u32 a_ = (u32)rdS(h + 4); if (!a_) return;
        size_t k_ = 0; for (; k_ < manm_.size(); k_++) if (manm_[k_].first == h) break; if (k_ == manm_.size()) manm_.push_back({h, a_}); else manm_[k_].second = a_;
        *(u32*)(nds.MainRAM + mo9(h + 4)) = 0; };
    auto manmPut_ = [&](bool live) { for (auto& r_ : manm_) if (live && (u32)rdS(r_.first + 4) == 0 && inRam9(r_.second)) *(u32*)(nds.MainRAM + mo9(r_.first + 4)) = r_.second; manm_.clear(); };
    auto recPut_ = [&](bool live) { manmPut_(live); for (auto& r_ : recOrig_) { const u32 cur_ = (u32)rdS(r_.first + 0x34); if (live && cur_ >= MA_ + 0x28000u && cur_ < MA_ + 0x2C000u) *(u32*)(nds.MainRAM + mo9(r_.first + 0x34)) = r_.second; } recOrig_.clear(); };
    // m280 (user): transformation flash, all three games. The Super / Burning colours start as a pulse: the player's palettes go to white
    // white on the swap frame (the stock colours the frame before), hold 3 frames, then fade to the Super colours over 14 (17 frames). Written into the palette slots (palKeep_) and the game's
    // RAM copies (ramSave_ / ramPut_) - each only while it still holds the Super palette, the stage palette or our last flash colours.
    // Starts when the game's Super flag turns on after >= 10 frames off (not after a state load, a pause or a save-state strip).
    static int flashK_ = -1, flashArm_ = -1, sfOff_ = 0; static bool flPrev_ = false; static u32 flLoads_ = 0; static std::vector<std::vector<u8>> flLastV_, flLastR_;
    auto flBlend_ = [](const std::vector<u8>& src, float t) { std::vector<u8> o_(src); for (size_t k = 0; k + 1 < o_.size(); k += 2) { const u16 v_ = (u16)(src[k] | (src[k + 1] << 8)); u16 w_ = v_ & 0x8000;
        for (int c_ = 0; c_ < 15; c_ += 5) { const int ch_ = (v_ >> c_) & 31; w_ |= (u16)((int)(ch_ + (31 - ch_) * t + 0.5f) << c_); } o_[k] = (u8)w_; o_[k + 1] = (u8)(w_ >> 8); } return o_; };
    auto flWrite_ = [&](float t) {   // t = 0: the Super colours; 1: white
        flLastV_.resize(palKeep_.size()); flLastR_.resize(ramPut_.size());
        for (size_t pi_ = 0; pi_ < palKeep_.size(); pi_++) { auto& pk = palKeep_[pi_]; const std::vector<u8>& sp_ = *pk.second; const u32 n_ = (u32)sp_.size(); if (n_ < 2) continue;
            const std::vector<u8>* st_ = (which_ >= 0 && pi_ < bs_[which_].plb.size()) ? &bs_[which_].plb[pi_] : nullptr;
            auto is_ = [&](const std::vector<u8>* v) { if (!v || v->size() < n_) return false; for (u32 k = 0; k < n_; k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pk.first + k, bk_); if (!q_ || *q_ != (*v)[k]) return false; } return true; };
            if (!is_(&sp_) && !is_(st_) && !is_(flLastV_[pi_].empty() ? nullptr : &flLastV_[pi_])) { if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d slot %05x skipped (other colours)\n", i, pk.first); continue; }
            std::vector<u8> b_ = flBlend_(sp_, t); srVramCopy(nds.GPU, true, pk.first, b_.data(), nullptr, n_); flLastV_[pi_] = t > 0 ? b_ : std::vector<u8>(); }
        for (size_t k = 0; k < ramPut_.size() && k < ramSave_.size(); k++) { if (!ramPut_[k]) continue; const std::vector<u8>& sp_ = *ramPut_[k]; const u32 a_ = ramSave_[k].first; const u32 n_ = (u32)sp_.size();
            if (n_ < 2 || !srHeapUsed(nds, a_, n_)) continue; u8* r_ = nds.MainRAM + mo9(a_);
            if (memcmp(r_, sp_.data(), n_) && (flLastR_[k].size() != n_ || memcmp(r_, flLastR_[k].data(), n_))) { if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d copy %08x skipped\n", i, a_); continue; }
            std::vector<u8> b_ = flBlend_(sp_, t); memcpy(r_, b_.data(), n_); flLastR_[k] = t > 0 ? b_ : std::vector<u8>(); } };
    // m280 (user): the pulse back when the form ends: at a real end (the game's flag off, the render object still ours) the restored stock
    // palettes (slots + RAM copies) start white and fade back to their colours over 14 frames.
    static int efK_ = -1; static std::vector<std::pair<u32, std::vector<u8>>> efV_, efR_; static std::vector<std::vector<u8>> efLV_, efLR_;
    auto efWrite_ = [&](float t) {
        efLV_.resize(efV_.size()); efLR_.resize(efR_.size());
        for (size_t k = 0; k < efV_.size(); k++) { const u32 at_ = efV_[k].first; const std::vector<u8>& o_ = efV_[k].second; const u32 n_ = (u32)o_.size();
            auto is_ = [&](const std::vector<u8>& v) { if (v.size() != n_) return false; for (u32 j = 0; j < n_; j++) { int bk_; u8* q_ = srPalPtr(nds.GPU, at_ + j, bk_); if (!q_ || *q_ != v[j]) return false; } return true; };
            if (!is_(o_) && !is_(efLV_[k])) continue; std::vector<u8> b_ = flBlend_(o_, t); srVramCopy(nds.GPU, true, at_, b_.data(), nullptr, n_); efLV_[k] = b_; }
        for (size_t k = 0; k < efR_.size(); k++) { const u32 a_ = efR_[k].first; const std::vector<u8>& o_ = efR_[k].second; const u32 n_ = (u32)o_.size();
            if (!srHeapUsed(nds, a_, n_)) continue; u8* r_ = nds.MainRAM + mo9(a_);
            if (memcmp(r_, o_.data(), n_) && (efLR_[k].size() != n_ || memcmp(r_, efLR_[k].data(), n_))) continue;
            std::vector<u8> b_ = flBlend_(o_, t); memcpy(r_, b_.data(), n_); efLR_[k] = b_; } };
    auto efStop_ = [&]() { if (efK_ >= 0) efWrite_(0.0f); efK_ = -1; efV_.clear(); efR_.clear(); efLV_.clear(); efLR_.clear(); };
    // m281 (user: the change to white must be gradual): the stock colours go up to white over 4 frames BEFORE the Super model swaps in
    // (the swap waits for it), and at the end the Super colours go up to white over 4 frames before the stock model comes back.
    static int preK_ = 0, endK_ = 0; static std::vector<std::pair<u32, std::vector<u8>>> preV_, preR_; static std::vector<std::vector<u8>> preL_, preRL_;
    auto preBack_ = [&]() { for (size_t k = 0; k < preV_.size(); k++) { const u32 n_ = (u32)preV_[k].second.size(); bool ok_ = k < preL_.size() && preL_[k].size() == n_;
            for (u32 j = 0; ok_ && j < n_; j++) { int bk_; u8* q_ = srPalPtr(nds.GPU, preV_[k].first + j, bk_); ok_ = q_ && *q_ == preL_[k][j]; }
            if (ok_) srVramCopy(nds.GPU, true, preV_[k].first, preV_[k].second.data(), nullptr, n_); }
        for (size_t k = 0; k < preR_.size(); k++) { const u32 n_ = (u32)preR_[k].second.size(); if (k < preRL_.size() && preRL_[k].size() == n_ && srHeapUsed(nds, preR_[k].first, n_) && !memcmp(nds.MainRAM + mo9(preR_[k].first), preRL_[k].data(), n_)) memcpy(nds.MainRAM + mo9(preR_[k].first), preR_[k].second.data(), n_); }
        preV_.clear(); preL_.clear(); preR_.clear(); preRL_.clear(); preK_ = 0; };
    auto flStop_ = [&]() { if (flashK_ >= 0 && roA_) flWrite_(0.0f); flashK_ = -1; flLastV_.clear(); flLastR_.clear(); };
    auto restore_ = [&]() {
        flStop_();   // m280: the Super colours back first (the restore matches copies by them)
        auto ours_ = [&](u32 v) { return v == MA_ || v == M2_; };
        const bool live_ = roA_ && roA_ == gSuperRO && ours_((u32)rdS(roA_)) && !getenv("SR_SUPER_RESTOREALL");   // (gSuperRO: this frame's render object; another / none = the stage was left: its memory is freed or reused)   // m206 (user: Rush Adventure froze on a black screen after leaving a stage as Super): when the stage
        const bool endOk_ = roA_ && inRam9(roA_) && ours_((u32)rdS(roA_));   // m280: the render object still draws the Super model (not freed: a real end, not a death)
        // was already torn down (the render object freed / reused), the RAM restores wrote into freed heap blocks (palette copies over the
        // heap's free-list links: the next allocation looped for ever at 0x020CD288). Only restore RAM while the render object is still ours.
        recPut_(live_);
        if (live_ && ours_((u32)rdS(roA_))) *(u32*)(nds.MainRAM + mo9(roA_)) = roOrig_;
    for (u32 x_ : extraRO_) if (live_ && ours_((u32)rdS(x_))) *(u32*)(nds.MainRAM + mo9(x_)) = roOrig_; extraRO_.clear(); extraNext_ = 0;
        for (size_t k = savePos_.size(); k-- > 0; ) { const bool pal_ = savePos_[k].second & 0x80000000u; srVramCopy(nds.GPU, pal_, savePos_[k].first, (k < saveT_.size() ? saveT_[k] : saveP_[k]).data(), nullptr, (u32)(k < saveT_.size() ? saveT_[k] : saveP_[k]).size()); }
        if (live_ || getenv("SR_SUPER_RESTOREALL")) for (size_t k = ramSave_.size(); k-- > 0; ) memcpy(nds.MainRAM + mo9(ramSave_[k].first), ramSave_[k].second.data(), ramSave_[k].second.size());
        else if (!getenv("SR_SUPER_NODEADPAL")) for (size_t k = ramSave_.size(); k-- > 0; ) {   // m217 (user state: Rush 1, Super Sonic / Burning Blaze died: the next life's Sonic white
            const u32 a_ = ramSave_[k].first; const size_t n_ = ramSave_[k].second.size();       //  with red eyes): a death frees / replaces the player's render object, so the palette
            if (k < ramPut_.size() && ramPut_[k] && ramPut_[k]->size() == n_ && srHeapUsed(nds, a_, (u32)n_) && !memcmp(nds.MainRAM + mo9(a_), ramPut_[k]->data(), n_))   //  copies kept the Super colours. Each copy that is still in a used
                memcpy(nds.MainRAM + mo9(a_), ramSave_[k].second.data(), n_); }                    //  heap block and still holds exactly the Super palette written is restored (else untouched)
        if (gSuperQuiet) { efStop_(); gSuperQuiet = false; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d quiet end (no pulse)\n", i); }
        else if (endOk_ && !gSuperFlag && gSuperStrip != 1) { efStop_();   // m280: the end pulse (a real end, not a pause / strip / death)
            for (size_t k = 0; k < savePos_.size() && k < saveT_.size(); k++) if (savePos_[k].second & 0x80000000u) efV_.push_back({savePos_[k].first, saveT_[k]});
            for (auto& r_ : ramSave_) efR_.push_back(r_); if (!efV_.empty() || !efR_.empty()) { efWrite_(1.0f); efK_ = 1; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d end pulse (%zu slots, %zu copies)\n", i, efV_.size(), efR_.size()); } }
        ramSave_.clear(); ramPut_.clear();   // (reverse order: overlapping saves)
        saveT_.clear(); saveP_.clear(); savePos_.clear(); palKeep_.clear(); if (getenv("SR_SUPERLOG") && roA_) fprintf(stderr, "SUPERMODEL f%d restored\n", i); if (tailUp_ && which_ >= 0 && (live_ || getenv("SR_SUPER_RESTOREALL"))) { const u32 nd_ = stageF_ + bs_[which_].tailModelOfs + 64; *(u32*)(nds.MainRAM + mo9(nd_ + (u32)(nds.MainRAM[mo9(nd_ + 6)] | (nds.MainRAM[mo9(nd_ + 7)] << 8)) + 4)) = tailE0_; if (tailRo_ > 1) { const u32 an_ = (u32)rdS(tailRo_ + 0x10); if (inRam9(an_) && *(u16*)(nds.MainRAM + mo9(an_ + 0x1A)) == 0) *(u16*)(nds.MainRAM + mo9(an_ + 0x1A)) = 0x0100; } } tailUp_ = false; tailRo_ = 0; if (live_ && flObj_ && inRam9(flObj_) && (u32)rdS(flObj_ + 8) == FA_) *(u32*)(nds.MainRAM + mo9(flObj_ + 8)) = flOrig_; flObj_ = 0; flW_ = 0; flCopied_ = false; fl2_ = false; if (edgeE_ >= 0) nds.GPU.GPU3D.EdgeTable[edgeE_] = edgeSave_; edgeE_ = -1; roA_ = 0; gSuperOn = false; which_ = -1; gSraModelSwap = false; };
    gSuperRO = RO;
    const bool want_ = superNow && RO && !off_ && melonDS::ExtMainRAM >= SR_SUPER_AREA;
    if (gSuperStrip == 1) { efStop_(); if (preK_ || !preR_.empty()) preBack_(); }   // m280: a save state gets the plain colours (m285: also a pending pre-swap ramp)
    if (efK_ >= 0 && gSuperStrip != 1) { const int k_ = efK_++; if (k_ >= 16 || gSuperFlag) efStop_(); else efWrite_(k_ < 2 ? 1.0f : 1.0f - (k_ - 1) / 15.0f); }
    if (gSuperStrip == 1) { if (roA_) restore_(); gSuperStrip = 2; gSuperOn = false; return; }
    { static u32 ldSeen_ = 0; if (ldSeen_ != gStateLoads) { ldSeen_ = gStateLoads;   // m286 (user state cf7c72df: Super Sonic blue / wrong colours after loading a state while Super): the
        // loaded state holds the stock model, textures and palettes (saved stripped), but our record of the swap (roA_ ...) was from before the load,
        // so the Super model was kept pointed at with nothing re-sent. Forget the swap (no writes: the memory is the state's); the next frame swaps anew.
        if (getenv("SR_SUPERLOG") && roA_) fprintf(stderr, "SUPERMODEL f%d state loaded: swap record dropped\n", i);
        roA_ = 0; roOrig_ = 0; which_ = -1; edgeE_ = -1; extraRO_.clear(); extraNext_ = 0; flCopied_ = false; fl2_ = false; flObj_ = 0; flOrig_ = 0; flW_ = 0; tailRo_ = 0; tailUp_ = false;
        palKeep_.clear(); ramSave_.clear(); ramPut_.clear(); saveT_.clear(); saveP_.clear(); savePos_.clear(); recOrig_.clear(); manm_.clear();
        flashK_ = -1; flashArm_ = -1; preV_.clear(); preL_.clear(); preR_.clear(); preRL_.clear(); preK_ = 0; efK_ = -1; efV_.clear(); efR_.clear(); efLV_.clear(); efLR_.clear(); endK_ = 0; flLastV_.clear(); flLastR_.clear();
        gSuperOn = false; gSraModelSwap = false; } }
    { if (flLoads_ != gStateLoads) { flLoads_ = gStateLoads; sfOff_ = 0; flPrev_ = gSuperFlag; }   // m280: flash trigger (a state loaded in Super stays quiet)
      if (gSuperFlag && !flPrev_ && sfOff_ >= 10) { flashArm_ = 120; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d armed\n", i); }
      sfOff_ = gSuperFlag ? 0 : sfOff_ + 1; flPrev_ = gSuperFlag; if (!gSuperFlag) flashArm_ = -1; }   // m223: a save state is being written: the stock model / colours first (see gSuperStrip)
    bool endHold_ = false;   // m281: this frame is an end-ramp frame (the Super model is kept drawn)
    if (roA_ && (!want_ || roA_ != RO)) {   // (also when the player object moved: stage change)
        const bool own_ = inRam9(roA_) && ((u32)rdS(roA_) == MA_ || (u32)rdS(roA_) == M2_);
        if (!gSuperFlag && gSuperStrip != 1 && own_ && endK_ < 4 && !gSuperQuiet) { if (flashK_ >= 0) { flashK_ = -1; } endK_++; endHold_ = true; if (getenv("SR_SUPERLOG")) for (size_t pi_ = 0; pi_ < palKeep_.size(); pi_++) { auto& pk = palKeep_[pi_]; int ms_ = 0, ml_ = 0, n_ = (int)pk.second->size(); for (int k = 0; k < n_; k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pk.first + k, bk_); if (!q_) continue; ms_ += *q_ == (*pk.second)[k]; ml_ += pi_ < flLastV_.size() && (int)flLastV_[pi_].size() == n_ && *q_ == flLastV_[pi_][k]; } fprintf(stderr, "SUPERFLASH f%d slot %05x n %d super %d last %d\n", i, pk.first, n_, ms_, ml_); } flWrite_(endK_ / 5.0f);   // m281: the end ramp (Super colours -> white), then the restore
            if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d end ramp %d\n", i, endK_); }
        else { if (endK_) flWrite_(0.0f); endK_ = 0; restore_(); } }
    else if (endK_) { flWrite_(0.0f); endK_ = 0; }   // m281: Super again during the end ramp: the Super colours back
    if (getenv("SR_SUPERLOG") && roA_ && i % 60 == 0) { int bk_ = -1; u8* bp_ = srTexPtr(nds.GPU, 0x200, bk_); fprintf(stderr, "SMCHK f%d bank%d %02x%02x%02x%02x flat %02x%02x%02x%02x map %x %x %x %x\n", i, bk_, bp_ ? bp_[0] : 0, bp_ ? bp_[1] : 0, bp_ ? bp_[2] : 0, bp_ ? bp_[3] : 0, nds.GPU.ReadVRAMFlat_Texture<u8>(0x200), nds.GPU.ReadVRAMFlat_Texture<u8>(0x201), nds.GPU.ReadVRAMFlat_Texture<u8>(0x202), nds.GPU.ReadVRAMFlat_Texture<u8>(0x203), nds.GPU.VRAMMap_Texture[0], nds.GPU.VRAMMap_Texture[1], nds.GPU.VRAMMap_Texture[2], nds.GPU.VRAMMap_Texture[3]); int pb_ = -1; u8* pp_ = srPalPtr(nds.GPU, 4, pb_); fprintf(stderr, "SMPAL bank%d %02x%02x flat %04x map %x %x %x %x\n", pb_, pp_ ? pp_[0] : 0, pp_ ? pp_[1] : 0, nds.GPU.ReadVRAMFlat_TexPal<u16>(4), nds.GPU.VRAMMap_TexPal[0], nds.GPU.VRAMMap_TexPal[1], nds.GPU.VRAMMap_TexPal[2], nds.GPU.VRAMMap_TexPal[3]); }
    // the outline (edge marking) colour of the player's polygon IDs: navy (Sonic, IDs 32-39) / purple (Blaze, IDs 48-55) in the
    // stages; the Super models get a dark gold / dark red outline (SR_SRA_SUPEREDGE=0: kept)
    static const bool edgeOn_ = !(getenv("SR_SRA_SUPEREDGE") && getenv("SR_SRA_SUPEREDGE")[0] == '0');
    if (want_ && roA_ && edgeE_ >= 0) { const u16 c_ = (which_ & 1) ? 0x044B : 0x050C; if (nds.GPU.GPU3D.EdgeTable[edgeE_] != c_) { edgeSave_ = nds.GPU.GPU3D.EdgeTable[edgeE_]; nds.GPU.GPU3D.EdgeTable[edgeE_] = c_; } }
    if (getenv("SR_ANMLOG") && RO && i % 10 == 0) { fprintf(stderr, "ANM f%d ro", i); for (u32 k = 0; k < 0x30; k += 4) fprintf(stderr, " %08x", (u32)rdS(RO - 4 + k));
        u32 ao_ = (u32)rdS(RO + 0x0C); for (int n_ = 0; n_ < 3 && inRam9(ao_); n_++) { fprintf(stderr, " | anm %08x:", ao_); for (u32 k = 0; k < 0x2C; k += 4) fprintf(stderr, " %08x", (u32)rdS(ao_ + k)); ao_ = (u32)rdS(ao_ + 0x10); }
        fprintf(stderr, "\n"); }
    // m175: top-speed float. While the game plays its fastest run loops (5 and 6: matched by their headers), its animation object
    // plays the boss fight's flight loop instead (rewritten for the stage skeleton, at +0x6000; same joint order, so the object's joint
    // map stays valid); the game's frame counter runs on, wrapped to the loop's length. When the game changes animation it sets its
    // own loop again; when the float ends otherwise (Super over) the run loop is put back. SR_SRA_NOFLOAT=1: off.
    // SR_SRA_FLOATFROM=n: from run loop n (default 5; 1 = at every run speed).
    static const bool flOff_ = getenv("SR_SRA_NOFLOAT") != nullptr; static const size_t flFrom_ = getenv("SR_SRA_FLOATFROM") ? (size_t)std::max(0, atoi(getenv("SR_SRA_FLOATFROM")) - 1) : 4;
    if (want_ && roA_ && !flOff_ && !bs_[which_].anim.empty()) {
        SrSuperBlob& B = bs_[which_];
        const u32 ga_ = (u32)rdS(RO + 0x0C);
        if (flObj_ && (flObj_ != ga_ || (u32)rdS(flObj_ + 8) != FA_)) { if (inRam9(flObj_) && (u32)rdS(flObj_ + 8) == FA_) *(u32*)(nds.MainRAM + mo9(flObj_ + 8)) = flOrig_; flObj_ = 0; }
        bool fl_ = false;
        if (inRam9(ga_) && nds.MainRAM[mo9(ga_ + 0x19)] == B.model[23]) { /* (joint count of the stage model) */ const u32 ra_ = (u32)rdS(ga_ + 8);
            if (ra_ == FA_ && flObj_ == ga_) fl_ = true;
            else if (inRam9(ra_)) for (size_t k = flFrom_; k < B.sigs.size(); k++) if (!memcmp(nds.MainRAM + mo9(ra_), B.sigs[k].data(), 48)) { fl_ = true; break; }
            if (fl_ && ra_ != FA_) { if (!flCopied_) { memcpy(nds.MainRAM + mo9(FA_), B.anim.data(), B.anim.size()); flCopied_ = true; } flObj_ = ga_; flOrig_ = ra_; *(u32*)(nds.MainRAM + mo9(ga_ + 8)) = FA_; }
            if (fl_) { const u32 nf_ = (u32)(B.anim[4] | (B.anim[5] << 8)) << 12; u32& fr_ = *(u32*)(nds.MainRAM + mo9(ga_)); if (fr_ >= nf_ - 0x3000u) fr_ %= (nf_ - 0x3000u); } }
        flW_ = fl_ ? 8 : 0; fl2_ = fl_ && !B.model2.empty();
        if (getenv("SR_FLLOG")) fprintf(stderr, "FL f%d ga %08x res %08x fl %d\n", i, ga_, inRam9(ga_) ? (u32)rdS(ga_ + 8) : 0u, (int)fl_);
        if (B.tailModelOfs) {   // Burning Blaze: her stage tail is its own model, placed for the run; while she floats it is raised
            // (SR_SRA_FLOATTAILUP units, default 1.6) to sit on her: the tail model's root joint is pointed at a joint record with that
            // translation (at +0xE000) and taken out of the tail's animation (its loops hold the root at identity). Put back after.
            static const s32 up_ = (s32)((getenv("SR_SRA_FLOATTAILUP") ? atof(getenv("SR_SRA_FLOATTAILUP")) : 1.6) * 4096);
            const bool tOn_ = flW_ >= 4; const u32 tm_ = stageF_ + B.tailModelOfs, nd_ = tm_ + 20 + 44;   // node dictionary
            const u32 e0_ = nd_ + (u32)(nds.MainRAM[mo9(nd_ + 6)] | (nds.MainRAM[mo9(nd_ + 7)] << 8)) + 4;   // its first data entry (u32)
            auto live_blk_ = [&](u32 ad_) -> bool {   // m207: is ad_ inside a USED expanded-heap block ('UD' header, size covering it)? ('FR' = freed)
                for (u32 b_ = (ad_ & ~3u) - 0x10u; b_ + 0x400u >= ad_ && b_ >= 0x02000000u; b_ -= 4) { const u16 sg_ = *(u16*)(nds.MainRAM + mo9(b_));
                    if (sg_ == 0x5544 || sg_ == 0x4652) { const u32 sz_ = (u32)rdS(b_ + 4); if (ad_ >= b_ + 0x10 && ad_ < b_ + 0x10 + sz_) return sg_ == 0x5544; } }
                return false; };
            // m207 (user: Rush Adventure crashed when Blaze died after Burning Blaze; Sonic never): the tail render object was searched once
            // and kept, and the search took the first match - after a stage change (Plant Kingdom -> Coral Cave) a FREED render object of the
            // old stage still matched; its animation object's +0x1A was then written (0 / 0x0100) inside live heap data -> animation slots
            // aliased -> double free at her death. Now: only a render object in a used heap block, re-checked every frame (SR_SRA_TAILOLD=1: old).
            static const bool tOld_ = getenv("SR_SRA_TAILOLD") != nullptr;
            if (!tOld_ && tailRo_ > 1 && ((u32)rdS(tailRo_ + 4) != tm_ || !live_blk_(tailRo_) || !live_blk_((u32)rdS(tailRo_ + 0x10)))) tailRo_ = 0;
            if (!tailRo_) { for (u32 a_ = 0x02400000u; a_ + 8 < MA_ && !tailRo_; a_ += 4) if ((u32)rdS(a_ + 4) == tm_ && inRam9((u32)rdS(a_ + 0x10)) && (tOld_ || (live_blk_(a_) && live_blk_((u32)rdS(a_ + 0x10))))) tailRo_ = a_;
                if (!tailRo_) tailRo_ = 1; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL tail render object %08x\n", tailRo_); }
            const u32 rec_ = MA_ + 0x2F000u;
            if (tOn_) { if (!tailUp_) { tailE0_ = (u32)rdS(e0_); tailUp_ = true; }
                *(u16*)(nds.MainRAM + mo9(rec_)) = 0xF806; *(u16*)(nds.MainRAM + mo9(rec_ + 2)) = 0x1000; *(s32*)(nds.MainRAM + mo9(rec_ + 4)) = 0; *(s32*)(nds.MainRAM + mo9(rec_ + 8)) = up_; *(s32*)(nds.MainRAM + mo9(rec_ + 12)) = 0;
                *(u32*)(nds.MainRAM + mo9(e0_)) = rec_ - nd_;
                if (tailRo_ > 1) { const u32 an_ = (u32)rdS(tailRo_ + 0x10); if (inRam9(an_) && (tOld_ || live_blk_(an_))) *(u16*)(nds.MainRAM + mo9(an_ + 0x1A)) = 0; } }
            else if (tailUp_) { *(u32*)(nds.MainRAM + mo9(e0_)) = tailE0_; tailUp_ = false;
                if (tailRo_ > 1) { const u32 an_ = (u32)rdS(tailRo_ + 0x10); if (inRam9(an_) && (tOld_ || live_blk_(an_)) && *(u16*)(nds.MainRAM + mo9(an_ + 0x1A)) == 0) *(u16*)(nds.MainRAM + mo9(an_ + 0x1A)) = 0x0100; } } }
    }
    { static const int lk_ = getenv("SR_SUPERLEAK") ? atoi(getenv("SR_SUPERLEAK")) : 0;   // m271 debug: Super palettes anywhere else in texture-palette VRAM
      if (lk_ > 0 && want_ && roA_ && i % lk_ == 0) for (size_t pi_ = 0; pi_ < palKeep_.size(); pi_++) { auto& pk = palKeep_[pi_]; const u32 n_ = (u32)std::min<size_t>(pk.second->size(), 16); if (n_ < 8) continue;
          bool flat_ = true; for (u32 k = 2; k < n_; k++) if ((*pk.second)[k] != (*pk.second)[k & 1]) { flat_ = false; break; } if (flat_) continue;
          for (u32 a_ = 0; a_ + n_ <= 0x18000; a_ += 2) { if (a_ == pk.first) continue; bool m_ = true; for (u32 k = 0; k < n_ && m_; k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, a_ + k, bk_); m_ = q_ && *q_ == (*pk.second)[k]; }
              if (m_) fprintf(stderr, "SUPERLEAK f%d super pal #%zu (slot %05x) also at %05x\n", i, pi_, pk.first, a_); } } }
    if (want_ && roA_) for (size_t pi_ = 0; pi_ < palKeep_.size(); pi_++) { auto& pk = palKeep_[pi_];   // the game uploads the player's palettes again every frame (its colour effects): the Super ones each frame
        bool same_ = true; for (u32 k = 0; k < pk.second->size() && same_; k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pk.first + k, bk_); same_ = q_ && *q_ == (*pk.second)[k]; }
        if (same_) continue;
        // m191 (user video, Plant Kingdom: a 3D arch drawn red / striped next to Super Sonic): only when the slot holds the stage palette
        // again (the game re-sent the player's file colours). Anything else there now belongs to another model (the game re-laid its
        // palettes out): forcing the Super colours each frame painted that model with them. SR_SUPER_PALFORCE=1: old rule.
        static const bool force_ = getenv("SR_SUPER_PALFORCE") != nullptr;
        const std::vector<u8>* st_ = (which_ >= 0 && pi_ < bs_[which_].plb.size()) ? &bs_[which_].plb[pi_] : nullptr;
        bool stage_ = st_ && !st_->empty(); for (u32 k = 0; stage_ && k < st_->size() && k < pk.second->size(); k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pk.first + k, bk_); stage_ = q_ && *q_ == (*st_)[k]; }
        // m211 (user: Burning Blaze's Super model drawn under a pink colour mask; correct while paused): the game re-sends the player's palettes
        // every frame with its Burning glow tint applied (a colour-for-colour shift of OUR colours, not another model's palette); those were
        // left alone as 'other colours'. A slot whose colours stay close to the Super palette (mean channel distance <= 10 of 31, per colour
        // <= 20) is the tinted Super palette: the Super colours go back. SR_SUPER_KEEPTINT=1: old.
        bool tint_ = false;
        if (!stage_ && !force_ && getenv("SR_SUPER_TINTFIX")) {   /* (m211 test: never fired in Burning Blaze runs; off) */ u32 sum_ = 0, mx_ = 0, n_ = 0; bool ok_ = true;
            for (u32 k = 0; k + 1 < pk.second->size() && ok_; k += 2) { int b0_, b1_; u8* q0_ = srPalPtr(nds.GPU, pk.first + k, b0_); u8* q1_ = srPalPtr(nds.GPU, pk.first + k + 1, b1_); if (!q0_ || !q1_) { ok_ = false; break; }
                const u16 v_ = (u16)(*q0_ | (*q1_ << 8)), w_ = (u16)((*pk.second)[k] | ((*pk.second)[k + 1] << 8));
                for (int c_ = 0; c_ < 15; c_ += 5) { const u32 d_ = (u32)std::abs((int)((v_ >> c_) & 31) - (int)((w_ >> c_) & 31)); sum_ += d_; mx_ = std::max(mx_, d_); n_++; } }
            tint_ = ok_ && n_ && sum_ <= 10u * n_ && mx_ <= 20u;
            if (getenv("SR_SUPERLOG")) { static int tl_ = 0; if (tl_++ < 30) fprintf(stderr, "SUPERTINT f%d pal %05x mean %.1f max %u -> %d\n", i, pk.first, n_ ? (double)sum_ / n_ : 0.0, mx_, (int)tint_); } }
        if (stage_ || force_ || tint_) srVramCopy(nds.GPU, true, pk.first, pk.second->data(), nullptr, (u32)pk.second->size());
        else if (getenv("SR_SUPERLOG")) { static int nl_ = 0; if (nl_++ < 20) fprintf(stderr, "SUPERMODEL f%d palette %05x now holds other colours: left alone\n", i, pk.first); } }
    if (flashArm_ > 0) { if (want_ && roA_) { flashK_ = 0; flashArm_ = -1; } else flashArm_--; }   // m280: the start pulse runs once the Super model is in
    if (flashK_ >= 0) { if (!(want_ && roA_)) flStop_(); else { const int k_ = flashK_++; static const float up_[4] = {0.35f, 0.6f, 0.85f, 1.0f};
        if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d k%d\n", i, k_); (void)up_; if (k_ >= 17) flStop_(); else flWrite_(k_ < 3 ? 1.0f : 1.0f - (k_ - 2) / 15.0f); } }
    if (getenv("SR_SUPERPALCHK") && want_ && roA_ && flashK_ < 0) { int ok_ = 0; for (auto& pk : palKeep_) { bool m_ = true; for (u32 k = 0; k < pk.second->size() && m_; k++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pk.first + k, bk_); m_ = q_ && *q_ == (*pk.second)[k]; } ok_ += m_; }
        if (ok_ != (int)palKeep_.size()) fprintf(stderr, "PCHK f%d %d/%zu super palettes in place\n", i, ok_, palKeep_.size()); }   // m285 debug
    const u32 tgt_ = fl2_ ? M2_ : MA_;   // m177: the float model while the boss loop plays
    auto keep_ = [&](u32 h) { const u32 v = (u32)rdS(h); if (v == roOrig_ || ((v == MA_ || v == M2_) && v != tgt_)) *(u32*)(nds.MainRAM + mo9(h)) = tgt_; recFix_(h); if (h == roA_ && getenv("SR_SUPER_NOMATANM")) manmOff_(h); };   /* (m211 test: no visible change; off) */
    if ((want_ || endHold_) && roA_) keep_(roA_);
    if (endHold_ && roA_) for (u32 x_ : extraRO_) keep_(x_);
    if (want_ && roA_) {   // m176 (user: a red copy of Sonic trailing him in Rush): other render objects drawing the stage model (the game's after-images)
        // draw the Super model too - they share its VRAM textures, so the stage model there showed the Super textures with stage palettes.
        // Found every 20 frames (words holding the stage model, followed by three blend-function pointers), kept on it every frame.
        for (u32 x_ : extraRO_) keep_(x_);
        if (i >= extraNext_) { extraNext_ = i + 20; auto isCode_ = [](u32 v) { return v >= 0x02000000u && v < JA(0x02100000u); };
            for (u32 h = 0x02000000u; h + 0x20 < MA_; h += 4) { if (h >= 0x023FF000u && h < 0x02400000u) continue; if (h == roA_ || (u32)rdS(h) != roOrig_) continue;
                if (!isCode_((u32)rdS(h + 8)) || !isCode_((u32)rdS(h + 0x10)) || !isCode_((u32)rdS(h + 0x18))) continue;
                *(u32*)(nds.MainRAM + mo9(h)) = tgt_; if (!getenv("SR_SUPER_REC264")) recFix_(h); if (std::find(extraRO_.begin(), extraRO_.end(), h) == extraRO_.end()) { extraRO_.push_back(h); if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL f%d extra render object %08x\n", i, h); } } } }   // the game set its stage model again (after the spin ball): the Super one again
    // m282 (user, option 2): the ramp to white starts with the transformation sound (the game's flag), even while the player is still a
    // rolling ball (no player model to swap yet: Rush 1 ~40 frames, Colors ~30, Rush Adventure ~13), and holds white until the swap.
    // The ball is drawn with the player's palettes, uploaded from the game's RAM copies every frame: those copies (found by the stock
    // file palettes, any of this game's blobs, not inside a model file) go 25 / 50 / 75 / 100 % white, then stay white.
    static bool earlyTried_ = false;
    auto earlyFind_ = [&]() {
        preR_.clear(); preRL_.clear(); std::vector<u32> seen_;
        for (int w = 0; w < 4; w++) { SrSuperBlob& B = bs_[w]; if (!B.ok || B.plof.size() != B.copies.size() || B.plb.size() != B.copies.size() || B.copies.empty() || B.plb[0].size() < 8) continue;
            const u32 p0_ = B.plof[0]; const u32 n0_ = (u32)B.plb[0].size();
            for (u32 a_ = 0x02000000u; a_ + 0x400 < MA_; a_ += 4) {
                if (a_ >= 0x023FF000u && a_ < 0x02400000u) continue;
                if (memcmp(nds.MainRAM + mo9(a_), B.plb[0].data(), n0_)) continue;
                const u32 base_ = a_ - p0_; if (inRam9(base_) && (u32)rdS(base_) == 0x30444D42u) continue;   // (the model file itself)
                if (std::find(seen_.begin(), seen_.end(), a_) != seen_.end()) continue;
                bool all_ = true; for (size_t k = 0; k < B.copies.size() && all_; k++) { const u32 at_ = a_ + B.plof[k] - p0_; const u32 n_ = (u32)B.plb[k].size(); if (!n_ || at_ + n_ >= MA_ || memcmp(nds.MainRAM + mo9(at_), B.plb[k].data(), n_) || !srHeapUsed(nds, at_, n_)) all_ = false; }
                if (!all_) continue; seen_.push_back(a_);
                for (size_t k = 0; k < B.copies.size(); k++) { const u32 at_ = a_ + B.plof[k] - p0_; const u8* r_ = nds.MainRAM + mo9(at_); preR_.push_back({at_, std::vector<u8>(r_, r_ + B.plb[k].size())}); preRL_.push_back(preR_.back().second); } } }
        if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d early: %zu RAM copies (%zu sets)\n", i, preR_.size(), seen_.size()); };
    auto preStep_ = [&]() {   // one ramp frame: 25 / 50 / 75 / 100 %, then white held
        if (preK_ < 4) preK_++; const float t_ = preK_ / 4.0f; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d pre %d\n", i, preK_);
        for (size_t k = 0; k < preV_.size(); k++) { const u32 n_ = (u32)preV_[k].second.size(); bool ok_ = true;
            for (u32 j = 0; ok_ && j < n_; j++) { int bk_; u8* q_ = srPalPtr(nds.GPU, preV_[k].first + j, bk_); ok_ = q_ && (*q_ == preL_[k][j] || *q_ == preV_[k].second[j]); }
            if (!ok_) continue; preL_[k] = flBlend_(preV_[k].second, t_); srVramCopy(nds.GPU, true, preV_[k].first, preL_[k].data(), nullptr, n_); }
        for (size_t k = 0; k < preR_.size(); k++) { const u32 n_ = (u32)preR_[k].second.size(); u8* r_ = nds.MainRAM + mo9(preR_[k].first);
            if (!srHeapUsed(nds, preR_[k].first, n_) || (memcmp(r_, preR_[k].second.data(), n_) && memcmp(r_, preRL_[k].data(), n_))) continue;
            preRL_[k] = flBlend_(preR_[k].second, t_); memcpy(r_, preRL_[k].data(), n_); } };
    auto preRamp_ = [&](int w_, u32 F_) -> bool {   // at the swap: true = not white yet (no swap this frame)
        if (flashArm_ <= 0) { if (preK_ || !preR_.empty()) preBack_(); return false; }
        SrSuperBlob& B = bs_[w_];
        if (preR_.empty() && preV_.empty()) {   // (nothing found at the sound: the m281 way, from the stage file's palette slots)
            for (auto& c : B.copies) { const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4);
                std::vector<u8> v_(c.pal.size()); bool ok_ = true; for (size_t j = 0; j < v_.size() && ok_; j++) { int bk_; u8* q_ = srPalPtr(nds.GPU, pa_ + (u32)j, bk_); if (q_) v_[j] = *q_; else ok_ = false; }
                if (ok_) { preV_.push_back({pa_, v_}); preL_.push_back(v_); } }
            if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERFLASH f%d pre at the swap: %zu slots\n", i, preV_.size()); }
        if (preK_ < 4) { if (preR_.empty() || preK_ == 0) preStep_(); return true; }
        preBack_();   // the stock colours back (RAM copies, and the player's VRAM slots from the file palettes) before the swap saves them
        for (size_t k = 0; k < B.copies.size() && k < B.plb.size(); k++) { const auto& c = B.copies[k]; const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4);
            const u32 n_ = (u32)std::min(B.plb[k].size(), c.pal.size()); if (n_) srVramCopy(nds.GPU, true, pa_, B.plb[k].data(), nullptr, n_); }
        return false; };
    if (flashArm_ > 0 && !roA_ && gSuperStrip != 1) { if (!earlyTried_) { earlyTried_ = true; earlyFind_(); } if (!preR_.empty()) preStep_(); }
    if ((preK_ || !preR_.empty()) && (flashArm_ <= 0 || roA_)) preBack_();
    if (flashArm_ <= 0) earlyTried_ = false;
    gFlashArmed = flashArm_ > 0 && !roA_;
    if (want_ && !roA_) {
        const u32 ro_ = RO; const u32 mdl_ = (u32)rdS(ro_); int w_ = -1; u32 F_ = 0;
        for (int k = 0; k < 4; k++) if (bs_[k].ok && bs_[k].stageModelOfs < mdl_ - 0x02000000u && inRam9(mdl_ - bs_[k].stageModelOfs) && (u32)rdS(mdl_ - bs_[k].stageModelOfs) == 0x30444D42u && (bs_[k].sig.size() < 32 || srSigOK(nds.MainRAM + mo9(mdl_ - bs_[k].stageModelOfs), bs_[k].sig))) { w_ = k; F_ = mdl_ - bs_[k].stageModelOfs; break; }   // 'BMD0'
        if (w_ >= 0 && !preRamp_(w_, F_)) {
            SrSuperBlob& B = bs_[w_]; const u32 dst_ = MA_;   // (one character at a time: model at +0, float animation at +0x6000, its animation object at +0xF000)
            memcpy(nds.MainRAM + mo9(dst_), B.model.data(), B.model.size());
            // m177 (user: Super Sonic's eyes outlined black in Rush): the stage eyes have their own polygon ID (33 / 49), so taken over per
            // material the outline was drawn around the Super eyes. Rush / Colors: one ID for the whole Super model (the stage body's, lowest).
            u32 pidAll_ = 0xFFFFFFFFu; if (game != 0) for (auto& bd : B.binds) pidAll_ = std::min(pidAll_, (u32)rdS(F_ + bd.second + 12) & 0x3F000000u);
            auto pidOf_ = [&](u32 smat) { return pidAll_ != 0xFFFFFFFFu ? pidAll_ : ((u32)rdS(F_ + smat + 12) & 0x3F000000u); };
            for (auto& bd : B.binds) {   // texture place / format / size / colour-0 from the stage material; repeat / flip / texgen kept
                u32& ti_ = *(u32*)(nds.MainRAM + mo9(dst_ + bd.first + 20)); const u32 st_ = (u32)rdS(F_ + bd.second + 20);
                ti_ = (ti_ & 0xC00F0000u) | (st_ & 0x3FF0FFFFu);
                *(u16*)(nds.MainRAM + mo9(dst_ + bd.first + 28)) = *(u16*)(nds.MainRAM + mo9(F_ + bd.second + 28));
                { u32& pa_ = *(u32*)(nds.MainRAM + mo9(dst_ + bd.first + 12)); pa_ = (pa_ & ~0x3F000000u) | pidOf_(bd.second); } }   // m176: the stage material's polygon ID (the outline colour, shadows and the compositor's player test go by it; Rush's Super models used 40 / 56: white outline)
            if (!B.model2.empty()) { memcpy(nds.MainRAM + mo9(M2_), B.model2.data(), B.model2.size());   // m177: the float model, bound the same way
                for (auto& bd : B.binds2) { u32& ti_ = *(u32*)(nds.MainRAM + mo9(M2_ + bd.first + 20)); const u32 st_ = (u32)rdS(F_ + bd.second + 20); ti_ = (ti_ & 0xC00F0000u) | (st_ & 0x3FF0FFFFu);
                    *(u16*)(nds.MainRAM + mo9(M2_ + bd.first + 28)) = *(u16*)(nds.MainRAM + mo9(F_ + bd.second + 28));
                    u32& pa_ = *(u32*)(nds.MainRAM + mo9(M2_ + bd.first + 12)); pa_ = (pa_ & ~0x3F000000u) | pidOf_(bd.second); } }
            bool okv_ = true;
            for (auto& c : B.copies) {
                const u32 st_ = (u32)rdS(F_ + c.smat + 20); const u32 ta_ = (st_ & 0xFFFF) << 3; const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4);
                std::vector<u8> sv_(c.tex.size()); okv_ &= srVramCopy(nds.GPU, false, ta_, c.tex.data(), sv_.data(), (u32)c.tex.size()); saveT_.push_back(sv_); savePos_.push_back({ta_, 0}); if (getenv("SR_TEXFIND") && sv_.size() >= 32) { int nf_ = 0; for (u32 q_ = 0x02000000u; q_ + 32 < 0x02400000u && nf_ < 3; q_ += 4) if (!memcmp(nds.MainRAM + (q_ - 0x02000000u), sv_.data(), 32)) { fprintf(stderr, "TEXFIND tex %05x size %zu in RAM at %08x (F_ %08x +%x)\n", ta_, sv_.size(), q_, F_, q_ - F_); nf_++; } if (!nf_) fprintf(stderr, "TEXFIND tex %05x not in RAM\n", ta_); }
                if (getenv("SR_SUPERLOG")) { size_t k_ = &c - &B.copies[0]; static const u32 bpp_[8] = {0, 8, 2, 4, 8, 2, 8, 16}; const u32 sw_ = 8u << ((st_ >> 20) & 7), sh_ = 8u << ((st_ >> 23) & 7), sfm_ = (st_ >> 26) & 7, sb_ = sw_ * sh_ * bpp_[sfm_] / 8; fprintf(stderr, "SUPERMODEL tex %05x (%u, stage %ux%u fmt %u = %u) pal %05x (%u, stage %u) fmt %u\n", ta_, (u32)c.tex.size(), sw_, sh_, sfm_, sb_, pa_, (u32)c.pal.size(), k_ < B.plb.size() ? (u32)B.plb[k_].size() : 0u, c.fmt); } }
            for (auto& c : B.copies) {
                const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4);
                std::vector<u8> sv_(c.pal.size()); okv_ &= srVramCopy(nds.GPU, true, pa_, c.pal.data(), sv_.data(), (u32)c.pal.size()); saveP_.push_back(sv_); savePos_.push_back({pa_, 0x80000000u}); palKeep_.push_back({pa_, &c.pal}); }
            { // the game uploads the player's palettes every frame from its own copies in RAM (two buffers before the model file; its colour
              // effects work on them): the Super palettes go there too (found by the stage palette's first bytes; base = palette VRAM 0)
              if (getenv("SR_SUPER_NORAMPAL")) goto palDone_;
              if (B.plof.size() == B.copies.size() && !B.copies.empty()) {
                  // m176: found by the stage file's own palette bytes (the game's copies hold the file's colours; what it sends to VRAM can be
                  // tinted - Rush's Burning Blaze flash - so the VRAM bytes did not match there). Every palette must sit at its file-relative place.
                  const u32 p0_ = B.plof[0]; const u32 n0_ = (u32)B.plb[0].size(); int found_ = 0;
                  for (u32 a_ = 0x02000000u; a_ + 0x400 < MA_ && n0_ >= 8; a_ += 4) {
                      if (a_ >= 0x023FF000u && a_ < 0x02400000u) continue; if (a_ >= F_ && a_ < F_ + (u32)rdS(F_ + 8)) continue;   /* (not the file itself) */
                      if (memcmp(nds.MainRAM + mo9(a_), B.plb[0].data(), n0_)) continue;
                      bool all_ = true; for (size_t k = 1; k < B.copies.size() && all_; k++) { const u32 n_ = std::min<u32>((u32)B.plb[k].size(), 32u); if (n_ && memcmp(nds.MainRAM + mo9(a_ + B.plof[k] - p0_), B.plb[k].data(), n_)) all_ = false; }
                      if (!all_) continue;
                      { bool okc_ = true; for (size_t k = 0; k < B.copies.size() && okc_; k++) { const u32 at_ = a_ + B.plof[k] - p0_; if (!srHeapUsed(nds, at_, (u32)B.copies[k].pal.size())) okc_ = false; }   // m211: each copy inside a used block (m208 wanted one block for all: Blaze's copies span two -> skipped -> pink stage palettes on the Super model)
                        if (!getenv("SR_SUPER_PALANY") && !okc_) { if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL palette copy at %08x skipped (not one live heap block)\n", a_); continue; } }   // m207 (Blaze crash: stale / freed copies were written over heap headers)
                      for (size_t k = 0; k < B.copies.size(); k++) { const auto& c = B.copies[k]; const u32 at_ = a_ + B.plof[k] - p0_; u8* r_ = nds.MainRAM + mo9(at_);
                          ramSave_.push_back({at_, std::vector<u8>(r_, r_ + c.pal.size())}); ramPut_.push_back(&c.pal); memcpy(r_, c.pal.data(), c.pal.size()); }
                      found_++; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL palette copy in RAM at %08x (file palettes)\n", a_); }
                  if (found_) goto palDone_; }
              { const std::vector<u8>& nd_ = saveP_.empty() ? saveT_[0] : saveP_[0]; u32 pa0_ = savePos_[B.copies.size()].first;
              const u32 top9_ = MA_;
              if (nd_.size() >= 8) for (u32 a_ = 0x02000000u; a_ + nd_.size() < top9_; a_ += 4) { if (a_ >= 0x023FF000u && a_ < 0x02400000u) continue; if (a_ >= F_ && a_ < F_ + 0x10000u) continue;   // (not the model file's own TEX0)
                  if (memcmp(nds.MainRAM + mo9(a_), nd_.data(), nd_.size())) continue;
                  { int ok2_ = 0, n2_ = 0; for (size_t k = 1; k < B.copies.size() && n2_ < 3; k++) { const auto& sp_ = saveP_[k]; if (sp_.size() < 8) continue; const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + B.copies[k].smat + 28)); const u32 pa_ = (u32)pb_ << (B.copies[k].fmt == 2 ? 3 : 4); n2_++; ok2_ += !memcmp(nds.MainRAM + mo9(a_ - pa0_ + pa_), sp_.data(), sp_.size()); }
                    if (n2_ && ok2_ < n2_) continue; }   // (m176: the other palettes must sit at their places too - a lone match is another object's palette)
                  const u32 base_ = a_ - pa0_;
                  { bool okc_ = true; for (auto& c : B.copies) { const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4); if (!srHeapUsed(nds, base_ + pa_, (u32)c.pal.size())) okc_ = false; }
                    if (!getenv("SR_SUPER_PALANY") && !okc_) continue; }   // m207: only inside one live heap block
                  for (auto& c : B.copies) { const u16 pb_ = *(u16*)(nds.MainRAM + mo9(F_ + c.smat + 28)); const u32 pa_ = (u32)pb_ << (c.fmt == 2 ? 3 : 4);
                      u8* r_ = nds.MainRAM + mo9(base_ + pa_); ramSave_.push_back({base_ + pa_, std::vector<u8>(r_, r_ + c.pal.size())}); ramPut_.push_back(&c.pal); memcpy(r_, c.pal.data(), c.pal.size()); }
                  if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERMODEL palette copy in RAM at %08x\n", base_); } }
              palDone_: ; }
            // saveT_ / saveP_ are indexed as savePos_: textures first, then palettes
            { std::vector<std::vector<u8>> all_ = saveT_; all_.insert(all_.end(), saveP_.begin(), saveP_.end()); saveT_ = all_; saveP_.clear(); }
            gSuperOn = true; roA_ = ro_; roOrig_ = mdl_; which_ = w_; stageF_ = F_; *(u32*)(nds.MainRAM + mo9(ro_)) = dst_; recFix_(ro_); gSraModelSwap = true; if (flashArm_ > 0) { flashArm_ = -1; flashK_ = 1; flWrite_(1.0f); }   /* m280: the start pulse from the swap frame on (white first: blue -> white -> gold) */ if (edgeOn_) { static const int ed_[3][2] = {{4, 6}, {4, 6}, {4, -1}};   /* (the stage polygon IDs: Sonic 32-39, Blaze 48-55 in all three games) */ edgeE_ = ed_[game][w_ & 1]; if (const char* ee_ = getenv("SR_SUPEREDGE_IDX")) edgeE_ = atoi(ee_); if (edgeE_ >= 0) edgeSave_ = nds.GPU.GPU3D.EdgeTable[edgeE_]; }
            fprintf(stderr, "SUPERMODEL g%d f%d %s: render object %08x model %08x -> %08x (file %08x) vram ok %d\n", game, i, (w_ & 1) ? "Burning Blaze" : "Super Sonic", ro_, mdl_, dst_, F_, (int)okv_);
        } else if (getenv("SR_SUPERLOG")) { static int nw_ = 0; if (nw_++ < 3) fprintf(stderr, "SUPERMODEL f%d no stage model at %08x (%08x)\n", i, ro_, mdl_); }
    } }

int main(int argc, char** argv)
{
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY); _setmode(_fileno(stdout), _O_BINARY);   // Windows: no newline translation on the frame pipes
#endif
    if (argc < 2) { fprintf(stderr, "usage: wideworker rom.nds\n"); return 1; }
    std::ifstream f(argv[1], std::ios::binary); std::vector<char> rom((std::istreambuf_iterator<char>(f)), {});
    auto buf = std::make_unique<u8[]>(rom.size()); memcpy(buf.get(), rom.data(), rom.size());
    fprintf(stderr,"rom %zu bytes\n",rom.size());
    NDSArgs args; args.JIT = std::nullopt;
#ifdef JIT_ENABLED
    if (!getenv("SR_NOJIT")) { JITArgs ja_; ja_.FastMemory = getenv("SR_JIT_FASTMEM") != nullptr; ja_.MaxBlockSize = getenv("SR_JIT_BLOCK") ? atoi(getenv("SR_JIT_BLOCK")) : 32; args.JIT = ja_; fprintf(stderr, "JIT on\n"); }   // Addendum 125 (experiment)
#endif
    auto ndsp = std::make_unique<NDS>(std::move(args)); NDS& nds = *ndsp; fprintf(stderr,"nds created\n"); PROF_SETUP();
    auto cart = NDSCart::ParseROM(std::move(buf), (u32)rom.size());
    if (!cart) { fprintf(stderr, "ROM parse failed\n"); return 2; }
    fprintf(stderr,"cart parsed\n"); nds.SetNDSCart(std::move(cart)); fprintf(stderr,"cart set\n");
    // Addendum 66: the hooks, pokes and cheats below are Sonic Rush (ASC*) addresses. Any other game runs as a plain emulator until it is ported.
    static const bool isRush = rom.size() > 16 && memcmp(rom.data() + 12, "ASC", 3) == 0;
    static const bool isSRA = rom.size() > 16 && memcmp(rom.data() + 12, "A3Y", 3) == 0;   // Addendum 67: Sonic Rush Adventure profile (in progress)
    static const bool isColors = rom.size() > 16 && memcmp(rom.data() + 12, "BXS", 3) == 0;   // Addendum 90: Sonic Colors DS profile
    gGameK = isSRA ? 1 : isColors ? 2 : 0;
    if (getenv("SR_HOOKS_OFF")) { melonDS::TraceOracle::HooksOff = true; fprintf(stderr, "SR_HOOKS_OFF: no register hooks\n"); }   // debug (Addendum 119): plain game + 2D/3D view shifts only
    if (!isRush && !isSRA && !isColors) { melonDS::TraceOracle::HooksOff = true; fprintf(stderr, "not Sonic Rush (%.4s): game hooks off\n", rom.data() + 12); }
    static const bool audio = getenv("SR_AUDIO") != nullptr; nds.SPU.SetOutputSampleRate(getenv("SR_AUDIO_RATE") ? atof(getenv("SR_AUDIO_RATE")) : 48000.0);   // the player sends the rate its mixer actually opened
    // Cartridge save: every worker loads the same .sav (identical start state); only the worker with SR_SAVE_WRITE writes changes back.
    const char* savePath = getenv("SR_SAVE"); const bool saveWrite = getenv("SR_SAVE_WRITE") != nullptr; std::vector<u8> saveSnap;
    if (savePath) { std::ifstream sf(savePath, std::ios::binary); if (sf) { std::vector<u8> sd((std::istreambuf_iterator<char>(sf)), {}); if (!sd.empty()) nds.SetNDSSave(sd.data(), (u32)sd.size()); fprintf(stderr, "save loaded: %zu bytes\n", sd.size()); } }
    if (const char* lg_ = getenv("SR_LANG")) { int v_ = atoi(lg_); if (v_ >= 0 && v_ <= 5) {   // m315 (user: European / US ROMs - the F1 'Language'): the DS system
        auto& fw_ = nds.GetFirmware(); auto& ud_ = fw_.GetEffectiveUserData();                           //  language in the firmware user settings, which the games read at boot
        ud_.Settings = (u16)((ud_.Settings & ~7u) | (u16)v_); fw_.UpdateChecksums(); fprintf(stderr, "firmware language %d\n", v_); } }
    nds.Reset(); nds.SetupDirectBoot(argv[1]); fprintf(stderr,"reset+boot ok\n"); nds.Start(); fprintf(stderr,"started\n");
    int frames = 0; (void)frames;
    // script: hold keys from frame N until next entry
    std::map<int, std::string> script; if (argc > 3) { std::ifstream s(argv[3]); int fr; std::string k; while (s >> fr) { std::getline(s, k); script[fr] = k; } }
    int shot = getenv("SR_SHOT_EVERY") ? atoi(getenv("SR_SHOT_EVERY")) : 0; const char* shotdir = getenv("SR_TRACE_DIR") ? getenv("SR_TRACE_DIR") : ".";
    u32 mask = 0xFFF;
    auto bit = [](char c) -> int { switch (c) { case 'A': return 0; case 'B': return 1; case 's': return 2; case 'S': return 3; case 'r': return 4; case 'l': return 5; case 'U': return 6; case 'D': return 7; case 'R': return 8; case 'L': return 9; } return -1; };
    // wideworker: reads one u32 key mask per frame from stdin (bit set = released, DS key register style; 0xFFFFFFFF as quit marker is 0x80000000),
    // runs one frame, writes a binary record to stdout. Layer capture (SR_CAPTURE) gives the raw sprite and 3D layers.
    bool full = getenv("SR_FULLFRAME") != nullptr;
    auto rd = [&](u32 a) { return *(s32*)(nds.MainRAM + (a - 0x02000000)); };
    auto put = [&](const void* p, size_t n) { fwrite(p, 1, n, stdout); };
    bool viewOn = false; bool saveDisabled = false; bool superOn = false;
    melonDS::Exp3DOn = getenv("SR_W3D_EXPORT") != nullptr;
    if (getenv("SR_P2") && !getenv("SR_P2_NOBOXWIDE") && (!getenv("SR_CLIPX") || !atoi(getenv("SR_CLIPX"))) && (!getenv("SR_A_HALF") || !atoi(getenv("SR_A_HALF")))) {   // Phase 2: 3D models the
        melonDS::BoxTestWideX = getenv("SR_P2_BOXX") ? atoi(getenv("SR_P2_BOXX")) : 704; melonDS::BoxTestWideY = getenv("SR_P2_BOXY") ? atoi(getenv("SR_P2_BOXY")) : 768; }   //  game box-tests are kept for the whole view (clip x 2.75 / y 3 x the DS screen)   // Addendum 135: native 3D export (set by wideplay for the centre worker only; render-side)
    for (int i = 0; ; i++, gFrameI = i)
    {
        static const double wfLim_ = getenv("SR_WFTIME") ? atof(getenv("SR_WFTIME")) : -1; static std::chrono::steady_clock::time_point wfA_; static bool wfHave_ = false;   // m288 debug: worker frame time
        bool rsSave_ = false; u32 km, tc = 0; s32 vx = (s32)0x80000000, vy = (s32)0x80000000; u32 cheats = 0; if (fread(&km, 4, 1, stdin) != 1 || (km & 0x80000000) || fread(&tc, 4, 1, stdin) != 1 || fread(&vx, 4, 1, stdin) != 1 || fread(&vy, 4, 1, stdin) != 1 || fread(&cheats, 4, 1, stdin) != 1) break; if (wfLim_ >= 0) { wfA_ = std::chrono::steady_clock::now(); wfHave_ = true; } gViewNow[0] = vx; gViewNow[1] = vy;
        const bool noRGB_ = (cheats & 0x100) != 0; melonDS::TraceOracle::NoRender = (cheats & 0x200) && !getenv("SR_FULLFRAME") && !getenv("SR_NO_NORENDER");   // Addendum 117: bit 9 = nothing of this worker is shown (two-screen boss view): no rendering at all   // Addendum 117: the player composes this frame from the layers only: the full worker may skip its BG picture too
        // Addendum 97: pause latch for the Super end test. Start toggles it; any frame where the level timer advances clears it (the game runs).
        // Addendum 101: was a Start toggle; Start presses in menus left it inverted, so the next in-game pause ended Super. Now: a Start press while
        // the level timer runs = paused, until the timer has run 10 frames again (pauseTick, called every frame by each game with its timer).
        static bool gPause = false; static bool gStartEdge = false; { static bool pSt = true; bool st = !(km & 8); gStartEdge = st && !pSt; pSt = st; }
        auto pauseTick = [&](u32 t_) { static u32 tp_ = 0; static int run_ = 0; bool adv_ = t_ != tp_ && t_ != 0; tp_ = t_; gTimerIdle = adv_ ? 0 : gTimerIdle + 1;
            if (gStartEdge && (run_ > 0 || adv_)) { gPause = true; run_ = 0; } else if (adv_) { if (++run_ >= 10) gPause = false; } else if (t_ == 0) { gPause = false; run_ = 0; } };
        // Addendum 117: Unlimited Time (cheats bit 5): the level timer is held at 1 frame (0:00:01) just before each frame runs; gTimer is the timer as the
        // game would have it (it advances by what the game added since our write), so pause / act-end / Super tests keep working.
        static u32 gTimer = 0; static bool tHeld = false; const u32 TA_ = (isSRA ? JA(0x021338C8) : isColors ? JA(0x0212089C) : 0x022C4580) - 0x02000000;
        const u32 TH_ = isSRA ? 0 : 1;   /* Rush Adventure shows the timer one frame later: hold 0 so it reads 0'00"01 */
        { u32 raw_ = *(u32*)(nds.MainRAM + TA_); if (tHeld && raw_ >= TH_) gTimer += raw_ - TH_; else gTimer = raw_; }
        pauseTick(gTimer);
        static int sraStage = -1;                                            // Addendum 68: SRA level select: index into the stage table (0x0210DCC0); the next stage
        static bool rushFinal = false;
        static u32 sraPF = 0;   // Addendum 117: Rush Adventure boss cannon (z8boss, the mech with the deck cannon): the action is on the other screen (hdr[22])
        static int sraJump = 0, sraJt = 0;   // Addendum 78: level select from anywhere: scene change to the post-game Stage Select (scene 29), then from there to the stage dispatcher (8)
        if (isSRA) { static int sraChar = 0, sraPage = -1, sraRow = 0;
                     if (u32 req = (cheats >> 16) & 0xFFF) { sraStage = (int)(req & 0x7FF) - 1; sraChar = (req >> 11) & 1; sraJt = 0;
                         // Stage Select page/row for this stage (table order 0x0210DCC0): zone n -> page n-1, rows Act 1 / Act 2 / Boss; other stages (tutorial, specials) keep the old way
                         static const signed char pg_[28] = {0,0,-1,0, 1,1,1, 2,2,-1,2, 3,3,3, 4,4,4, 5,5,-1,5, 6,6,6, -1,-1,-1,-1};
                         static const signed char rw_[28] = {0,1,0,2, 0,1,2, 0,1,0,2, 0,1,2, 0,1,2, 0,1,0,2, 0,1,2, 0,0,0,0};
                         sraPage = (sraStage >= 0 && sraStage < 28) ? pg_[sraStage] : -1; sraRow = sraPage >= 0 ? rw_[sraStage] : 0;
                         sraJump = getenv("SR_SRA_NOJUMP") ? 0 : 1; }
                     if (getenv("SR_SRATASK")) { static u32 last = 0; u32 v = *(u32*)(nds.MainRAM + JA(0x021395D0) - 0x02000000); if (v != last) { fprintf(stderr, "SCENE f%d %08x\n", i, v); last = v; } }
                     if (sraJump) {   // scene manager S = 0x021395C0 (table 0x02111718, 0x2C per scene): +0x10 current, +0x14/+0x18 next, +0x1C 1 = change requested
                         u8* S_ = nds.MainRAM + (JA(0x021395C0) - 0x02000000); int cur_ = *(s16*)(S_ + 0x10);
                         auto go_ = [&](int n) { *(s16*)(S_ + 0x18) = (s16)n; *(u32*)(S_ + 0x14) = *(u32*)(S_ + 4) + 0x2c * n; *(u32*)(S_ + 0x1c) = 1; };
                         if (getenv("SR_SRATASK") && (i % 20 == 0)) fprintf(stderr, "JUMP f%d ph%d cur%d st%u jt%d\n", i, sraJump, cur_, *(u32*)(S_ + 0x1c), sraJt);
                         if (*(u32*)(S_ + 0x1c) == 0) {
                             if (sraJump == 1) {   // get to the hub's Stage Select: hub -> tap Menu (Tails' menu = scene 29); in a stage: pause -> Back (to the hub) first
                                 int t_ = ++sraJt;
                                 if (cur_ == 29) { sraJump = 2; sraJt = 0; }
                                 else if (cur_ == 28) { if (t_ % 200 >= 30 && t_ % 200 < 36) tc = 0x10000 | (10u << 8) | 228u; }
                                 else if (cur_ == 14) { int u_ = t_ % 300; if (u_ >= 10 && u_ < 14) km &= ~(1u << 3); else if (u_ >= 60 && u_ < 64) km &= ~(1u << 7); else if (u_ >= 100 && u_ < 104) km &= ~1u; else if (u_ >= 160 && u_ < 164) km &= ~1u; }
                                 if (t_ > 3000) sraJump = 0; }
                             else if (cur_ == 29) {   // drive the Stage Select with the stylus: menu entry, character, zone page (right arrow), act/boss button
                                 int t_ = ++sraJt, x_ = -1, y_ = 0, ta_ = 380 + 60 * (getenv("SR_SRA_PAGES") ? sraPage : 0);   /* Addendum 78: page 1, Act 1 button; the stage index is forced (G+0x28 here, hook 0x020054D8) */
                                 if (t_ >= 80 && t_ < 86) { x_ = 128; y_ = 63; }
                                 else if (t_ >= 230 && t_ < 236) { x_ = sraChar ? 160 : 70; y_ = 162; }
                                 else if (t_ >= 380 && t_ < ta_ && (t_ - 380) % 60 < 6) { x_ = 244; y_ = 18; }
                                 else if (t_ >= ta_ + 160 && t_ < ta_ + 166) { x_ = 130; y_ = 101; }   // Hidden Island pages: single ACT button lower down
                                 else if (t_ >= ta_ + 60 && t_ < ta_ + 66) { int r_ = getenv("SR_SRA_PAGES") ? sraRow : 0; x_ = 130; y_ = 63 + 28 * r_ + (r_ == 2 ? 2 : 0); }
                                 if (t_ >= ta_ + 50) *(u16*)(nds.MainRAM + (JA(0x0213947C) - 0x02000000)) = (u16)sraStage;
                                 else if (t_ > ta_ + 400) sraJump = 0;   // gave up
                                 if (x_ >= 0) tc = 0x10000 | ((u32)y_ << 8) | (u32)x_; }
                             else if (sraJump == 2 && sraJt > 0) sraJump = 0; } }   // left the Stage Select (the stage is loading)
                     cheats &= (3u << 28) | 0xFF; melonDS::TraceOracle::SetHookDeltaAt(0x020054d8, 0x200, sraStage >= 0 ? sraStage : (s32)0x80000000);
                     // Addendum 72: the copy's source (menu field u16 0x0213947C) also selects the music: keep it in step once the stage index took the chosen value
                     if (getenv("SR_SRA_JUMP")) melonDS::TraceOracle::SetHookDeltaAt(0x0200552c, 0x200, sraStage >= 0 ? sraStage : (s32)0x80000000);   // Addendum 77: the stage loader itself (table 0x0210DCC0 index), so hub/sailing entries load the chosen stage too
                     if (sraStage >= 0) { u16& si = *(u16*)(nds.MainRAM + (JA(0x021339F4) - 0x02000000)); u16& mf = *(u16*)(nds.MainRAM + (JA(0x0213947C) - 0x02000000)); if (si == (u16)sraStage && mf != si) mf = si; } }
        static char sraTag[8] = {0}; static bool sraView = false; static bool sraBossNow = false; static bool sraSuper = false; static const s32 sraOFF = (s32)0x80000000;
        if (isSRA) {   // Addendum 67: Sonic Rush Adventure. Cameras: two records at 0x02133AC8 / 0x02133B38 (+4 X, +8 Y, 20.12); the camera update
            // (0x02009B98) passes A.x, A.y, B.x, B.y to 0x02070EE4, which stores the sprite renderer's camera: we SET r0-r3 there to the view.
            // 3D: the game's 3D camera is left alone; the worker's view offset vs the game camera is applied as a screen-space shift (melonDS Shift3DX/Y).
            auto rdS = [&](u32 a) -> s32 { return *(s32*)(nds.MainRAM + (mo9(a) & ~3u)); };
            if (getenv("SR_SRADBG") && i % 60 == 0) fprintf(stderr, "SRA f%d idx %d cam %d,%d pl %08x\n", i, (int)*(u16*)(nds.MainRAM + (JA(0x021339F4) - 0x02000000)), rdS(JA(0x02133ACC)) >> 12, rdS(JA(0x02133AD0)) >> 12, (u32)rdS(JA(0x0213F928)));
            { u32 sidx = *(u16*)(nds.MainRAM + (JA(0x021339F4) - 0x02000000)); u32 L = sidx < 64 ? (u32)rdS(JA(0x0210DCC0) + 8 * sidx) : 0; memset(sraTag, 0, 8);   /* stage index (u16) -> static table of (file list, count) */                 // stage: the current load list (16-byte entries, name pointer at +8)
              if (L >= 0x02000000 && L < 0x02400000) for (int k = 0; k < 64; k++) { u32 np = (u32)rdS(L + 4 * k); if (np < 0x02000000 || np >= 0x02400000) continue;
                  const char* nm = (const char*)nds.MainRAM + (np - 0x02000000); if (!strncmp(nm, "/narc/z", 7)) { const char* u = strstr(nm, "_map.narc"); if (u && u - nm - 6 <= 6) { int n = (int)(u - nm - 6); memcpy(sraTag, nm + 6, n); memcpy(sraTag + n, ".dc", 3 < 8 - n ? 3 : 8 - n); break; } } } }
            static const s32 Dp = getenv("SR_CLIPX") ? atoi(getenv("SR_CLIPX")) : 0; static const int aH = getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0;
            bool on = vx != sraOFF && vy != sraOFF && sraTag[0] == 'z'; sraView = on;
            { u32 dcA_ = nds.GPU.GPU2D_A.DispCnt; sraBossNow = !on && std::string(sraTag, strnlen(sraTag, 8)).find("boss") != std::string::npos && (dcA_ & 0x108) == 0x108;   /* SRA arenas use mode 3 (BG0 3D + BG1-3) */   // Addendum 83: boss arena (3D on BG0): full-frame passes as Rush's bosses:
              melonDS::TraceOracle::SetHookDeltaAtCond(JA(0x02071e78), 0x2003, sraBossNow ? Dp * 4096 : 0, 1);    // each worker's sprites at camera X + D, 3D window shifted by D before clipping (ClipXPx)
              melonDS::TraceOracle::SetHookDeltaAtCond(JA(0x02071e78), 0x2003, sraBossNow ? Dp * 4096 : 0, 2); }
            s32 yA = vy + 192 * aH, yB = vy + 192 * (1 - aH);
            using namespace melonDS::TraceOracle;
            // Addendum 71: the camera copy at 0x02139620 (stored by 0x02070EE4) is also read by game logic, so changing it there made the workers'
            // games diverge (collisions, rings, items). Override it only where the sprite renderer reads it: 0x02071E78, r3 = X, r2 = Y, r7 = screen.
            SetHookDeltaAtCond(JA(0x02071e78), 0x2203, on ? vx * 4096 : sraOFF, 1); SetHookDeltaAtCond(JA(0x02071e78), 0x2202, on ? yA * 4096 : sraOFF, 1);
            SetHookDeltaAtCond(JA(0x02071e78), 0x2203, on ? vx * 4096 : sraOFF, 2); SetHookDeltaAtCond(JA(0x02071e78), 0x2202, on ? yB * 4096 : sraOFF, 2);
            { static const bool p2_ = (getenv("SR_P2") && Dp == 0 && aH == 0) || getenv("SR_P2_LOGONLY"); gP2LogOnly = getenv("SR_P2_LOGONLY") != nullptr; static const s32 p2ox_ = getenv("SR_P2_OX") ? atoi(getenv("SR_P2_OX")) : 213;   // Phase 2: one sprite pass for the view
              if (p2_) { static bool reg_ = false; if (!reg_) { reg_ = true; gP2N = &nds; if (getenv("SR_P2_W")) gP2W = atoi(getenv("SR_P2_W")); if (getenv("SR_P2_H")) gP2H = atoi(getenv("SR_P2_H")); p2Profile("A3Y"); gP2StaleOn = getenv("SR_SPRLOG") != nullptr; }
                gP2On = on; gP2XL = p2ox_; if (getenv("SR_P2ONLOG")) { static u32 c0_ = 0, c2_ = 0; static u32 pc_[8] = {0}; fprintf(stderr, "P2ON f%d on %d vx %d vy %d cnt", i, (int)on, vx, vy); for (int k_ = 0; k_ < 8; k_++) { fprintf(stderr, " %u", gP2Cnt[k_] - pc_[k_]); pc_[k_] = gP2Cnt[k_]; } fprintf(stderr, " done %zu %zu\n", gP2Done[0].size(), gP2Done[1].size()); (void)c0_; (void)c2_; } } }   // centre-camera mode: the centre worker's own sprite cameras
            // Addendum 71: object spawn rectangle (0x020383E0, from the game camera): widen so objects exist across the wide view (same in every
            // worker, so lockstep holds). left/top/right/bottom in 20.12 before the >>12. SR_SRA_SPAWN=px (default 256), 0 = off.
            { static const int sw0_ = getenv("SR_SRA_SPAWN") ? atoi(getenv("SR_SRA_SPAWN")) : 256; const int sw = (sw0_ && getenv("SR_P2") && !getenv("SR_SRA_SPAWN")) ? std::max(256, (int)gP2XL + 32) : sw0_;   /* m190: wider views (21:9 and up): the spawn range follows the view (DS screen + the view's side + 32) */ const bool st_ = sraTag[0] == 'z' && gMemLvl < 1, stv_ = sraTag[0] == 'z' && gMemLvl < 2;   /* Addendum 120: memory guard (spawn off at level 1, keep range at level 2) */
              SetHookDeltaAt(JA(0x020383f8), 0, st_ ? -sw * 4096 : 0); SetHookDeltaAt(JA(0x02038430), 0, st_ ? sw * 4096 : 0);
              // m249 (user: no rings / bombs on Plant Kingdom 1's three vines): the spawn routine creates an object only while it is inside the list range but
              // OUTSIDE that rectangle (the game's 'visible' area). Types 122 / 123 are the vine section's emitters: the game calls them every frame while they
              // are off the DS screen and they launch the rings and bombs. Inside the widened rectangle they were never called. For those two types the
              // routine's four compares (0x020386E8 left, 0x02038714 right, 0x02038740 top, 0x0203876C bottom; r1 = rectangle edge, r4 = the entry) see the
              // DS-sized rectangle again; every other object keeps the wide one. SR_SRA_EMITWIDE=1: old.
              gSraSpW = st_ ? sw : 0;
              { static bool cb_ = false; if (!cb_ && !getenv("SR_SRA_EMITWIDE")) { cb_ = true; gHeapN = &nds;
                  melonDS::TraceOracle::SetPcCallback(JA(0x020386e8), [](u32* R, u32) { const u16 t_ = *(u16*)(gHeapN->MainRAM + ((R[4] + 2) & 0x3FFFFE)); if (gSraSpW && (t_ == 122 || t_ == 123)) R[1] += gSraSpW; });
                  melonDS::TraceOracle::SetPcCallback(JA(0x02038714), [](u32* R, u32) { const u16 t_ = *(u16*)(gHeapN->MainRAM + ((R[4] + 2) & 0x3FFFFE)); if (gSraSpW && (t_ == 122 || t_ == 123)) R[1] -= gSraSpW; });
                  melonDS::TraceOracle::SetPcCallback(JA(0x02038740), [](u32* R, u32) { const u16 t_ = *(u16*)(gHeapN->MainRAM + ((R[4] + 2) & 0x3FFFFE)); if (gSraSpW && (t_ == 122 || t_ == 123)) R[1] += gSraSpW / 2; });
                  melonDS::TraceOracle::SetPcCallback(JA(0x0203876c), [](u32* R, u32) { const u16 t_ = *(u16*)(gHeapN->MainRAM + ((R[4] + 2) & 0x3FFFFE)); if (gSraSpW && (t_ == 122 || t_ == 123)) R[1] -= gSraSpW / 2; }); } }
              SetHookDeltaAt(JA(0x02038410), 2, st_ ? -sw * 2048 : 0); SetHookDeltaAt(JA(0x02038450), 0, st_ ? sw * 2048 : 0);
              // Addendum 74 (same pair as Rush, Addenda 34/36): the spawn loop's grid range is the camera +/- a per-list margin (ldrh at 0x0203846C, 3 lists),
              // and objects are drawn/kept only while the visibility test 0x02073550 (DS screens + margin r2) passes. Widen both.
              static const int lm0_ = getenv("SR_SRA_LIST") ? atoi(getenv("SR_SRA_LIST")) : 256, vm0_ = getenv("SR_SRA_VIS") ? atoi(getenv("SR_SRA_VIS")) : 400; const int lm = (lm0_ && !getenv("SR_SRA_LIST")) ? std::max(lm0_, sw) : lm0_, vm = (vm0_ && !getenv("SR_SRA_VIS")) ? std::max(vm0_, sw + 144) : vm0_;   /* m190: keep range stays 144 past the spawn range */   /* Addendum 119: spawn margin back to 256: at 400 stage objects spawned beyond their own despawn distance and were created / deleted every frame; Machine Labyrinth then deleted a freed object (stray byte write into a sprite resource slot -> data abort, frozen game, deterministic). Keep range (vis) stays 400 > spawn. Addendum 118: 400 / 400 (objects no longer vanish behind the player in the wide view); needs the 2x clock (1x: 1-frame desync, stage 11) */   // Addendum 89: wider (320/400) desyncs workers (stage 11, deterministic): kept at 256 / 240 until the draw-side divergence is found (ADDENDUM 89)
              { static const int l16_ = getenv("SR_SRA_LIST16") ? atoi(getenv("SR_SRA_LIST16")) : -1;   // test: the ring list (margin 16) widened by its own amount (-1 = lm)
                if (l16_ < 0) { SetHookDeltaAt(JA(0x02038470), 2, st_ ? lm : 0); }
                else { SetHookDeltaAt(JA(0x02038470), 2, 0); SetHookDeltaAtCond(JA(0x02038470), 0x1002, st_ ? 256 + lm : (s32)0x80000000, 256); SetHookDeltaAtCond(JA(0x02038470), 0x1002, st_ ? 16 + l16_ : (s32)0x80000000, 16); } } SetHookDeltaAt(JA(0x02073550), 2, stv_ ? vm : 0); }
            melonDS::TraceOracle::HudAnyPal = true; melonDS::TraceOracle::HudPalMax = sraBossNow ? 15 : 2; melonDS::TraceOracle::HideHudPal = (on || sraBossNow) && (Dp != 0 || aH) && !getenv("SR_SHOW_SIDE_HUD");   // Addendum 72: SRA HUD = OBJ priority 0
            s32 cAx = rdS(JA(0x02133ACC)) >> 12, cAy = rdS(JA(0x02133AD0)) >> 12;
            { static const bool lcb_ = !getenv("SR_3D_NOLISTCB"); const s32 dy_ = aH ? 0 : (getenv("SR_DBG3DY") ? atoi(getenv("SR_DBG3DY")) : 0);
              if (lcb_) { g3N_ = &nds; g3Mode_ = 1; g3On_ = on; g3vx_ = vx; g3vy_ = yA + dy_; melonDS::ListStart3D = listStart3D_; }
              else { melonDS::Shift3DX = on ? vx - cAx : 0; melonDS::Shift3DY = on ? yA - cAy + dy_ : 0; } }
            { // Addendum 70: SRA cheats. Player struct pointer 0x0213F880 (stages and tutorial): +0x64/+0x68 X/Y (20.12), +0x69E rings (u16); lives u32 0x021338E0.
              u32 P = 0; for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) if ((u32)rdS(n_ + 8) == 0x02009AF8 || (u32)rdS(n_ + 8) == 0x02009C24) { u32 w_ = (u32)rdS(n_ + 0x10); if (inRam9(w_) && (u32)rdS(w_ + 0x10) == 0x5544 && (u32)rdS(w_ + 0x14) == 0x804) {   /* Addendum 83: 0x02009C24 = the boss-arena player task (same struct) */ P = w_; break; } }
              { static u32 lastP_ = 0; if (!P && lastP_ && inRam9(lastP_) && (u32)rdS(lastP_ + 0x10) == 0x5544 && (u32)rdS(lastP_ + 0x14) == 0x804) for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) if ((u32)rdS(n_ + 0x10) == lastP_) { P = lastP_; break; }   /* m141: the player task's update routine changes with some states (looking up in the boss arenas): keep the same player struct while a task still owns it */
                lastP_ = P; }   // Addendum 79: player task (update 0x02009AF8, work +0x10; struct +0xC = 0x0200AD64): its task slot varies
              if (getenv("SR_SRA_PPOS") && inRam9(P) && i % 20 == 0) fprintf(stderr, "PPOS f%d %d %d super %d P %08x\n", i, rdS(P + 0x64) >> 12, rdS(P + 0x68) >> 12, (int)sraSuper, P);   // debug (m207)
              static u32 sraP = 0; sraP = P; gSraPl = inRam9(P) && sraTag[0] == 'z'; if (getenv("SR_SCNLOG")) { static int ps_ = -1; static bool pp_ = false; int sc_ = *(u16*)(nds.MainRAM + (JA(0x021395D0) - 0x02000000)); if (sc_ != ps_ || pp_ != gSraPl) fprintf(stderr, "SCN f%d scene %d pl %d tag %.8s dispA %08x\n", i, sc_, (int)gSraPl, sraTag, nds.GPU.GPU2D_A.DispCnt); ps_ = sc_; pp_ = gSraPl; } { static const char* tp_ = getenv("SR_SRA_TP"); if (tp_ && inRam9(P)) for (const char* p_ = tp_; p_ && *p_; ) { int f_, x_, y_; if (sscanf(p_, "%d:%d:%d", &f_, &x_, &y_) == 3 && f_ == i) { *(s32*)(nds.MainRAM + (mo9(P + 0x64) & ~3u)) = x_ << 12; *(s32*)(nds.MainRAM + (mo9(P + 0x68) & ~3u)) = y_ << 12; fprintf(stderr, "SRA teleport f%d to %d,%d\n", i, x_, y_); } p_ = strchr(p_, ','); if (p_) p_++; } }   /* test helper: SR_SRA_TP=frame:x:y,... */ { static const int dt_ = getenv("SR_DESYNC_TEST") ? atoi(getenv("SR_DESYNC_TEST")) : -1; if (dt_ >= 0 && i == dt_ && getenv("SR_A_HALF") && inRam9(P)) { *(s32*)(nds.MainRAM + (mo9(P + 0x64) & ~3u)) += 40 << 12; fprintf(stderr, "DESYNC TEST f%d\n", i); } }   /* debug (Addendum 126): push this worker's player 40 px */ bool pOK = inRam9(P) && sraTag[0] == 'z' && (rdS(P + 0x64) >> 12) > 0;   // only in stage play
              { // m272: cheats watchdog (always on, rare lines in wide/logs/worker_+0.log): the user sees all cheats stop after some respawns
                // (rings 000, no Super, timer running) - not reproduced in 39 scripted deaths. Logs a flag change, and a stage with the cheats on
                // where the player is not found / not valid for 2 s or the rings are not 88 for 2 s, with what the player search saw.
                static u32 lastC_ = 0xFFFFFFFF; if ((cheats & 0xFF & ~64u) != lastC_) { if (lastC_ != 0xFFFFFFFF) fprintf(stderr, "CHEATWD f%d flags %02x -> %02x\n", i, lastC_, cheats & 0xFF & ~64u); lastC_ = cheats & 0xFF & ~64u; }
                static int lost_ = 0, ringBad_ = 0, nLog_ = 0; static bool saw_ = false; static u16 scn_ = 0xFFFF; static char tg_[8] = {0}; const u16 sc_ = *(u16*)(nds.MainRAM + 0x1395D0);
                if (sc_ != scn_ || memcmp(tg_, sraTag, 8)) { saw_ = false; scn_ = sc_; memcpy(tg_, sraTag, 8); } if (pOK) saw_ = true; const bool inStage_ = sraTag[0] == 'z' && saw_;
                lost_ = (inStage_ && (cheats & 1) && !pOK) ? lost_ + 1 : 0;
                ringBad_ = (inStage_ && (cheats & 1) && pOK && *(u16*)(nds.MainRAM + mo9(P + 0x69E)) != 88 && *(u16*)(nds.MainRAM + mo9(P + 0x69E)) != 89) ? ringBad_ + 1 : 0;
                if ((lost_ == 120 || ringBad_ == 120) && nLog_ < 40) { nLog_++; int nt_ = 0; char tl_[200] = {0}; int o_ = 0;
                    for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) if ((u32)rdS(n_ + 8) == 0x02009AF8 || (u32)rdS(n_ + 8) == 0x02009C24) { const u32 w_ = (u32)rdS(n_ + 0x10); nt_++; if (o_ < 160) o_ += snprintf(tl_ + o_, sizeof(tl_) - o_, " %08x:%08x(%04x/%x)", n_, w_, inRam9(w_) ? (u32)rdS(w_ + 0x10) & 0xFFFF : 0, inRam9(w_) ? (u32)rdS(w_ + 0x14) : 0); }
                    fprintf(stderr, "CHEATWD f%d %s: P %08x pOK %d tag %.8s x %d rings %d timer %u lives %u scene %u super %d tasks %d%s\n", i, lost_ == 120 ? "player lost" : "rings off", P, (int)pOK, sraTag, inRam9(P) ? rdS(P + 0x64) >> 12 : -1, inRam9(P) ? (int)*(u16*)(nds.MainRAM + mo9(P + 0x69E)) : -1, *(u32*)(nds.MainRAM + 0x1338C8), nds.MainRAM[0x1338E0], *(u16*)(nds.MainRAM + 0x1395D0), (int)sraSuper, nt_, tl_); } }
              if (getenv("SR_OBJPALLINE") && i % 10 == 0) for (int e_ = 0; e_ < 2; e_++) { const u16* h_ = melonDS::TraceOracle::CapObjPalHash[e_]; int ch_ = 0, first_ = -1; for (int l_ = 1; l_ < 192; l_++) if (h_[l_] != h_[l_ - 1]) { ch_++; if (first_ < 0) first_ = l_; } if (ch_) { const u16* op_ = (const u16*)&nds.GPU.Palette[e_ ? 0x600 : 0x200]; u32 s2_ = 0; for (int k = 0; k < 256; k++) s2_ = s2_ * 31 + op_[k]; const u16 hn_ = (u16)(s2_ ^ (s2_ >> 16)); int d0_ = 0, d1_ = 0; const u16* p0_ = op_; (void)p0_; fprintf(stderr, "OBJPALLINE f%d eng %d changes %d first line %d now=top %d now=bottom %d\n", i, e_, ch_, first_, (int)(hn_ == h_[0]), (int)(hn_ == h_[191])); (void)d0_; (void)d1_; } }   // m275 debug
              if (const char* vl_ = getenv("SR_VISLOG")) { static bool vi_ = false; if (!vi_) { vi_ = true; static int vf_ = atoi(vl_); melonDS::TraceOracle::SetPcCallback(JA(0x02073550), [](u32* R, u32) { if (gFrameI == vf_) fprintf(stderr, "VIS r0 %d r1 %d r2 %d r3 %d lr %08x\n", (s32)R[0], (s32)R[1], (s32)R[2], (s32)R[3], R[14]); }); } }   // m286 debug
              vpFix15(nds);   // m275
              if (static const int pc_ = getenv("SR_PALCHK") ? atoi(getenv("SR_PALCHK")) : 0; pc_ > 0 && i % pc_ == 0) {   // m275 debug: sprite palette slot consistency (engine A)
                  const u8* M_ = nds.MainRAM; const u8 lo_ = M_[JA(0x021399a8) - 0x02000000]; int use_[16] = {0};
                  for (int e_ = 0; e_ < 128; e_++) { const u16 a0_ = *(const u16*)&nds.GPU.OAM[8 * e_], a2_ = *(const u16*)&nds.GPU.OAM[8 * e_ + 4]; if ((a0_ & 0x300) == 0x200 || (a0_ & 0x2000)) continue; use_[a2_ >> 12]++; }
                  char out_[600]; int o_ = 0;
                  for (int sl_ = lo_; sl_ < 16 && o_ < 520; sl_++) { const u16 id_ = *(const u16*)(M_ + JA(0x021399aa) + 4 * sl_ - 0x02000000); const s16 rf_ = *(const s16*)(M_ + JA(0x021399ac) + 4 * sl_ - 0x02000000);
                      const u16* fd_ = (const u16*)(M_ + JA(0x02139a2a) + 32 * sl_ - 0x02000000); const u16* og_ = (const u16*)(M_ + JA(0x02139c2a) + 32 * sl_ - 0x02000000); const u16* pr_ = (const u16*)&nds.GPU.Palette[0x200 + 32 * sl_];
                      int dF_ = 0, dO_ = 0; for (int c_ = 1; c_ < 16; c_++) { dF_ += (fd_[c_] & 0x7FFF) != (pr_[c_] & 0x7FFF); dO_ += (og_[c_] & 0x7FFF) != (pr_[c_] & 0x7FFF); }
                      if ((rf_ > 0 && dF_ && dO_) || (rf_ <= 0 && use_[sl_])) { o_ += snprintf(out_ + o_, sizeof(out_) - o_, " s%d id%04x ref%d oam%d dFade%d dOrig%d", sl_, id_, rf_, use_[sl_], dF_, dO_); if (rf_ > 0 && dF_ <= 2) for (int c_ = 1; c_ < 16; c_++) if ((fd_[c_] & 0x7FFF) != (pr_[c_] & 0x7FFF)) o_ += snprintf(out_ + o_, sizeof(out_) - o_, " [c%d fade %04x pal %04x orig %04x]", c_, fd_[c_], pr_[c_], og_[c_]); } }
                  if (o_) fprintf(stderr, "PALCHK f%d vp %d%s\n", i, vpUsed(), out_); }
              { static const int ck_ = getenv("SR_SRACHK") ? atoi(getenv("SR_SRACHK")) : 0; if (ck_ > 0 && i % ck_ == 0) { int ntask_ = 0; u32 cand_[4] = {0}; for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) if ((u32)rdS(n_ + 8) == 0x02009AF8 || (u32)rdS(n_ + 8) == 0x02009C24) { if (ntask_ < 4) cand_[ntask_] = (u32)rdS(n_ + 0x10); ntask_++; }   // m272 debug
                  fprintf(stderr, "SRACHK f%d P %08x pOK %d tag %.8s x %d rings %d cheats %02x timer %u lives %u tasks %d %08x(%04x/%x) %08x\n", i, P, (int)pOK, sraTag, inRam9(P) ? rdS(P + 0x64) >> 12 : -1, inRam9(P) ? (int)*(u16*)(nds.MainRAM + mo9(P + 0x69E)) : -1, cheats & 0xFF, *(u32*)(nds.MainRAM + 0x1338C8), nds.MainRAM[0x1338E0], ntask_, cand_[0], inRam9(cand_[0]) ? (u32)rdS(cand_[0] + 0x10) & 0xFFFF : 0, inRam9(cand_[0]) ? (u32)rdS(cand_[0] + 0x14) : 0, cand_[1]); } }
              if (pOK && (cheats & 1)) *(u16*)(nds.MainRAM + (P + 0x69E - 0x02000000)) = 88;
              { // Addendum 117: Extra (Super) final boss (scene 17): rings u16 0x0217865E and the counter before it (u16 0x0217865C, 99) are its own
                static int keepX = -1; const bool xb_ = *(u16*)(nds.MainRAM + (JA(0x021395D0) - 0x02000000)) == 17 && !getenv("SR_NO_FBCHEAT");   /* scene manager current scene 17 = the Extra boss (stage tag stays z11) */ u16& xr_ = *(u16*)(nds.MainRAM + (JA(0x0217865E) - 0x02000000)); u16& xl_ = *(u16*)(nds.MainRAM + (JA(0x0217865C) - 0x02000000));
                if (xb_ && (cheats & 1) && xr_ < 88) xr_ = 88;
                if (xb_ && (cheats & 4) && xl_ <= 99) { if (keepX >= 0 && xl_ < keepX) xl_ = (u16)keepX; keepX = xl_; } else keepX = -1; }
              if (pOK && (cheats & 2)) *(u16*)(nds.MainRAM + (P + 0x618 - 0x02000000)) = 4800;   // Unlimited Boost: tension +0x618 (max 4800 = full red gauge, as the top-up monitor sets it; Addendum 83)
              { // Addendum 73: Super form (as Rush): jump (A) then B within 45 frames; needs 50 rings and the Super Forms cheat or Unlock Emeralds
                // (SRA emerald flags not mapped yet). Tension held (infinite boost), rings drain 1/s, ends at 0 rings, on a lives drop or stage change.
                static int sinceJ = 999, sraLost = 0; static bool prevB = false, prevA = false; static int drainS = 0; static s32 livesAt = -1; static char tagAt[8] = {0};
                bool aDown = !(km & 1), bDown = !(km & 2);
                if (aDown && !prevA) sinceJ = 0; else if (sinceJ < 999) sinceJ++;
                const bool pS_ = inRam9(P) && sraTag[0] == 'z';   /* m141: Super's own check: no x > 0 test (the boss arenas' coordinates can be negative) */
                u16* rg = pS_ ? (u16*)(nds.MainRAM + (P + 0x69E - 0x02000000)) : nullptr; s32 lv = getenv("SR_SRA_LIVES32") ? *(s32*)(nds.MainRAM + (JA(0x021338E0) - 0x02000000)) : (s32)nds.MainRAM[JA(0x021338E0) - 0x02000000];   /* m271: lives is the low byte; byte +1 gets set in play (99 -> 355), so the s32 never fell below livesAt and Super survived deaths */
                bool unlocked = (cheats & 8) || (cheats & 16);
                if (getenv("SR_SUPERLOG") && bDown && !prevB && !pOK) {   // m161: where is the player structure (signature 0x5544 / 0x804) and who points to it
                    const u32 top_ = 0x02400000 + melonDS::ExtMainRAM; int nf_ = 0;
                    for (u32 a_ = 0x02000000; a_ + 0x18 < top_ && nf_ < 4; a_ += 4) { if (a_ >= 0x023FF000 && a_ < 0x02400000) continue; if ((u32)rdS(a_ + 0x10) == 0x5544 && (u32)rdS(a_ + 0x14) == 0x804) { nf_++;
                        u32 ref_ = 0; for (u32 b_ = JA(0x02100000); b_ < JA(0x02180000); b_ += 4) if ((u32)rdS(b_) == a_) { ref_ = b_; break; }
                        fprintf(stderr, "SUPERLOG f%d struct %08x ref %08x reffn %08x\n", i, a_, ref_, ref_ ? (u32)rdS(ref_ - 8) : 0); } } }
                if (getenv("SR_SUPERLOG") && bDown && !prevB && !pOK) for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) { u32 w_ = (u32)rdS(n_ + 0x10); if (inRam9(w_) && (u32)rdS(w_ + 0x10) == 0x5544 && (u32)rdS(w_ + 0x14) == 0x804) fprintf(stderr, "SUPERLOG f%d player-like task %08x fn %08x obj %08x\n", i, n_, (u32)rdS(n_ + 8), w_); }   // m161
                if (getenv("SR_SUPERLOG") && bDown && !prevB) fprintf(stderr, "SUPERLOG f%d B: super %d pOK %d pS %d unlocked %d sinceJ %d rings %d tag %.8s lives %d/%d\n", i, (int)sraSuper, (int)pOK, (int)pS_, (int)unlocked, sinceJ, rg ? (int)*rg : -1, sraTag, (int)lv, (int)livesAt);   // m161
                if (!sraSuper && pOK && unlocked && bDown && !prevB && sinceJ > 2 && sinceJ <= 45 && *rg >= 50 && (gTimerIdle < 8 || getenv("SR_COL_SUPER_ANYTIME"))) {   /* m222: only while the level timer runs */
                    sraSuper = true; drainS = 0; livesAt = lv; memcpy(tagAt, sraTag, 8); }
                { // Addendum 107 (as Rush, Addendum 105): the held invincibility timer flashes the model white on odd frames (0x02014130, emission 31,31,31)
                  // and the boost state pulses it (0x02014068 / 0x020140A0); while Super / Burning Blaze those calls get colour 0.
                  const bool ok_ = sraSuper && rdS(0x02014068) == (s32)0xeb018562 && rdS(0x020140a0) == (s32)0xeb018554 && rdS(0x02014130) == (s32)0xeb018530 && !getenv("SR_SUPER_FLASH");
                  for (u32 pc_ : {0x02014068u, 0x020140a0u, 0x02014130u}) for (u32 r_ = 1; r_ <= 3; r_++) melonDS::TraceOracle::SetHookDeltaAt(pc_, 0x200 | r_, ok_ ? 0 : (s32)0x80000000); }
                { // m156 (user): the invincibility monitor must not start while Super Sonic / Burning Blaze is active (its jingle, effect and timer
                  // set). Its start routine 0x0200FCCC (push {r4, lr}; ...; timer +0x684 = 999 from the literal at 0x0200FD24) returns at once
                  // while Super; the original instruction is put back afterwards. Written through the bus so the JIT drops the compiled block.
                  static bool invP_ = false; const u32 IA_ = 0x0200FCCC; static const bool off_ = getenv("SR_SUPER_ALLOWINV") != nullptr;
                  const bool sig_ = rdS(IA_ + 0x58) == 999 && (u32)rdS(IA_ + 0x34) == 0xE2841C06u;   // literal 999, add r1, r4, #0x600
                  const bool want_ = sraSuper && sig_ && !off_;
                  if (want_ && !invP_ && (u32)rdS(IA_) == 0xE92D4010u) { nds.ARM9Write32(IA_, 0xE12FFF1Eu); invP_ = true; }   // bx lr
                  else if (!want_ && invP_) { if ((u32)rdS(IA_) == 0xE12FFF1Eu) nds.ARM9Write32(IA_, 0xE92D4010u); invP_ = false; } }
                if (getenv("SR_RINGLOG") && rg) { static int lr_ = -1; static bool ls_ = false; if ((int)*rg != lr_ || sraSuper != ls_) fprintf(stderr, "RINGS f%d %d super %d h %08x inv %u/%u\n", i, (int)*rg, (int)sraSuper, (u32)rdS(P + 0x10), (unsigned)*(u16*)(nds.MainRAM + (P + 0x6A2 - 0x02000000)), (unsigned)*(u16*)(nds.MainRAM + (P + 0x6A4 - 0x02000000))); lr_ = *rg; ls_ = sraSuper; }   // debug (m249)
                if (getenv("SR_SUPERLOG")) { static s32 lvP_ = -99; if (lv != lvP_) fprintf(stderr, "SUPERLOG f%d lives %d (at %d) super %d\n", i, (int)lv, (int)livesAt, (int)sraSuper); lvP_ = lv; }   // m271 debug
                if (sraSuper) {
                    static u32 tPrev = 0; static int tStill = 0, tMoved = 0; static s32 pxPrev = 0;   // Addendum 83: level timer u32 0x021338C8 (frames) stops at the goal ring / chest / boss defeat;
                    { u32 t_ = gTimer; s32 px_ = pS_ ? rdS(P + 0x64) : 0;   // a pause stops the player too, so it needs movement while the timer is still
                      if (t_ == tPrev && t_ != 0) { tStill++; if (px_ != pxPrev) tMoved++; } else { tStill = 0; tMoved = 0; } tPrev = t_; pxPrev = px_; }
                    if (getenv("SR_SUPERLOG")) { static bool pv_ = false; if (!pv_) fprintf(stderr, "SUPERLOG f%d on\n", i); pv_ = true; }
                    if (getenv("SR_SUPERLOG") && (tStill == 10 || tStill == 20)) fprintf(stderr, "SUPERLOG f%d timer still %d moved %d pS %d tag %.8s\n", i, tStill, tMoved, (int)pS_, sraTag);   // m161
                    const bool inBoss_ = strstr(sraTag, "boss") != nullptr && !getenv("SR_SUPER_BOSSTIMER");   // m161: boss fights pause the level timer (hits, phases) while the
                    if (inBoss_) { tStill = 0; tMoved = 0; }                                                   //  player moves: the act-end rule ended Super mid-fight. Not in arenas.
                    if ((tStill >= 20 && tMoved >= 5) || (tStill >= 30 && !gPause))   /* Addendum 97: timer stopped 30 frames without a Start pause = act end (the user's state: Burning Blaze hidden and still at the goal, Super never ended, the act froze) */ { superOffLog("f%d off: timer still %d moved %d pause %d tag %.8s", i, tStill, tMoved, (int)gPause, sraTag); if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERLOG f%d off: timer still %d moved %d pause %d\n", i, tStill, tMoved, (int)gPause); tStill = 0; tMoved = 0; sraSuper = false; if (pS_) *(u16*)(nds.MainRAM + (P + 0x6A4 - 0x02000000)) = 0; }
                    else if ((!pS_ && ++sraLost >= (inBoss_ ? 180 : 30)) || lv < livesAt || memcmp(tagAt, sraTag, 8) || (rg && *rg == 0)) { sraLost = 0; superOffLog("f%d off: player %d lives %d<%d tag %.8s/%.8s rings %d", i, (int)pS_, lv, livesAt, tagAt, sraTag, rg ? (int)*rg : -1); if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPERLOG f%d off: pS_ %d lives %d<%d tag %.8s/%.8s rings %d\n", i, (int)pS_, lv, livesAt, tagAt, sraTag, rg ? *rg : -1); sraSuper = false; if (pS_) *(u16*)(nds.MainRAM + (P + 0x6A4 - 0x02000000)) = 0; }   // end our invincibility with the form
                    else if (!pS_) { }   /* m141: player not found this frame (state change, arena coordinates): Super kept for up to 30 frames */
                    else { if (getenv("SR_SRA_HITLOG")) { u16 iv_ = *(u16*)(nds.MainRAM + (P + 0x6A2 - 0x02000000)); if (iv_ != 5) fprintf(stderr, "SRAHIT f%d invul %u rings %u\n", i, iv_, (unsigned)*rg); }
                           sraLost = 0; *(u16*)(nds.MainRAM + (P + 0x618 - 0x02000000)) = 4800; *(u16*)(nds.MainRAM + (P + 0x6A2 - 0x02000000)) = 5; *(u16*)(nds.MainRAM + (P + 0x6A4 - 0x02000000)) = 999;   /* Addendum 82: invincibility timer +0x6A4 (the monitor sets 999): contact damage + sparkles; the monitor's music is never started */   /* Addendum 80: invulnerability timer +0x6A2 (180 after a hit); 5 keeps Sonic visible (blink when t%4 in {0,3}) */
                           if (++drainS >= 60) { drainS = 0; if (!(cheats & 1) && *rg > 0) (*rg)--; } }
                }
                prevA = aDown; prevB = bDown; }
              { const u32 XO_ = 0x64; { static const bool as_ = srDevEnv("SR_ANTISTUCK") != nullptr; static s32 bx_ = 0; static int sn_ = 0; static u32 pp_ = 0;   /* test helper (Addendum 118): no 64 px of progress right in 240 frames -> 160 px right, 96 px up */
                if ((as_ || getenv("SR_SRA_WARP")) && pOK) { s32& X_ = *(s32*)(nds.MainRAM + (P + XO_ - 0x02000000)); s32& Y_ = *(s32*)(nds.MainRAM + (P + XO_ + 4 - 0x02000000));
                  if (const char* wp_ = getenv("SR_SRA_WARP")) { static int wk_ = 0; int k_ = 0; for (const char* q_ = wp_; q_ && *q_; k_++) { int x0_, dx_, dy_; if (sscanf(q_, "%d:%d:%d", &x0_, &dx_, &dy_) == 3 && k_ == wk_ && (x0_ < 0 ? i >= -x0_ : (X_ >> 12) > x0_)) { X_ += dx_ << 12; Y_ += dy_ << 12; wk_++; fprintf(stderr, "warp %d at frame %d to %d,%d\n", k_, i, X_ >> 12, Y_ >> 12); } q_ = strchr(q_, ','); if (q_) q_++; } }   // test helper (m176): one-shot warps X0:DX:DY,... (X0 < 0: at frame -X0)
                  if (!as_) { } else if (P != pp_) { pp_ = P; bx_ = X_; sn_ = 0; } else if (X_ > bx_ + (64 << 12)) { bx_ = X_; sn_ = 0; } else if (++sn_ > 240) { sn_ = 0; X_ += 160 << 12; Y_ -= 96 << 12; bx_ = X_; fprintf(stderr, "antistuck at frame %d\n", i); } } }
              }
              sraPF = pOK ? ((*(u32*)(nds.MainRAM + (P + 0x5FC - 0x02000000)) >> 29) & 1) | ((*(s32*)(nds.MainRAM + (P + 0x6C - 0x02000000)) >> 12) < 0 ? 2u : 0u) : 0;   // bit 0: +0x5FC bit 29 (in the cannon), bit 1: depth +0x6C < 0 (out at the boss)
              { static FILE* pd_ = getenv("SR_PDUMP") ? fopen((std::string(getenv("SR_PDUMP")) + "." + std::to_string(getpid())).c_str(), "wb") : nullptr; if (pd_) { u8 z_[0x800] = {0}; if (pOK) memcpy(z_, nds.MainRAM + (P - 0x02000000), 0x800); fwrite(&i, 4, 1, pd_); fwrite(z_, 1, 0x800, pd_); } }   // debug: player struct per frame
              if (static const char* fi_ = getenv("SR_SRA_FORCE_ITEM"); fi_) melonDS::TraceOracle::SetHookDeltaAt(JA(0x0217428c), 0x202, ((u32)rdS(JA(0x0217428c)) == 0xe92d4038u) ? atoi(fi_) : (s32)0x80000000);   // test (m168): every monitor gives item N (dispatcher 0x0217428C, r2 = type: 6 barrier, 7 thunder barrier)
              { static bool cbr_ = false; if (getenv("SR_SRA_SHLOG") && !cbr_) { cbr_ = true; melonDS::TraceOracle::SetPcCallback(JA(0x02174298), [](u32* R, u32 pc) { fprintf(stderr, "ITEM type %u r1 %08x\n", R[2], R[1]); }); melonDS::TraceOracle::SetPcCallback(0x0200fd78, [](u32* R, u32 pc) { fprintf(stderr, "THUNDER r0 %08x\n", R[0]); }); } }
              if (getenv("SR_SRA_TOMON") && pOK && (sraSuper || getenv("SR_SRA_TOMON_ANY")) && i % (getenv("SR_SRA_TOMON_ANY") ? 60 : 150) == 0) {   // test (m168): put the player on the nearest monitor (collision callback +0x23C = 0x021701EC)
                  const u32 top_ = 0x02400000 + melonDS::ExtMainRAM; s32 px_ = rdS(P + 0x64), py_ = rdS(P + 0x68); u32 best_ = 0; s64 bd_ = -1;
                  for (u32 a_ = JA(0x02180000); a_ + 0x400 < top_; a_ += 4) { if (a_ >= 0x023FF000 && a_ < 0x02400000) continue; if ((u32)rdS(a_ + 0x23C) != JA(0x021701ECu)) continue;
                      s64 dx_ = (s64)(rdS(a_ + 0x64) - px_) >> 12, dy_ = (s64)(rdS(a_ + 0x68) - py_) >> 12, dd_ = dx_ * dx_ + dy_ * dy_; fprintf(stderr, "MON f%d %08x xy %d,%d pl %d,%d f18 %08x\n", i, a_, rdS(a_ + 0x64) >> 12, rdS(a_ + 0x68) >> 12, px_ >> 12, py_ >> 12, (u32)rdS(a_ + 0x18));
                      if (dd_ > 16 && (bd_ < 0 || dd_ < bd_)) { bd_ = dd_; best_ = a_; } }
                  if (best_) { *(s32*)(nds.MainRAM + (P + 0x64 - 0x02000000)) = rdS(best_ + 0x64); *(s32*)(nds.MainRAM + (P + 0x68 - 0x02000000)) = rdS(best_ + 0x68) - (8 << 12); fprintf(stderr, "TOMON f%d %08x\n", i, best_); } }
              { // m168: one-shot call of a game routine with r0 = the player. The player task's 'ldr r1, [pc, #0x114]' at 0x02009B00 (r0 = player
                // there) becomes 'bl routine' for one frame; a callback at 0x02009B04 restores r0 / r1 after the call; the instruction is put back
                // on the next frame. Writes go through the bus (the JIT drops the block). Used to bring back the shield's visual after Super.
                static u32 csT_ = 0; static int csSt_ = 0; static bool cbOn_ = false;
                if (csSt_ == 1) { if ((u32)rdS(0x02009b00) >> 24 == 0xEBu) nds.ARM9Write32(0x02009b00, 0xe59f1114u); csSt_ = 0; csT_ = 0; }
                { static const char* gs_ = getenv("SR_SRA_GIVESHIELD"); static bool gd_ = false; int gf_ = 0; unsigned gr_ = 0;   // test: "frame:routine" (0x0200FD28 barrier / 0x0200FD78 thunder)
                  if (gs_ && !gd_ && pOK && sscanf(gs_, "%d:%x", &gf_, &gr_) == 2 && i >= gf_) { gGsCall_ = gr_; gd_ = true; } }
                if (gGsCall_ && pOK && csSt_ == 0 && (u32)rdS(0x02009b00) == 0xe59f1114u) {
                    if (!cbOn_) { cbOn_ = true; melonDS::TraceOracle::SetPcCallback(0x02009b04, [](u32* R, u32) { if (gGsOn_) { R[0] = gGsP_; R[1] = gGsR1_; gGsOn_ = 0; } }); }
                    gGsP_ = P + 0x20; gGsR1_ = (u32)rdS(0x02009b00 + 8 + 0x114); gGsOn_ = 1;   /* (m172: the item routines get the player object = task work + 0x20) */ csT_ = gGsCall_; gGsCall_ = 0;
                    nds.ARM9Write32(0x02009b00, 0xEB000000u | (((csT_ - (0x02009b00u + 8)) >> 2) & 0xFFFFFFu)); csSt_ = 1;
                    if (getenv("SR_SRA_SHLOG")) fprintf(stderr, "CALLONCE f%d %08x\n", i, csT_); } }
              { // m168 (user): the shields stay invisible while Super Sonic / Burning Blaze holds one; the ring magnet / protection stay (player +0x5D8
                // bits 28 / 29 untouched). The visual is an effect object (state routine +0xF4 = 0x02030EEC barrier / 0x020311D4 thunder barrier,
                // owner +0x11C = player) made by 0x02030DA8 / 0x02031088 (from the monitor routines 0x0200FD28 / 0x0200FD78). While Super: the two
                // makers return at once (patched 'bx lr', put back afterwards) and existing shield objects get their own end flag (+0x18 bit 2,
                // what the object sets when the player loses the shield). When Super ends with a shield held, its maker is called once.
                // SR_SHOW_SUPER_SHIELD=1: off.
                if (static const char* so_ = getenv("SR_SRA_SUPEROFF"); so_ && i == atoi(so_)) sraSuper = false;   // test: end Super at this frame
                static bool shP_ = false; static bool wasS_ = false; static const bool off_ = getenv("SR_SHOW_SUPER_SHIELD") != nullptr;
                const u32 MB_ = 0x02030DA8u, MT_ = 0x02031088u;
                const bool sig_ = ((u32)rdS(MB_ + 4) == 0xe1a04000u && (u32)rdS(MB_ + 8) == 0xe5d405d1u && (u32)rdS(MT_ + 4) == 0xe1a04000u && (u32)rdS(MT_ + 8) == 0xe5d405d1u);
                const bool want_ = sraSuper && pOK && sig_ && !off_;
                if (want_ && !shP_ && (u32)rdS(MB_) == 0xE92D4010u && (u32)rdS(MT_) == 0xE92D4010u) { nds.ARM9Write32(MB_, 0xE12FFF1Eu); nds.ARM9Write32(MT_, 0xE12FFF1Eu); shP_ = true; }
                else if (!want_ && (shP_ || ((!sraSuper || off_) && ((u32)rdS(MB_) == 0xE12FFF1Eu || (u32)rdS(MT_) == 0xE12FFF1Eu)))) {   /* m207: also a patch saved into an F5 state */ if ((u32)rdS(MB_) == 0xE12FFF1Eu) nds.ARM9Write32(MB_, 0xE92D4010u); if ((u32)rdS(MT_) == 0xE12FFF1Eu) nds.ARM9Write32(MT_, 0xE92D4010u); shP_ = false; }
                if (want_ && (i & 3) == 0) {
                    const u32 lo_ = melonDS::ExtMainRAM ? 0x02400000u : JA(0x02080000u), hi_ = melonDS::ExtMainRAM ? 0x02400000u + melonDS::ExtMainRAM : 0x023FF000u;
                    for (u32 a_ = lo_; a_ + 0x120 < hi_; a_ += 4) { u32 v_ = (u32)rdS(a_ + 0xF4); if (v_ != 0x020311D4u && v_ != 0x02030EECu) continue; if ((u32)rdS(a_ + 0x11C) != P + 0x20 && (u32)rdS(a_ + 0x11C) != P) continue;
                        u32& f_ = *(u32*)(nds.MainRAM + mo9(a_ + 0x18)); if (!(f_ & 4)) { f_ |= 4; if (getenv("SR_SRA_SHLOG")) fprintf(stderr, "SHIDE f%d %08x\n", i, a_); } } }
                if (wasS_ && !sraSuper && pOK && !off_) { u32 fl_ = (u32)rdS(P + 0x20 + 0x5D8);   /* m172: shield bits of the player object (task work + 0x20; the item dispatcher's r1) */ if (fl_ & 0x20000000u) gGsCall_ = MT_; else if (fl_ & 0x10000000u) gGsCall_ = MB_; }
                wasS_ = sraSuper; }
              { static bool pdOn_ = false; if (!pdOn_ && !getenv("SR_NO_PALDEDUP") && (getenv("SR_PALDEDUP_FREE") == nullptr || atoi(getenv("SR_PALDEDUP_FREE")) >= 0)
                    && *(u32*)(nds.MainRAM + (JA(0x020752a0) - 0x02000000)) == JA(0x021399aau) && *(u32*)(nds.MainRAM + (JA(0x02075294) - 0x02000000)) == 0xe204000fu && *(u32*)(nds.MainRAM + (JA(0x02075208) - 0x02000000)) == 0xa2440001u) {
                    pdOn_ = true; gPalN = &nds; melonDS::TraceOracle::SetPcCallback(JA(0x02075294), srPalDedup); gPalIdShare = getenv("SR_PAL_SPLITID") == nullptr; melonDS::TraceOracle::SetPcCallback(JA(0x02075188), srPalIdCmp); melonDS::TraceOracle::SetPcCallback(JA(0x02075208), srPalFull);
                    vpInstall(nds, VPC_SRA, false, "Rush Adventure"); vgInstall(nds, VGC_SRA); } }   // m177: sprite palette slots (see srPalDedup)
              if (const char* tl_ = getenv("SR_TASKLOG")) { static bool tlo_ = false; static int tf_ = atoi(tl_); if (!tlo_) { tlo_ = true; melonDS::TraceOracle::SetPcCallback(0x0200ad58, [](u32* R, u32) { static const int f0_ = atoi(getenv("SR_TASKLOG")); if (gFrameI >= f0_) fprintf(stderr, "TASK f%d obj %08x fn %08x sp %08x lr %08x\n", gFrameI, R[0], R[1], R[13], R[14]); }); melonDS::TraceOracle::SetPcCallback(0x0200ad38, [](u32* R, u32) { static const int f0_ = atoi(getenv("SR_TASKLOG")); if (gFrameI >= f0_) fprintf(stderr, "TENT f%d obj %08x lr %08x\n", gFrameI, R[0], R[14]); }); } (void)tf_; }
              if (getenv("SR_FREELOG") && i >= 280) { static u32 pv_[10] = {0}; for (int k_ = 0; k_ < 10; k_++) { u32 v_ = (u32)rdS(0x02400a84 + 0xE4 + 4 * k_); if (v_ != pv_[k_]) { fprintf(stderr, "SLOT f%d +%x %08x -> %08x super %d\n", i, 0xE4 + 4 * k_, pv_[k_], v_, (int)sraSuper); pv_[k_] = v_; } } }
              if (getenv("SR_FREELOG")) { static bool fl_ = false; if (!fl_) { fl_ = true; gHeapN = &nds; if (getenv("SR_WATCHA")) gWatchA = (u32)strtoul(getenv("SR_WATCHA"), nullptr, 16); for (u32 pa_ : std::initializer_list<u32>{0x2003310,0x20043c4,0x2007454,0x2008004,0x2021344,JA(0x20398fc),JA(0x2071b6c),JA(0x2071c90),JA(0x207292c),JA(0x2082840),JA(0x2082a70),JA(0x2082aa8),JA(0x2082ad0),JA(0x20964b4),JA(0x2098dd0),JA(0x209aed0),JA(0x209b154),JA(0x209b3c8),JA(0x20a1d44),JA(0x20a214c),JA(0x20a4540),JA(0x20adf50),JA(0x20adff0),JA(0x20d0a94),JA(0x20d33a8)}) melonDS::TraceOracle::SetPcCallback(pa_, srE4Watch); melonDS::TraceOracle::SetPcCallback(JA(0x02082a9c), [](u32* R, u32) { if (gFrameI >= 280) fprintf(stderr, "ANMFREE-A f%d ro %08x ptr %08x\n", gFrameI, R[7], R[1]); }); melonDS::TraceOracle::SetPcCallback(JA(0x02082aac), [](u32* R, u32) { if (gFrameI >= 280) fprintf(stderr, "AFTERSTR f%d addr %08x mem %08x bus %08x\n", gFrameI, R[0] + 0xE4, *(u32*)(gHeapN->MainRAM + ((R[0] + 0xE4) & 0xFFFFFF)), gHeapN->ARM9Read32(R[0] + 0xE4)); }); melonDS::TraceOracle::SetPcCallback(0x0200ad38, [](u32* R, u32) { static u32 pv_ = 1; if (gFrameI >= 284 && gFrameI <= 286) { u32 v_ = *(u32*)(gHeapN->MainRAM + 0x400b68); if (v_ != pv_) { fprintf(stderr, "WATCH f%d task %08x fn %08x val %08x\n", gFrameI, R[0], *(u32*)(gHeapN->MainRAM + ((R[0] + 0xC) & 0xFFFFFF)), v_); pv_ = v_; } } }); melonDS::TraceOracle::SetPcCallback(JA(0x02082ac8), [](u32* R, u32) { srWatchChk("anmalloc", 0); if (gFrameI >= (getenv("SR_FREEFROM") ? atoi(getenv("SR_FREEFROM")) : 7700)) fprintf(stderr, "ANMALLOC f%d anm %08x mdl %08x\n", gFrameI, R[1], R[2]); }); melonDS::TraceOracle::SetPcCallback(JA(0x02082838), [](u32* R, u32) { if (gFrameI >= 280) fprintf(stderr, "ANMFREE-B f%d ro %08x ptr %08x lr? %08x\n", gFrameI, R[7], R[1], R[14]); }); melonDS::TraceOracle::SetPcCallback(JA(0x020cdb10), [](u32* R, u32) { if (gFrameI >= (getenv("SR_FREEFROM") ? atoi(getenv("SR_FREEFROM")) : 7700)) fprintf(stderr, "FREECALL f%d r0 %08x r1 %08x caller %08x\n", gFrameI, R[0], R[1], R[14]); }); melonDS::TraceOracle::SetPcCallback(JA(0x020cd084), [](u32* R, u32) { srWatchChk("free", R[14]); if ((R[0] >> 20) == 0x024 && gFrameI >= (getenv("SR_FREEFROM") ? atoi(getenv("SR_FREEFROM")) : 7700)) fprintf(stderr, "FREE f%d ptr %08x lr %08x sig %04x\n", gFrameI, R[1], R[14], *(u16*)(gHeapN->MainRAM + ((R[1] - 0x10) & 0xFFFFFF))); if ((R[0] >> 20) == 0x024 && (R[1] < 0x02400010 || R[1] >= 0x02500000)) fprintf(stderr, "BADFREE f%d heap %08x ptr %08x lr %08x\n", gFrameI, R[0], R[1], R[14]); }); } }
              srWatchChk("frame", 0);
              if (getenv("SR_HEAPCHK")) { static int bad_ = 0; u32 n_ = (u32)rdS(0x02400024 + 4); int k_ = 0; bool ok_ = true; while (n_ && k_ < 4000) { if (!inRam9(n_)) { ok_ = false; break; } n_ = (u32)rdS(n_ + 8); k_++; }   // debug (m206): object heap free list
                  if ((k_ >= 4000 || !ok_) && bad_ < 5) { bad_++; fprintf(stderr, "HEAPBAD f%d steps %d ptr %08x super %d P %08x\n", i, k_, n_, (int)sraSuper, P); } else if (i % 300 == 0) fprintf(stderr, "HEAPOK f%d free blocks %d\n", i, k_); }
              if (const char* pk_ = getenv("SR_PEEK")) { const u32 a_ = (u32)strtoul(pk_, nullptr, 16); fprintf(stderr, "PEEK f%d before %08x\n", i, *(u32*)(nds.MainRAM + mo9(a_))); }
              gSuperFlag = sraSuper; { static const bool oldIdle_ = getenv("SR_SUPER_TIMERIDLE") != nullptr; srSuperTick(nds, i, 0, sraSuper && pOK && ((oldIdle_ ? gTimerIdle < 8 : !gPause) || getenv("SR_SUPER_KEEPPAUSE")), pOK ? P + 0x21C : 0u); }   /* m285 (user: Super model flickering to the stock one in bosses): boss fights stop the level timer at hits / phases, and the m206 test (timer idle >= 8 frames) swapped the stock model in each time; now only a Start pause (gPause; quit from the pause menu) does. SR_SUPER_TIMERIDLE=1: old */   /* m206: the stock model while the level timer stands (pause, quit fade, act end; a quit from the pause menu tore the stage down with the Super model in the render object: heap corrupted, black-screen freeze on the next load) */   // m174: Super Sonic / Burning Blaze models (see srSuperTick)
              if (const char* pk_ = getenv("SR_PEEK")) { const u32 a_ = (u32)strtoul(pk_, nullptr, 16); fprintf(stderr, "PEEK f%d after tick %08x\n", i, *(u32*)(nds.MainRAM + mo9(a_))); }
              if (getenv("SR_SRA_SHLOG") && i % 30 == 0) { fprintf(stderr, "SHLOG f%d sup %d P %08x 5d8 %08x:", i, (int)sraSuper, P, pOK ? (u32)rdS(P + 0x20 + 0x5D8) : 0u); const u32 top_ = 0x02400000 + melonDS::ExtMainRAM;
                  for (u32 a_ = JA(0x02080000); a_ + 0x100 < top_; a_ += 4) { if (a_ >= 0x023FF000 && a_ < 0x02400000) continue; u32 v_ = (u32)rdS(a_ + 0xF4); if (v_ == 0x020311D4u || v_ == 0x02030EECu) { fprintf(stderr, " %08x:%08x", a_, v_); for (u32 k_ = 0; k_ < 0x40; k_ += 4) fprintf(stderr, "%s%08x", k_ ? "," : " [", (u32)rdS(a_ + k_)); fprintf(stderr, "]"); } }
                  fprintf(stderr, "\n"); }   // debug (m168): shield effect objects (state routine +0xF4)
              if (const char* tq = getenv("SR_SRA_OR32"); tq && pOK) { const char* p_ = tq; while (*p_) { unsigned o_, m_; if (sscanf(p_, "%x:%x", &o_, &m_) == 2) *(u32*)(nds.MainRAM + (P + o_ - 0x02000000)) |= m_; const char* c_ = strchr(p_, ','); if (!c_) break; p_ = c_ + 1; } }   // debug: OR bits into player u32 fields
              if (const char* tp = getenv("SR_SRA_HOLD16"); tp && pOK) { unsigned o_, v_; if (sscanf(tp, "%x:%u", &o_, &v_) == 2) *(u16*)(nds.MainRAM + (P + o_ - 0x02000000)) = (u16)v_; }   // debug: hold a player u16 field
              if ((cheats & 16) && nds.MainRAM[JA(0x02134CE3) - 0x02000000] != 0xFE) nds.MainRAM[JA(0x02134CE3) - 0x02000000] |= 0xFE;   // Addendum 83: Unlock Emeralds: Chaos Emeralds = bits 1-7 of the save mirror byte 0x02134CE3 (Items > Emeralds); Sol Emeralds not mapped yet
              static int keepL = -1; if ((cheats & 4) && getenv("SR_SRA_LIVES32")) { if (pOK) { s32& L = *(s32*)(nds.MainRAM + (JA(0x021338E0) - 0x02000000)); if (keepL >= 0 && L < keepL && L >= 0) L = keepL; keepL = L; } else keepL = -1; } else if (cheats & 4) { u8& L = nds.MainRAM[JA(0x021338E0) - 0x02000000]; /* m271: low byte, and held through the death (pOK is off while the player respawns, which used to reset the hold) */ if (keepL >= 0 && L < keepL) L = (u8)keepL; if (L <= 99) keepL = L; } else keepL = -1; }
            vx = vy = sraOFF;                                                   // the Rush view code below must not run
        }
        { // Addendum 121: SR_HEAP_GROW=bytes: larger object heap at boot, taken from the general heap after it (Rush Adventure: memory-init size argument
          // 0x1c000 at 0x0206fa4c (r2); Colors: the boundary of both heaps in the region table 0x02120f90 (+0 general start, +4 object end), patched as
          // the object heap is created (0x02052eb4)). Both heaps are created once at boot, so the same layout holds for every stage.
          static const u32 grow_ = getenv("SR_HEAP_GROW") ? (u32)strtoul(getenv("SR_HEAP_GROW"), nullptr, 0) & ~0xFFFu : 0x8000u;   /* default +32 KB (Addendum 121); Rush Adventure only - Colors never used its object-heap guard and its general heap fell to 7 KB free in Terminal Velocity with it (SR_COL_HEAP_GROW=1: on) */ static bool set_ = false;
          if (grow_ && !set_) { set_ = true;
              static const u32 ext_ = getenv("SR_SRA_EXTHEAP") ? (u32)strtoul(getenv("SR_SRA_EXTHEAP"), nullptr, 0) & ~0xFFFu : 0x100000u;
              if (isSRA && ext_ && ext_ <= 0x3F0000) {   // Addendum 122: Rush Adventure's object heap moves to 1 MB of extra ARM9 main RAM at 0x02400000 (melonDS ExtMainRAM; a PC
                  melonDS::ExtMainRAM = ext_ + (getenv("SR_P2") ? 0x10000u : 0u) + SR_SUPER_AREA;   /* m174 / m176: + 192 KB at the top: Super models */ if (getenv("SR_P2")) gP2OvBase = 0x02400000 + ext_;   // m141: + 64 KB after the heap: overflow sprite slots (single-emulator worker)              // port has no 4 MB limit): its 0x1c000-byte arena block becomes 0 bytes (r2 at 0x0206fa4c), and the block bounds the
                  melonDS::TraceOracle::SetHookDeltaAtCond(JA(0x0206fa4c), 0x1002, 0, 0x1c000);   // heap is built from (0x0213d6a8 +0x2c start, +4 end) are set to the extra RAM
                  melonDS::TraceOracle::AddPokeAtPC(JA(0x0207b244), JA(0x0213d6a8) + 0x2c, JA(0x0218d860), 0x02400000);   // right after the arena call (0x0207b240). The general heap keeps its
                  melonDS::TraceOracle::AddPokeAtPC(JA(0x0207b30c), JA(0x0213d6a8) + 0x04, JA(0x0218d860), 0x02400000 + ext_);   /* (+4 is rewritten at 0x0207b254: set just before the heap is built, 0x0207b30c -> 0x0207b324) */   // size; the 112 KB stay free in the main arena.
                  if (getenv("SR_HEAPINITLOG")) { gHeapN = &nds; melonDS::TraceOracle::SetPcCallback(JA(0x0207b244), [](u32* R, u32) { fprintf(stderr, "HEAPINIT a f%d r0 %08x r1 %08x [2c] %08x [04] %08x\n", gFrameI, R[0], R[1], *(u32*)(gHeapN->MainRAM + 0x13d6a8 + 0x2c), *(u32*)(gHeapN->MainRAM + 0x13d6a8 + 4)); });
                      melonDS::TraceOracle::SetPcCallback(JA(0x0207b30c), [](u32* R, u32) { fprintf(stderr, "HEAPINIT b f%d r0 %08x r1 %08x [2c] %08x [04] %08x\n", gFrameI, R[0], R[1], *(u32*)(gHeapN->MainRAM + 0x13d6a8 + 0x2c), *(u32*)(gHeapN->MainRAM + 0x13d6a8 + 4)); }); }   // debug (m206)
                  fprintf(stderr, "object heap: %u bytes at 0x02400000 (extended RAM)\n", ext_); }
              else if (isSRA) melonDS::TraceOracle::SetHookDeltaAtCond(JA(0x0206fa4c), 0x1002, (s32)(0x1c000 + grow_), 0x1c000);
      if (isColors && getenv("SR_KILLLOG")) { static bool kl_ = false; if (!kl_) { kl_ = true; melonDS::TraceOracle::SetPcCallback(JA(0x02144cb0), [](u32* R, u32) { fprintf(stderr, "KILL f%d obj %08x\n", gFrameI, R[0]); }); melonDS::TraceOracle::SetPcCallback(JA(0x02140b34), [](u32* R, u32) { static int n_ = 0, x_ = 0, h_ = 0; n_++; if ((R[0] >> 20) == 0x024 || (R[1] >> 20) == 0x024) x_++; if (n_ % 20000 == 0) fprintf(stderr, "PAIR n %d ext %d r0 %08x r1 %08x\n", n_, x_, R[0], R[1]); }); } }   // debug (m201): Colors enemy kill callback
              if (isColors && getenv("SR_P2") && !melonDS::ExtMainRAM) { melonDS::ExtMainRAM = 0x10000; gP2OvBase = 0x02400000; }
              if (isColors && !getenv("SR_COL_NOEXTHEAP")) {   /* m203: ON; Super Sonic stopped destroying enemies with it (user): the pair-check hook (TraceOracle SetPcMod / AddPokeAtPC) masked addresses to 4 MB, so the player object in extended RAM got its boxes written in the wrong place - fixed (MOff). m201: was ON (Planet Wisp 1: 2500 frames pixel-identical with / without it; Sweet Mountain / Aquarium Park: same play, the objects the guard held back now spawn); m192: was OFF - an A/B in Planet Wisp 1 left an Egg Pawn standing that the plain build destroyed (same player path): objects in extended RAM may not collide in Colors; to be checked */   // m191 (user: lift DS limits in all three games): Colors' object heap (128 KB from the main arena, made at
                  // 0x02052EB4 from region table 0x02120F90 +0x2C .. +4; its guard fired at < 48 KB free in Planet Wisp) moves to 1 MB of extra RAM after
                  // the overflow sprite slots: the creation's start / end registers are set at 0x02052EC4 (the table is left as it is).
                  if (!melonDS::ExtMainRAM) melonDS::ExtMainRAM = 0x10000; gColHeapAt = 0x02400000u + melonDS::ExtMainRAM; melonDS::ExtMainRAM += 0x100000;
                  melonDS::TraceOracle::SetPcCallback(JA(0x02052ec4), colHeapCreate); fprintf(stderr, "object heap: 1048576 bytes at %08x (extended RAM)\n", gColHeapAt); }
              if (!isSRA && !isColors && !getenv("SR_R1_NOPOOL")) { gR1PoolAt = 0x02400000u + melonDS::ExtMainRAM; melonDS::ExtMainRAM += SR_R1_POOL; fprintf(stderr, "Rush 1 spare heap block: %u bytes at %08x (extended RAM)\n", SR_R1_POOL, gR1PoolAt); }   // m246 (Addendum 259)
              if (!isSRA) melonDS::ExtMainRAM += SR_SUPER_AREA;   // m176: Rush / Colors: 192 KB of extended RAM at the top for the Super models (savestates hold the whole 16 MB buffer: unchanged)   // m141: Colors single-emulator worker: 64 KB of extra RAM for overflow sprite slots
              if (isColors && getenv("SR_COL_HEAP_GROW")) { melonDS::TraceOracle::AddPokeAtPC(JA(0x02052eb4), JA(0x02120f90), 0x021baf40, 0x021baf40 + grow_); melonDS::TraceOracle::AddPokeAtPC(JA(0x02052eb4), JA(0x02120f94), 0x021baf40, 0x021baf40 + grow_); }
              fprintf(stderr, "heap grow: object heap +%u bytes\n", grow_); } }
        if (gR1PoolAt && !isSRA && !isColors) {   // m246 (Addendum 259): Rush 1 object heap (expanded heap at 0x020AFF00, free blocks 0x020AFF38..0x0224FF00) gets one more free block in extended RAM.
            // After a boss the game loads the next scene's NARC (up to ~620 KB decompressed) into a contiguous block; the heap (1.7 MB) holds the character's resident
            // 0x4EE20 NARC plus small blocks in the middle, so no free block is large enough: the allocator then falls back to the main arena low mark
            // (0x0236ACA0), the decompression runs past 0x023E0000 and the game dies in a data abort (black screen, "boss cut-scene freeze", Blaze Super form).
            auto rdh_ = [&](u32 a) -> u32 { return *(u32*)(nds.MainRAM + (mo9(a) & ~3u)); }; auto wrh_ = [&](u32 a, u32 v) { *(u32*)(nds.MainRAM + (mo9(a) & ~3u)) = v; };
            const u32 H_ = JA(0x020AFF00u);
            if (getenv("SR_DBG259") && i % 100 == 0) { u32 t_ = rdh_(H_ + 0x28); fprintf(stderr, "R1POOLDBG f%d sig %08x end %08x tail %08x: %08x %08x %08x %08x\n", i, rdh_(H_), rdh_(H_ + 0x1C), t_, rdh_(t_), rdh_(t_ + 4), rdh_(t_ + 8), rdh_(t_ + 12)); }
            if (rdh_(H_) == 0x45585048u && rdh_(H_ + 0x1C) == 0x0224FF00u) {
                bool ext_ = false; u32 tail_ = rdh_(H_ + 0x28), n_;
                n_ = rdh_(H_ + 0x24); for (int k_ = 0; n_ >= 0x02000000u && n_ < 0x02800000u && k_ < 300 && !ext_; k_++) { if (n_ >= 0x02400000u) ext_ = true; n_ = rdh_(n_ + 0xC); }
                n_ = rdh_(H_ + 0x2C); for (int k_ = 0; n_ >= 0x02000000u && n_ < 0x02800000u && k_ < 600 && !ext_; k_++) { if (n_ >= 0x02400000u) ext_ = true; n_ = rdh_(n_ + 0xC); }
                if (getenv("SR_DBG259") && i % 100 == 0) fprintf(stderr, "R1POOLDBG2 f%d ext %d tail %08x\n", i, (int)ext_, tail_);
                if (!ext_ && tail_ >= 0x02000000u && tail_ < 0x02400000u && rdh_(tail_ + 0xC) == 0 && (rdh_(tail_) & 0xFFFFu) == 0x4652u) {
                    const u32 E_ = gR1PoolAt; wrh_(E_, 0x4652u); wrh_(E_ + 4, SR_R1_POOL - 0x10u); wrh_(E_ + 8, tail_); wrh_(E_ + 0xC, 0u); wrh_(tail_ + 0xC, E_); wrh_(H_ + 0x28, E_);
                    static int nl_ = 0; if (nl_++ < 5) fprintf(stderr, "R1POOL f%d heap free list +%08x (%u bytes), tail was %08x\n", i, E_, SR_R1_POOL - 0x10u, tail_); } } }
        if (isSRA && getenv("SR_SPAWNLOG")) { static bool d_ = false; if (!d_) { d_ = true; gHeapN = &nds;   // debug (m249): every Rush Adventure object spawn (type, x, y)
            melonDS::TraceOracle::SetPcCallback(JA(0x020387b8), [](u32* R, u32) { u16 t_ = *(u16*)(gHeapN->MainRAM + ((R[0] + 2) & 0x3FFFFE)); u16 f_ = *(u16*)(gHeapN->MainRAM + ((R[0] + 4) & 0x3FFFFE));
                fprintf(stderr, "SPAWN f%d type %u x %d y %d fl %04x fn %08x ent %08x\n", gFrameI, t_, (s32)R[1] >> 12, (s32)R[2] >> 12, f_, R[5], R[0]); }); } }
        if (const char* pl_ = getenv("SR_PCLOG")) { static bool d_ = false; if (!d_) { d_ = true; const char* q_ = pl_; while (*q_) { u32 a_ = (u32)strtoul(q_, nullptr, 16); if (a_) melonDS::TraceOracle::SetPcCallback(a_, [](u32* R, u32 pc) { fprintf(stderr, "PCLOG f%d %08x r0 %08x r1 %08x r2 %08x lr %08x\n", gFrameI, pc, R[0], R[1], R[2], R[14]); }); const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } } }   // debug (m251): log when the ARM9 reaches these PCs
        if (getenv("SR_DBG259")) { static bool d_ = false; if (!d_) { d_ = true; gHeapN = &nds;   // debug (m246): post-boss freeze
            melonDS::TraceOracle::SetPcCallback(0x02008648, [](u32* R, u32) { if (gFrameI > 600) fprintf(stderr, "LZ77 f%d src %08x dst %08x lr %08x hdr %08x\n", gFrameI, R[0], R[1], R[14], *(u32*)(gHeapN->MainRAM + (R[0] & 0x3FFFFC))); });
            melonDS::TraceOracle::SetPcCallback(JA(0x020cd084), [](u32* R, u32) { if (gFrameI > 600) fprintf(stderr, "FREE f%d heap %08x ptr %08x lr %08x\n", gFrameI, R[0], R[1], R[14]); });
            melonDS::TraceOracle::SetPcCallback(0x02034a40, [](u32* R, u32) { if (gFrameI > 600) { auto w_ = [](u32 a) { return *(u32*)(gHeapN->MainRAM + (a & 0x3FFFFC)); }; fprintf(stderr, "ALLOC f%d heap %08x size %08x align %08x lr %08x | start %08x end %08x freehd %08x\n", gFrameI, R[0], R[1], R[2], R[14], w_(R[0] + 0x18), w_(R[0] + 0x1c), w_(R[0] + 0x24)); } });
            melonDS::TraceOracle::SetPcCallback(JA(0x0204e974), [](u32* R, u32) { if (gFrameI > 600) fprintf(stderr, "ALLOCRET f%d r0 %08x\n", gFrameI, R[0]); });
            for (u32 pa_ : {0x02020c1cu, 0x02020ce4u, 0x02020e78u}) melonDS::TraceOracle::SetPcCallback(pa_, [](u32* R, u32 pc) { if (gFrameI > 600 && gFrameI < 830) fprintf(stderr, "CAND %08x f%d r0 %08x r1 %08x r2 %08x lr %08x\n", pc, gFrameI, R[0], R[1], R[2], R[14]); });
            melonDS::TraceOracle::SetPcCallback(JA(0x020cdb10), [](u32* R, u32) { if (gFrameI > 600) fprintf(stderr, "FREECALL f%d r0 %08x r1 %08x lr %08x\n", gFrameI, R[0], R[1], R[14]); }); } }
        if (getenv("SR_PUDBG") && (i == 3 || i == 600)) { for (int r_ = 0; r_ < 8; r_++) fprintf(stderr, "PU f%d region %d %08x\n", i, r_, nds.ARM9.PU_Region[r_]); fprintf(stderr, "PU map 02400000 %x 027ff000 %x 02000000 %x\n", nds.ARM9.PU_Map[0x02400], nds.ARM9.PU_Map[0x027ff], nds.ARM9.PU_Map[0x02000]); }
        melonDS::SeamNoEdge = !getenv("SR_SEAM_EDGES");   // Addendum 122: the 3D screen edges are seams between workers (Super Sonic's line at the view centre)
        if (getenv("SR_BMOBJLOG") && i % 60 == 0) { fprintf(stderr, "BMOBJ f%d px %u\n", i, melonDS::TraceOracle::BitmapObjPx); melonDS::TraceOracle::BitmapObjPx = 0; }
        static char colTag[8] = {0}; static bool colView = false; static bool colSuper = false; static bool colBossNow = false;
        if (isColors) if (u32 req = (cheats >> 16) & 0xFFF) {   // Addendum 90: Colors level select: reboot with a blank save, replay the new-game menu path
            // (Start/A to the file screen, Right + A = skip the tutorial, A) while holding the selected stage u16 0x02120750 (copied to the stage index
            // 0x02120124 by 0x02018140 when the stage loads). Indices: load list table 0x020F53BC (0 = Tropical Resort 1 ... 20 = final boss).
            u32 st_ = (req & 0x7FF) - 1; u32 sl = nds.GetNDSSaveLength();
            const u8* sd_ = nds.GetNDSSave(); const bool real_ = sd_ && sl >= 10 && !memcmp(sd_, "sonic_2010", 10) && !getenv("SR_COL_BLANKLS");   // Addendum 104: a real save
            if (sl && !real_) { std::vector<u8> blank(sl, 0xFF); nds.SetNDSSave(blank.data(), sl); }                    // (unlocks, emeralds) is kept: its menu path instead
            saveDisabled = true; nds.Reset(); nds.SetupDirectBoot(argv[1]); nds.Start();
            // Addendum 119: the zone code overlay is chosen by the world map's zone-load scene (scenes 3-14: overlays 0,1,2..7; boss scenes
            // 0x1d-0x24: 0,8,9..16; table 0x020F6368, 0x38 bytes per scene, overlay ids at +0x28), not by the stage index we hold. When the map
            // cursor was on another zone (user saves), the stage ran with the other zone's code: object create functions pointed into foreign
            // code -> data abort (Sweet Mountain with Tropical Resort's overlay 2: frozen picture, distorted BG). During the jump every zone-load
            // scene loads the target stage's overlay; restored afterwards.
            static u8 colOvTab_[0x38 * 0x22]; bool colOvSaved_ = false; static const bool colOvOff_ = getenv("SR_COL_NOOVLFIX") != nullptr;
            auto colTagOf_ = [&](u32 si, char* out) { memset(out, 0, 8); auto rd_ = [&](u32 a) -> u32 { return *(u32*)(nds.MainRAM + (mo9(a) & ~3u)); };
                u32 Ls = rd_(JA(0x020F53BC) + 8 * si), n = rd_(JA(0x020F53C0) + 8 * si); if (si >= 64 || Ls < 0x02000000 || Ls >= 0x02400000 || n >= 40) return;
                for (u32 k = 0; k < n; k++) { u32 np = rd_(Ls + 16 * k); if (np < 0x02000000 || np >= 0x02400000) continue; const char* nm = (const char*)nds.MainRAM + (np - 0x02000000);
                    if (!strncmp(nm, "/narc/", 6)) { const char* u = strstr(nm, "_map.narc"); if (u && u - nm - 6 > 0 && u - nm - 6 <= 7) { memcpy(out, nm + 6, u - nm - 6); return; } } } };
            auto colPatch_ = [&]() { if (colOvOff_) return; char tg_[8]; colTagOf_(st_, tg_);
                if (tg_[0] != 'z' && strncmp(tg_, "exboss", 6)) return;   // missions: unchanged
                const bool boss_ = strstr(tg_, "boss") != nullptr; int zone_ = tg_[0] == 'z' ? (tg_[1] == 't' ? std::max(1, tg_[2] - '0' - 1) : tg_[1] - '0') : 8; if (zone_ < 1 || zone_ > 8) return;   // tutorials ztN: overlay max(2, N) = zone max(1, N - 1)'s act scene (measured; Addendum 120: zt7 crashed with the map on another zone)
                const int ov_ = boss_ ? 8 + zone_ : (zone_ > 6 ? 6 : zone_) + 1; const u32 T_ = JA(0x020F6368);
                if (*(s32*)(nds.MainRAM + (T_ + 0x38 * 3 + 0x28 - 0x02000000)) != 0 || *(s32*)(nds.MainRAM + (T_ + 0x38 * 3 + 0x2C - 0x02000000)) != 1) return;   // table not there (yet)
                const u32 src_ = boss_ ? (tg_[0] == 'z' ? 0x1c + zone_ : 0x24) : 2 + (zone_ > 6 ? 6 : zone_);   // the target's own zone-load scene
                static u8 desc_[0x38]; memcpy(desc_, nds.MainRAM + (T_ + 0x38 * src_ - 0x02000000), 0x38);
                if (!colOvSaved_) memcpy(colOvTab_, nds.MainRAM + (T_ + 0x38 * 3 - 0x02000000), 0x38 * 0x22);   // scenes 3..0x24
                for (u32 s = 3; s <= 0x24; s++) if (s <= 14 || s >= 0x1d) memcpy(nds.MainRAM + (T_ + 0x38 * s - 0x02000000), colOvSaved_ ? desc_ : (const u8*)(nds.MainRAM + (T_ + 0x38 * src_ - 0x02000000)), 0x38);   // whole entry: overlays, next scene (Terminal Velocity boss: 0x10), heap size
                colOvSaved_ = true; };
            if (real_) for (int j = 0; j < 2280; j++) {   // title -> Play Game -> world map -> act card -> stage: Start / A alternately every 60 frames
                u32 m = 0xFFF;
                if (j >= 1200 && j < 2220 && (j - 1200) % 60 < 6) m &= ~(1u << (((j - 1200) / 60) % 2 ? 0 : 3));
                if (j >= 1600) *(u16*)(nds.MainRAM + (JA(0x02120750) - 0x02000000)) = (u16)st_;
                nds.SetKeyMask(m); colPatch_(); jitSync_(nds); nds.RunFrame(); }
            if (real_) for (int j = 0; j < 3600 && *(u32*)(nds.MainRAM + (JA(0x0212089C) - 0x02000000)) == 0; j++) {   /* until the level timer runs (stages and boss arenas) */   // a cutscene before the stage (Terminal Velocity with a cleared save): Start skips
                *(u16*)(nds.MainRAM + (JA(0x02120750) - 0x02000000)) = (u16)st_;
                nds.SetKeyMask(j % 60 < 6 ? (0xFFF & ~8u) : 0xFFF); colPatch_(); jitSync_(nds); nds.RunFrame(); }
            else for (int j = 0; j < 2160; j++) {
                u32 m = 0xFFF;
                if (j >= 1200 && j < 1850 && (j - 1200) % 40 < 6) m &= ~(1u << (((j - 1200) / 40) % 2 ? 0 : 3));   // Start / A alternately
                if (j >= 1960 && j < 1966) m &= ~(1u << 4);                                                       // Right ("No" to the tutorial)
                if ((j >= 1976 && j < 1982) || (j >= 2100 && j < 2106)) m &= ~1u;                                  // A
                if (j >= 1900) *(u16*)(nds.MainRAM + (JA(0x02120750) - 0x02000000)) = (u16)st_;
                nds.SetKeyMask(m); colPatch_(); jitSync_(nds); nds.RunFrame(); }
            if (colOvSaved_) memcpy(nds.MainRAM + (JA(0x020F6368) + 0x38 * 3 - 0x02000000), colOvTab_, 0x38 * 0x22);
            fprintf(stderr, "Colors level select: stage %u%s\n", st_, colOvSaved_ ? " (zone overlay pinned)" : ""); cheats &= ~(0xFFFu << 16);
        }
        if (isColors) {   // Addendum 90: Sonic Colors DS. Stage index u16 0x02120124 -> load list table 0x020F53BC (8 bytes: list, count; 16-byte entries, name first);
            // tag = the list's "/narc/<name>_map.narc". Sprite camera block 0x02163EC4 (+0x2C/+0x30 engine A X/Y, +0x34/+0x38 engine B; 20.12) is read by the
            // sprite projector 0x02142724 (loop r8 = engine): r2 = camera X at 0x02142740, r0 = camera Y at 0x02142744: we SET them to the view there
            // (the block is also read by game logic: visibility test 0x02143FEC; never change it). 3D (engine A only): screen-space shift, as SRA.
            auto rdC = [&](u32 a) -> s32 { return *(s32*)(nds.MainRAM + (mo9(a) & ~3u)); };   /* m191: extended RAM too */
            { u32 si = *(u16*)(nds.MainRAM + (JA(0x02120124) - 0x02000000)); memset(colTag, 0, 8);
              u32 L = si < 64 ? (u32)rdC(JA(0x020F53BC) + 8 * si) : 0, n = si < 64 ? (u32)rdC(JA(0x020F53C0) + 8 * si) : 0;
              if (L >= 0x02000000 && L < 0x02400000 && n < 40) for (u32 k = 0; k < n; k++) { u32 np = (u32)rdC(L + 16 * k); if (np < 0x02000000 || np >= 0x02400000) continue;
                  const char* nm = (const char*)nds.MainRAM + (np - 0x02000000); if (!strncmp(nm, "/narc/", 6)) { const char* u = strstr(nm, "_map.narc"); if (u && u - nm - 6 > 0 && u - nm - 6 <= 7) { memcpy(colTag, nm + 6, u - nm - 6); break; } } } }
            { static bool pr_ = false; if (!pr_ && *(u32*)(nds.MainRAM + (0x020127EC - 0x02000000)) != 0) { pr_ = true; if (*(u32*)(nds.MainRAM + (0x020127EC - 0x02000000)) == 0x1C54) { gColPa = 340; fprintf(stderr, "Colors: zoom-out patched ROM (not supported: use the original game)\n"); } } melonDS::TraceOracle::ArtWW = gColPa; }   // m316: one stage scale for stages, arenas and menus, from the ROM itself (0x020127EC: 0x1555 original, 0x1C54 patch)
            { static const int fp_ = getenv("SR_COL_PA") ? atoi(getenv("SR_COL_PA")) : 0; const auto& GA_ = nds.GPU.GPU2D_A; s32 np_ = fp_;
              if (!fp_ && colStageTag(colTag) && (GA_.DispCnt & 7) == 5 && (GA_.DispCnt & 0xC00)) np_ = GA_.BGRotA[(GA_.DispCnt & 0x400) ? 0 : 1];
              if ((np_ == 340 || np_ == 256) && np_ != gColPa) { gColPa = np_; fprintf(stderr, "Colors stage scale: pa %d (%s)\n", gColPa, np_ == 256 ? "original game, 1:1" : "zoom-out patch, 340 px in 256"); } }
            static const s32 Dp = getenv("SR_CLIPX") ? atoi(getenv("SR_CLIPX")) : 0; static const int aH = getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0;
            static const s32 cOFF = (s32)0x80000000; const u32 CB = JA(0x02163EC4);
            bool camOK = rdC(CB) == 0x1000;   // zoom field 1.0: the block is live
            bool on = vx != cOFF && vy != cOFF && colStageTag(colTag) && camOK && (nds.GPU.GPU2D_A.DispCnt & 7) == 5; colView = on; colBossNow = !on && getenv("SR_COL_BOSSWIDE") && strstr(std::string(colTag, strnlen(colTag, 8)).c_str(), "boss") && (nds.GPU.GPU2D_A.DispCnt & 0x8) == 0x8;   // Addendum 108 (test): Colors boss arena, 3D on
            { static const int wbw_ = getenv("SR_WIDEBOSS_W") ? atoi(getenv("SR_WIDEBOSS_W")) : 684;   // m308: 'Widescreen bosses' (F2, cheat bit 128): the arena screens at 16:9 stacked width
              melonDS::TraceOracle::ArtWBoss = ((cheats & 128) && strstr(std::string(colTag, strnlen(colTag, 8)).c_str(), "boss")) ? wbw_ : gColPa; }
            { static const bool mp_ = getenv("SR_COL_MENU_UNSQ") != nullptr;   /* m310: test switch only (menus stay the DS screens: user) */ melonDS::TraceOracle::ArtPlainReq = mp_ && !on; melonDS::TraceOracle::ArtBossTag = strstr(std::string(colTag, strnlen(colTag, 8)).c_str(), "boss") != nullptr; }   // (boss arenas keep m307's art layout)   // m310: outside the stage view (menus, results, cut-scenes, title): plain sprites stay at their DS place in the art pass
            s32 yA = vy + 192 * aH, yB = vy + 192 * (1 - aH);
            using namespace melonDS::TraceOracle;
            // (Addendum 98: tried keeping the player's own sprite struct P+0x4BC on the DS camera (hook flag 0x8000, HookSkipR4): no effect on the Asteroid Coaster 2 desync; not used)
            static const bool nsp_ = getenv("SR_COL_NOSPR") != nullptr; if (nsp_) on = false;   // debug: no sprite camera hooks
            // Addendum 118: the hooked PCs 0x02142740/44 and 0x02143F40 lie in overlay memory: outside the stage overlay other code (or data) sits
            // there, and a register hook firing in foreign code corrupts it (user freezes: data abort at a stage start, BG distorted, music on).
            // Hooks only while the expected instructions are in place.
            const bool sprCode_ = rdC(JA(0x02142740)) == (s32)0x01a06642 && rdC(JA(0x02142744)) == (s32)0x01a07640 && rdC(JA(0x02142724)) == (s32)0xe5950028 && rdC(JA(0x02142738)) == (s32)0x0590202c && rdC(JA(0x0214273C)) == (s32)0x05900030;
            const bool visCode_ = rdC(JA(0x02143F40)) == (s32)0xe92d47f0 && rdC(JA(0x02143F44)) == (s32)0xe59f41f0 && rdC(JA(0x02143F48)) == (s32)0xe59dc020 && rdC(0x02028D08) == (s32)0xe5903004;
            static const bool ng_ = getenv("SR_COL_NOGUARD") != nullptr;   // test: the old unguarded hooks
            if (!sprCode_ && !ng_) on = false;
            { static int gl_ = 0; if (colStageTag(colTag) && (!sprCode_ || !visCode_) && gl_ < 20) { gl_++; fprintf(stderr, "COLGUARD f%d tag %.8s spr %d vis %d words %08x %08x\n", i, colTag, (int)sprCode_, (int)visCode_, (u32)rdC(JA(0x02143F40)), (u32)rdC(JA(0x02142740))); } }
            SetHookDeltaAtCond(JA(0x02142740), 0x4202, on && !getenv("SR_COL_NOX") ? vx * 4096 : cOFF, 1); SetHookDeltaAtCond(JA(0x02142744), 0x4200, on && !getenv("SR_COL_NOY") ? yA * 4096 : cOFF, 1);
            SetHookDeltaAtCond(JA(0x02142740), 0x4202, on && !getenv("SR_COL_NOX") ? vx * 4096 : cOFF, 2); SetHookDeltaAtCond(JA(0x02142744), 0x4200, on && !getenv("SR_COL_NOY") ? yB * 4096 : cOFF, 2);
            { static const bool p2_ = (getenv("SR_P2") && Dp == 0 && aH == 0) || getenv("SR_P2_LOGONLY"); gP2LogOnly = getenv("SR_P2_LOGONLY") != nullptr; static const s32 p2ox_ = getenv("SR_P2_OX") ? atoi(getenv("SR_P2_OX")) : 213;   // Phase 2: one sprite pass for the view (centre cameras)
              if (p2_) { static bool reg_ = false; if (!reg_) { reg_ = true; gP2N = &nds; if (getenv("SR_P2_W")) gP2W = atoi(getenv("SR_P2_W")); if (getenv("SR_P2_H")) gP2H = atoi(getenv("SR_P2_H")); p2Profile("BXS"); }
                { static bool glh_ = false; if (!glh_ && !getenv("SR_COL_SUPER_GLIDERRINGS")) { glh_ = true; gColN = &nds; melonDS::TraceOracle::SetPcCallback(JA(0x02147558), colGlHit); } }
                { static bool flh_ = false; if (!flh_) { flh_ = true; gColN = &nds; melonDS::TraceOracle::SetPcCallback(JA(0x021860dc), colFlwMgr); } }   // m253 flower group managers
                vpFix15(nds);   // m275
                gP2On = on; gP2XL = p2ox_; { static bool vpc_ = false; if (!vpc_) vpc_ = vpInstall(nds, VPC_COL, true, "Colors"); static bool vgc_ = false; if (!vgc_) vgc_ = vgInstall(nds, VGC_COL); } } }   // m191: Colors virtual palette slots (once its overlay with the allocator is in)
            { // Addendum 95: object range. Spawner 0x02028CF0 walks 3 layout lists (z??_eve, 256 px grid) over the top camera record's rectangle
              // (X - m .. X + 340 + m, Y - m .. Y + 464 + m; m = per-list u16, r2 at 0x02028D08); objects are kept / drawn only while the visibility
              // test 0x02143F40 (both DS screen rects, widened by r2) passes. Widen both by the same amount in every worker (lockstep holds).
              static const int sp_ = getenv("SR_COL_SPAWN") ? atoi(getenv("SR_COL_SPAWN")) : 256,   /* Addendum 119: 320 -> 256 (same engine as Rush Adventure, where a too-wide spawn margin crashed the game; 256 still reaches > 200 px past the wide view) */ vs_ = getenv("SR_COL_VIS") ? atoi(getenv("SR_COL_VIS")) : 320;
              const bool st0_ = colStageTag(colTag) && (visCode_ || getenv("SR_COL_NOGUARD")), st_ = st0_ && gMemLvl < 1, stv_ = st0_ && gMemLvl < 2;   /* Addendum 120: memory guard */ SetHookDeltaAt(0x02028D08, 2, st_ ? sp_ : 0); gColSpW = st_ ? std::max(sp_, stv_ ? vs_ : 0) : 0;   /* m253: flower managers outlive the widened spawn + visibility ranges */ SetHookDeltaAt(JA(0x02143F40), 2, stv_ ? vs_ : 0); }
            static const int hpm = getenv("SR_COL_HUDPAL") ? atoi(getenv("SR_COL_HUDPAL")) : 3;
            melonDS::TraceOracle::HudAnyPal = true; melonDS::TraceOracle::HudPalMax = colBossNow ? 15 : hpm;   /* arenas: every priority-0 sprite (as SRA) */ melonDS::TraceOracle::HideHudPal = (on || colBossNow) && (Dp != 0 || aH) && !getenv("SR_SHOW_SIDE_HUD");   // HUD = OBJ priority 0, palettes 0-3
            s32 cAx = rdC(CB + 0x2C) >> 12, cAy = rdC(CB + 0x30) >> 12;
            melonDS::BoxTestNoShift = getenv("SR_COL_BOXNOSHIFT") != nullptr;   // debug (Addendum 98): box test on the game camera; did not change the Asteroid Coaster 2 desync
            if (getenv("SR_COL_NO3D")) on = false;
            const bool colCard_ = rdC(JA(0x021200AC)) != 0 && (nds.GPU.GPU2D_A.DispCnt & 0xC00) == 0 && !getenv("SR_COL_CARD3DSHIFT");   /* m214 (user: Sonic in the wrong place for a while after the card): the flag stays set through "GO"; the card itself has BG2/BG3 off */   // m210 (user: the act title card's 3D Sonic winding up never showed): [0x021200AC] is set
            if (getenv("SR_CARDLOG")) { static int cf_ = 0; fprintf(stderr, "CARD %d %08x %08x %08x %d A%08x B%08x mb%04x %04x\n", cf_++, rdC(JA(0x021200AC)), rdC(JA(0x021200A8)), rdC(JA(0x021200B0)), (int)on, nds.GPU.GPU2D_A.DispCnt, nds.GPU.GPU2D_B.DispCnt, (unsigned)nds.GPU.MasterBrightnessA, (unsigned)nds.GPU.MasterBrightnessB); }
            // while the "Area / Act / Are you ready" card runs (the stage below already has DISPCNT mode 5, so the 3D view shift was on and moved the
            // card's 3D Sonic out of the DS screen). No 3D shift while it is set.
            { static const bool lcb_ = !getenv("SR_3D_NOLISTCB"); const s32 dy_ = aH ? 0 : (getenv("SR_DBG3DY") ? atoi(getenv("SR_DBG3DY")) : 0);
              if (lcb_) { g3N_ = &nds; g3Mode_ = 2; g3On_ = on && !colCard_; g3vx_ = vx; g3vy_ = yA + dy_; melonDS::ListStart3D = listStart3D_; }
              else { melonDS::Shift3DX = (on && !colCard_) ? (vx - cAx) * 256 / gColPa : 0; melonDS::Shift3DY = (on && !colCard_) ? yA - cAy + dy_ : 0; } }   // screen px: the DS shows 340 world px in 256 (affine BG pa = 340/256)
            { // Addendum 96: Colors cheats + Super. Player object P = [0x02120850]: +0x44/+0x48 position, +0x6F6 rings (s16; +0x6F8 running total; add routine
              // 0x020197EC), +0x6FA hurt timer (counts down; the sprite blinks while bit 1 is set; held at 5 = no damage, no blink). Game struct 0x02120890:
              // +0x0C level timer (u32 frames), +0x56 lives (u8). Super (Sonic only, as Rush/SRA): A then B within 45 frames, 50 rings, Super Forms or
              // Unlock Emeralds cheat; hurt timer held, 1 ring per second, ends at 0 rings, on a lives drop, a stage change or the goal (timer stops while moving).
              u32 P = (u32)rdC(JA(0x02120850)); bool pOK = inRam9(P) && /* m191: the object heap can be in extended RAM */  (colStageTag(colTag) || colTag[0] == 'e') && ((nds.GPU.GPU2D_A.DispCnt & 7) == 5 || strstr(colTag, "boss"));   // stages and boss arenas
              { static FILE* pl_ = srDevEnv("SR_COL_PLOG") ? fopen(srDevEnv("SR_COL_PLOG"), "wb") : nullptr; if (pl_ && pOK) { u8 z_[0x800]; for (u32 k_ = 0; k_ < 0x800; k_ += 4) *(u32*)(z_ + k_) = (u32)rdC(P + k_); const u32 h_[4] = {(u32)i, P, (u32)rdC(JA(0x0212089C)), (u32)nds.ARM9ClockShift}; fwrite(h_, 4, 4, pl_); fwrite(z_, 1, 0x800, pl_); fflush(pl_); } }   // debug (m316): the player object per frame
              { static const char* vv_ = srDevEnv("SR_COL_VEL"); if (vv_ && pOK) for (const char* p_ = vv_; p_ && *p_; ) { int f_; unsigned o_, v_; if (sscanf(p_, "%d:%x:%x", &f_, &o_, &v_) == 3 && f_ == i) *(u32*)(nds.MainRAM + (mo9(P + o_) & ~3u)) = v_; p_ = strchr(p_, ','); if (p_) p_++; } }
              { static const char* tp_ = getenv("SR_COL_TP"); if (tp_ && pOK) for (const char* p_ = tp_; p_ && *p_; ) { int f_, x_, y_; if (sscanf(p_, "%d:%d:%d", &f_, &x_, &y_) == 3 && f_ == i) { *(s32*)(nds.MainRAM + (mo9(P + 0x44) & ~3u)) = x_ << 12; *(s32*)(nds.MainRAM + (mo9(P + 0x48) & ~3u)) = y_ << 12; fprintf(stderr, "COL teleport f%d to %d,%d\n", i, x_, y_); } p_ = strchr(p_, ','); if (p_) p_++; } }   // m194 test helper: SR_COL_TP=frame:x:y,...
              if (pOK) { const s32 pwx_ = rdC(P + 0x44) >> 12, pwy_ = rdC(P + 0x48) >> 12; gPlyE[0] = pwx_ - vx + 183; gPlyE[1] = pwy_ - vy - 16; gPlyOK = vx != (s32)0x80000000 && vy != (s32)0x80000000; } else gPlyOK = false;   // m214: the player on the DS screen (sprite space)
              if (pOK && !strstr(colTag, "boss") && !getenv("SR_COL_STAGEGATE_OFF")) {   // m270 (user: random Colors zone 2 act 2 freezes with all cheats, rocket wisp; the
                  // m230 cause, cheats writing into a freed / reused player block, was only guarded in boss arenas): in stages too P must be the live player -
                  // a used heap block ('UD' at P-0x10, 0x700..0x4000 bytes) whose +0xFC holds the player's routine 0x0201BE24 - before any cheat / Super write.
                  const u32 b_ = P - 0x10; const bool hd_ = *(u16*)(nds.MainRAM + mo9(b_)) == 0x5544; const u32 sz_ = hd_ ? (u32)rdC(b_ + 4) : 0u;
                  const bool ok_ = hd_ && sz_ >= 0x700 && sz_ < 0x4000 && (u32)rdC(P + 0xFC) == 0x0201BE24u;
                  if (!ok_ && getenv("SR_COL_STALEFR")) fprintf(stderr, "COLSTALEFR f%d P %08x hdr %04x size %x\n", i, P, *(u16*)(nds.MainRAM + mo9(b_)), (u32)rdC(b_ + 4));
                  if (!ok_) { static int ns_ = 0; static u32 lp_ = 0; if ((getenv("SR_COL_STALELOG") || ns_ < 3) && P != lp_) { ns_++; lp_ = P; fprintf(stderr, "COLSTALE f%d tag %.8s P %08x hdr %d size %x +FC %08x (cheats / Super writes skipped)\n", i, colTag, P, (int)hd_, sz_, (u32)rdC(P + 0xFC)); } }
                  pOK = ok_; }
              if (pOK && strstr(colTag, "boss") && !getenv("SR_COL_NOLIVEGATE")) {   // m230 (user: Colors boss via Level Select + cheats + Super, white freeze after the results): in boss arenas pOK
                  // held on the boss tag alone, so after the boss the cheats kept writing into the freed player object (Unlimited Boost +0x654 = 4800 every
                  // frame: heap corrupted -> the post-results scene never loaded). Now only a used heap block at P ('UD' header at P-0x10, player size) while
                  // the level timer runs (or the game is paused with the same block).
                  static u32 lvP_ = 0, lvSz_ = 0; const u32 b_ = P - 0x10; const bool hd_ = *(u16*)(nds.MainRAM + mo9(b_)) == 0x5544; const u32 sz_ = hd_ ? (u32)rdC(b_ + 4) : 0u;
                  const bool blk_ = hd_ && sz_ >= 0x700 && sz_ < 0x4000; const bool run_ = gTimerIdle < 120;
                  if (blk_ && run_) { lvP_ = P; lvSz_ = sz_; }
                  const bool live_ = blk_ && (run_ || (gPause && P == lvP_ && sz_ == lvSz_));
                  if (!live_ && getenv("SR_COL_SUPERDBG")) { static int nl_ = 0; if (nl_++ < 5) fprintf(stderr, "COLLIVE f%d P %08x not live (hdr %d size %x idle %d pause %d)\n", i, P, (int)hd_, sz_, gTimerIdle, (int)gPause); }
                  gColSameBlk = blk_ && P == lvP_ && sz_ == lvSz_;   // m285: the Super model stays while it is the same live block (a long boss phase)
                  pOK = live_; }
              else gColSameBlk = false;
              if (getenv("SR_PLYLOG") && pOK) fprintf(stderr, "PLY %d %d %d cam %d %d view %d %d E %d %d\n", i, rdC(P + 0x44) >> 12, rdC(P + 0x48) >> 12, cAx, cAy, vx, vy, gPlyE[0], gPlyE[1]);
              s16* rg = pOK ? (s16*)(nds.MainRAM + (P + 0x6F6 - 0x02000000)) : nullptr; u8& lives = nds.MainRAM[JA(0x021208E6) - 0x02000000];
              if (pOK && (cheats & 1)) *rg = 88;
              if (pOK && ((cheats & 2) || colSuper)) *(u16*)(nds.MainRAM + (P + 0x654 - 0x02000000)) = 4800;   // Addendum 104: boost gauge +0x654 (max 4800, Y drains 8/frame): Unlimited Boost, and held full while Super
              { const u32 XO_ = 0x44; { static const bool as_ = srDevEnv("SR_ANTISTUCK") != nullptr; static s32 bx_ = 0; static int sn_ = 0; static u32 pp_ = 0;   /* test helper (Addendum 118): no 64 px of progress right in 240 frames -> 160 px right, 96 px up */
                if (as_ && pOK) { s32& X_ = *(s32*)(nds.MainRAM + (P + XO_ - 0x02000000)); s32& Y_ = *(s32*)(nds.MainRAM + (P + XO_ + 4 - 0x02000000));
                  if (P != pp_) { pp_ = P; bx_ = X_; sn_ = 0; } else if (X_ > bx_ + (64 << 12)) { bx_ = X_; sn_ = 0; } else if (++sn_ > 240) { sn_ = 0; X_ += 160 << 12; Y_ -= 96 << 12; bx_ = X_; fprintf(stderr, "antistuck at frame %d\n", i); } } }
              }
              if (const char* tq = getenv("SR_COL_OR32"); tq && pOK) { const char* p_ = tq; while (*p_) { unsigned o_, m_; if (sscanf(p_, "%x:%x", &o_, &m_) == 2) *(u32*)(nds.MainRAM + (P + o_ - 0x02000000)) |= m_; const char* c_ = strchr(p_, ','); if (!c_) break; p_ = c_ + 1; } }   // debug (Addendum 117): OR player u32s every frame
              if (const char* p1_ = srDevEnv("SR_COL_POKE1")) { const char* q_ = p1_; int f_; unsigned a_, v_, z_; while (sscanf(q_, "%d:%x=%x:%u", &f_, &a_, &v_, &z_) == 4) { if (f_ == i) { if (z_ == 1) nds.MainRAM[mo9(a_)] = (u8)v_; else if (z_ == 2) *(u16*)(nds.MainRAM + (mo9(a_) & ~1u)) = (u16)v_; else *(u32*)(nds.MainRAM + (mo9(a_) & ~3u)) = v_; fprintf(stderr, "POKE1 f%d %08x = %x\n", i, a_, v_); } const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } }   // debug (m230): one-shot pokes frame:addr=val:size,...
              if (const char* pk_ = getenv("SR_COL_POKE"); pk_ && pOK) { const char* q_ = pk_; unsigned o_, v_; while (sscanf(q_, "%x:%x", &o_, &v_) == 2) { u32 a_ = o_ < 0x1000 ? P + o_ : o_; *(u16*)(nds.MainRAM + ((a_ - 0x02000000) & 0x3FFFFE)) = (u16)v_; const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } }   // debug: hold u16s (offset < 0x1000 = player object, else absolute)
              if (const char* wp_ = getenv("SR_COL_WATCHP"); wp_ && pOK) { static u32 wP_ = 0; if (P != wP_) { wP_ = P; unsigned o_ = 0, n_ = 4; sscanf(wp_, "%x:%x", &o_, &n_); melonDS::TraceOracle::SetWatch(P + o_, n_); fprintf(stderr, "WATCHP player %08x +%x\n", P, o_); } }   // debug (Addendum 121): write watch on the live player object
              static int keepL = -1; if ((cheats & 4) && (pOK || !getenv("SR_LIVES_OLDHOLD"))) { if (keepL >= 0 && lives < keepL) lives = (u8)keepL; if (lives <= 99) keepL = lives; } else keepL = -1;   /* m271: held through the respawn too (pOK is off then; the hold used to reset and the death cost a life) */
              static int sinceJ = 999; static bool prevA = false, prevB = false; static int drainS = 0, livesAt = -1; static char tagAt[8] = {0};
              bool aDown = !(km & 1), bDown = !(km & 2);
              if (aDown && !prevA) sinceJ = 0; else if (sinceJ < 999) sinceJ++;
              u8& em_ = nds.MainRAM[JA(0x02120900) - 0x02000000]; if (cheats & 16) em_ |= 0x7F;   // Addendum 106: Chaos Emerald bits (game struct +0x70; 0x7F with the 100% save, 0 new game)
              bool unlocked = (cheats & 8) || ((em_ & 0x7F) == 0x7F);
              if (getenv("SR_COL_SUPERDBG") && i % 120 == 0) fprintf(stderr, "COLDBG f%d tag %.8s P %08x pOK %d disp %08x rings %d em %02x unl %d super %d\n", i, colTag, P, (int)pOK, nds.GPU.GPU2D_A.DispCnt, pOK ? *rg : -1, em_, (int)unlocked, (int)colSuper);
              const int actRun_ = gTimerIdle < 8 ? 1 : 0;   // m222 (user: froze after (gTimerIdle: frames the level timer stood; Unlimited Time counted as running)
              static const bool actAny_ = getenv("SR_COL_SUPER_ANYTIME") != nullptr;   //  turning Super on the boss results screen): Super starts only while the level timer runs (play), not on the results / clear / pause
              if (!colSuper && pOK && colTag[0] != 'e' /* m316: exboss: the game's own Super Sonic */ && unlocked && bDown && !prevB && sinceJ > 2 && sinceJ <= 45 && *rg >= 50 && (actRun_ > 0 || actAny_)) { colSuper = true; drainS = 0; livesAt = lives; memcpy(tagAt, colTag, 8); fprintf(stderr, "COLSUPER on f%d P %08x tag %s\n", i, P, colTag); }
              if (pOK && gColRingAt == P + 0x6F6) colGlRestore(); else gColRingSave = -1;   // m251: rings kept through a scatter while Super (m270: only into the live player)
              if (const char* sa_ = getenv("SR_COL_SUPERAT"); sa_ && i == atoi(sa_) && pOK) { colSuper = true; drainS = 0; livesAt = lives; memcpy(tagAt, colTag, 8); if (*rg < 80) *rg = 80; fprintf(stderr, "COLSUPER test on f%d\n", i); }   // test (m251): Super on at this frame (after a state load), rings >= 80
              if (getenv("SR_RINGLOG") && pOK) { static int lr_ = -1; static bool ls_ = false; if ((int)*rg != lr_ || colSuper != ls_) fprintf(stderr, "RINGS f%d %d super %d\n", i, (int)*rg, (int)colSuper); lr_ = *rg; ls_ = colSuper; }   // debug (m251)
              if (colSuper) {
                  static u32 tPrev = 0; static int tStill = 0, tMoved = 0; static s32 pxPrev = 0;
                  { u32 t_ = gTimer; s32 px_ = pOK ? rdC(P + 0x44) : 0;
                    if (t_ == tPrev && t_ != 0) { tStill++; if (px_ != pxPrev) tMoved++; } else { tStill = 0; tMoved = 0; } tPrev = t_; pxPrev = px_; }
                  if ((tStill >= 20 && tMoved >= 5) || (tStill >= 30 && !gPause) || !pOK || (int)lives < livesAt || memcmp(tagAt, colTag, 8) || *rg <= 0) { colSuper = false; tStill = tMoved = 0; if (pOK) { *(s16*)(nds.MainRAM + (P + 0x6FA - 0x02000000)) = 0; *(u32*)(nds.MainRAM + (P + 0x5C4 - 0x02000000)) &= ~4u; } }
                  else { *(s16*)(nds.MainRAM + (P + 0x6FA - 0x02000000)) = 5; if (getenv("SR_COL_SUPER_OLDATK")) *(u32*)(nds.MainRAM + (P + 0x5C4 - 0x02000000)) |= 4;   /* Addendum 117: +0x5C4 bit 2 = the jump's attack flag: Super Sonic destroys enemies on contact (as Rush / Rush Adventure) */ if (++drainS >= 60) { drainS = 0; if (!(cheats & 1) && *rg > 0) (*rg)--; } }
              }
              { // Addendum 121: Super Sonic attacks like a jump on every contact: at the collision pair check (0x02140b54) his attack box (P+0x5AC) gets attack
                // mask |= 2, strength >= 0x42 and his body box (P+0x56C) defence strength >= 0x42, both 'active' (attr bit 2) - the values the jump state writes
                // (0x02140080 / 0x021400a0); the pair check 0x02140b34: hit when (attack mask & ~defence mask) and attack strength >= defence strength.
                // Written as the game checks the pair, so the state code cannot clear them in between (the old +0x5C4 bit alone, between frames, did not).
                static u32 aP_ = 0; const bool atk_ = colSuper && pOK && !getenv("SR_COL_SUPER_NOATK");
                if (aP_ && gColAtkP != aP_) aP_ = 0;   // m270: the guard took the mods off inside the frame
                if (aP_ && (aP_ != P || !atk_)) { for (u32 o_ : {0x5DCu, 0x5D8u, 0x59Au, 0x5C4u, 0x584u}) melonDS::TraceOracle::SetPcMod(JA(0x02140b54), aP_ + o_, 0, 0); aP_ = 0; gColAtkP = 0; }
                if (atk_ && !aP_ && rdC(JA(0x02140b54)) == (s32)0xe92d4070) { aP_ = P; gColAtkP = P; gColN = &nds; { static bool cb_ = false; if (!cb_ && !getenv("SR_COL_ATKGUARD_OFF")) { cb_ = true; melonDS::TraceOracle::SetPcCallback(JA(0x02140b54), colAtkGuard); } } fprintf(stderr, "COLSUPER atk mods P %08x\n", P);
                    if (getenv("SR_KILLLOG")) { static bool k2_ = false; if (!k2_) { k2_ = true; melonDS::TraceOracle::SetPcCallback(JA(0x02144cb0), [](u32* R, u32) { fprintf(stderr, "KILL2 f%d obj %08x\n", gFrameI, R[0]); }); } }
                    melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P + 0x5DC, 2, 1); melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P + 0x5D8, 0x47, 2); melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P + 0x59A, 0xFF, 2);   /* attack 0x47 = the boost's strength (0x47 at 0x02022f0c); body defence 0xFF = the game's own after-hit invincibility (set with the 180-frame hurt timer) */
                    melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P + 0x5C4, 4, 3); melonDS::TraceOracle::SetPcMod(JA(0x02140b54), P + 0x584, 4, 3); } }
              gColSuperNow = colSuper && pOK;
              if (static const char* so_ = getenv("SR_COL_SUPEROFF"); so_ && i == atoi(so_)) colSuper = false;   /* m280 test: end Super at this frame */
              gOwnSuper = colTag[0] == 'e'; gSuperFlag = colSuper; { const bool mOK_ = pOK || gColSameBlk; srSuperTick(nds, i, 2, colSuper && mOK_, (colSuper && mOK_) ? srFindRO(nds, i, 2) : 0u); }   // m176: Colors: the Super Sonic model
              melonDS::SuperTex3D = colSuper && pOK && strstr(colTag, "boss") && !colView && !getenv("SR_COL_SUPER_NOTEX") && !gSraModelSwap;   // Addendum 121: boss arenas (DS screens shown as they are): Super Sonic gold in the 3D renderer
              prevA = aDown; prevB = bDown;
              { static FILE* pd_ = getenv("SR_PDUMP") ? fopen((std::string(getenv("SR_PDUMP")) + "." + std::to_string(getpid())).c_str(), "wb") : nullptr; if (pd_) { u8 z_[0x900] = {0}; if (pOK) memcpy(z_, nds.MainRAM + (P - 0x02000000), 0x800); memcpy(z_ + 0x800, nds.MainRAM + (JA(0x02120890) - 0x02000000), 0x100); fwrite(&i, 4, 1, pd_); fwrite(z_, 1, 0x900, pd_); } } }   // debug: player object + game struct per frame
            vx = vy = cOFF;
        }
        if (!isRush && !isSRA && !isColors) { vx = vy = (s32)0x80000000; cheats &= (3u << 28); }   // Addendum 66: no view camera / cheats / level select outside Sonic Rush (save states kept)
        if (u32 req = (cheats >> 16) & 0xFFF) {   // Level select (F2): reboot and replay the menu intro at full speed, selecting zone/act during the load
            int zone = (req - 1) & 15, act = ((req - 1) >> 4) & 15; u32 zw = (u32)zone | ((u32)act << 8);
            static std::map<int, std::string> intro; static bool il = false;
            if (!il) { il = true; std::ifstream s2(getenv("SR_INTRO") ? getenv("SR_INTRO") : "intro.txt"); int fr; std::string k; while (s2 >> fr) { std::getline(s2, k); intro[fr] = k; } }
            u32 sl = nds.GetNDSSaveLength();
            if (sl) { std::vector<u8> blank(sl, 0xFF); nds.SetNDSSave(blank.data(), sl); }   // fresh save: the scripted menu path assumes one
            saveDisabled = true;                                                              // never write a save after a level select (protects the real save)
            nds.Reset(); nds.SetupDirectBoot(argv[1]); nds.Start();
            auto bit2 = [](char c) -> int { switch (c) { case 'A': return 0; case 'B': return 1; case 's': return 2; case 'S': return 3; case 'r': return 4; case 'l': return 5; case 'U': return 6; case 'D': return 7; case 'R': return 8; case 'L': return 9; case 'x': return 10; case 'y': return 11; } return -1; };
            std::string cur;
            static const int lsN_ = getenv("SR_LS_FRAMES") ? atoi(getenv("SR_LS_FRAMES")) : 960;   // test: stop the scripted menu path early (Rush 1 act intro visible)
            for (int j = 0; j < lsN_; j++) {
                if (intro.count(j)) cur = intro[j]; u32 m = 0xFFF; for (char c : cur) { int b = bit2(c); if (b >= 0) m &= ~(1u << b); }
                if (j >= 803 && j <= 891) *(u32*)(nds.MainRAM + (0x022C457C - 0x02000000)) = zw;
                if (j >= 803 && j <= 891) nds.MainRAM[0x022C4560 - 0x02000000] = (u8)((req >> 11) & 1);   // character: 0 Sonic, 1 Blaze (Addendum 45)
                nds.SetKeyMask(m); jitSync_(nds); nds.RunFrame();
            }
            fprintf(stderr, "level select: zone %d act %d\n", zone + 1, act + 1);
        }
        if (tc & 0x200000) { std::string fn_ = std::string(getenv("SR_RESYNC_FILE") ? getenv("SR_RESYNC_FILE") : "resync.mst"); std::ifstream f_(fn_, std::ios::binary); std::vector<u8> b_((std::istreambuf_iterator<char>(f_)), {});   // Addendum 126: load the centre worker's
            if (!b_.empty()) { Savestate st_(b_.data(), (u32)b_.size(), false); bool ok_ = nds.DoSavestate(&st_); fprintf(stderr, "RESYNC loaded f%d %s\n", i, ok_ ? "ok" : "FAILED"); } }   // state saved after the previous frame (this worker had diverged)
        rsSave_ = (tc & 0x100000) != 0; tc &= 0x1FFFF;
        if (cheats & (3u << 28)) {   // save states (Addendum 38): bit 28 = save, bit 29 = load; one file per worker, so lockstep holds after a load
            std::string fn = std::string(getenv("SR_STATE_DIR") ? getenv("SR_STATE_DIR") : ".") + "/" + (getenv("SR_STATE_NAME") ? getenv("SR_STATE_NAME") : "quick") + ".mst";   // one file: every worker runs the same game, only the draw hooks differ
            if ((cheats & (1u << 28)) && getenv("SR_STATE_TAG") && !strcmp(getenv("SR_STATE_TAG"), "1") && gSuperOn && !getenv("SR_SUPER_SAVEASIS")) { gSuperStrip = 1; gSuperSaveFn = fn; gSuperStripAt = i; }   // m223: written at the end of this frame (stock model)
            else if ((cheats & (1u << 28)) && getenv("SR_STATE_TAG") && !strcmp(getenv("SR_STATE_TAG"), "1")) { Savestate st; nds.DoSavestate(&st); if (!st.Error) { std::ofstream o(fn, std::ios::binary); o.write((const char*)st.Buffer(), st.Length()); fprintf(stderr, "state saved: %s (%u bytes)\n", fn.c_str(), st.Length()); } }
            if (cheats & (1u << 29)) { std::ifstream f2(fn, std::ios::binary); std::vector<u8> b((std::istreambuf_iterator<char>(f2)), {});
                if (!b.empty()) { Savestate st(b.data(), (u32)b.size(), false); if (nds.DoSavestate(&st)) { gR1PostLoad = true; gStateJustLoaded = true; gStateLoads++; u64 a9_ = nds.ARM9Timestamp, sy_ = nds.ARM7Timestamp; u64 d1_ = (a9_ >> 1) > sy_ ? (a9_ >> 1) - sy_ : sy_ - (a9_ >> 1), d2_ = (a9_ >> 2) > sy_ ? (a9_ >> 2) - sy_ : sy_ - (a9_ >> 2); nds.ARM9ClockShift = d2_ < d1_ ? 2 : 1;   /* Addendum 117: the state does not store the clock shift; take the one it was saved at (else a 2x state loaded at 1x froze), the switch below rescales */
                  fprintf(stderr, "state loaded: %s (ARM9 clock x%u)\n", fn.c_str(), nds.ARM9ClockShift); } else fprintf(stderr, "state load FAILED: %s\n", fn.c_str()); } }
        }
        if (tc & 0x10000) nds.TouchScreen(tc & 255, (tc >> 8) & 255); else nds.ReleaseScreen();
        if (const char* pk = getenv("SR_HOLD16R")) { unsigned a_, v_; int f0_, f1_; if (sscanf(pk, "%x:%u:%d:%d", &a_, &v_, &f0_, &f1_) == 4 && i >= f0_ && i <= f1_) *(u16*)(nds.MainRAM + (a_ - 0x02000000)) = (u16)v_; }   // debug (Addendum 90): hold a u16 over a frame range
        if (const char* pk = getenv("SR_POKES")) { int fr; unsigned a, v; const char* q = pk; while (sscanf(q, "%d:%x:%x", &fr, &a, &v) == 3) { if (fr == i) *(u32*)(nds.MainRAM + (a - 0x02000000)) = v; const char* c = strchr(q, ','); if (!c) break; q = c + 1; } }
        { static int cx = getenv("SR_CLIPX") ? atoi(getenv("SR_CLIPX")) : 0; u32 dc = nds.GPU.GPU2D_A.DispCnt;
          rushFinal = isRush && !getenv("SR_NO_RFBG") && (dc & 7) == 0 && (dc & 0x108) == 0x108 && nds.MainRAM[0x022C457D - 0x02000000] == 2 && nds.MainRAM[0x022C457C - 0x02000000] == 8;   // Addendum 117: Rush 1 final boss (zone byte 8): every worker sends its BG picture (space backdrop), shifted by D
          ::ClipXPx = ((isRush && (dc & 7) == 0 && (dc & 0x108) == 0x108 && nds.MainRAM[0x022C457D - 0x02000000] == 2) || (isSRA && sraBossNow) || (isColors && colBossNow)) ? cx : 0; melonDS::Shift2DX = ((isColors && colBossNow) || rushFinal) ? cx : 0; melonDS::Shift2DObj = !rushFinal; melonDS::TraceOracle::BGOnlyA = rushFinal; ::BackdropUnshift = isColors && colBossNow && !getenv("SR_CB_SHIFTALL");   /* Addendum 110: screen-wide backdrop quads drawn unshifted. Addendum 108: Colors boss arenas: BG / OBJ shifted with the 3D window */ }   // boss act only (Addendum 39: special stages share the display setup)   // boss mode only
        if (isRush) { // Single-screen view camera (draw only). The compositor sends, per worker, the world position of this pass's screen x = 0 (vx) and of the
          // view's top row (vy); 0x80000000 = no view (menus, bosses, intro). The sprite world->screen routine loads the camera of each engine into
          // r3 (X) / r2 (Y) at 0x0206B898 (engine A, record 1) and 0x0206B914 (engine B, record 2): we SET those registers to the view, so the top
          // engine draws view rows 0-191 and the bottom engine rows 192-383, with no inter-screen gap. Game logic keeps the real cameras.
          static const s32 OFF = (s32)0x80000000; static const s32 Dpx = getenv("SR_CLIPX") ? atoi(getenv("SR_CLIPX")) : 0;
          bool aTop = nds.PowerControl9 & 0x8000; u32 dc = nds.GPU.GPU2D_A.DispCnt; bool stage = (dc & 7) == 5;
          bool on = stage && vx != OFF && vy != OFF; viewOn = on;
          { static const int dl_ = getenv("SR_DCLOG") ? atoi(getenv("SR_DCLOG")) : 0; if (dl_ > 0 && i % dl_ == 0) fprintf(stderr, "DCLOG f%d dcA %08x dcB %08x pwr %04x vx %d vy %d on %d zone %02x %02x\n", i, dc, nds.GPU.GPU2D_B.DispCnt, nds.PowerControl9, vx, vy, (int)on, nds.MainRAM[0x022C457C - 0x02000000], nds.MainRAM[0x022C457D - 0x02000000]); }   // m267 debug
          // Which half of the view each engine draws is ours to choose (the DS swap no longer matters): SR_A_HALF=0 -> engine A top half, B bottom
          // half; 1 -> A bottom, B top. Only engine A has 3D, so the A-bottom workers supply the 3D of the lower half.
          static const int aHalf = getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0; (void)aTop;
          s32 yA = vy + 192 * aHalf, yB = vy + 192 * (1 - aHalf);
          using namespace melonDS::TraceOracle;
          static const bool noSpr = getenv("SR_NO_SPRHOOK"), no3d = getenv("SR_NO_3DHOOK");
          if (!noSpr) {
          SetHookDeltaAt(JA(0x0206b898), 0x203, on ? vx * 256 : OFF); SetHookDeltaAt(JA(0x0206b898), 0x202, on ? yA * 256 : OFF);
          SetHookDeltaAt(JA(0x0206b914), 0x203, on ? vx * 256 : OFF); SetHookDeltaAt(JA(0x0206b914), 0x202, on ? yB * 256 : OFF); }
          // m264: Rush 1 Zone 5 steam-pipe blast (overlay 0x0231A824) places its own two sprite records (obj+0x20C, engines A/B) from the real
          // per-engine cameras instead of 0x0206B768, so the column was drawn (camera A row - view) rows off its nozzle. Same view substitution here:
          // x camera at 0x0231A87C (r0), y camera at 0x0231A890 (r1; loop index r7: 0 = engine A, 1 = engine B). Only when the overlay's code is there.
          { static bool reg_ = false; gR1SteamOn = on && !noSpr && !getenv("SR_R1_STEAM_OLD"); gR1SteamV[0] = vx; gR1SteamV[1] = yA; gR1SteamV[2] = yB;
            if (!reg_ && gR1SteamOn && *(u32*)(nds.MainRAM + 0x31a87c) == 0xe0490440 && *(u32*)(nds.MainRAM + 0x31a890) == 0xe0481441) { reg_ = true; gR1SteamN = &nds;
              SetPcCallback(0x0231a87c, [](u32* R, u32) { if (gR1SteamOn && *(u32*)(gR1SteamN->MainRAM + 0x31a87c) == 0xe0490440 && *(u32*)(gR1SteamN->MainRAM + 0x31a890) == 0xe0481441) { static const bool lg_ = getenv("SR_R1_STEAMLOG"); if (lg_) fprintf(stderr, "R1STEAM f%d obj %08x k %u x %d y %d\n", gFrameI, R[4] - 0x20c, R[7], (s32)R[9], (s32)R[8]); } R[0] = (u32)(gR1SteamV[0] * 256); });
              SetPcCallback(0x0231a890, [](u32* R, u32) { if (gR1SteamOn && *(u32*)(gR1SteamN->MainRAM + 0x31a890) == 0xe0481441 && *(u32*)(gR1SteamN->MainRAM + 0x31a87c) == 0xe0490440 && R[7] < 2) R[1] = (u32)(gR1SteamV[1 + R[7]] * 256); }); } }
          { static const bool p2_ = getenv("SR_P2") && Dpx == 0 && aHalf == 0; static const s32 p2ox_ = getenv("SR_P2_OX") ? atoi(getenv("SR_P2_OX")) : 213;   // Phase 2 prototype
            if (p2_) { static bool reg_ = false; if (!reg_) { reg_ = true; gP2N = &nds; using namespace melonDS::TraceOracle;
                if (getenv("SR_P2_W")) gP2W = atoi(getenv("SR_P2_W")); if (getenv("SR_P2_H")) gP2H = atoi(getenv("SR_P2_H"));
                p2Profile("ASC"); fprintf(stderr, "P2: sprite capture on (view %dx%d, ox %d)\n", gP2W, gP2H, p2ox_); } { static bool vgr_ = false; if (!vgr_) vgr_ = vgInstall(nds, VGC_R1); }   // m191: Rush sprite graphics beyond 64 KB
              gP2On = on; gP2XL = p2ox_; } }   // m139: centre-camera scheme (the centre worker's own sprite cameras)
          // The 3D camera getter runs once per frame (after the camera update). It gets this frame's view; the compositor re-aligns the (later displayed) 3D.
          static s32 pvx = OFF, pvy = OFF; static const bool prev3 = getenv("SR_3D_PREV") != nullptr;
          s32 v3x = prev3 ? pvx : vx, v3y = prev3 ? pvy : vy; bool on3 = on && v3x != OFF && v3y != OFF;
          // Addendum 39: 3D is perspective, so the two 3D bands (main workers rows 0-191, lower workers 192-383) never meet exactly; the seam sat on
          // Sonic (view centre) and split his model. Move both bands down so the player is in the middle of the upper band: rows Off3..Off3+383
          // (rows above Off3 get no 3D; little else is 3D in stages). Same value in every worker (same game state); reported in hdr[27].
          if (on3) { u32 tg_ = rd(0x236ac60); s32 ty_ = (tg_ >= 0x02000000 && tg_ < 0x023fff00) ? rd(tg_ + 0x14) : rd(JA(0x20907d4)); s32 sy_ = (ty_ >> 8) - v3y;
                     Off3 = std::max(0, std::min(192, ((sy_ - 96) / 8) * 8)); } else Off3 = 0;
          s32 yA3 = v3y + Off3 + 192 * aHalf, yB3 = v3y + 192 * (1 - aHalf);
          if (!no3d) {
          // 3D camera getter 0x0233B330(rec r0): X = [r0+4] (ip at 0x0233B340), Y = [r0+8] (r3 at 0x0233B358); record 1 = engine A, record 2 = engine B
          // Addendum 62: one 3D camera for all workers (the view's centre screen); each worker's offset (D, band row) is a screen-space shift
          // in the 3D pipeline (melonDS::Shift3DX/Y, applied in clip space before clipping), so near objects (vine swing close-up) line up
          // across workers instead of showing perspective parallax seams. SR_3D_CAMSHIFT=1 restores the old per-worker camera.
          static const bool camShift = getenv("SR_3D_CAMSHIFT") != nullptr;
          const bool useShift3_ = on3 && !camShift;
          melonDS::TraceOracle::HideHudPal = on && (Dpx != 0 || aHalf) && !getenv("SR_SHOW_SIDE_HUD");
          melonDS::TraceOracle::SkipBitmapObj = on && !getenv("SR_KEEP_BMOBJ");   // Addendum 122: Rush 1 shows its 3D on the other screen through display capture (a bitmap sprite of the previous frame's 3D); the wide view has the 3D itself - the copy doubled the swing vines   // Addendum 63: only the centre worker draws the HUD
          { static int prevOff3_ = 0; Off3Shown = prevOff3_; prevOff3_ = Off3; }
          static const bool latch3_ = !getenv("SR_3D_NOLATCH"); melonDS::LatchShift3D = latch3_;
          melonDS::Shift3DX = useShift3_ ? Dpx : 0;
          if (latch3_) { melonDS::PendTag3D = Off3; melonDS::PendShift3DY = useShift3_ ? (Off3 + 192 * aHalf - 96) : 0; if (!useShift3_) melonDS::Shift3DY = 0; }
          else { melonDS::Tag3D = Off3; melonDS::Shift3DY = useShift3_ ? (Off3 + 192 * aHalf - 96) : 0; }
          SetHookDeltaAtCond(0x0233b340, 0xa0c, on3 ? (useShift3_ ? v3x - Dpx : v3x) * 256 : OFF, 0x0236aad8); SetHookDeltaAtCond(0x0233b358, 0xa03, on3 ? (useShift3_ ? v3y + 96 : yA3) * 256 : OFF, 0x0236aad8);
          SetHookDeltaAtCond(0x0233b340, 0xa0c, on3 ? v3x * 256 : OFF, 0x0236ab3c); SetHookDeltaAtCond(0x0233b358, 0xa03, on3 ? yB3 * 256 : OFF, 0x0236ab3c);
          }
          pvx = on ? vx : OFF; pvy = on ? vy : OFF;
          // Object spawn/visibility rectangle (0x02334EC0, camera record from 0x0233B62C): the game creates objects only within ~32 px of the DS
          // camera's 256 x 464 view, so our wider view had empty margins. Widen it (same in every worker, so lockstep holds): left -320 px,
          // right +640 px, top -240 px, bottom +240 px. r0 = left/top in px at 0x02334EE4 / 0x02334EF8; r2 = width (px) at 0x02334F0C;
          // r2 = height factor (x464/256 px) at 0x02334F28.
          { // Widened object life range (Addendum 34): spawn rectangle (0x02334EC0) and the per-object out-of-range check 0x02068E58
            // (margin r2 = object's own or 64 px; +360 px at 0x02068EB4). Without the second, objects spawned beyond the DS view were removed
            // at once. SR_NO_WIDE_SPAWN=1 restores the original ranges.
            // OFF: these widenings reduced live objects (Addendum 34)
            // m119: the game appends every object that passes the on-screen check (0x02068E58, widened by SR_RANGE_MARGIN) to a 32-slot list
            // (count byte 0x022C4DE0, slots 0x022C4DE4, append at 0x02067DB4, no capacity check). With the wider range more than 32 objects can
            // qualify (Altitude Limit act 2 spawns 10 at once), the copy loop at 0x02067CC8 then writes entries 32-33 over the next variable
            // (0x022C4EE8, the light count), the light loop runs 26616 times over the object arena and the game aborts. Clamp: with the list full
            // (index 32), reuse the last slot and keep the count at 32. Same in every worker. SR_NO_LISTCAP=1: off.
            { static const bool nocap_ = getenv("SR_NO_LISTCAP") != nullptr;
              if (!nocap_) { SetHookDeltaAtCond(JA(0x02067dc4), 12 | 0x1000, 31, 32); SetHookDeltaAtCond(JA(0x02067dc4), 2 | 0x1000, 32, 33); } }
            static const int wide = getenv("SR_WIDE_SPAWN") ? atoi(getenv("SR_WIDE_SPAWN")) : 0;   /* m36 turned this on: objects then spawned beyond the despawn range and were deleted at once (loop path switchers missing). Off again (Addendum 37) */ bool st2 = stage && wide;
            // Spawn test 0x02334A40: the stored rectangle (camera -244..+524 x) is shrunk by per-type margins (ip left, r2 right, r3 top, r0
            // bottom; e.g. 240) before comparing. Reducing them widens where objects spawn.
            static const int sp_ = getenv("SR_SPAWN_WIDEN") ? atoi(getenv("SR_SPAWN_WIDEN")) : 300;   // default 300 (m31: user-visible pop-in at 150 outweighs the z12 centre-score cost, 0.980 -> 0.971); 0 = original
            { /* per-register spawn margins: SR_SPAWN_R<n> overrides (ADDENDUM_34) */
           static int m[4] = {-1, -1, -1, -1}; static const int regs[4] = {12, 2, 3, 0};
           if (m[0] < 0) for (int i = 0; i < 4; i++) { char k[24]; snprintf(k, sizeof k, "SR_SPAWN_R%d", regs[i]); m[i] = ::getenv(k) ? atoi(::getenv(k)) : (i < 2 ? sp_ : sp_ * 2 / 3); }
           for (int i = 0; i < 4; i++) SetHookDeltaAt(0x02334a40, regs[i], stage ? -m[i] : 0); }
            static const int rng = getenv("SR_RANGE_MARGIN") ? atoi(getenv("SR_RANGE_MARGIN")) : 360;   /* default on; 0 = original */
            SetHookDeltaAt(JA(0x02068eb4), 2, stage ? rng : 0);   /* on-screen check margin (Addendum 34) */
            SetHookDeltaAt(0x02334ee4, 0, st2 ? -320 : 0); SetHookDeltaAt(0x02334ef8, 0, st2 ? -240 : 0);
            SetHookDeltaAt(0x02334f0c, 2, st2 ? 960 : 0); SetHookDeltaAt(0x02334f28, 2, st2 ? 265 : 0);
            // Addendum 36: the spawner also builds a second rectangle per object list (rings, enemies, ...): camera -/+ a per-list margin read at
            // 0x02334F64 (ldrh r1). Rings use it and spawned only ~40 px past the DS edge, popping in inside the wide view. Widen that margin too.
            { static const int lm = getenv("SR_LIST_MARGIN") ? atoi(getenv("SR_LIST_MARGIN")) : 320; static const bool la_ = getenv("SR_LIST_RINGS_ONLY") == nullptr;   /* m170 (user: objects slow to appear in Rush 1): every list spawns with the wider margin (pop-in 39-46 -> 0-3 blocks, same play path); SR_LIST_RINGS_ONLY=1: rings only (m37-m169) */ SetHookDeltaAtCond(0x02334f68, 1, stage ? lm : 0, la_ ? 0 : 0x02334b34); }   /* rings list only (r0 = that list's spawner); widening gimmicks/enemies spawned them outside their despawn range (Addendum 37) */ }
          if (isRush && i > 0) SetHookDeltaAt(0x0233b340, 12, on3 ? 0 : Dpx * 256);   // old 3D X pass offset when no view
          if (isRush && i > 0) { SetHookDeltaAt(JA(0x0206b898), 3, on ? 0 : Dpx * 256); SetHookDeltaAt(JA(0x0206b914), 3, on ? 0 : Dpx * 256);   }   // old X pass offset (bosses) when no view.
          // Addendum 36: only from the 2nd frame. TraceOracle parses the env ADD list (SR_TRACE_REGADD, same pc/reg) on the first scanline; a call
          // in frame 0 created a second entry, so in the stage view both applied and every side pass drew sprites and 3D 2*D px out (objects in
          // the side bands were really 250 px further out; real ones there were missing and popped in at the centre seam)
        }
        if (const char* hp = getenv("SR_HOLD16")) if ((nds.GPU.GPU2D_A.DispCnt & 7) == 5) { /* in-stage only */ unsigned a, v; const char* q = hp; while (sscanf(q, "%x:%x", &a, &v) == 2) { *(u16*)(nds.MainRAM + (a - 0x02000000)) = (u16)v; const char* c = strchr(q, ','); if (!c) break; q = c + 1; } }   // 16-bit values held every frame (cheats/tests)
        if (isRush) { // F2 cheats (identical in every worker). Addendum 40: player base PL = 0x020907C0 in stages; in boss arenas the player is the camera target (z13: 0x02090D40).
          const u32 tgP = rd(0x236ac60); const bool bossAct = nds.MainRAM[0x022C457D - 0x02000000] == 2; const bool tgOK = tgP >= 0x02000000 && tgP < 0x023ffc00; const u32 h68 = tgOK ? rd(tgP + 0x68) : 0;
          const u32 PL = (tgOK && h68 >= 0x02340000 && h68 < 0x02360000) ? tgP : JA(0x020907C0u);   // Addendum 49: the player is the camera target wherever it is allocated
                                                                                                // (stages 0x020907C0, z13 boss 0x02090D40, Altitude Limit 0x02092220); checked by its state routine
          // Addendum 47: write the player only when the camera really follows that structure. In Altitude Limit the camera follows the skydiving
          // object (0x02092220) and 0x020907C0+0x350 is another object's draw callback: the boost cheat's 1600 (0x640) there made the game jump to 0x640 and hang.
          const bool plOK = tgP == PL;   // otherwise (camera on something else) write nothing
          // (original comment: in every worker, so lockstep holds). Player structure addresses verified on z11 (Sonic); see ADDENDUM_29.
          u32 dc = nds.GPU.GPU2D_A.DispCnt; bool play = (dc & 7) == 5 || ((dc & 7) == 0 && (dc & 0x108) == 0x108 && nds.MainRAM[0x022C457D - 0x02000000] == 2);   /* boss act only: special stages use other memory (Addendum 39) */   // 2D stage or boss arena
          if (play && plOK && (cheats & 1)) *(u16*)(nds.MainRAM + (PL + 0x3AE - 0x02000000)) = 88;     // Unlimited Rings: counter fixed at 88
          if (play && plOK && (cheats & 2)) *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000)) = 1600;   // Unlimited Boost: tension gauge full (max 1600)
          { const bool playS = play && plOK;   // Addendum 47: never write a structure that is not the followed player
            // Super form (player structure base 0x020907C0). Activation: a jump press while airborne (u16 0x02090A96 bit 2) with >= 50 rings,
            // (Addendum 94: always 50; the Super Forms cheat only stands in for the 7 emeralds). While Super: invincibility timer held (0x02090B74 = 999, as the monitor sets it,
            // but without the monitor's music change), tension gauge full, 1 ring drained per 60 frames, revert at 0 rings.
            static bool super_ = false, prevJump = true; static int drain = 0; bool gliderLock_ = false;
            u16& rings = *(u16*)(nds.MainRAM + (PL + 0x3AE - 0x02000000)); u16& invT = *(u16*)(nds.MainRAM + (PL + 0x3B4 - 0x02000000));
            bool jumpHeld = !(km & 2); bool edge = jumpHeld && !prevJump; prevJump = jumpHeld;   // Addendum 43: DS B (keyboard X) in the air, not a second jump (no Super from a spindash)
            static int sinceJump = 999; static bool prevA = true; { bool aH = !(km & 1); sinceJump = (aH && !prevA) ? 0 : std::min(sinceJump + 1, 999); prevA = aH; }
            bool air = sinceJump <= 45 && (km & 0x80)   /* Addendum 48: input-based: a jump (A) pressed within 45 frames, Down not held (no spindash). The game's ground flags were not reliable */;
            // Emeralds (Addendum 36): the save record is mirrored in RAM at 0x022C4674 (save slot offset 0). Character records at +0x18 (Sonic)
            // and +0x70 (Blaze): byte 0 story progress, byte 2 lives, byte 3 emerald bits 0-6. Current character u8 0x022C4560 (0 Sonic, 1 Blaze).
            u8& emS = nds.MainRAM[0x022C468F - 0x02000000]; u8& emB = nds.MainRAM[0x022C46E7 - 0x02000000];
            if (cheats & 16) { emS |= 0x7F; emB |= 0x7F; }                  // Unlock Emeralds: all 7 for both; the game writes them to the save on its next save
            u8 ch = nds.MainRAM[0x022C4560 - 0x02000000];
            bool unlocked = (cheats & 8) != 0 || (((ch ? emB : emS) & 0x7F) == 0x7F);   // Super needs all 7 of the current character's emeralds (or the cheat)
            static const bool blzOld_ = getenv("SR_R1_BLAZE_ANYSUPER") != nullptr;
            { static int lg_ = 0; if (getenv("SR_SUPERLOG") && edge && air && !unlocked && lg_ < 3) { lg_++; } }
            if (getenv("SR_EMLOG") && edge) fprintf(stderr, "EMLOG f%d ch %d emS %02x emB %02x rec %02x %02x %02x %02x | %02x %02x %02x %02x\n", i, ch, emS, emB, nds.MainRAM[0x022C468C - 0x02000000], nds.MainRAM[0x022C468D - 0x02000000], nds.MainRAM[0x022C468E - 0x02000000], nds.MainRAM[0x022C468F - 0x02000000], nds.MainRAM[0x022C46E4 - 0x02000000], nds.MainRAM[0x022C46E5 - 0x02000000], nds.MainRAM[0x022C46E6 - 0x02000000], nds.MainRAM[0x022C46E7 - 0x02000000]);
            if (ch == 1 && !blzOld_) unlocked = (cheats & 8) != 0 && ((cheats & 16) != 0 || (emB & 0x7F) == 0x7F);   // m312 (user): Burning Blaze only with the Super Forms cheat AND (Unlock Emeralds, or all 7 Sol Emeralds in her save record)
            // Addendum 43: Super ends on death (lives drop, pits included) and at stage clear / boss defeat: the level timer (u32 0x022C4580, frames)
            // stops while the player still moves (a pause stops both).
            { static int pl = -1, stall = 0; static u32 pt = 0; static s32 ppx = 0, ppy = 0;
              int lv = nds.MainRAM[0x022C45A4 - 0x02000000]; u32 tm = gTimer;
              { static const char* tq_ = getenv("SR_R1_TPDY"); int f_, d_; if (tq_ && sscanf(tq_, "%d:%d", &f_, &d_) == 2 && f_ == i) *(s32*)(nds.MainRAM + (PL + 0x14 - 0x02000000)) += d_ << 12; }   // test helper (m217): move the player down d px at frame f
              { static const char* tq_ = getenv("SR_R1_SETTIMER"); int f_, v_; if (tq_ && sscanf(tq_, "%d:%d", &f_, &v_) == 2 && f_ == i) *(u32*)(nds.MainRAM + (0x022C4580 - 0x02000000)) = (u32)v_; }   // test helper (m217): level timer (frames) at frame f (time-over death at 10:00)
              s32 px_ = *(s32*)(nds.MainRAM + (PL + 0x10 - 0x02000000)), py_ = *(s32*)(nds.MainRAM + (PL + 0x14 - 0x02000000));
              if (pl >= 0 && lv < pl) super_ = false;
              stall = (playS && tm == pt && (px_ != ppx || py_ != ppy)) ? stall + 1 : 0; if (stall >= 20) super_ = false;
              { static int still = 0; still = (playS && tm == pt && tm != 0) ? still + 1 : 0; if (still >= 30 && !gPause) super_ = false; }   // Addendum 97: timer stopped without a Start pause
              { static int rv2_ = 0; const u8* M_ = nds.MainRAM;   // m305 (user: Dead Line rival fight - at the exchange after the 7th hit the colours went back but the Super model stayed):
                const bool rv_ = M_[0x022C457C - 0x02000000] == 6 && M_[0x022C457D - 0x02000000] == 2 && *(const u16*)(M_ + (0x02369AC8 - 0x02000000)) <= 1 && *(const u16*)(M_ + (0x02369ACA - 0x02000000)) >= 2;
                rv2_ = (playS && rv_ && tm == pt && tm != 0 && !getenv("SR_R1_RIVALKEEP")) ? rv2_ + 1 : 0; if (rv2_ >= 2 && super_) { super_ = false; gSuperQuiet = !getenv("SR_R1_RIVALPULSE"); if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPER off f%d: rival dialogue\n", i); } }   //  boss HP at 1 and the timer stopped: Super ends at once (no pause rule)
              pl = lv; pt = tm; ppx = px_; ppy = py_; }
            // m120: Altitude Limit (zone 6) hang gliders. Grabbing a glider switches the player handler (+0x68) to 0x0234EE38 (flight 0x0234ECCC /
            // 0x0234EC78). Held Super invincibility made the player survive a glider shot down by an enemy and float over the pit, so the act could not
            // continue. Super is now off WHILE the player is on a glider (invincibility timer cleared on the grab, no activation) and can be started
            // again after leaving it (50 rings, the usual jump + B). SR_SUPER_GLIDER=1: old behaviour.
            { static bool gPrev_ = false;
              const u8 z_ = nds.MainRAM[0x022C457C - 0x02000000];
              const bool glid_ = playS && z_ == 5 && (h68 == 0x0234ee38u || h68 == 0x0234eccc || h68 == 0x0234ec78u) && !getenv("SR_SUPER_GLIDER");
              if (glid_) { if (getenv("SR_SUPERLOG") && !gPrev_) fprintf(stderr, "SUPER glider grab f%d super=%d\n", i, (int)super_);
                  if (super_) { super_ = false; invT = 0; *(u16*)(nds.MainRAM + (PL + 0x3B6 - 0x02000000)) = 0; *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000)) = 1600; } }
              else if (getenv("SR_SUPERLOG") && gPrev_) fprintf(stderr, "SUPER glider left f%d\n", i);
              // m122: glider shot down. The terrain window of the glider section is a small strip; below it the terrain clamps to its edge tile, which
              // is solid, so a player who falls off the glider (enemy hit: handler 0x0234A288, state +0x328 == 2, +0x32C == 1) lands on an invisible
              // floor 6 px lower and the act cannot continue. Ignore terrain for that player (flag +0x58 bit 0x1000, as the game does for its own pit
              // falls) until the death handler 0x02348F58 runs, a life is lost or the act changes. SR_GLIDER_NOFALL=1: off.
              { static bool fall_ = false; static int fLv_ = -1; static u8 fZ_ = 0xFF; const int lvF_ = nds.MainRAM[0x022C45A4 - 0x02000000];
                const u32 st328_ = *(u32*)(nds.MainRAM + (PL + 0x328 - 0x02000000)), st32c_ = *(u32*)(nds.MainRAM + (PL + 0x32C - 0x02000000));
                if (!playS || z_ != fZ_ || (fLv_ >= 0 && lvF_ < fLv_) || h68 == 0x02348f58u || (h68 != 0x0234a288u && !getenv("SR_GLIDER_OLDHOLD"))) fall_ = false;   // m199 (user: Altitude Limit froze after a death): only while the player is still in the shot-down fall state; any other state (death, respawn, landing) ends it, so the flag is never written into a dying / freed / respawned player (with unlimited lives the lives test never fired)
                if (!fall_ && playS && z_ == 5 && !glid_ && gPrev_ && h68 == 0x0234a288u && st328_ == 2 && st32c_ == 1 && !getenv("SR_GLIDER_NOFALL")) {
                    fall_ = true; if (getenv("SR_SUPERLOG")) fprintf(stderr, "GLIDER shot down f%d\n", i); }
                if (fall_) { u32* fl_ = (u32*)(nds.MainRAM + (PL + 0x58 - 0x02000000)); *fl_ |= 0x1000; }
                fLv_ = lvF_; fZ_ = z_; }
              gPrev_ = glid_; gliderLock_ = glid_; }
            if (!playS) super_ = false;
            else if (!super_ && unlocked && edge && air && rings >= 50 && !gliderLock_ && (gTimerIdle < 8 || getenv("SR_COL_SUPER_ANYTIME"))) { /* m222: only while the level timer runs */ super_ = true; drain = 0; if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPER on f%d\n", i);
                // Addendum 46: only on the activating press and outside boss arenas, put the player into the spring-launch (trick) state so the game
                // plays its celebrate animation and second leap: handler +0x68 = 0x0234A288, state id +0x328 = 0x13, trick flag +0x32C bit 1.
                if (!bossAct && getenv("SR_SUPER_LEAP"))   /* Addendum 105: off by default (the forced spring state desynced the workers: z12 z42 z51 z52 z72) */ { *(u32*)(nds.MainRAM + (PL + 0x0C - 0x02000000)) = 0; *(u32*)(nds.MainRAM + (PL + 0x68 - 0x02000000)) = 0x023548A4; } }   // the game's own trick routine runs next frame
            { // Addendum 105: the held invincibility timer (+0x3B4) makes the player code flash the model white on odd frames (0x023447BC: emission 31,31,31)
              // and the held infinite-boost timer (+0x3B6) pulses it (0x02344704 / 0x02344740); the gold recolour skipped those frames (white / brown /
              // mauve Sonic). While Super, the three emission calls get colour 0 (normal). Only when the player code is at those addresses.
              const bool ok_ = super_ && playS && rd(0x02344704) == 0xebf4a039 && rd(0x02344740) == 0xebf4a02a && rd(0x023447bc) == 0xebf4a00b && !getenv("SR_SUPER_FLASH");
              for (u32 pc_ : {0x02344704u, 0x02344740u, 0x023447bcu}) for (u32 r_ = 1; r_ <= 3; r_++) melonDS::TraceOracle::SetHookDeltaAt(pc_, 0x200 | r_, ok_ ? 0 : (s32)0x80000000); }
            if (super_ && playS) {
                if (!getenv("SR_RUSH_NOINV")) invT = 999; *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000)) = 0x12C0;   // tension at the infinite-boost level (4800)
                if (!getenv("SR_RUSH_NOIB")) *(u16*)(nds.MainRAM + (PL + 0x3B6 - 0x02000000)) = 0x140;   // infinite-boost timer held: flashing red/yellow gauge (Addendum 38)
                if (++drain >= 60) { drain = 0; if (rings > 0 && !(cheats & 1)) rings--; }
                if (rings == 0) { super_ = false; invT = 0; *(u16*)(nds.MainRAM + (PL + 0x3B6 - 0x02000000)) = 0; *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000)) = 1600; } }
            // While Super, an invincibility monitor (item type 6 at the dispatcher 0x0230DAA0, r2 = type) is turned into type 5 (tension gauge,
            // harmless: the gauge is held full) so it cannot start the invincibility music or its timer. Only while Super is active.
            if (static const char* fi = getenv("SR_FORCE_ITEM"); fi) melonDS::TraceOracle::SetHookDeltaAt(0x0230daa0, 0x202, atoi(fi));   // test: every monitor gives item N
            melonDS::TraceOracle::SetHookDeltaAtCond(0x0230daa0, 0x1002, (super_ && playS && rd(0x230daa0) == 0xe352000bu) ? 3 : (s32)0x80000000, 5);   /* (Addendum 118: only with the stage code there; the world map has other code at this address) */   // Addendum 38: invincibility is item 5 (6 was the barrier); while Super it becomes item 3 (infinite boost): no music, no stars
            { static bool was = false, pend_ = false; if (was && !super_) pend_ = true; if (super_) pend_ = false;   // any exit clears the Super effects (Addendum 43)
              if (pend_ && playS && !getenv("SR_R1_SUPEREXIT_OLD")) { pend_ = false;   // m235 (user: Sonic white / mauve / orange for ~5 s after Super ended in a pit death): an exit on a frame that is not
                u16& ib_ = *(u16*)(nds.MainRAM + (PL + 0x3B6 - 0x02000000)); u16& tn_ = *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000));   //  play (death, respawn) skipped this and the
                if (invT > 0 && invT <= 999) invT = 0; if (ib_ > 0 && ib_ <= 0x140) ib_ = 0; if (tn_ == 0x12C0) tn_ = 1600;   //  held timers lived on: the game's invincibility flash and infinite-boost pulse. Done at the
                if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPER exit cleared f%d\n", i); }
              if (gR1PostLoad && playS) { gR1PostLoad = false;   // m235 (user state saved while Super, with unlimited lives Super outlives a death): loaded by a worker that is not Super,
                u16& ib_ = *(u16*)(nds.MainRAM + (PL + 0x3B6 - 0x02000000)); u16& tn_ = *(u16*)(nds.MainRAM + (PL + 0x350 - 0x02000000));   //  the held timers ran down with the game's
                if (!super_ && invT >= 900 && invT <= 999 && ib_ >= 0x100 && ib_ <= 0x140 && tn_ == 0x12C0 && !getenv("SR_R1_SUPEREXIT_OLD")) { invT = 0; ib_ = 0; tn_ = 1600;   //  flash / pulse (~5 s of white / mauve /
                    if (getenv("SR_SUPERLOG")) fprintf(stderr, "SUPER values from a saved state cleared f%d\n", i); } }   //  orange Sonic). Only Super's exact pattern (all three).   //  next play frame, only values still at Super's levels. SR_R1_SUPEREXIT_OLD=1: old
              was = super_; }
            melonDS::HideTranslucent3D = super_ && playS && !bossAct && !getenv("SR_SHOW_SUPER_SHIELD");   // Addendum 65: shield bubbles are translucent 3D; Super's model is opaque
            { // Addendum 53: shields invisible while Super. Shield effect objects (state routine +0x68 = 0x02330E60 / 0x02330848, owner +0x88 = player)
              // get their draw callback (+0x70) zeroed (the game skips drawing when it is 0) and restored when Super ends; the shield itself
              // (player+0x32C bits 28/29: protection, ring magnet) is untouched.
              static std::vector<std::pair<u32, u32>> hidden; static const bool r1old_ = getenv("SR_R1_SHIELD_OLD") != nullptr;
              { // m168 (user: the shields stay invisible while Super Sonic / Burning Blaze holds one; the ring magnet stays). The callback rule below
                // left the shield's 3D parts drawn. Now, as Rush Adventure: while Super the shield makers 0x02331058 (barrier, item 6) /
                // 0x02330AEC (magnet barrier, item 7) return at once ('bx lr', put back afterwards), existing shield objects get their own end
                // flag (+0x54 bit 2, what the object sets when the player loses the shield), and when Super ends with a shield held (player
                // +0x32C bit 28 / 29, never touched) its maker is called once from the player task: the task's 'mov r0, r4' at 0x023441D0
                // (r4 = player) becomes 'bl maker' for one frame; callbacks set r0 = r4 before and after the call. SR_SHOW_SUPER_SHIELD=1: off.
                auto ru_ = [&](u32 a_) { return (u32)rd(a_); }; if (static const char* so_ = getenv("SR_R1_SUPEROFF"); so_ && i == atoi(so_)) super_ = false;   /* test: end Super at this frame */ static bool shP_ = false, wasS_ = false, cbOn_ = false; static int csSt_ = 0; static const bool off_ = getenv("SR_SHOW_SUPER_SHIELD") != nullptr;
                const u32 MB_ = 0x02331058u, MM_ = 0x02330AECu, CS_ = 0x023441D0u;
                if (csSt_ == 1) { if (ru_(CS_) >> 24 == 0xEBu) nds.ARM9Write32(CS_, 0xe1a00004u); csSt_ = 0; }
                { static const char* gs_ = getenv("SR_R1_GIVESHIELD"); static bool gd_ = false; int gf_ = 0; unsigned gr_ = 0;   // test: "frame:routine" (0x02342F74 barrier / 0x02342F34 magnet barrier)
                  if (gs_ && !gd_ && playS && sscanf(gs_, "%d:%x", &gf_, &gr_) == 2 && i >= gf_) { gR1Call_ = gr_; gd_ = true; } }
                if (gR1Call_ && playS && csSt_ == 0 && ru_(CS_) == 0xe1a00004u && ru_(CS_ - 8) == 0xe1a00004u && ru_(CS_ + 8) == 0xe5940330u) {
                    if (!cbOn_) { cbOn_ = true; auto f_ = [](u32* R, u32) { if (gR1On_) R[0] = R[4]; }; melonDS::TraceOracle::SetPcCallback(CS_, f_); melonDS::TraceOracle::SetPcCallback(CS_ + 4, [](u32* R, u32) { if (gR1On_) { R[0] = R[4]; gR1On_ = 0; } }); }
                    gR1On_ = 1; nds.ARM9Write32(CS_, 0xEB000000u | (((gR1Call_ - (CS_ + 8)) >> 2) & 0xFFFFFFu)); csSt_ = 1;
                    if (getenv("SR_SHLOG")) fprintf(stderr, "CALLONCE f%d %08x\n", i, gR1Call_);
                    gR1Call_ = 0; }
                const bool sig_ = ru_(MB_ + 4) == 0xe24dd014u && ru_(MB_ + 8) == 0xe1a05000u && ru_(MM_ + 4) == 0xe24dd014u && ru_(MM_ + 8) == 0xe1a05000u;
                const bool want_ = super_ && playS && sig_ && !off_ && !r1old_;
                if (want_ && !shP_ && ru_(MB_) == 0xE92D4030u && ru_(MM_) == 0xE92D4030u) { nds.ARM9Write32(MB_, 0xE12FFF1Eu); nds.ARM9Write32(MM_, 0xE12FFF1Eu); shP_ = true; }
                else if (!want_ && shP_) { if (ru_(MB_) == 0xE12FFF1Eu) nds.ARM9Write32(MB_, 0xE92D4030u); if (ru_(MM_) == 0xE12FFF1Eu) nds.ARM9Write32(MM_, 0xE92D4030u); shP_ = false; }
                if (want_ && (i & 3) == 0)
                    for (u32 a = JA(0x02088000); a < JA(0x020C0000); a += 4) { u32 v = *(u32*)(nds.MainRAM + (a - 0x02000000)); if (v != 0x02330E60 && v != 0x02330848) continue;
                        u32 ob = a - 0x68; u32 own = *(u32*)(nds.MainRAM + (ob + 0x88 - 0x02000000)); if ((own >> 24) != 2) continue;
                        u32& f_ = *(u32*)(nds.MainRAM + (ob + 0x54 - 0x02000000)); if (!(f_ & 4)) { f_ |= 4; if (getenv("SR_SHLOG")) fprintf(stderr, "SHIDE f%d %08x\n", i, ob); } }
                if (wasS_ && !super_ && playS && !off_ && !r1old_ && sig_) { u32 fl_ = ru_(PL + 0x32C); if (fl_ & 0x20000000u) gR1Call_ = MM_; else if (fl_ & 0x10000000u) gR1Call_ = MB_; }
                wasS_ = super_;
                if (getenv("SR_SHLOG") && playS && i % 30 == 0) { fprintf(stderr, "SHLOG f%d sup %d PL %08x 32c %08x:", i, (int)super_, PL, ru_(PL + 0x32C));
                    for (u32 a = JA(0x02088000); a < JA(0x020C0000); a += 4) { u32 v = *(u32*)(nds.MainRAM + (a - 0x02000000)); if (v == 0x02330E60 || v == 0x02330848) fprintf(stderr, " %08x:%08x/54=%08x", a - 0x68, v, *(u32*)(nds.MainRAM + (a - 0x68 + 0x54 - 0x02000000))); }
                    fprintf(stderr, "\n"); } }
              if (super_ && playS && r1old_) {
                  for (u32 a = JA(0x02088000); a < JA(0x020C0000); a += 4) { u32 v = *(u32*)(nds.MainRAM + (a - 0x02000000)); if (v != 0x02330E60 && v != 0x02330848) continue;
                      u32 ob = a - 0x68; u32 own = *(u32*)(nds.MainRAM + (ob + 0x88 - 0x02000000)); if ((own >> 24) != 2) continue;   // Addendum 59: any player's shield (Blaze/relocated player structs failed the == PL test)
                      u32& cb = *(u32*)(nds.MainRAM + (ob + 0x70 - 0x02000000));
                      if (cb) { hidden.push_back({ob, cb}); cb = 0; } }
              } else if (!hidden.empty()) { for (auto& hb : hidden) { u32& cb = *(u32*)(nds.MainRAM + (hb.first + 0x70 - 0x02000000)); u32 v = *(u32*)(nds.MainRAM + (hb.first + 0x68 - 0x02000000)); if (!cb && (v == 0x02330E60 || v == 0x02330848)) cb = hb.second; } hidden.clear(); } }
            if (static const bool ol = getenv("SR_OWNLOG") != nullptr; ol && playS) { static int fc = 0; if (++fc % 30 == 0) {   // debug: objects owned by the player (+0x88)
                fprintf(stderr, "OWN f%d PL=%08x sup=%d:", fc, PL, (int)super_);
                for (u32 a = JA(0x02088000); a < JA(0x020B0000); a += 4) if (*(u32*)(nds.MainRAM + (a + 0x88 - 0x02000000)) == PL && a != PL) { u32 r = *(u32*)(nds.MainRAM + (a + 0x68 - 0x02000000)); u32 c = *(u32*)(nds.MainRAM + (a + 0x70 - 0x02000000)); if ((r >> 24) == 2 && (c >> 24) == 2) fprintf(stderr, " %08x:%08x/%08x", a, r, c); }
                fprintf(stderr, "\n"); } }
            { // m224 (user: Zone 8 boss electric wires / rolling bombs still hurt Super Sonic / Burning Blaze and scatter their rings). The held
              // invincibility timer only covers the hits the game checks it for; some boss attacks call the player's damage routine 0x023492F0
              // (r0 = hit box, [r0+0x18] = player, r1 = attacker; shield -> shield lost, rings -> rings scattered, else death; attacker flag 0x40:
              // death unless shielded) directly. While Super that routine returns at once ('bx lr', put back afterwards, also when an F5 state
              // carries it). Pits, crushes and time-over use other paths (lives drop -> Super ends). SR_R1_SUPERHURT=1: old behaviour.
              // Two routines: 0x023492F0 (hit by an object; boss objects call it directly, without the timer checks) and 0x0234E984 (a
              // hit box callback of the same kind). Both are made to return at once.
              struct DR_ { u32 a, op, s1, s2, s3; }; static const DR_ dr_[2] = { {0x023492F0u, 0xE92D4070u, 0xe5904018u, 0xe1a06001u, 0xe2840c03u}, {0x0234E984u, 0xE92D4030u, 0xe24dd004u, 0xe5904018u, 0xe1a05001u} };
              static bool dP_[2] = {false, false}; static const bool dOff_ = getenv("SR_R1_SUPERHURT") != nullptr;
              for (int k_ = 0; k_ < 2; k_++) { const DR_& D_ = dr_[k_];
                const bool dSig_ = rd(D_.a + 4) == D_.s1 && rd(D_.a + 8) == D_.s2 && rd(D_.a + 12) == D_.s3;
                const bool dWant_ = super_ && playS && dSig_ && !dOff_;
                if (dWant_ && !dP_[k_] && rd(D_.a) == D_.op) { nds.ARM9Write32(D_.a, 0xE12FFF1Eu); dP_[k_] = true; }
                else if (!dWant_ && (dP_[k_] || (dSig_ && rd(D_.a) == 0xE12FFF1Eu))) { if (dSig_ && rd(D_.a) == 0xE12FFF1Eu) nds.ARM9Write32(D_.a, D_.op); dP_[k_] = false; } }
              const u32 DA_ = 0x023492F0u; (void)DA_;
              if (static bool cb_ = false; !cb_ && getenv("SR_R1_HURTLOG")) { cb_ = true; for (u32 pc_ : {0x0235AEA8u, 0x0234915Cu, 0x023491F8u, 0x02349038u, 0x0234E984u}) melonDS::TraceOracle::SetPcCallback(pc_, [](u32* R, u32 pc) { fprintf(stderr, "HURTX f%d pc %08x r0 %08x r1 %08x lr %08x\n", gFrameI, pc, R[0], R[1], R[14]); }); melonDS::TraceOracle::SetPcCallback(DA_, [](u32* R, u32) { fprintf(stderr, "HURT f%d hitbox %08x attacker %08x\n", gFrameI, R[0], R[1]); }); } }
            if (getenv("SR_R1_PLLOG")) fprintf(stderr, "PLLOG f%d PL %08x tg %08x plOK %d play %d rings %u invT %u h68 %08x st %08x/%08x super %d dmg %08x %08x\n", i, PL, tgP, (int)plOK, (int)play, (unsigned)rings, (unsigned)invT, h68, rd(PL + 0x328), rd(PL + 0x32C), (int)super_, rd(0x023492F0), rd(0x0234E984));   // debug (m224)
            superOn = super_; }
          if (!isSRA && !isColors) { gSuperFlag = superOn; } if (!isSRA && !isColors) srSuperTick(nds, i, 1, superOn, superOn ? srFindRO(nds, i, 1) : 0u);   // m176: Rush: Super Sonic / Burning Blaze models
          { static const char* tp_ = srDevEnv("SR_R1_TP"); if (tp_) for (const char* q_ = tp_; q_ && *q_; ) { int f_, x_, y_; if (sscanf(q_, "%d:%d:%d", &f_, &x_, &y_) == 3 && f_ == i) { for (u32 b : {JA(0x20907d0u), JA(0x20907dcu), JA(0x2090b54u), JA(0x2090b60u)}) { *(s32*)(nds.MainRAM + (b - 0x02000000)) = x_ * 256; *(s32*)(nds.MainRAM + (b + 4 - 0x02000000)) = y_ * 256; } fprintf(stderr, "R1 teleport f%d to %d,%d\n", i, x_, y_); } q_ = strchr(q_, ','); if (q_) q_++; } }   // m267 test helper: SR_R1_TP=frame:x:y,...
          { // Test helper (SR_ANTISTUCK): if Sonic's X has not advanced 64 px in 180 frames, move him 160 px right and 120 px up (all 4 position copies)
            static const bool as = srDevEnv("SR_ANTISTUCK") != nullptr; static s32 bestX = 0; static int since = 0;
            if (as && play) { s32 x = rd(JA(0x2090b60));
                if (x > bestX + 64 * 256) { bestX = x; since = 0; } else if (++since > 180) { since = 0; s32 y = rd(JA(0x2090b64));
                    for (u32 b : {JA(0x20907d0u), JA(0x20907dcu), JA(0x2090b54u), JA(0x2090b60u)}) { *(s32*)(nds.MainRAM + (b - 0x02000000)) = x + 160 * 256; *(s32*)(nds.MainRAM + (b + 4 - 0x02000000)) = y - 120 * 256; }
                    bestX = x + 160 * 256; fprintf(stderr, "antistuck at frame %d\n", i); } } }
          { static const int pl_ = getenv("SR_R1_POSLOG") ? atoi(getenv("SR_R1_POSLOG")) : 0; if (pl_ > 0 && i % pl_ == 0) fprintf(stderr, "POS f%d play %d tg %d %d cam %d %d\n", i, (int)play, [&]{ u32 t_ = rd(0x236ac60); return (t_ >= 0x02000000 && t_ < 0x023fff00) ? (s32)rd(t_ + 0x10) / 256 : 0; }(), [&]{ u32 t_ = rd(0x236ac60); return (t_ >= 0x02000000 && t_ < 0x023fff00) ? (s32)rd(t_ + 0x14) / 256 : 0; }(), rd(0x236aadc) / 256, rd(0x236aae0) / 256); }   // debug (m233): Rush player world px every N frames
          { // m233 test helper (SR_R1_NOFALL=lo-hi,lo-hi,...: world x ranges), the camera-target player (tg+0x10/+0x14) sinking 100 px below where it last stood level for 8 frames is held at that height (keeps moving right over pits)
            static const char* nfs_ = srDevEnv("SR_R1_NOFALL"); const int nf_ = nfs_ ? 0 : -1; static s32 sx_ = 0, sy_ = 0, py_ = 0; static int lv_ = 0; static u32 st_ = 0; static bool have_ = false; static s32 lastx_ = -1;
            const u32 t_ = rd(0x236ac60);
            if (nf_ >= 0 && play && t_ >= 0x02000000 && t_ < 0x023fff00) { s32 x_ = rd(t_ + 0x10), y_ = rd(t_ + 0x14); bool in_ = false; for (const char* q_ = nfs_; q_ && *q_; ) { int lo_ = 0, hi_ = 60000; if (sscanf(q_, "%d-%d", &lo_, &hi_) < 1) break; if (x_ >= lo_ * 256 && x_ < hi_ * 256) in_ = true; q_ = strchr(q_, ','); if (q_) q_++; }
                if (!in_) { have_ = false; lv_ = 0; }
                if (!in_ || x_ > 60000 * 256 || y_ < -2000 * 256 || y_ > 8000 * 256) goto nf_skip_;
                if (t_ != st_ || (have_ && x_ < sx_ - 2000 * 256)) { st_ = t_; have_ = false; lv_ = 0; }
                lv_ = (y_ - py_ < 256 && py_ - y_ < 256) ? lv_ + 1 : 0; py_ = y_;
                if (lv_ >= 8) { sx_ = x_; sy_ = y_; have_ = true; }
                if (have_ && y_ > sy_ + 100 * 256) { *(s32*)(nds.MainRAM + (t_ + 0x14 - 0x02000000)) = sy_ - 8 * 256; if (const char* pp_ = srDevEnv("SR_TGTELE_P")) { u32 q_ = (u32)strtoul(pp_, nullptr, 16); *(s32*)(nds.MainRAM + (q_ + 4 - 0x02000000)) = sy_ + 10 * 256; }   // hold at the last ground height; x keeps its momentum
                    if (x_ > lastx_ + 64 * 256 || x_ < lastx_ - 64 * 256) { fprintf(stderr, "nofall at frame %d: %d,%d held at y %d\n", i, x_ / 256, y_ / 256, sy_ / 256 - 8); lastx_ = x_; } py_ = sy_ - 8 * 256; lv_ = 0; } nf_skip_:; } }
          { // m233 test helper (SR_TGTELE=frame:x:y,...): put the camera-target player (tg+0x10/+0x14) at world pixel (x, y) at that frame
            static const char* tt_ = srDevEnv("SR_TGTELE"); const u32 t_ = rd(0x236ac60);
            if (tt_ && play && t_ >= 0x02000000 && t_ < 0x023fff00) for (const char* p_ = tt_; p_ && *p_; ) { int f_, x_, y_; if (sscanf(p_, "%d:%d:%d", &f_, &x_, &y_) == 3 && f_ == i) {
                    *(s32*)(nds.MainRAM + (t_ + 0x10 - 0x02000000)) = x_ * 256; *(s32*)(nds.MainRAM + (t_ + 0x14 - 0x02000000)) = y_ * 256; if (const char* pp_ = srDevEnv("SR_TGTELE_P")) { u32 q_ = (u32)strtoul(pp_, nullptr, 16); *(s32*)(nds.MainRAM + (q_ - 0x02000000)) = x_ * 256; *(s32*)(nds.MainRAM + (q_ + 4 - 0x02000000)) = (y_ + 18) * 256; } fprintf(stderr, "tgtele at frame %d to %d,%d\n", i, x_, y_); }
                p_ = strchr(p_, ','); if (p_) p_++; } }
          { // m233 test helper (SR_TGJUMP=x0-x1:tx:ty,...; SR_TGTELE_P = the real position copy): once per pass, the camera-target player entering world x [x0, x1) is put at (tx, ty)
            static const char* tj_ = srDevEnv("SR_TGJUMP"); static u32 done_ = 0; const u32 t_ = rd(0x236ac60);
            if (tj_ && play && t_ >= 0x02000000 && t_ < 0x023fff00) { s32 x_ = rd(t_ + 0x10) / 256; int n_ = 0;
                for (const char* p_ = tj_; p_ && *p_; n_++) { int x0_, x1_, tx_, ty_; if (sscanf(p_, "%d-%d:%d:%d", &x0_, &x1_, &tx_, &ty_) == 4) {
                        if (x_ < x0_ - 500) done_ &= ~(1u << n_);
                        else if (x_ >= x0_ && x_ < x1_ && !(done_ & (1u << n_))) { done_ |= 1u << n_;
                            *(s32*)(nds.MainRAM + (t_ + 0x10 - 0x02000000)) = tx_ * 256; *(s32*)(nds.MainRAM + (t_ + 0x14 - 0x02000000)) = ty_ * 256;
                            if (const char* pp_ = srDevEnv("SR_TGTELE_P")) { u32 q_ = (u32)strtoul(pp_, nullptr, 16); *(s32*)(nds.MainRAM + (q_ - 0x02000000)) = tx_ * 256; *(s32*)(nds.MainRAM + (q_ + 4 - 0x02000000)) = (ty_ + 18) * 256; }
                            fprintf(stderr, "tgjump at frame %d from %d to %d,%d\n", i, x_, tx_, ty_); } }
                    p_ = strchr(p_, ','); if (p_) p_++; } } }
          { // m180 test helper (SR_TELEPORT=frame:x:y,...): put Sonic at world pixel (x, y) at that frame (Rush; same 4 position copies as SR_ANTISTUCK)
            static const char* tp_ = getenv("SR_TELEPORT");
            if (tp_ && play) for (const char* p_ = tp_; p_ && *p_; ) { int f_, x_, y_; if (sscanf(p_, "%d:%d:%d", &f_, &x_, &y_) == 3 && f_ == i) {
                    for (u32 b : {JA(0x20907d0u), JA(0x20907dcu), JA(0x2090b54u), JA(0x2090b60u)}) { *(s32*)(nds.MainRAM + (b - 0x02000000)) = x_ * 256; *(s32*)(nds.MainRAM + (b + 4 - 0x02000000)) = y_ * 256; }
                    fprintf(stderr, "teleport at frame %d to %d,%d\n", i, x_, y_); }
                p_ = strchr(p_, ','); if (p_) p_++; } }
          { static int keep = -1; u8& lives = nds.MainRAM[0x022C45A4 - 0x02000000];                  // Unlimited Lives: lives never go down (u8 0x022C45A4)
            if (cheats & 4) { if (keep >= 0 && lives < keep) lives = (u8)keep; keep = lives; } else keep = -1; }
          { // Addendum 117: final boss (zone byte 8, act 2, 3D): the Super fight keeps its own rings / lives in the record at [0x0231F52C] (+0x4C rings u16, +0x60 lives u8)
            static int keepF = -1; const u32 fb = rd(0x231f52c); u32 dcf = nds.GPU.GPU2D_A.DispCnt;
            const bool fbOK = nds.MainRAM[0x022C457C - 0x02000000] == 8 && nds.MainRAM[0x022C457D - 0x02000000] == 2 && (dcf & 0x108) == 0x108 && fb >= 0x02000000 && fb < 0x023FFF00 && !getenv("SR_NO_FBCHEAT");
            if (fbOK && (cheats & 1)) { u16& r_ = *(u16*)(nds.MainRAM + (fb + 0x4C - 0x02000000)); if (r_ < 88) r_ = 88; }
            if (fbOK && (cheats & 4)) { u8& l_ = nds.MainRAM[fb + 0x60 - 0x02000000]; if (keepF >= 0 && l_ < keepF) l_ = (u8)keepF; keepF = l_; } else keepF = -1; }
        }
        nds.SetKeyMask(km & 0xFFF);
        { static const int x2_ = getenv("SR_ARM9X2") ? atoi(getenv("SR_ARM9X2")) : -1;   // Addendum 102: ARM9 at 2x clock (DSi speed) so no worker drops a frame where another does not.
          u32 want_ = (x2_ == 1 || (x2_ < 0 && (cheats & 64))) ? 2 : 1;   // cheats bit 6 = set by the player for every worker on the same frame when any worker's ARM9 idle time runs low
          if (nds.ARM9ClockShift != want_) { u32 old_ = nds.ARM9ClockShift; nds.ARM9Timestamp = (nds.ARM9Timestamp >> old_) << want_; nds.ARM9Target = (nds.ARM9Target >> old_) << want_; nds.ARM9ClockShift = want_; } }
        melonDS::TraceOracle::IdleCycles = 0;
        { static u32 fl_[8]; static int fn_ = -1; if (fn_ < 0) { fn_ = 0; const char* q_ = getenv("SR_FREEFN") ? getenv("SR_FREEFN") : "";   // Addendum 102: per-worker render code runs at no ARM9 cost
              while (*q_ && fn_ < 8) { fl_[fn_++] = (u32)strtoul(q_, nullptr, 0); const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } }
          bool on_ = fn_ > 0 && isColors && colStageTag(colTag) && (nds.GPU.GPU2D_A.DispCnt & 7) == 5;   // stages only (the addresses are overlay code)
          melonDS::TraceOracle::FreeFnN = on_ ? fn_ : 0; if (!on_) melonDS::TraceOracle::FreeSP = 0; for (int k_ = 0; k_ < fn_; k_++) melonDS::TraceOracle::FreeFn[k_] = fl_[k_]; }
        { static const char* ra_ = getenv("SR_RALL"); if (ra_) { int f0_ = atoi(ra_), n_ = getenv("SR_RALL_N") ? atoi(getenv("SR_RALL_N")) : 1; if (i >= f0_ && i < f0_ + n_) melonDS::TraceOracle::RAllFile = fopen((std::string(getenv("SR_RALL_DIR") ? getenv("SR_RALL_DIR") : ".") + "/rall_" + std::to_string(i) + "_" +(getenv("SR_CLIPX") ? getenv("SR_CLIPX") : "0") + "_" + (getenv("SR_A_HALF") ? getenv("SR_A_HALF") : "0") + ".bin").c_str(), "wb"); } }   // debug: every ARM9 data read of one frame
        { static int pf0_ = getenv("SR_PCPROF") ? atoi(getenv("SR_PCPROF")) : -1; gProfOn = pf0_ >= 0 && i >= pf0_; if (gProf && i == pf0_ + 200) { FILE* f_ = fopen((std::string(getenv("SR_RALL_DIR") ? getenv("SR_RALL_DIR") : ".") + "/prof_" + (getenv("SR_CLIPX") ? getenv("SR_CLIPX") : "0") + "_" + (getenv("SR_A_HALF") ? getenv("SR_A_HALF") : "0") + ".txt").c_str(), "w"); if (f_) { for (auto& kv : *gProf) fprintf(f_, "%08x %u\n", kv.first, kv.second); fclose(f_); } gProf->clear(); } }
        { u32& raw_ = *(u32*)(nds.MainRAM + TA_); tHeld = (cheats & 32) && (isRush || isSRA || isColors) && raw_ != 0; if (tHeld) raw_ = TH_; }   // Addendum 117: Unlimited Time
        if (isSRA) {   // m285 (user state 3e0bf1d4: Sonic white the whole time): the player's colour effects read the level timer - the invincibility
            // flash (0x02014100: white while (timer & 14) == 0 and the global +0 is odd) and the boost pulse (0x0201402C: colour from timer bits).
            // Held at 0 / 1 by Unlimited Time, the flash was on every frame (white for the whole invincibility) and the pulse froze. Those two
            // reads get the running timer (gTimer) instead.
            const bool ok_ = tHeld && *(u32*)(nds.MainRAM + 0x014104) == 0xE590100Cu && *(u32*)(nds.MainRAM + 0x014108) == 0xE311000Eu && *(u32*)(nds.MainRAM + 0x01402C) == 0xE590000Cu && *(u32*)(nds.MainRAM + 0x014030) == 0xE3100040u;
            melonDS::TraceOracle::SetHookDeltaAt(0x02014108, 0x200 | 1, ok_ ? (s32)(gTimer & 0x7FFFFFFF) : (s32)0x80000000);
            melonDS::TraceOracle::SetHookDeltaAt(0x02014030, 0x200 | 0, ok_ ? (s32)(gTimer & 0x7FFFFFFF) : (s32)0x80000000); }
        if (isRush) {   // m285: the same two reads in Rush 1 (level timer 0x022C4580 = global 0x022C4560 + 0x20): flash test 0x02344790/94, boost pulse 0x023446C8/CC
            const bool ok_ = tHeld && *(u32*)(nds.MainRAM + 0x344790) == 0xE5901020u && *(u32*)(nds.MainRAM + 0x344794) == 0xE211100Eu && *(u32*)(nds.MainRAM + 0x3446C8) == 0xE5901020u && *(u32*)(nds.MainRAM + 0x3446CC) == 0xE2110040u;
            melonDS::TraceOracle::SetHookDeltaAt(0x02344794, 0x200 | 1, ok_ ? (s32)(gTimer & 0x7FFFFFFF) : (s32)0x80000000);
            melonDS::TraceOracle::SetHookDeltaAt(0x023446CC, 0x200 | 1, ok_ ? (s32)(gTimer & 0x7FFFFFFF) : (s32)0x80000000); }
        { static const bool nobg_ = getenv("SR_NO_BGSKIP") != nullptr; melonDS::TraceOracle::SkipBG = !nobg_ && (!full || noRGB_) && !(isColors && colBossNow) && !(isSRA && sraBossNow) && !rushFinal && !getenv("SR_KEEP_TRACE"); }   // Addendum 117: side / lower workers draw no BG picture (only their sprite / 3D capture is used)
        jitSync_(nds); nds.RunFrame();
        { // m290: end of the emulated frame - each captured slot of the lists in progress as the game left them this frame (p2Post reads them at the next
          // list's start, when the next frame's code - the root debris, the slot clearing - has already written into them: wrong 'moves' / water-line pieces)
          for (int e_ = 0; e_ < 2; e_++) for (auto& q_ : gP2CurS[e_]) if (!q_.snap && q_.slot >= 0x02000000 && q_.slot < 0x02400000 + melonDS::ExtMainRAM) { const u16* o_ = (const u16*)(nds.MainRAM + ((q_.slot - 0x02000000) & 0xFFFFFE)); q_.sn[0] = o_[0]; q_.sn[1] = o_[1]; q_.sn[2] = o_[2]; q_.snap = true; } }
        { static const int a9l_ = getenv("SR_A9PCLOG") ? atoi(getenv("SR_A9PCLOG")) : 0; if (a9l_ > 0 && i % a9l_ == 0) fprintf(stderr, "A9PC f%d pc %08x lr %08x sp %08x cpsr %08x spsr_und %08x halt %d IE %08x IF %08x IME %d\n", i, nds.ARM9.R[15], nds.ARM9.R[14], nds.ARM9.R[13], nds.ARM9.CPSR, nds.ARM9.R_UND[2], (int)nds.ARM9.Halted, nds.IE[0], nds.IF[0], (int)nds.IME[0]); }   // m265 debug
        if (rsSave_) { Savestate st_; nds.DoSavestate(&st_); if (!st_.Error) { std::string fn_ = std::string(getenv("SR_RESYNC_FILE") ? getenv("SR_RESYNC_FILE") : "resync.mst"); std::ofstream o_(fn_, std::ios::binary); o_.write((const char*)st_.Buffer(), st_.Length()); } fprintf(stderr, "RESYNC saved f%d\n", i); }   // Addendum 126: worker resync (source)
        { static const bool ml_ = getenv("SR_MIDLIST") != nullptr; if (ml_) fprintf(stderr, "MIDLIST f%d n %u s %d %d\n", i, nds.GPU.GPU3D.NumPolygons, melonDS::Shift3DX, melonDS::Shift3DY); }   // debug (Addendum 122): polygons already in the next list when the frame ends
        { static std::vector<u32> wa_; static std::vector<u32> wv_; static bool wi_ = false;   // debug: SR_WATCH=addr,addr,... prints u32 changes per frame
          if (!wi_) { wi_ = true; if (const char* w_ = getenv("SR_WATCH")) { std::string ws_(w_); size_t p_ = 0; while (p_ < ws_.size()) { size_t q_ = ws_.find(',', p_); if (q_ == std::string::npos) q_ = ws_.size(); wa_.push_back((u32)strtoul(ws_.substr(p_, q_ - p_).c_str(), nullptr, 16)); wv_.push_back(0xDEADBEEF); p_ = q_ + 1; } } }
          for (size_t k_ = 0; k_ < wa_.size(); k_++) { u32 v_ = *(u32*)(nds.MainRAM + ((wa_[k_] - 0x02000000) & 0x3FFFFC)); if (v_ != wv_[k_]) { fprintf(stderr, "WATCH f%d %08x = %08x\n", i, wa_[k_], v_); wv_[k_] = v_; } } }
        if (getenv("SR_SRA_LISTCHK")) { static int bad_ = 0; auto r32_ = [&](u32 a) -> u32 { return (a >= 0x02000000 && a < 0x02400000) ? *(u32*)(nds.MainRAM + (a - 0x02000000)) : 0xFFFFFFFF; };   // debug: SRA overlay object list (head/tail at [[0x02189ea0]])
            u32 L_ = r32_(JA(0x02189ea0)); if (L_ >= 0x02000000 && L_ < 0x02400000 && bad_ < 30) { u32 h_ = r32_(L_), t_ = r32_(L_ + 4), n_ = h_, prev_ = 0, last_ = 0; int k_ = 0; bool ok_ = true;
                while (n_ && k_ < 2000) { if (n_ < 0x02000000 || n_ >= 0x02400000 || r32_(n_ + 0x224) != prev_) { ok_ = false; break; } prev_ = n_; last_ = n_; n_ = r32_(n_ + 0x228); k_++; }
                if (!ok_ || last_ != t_) { bad_++; fprintf(stderr, "LISTCHK f%d bad: head %08x tail %08x last %08x at %08x (prev field %08x expected %08x) n=%d\n", i, h_, t_, last_, n_, r32_(n_ + 0x224), prev_, k_); } } }
        { // Addendum 119: game heap watch (Nitro ExpHeap: free list head +0x24; block: u16 'FR', size +4, next +0xC, 16-byte header). SRA / Colors main heap handle.
          auto r32h_ = [&](u32 a) -> u32 { return inRam9(a) ? *(u32*)(nds.MainRAM + mo9(a)) : 0; };
          u32 H_ = isSRA ? r32h_(r32h_(JA(0x0207b5b0)) + 0x20) : isColors ? r32h_(JA(0x02120fb0)) : 0; gHeapFree = 0xFFFFFFFF; gHeapBig = 0xFFFFFFFF;
          if ((isSRA || isColors) && H_ && r32h_(H_) == 0x45585048) { u32 tot_ = 0, big_ = 0, b_ = r32h_(H_ + 0x24); int k_ = 0;
              while (inRam9(b_) && k_ < 4096) { u32 sz_ = r32h_(b_ + 4); tot_ += sz_; if (sz_ > big_) big_ = sz_; b_ = r32h_(b_ + 0xC); k_++; }
              gHeapFree = tot_; gHeapBig = big_;
              u32 H2_ = r32h_(H_ + 0x1c); if (r32h_(H2_) == 0x45585048) { u32 t2_ = 0, b2_ = 0, c_ = r32h_(H2_ + 0x24); int k2_ = 0; while (inRam9(c_) && k2_ < 4096) { u32 sz_ = r32h_(c_ + 4); t2_ += sz_; if (sz_ > b2_) b2_ = sz_; c_ = r32h_(c_ + 0xC); k2_++; } gHeap2Free = t2_; gHeap2Big = b2_; } }   // Addendum 121: + the general heap after it
          { // two levels: 1 = no wider spawning (existing objects kept), 2 = DS keep range too. Hysteresis 16 KB.
            static const u32 l1_ = getenv("SR_HEAP_L1") ? (u32)atoi(getenv("SR_HEAP_L1")) : 49152, l2_ = getenv("SR_HEAP_L2") ? (u32)atoi(getenv("SR_HEAP_L2")) : 32768;
            const int was_ = gMemLvl; int lv_ = gMemLvl; const u32 b_ = gHeapBig;
            static int hLv_ = 0; static int rLv_ = 0;   // m177: heap level and sprite-resource level kept apart (each with its own hysteresis)
            if (getenv("SR_NO_MEMGUARD") || b_ == 0xFFFFFFFF) hLv_ = 0;
            else { static int low2_ = 0; low2_ = (b_ < l2_) ? low2_ + 1 : 0;   // m189: level 2 (deletes far objects) only after 2 low frames in a row; a single-frame dip (seen mid-act in Plant Kingdom: 8 bytes, then 1 MB free the next frame) gets level 1 only
                   if (b_ < l2_ && (low2_ >= 2 || getenv("SR_SPR_KILL"))) hLv_ = 2; else if (b_ < l1_ && hLv_ < 1) hLv_ = 1;
                   if (hLv_ == 2 && b_ > l2_ + 16384) hLv_ = 1; if (hLv_ == 1 && b_ > l1_ + 16384) hLv_ = 0; }
            // m177 (user: Plant Kingdom mushrooms / vines drawn with wrong colours and broken graphics after organic play; their F5 states):
            // Rush Adventure's engine-A sprite palette slots (3-15, id + reference count per slot at 0x021399aa, allocator 0x02075124) run
            // out with the objects the wide view keeps alive; a full table hands out slot 15 without loading the palette (the big mushroom
            // drew with the ring palette). Its sprite graphics blocks (1024 x 64 bytes, run table 0x0213a99c, allocator 0x02078c74) can run
            // out the same way. While either is nearly full the guard levels apply (1: no wider spawning, 2: the DS keep range, so far-off
            // objects end and give their slots back). SR_NO_SPRGUARD=1: off.
            if (isSRA && !getenv("SR_NO_SPRGUARD") && *(u32*)(nds.MainRAM + (JA(0x020752a0) - 0x02000000)) == JA(0x021399aau) && *(u32*)(nds.MainRAM + (JA(0x02078d5c) - 0x02000000)) == JA(0x0213a99cu)) {
                int freeP_ = 0; for (int k_ = 3; k_ < 16; k_++) freeP_ += *(s16*)(nds.MainRAM + (JA(0x021399ac) + 4 * k_ - 0x02000000)) == 0; if (gVPOn) freeP_ += VP_N - vpUsed();   // m190: virtual slots
                const u16 cap_ = std::min<u16>(1024, *(u16*)(nds.MainRAM + (JA(0x0213a102) - 0x02000000))); int run_ = 0, best_ = 0;
                for (u32 k_ = 0; k_ < cap_; ) { const u16 n_ = *(u16*)(nds.MainRAM + (JA(0x0213a99c) + 2 * k_ - 0x02000000)); if (n_) { run_ = 0; k_ += n_; } else { best_ = std::max(best_, ++run_); k_++; } }
                static const int p1_ = getenv("SR_SPR_PAL1") ? atoi(getenv("SR_SPR_PAL1")) : 1, p2_ = getenv("SR_SPR_PAL2") ? atoi(getenv("SR_SPR_PAL2")) : 0;   // m188: back to m179 (m180's 3 / 1 kept the guard on ~29% of Plant Kingdom: far objects - vine tubes, springs, plants - missing)
                static const int v1_ = getenv("SR_SPR_VRAM1") ? atoi(getenv("SR_SPR_VRAM1")) : 48, v2_ = getenv("SR_SPR_VRAM2") ? atoi(getenv("SR_SPR_VRAM2")) : 24;
                if (gVGOn) best_ = std::max(best_, vgLargestFree());   // m191: virtual graphics blocks
                int want_ = cap_ == 0 ? 0 : (freeP_ <= p2_ || best_ < v2_) ? 2 : (freeP_ <= p1_ || best_ < v1_) ? 1 : 0;
                if (want_ < rLv_) { if (rLv_ == 2 && freeP_ > p2_ + 1 && best_ >= v2_ + 16) rLv_ = 1; if (rLv_ == 1 && freeP_ > p1_ + 1 && best_ >= v1_ + 16) rLv_ = 0; }
                else rLv_ = want_;
                gGuardWhy[0] = freeP_; gGuardWhy[1] = best_;
                if (getenv("SR_SPRLOG") && i % 60 == 0) { fprintf(stderr, "SPRGUARD f%d palette slots free %d, largest free graphics run %d blocks, level %d (new %d, merged %d, full %d) stale-graphics entries %d of %d\n", i, freeP_, best_, rLv_, gPalNew, gPalMerged, gPalFull, gP2StaleN, gP2StaleTot); gP2StaleN = gP2StaleTot = 0; } }
            else rLv_ = 0;
            vgFrame();   // m191
            if (getenv("SR_VRAMMAP") && i % 300 == 0) { fprintf(stderr, "VRAMMAP f%d AOBJ:", i); for (int k_ = 0; k_ < 16; k_++) fprintf(stderr, " %x", nds.GPU.VRAMMap_AOBJ[k_]); fprintf(stderr, " | DISPCNT A %08x\n", nds.GPU.GPU2D_A.DispCnt); }
            if (getenv("SR_SPRLOG") && !isSRA) {   // m191: palette slot use in Rush / Colors (test log): free real slots, virtual slots in use
                const u32 tb_ = isColors ? JA(0x0216376c) : 0x022c4f18; const bool ok_ = isColors ? *(u32*)(nds.MainRAM + (JA(0x0213f9d4) - 0x02000000)) == tb_ : *(u32*)(nds.MainRAM + (JA(0x0206cdf0) - 0x02000000)) == tb_;
                static int minF_ = 99; if (ok_) { int f_ = 0; for (int k_ = 3; k_ < 16; k_++) f_ += *(s16*)(nds.MainRAM + (tb_ + 2 + 4 * k_ - 0x02000000)) == 0; minF_ = std::min(minF_, f_);
                    if (i % 60 == 0) fprintf(stderr, "PALUSE f%d free %d (min %d) virtual %d\n", i, f_, minF_, gVPOn ? vpUsed() : -1); } }
            lv_ = std::max(hLv_, getenv("SR_SPR_KILL") ? rLv_ : std::min(rLv_, 1));   // m189 (user video, Plant Kingdom: objects missing / not working): the sprite guard never shrinks the
            // keep range any more (level 2 deleted every object beyond the DS screens, resetting their layout entries; the spawner only creates objects
            // that enter from outside the area it already covered, so a deleted spring / tube piece / gimmick the camera then reached never came back:
            // A/B run vs a no-widening reference, Blaze, the reference had the object at (9408,1448), the wide build had no object there). Its trigger
            // was always the palette table (graphics runs had 175+ free blocks): a full table only gives wrong colours, never a crash. Level 1 (no
            // wider spawning: objects appear at the DS screens' edge, as on the DS) stays; the heap guard keeps its level 2. SR_SPR_KILL=1: old.
            gMemLvl = lv_; gMemLow = lv_ >= 1;
            if (gMemLvl != was_) { static int nl_ = 0; if (nl_++ < 80) fprintf(stderr, "MEMGUARD f%d level %d (largest free block %u, sprite level %d: palette slots free %d, largest free graphics run %d)\n", i, gMemLvl, b_, rLv_, gGuardWhy[0], gGuardWhy[1]); } }
          if (getenv("SR_HEAPLOG")) { static u32 mn_ = 0xFFFFFFFF, mnb_ = 0xFFFFFFFF; if (gHeapFree < mn_) mn_ = gHeapFree; if (gHeapBig < mnb_) mnb_ = gHeapBig;
              static u32 mn2_ = 0xFFFFFFFF; if (gHeap2Free < mn2_) mn2_ = gHeap2Free; if (i % 60 == 0) fprintf(stderr, "HEAP f%d free %u big %u (min free %u min big %u) general free %u big %u min free %u\n", i, gHeapFree, gHeapBig, mn_, mnb_, gHeap2Free, gHeap2Big, mn2_); } }
        if (const char* tp_ = getenv("SR_TEXPALDUMP")) { for (const char* q_ = tp_; q_ && *q_; ) { int f_ = atoi(q_); if (f_ == i) { char fn_[256]; snprintf(fn_, sizeof fn_, "/tmp/tpal_%d.bin", i); FILE* o_ = fopen(fn_, "wb"); if (o_) { fwrite(nds.GPU.VRAMFlat_TexPal, 1, 128 * 1024, o_); fwrite(nds.MainRAM, 1, 0x400000, o_); fclose(o_); } } q_ = strchr(q_, ','); if (q_) q_++; } }   // debug (m307): texture palettes + main RAM at frames
        if (const char* xd_ = getenv("SR_EXTPALDUMP")) { static int at_ = getenv("SR_EXTPALDUMP_AT") ? atoi(getenv("SR_EXTPALDUMP_AT")) : -1;   // debug: all BG extended palettes (2 engines x 4 slots x 16 x 256)
            if (i == at_) { FILE* f_ = fopen(xd_, "wb"); if (f_) { static u16 z_[256] = {0}; for (int e_ = 0; e_ < 2; e_++) for (int sl_ = 0; sl_ < 4; sl_++) for (int pn_ = 0; pn_ < 16; pn_++) { u16* xp_ = (e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A).GetBGExtPal(sl_, pn_); fwrite(xp_ ? xp_ : z_, 2, 256, f_); } fclose(f_); } } }
        { static u32 ph_ = 0; static int same_ = 0; static int rep_ = 0; u32 hsh_ = 2166136261u; const u8* oa_ = nds.GPU.OAM; for (int k_ = 0; k_ < 0x800; k_ += 4) hsh_ = (hsh_ ^ *(const u32*)(oa_ + k_)) * 16777619u;   // Addendum 121: soft-freeze detector (sprites unchanged)
          if (hsh_ == ph_) { if (++same_ == 300 && rep_ < 20) { rep_++; fprintf(stderr, "STALL f%d sprites unchanged for 300 frames\n", i); } } else same_ = 0; ph_ = hsh_; }
        { static bool cr_ = false; u32 md_ = nds.ARM9.CPSR & 0x1F; if (!cr_ && (md_ == 0x17 || md_ == 0x1B)) { cr_ = true; fprintf(stderr, "CRASH f%d ARM9 %s mode, lr %08x\n", i, md_ == 0x17 ? "abort" : "undefined", nds.ARM9.R[14]); fprintf(stderr, "CRASHREGS"); for (int k_ = 0; k_ < 16; k_++) fprintf(stderr, " %08x", nds.ARM9.R[k_]); fprintf(stderr, " | abt %08x %08x %08x svc %08x %08x %08x irq %08x %08x %08x\n", nds.ARM9.R_ABT[0], nds.ARM9.R_ABT[1], nds.ARM9.R_ABT[2], nds.ARM9.R_SVC[0], nds.ARM9.R_SVC[1], nds.ARM9.R_SVC[2], nds.ARM9.R_IRQ[0], nds.ARM9.R_IRQ[1], nds.ARM9.R_IRQ[2]); if (const char* cd_ = getenv("SR_CRASHDUMP")) { FILE* f_ = fopen(cd_, "wb"); if (f_) { fwrite(nds.MainRAM, 1, 0x400000, f_); fclose(f_); } FILE* g_ = fopen((std::string(cd_) + ".dtcm").c_str(), "wb"); if (g_) { fwrite(nds.ARM9.DTCM, 1, 0x4000, g_); fclose(g_); } } } }   // Addendum 118: game crash detector (data abort / undefined instruction)
        srHeapGuard(nds, i, gR1PoolAt, gR1PoolAt ? gR1PoolAt + SR_R1_POOL : 0u);   // m265: universal heap header guard
        if (isRush && getenv("SR_R1_BOSSKILL")) {   // m265 test aid: Rush 1 boss finishes in the harness. Boss status 0x02369AC0 (+8 HP, +0xA max): HP set to 1; the player's
            // colliders (owner = the owner of the collider whose hit routine is the player damage routine 0x023492F0) get a box of the whole arena (use with Super: invulnerable).
            auto rd_ = [&](u32 a) -> u32 { return *(u32*)(nds.MainRAM + (mo9(a) & ~3u)); };
            u16& hp_ = *(u16*)(nds.MainRAM + mo9(0x02369ac8)); const u16 mx_ = *(u16*)(nds.MainRAM + mo9(0x02369aca));
            static int t0_ = atoi(getenv("SR_R1_BOSSKILL")); static int set_ = 0;
            static const u16 kh_ = getenv("SR_R1_BOSSKILL_HP") ? (u16)atoi(getenv("SR_R1_BOSSKILL_HP")) : 1; static bool once_ = false;   // m306: HP set to N once (N > 1: the next hits count down as in play)
            if (i >= t0_ && mx_ >= 2 && mx_ <= 16 && hp_ > kh_ && hp_ <= mx_ && (kh_ == 1 || !once_)) { hp_ = kh_; once_ = true; if (set_++ < 10) fprintf(stderr, "BOSSKILL f%d boss HP %u/%u -> %u\n", i, hp_, mx_, kh_); }
            if (i >= t0_ && mx_ >= 2 && mx_ <= 16 && hp_ >= 1 && hp_ <= kh_) { u32 own_ = 0;
                for (u32 a = JA(0x02080000u); a < JA(0x02100000u) && !own_; a += 4) if (rd_(a + 0x1C) == 0x023492F0u && inRam9(rd_(a + 0x18))) own_ = rd_(a + 0x18);
                if (own_) for (u32 a = JA(0x02080000u); a < JA(0x02100000u); a += 4) if (rd_(a + 0x18) == own_ && (rd_(a + 0x14) & 0xFFFFu) == 0xFFFCu) {
                    *(u32*)(nds.MainRAM + mo9(a + 0xC)) = 0x80018001u; *(u32*)(nds.MainRAM + mo9(a + 0x10)) = 0x7FFF7FFFu; } } }
        { // m256 (user F5 state, Colors Planet Wisp 2, rocket: frozen): the first 32 bytes of ITCM (the game's VBlank handler, IRQ table entry 0 =
          // 0x01FF8000) held 16 orange colours from the rocket effect's 3D animation data - a 32-byte palette write aimed at address 0 (ITCM is
          // mirrored there). The VBlank IRQ then never completes and the main thread waits for it forever (ARM9 idle in 0x020DCA04). Guard: a copy
          // of the first 1 KB of ITCM is kept while it is stable; a change of at most 64 bytes inside it (a stray write, never a code load) is
          // put back. All three games (their IRQ code sits there too). SR_ITCMGUARD_OFF=1: off. SR_ITCMPOKE=f: test, writes 32 bytes at frame f.
          static u8 good_[0x400]; static bool have_ = false; static int fixes_ = 0; static const bool off_ = getenv("SR_ITCMGUARD_OFF") != nullptr;
          u8* it_ = nds.ARM9.ITCM;
          if (static const char* tp_ = srDevEnv("SR_ITCMPOKE"); tp_ && atoi(tp_) == i) { for (int k = 0; k < 32; k++) it_[k] = (u8)(0x8a + 13 * k); nds.JIT.CheckAndInvalidateITCM(); fprintf(stderr, "ITCMPOKE f%d\n", i); }
          // m265 (user state af9df367, Rush 1: a heap pointer written over ITCM 0x1C, the IRQ dispatcher -> IRQ storm): universal now - any game whose
          // IRQ handler (DTCM + 0x3FFC, the BIOS vector) or IRQ table entry 0 (DTCM + 0) points into ITCM; 60 stable frames (was 300, Colors only:
          // the Rush 1 write came 74 frames after a state load). SR_ITCMGUARD_M256=1: the m256 condition.
          static const bool m256_ = getenv("SR_ITCMGUARD_M256") != nullptr; static int stable_ = 0;
          const u32 v0_ = *(const u32*)nds.ARM9.DTCM, vI_ = *(const u32*)(nds.ARM9.DTCM + 0x3FFC);
          const bool vbIt_ = m256_ ? v0_ == 0x01ff8000u : ((v0_ >= 0x01ff8000u && v0_ < 0x02000000u) || (vI_ >= 0x01ff8000u && vI_ < 0x02000000u));
          const int need_ = m256_ ? 300 : 60;
          if (gStateJustLoaded) { have_ = false; }
          if (!off_) {
              if (!have_) { memcpy(good_, it_, sizeof good_); have_ = true; stable_ = 0; }
              else if (!memcmp(good_, it_, sizeof good_)) stable_++;
              else {
                  int lo_ = -1, hi_ = -1; for (int k = 0; k < (int)sizeof good_; k++) if (good_[k] != it_[k]) { if (lo_ < 0) lo_ = k; hi_ = k; }
                  if (hi_ - lo_ < 64 && vbIt_ && lo_ < 0x340 && stable_ >= need_) { memcpy(it_ + lo_, good_ + lo_, hi_ - lo_ + 1); nds.JIT.CheckAndInvalidateITCM(); if (fixes_++ < 20) fprintf(stderr, "ITCMGUARD f%d stray write ITCM %03x..%03x put back (pc %08x lr %08x)\n", i, lo_, hi_, nds.ARM9.R[15], nds.ARM9.R[14]); }
                  else { memcpy(good_, it_, sizeof good_); stable_ = 0; } } } }   // otherwise the game's own change (new copy; restores only after 300 stable frames)
        gStateJustLoaded = false;
        if (getenv("SR_ITCMWATCH")) { static u8 it0_[32]; static bool h_ = false; if (!h_) { memcpy(it0_, nds.ARM9.ITCM, 32); h_ = true; } else if (memcmp(it0_, nds.ARM9.ITCM, 32)) { fprintf(stderr, "ITCMWATCH f%d ITCM[0..31] changed: %08x %08x -> %08x %08x\n", i, *(u32*)it0_, *(u32*)(it0_ + 4), *(u32*)nds.ARM9.ITCM, *(u32*)(nds.ARM9.ITCM + 4)); memcpy(it0_, nds.ARM9.ITCM, 32); } }   // debug (m256)
        if (getenv("SR_A7LOG") && i % 30 == 0) { auto& a7_ = nds.ARM7; fprintf(stderr, "A7 f%d pc %08x lr %08x halt %d IE %08x IF %08x IME %x r0 %08x r1 %08x sp %08x\n", i, a7_.R[15], a7_.R[14], (int)a7_.Halted, nds.IE[1], nds.IF[1], nds.IME[1], a7_.R[0], a7_.R[1], a7_.R[13]); }   // debug (m256)
        if (getenv("SR_IRQLOG") && i % 30 == 0) { auto& a9_ = nds.ARM9; u32 chk_ = *(u32*)&a9_.DTCM[0x3FF8 & a9_.DTCMMask]; fprintf(stderr, "IRQ f%d IME %x IE %08x IF %08x chk %08x pc %08x halt %d r0 %08x r1 %08x lr %08x dispstat %04x\n", i, nds.IME[0], nds.IE[0], nds.IF[0], chk_, a9_.R[15], (int)a9_.Halted, a9_.R[0], a9_.R[1], a9_.R[14], nds.GPU.DispStat[0]); fprintf(stderr, "  cpsr %08x R:", a9_.CPSR); for (int k_ = 0; k_ < 16; k_++) fprintf(stderr, " %08x", a9_.R[k_]); fprintf(stderr, " abt %08x %08x %08x svc %08x %08x %08x irq %08x %08x %08x\n", a9_.R_ABT[0], a9_.R_ABT[1], a9_.R_ABT[2], a9_.R_SVC[0], a9_.R_SVC[1], a9_.R_SVC[2], a9_.R_IRQ[0], a9_.R_IRQ[1], a9_.R_IRQ[2]); }   // debug (Addendum 118)
        if (melonDS::TraceOracle::RAllFile) { fclose(melonDS::TraceOracle::RAllFile); melonDS::TraceOracle::RAllFile = nullptr; }
        { static const char* va_ = getenv("SR_BGADUMP"); if (va_ && i == atoi(getenv("SR_RAMDUMP_AT"))) { FILE* f_ = fopen(va_, "wb");   // m188 (debug): engine A BG VRAM (512 KB) + DISPCNT + BGCNT[4] + scroll
            if (f_) { auto& g_ = nds.GPU.GPU2D_A; u32 dc_ = g_.DispCnt; fwrite(&dc_, 4, 1, f_); for (int k_ = 0; k_ < 4; k_++) { u16 c_ = g_.BGCnt[k_]; fwrite(&c_, 2, 1, f_); } for (int k_ = 0; k_ < 4; k_++) { u16 x_ = g_.BGXPos[k_], y_ = g_.BGYPos[k_]; fwrite(&x_, 2, 1, f_); fwrite(&y_, 2, 1, f_); }
              for (u32 a_ = 0; a_ < 0x80000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06000000 + a_); fwrite(&v_, 2, 1, f_); } fclose(f_); } } }
        if (const char* pl_ = getenv("SR_PCLOGAT")) { static bool pd_ = false; if (!pd_) { pd_ = true; gColN = &nds; unsigned lo_ = 0, hi_ = 0xFFFFFFFF; if (getenv("SR_PCLOGR0")) sscanf(getenv("SR_PCLOGR0"), "%x:%x", &lo_, &hi_); gPcLogLo = lo_; gPcLogHi = hi_; for (const char* q_ = pl_; q_ && *q_; ) { unsigned pc_ = (unsigned)strtoul(q_, nullptr, 16); if (pc_) melonDS::TraceOracle::SetPcCallback(pc_, pcLogAt); q_ = strchr(q_, ','); if (q_) q_++; } } }   // m271 (debug)
        if (const char* ww_ = getenv("SR_WWATCH")) { static bool wd_ = false; const int at_ = getenv("SR_WWATCH_AT") ? atoi(getenv("SR_WWATCH_AT")) : 0; if (!wd_ && i >= at_) { wd_ = true; unsigned a_ = 0, n_ = 4; sscanf(ww_, "%x:%x", &a_, &n_); melonDS::TraceOracle::SetWatch(a_, n_); fprintf(stderr, "WWATCH %08x +%x from f%d\n", a_, n_, i); } }   // m271 (debug): write watch on any range (SR_NOJIT=1 for full coverage)
        { static const char* vb_ = getenv("SR_BGBDUMP"); if (vb_ && i == atoi(getenv("SR_RAMDUMP_AT"))) { FILE* f_ = fopen(vb_, "wb");   // m271 (debug): engine B BG VRAM (128 KB) + DISPCNT + BGCNT[4] + scroll + BG palette B
            if (f_) { auto& g_ = nds.GPU.GPU2D_B; u32 dc_ = g_.DispCnt; fwrite(&dc_, 4, 1, f_); for (int k_ = 0; k_ < 4; k_++) { u16 c_ = g_.BGCnt[k_]; fwrite(&c_, 2, 1, f_); } for (int k_ = 0; k_ < 4; k_++) { u16 x_ = g_.BGXPos[k_], y_ = g_.BGYPos[k_]; fwrite(&x_, 2, 1, f_); fwrite(&y_, 2, 1, f_); }
              for (u32 a_ = 0; a_ < 0x20000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06200000 + a_); fwrite(&v_, 2, 1, f_); } fwrite(&nds.GPU.Palette[0x400], 1, 512, f_); fclose(f_); } } }
        { static const char* vd_ = getenv("SR_BG1DUMP"); if (vd_ && i == atoi(getenv("SR_RAMDUMP_AT"))) { FILE* f_ = fopen(vd_, "wb"); for (int e_ = 0; e_ < 2; e_++) { u16 c_ = e_ ? nds.GPU.GPU2D_B.BGCnt[1] : nds.GPU.GPU2D_A.BGCnt[1]; u32 dc_ = e_ ? 0 : nds.GPU.GPU2D_A.DispCnt; u32 base_ = (e_ ? 0x06200000 : 0x06000000) + ((c_ >> 8) & 31) * 0x800 + (e_ ? 0 : ((dc_ >> 27) & 7) * 0x10000); fwrite(&c_, 2, 1, f_); for (u32 a_ = 0; a_ < 0x2000; a_ += 2) { u16 v_ = nds.ARM9Read16(base_ + a_); fwrite(&v_, 2, 1, f_); } } fclose(f_); } }   // debug: BG1 maps
        { static const char* vr_ = getenv("SR_VRAMDUMP"); if (vr_ && getenv("SR_RAMDUMP_AT") && i == atoi(getenv("SR_RAMDUMP_AT"))) { FILE* f_ = fopen(vr_, "wb");   // debug (Addendum 86): engine A BG VRAM (512 KB), DISPCNT, BG0-3CNT, BG palettes A
            if (f_) { u32 dc_ = nds.GPU.GPU2D_A.DispCnt; fwrite(&dc_, 4, 1, f_); fwrite(nds.GPU.GPU2D_A.BGCnt, 2, 4, f_); for (u32 a_ = 0; a_ < 0x80000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06000000 + a_); fwrite(&v_, 2, 1, f_); } fwrite(&nds.GPU.Palette[0], 1, 512, f_); fclose(f_); } } }
        { static const char* pd_ = getenv("SR_POLYDUMP"); if (pd_ && i % 50 <= 1) { static FILE* f_ = fopen((std::string(pd_) + "." + std::to_string(getpid())).c_str(), "w"); auto& g3_ = nds.GPU.GPU3D; for (u32 k_ = 0; k_ < g3_.RenderNumPolygons; k_++) { auto* q_ = g3_.RenderPolygonRAM[k_]; s32 x0_ = 999, x1_ = -999, y0_ = 999, y1_ = -999; for (u32 v_ = 0; v_ < q_->NumVertices; v_++) { s32 X_ = q_->Vertices[v_]->FinalPosition[0], Y_ = q_->Vertices[v_]->FinalPosition[1]; x0_ = std::min(x0_, X_); x1_ = std::max(x1_, X_); y0_ = std::min(y0_, Y_); y1_ = std::max(y1_, Y_); } fprintf(f_, "f%d %08x %08x %d %d %d %d %d %08x %d\n", i, q_->TexParam, q_->TexPalette, x0_, y0_, x1_, y1_, (int)q_->Degenerate, q_->Attr, (int)q_->Translucent); } fflush(f_); } }   // debug (Addendum 121): polygon list (texture, screen box)
        { static const char* pd_ = getenv("SR_PALDUMP"); if (pd_ && getenv("SR_RAMDUMP_AT") && i == atoi(getenv("SR_RAMDUMP_AT"))) { FILE* f_ = fopen(pd_, "wb"); fwrite(nds.GPU.Palette, 1, 2048, f_); fwrite(nds.GPU.OAM, 1, 2048, f_); fclose(f_); } }   // debug (m177): palettes + OAM at one frame
        if (const char* p1_ = srDevEnv("SR_POKE1")) { const char* q_ = p1_; int f_; unsigned a_, v_, z_; while (sscanf(q_, "%d:%x=%x:%u", &f_, &a_, &v_, &z_) == 4) { if (f_ == i) { if (z_ == 1) nds.MainRAM[mo9(a_)] = (u8)v_; else if (z_ == 2) *(u16*)(nds.MainRAM + (mo9(a_) & ~1u)) = (u16)v_; else *(u32*)(nds.MainRAM + (mo9(a_) & ~3u)) = v_; fprintf(stderr, "POKE1 f%d %08x = %x\n", i, a_, v_); } const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } }   // debug (m232): one-shot pokes in any game, frame:addr=val:size,...
        if (const char* tp_ = getenv("SR_TEXPALDUMP")) { int f_ = -1; char path_[400] = {0}; if (sscanf(tp_, "%d:%399s", &f_, path_) == 2 && i == f_) { FILE* o_ = fopen(path_, "wb"); if (o_) { for (u32 a_ = 0; a_ < 0x18000; a_++) { int bk_; u8* q_ = srPalPtr(nds.GPU, a_, bk_); u8 v_ = q_ ? *q_ : 0; fputc(v_, o_); } fclose(o_); } } }   // m285 debug: texture palette VRAM at a frame
        if (const char* pk_ = getenv("SR_PEEK")) { const u32 a_ = (u32)strtoul(pk_, nullptr, 16); fprintf(stderr, "PEEK f%d end %08x\n", i, *(u32*)(nds.MainRAM + mo9(a_))); }
        { static const char* rd_ = getenv("SR_RAMDUMP"); if (rd_ && (i == atoi(getenv("SR_RAMDUMP_AT")) || (getenv("SR_RAMDUMP_EVERY") && i % atoi(getenv("SR_RAMDUMP_EVERY")) == 0))) { FILE* f_ = fopen(getenv("SR_RAMDUMP_EVERY") ? (std::string(rd_) + "." + std::to_string(i)).c_str() : rd_, "wb"); fwrite(nds.MainRAM, 1, 0x400000 + melonDS::ExtMainRAM, f_); fclose(f_); } }   // debug: main RAM at one frame (m174: + the extended RAM)
        { static const char* rl_ = getenv("SR_RAMDUMP_LIST");   // debug (Addendum 90): main RAM at each listed frame -> SR_RAMDUMP_DIR/ram_<frame>.bin
          if (rl_) { char k_[16]; snprintf(k_, sizeof k_, ",%d,", i); std::string l_ = std::string(",") + rl_ + ",";
            if (l_.find(k_) != std::string::npos) { std::string fn_ = std::string(getenv("SR_RAMDUMP_DIR") ? getenv("SR_RAMDUMP_DIR") : ".") + "/ram_" + std::to_string(i) + (getenv("SR_RAMDUMP_PERW") ? std::string("_") + (getenv("SR_CLIPX") ? getenv("SR_CLIPX") : "0") + "_" + (getenv("SR_A_HALF") ? getenv("SR_A_HALF") : "0") : std::string()) + ".bin"; FILE* f_ = fopen(fn_.c_str(), "wb"); if (f_) { fwrite(nds.MainRAM, 1, 0x400000 + melonDS::ExtMainRAM, f_); fclose(f_); } if (getenv("SR_RAMDUMP_DTCM")) { FILE* g_ = fopen((fn_ + ".dtcm").c_str(), "wb"); if (g_) { fwrite(nds.ARM9.DTCM, 1, 0x4000, g_); fclose(g_); } } if (getenv("SR_RAMDUMP_VRAM")) { FILE* g_ = fopen((fn_ + ".vram").c_str(), "wb"); if (g_) {   /* Phase 2 probe: OBJ VRAM A (256 KB) + B (128 KB), OAM (2 KB), OBJ palettes (2 x 512 B) */
                for (u32 a_ = 0; a_ < 0x40000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06400000 + a_); fwrite(&v_, 2, 1, g_); } for (u32 a_ = 0; a_ < 0x20000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06600000 + a_); fwrite(&v_, 2, 1, g_); }
                fwrite(nds.GPU.OAM, 1, 0x800, g_); fwrite(&nds.GPU.Palette[0x200], 1, 512, g_); fwrite(&nds.GPU.Palette[0x600], 1, 512, g_); fclose(g_); } } } } }
        { static const char* pl_ = getenv("SR_P2_LOG"); static std::string pn_ = pl_ ? (std::string(pl_) + (getenv("SR_P2_LOGONLY") ? std::string(".") + (getenv("SR_CLIPX") ? getenv("SR_CLIPX") : "0") + "_" + (getenv("SR_A_HALF") ? getenv("SR_A_HALF") : "0") : std::string())) : std::string(); static FILE* pf_ = (pl_ && gP2N) ? fopen(pn_.c_str(), "wb") : nullptr; if (!pf_ && pl_ && gP2N) pf_ = fopen(pn_.c_str(), "wb");   // Phase 2: per frame
          if (pf_) { std::vector<P2Ent> lg_; if (getenv("SR_P2_LOGRAW")) lg_ = gP2Ents; else for (int e_ = 0; e_ < 2; e_++) lg_.insert(lg_.end(), gP2Done[e_].begin(), gP2Done[e_].end());   // completed lists (SR_P2_LOGRAW: per emulated frame)
            for (auto& x_ : lg_) if (x_.a0 & 0x100) { const u8* g_ = &nds.GPU.OAM[(x_.mgr & 1) * 1024 + ((x_.a1 >> 9) & 31) * 32]; for (int k = 0; k < 4; k++) x_.aff[k] = *(const s16*)(g_ + 6 + 8 * k); }
            u32 n_ = (u32)lg_.size(), on_ = gP2On; fwrite(&i, 4, 1, pf_); fwrite(&on_, 4, 1, pf_); fwrite(&n_, 4, 1, pf_); if (n_) { std::vector<u8> pk_; p2Pack(lg_, pk_); fwrite(pk_.data(), P2OUT, n_, pf_); }
            static const int vf0_ = getenv("SR_P2_VRAM_FROM") ? atoi(getenv("SR_P2_VRAM_FROM")) : -1, vf1_ = getenv("SR_P2_VRAM_TO") ? atoi(getenv("SR_P2_VRAM_TO")) : -1; u32 hv_ = (i >= vf0_ && i <= vf1_) ? 1 : 0;
            { static std::vector<std::pair<int, int>> rg_; static bool p_ = false; if (!p_) { p_ = true; if (const char* r_ = getenv("SR_P2_VRAM")) { const char* q_ = r_; while (*q_) { int a_, b_; if (sscanf(q_, "%d-%d", &a_, &b_) == 2) rg_.push_back({a_, b_}); const char* c_ = strchr(q_, ','); if (!c_) break; q_ = c_ + 1; } } }
              for (auto& r_ : rg_) if (i >= r_.first && i <= r_.second) hv_ = 1; }   // SR_P2_VRAM=a-b,c-d: frames with VRAM
            fwrite(&hv_, 4, 1, pf_);
            if (hv_) { u32 dc_ = nds.GPU.GPU2D_A.DispCnt; fwrite(&dc_, 4, 1, pf_); for (u32 a_ = 0; a_ < 0x40000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06400000 + a_); fwrite(&v_, 2, 1, pf_); } fwrite(&nds.GPU.Palette[0x200], 1, 512, pf_); fwrite(nds.GPU.OAM, 1, 0x400, pf_); u32 dcb_ = nds.GPU.GPU2D_B.DispCnt; fwrite(&dcb_, 4, 1, pf_); for (u32 a_ = 0; a_ < 0x20000; a_ += 2) { u16 v_ = nds.ARM9Read16(0x06600000 + a_); fwrite(&v_, 2, 1, pf_); } fwrite(&nds.GPU.Palette[0x600], 1, 512, pf_); }
            fflush(pf_); if (i % 300 == 0) fprintf(stderr, "P2 f%d on %d cnt %u %u %u %u %u %u %u\n", i, (int)gP2On, gP2Cnt[0], gP2Cnt[1], gP2Cnt[2], gP2Cnt[3], gP2Cnt[4], gP2Cnt[5], gP2Cnt[6]); if (i % 300 == 0) fprintf(stderr, "P2 no-slot %u\n", gP2Cnt[7]); if (i % 300 == 0 && !gP2Probe.empty()) { fprintf(stderr, "PROBE f%d", i); for (auto& kv : gP2ProbeLR) fprintf(stderr, " %08x<%08x:%u", (u32)(kv.first >> 32), (u32)kv.first, kv.second); fprintf(stderr, "\n"); } if (i % 300 == 0 && getenv("SR_P2_DBG")) { for (auto& h : gP2Gen) fprintf(stderr, " %08x:%d:%u/%u", h.pc, h.act, h.pass, h.hits); fprintf(stderr, "\n"); } } gP2Ents.clear(); gP2Last.clear(); if (!gP2On) for (int e_ = 0; e_ < 2; e_++) { gP2Cur[e_].clear(); gP2Done[e_].clear(); gP2LastSlot[e_] = 0; }
          { static const bool off_ = getenv("SR_P2_NOLATEFIX") != nullptr; static const bool lg_ = getenv("SR_P2_LATELOG") != nullptr;   // m194 (user: Rush 1's giant goal ring sometimes drawn in broken strips):
            // when the game finishes a sprite list late, the next list has not started by the end of the emulated frame, so the capture still had the
            // previous list while the hardware OAM (and the sprite graphics just uploaded) already showed this one. If the list being built matches the
            // hardware OAM entry for entry (tile / palette / size words), it is complete: use it now (the next list then starts a new one).
            if (!off_) for (int e_ = 0; e_ < 2; e_++) { if (gP2Cur[e_].empty() || gP2Cur[e_].size() != gP2CurS[e_].size()) continue;
                std::multiset<u32> hw_, cu_; for (int k = 0; k < 128; k++) { const u16* o_ = (const u16*)&nds.GPU.OAM[e_ * 1024 + k * 8]; if ((o_[0] & 0x300) != 0x200) hw_.insert(o_[2] | ((u32)(o_[1] & 0xC000) << 16) | ((u32)(o_[0] & 0xC000) << 2)); }
                for (auto& x_ : gP2Cur[e_]) cu_.insert(x_.a2 | ((u32)(x_.a1 & 0xC000) << 16) | ((u32)(x_.a0 & 0xC000) << 2));
                std::multiset<u32> dn_; for (auto& x_ : gP2Done[e_]) dn_.insert(x_.a2 | ((u32)(x_.a1 & 0xC000) << 16) | ((u32)(x_.a0 & 0xC000) << 2));
                if (cu_ == hw_ && dn_ != hw_ && gP2Cur[e_].size() <= 128) { p2Post(e_); gP2DoneF[e_] = gFrameI; gP2DoneV[e_][0] = gP2CurV[e_][0]; gP2DoneV[e_][1] = gP2CurV[e_][1]; gP2CurV[e_][0] = gViewNow[0]; gP2CurV[e_][1] = gViewNow[1]; gP2Done[e_].swap(gP2Cur[e_]); gP2Cur[e_].clear(); gP2CurS[e_].clear(); gP2LastSlot[e_] = 0; gP2CycBase[e_] = 0;
                    if (lg_) fprintf(stderr, "P2LATE f%d e%d: list in progress taken (%d entries)\n", i, e_, (int)gP2Done[e_].size()); } } }
          for (int e_ = 0; e_ < 2; e_++) { std::vector<P2Ent> v_ = gP2Done[e_]; if (!getenv("SR_P2_NOFIX")) v_.insert(v_.end(), gP2Fix[e_].begin(), gP2Fix[e_].end()); std::stable_sort(v_.begin(), v_.end(), [](const P2Ent& a, const P2Ent& b) { return (a.pad & 0xFF) < (b.pad & 0xFF); }); gP2Last.insert(gP2Last.end(), v_.begin(), v_.end()); }   // OAM order = the game's sort buckets (Rush Adventure / Colors), then insertion (m193: the bucket is the low byte only; the high byte is the virtual palette, m190 sorted on it and moved those sprites behind others)
          { static s32 vh_[4][2] = {{(s32)0x80000000, (s32)0x80000000}, {(s32)0x80000000, (s32)0x80000000}, {(s32)0x80000000, (s32)0x80000000}, {(s32)0x80000000, (s32)0x80000000}}; for (int k = 3; k > 0; k--) { vh_[k][0] = vh_[k - 1][0]; vh_[k][1] = vh_[k - 1][1]; } vh_[0][0] = gViewNow[0]; vh_[0][1] = gViewNow[1];
            static const int vl_ = getenv("SR_P2_VIEWLAG") ? atoi(getenv("SR_P2_VIEWLAG")) : (isSRA ? 1 : 0);   // (the compositor draws the level with the view sent vlag - 1 frames before this one: Rush 1 / Colors 0, Rush Adventure 1)
            const s32 vx0_ = vh_[std::min(3, std::max(0, vl_))][0], vy0_ = vh_[std::min(3, std::max(0, vl_))][1];   // m212 (user: sprites vibrating 1-2 px against the level at speed): a sprite list can be built
            // across an emulated-frame boundary, so some of its entries were placed with the previous frame's view. Each entry carries the
            // view it was placed with; all are moved to this frame's view (the one the level is drawn with). SR_P2_NOVIEWFIX=1: old.
            if (gGameK == 0 && !getenv("SR_R1_CVFIX_OLD")) {                     // m238 (scan, Altitude Limit 2: a 3 px step in a laser beam): a list built across a frame
              std::map<u64, std::vector<u32>> gc_;                              //  boundary can tag pieces with the new view although their place was computed with the old
              for (u32 k_ = 0; k_ < gP2Last.size(); k_++) { const P2Ent& x_ = gP2Last[k_]; if (!(x_.mgr & 0x1000u) || ((x_.a0 >> 14) & 3) == 3) continue;   //  one (same screen row as
                gc_[((u64)(x_.a0 & 0xC300) << 32) ^ ((u64)(x_.a1 & 0xC000) << 16) ^ ((u64)(x_.a2 >> 10) << 4) ^ (x_.mgr & 1)].push_back(k_); }   //  their old-view mates, world row 1-4 px off
              for (auto& kv_ : gc_) { auto& v_ = kv_.second; if (v_.size() < 4) continue;   //  the rest of the row). In a row of >= 4 equal pieces, a piece off the row's
                std::map<s32, int> cnt_; for (u32 k_ : v_) cnt_[gP2Last[k_].y]++;   //  most common world row takes the view of its edge-to-edge neighbour on its own screen row that is on it
                static const u8 W3_[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}; const P2Ent& f3_ = gP2Last[v_[0]]; const s32 w3_ = W3_[(f3_.a0 >> 14) & 3][(f3_.a1 >> 14) & 3] * (((f3_.a0 & 0x300) == 0x300) ? 2 : 1);
                for (auto& cy_ : cnt_) { const s32 yw_ = cy_.first; int line_ = 0, best_ = 0; s32 mode_ = yw_;
                  for (auto& c2_ : cnt_) if (std::abs(c2_.first - yw_) <= 4) { line_ += c2_.second; if (c2_.second > best_) { best_ = c2_.second; mode_ = c2_.first; } }
                  if (line_ < 4 || yw_ == mode_ || cy_.second * 2 >= line_) continue;
                  for (u32 k_ : v_) { P2Ent& x_ = gP2Last[k_]; if (x_.y != yw_) continue; const s32 sy_ = x_.y - x_.cvy;
                    for (u32 j_ : v_) { const P2Ent& m_ = gP2Last[j_]; if (m_.y != mode_ || m_.y - m_.cvy != sy_ || (m_.cvx == x_.cvx && m_.cvy == x_.cvy) || std::abs(std::abs((x_.x - x_.cvx) - (m_.x - m_.cvx)) - w3_) > 1) continue;   // (its edge-to-edge neighbour)
                      x_.x += m_.cvx - x_.cvx; x_.y += m_.cvy - x_.cvy; x_.cvx = m_.cvx; x_.cvy = m_.cvy; break; } } } } }
            static const bool rowOff_ = getenv("SR_P2_ROWWORLD") != nullptr;   // m215 (sweep: Altitude Limit cloud bank tiles mid-view since m212): screen-wide rows of equal tiles
            std::vector<u8> row_(gP2Last.size(), 0);                            // laid edge to edge across the DS screen (cloud bank, water lines) are screen decorations; the
            std::vector<s32> rx_(gP2Last.size()), ry_(gP2Last.size());           // (a row the game built across a frame boundary has pieces from two frames, 1-3 px apart: they are
            if (!rowOff_) {                                                     //  snapped onto the newer pieces' grid, so the compositor sees one row)
              static const u8 W_[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}};
              std::map<u64, std::vector<u32>> g_; std::vector<s32> sx_(gP2Last.size()), sy_(gP2Last.size());
              for (u32 k_ = 0; k_ < gP2Last.size(); k_++) { const P2Ent& x_ = gP2Last[k_]; const bool st_ = (x_.mgr & 0x1000u) != 0; sx_[k_] = st_ ? x_.x - x_.cvx : x_.x; sy_[k_] = st_ ? x_.y - x_.cvy : x_.y; }
              for (u32 k_ = 0; k_ < gP2Last.size(); k_++) { const P2Ent& x_ = gP2Last[k_]; if ((x_.mgr & 0x100u) || ((x_.a0 >> 14) & 3) == 3) continue;   // (entries left in screen terms - next to the player, HUD-like - count too)
                g_[((u64)(x_.a0 & 0xC300) << 32) ^ ((u64)(x_.a1 & 0xC000) << 16) ^ ((u64)(x_.a2 >> 10) << 4) ^ (x_.mgr & 1)].push_back(k_); }
              const s32 xl_ = gP2Centre ? gP2XL : 0;
              for (auto& kv_ : g_) { auto& v_ = kv_.second; if (v_.size() < 4) continue;
                const P2Ent& f_ = gP2Last[v_[0]]; const s32 w_ = W_[(f_.a0 >> 14) & 3][(f_.a1 >> 14) & 3] * (((f_.a0 & 0x300) == 0x300) ? 2 : 1);
                std::sort(v_.begin(), v_.end(), [&](u32 a, u32 b) { return sy_[a] < sy_[b]; });
                size_t a_ = 0; for (size_t b_ = 1; b_ <= v_.size(); b_++) {
                  if (b_ < v_.size() && sy_[v_[b_]] - sy_[v_[b_ - 1]] <= 3) continue;
                  if (b_ - a_ >= 4) {                                           // one line (screen rows within 3 px): reference = a piece built with the newest view
                    u32 r_ = v_[a_]; for (size_t c_ = a_; c_ < b_; c_++) if (!(gP2Last[v_[c_]].mgr & 0x1000u) || (gP2Last[v_[c_]].cvx == gViewNow[0] && gP2Last[v_[c_]].cvy == gViewNow[1])) { r_ = v_[c_]; break; }
                    const s32 xr_ = sx_[r_], yr_ = sy_[r_];
                    std::vector<std::pair<s32, u32>> xs_;
                    for (size_t c_ = a_; c_ < b_; c_++) { const s32 s_ = sx_[v_[c_]]; const s32 q_ = (s32)std::lround((double)(s_ - xr_) / w_);
                      if (std::abs(s_ - (xr_ + q_ * w_)) <= 4) xs_.push_back({xr_ + q_ * w_, v_[c_]}); }
                    std::sort(xs_.begin(), xs_.end()); xs_.erase(std::unique(xs_.begin(), xs_.end(), [](const std::pair<s32, u32>& p, const std::pair<s32, u32>& q) { return p.first == q.first; }), xs_.end());
                    size_t c0_ = 0; for (size_t c1_ = 1; c1_ <= xs_.size(); c1_++) if (c1_ == xs_.size() || xs_[c1_].first - xs_[c1_ - 1].first != w_) {
                      if (c1_ - c0_ >= 4 && xs_[c0_].first <= xl_ && xs_[c1_ - 1].first + w_ >= xl_ + 256) for (size_t c_ = c0_; c_ < c1_; c_++) { row_[xs_[c_].second] = 1; rx_[xs_[c_].second] = xs_[c_].first; ry_[xs_[c_].second] = yr_; }
                      c0_ = c1_; }
                    if (gGameK == 0 && !getenv("SR_R1_ROWMATE_OLD")) { bool any_ = false; for (size_t c_ = a_; c_ < b_; c_++) any_ |= row_[v_[c_]] != 0;   // m238 (scan, Altitude Limit 2:
                      if (any_) for (size_t c_ = a_; c_ < b_; c_++) if (!row_[v_[c_]]) { row_[v_[c_]] = 1; rx_[v_[c_]] = sx_[v_[c_]]; ry_[v_[c_]] = yr_; } }   //  a beam's end pieces off the row's 32 px grid stayed in world terms, 1-3 px
                  }                                                             //  off the screen-terms row while the camera moved): pieces of the row's line go with it
                  a_ = b_; } } }
            static const bool nobjOff_ = getenv("SR_P2_NEAROBJOFF") != nullptr;
            static const bool colVKOld_ = getenv("SR_COL_VK_OLD") != nullptr; static const bool colLVOld_ = getenv("SR_COL_LV_OLD") != nullptr; static const int colVKR_ = getenv("SR_COL_VKR") ? atoi(getenv("SR_COL_VKR")) : 0;   // m261 (0 round, 1 floor, 2 ceil)
            std::unordered_set<u32> gNearObj; for (auto& x_ : gP2Last) if (x_.nearP) gNearObj.insert(x_.mgr >> 16);
            for (u32 k_ = 0; k_ < gP2Last.size(); k_++) { P2Ent& x_ = gP2Last[k_]; if (row_[k_]) { x_.x = rx_[k_]; x_.y = ry_[k_]; } if (!(x_.mgr & 0x1000u)) continue;
              if (row_[k_]) { x_.x = rx_[k_]; x_.y = ry_[k_]; }
              else if (!nobjOff_ && gP2ObjId && (x_.mgr >> 16) != 0xFFFFu && gNearObj.count(x_.mgr >> 16)) { x_.x -= x_.cvx; x_.y -= x_.cvy; }   // m220 (user: Colors boost aura distorted): an object's
                                                                                  //  pieces all in screen terms when any piece is next to the player (the aura is 4 cells; cells
                                                                                  //  > 32 px from the player went to world terms, the others not: the aura split while moving)
              else if (gGameK == 2 && !colVKOld_) {                              // m261 (user: Colors level sprites vibrate against the level): the stored x is the
                const bool lv_ = !colLVOld_ && gP2DoneV[0][0] != 0;                 // m261b: to the view engine A's list was built with (the compositor draws a Colors frame
                const s32 v0_ = lv_ ? gP2DoneV[0][0] : (vx0_ != (s32)0x80000000) ? vx0_ : gViewNow[0];    //  with it: those sprites keep the game's own screen x)   //  sprite's SCREEN x (squeezed: 340 world px in 256) + the view in WORLD px; the plain
                { static const bool cl_ = getenv("SR_COL_CAMLOG") != nullptr; static int cn_ = 0; if (cl_ && cn_++ % 40 == 0) fprintf(stderr, "COLCAM f%d ccx %.3f cvx %d v0 %d\n", gFrameI, x_.ccx / 4096.0, x_.cvx, v0_); }
                const s64 n_ = (s64)(x_.cvx - v0_) * 256;                           //  subtraction moved sprites by the view's change 1:1 where the level moves 256/340 of it
                const s32 d_ = colVKR_ == 1 ? (s32)((n_ >= 0 ? n_ : n_ - (gColPa - 1)) / gColPa) : colVKR_ == 2 ? (s32)((n_ >= 0 ? n_ + (gColPa - 1) : n_) / gColPa) : (s32)((n_ >= 0 ? n_ + gColPa / 2 : n_ - gColPa / 2) / gColPa);   //  (25 % off: up to ~3 px at speed);
                x_.x = (x_.x - x_.cvx) + d_; x_.y -= lv_ ? gP2DoneV[0][1] : (vy0_ != (s32)0x80000000) ? vy0_ : gViewNow[1]; }   //  now screen x + the view change in screen px. SR_COL_VK_OLD=1: old
              else { x_.x -= (vx0_ != (s32)0x80000000) ? vx0_ : gViewNow[0]; x_.y -= (vy0_ != (s32)0x80000000) ? vy0_ : gViewNow[1]; }
              x_.mgr &= ~0x1000u; } }
          if (!getenv("SR_P2_NOVIEWMARK")) { P2Ent mk_{gP2DoneV[0][0], gP2DoneV[0][1], 0x0200, 0, 0, 0, 0xFFFF0C00u, {0, 0, 0, 0}}; gP2Last.push_back(mk_); }   // m212: marker (hidden entry): the view engine A's list was built with
          for (auto& x_ : gP2Last) { if ((x_.a0 & 0x100) && !(x_.mgr & 0x200)) { const u8* g_ = &nds.GPU.OAM[(x_.mgr & 1) * 1024 + ((x_.a1 >> 9) & 31) * 32]; for (int k = 0; k < 4; k++) x_.aff[k] = *(const s16*)(g_ + 6 + 8 * k); } x_.mgr &= ~0x200u; } }   // (m171: entries whose parameters were read from their own list keep them)
          if (getenv("SR_P2SYNC") && !gP2Last.empty()) {   // debug: which hardware OAM (this frame / last frame) matches the captured list (tile / palette words)
            static std::multiset<u32> prev_; std::multiset<u32> cur_, cap_; for (int k = 0; k < 128; k++) { const u16* o_ = (const u16*)&nds.GPU.OAM[k * 8]; if ((o_[0] & 0x300) != 0x200) cur_.insert(o_[2] | ((u32)(o_[1] & 0xC000) << 16)); }
            for (auto& e : gP2Last) if (!(e.mgr & 1)) cap_.insert(e.a2 | ((u32)(e.a1 & 0xC000) << 16));
            auto ov_ = [&](const std::multiset<u32>& h_) { int n_ = 0; std::multiset<u32> t_ = h_; for (u32 v : cap_) { auto it = t_.find(v); if (it != t_.end()) { n_++; t_.erase(it); } } return n_; };
            fprintf(stderr, "P2SYNC f%d cap %d hw %d match-this %d match-prev %d\n", i, (int)cap_.size(), (int)cur_.size(), ov_(cur_), ov_(prev_)); prev_ = cur_; }
          { static std::vector<P2Ent> keep_; if (!gPause) keep_ = gP2Last; else if (!getenv("SR_P2_NOPAUSEKEEP") && gP2Last.size() * 2 < keep_.size()) gP2Last.insert(gP2Last.end(), keep_.begin(), keep_.end()); }   // m141: paused, the game builds only the pause menu's sprites (the DS keeps showing the stage's): the last stage list stays under it   // affine params: the engine's OAM (the game's manager flushes its param table there)   // completed lists only (a list can straddle two emulated frames)
        if (getenv("SR_P2OVERLAP") && i % 10 == 0 && !gP2Last.empty()) {   // debug (m176): captured engine-A sprites drawing the same graphics bytes from far apart
            static const int sw_[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}, sh_[3][4] = {{8, 16, 32, 64}, {8, 8, 16, 32}, {16, 32, 32, 64}};
            const u32 unit_ = 32u << ((nds.GPU.GPU2D_A.DispCnt >> 20) & 3); struct R_ { u32 a, b; s32 x, y; u16 t; }; std::vector<R_> rs_;
            for (auto& e : gP2Last) { if (e.mgr & 1) continue; const int shp = (e.a0 >> 14) & 3, sz = (e.a1 >> 14) & 3; if (shp == 3) continue; const u32 by_ = sw_[shp][sz] * sh_[shp][sz] / ((e.a0 & 0x2000) ? 1 : 2); const u32 a = (e.a2 & 0x3FF) * unit_; rs_.push_back({a, a + by_, e.x, e.y, (u16)(e.a2 & 0x3FF)}); }
            int n_ = 0; for (size_t p = 0; p < rs_.size(); p++) for (size_t q = p + 1; q < rs_.size(); q++) { const auto& A = rs_[p]; const auto& B = rs_[q]; if (A.a < B.b && B.a < A.b && A.t != B.t && (abs(A.x - B.x) > 96 || abs(A.y - B.y) > 96)) { if (n_++ < 4) fprintf(stderr, "P2OVL f%d t %x@%d,%d [%x-%x) t %x@%d,%d [%x-%x)\n", i, A.t, A.x, A.y, A.a, A.b, B.t, B.x, B.y, B.a, B.b); } }
            if (n_) fprintf(stderr, "P2OVL f%d total %d of %zu\n", i, n_, rs_.size());
            int na_ = 0; u32 grp_ = 0; int far_ = 0; std::vector<std::pair<int, std::pair<s32, s32>>> gs_;
            for (auto& e : gP2Last) { if (e.mgr & 1) continue; if (!(e.a0 & 0x100)) continue; na_++; const int g = (e.a1 >> 9) & 31; grp_ |= 1u << g;
                for (auto& h : gs_) if (h.first == g && (abs(h.second.first - e.x) > 128 || abs(h.second.second - e.y) > 128)) far_++; gs_.push_back({g, {e.x, e.y}}); }
            if (na_) fprintf(stderr, "P2AFF f%d affine %d groups %d far-shared %d\n", i, na_, __builtin_popcount(grp_), far_);
            { u32 banks_ = 0; std::map<u16, u32> tp_; for (auto& e : gP2Last) { if (e.mgr & 1) continue; if (e.a0 & 0x2000) continue; const u32 b_ = 1u << ((e.a2 >> 12) & 15); banks_ |= b_; tp_[e.a2 & 0x3FF] |= b_; }   // m177: 4-bit sprites: palette banks in use, graphics drawn with more than one bank
              int multi_ = 0; for (auto& t : tp_) if (__builtin_popcount(t.second) > 1) { if (multi_++ < 3) { fprintf(stderr, "P2PAL f%d tile %x banks %04x:", i, t.first, t.second); for (auto& e : gP2Last) if (!(e.mgr & 1) && (e.a2 & 0x3FF) == t.first) fprintf(stderr, " [%08x b%d %d,%d]", e.mgr, (e.a2 >> 12) & 15, e.x, e.y); fprintf(stderr, "\n"); } }
              fprintf(stderr, "P2PAL f%d banks %04x (%d) tiles %zu multi %d\n", i, banks_, __builtin_popcount(banks_), tp_.size(), multi_); } }
            if (getenv("SR_VPDUMP") && i == atoi(getenv("SR_VPDUMP")) && gPalN) { fprintf(stderr, "VPDUMP f%d real:", i); for (int t = 3; t < 16; t++) fprintf(stderr, " %d=%d/%d", t, *(s16*)vpM(gVC.ids + 4 * t), *(s16*)vpM(gVC.ids + 2 + 4 * t)); fprintf(stderr, "\nVPDUMP virtual:"); for (int k = 0; k < VP_N; k++) if (gVP[k].ref > 0) fprintf(stderr, " %d=%d/%d", k, gVP[k].id, gVP[k].ref); fprintf(stderr, "\n"); }   // debug (m193)
            { static const char* pd_ = getenv("SR_P2DUMP"); static int pa_ = pd_ ? atoi(pd_) : -1, pb_ = pd_ && strchr(pd_, '-') ? atoi(strchr(pd_, '-') + 1) : pa_; if (pd_ && i >= pa_ && i <= pb_) for (auto& e : gP2Last) fprintf(stderr, "P2E f%d %d,%d a0 %04x a1 %04x a2 %04x tile %x pal %d pad %04x mgr %08x aff %d %d %d %d\n", i, e.x, e.y, e.a0, e.a1, e.a2, e.a2 & 0x3FF, (e.a2 >> 12) & 15, e.pad, e.mgr, e.aff[0], e.aff[1], e.aff[2], e.aff[3]); }
        { static const char* of_ = getenv("SR_OAMFULL"); static FILE* ff = of_ ? fopen(of_, "w") : nullptr; if (ff && (i % 10 == 0 || getenv("SR_OAMFULL_ALL"))) {   // debug: full OAM per engine
            for (int e = 0; e < 2; e++) for (int k = 0; k < 128; k++) { u16* o = (u16*)&nds.GPU.OAM[e * 1024 + k * 8]; if ((o[0] & 0x300) == 0x200) continue; fprintf(ff, "%d %d %d %04x %04x %04x\n", i, e, k, o[0], o[1], o[2]); } fflush(ff); } }
        { static const char* oa2_ = getenv("SR_OAMALL"); static FILE* of2_ = (oa2_ && !getenv("SR_A_HALF")) ? fopen((std::string(oa2_) + "." + std::to_string(getpid())).c_str(), "w") : nullptr;   // debug (Addendum 134): every sprite of both engines, every frame
          if (of2_) { for (int e_ = 0; e_ < 2; e_++) for (int k_ = 0; k_ < 128; k_++) { u16* o_ = (u16*)&nds.GPU.OAM[e_ * 1024 + k_ * 8]; if ((o_[0] & 0x300) == 0x200) continue; fprintf(of2_, "%d %d %d %04x %04x %04x\n", i, e_, k_, o_[0], o_[1], o_[2]); } fflush(of2_); } }
        { static const char* ol = getenv("SR_OAMLOG"); static FILE* of = ol ? fopen(ol, "w") : nullptr; if (of) { int n[2] = {0, 0}; for (int e = 0; e < 2; e++) for (int k = 0; k < 128; k++) { u16 a0 = *(u16*)&nds.GPU.OAM[e * 1024 + k * 8]; if ((a0 & 0x300) != 0x200) n[e]++; } fprintf(of, "%d %d\n", n[0], n[1]); fflush(of); } }   // OAM entries in use per engine (Addendum 36)
        { static const char* od = getenv("SR_OAMDUMP"); static FILE* odf = od ? fopen(getenv("SR_OAMDUMP_PID") ? (std::string(od) + "." + std::to_string(getpid())).c_str() : od, "wb") : nullptr; if (odf) { fwrite(&i, 4, 1, odf); fwrite(nds.GPU.OAM, 1, 2048, odf); fwrite(nds.MainRAM + (0x0236AADC - 0x02000000), 1, 8, odf); fflush(odf); } }   // raw OAM per frame + DS camera (debug)
        auto& A = nds.GPU.GPU2D_A; auto& B = nds.GPU.GPU2D_B;
        if (getenv("SR_AFFLOG") && i % 50 == 0) fprintf(stderr, "AFF f%d A pa/pb/pc/pd %d %d %d %d | %d %d %d %d ref %d,%d %d,%d B %d %d %d %d\n", i, A.BGRotA[0], A.BGRotB[0], A.BGRotC[0], A.BGRotD[0], A.BGRotA[1], A.BGRotB[1], A.BGRotC[1], A.BGRotD[1], A.BGXRef[0], A.BGYRef[0], A.BGXRef[1], A.BGYRef[1], B.BGRotA[0], B.BGRotD[0], B.BGRotA[1], B.BGRotD[1]);   // debug (Addendum 90): affine BG parameters
        s32 hdr[32] = {0x57445246, i, rd(0x236aadc), rd(0x236aae0), rd(0x236ab44), (s32)nds.PowerControl9, (s32)A.DispCnt, (s32)B.DispCnt,
            (s32)A.BGCnt[0], (s32)A.BGCnt[1], (s32)A.BGCnt[2], (s32)A.BGCnt[3], (s32)A.BGXPos[1], (s32)A.BGYPos[1], (s32)B.BGXPos[1], (s32)B.BGYPos[1],
            rd(JA(0x20DAA0D) - 0 ) , 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
        hdr[18] = rd(0x22c457c); hdr[19] = viewOn ? 1 + 2 * (getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0) : 0; { u32 tg = rd(0x236ac60); bool okp = tg >= 0x02000000 && tg < 0x023fff00;   /* camera follow target (Addendum 35): the player struct in most stages, the skydiving Sonic in Altitude Limit */
          s32 tx = okp ? rd(tg + 0x10) : 0, ty = okp ? rd(tg + 0x14) : 0;
          s32 cx = rd(0x236aadc), cy = rd(0x236aae0), cyb = rd(0x236ab44);   /* DS cameras (24.8): engine A, engine B */
          bool inA = tx >= cx - 32 * 256 && tx < cx + 288 * 256 && ((ty >= cy - 32 * 256 && ty < cy + 224 * 256) || (ty >= cyb - 32 * 256 && ty < cyb + 224 * 256));
          /* m34: use the camera target only while it is on a DS screen; it can briefly point at another object (enemy), which made the view jump */
          /* m124 (user video, Altitude Limit free fall: three frames of the tower interior): a fast fall can leave the DS cameras behind, inA is then false and the
             fallback store 0x2090b60/64 held (64, 0), which sent the view to the level's top-left corner. A target that is only slightly away from the last
             good position is still Sonic: use it. SR_NO_TGTNEAR=1: old behaviour. */
          static bool haveLast_ = false; static s32 lastX_ = 0, lastY_ = 0;
          bool near_ = okp && haveLast_ && !getenv("SR_NO_TGTNEAR") && std::abs(tx - lastX_) <= 128 * 256 && std::abs(ty - lastY_) <= 128 * 256;
          bool useT_ = okp && (inA || near_);
          if (useT_) { lastX_ = tx; lastY_ = ty; haveLast_ = true; }
          hdr[20] = useT_ ? tx : rd(JA(0x2090b60)); hdr[21] = useT_ ? ty : rd(JA(0x2090b64)); } hdr[22] = nds.MainRAM[0x022C45A4 - 0x02000000]; hdr[23] = *(u16*)(nds.MainRAM + (JA(0x02090B6E) - 0x02000000)) | ((s32)*(u16*)(nds.MainRAM + (0x0236AB3A - 0x02000000)) << 16);   /* m201: high half = the level's water row (Water Palace 1 = 2112, 2 = 1982) */   // lives, rings   // view mode applied this frame; Sonic world X/Y (24.8)
         if (gSuperStrip == 2 || (gSuperStrip == 1 && i - gSuperStripAt >= 2)) { Savestate st; nds.DoSavestate(&st); if (!st.Error) { std::ofstream o(gSuperSaveFn, std::ios::binary); o.write((const char*)st.Buffer(), st.Length()); fprintf(stderr, "state saved: %s (%u bytes, stock model)\n", gSuperSaveFn.c_str(), st.Length()); } gSuperStrip = 0; }
         hdr[26] = superOn; hdr[27] = getenv("SR_OFF3_NOW") ? Off3 : getenv("SR_OFF3_PREV") ? Off3Shown : melonDS::ShownShift3DY;   /* Addendum 122: the band offset the displayed 3D was built with */ hdr[28] = nds.MainRAM[0x022C4560 - 0x02000000];   // character (0 Sonic, 1 Blaze) for the Super recolour (Addendum 55) hdr[24] = nds.GPU.MasterBrightnessA; hdr[25] = nds.GPU.MasterBrightnessB;
        memcpy(&hdr[16], nds.MainRAM + (JA(0x20DAA0D) - 0x02000000), 8);   // stage tag, e.g. "z11.dc"
        if (isSRA) {   // Addendum 67: Rush Adventure header (positions converted 20.12 -> 24.8 as the compositor expects)
            auto rdS = [&](u32 a) -> s32 { return *(s32*)(nds.MainRAM + (mo9(a) & ~3u)); };
            hdr[2] = rdS(JA(0x02133ACC)) >> 4; hdr[3] = rdS(JA(0x02133AD0)) >> 4; hdr[4] = rdS(JA(0x02133B40)) >> 4;
            // Addendum 75: player = the candidate struct (0x0213F880 stages, 0x0213F928 tutorial) whose position lies near the game camera; else camera centre
            s32 ccx = rdS(JA(0x02133ACC)) >> 12, ccy = rdS(JA(0x02133AD0)) >> 12; s32 px_ = ccx + 128, py_ = ccy + 112;
            u32 pS_ = 0; for (u32 n_ = JA(0x0213F7E4); n_ < kSraTaskEnd; n_ += 0x1C) if ((u32)rdS(n_ + 8) == 0x02009AF8 || (u32)rdS(n_ + 8) == 0x02009C24) { u32 w_ = (u32)rdS(n_ + 0x10); if (inRam9(w_) && (u32)rdS(w_ + 0x10) == 0x5544 && (u32)rdS(w_ + 0x14) == 0x804) {   /* Addendum 83: 0x02009C24 = the boss-arena player task (same struct) */ pS_ = w_; break; } }   // Addendum 79: player task slot varies
            for (u32 pl : {pS_, (u32)rdS(JA(0x0213F880)), (u32)rdS(JA(0x0213F928))}) { if (!inRam9(pl)) continue;
                s32 x_ = rdS(pl + 0x64) >> 12, y_ = rdS(pl + 0x68) >> 12;
                if (x_ > ccx - 64 && x_ < ccx + 320 && y_ > ccy - 300 && y_ < ccy + 500) { px_ = x_; py_ = y_; break; } }
            hdr[20] = px_ * 256; hdr[21] = py_ * 256;
            hdr[18] = 0; hdr[22] = (s32)sraPF; hdr[23] = *(s16*)(nds.MainRAM + (JA(0x02133B36) - 0x02000000));   /* m201: the level's water row */ hdr[26] = sraSuper; hdr[31] = gSraModelSwap ? 1 : 0; hdr[27] = 0; hdr[28] = nds.MainRAM[JA(0x02139458) - 0x02000000] == 1;   /* Addendum 79: Blaze (G+4) -> Burning Blaze recolour */
            hdr[19] = sraView ? 1 + 2 * (getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0) : 0;
            memset(&hdr[16], 0, 8); memcpy(&hdr[16], sraTag, 8);
        }
        if (isColors) {   // Addendum 90: Colors header (20.12 -> 24.8): cameras engine A X/Y, engine B Y; player; tag
            auto rdC = [&](u32 a) -> s32 { return *(s32*)(nds.MainRAM + (mo9(a) & ~3u)); };   /* m191: extended RAM too */ const u32 CB = JA(0x02163EC4);
            hdr[2] = rdC(CB + 0x2C) >> 4; hdr[3] = rdC(CB + 0x30) >> 4; hdr[4] = rdC(CB + 0x38) >> 4;
            u32 PO = (u32)rdC(JA(0x02120850)); bool pv_ = PO >= 0x02000000 && PO < 0x023FFF00;   // player object (pointer 0x02120850; object X/Y at +0x44/+0x48, 20.12)
            s32 ccx = rdC(CB + 0x2C) >> 12, ccy = rdC(CB + 0x30) >> 12, px_ = pv_ ? rdC(PO + 0x44) >> 12 : rdC(JA(0x0212A340)) >> 12, py_ = pv_ ? rdC(PO + 0x48) >> 12 : rdC(JA(0x0212A344)) >> 12;
            if (!(px_ > ccx - 64 && px_ < ccx + 320 && py_ > ccy - 300 && py_ < ccy + 500)) { px_ = ccx + 128; py_ = ccy + 96; }
            if (getenv("SR_PLLOG") && i % 10 == 0) fprintf(stderr, "PLLOG f%d P=%08x obj=%d,%d cam=%d,%d used=%d,%d upd=%08x\n", i, PO, pv_ ? rdC(PO + 0x44) >> 12 : 0, pv_ ? rdC(PO + 0x48) >> 12 : 0, ccx, ccy, px_, py_, pv_ ? (u32)rdC(PO + 0x0C) : 0);   // debug
            hdr[20] = px_ * 256; hdr[21] = py_ * 256;
            hdr[18] = *(u16*)(nds.MainRAM + (JA(0x02120124) - 0x02000000)); hdr[22] = 0; hdr[23] = pv_ ? *(s16*)(nds.MainRAM + (PO + 0x6F6 - 0x02000000)) : 0;   /* rings: player +0x6F6 (s16; +0x6F8 total; add routine 0x020197EC) */ hdr[26] = colSuper; hdr[27] = 0; hdr[28] = 0;
            hdr[19] = colView ? 1 + 2 * (getenv("SR_A_HALF") ? atoi(getenv("SR_A_HALF")) : 0) : 0;
            memset(&hdr[16], 0, 8); memcpy(&hdr[16], colTag, 8);
        }
        if (getenv("SR_SUPLOG")) { static int ps_ = -1; static bool pp_ = false; if ((int)hdr[26] != ps_ || gPause != pp_) fprintf(stderr, "SUPLOG f%d super=%d pause=%d dc=%08x\n", i, (int)hdr[26], (int)gPause, nds.GPU.GPU2D_A.DispCnt); ps_ = hdr[26]; pp_ = gPause; }   // debug: Super / pause transitions
        if (getenv("SR_EDGELOG") && i % 60 == 0) { fprintf(stderr, "EDGE f%d dc %08x", i, (u32)nds.GPU.GPU3D.RenderDispCnt); for (int k = 0; k < 8; k++) fprintf(stderr, " %04x", nds.GPU.GPU3D.EdgeTable[k]); fprintf(stderr, "\n"); }   // debug (m176)
        if (getenv("SR_OBJVRAMLOG") && i % 60 == 0) {   // debug (m176): engine A / B OBJ VRAM: mapped 16 KB pages and 1 KB blocks in use (not all zero)
            int used_[2] = {0, 0}; u32 map_[2] = {0, 0};
            for (int e = 0; e < 2; e++) for (u32 pg = 0; pg < (e ? 8u : 16u); pg++) { u8* pp_ = e ? nds.GPU.VRAMPtr_BOBJ[pg] : nds.GPU.VRAMPtr_AOBJ[pg]; if (!pp_) continue; map_[e] |= 1u << pg;
                for (u32 b = 0; b < 16; b++) { const u32* w_ = (const u32*)(pp_ + b * 1024); bool nz_ = false; for (int k = 0; k < 256 && !nz_; k++) nz_ = w_[k] != 0; used_[e] += nz_; } }
            fprintf(stderr, "OBJVRAM f%d A map %04x used %d KB  B map %02x used %d KB\n", i, map_[0], used_[0], map_[1], used_[1]); }
        hdr[31] = gSraModelSwap ? 1 : 0;   // m174 / m176: the Super model is drawn (no colour recolour of the body), all games
        { static const bool nm_ = getenv("SR_SRA_NOSUPERMODEL") != nullptr || getenv("SR_NOSUPERMODEL") != nullptr;   // m274: bit 1 = a Super model file is loaded for this character (the
          if (!nm_ && (isRush || isSRA || isColors)) { SrSuperBlob* b_ = srBlobs(isSRA ? 0 : isColors ? 2 : 1); const int c_ = (hdr[28] == 1 && !isColors) ? 1 : 0; if (b_[c_].ok) hdr[31] |= 2; } }   //  compositor keeps the old masks off while the swap is on its way)
        hdr[29] = (s32)((u32)std::min<u64>(1000, melonDS::TraceOracle::IdleCycles * 1000 / ((u64)560736 << nds.ARM9ClockShift)) | (nds.ARM9ClockShift == 2 ? 0x10000 : 0));
        { static const bool pl_ = srDevEnv("SR_COL_PALOG") != nullptr; if (pl_ && i % 30 == 0) { fprintf(stderr, "PALOG f%d", i); for (int e_ = 0; e_ < 2; e_++) { auto& U_ = e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A; fprintf(stderr, " | %c dc %08x pa %d,%d pd %d,%d ref %d", e_ ? 'B' : 'A', U_.DispCnt, U_.BGRotA[0], U_.BGRotA[1], U_.BGRotD[0], U_.BGRotD[1], (int)U_.BGXRef[0] >> 8); } fprintf(stderr, "\n"); } }   // debug (m316)
        { u32 sq_ = 0;   // m292: bit 28 / 29 = engine A / B shows a squeezed world (Colors: BG2 / BG3 affine pa = 340, or affine sprites with pa = 340)
          for (int e_ = 0; e_ < 2; e_++) { melonDS::GPU2D& U_ = e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A; const u32 dc_ = U_.DispCnt; bool sqz_ = false; const int md_ = dc_ & 7;
              for (int b_ = 0; b_ < 2 && !sqz_; b_++) { const bool aff_ = (b_ == 0) ? (md_ >= 2 && md_ <= 5) : (md_ >= 1 && md_ <= 5); if (aff_ && (dc_ & (0x400u << b_)) && U_.BGRotA[b_] == 340) sqz_ = true; }
              if (!sqz_ && (dc_ & 0x1000)) { const u8* oam_ = nds.GPU.OAM + (e_ ? 0x400 : 0); int n340_ = 0, naff_ = 0;
                  for (int k_ = 0; k_ < 128; k_++) { const u16 a0_ = *(const u16*)(oam_ + k_ * 8); if ((a0_ & 0x300) == 0x200 || !(a0_ & 0x100)) continue; naff_++; const u16 a1_ = *(const u16*)(oam_ + k_ * 8 + 2); const int g_ = (a1_ >> 9) & 31; if (*(const s16*)(oam_ + g_ * 32 + 6) == 340) n340_++; }
                  sqz_ = n340_ >= 3 && n340_ * 2 >= naff_; }
              if (sqz_) sq_ |= 1u << (28 + e_); }
          { const s32* P_ = nds.GPU.GPU3D.ProjMatrix; const double a_ = std::abs((double)P_[0]), b_ = std::abs((double)P_[5]);   // bit 30: the 3D projection is squeezed (x scale / y scale ~ 192 / 340, not 192 / 256)
            if (a_ > 0 && b_ > 0 && a_ / b_ < 0.66) sq_ |= 1u << 30; if (getenv("SR_PROJLOG")) fprintf(stderr, "PROJ f%d %.4f\n", i, b_ > 0 ? a_ / b_ : -1.0); }
          if (isColors && gColPa == 256) sq_ |= 1u << 31;   // m316: bit 31 = Colors stages at 1:1 (the original ROM)
          hdr[29] |= (s32)sq_; }
        hdr[29] |= (s32)(((u32)std::min(15, std::max(0, i - gP2DoneF[0])) << 20) | ((u32)std::min(15, std::max(0, i - gP2DoneF[1])) << 24));   // m212: age (frames) of each engine's sprite list (stale list after a lag frame)   // Addendum 102: ARM9 idle per mille this frame, bit 16 = 2x clock (all games)
        hdr[30] = ((full || (isColors && colBossNow) || rushFinal) ? 1 : 0) | ((full && melonDS::TraceOracle::SkipBG) ? 2 : 0);   // bit 1 (Addendum 117): the full worker skipped its picture (the RGB sent is blank)   // Addendum 108: bit 0 = the RGB screens follow this frame (always with SR_FULLFRAME; Colors boss arenas in every worker)
        { static const bool cl_ = getenv("SR_CAPLOG") != nullptr; if (cl_) {   // Addendum 137: display capture / VRAM display / bitmap BG setup per frame (boss arenas)
            fprintf(stderr, "CAPLOG f%d pow=%04x cap=%08x fcap=%08x vram=%02x %02x %02x %02x %02x %02x %02x %02x %02x", i, nds.PowerControl9, nds.GPU.CaptureCnt, melonDS::TraceOracle::FrameCapCnt, nds.GPU.VRAMCNT[0], nds.GPU.VRAMCNT[1], nds.GPU.VRAMCNT[2], nds.GPU.VRAMCNT[3], nds.GPU.VRAMCNT[4], nds.GPU.VRAMCNT[5], nds.GPU.VRAMCNT[6], nds.GPU.VRAMCNT[7], nds.GPU.VRAMCNT[8]);
            for (int e_ = 0; e_ < 2; e_++) { auto& g_ = e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A; fprintf(stderr, " | e%d dc=%08x cnt=%04x %04x %04x %04x ref2=%d,%d ref3=%d,%d rot2=%d %d %d %d rot3=%d %d %d %d xp=%d %d %d %d yp=%d %d %d %d", e_, g_.DispCnt, g_.BGCnt[0], g_.BGCnt[1], g_.BGCnt[2], g_.BGCnt[3], g_.BGXRef[0] >> 8, g_.BGYRef[0] >> 8, g_.BGXRef[1] >> 8, g_.BGYRef[1] >> 8, g_.BGRotA[0], g_.BGRotB[0], g_.BGRotC[0], g_.BGRotD[0], g_.BGRotA[1], g_.BGRotB[1], g_.BGRotC[1], g_.BGRotD[1], g_.BGXPos[0], g_.BGXPos[1], g_.BGXPos[2], g_.BGXPos[3], g_.BGYPos[0], g_.BGYPos[1], g_.BGYPos[2], g_.BGYPos[3]); }
            fprintf(stderr, "\n"); } }
        if (getenv("SR_BGLOG") && i % 100 == 0) for (int e_ = 0; e_ < 2; e_++) { auto& g_ = e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A; fprintf(stderr, "BGLOG f%d e%d dc=%08x cnt=%04x %04x %04x %04x xpos=%d %d %d %d pa=%d %d cap=%08x\n", i, e_, g_.DispCnt, g_.BGCnt[0], g_.BGCnt[1], g_.BGCnt[2], g_.BGCnt[3], g_.BGXPos[0], g_.BGXPos[1], g_.BGXPos[2], g_.BGXPos[3], g_.BGRotA[0], g_.BGRotA[1], e_ ? 0u : nds.GPU.CaptureCnt); }   // debug
        { static char lastTag_[8] = {0}; static const int ig_ = getenv("SR_JIT_LOADGUARD") ? atoi(getenv("SR_JIT_LOADGUARD")) : 0;   // Addendum 137: stage tag changed -> interpreter for ig_ frames
          if (memcmp(lastTag_, &hdr[16], 8) != 0) { memcpy(lastTag_, &hdr[16], 8); if (ig_ > 0 && ((const char*)&hdr[16])[0]) gInterpLeft = ig_; } }
        { char t_[9] = {0}; memcpy(t_, &hdr[16], 8); gArenaJit1 = (isSRA || isColors) && strstr(t_, "boss") != nullptr; }   // Addendum 137
        { static u16 bgAt_[4] = {0, 0, 0, 0}; static bool was6_ = false, res_ = false;   // m194 (user: the act-clear results drawn over the stage view): Rush 1's results phase:
          // game state byte 0x022C4581 == 6 (act clear) and engine A's BG set-up changed since the state turned 6 (the results scene). hdr[30] bit 5.
          if (!isSRA && !isColors && !getenv("SR_NO_RESULTS2")) { const bool s6_ = nds.MainRAM[0x022C4581 - 0x02000000] == 6;
            if (s6_ && !was6_) { for (int k = 0; k < 4; k++) bgAt_[k] = nds.GPU.GPU2D_A.BGCnt[k]; res_ = false; }
            if (s6_ && !res_) { for (int k = 0; k < 4; k++) if (nds.GPU.GPU2D_A.BGCnt[k] != bgAt_[k]) res_ = true; }
            if (!s6_) res_ = false; was6_ = s6_; if (res_) hdr[30] |= 32; } }
        if (!isSRA && !isColors && getenv("SR_R1PALLOG")) { static bool r1pl_ = false; if (!r1pl_ && *(u32*)(nds.MainRAM + (JA(0x0206CCCC) - 0x02000000)) == 0xe92d4070u) { r1pl_ = true; fprintf(stderr, "R1PALLOG on\n");   // debug (m201): Rush 1 palette table full
                melonDS::TraceOracle::SetPcCallback(JA(0x0206CD90), [](u32* R, u32) { if ((s32)R[0] >= (s32)R[1]) fprintf(stderr, "R1PALFULL f%d id %04x\n", gFrameI, R[2] & 0xFFFF); else if (getenv("SR_R1PALLOG")[0] == 50) fprintf(stderr, "R1PALNEW f%d slot %d id %04x\n", gFrameI, R[0], R[2] & 0xFFFF); }); } }
        { // m201: bit 6 = Rush 1 act-clear tally on screen (story-mode state from the user's state 372e74cd: 1 / 0 in play and menus, 2 / 1 on the tally).
          // m267 (user state f4258052: Level Select, a zone beaten, the story cut-scenes, then the next act): those bytes stay 2 / 1 through the whole act,
          // so the compositor drew every sprite as the 2x tally (rings and objects moved / scaled, only full-width rows left in place). Now the tally
          // counts only when the bytes turned 2 / 1 during this stage (they were seen otherwise after its start); a stage (DispCnt mode 5) entered with them
          // already set never shows the 2x tally. SR_R1_TALLY201=1: the m201 test.
          static bool sawOff_ = false; static const bool old_ = getenv("SR_R1_TALLY201") != nullptr;
          const bool t_ = !isSRA && !isColors && nds.MainRAM[JA(0x0207D1D8) - 0x02000000] == 2 && nds.MainRAM[JA(0x0207D1AF) - 0x02000000] == 1;
          const bool stg_ = (nds.GPU.GPU2D_A.DispCnt & 7) == 5;
          if (!stg_) sawOff_ = false; else if (!t_) sawOff_ = true;
          { static u32 ld_ = 0; if (ld_ != gStateLoads) { ld_ = gStateLoads; sawOff_ = false; } }   // a state load: as a new stage (the bytes are judged from here on)
          if (stg_ && !t_) sawOff_ = true;
          { static u32 ldc_ = 0; if (getenv("SR_TALLY_SIMCUT") && ldc_ != gStateLoads) { ldc_ = gStateLoads; sawOff_ = true; } }   // m269 test: as if the cut-scenes before the act had moved the bytes
          // m267 (own test: teleport to the goal on that path): the tally then never turns the bytes on (they already are), so the tally showed at 1x.
          // The game's current task word 0x0207D19C holds the results task 0x022A87A0 for the whole tally (Leaf Storm 1 Sonic / Blaze, Water Palace 1
          // from Level Select and on the story path; 0x02250600 in play): that counts too.
          const bool task_ = *(u32*)(nds.MainRAM + (JA(0x0207D19C) - 0x02000000)) == 0x022A87A0u;
          // m269 (user state 537f6110: Blaze story, boss beaten, long cut-scene, Huge Crisis 1 broken again): the cut-scenes run in DispCnt mode 5 too and
          // move the bytes, so 'turned on during the stage' was already true when the act began with them set. The results task is the only test now: it is
          // never the task in play. SR_R1_TALLY267=1: the m267 / m268 rule.
          static const bool t267_ = getenv("SR_R1_TALLY267") != nullptr;
          const bool on6_ = old_ ? t_ : t267_ ? (t_ && (sawOff_ || task_)) : (t_ && task_);
          if (on6_) hdr[30] |= 64;
          { static int pv_ = -1; const int cur_ = (t_ ? 1 : 0) | (sawOff_ ? 2 : 0) | (stg_ ? 4 : 0) | (task_ ? 8 : 0); if (getenv("SR_TALLYLOG") && cur_ != pv_) fprintf(stderr, "TALLYST f%d t %d sawOff %d stage %d -> bit6 %d\n", i, (int)t_, (int)sawOff_, (int)stg_, (int)on6_); pv_ = cur_; } }
        if (getenv("SR_TALLYBYTES") && i % atoi(getenv("SR_TALLYBYTES")) == 0) { fprintf(stderr, "TALLYB f%d d1d8 %u d1af %u |", i, nds.MainRAM[JA(0x0207D1D8) - 0x02000000], nds.MainRAM[JA(0x0207D1AF) - 0x02000000]); for (u32 a_ = JA(0x0207D1A0); a_ < JA(0x0207D1F0); a_++) fprintf(stderr, " %02x", nds.MainRAM[a_ - 0x02000000]); fprintf(stderr, "\n"); }   // m267 debug   // m201: bit 6 = Rush 1 act-clear tally on screen (story-mode state from the user's state 372e74cd: 1 / 0 in play and menus)
        if (!isSRA && !isColors && *(u32*)(nds.MainRAM + (0x0236AC60 - 0x02000000)) != 0) hdr[30] |= 128;   // m242: bit 7 = Rush 1 camera target set (a player exists: 0 in the menus / character select)
        if (isSRA) hdr[30] |= (gSraPl ? 128 : 0) | ((s32)(*(u16*)(nds.MainRAM + (JA(0x021395D0) - 0x02000000)) & 0xFF) << 8);   // m224: bits 8-15 = Rush Adventure scene (scene manager u16 0x021395D0: 10 arena load / card, 13 / 14 arena, 15 results, 17 Extra boss, 29 Stage Select)   // m224: bit 7 = Rush Adventure player present (the stage tag stays the last stage's in the menus: a boss tag there is not an arena)
        { static const bool lx_ = getenv("SR_LAYEXP_OFF") == nullptr; bool any_ = false; for (int l_ = 0; l_ < 192 && !any_; l_++) any_ = melonDS::TraceOracle::LayLine[0][l_] || melonDS::TraceOracle::LayLine[1][l_];
          if (lx_ && (hdr[30] & 1) && !(hdr[30] & 2) && any_) hdr[30] |= 0x10000;   // m249: bit 16 = per-screen picture without 3D + 3D-visible mask follow (menus: engine A shows 3D)
          melonDS::TraceOracle::LayExpOn = lx_ && (hdr[30] & 1) && !melonDS::TraceOracle::SkipBG; }   //  next frame: only while this worker's picture is used
        { static const bool ao_ = getenv("SR_COL_ARTSCR_OFF") == nullptr; bool any_ = false; for (int l_ = 0; l_ < 192 && !any_; l_++) any_ = melonDS::TraceOracle::ArtLine[0][l_] || melonDS::TraceOracle::ArtLine[1][l_];
          if (ao_ && isColors && (hdr[30] & 1) && !(hdr[30] & 2) && any_) { hdr[30] |= 0x20000; if (((nds.GPU.GPU2D_A.DispCnt >> 16) & 3) == 2 && (nds.GPU.CaptureCnt & (1u << 31))) hdr[30] |= 0x40000; }   // m296: bit 18 = engine A in VRAM display (3D on both screens by capture: each screen's picture comes every other frame)   // m294: bit 17 = per-screen art-width pictures follow (Colors screens the game squeezes)
          melonDS::TraceOracle::ArtOn = ao_ && isColors && (hdr[30] & 1) && !melonDS::TraceOracle::SkipBG;
          static const bool adb_ = getenv("SR_ARTDBG") != nullptr; static int adc_ = 0; if (adb_ && (++adc_ % 50) == 0) fprintf(stderr, "ARTDBG hdr30 %x skip %d sqe %d %d any %d\n", hdr[30], (int)melonDS::TraceOracle::SkipBG, melonDS::TraceOracle::ArtSqE[0], melonDS::TraceOracle::ArtSqE[1], (int)any_); }   //  next frame: only while this worker's picture is used
        if (melonDS::Exp3DOn) hdr[30] |= 4;   // Addendum 135: bit 2 = a native 3D block follows the record
        static const bool p2x_ = getenv("SR_P2_EXPORT") != nullptr; if (p2x_ && gP2N) hdr[30] |= 8;
        static const bool nhx_ = getenv("SR_CAP_NOHUD") != nullptr; melonDS::TraceOracle::CapNH = nhx_; if (nhx_) hdr[30] |= 16;   // m142: bit 4 = the HUD-free sprite capture follows (both engines, sparse)   // Phase 2: bit 3 = the single-pass sprite block follows
        if (wfLim_ >= 0 && wfHave_) { const double ms_ = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - wfA_).count(); static double sum_ = 0, mx_ = 0; static int n_ = 0; sum_ += ms_; n_++; mx_ = std::max(mx_, ms_); if (ms_ > wfLim_) fprintf(stderr, "WFTIME f%d %.2f ms\n", i, ms_); if (n_ % 600 == 0) { fprintf(stderr, "WFTIME avg %.2f max %.2f ms over %d\n", sum_ / n_, mx_, n_); mx_ = 0; } wfHave_ = false; }
        put(hdr, sizeof hdr);
        for (int e = 0; e < 2; e++) for (int l = 0; l < 2; l++)
        {
            u32* src = l == 0 ? melonDS::TraceOracle::CapObj[e] : melonDS::TraceOracle::CapD3[e];
            std::vector<u32> out; out.reserve(2048);
            for (u32 p = 0; p < 192 * 256; p++) if (src[p]) { out.push_back(p); out.push_back(src[p]); }
            u32 n = (u32)(out.size() / 2); put(&n, 4); if (n) put(out.data(), out.size() * 4);
        }
        { static const bool capl = getenv("SR_CAPLINE") != nullptr; if (capl) { put(melonDS::TraceOracle::CapLine, sizeof melonDS::TraceOracle::CapLine); put(&nds.GPU.Palette[0], 512); put(&nds.GPU.Palette[0x400], 512);
            for (int e_ = 0; e_ < 2; e_++) { u16* xp_ = (e_ ? nds.GPU.GPU2D_B : nds.GPU.GPU2D_A).GetBGExtPal(2, 0); static u16 z_[256] = {0}; put(xp_ ? xp_ : z_, 512); } } }   /* Addendum 100: + BG2 extended palette 0, engines A, B (end of frame) */   /* + live BG palettes A, B */   /* per-scanline regs, both engines (Addendum 35) */
        if (audio) { static std::vector<s16> ab(2 * 4096); int n = nds.SPU.GetOutputSize(); if (n > 4096) n = 4096;   // stereo s16 samples produced this frame (48 kHz)
            n = nds.SPU.ReadOutput(ab.data(), n); u32 nn = (u32)n; put(&nn, 4); if (n) put(ab.data(), (size_t)n * 4); }
        if (hdr[30] & 1) { void *t = nullptr, *b = nullptr;
            if (nds.GPU.GetFramebuffers(&t, &b) && t && b) {
                static std::vector<u8> rgb(2 * 256 * 192 * 3);
                const u32* s0 = (const u32*)t; const u32* s1 = (const u32*)b;
                for (int p = 0; p < 256 * 192; p++) { u32 c = s0[p]; rgb[p*3] = c >> 16; rgb[p*3+1] = c >> 8; rgb[p*3+2] = c; c = s1[p]; rgb[(256*192+p)*3] = c >> 16; rgb[(256*192+p)*3+1] = c >> 8; rgb[(256*192+p)*3+2] = c; }
                put(rgb.data(), rgb.size()); } }
        if (melonDS::Exp3DOn) {   // Addendum 135: state, changed 4 KB texture/palette blocks (0-127 texture, 128-159 palette), polygons
            put(&melonDS::Exp3DShownSt, sizeof(melonDS::Exp3DState));
            u32 nd = 0; for (int b = 0; b < 160; b++) nd += melonDS::Exp3DTexDirty[b]; put(&nd, 4);
            for (u32 b = 0; b < 160; b++) if (melonDS::Exp3DTexDirty[b]) { put(&b, 4); put(melonDS::Exp3DTexShadow + b * 4096, 4096); melonDS::Exp3DTexDirty[b] = 0; }
            u32 np = (u32)melonDS::Exp3DShown.size(); put(&np, 4); if (np) put(melonDS::Exp3DShown.data(), np * sizeof(melonDS::Exp3DPoly)); }
        if (hdr[30] & 8) {   // Phase 2: u32 on, u32 n, n x P2Ent (x, y view px; attr0-2; engine in mgr), DISPCNT A/B, OBJ palettes A/B, changed 4 KB OBJ VRAM blocks (0-63 A, 64-95 B)
            static std::vector<u8> shadow_(0x60000, 0xFF); static bool first_ = true;
            u32 on_ = gP2On ? 1 : 0, n_ = (u32)gP2Last.size(); put(&on_, 4); put(&n_, 4); if (n_) { static std::vector<u8> pk_; p2Pack(gP2Last, pk_); put(pk_.data(), n_ * P2OUT); }
            u32 dca_ = nds.GPU.GPU2D_A.DispCnt, dcb_ = nds.GPU.GPU2D_B.DispCnt; put(&dca_, 4); put(&dcb_, 4); put(&nds.GPU.Palette[0x200], 512); put(&nds.GPU.Palette[0x600], 512); { u32 nv_ = gVPOn ? (u32)VP_N : 0; put(&nv_, 4); for (u32 k = 0; k < nv_; k++) put(gVP[k].adj, 32); }
            { s16 ln_[2] = { melonDS::TraceOracle::CapObjPalLine[0], melonDS::TraceOracle::CapObjPalLine[1] }; if (getenv("SR_OBJPAL2_OFF")) ln_[0] = ln_[1] = -1; put(ln_, 4); put(melonDS::TraceOracle::CapObjPalBot[0], 512); put(melonDS::TraceOracle::CapObjPalBot[1], 512); }   // m275: the sprite palettes below a mid-frame change (Plant Kingdom's water line), with the line   // m190: virtual OBJ palettes (k + 1 in an entry's pad high byte)
            static u8 blk_[4096]; std::vector<u32> dirty_;
            for (u32 b = 0; b < 96; b++) { u32 base_ = b < 64 ? 0x06400000 + b * 4096 : 0x06600000 + (b - 64) * 4096; { u8* pp_ = b < 64 ? nds.GPU.VRAMPtr_AOBJ[(b >> 2) & 0xF] : nds.GPU.VRAMPtr_BOBJ[((b - 64) >> 2) & 7];   /* m140: the mapped bank directly (was 1024 bus reads per block) */
                  if (pp_) memcpy(blk_, pp_ + (b & 3) * 4096, 4096); else for (u32 a_ = 0; a_ < 4096; a_ += 4) *(u32*)(blk_ + a_) = b < 64 ? nds.GPU.ReadVRAM_AOBJ<u32>(base_ + a_) : nds.GPU.ReadVRAM_BOBJ<u32>(base_ + a_); }
                if (first_ || memcmp(blk_, shadow_.data() + b * 4096, 4096)) { memcpy(shadow_.data() + b * 4096, blk_, 4096); dirty_.push_back(b); } }
            first_ = false; u32 nd_ = (u32)dirty_.size(); put(&nd_, 4); for (u32 b : dirty_) { put(&b, 4); put(shadow_.data() + b * 4096, 4096); } }
        if (hdr[30] & 0x10000) for (int e = 0; e < 2; e++) {   // m249: per screen (0 top, 1 bottom): u8 on; if on: 192 x 256 RGB without 3D, 192 x 256 mask (1 = 3D shows), 192 line flags
            u8 on_ = 0; for (int l_ = 0; l_ < 192; l_++) on_ |= melonDS::TraceOracle::LayLine[e][l_]; put(&on_, 1);
            if (on_) { static std::vector<u8> u_(192 * 256 * 3); const u32* U_ = melonDS::TraceOracle::LayU[e];
                for (int p = 0; p < 192 * 256; p++) { u32 c = U_[p]; u_[p*3] = c >> 16; u_[p*3+1] = c >> 8; u_[p*3+2] = c; }
                put(u_.data(), u_.size()); put(melonDS::TraceOracle::LayM[e], 192 * 256); put(melonDS::TraceOracle::LayLine[e], 192); } }
        if (hdr[30] & 0x20000) for (int e = 0; e < 2; e++) {   // m294: per screen (0 top, 1 bottom): u8 on; if on: 192 x 340 RGB at art width, 192 line flags
            u8 on_ = 0; for (int l_ = 0; l_ < 192; l_++) on_ |= melonDS::TraceOracle::ArtLine[e][l_]; put(&on_, 1);
            if (on_) { const int aw_ = melonDS::TraceOracle::ArtW; u16 aw16_ = (u16)aw_; put(&aw16_, 2); u32 ov_ = melonDS::TraceOracle::ArtOvf[e]; put(&ov_, 4);   // m310: + squeezed pixels past the DS columns   // m308: u16 art width (340, or the wide arena width)
                static std::vector<u8> u_(192 * melonDS::TraceOracle::ARTMAXW * 3); const u32* U_ = melonDS::TraceOracle::ArtU[e];
                for (int p = 0; p < 192 * aw_; p++) { u32 c = U_[p]; u_[p*3] = c >> 16; u_[p*3+1] = c >> 8; u_[p*3+2] = c; }
                put(u_.data(), (size_t)192 * aw_ * 3); put(melonDS::TraceOracle::ArtM[e], 192 * aw_); put(melonDS::TraceOracle::ArtLine[e], 192);   // (+ 192 x 340 mask: 1 = the 3D shows, 2 = BG on top, 0 = sprite)
                u8 hu_ = melonDS::TraceOracle::ArtHasU[e]; put(&hu_, 1);   // m298: + the picture under the 3D (3D layer empty)
                if (hu_) { const u32* N_ = melonDS::TraceOracle::ArtUnd[e]; for (int p = 0; p < 192 * aw_; p++) { u32 c = N_[p]; u_[p*3] = c >> 16; u_[p*3+1] = c >> 8; u_[p*3+2] = c; } put(u_.data(), (size_t)192 * aw_ * 3); } } }
        if (hdr[30] & 16) for (int e = 0; e < 2; e++) {   // m142: HUD-free sprite layer (what lies under the HUD), sparse as the capture
            const u32* src = melonDS::TraceOracle::CapObjNH[e]; static std::vector<u32> out; out.clear();
            for (u32 p = 0; p < 192 * 256; p++) if (src[p]) { out.push_back(p); out.push_back(src[p]); }
            u32 n = (u32)(out.size() / 2); put(&n, 4); if (n) put(out.data(), out.size() * 4); }
        if (savePath && saveWrite && !saveDisabled && i % 30 == 29 && nds.GetNDSSave()) {          // write the save back when the game changed it (temp file + rename)
            const u8* sv = nds.GetNDSSave(); u32 sl = nds.GetNDSSaveLength();
            if (saveSnap.size() != sl || memcmp(saveSnap.data(), sv, sl) != 0) {
                if (!saveSnap.empty() || sl) { std::string tmp = std::string(savePath) + ".tmp"; { std::ofstream o(tmp, std::ios::binary); o.write((const char*)sv, sl); } std::rename(tmp.c_str(), savePath); }
                saveSnap.assign(sv, sv + sl); } }
        if (getenv("SR_DTCMDUMP") && atoi(getenv("SR_DTCMDUMP_AT") ? getenv("SR_DTCMDUMP_AT") : "-1") == i) { FILE* f_ = fopen(getenv("SR_DTCMDUMP"), "wb"); if (f_) { fwrite(nds.ARM9.DTCM, 1, 0x4000, f_); fwrite(&nds.ARM9.DTCMBase, 4, 1, f_); fwrite(nds.ARM9.R, 4, 16, f_); fwrite(nds.ARM9.ITCM, 1, 0x8000, f_); fclose(f_); } }   // debug (m256): ARM9 DTCM (stacks) + base + registers
        if (getenv("SR_DUMP_AT") && atoi(getenv("SR_DUMP_AT")) == i) { std::ofstream o(getenv("SR_DUMP_FILE") ? getenv("SR_DUMP_FILE") : "dump.bin", std::ios::binary); o.write((char*)nds.MainRAM, 4 << 20); fprintf(stderr, "dump: ARM9 pc=%08x lr=%08x r0=%08x r1=%08x\n", nds.ARM9.R[15], nds.ARM9.R[14], nds.ARM9.R[0], nds.ARM9.R[1]); }
        fflush(stdout);
    }
    return 0;
}
