// Sonic Rush widescreen port -- Phase 0 trace oracle for melonDS.
// Enabled only when env var SR_TRACE_DIR is set; otherwise every call is a cheap no-op.
#ifndef TRACEORACLE_H
#define TRACEORACLE_H
#include "types.h"
#include <cstdio>
namespace melonDS
{
class GPU;
class NDS;
namespace TraceOracle
{
constexpr int ARTMAXW = 768; extern u32 ArtOvfLine; extern u32 ArtOvf[2]; extern bool ArtPlainReq; extern bool ArtBossTag; extern bool ArtPlainDS; extern int ArtWBoss; extern int ArtWW; extern int ArtW; extern bool ArtOn; extern u32 ArtU[2][192*ARTMAXW]; extern u8 ArtLine[2][192]; extern u8 ArtSqE[2]; extern bool ArtPassOn; extern int ArtPassK; extern u8 ArtBD[256]; extern u32 ArtUnd[2][192*ARTMAXW]; extern u8 ArtHasU[2]; extern bool ArtBoss; extern u8 Art3D[256]; extern u8 ArtM[2][192*ARTMAXW];   // m294: Colors screens at art width
extern u16 CapObjPalHash[2][192];   /* m275: OBJ palette hash per line */
extern u16 CapObjPalBot[2][256]; extern s16 CapObjPalLine[2];   /* m275: OBJ palette at line 191, first line it differs from line 0 (-1: none) */
extern u16 CapLine[2][192][24];   /* per-scanline regs: BGX0-3, BGY0-3, BLDCNT, EVA|EVB<<8, EVY, MASTER_BRIGHT, BG palette sum, DISPCNT lo, BG1CNT, BG2CNT */
extern bool SkipBitmapObj; extern u32 BitmapObjPx; extern bool HideHudPal; extern bool HudAnyPal; extern int HudPalMax; extern bool LayExpOn; extern u32 LayU[2][192*256]; extern u8 LayM[2][192*256]; extern u8 LayLine[2][192];   /* m249: per-screen picture without 3D and where 3D shows (engine A, menus) */ extern bool HooksOff; extern u32 CapObj[2][192*256]; extern u32 CapObjNH[2][192*256]; extern bool CapNH; extern u32 CapD3[2][192*256]; extern bool CapOn; extern u32 FrameCapCnt;   // layer capture: obj = 0x80000000|prio<<24|rgb, d3 = alpha<<24|rgb (8-bit expanded)
    // called from GPU::StartHBlank for visible lines, before the line is drawn
    void Scanline(GPU& gpu, u32 line);
    // called once per frame when VCount reaches 192 (start of VBlank)
    void VBlank(GPU& gpu);
    // called from GPU2D::Write8/16/32 for BGxHOFS/VOFS-range registers (offsets 0x10-0x1F): logs the ARM9 program counter
    void ScrollWrite(GPU& gpu, u32 engine, u32 addr, u32 val);
    // ARM9 data write watch (SR_TRACE_WATCH="0xADDR,0xADDR,..."): logs frame, pc, lr, addr, value to dir/watch.txt
    void MemWrite(NDS& nds, u32 addr, u32 val, u32 size, u32 pc, u32 lr);
    // SR_TRACE_POKE="0xADDR=VAL:SIZE,..." (SIZE 1/2/4): writes the value into main RAM every VBlank and once at start
    extern bool WatchActive, RWatchActive, RLogActive;
    // value log: SR_TRACE_RLOGPC="0xPC,..." logs (frame, pc, addr, value, camera X/Y) for 32-bit loads executed at those PCs -> dir/rlog.txt
    void MemReadLog(NDS& nds, u32 addr, u32 pc);
    extern bool HookActive;
    extern bool SkipBG; extern bool BGOnlyA; extern bool NoRender;   // BGOnlyA (Addendum 117): engine A's picture without 3D and sprites (capture unaffected)   // Addendum 117: this worker's RGB output is not used: skip BG drawing and colour compositing (sprite / 3D capture still runs)
    extern u8 HookMap[8192];   // Addendum 117: bitmap of hooked ARM PCs (pc >> 2, 64K buckets)
    extern bool HookMapDirty;   // Addendum 125: a new hooked PC (the JIT must recompile so that instruction runs through PCHook)
    inline void HookMark(u32 pc) { u8 b_ = (u8)(1u << ((pc >> 2) & 7)); if (!(HookMap[(pc >> 5) & 0x1FFF] & b_)) HookMapDirty = true; HookMap[(pc >> 5) & 0x1FFF] |= b_; }
    inline bool HookHit(u32 pc) { return (HookMap[(pc >> 5) & 0x1FFF] >> ((pc >> 2) & 7)) & 1; }
    void PCHook(u32* R, u32 pc);
    void SetPcCallback(u32 pc, void (*fn)(u32* R, u32 pc));   // Phase 2: native C++ callback when the ARM9 reaches pc (before the instruction)
    void SetHookDelta(s32 d);
    void SetHookDeltaAt(u32 pc, u32 reg, s32 d);
    void SetHookDeltaAtCond(u32 pc, u32 reg, s32 d, u32 cond);
    void AddPokeAtPC(u32 pc, u32 addr, u32 expect, u32 value);
    void SetWatch(u32 addr, u32 len);
    void SetPcMod(u32 pc, u32 addr, u32 value, int mode);   // Addendum 121: when the ARM9 reaches pc and [addr] == expect, write value (once per arm)   // only when R[0] == cond   // per-hook delta (added for the gap-fill Y shift)
    void SetDispAnd(u32 m);
    // ARM9 data read watch (SR_TRACE_RWATCH="0xADDR,..."): aggregates reads per (pc,lr) into dir/readpc.txt
    void MemRead(u32 addr, u32 size, u32 pc, u32 lr);
    // debug: log every ARM9 data read (pc, addr, value, size) while RAllFile is set (the worker opens it for one frame)
    extern FILE* RAllFile;
    // functions whose whole call (until SP returns to its entry value) costs no ARM9 cycles (per-worker render code: lockstep timing)
    extern u32 FreeFn[8]; extern int FreeFnN; extern u32 FreeSP; extern u64 FreeCycles; extern u32 FreeRun; extern u64 IdleCycles;
    struct RAllGuard { u32* v; u32 a, n, pc; RAllGuard(u32* v_, u32 a_, u32 n_, u32 pc_) : v(v_), a(a_), n(n_), pc(pc_) {}
        ~RAllGuard() { if (v && RAllFile) { u32 r_[4] = {pc, a, *v, n}; fwrite(r_, 4, 4, RAllFile); } } };
}
}
#endif
