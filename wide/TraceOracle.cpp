#include "TraceOracle.h"
#include "GPU.h"
#include "NDS.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <map>
#include <tuple>

namespace melonDS
{
namespace TraceOracle
{
u16 CapLine[2][192][24]; u32 CapObj[2][192*256]; u32 CapD3[2][192*256]; bool CapOn = false;

namespace
{
// Everything the 2D engine uses to compose a scanline. POD so changes are found with memcmp.
struct EngState
{
    u32 dispcnt;
    u16 bgcnt[4], bgx[4], bgy[4];
    s32 bgxref[2], bgyref[2];
    s16 rotA[2], rotB[2], rotC[2], rotD[2];
    u8 win0[4], win1[4], wincnt[4], win0act, win1act;
    u16 blendcnt, blendalpha;
    u8 evy, mosaicBG[2], mosaicOBJ[2];
};
struct Delta { u16 line; u8 eng; EngState st; };

bool inited = false, enabled = false;
u64 CurFrameForHook = 0;
struct RegAdd { u32 pc, reg; s32 d; u32 cond = 0; };   // cond != 0: only when R[0] == cond
std::vector<RegAdd> regAdds; u32 regAddFrom = 0;
std::vector<u32> rlogPCs; FILE* rlf = nullptr; u32 rlogN = 0;
u32 dispAndA = 0xFFFFFFFF, dispAndB = 0xFFFFFFFF;
struct Poke { u32 a, v, sz; }; struct PokeAdd { u32 a; s32 d; u32 sz; }; std::vector<PokeAdd> pokeAdds; u32 pokeFrom = 0; std::vector<Poke> pokes;
std::vector<std::pair<u32,u32>> watchRanges;
std::vector<u32> watchAddrs; std::vector<std::pair<u32,u32>> rwatchAddrs; FILE* wf = nullptr;
struct RStat { u64 n = 0; u32 lo = 0xFFFFFFFF, hi = 0; };
std::map<std::tuple<u32,u32,u32,u32>, RStat> readPC;   // (addr, size, pc, lr) -> count
std::string dir;
FILE* jf = nullptr;
u64 frame = 0;
u32 autodump = 0, autoFrom = 0, autoTo = 0xFFFFFFFF; bool ramOnly = false;
EngState cur[2], baseline[2];
u32 linesTarget = 0; std::vector<std::pair<u16,EngState>> lineLog[2];
std::vector<Delta> deltas;

void Init()
{
    inited = true;
    const char* d = getenv("SR_TRACE_DIR");
    if (!d || !*d) return;
    dir = d;
    jf = fopen((dir + "/trace.jsonl").c_str(), "w");
    if (!jf) { fprintf(stderr, "[trace] cannot open %s/trace.jsonl\n", d); return; }
    if (const char* a = getenv("SR_TRACE_AUTODUMP")) autodump = (u32)atoi(a);
    if (const char* a = getenv("SR_TRACE_AUTODUMP_FROM")) autoFrom = (u32)atoi(a);
    if (const char* a = getenv("SR_TRACE_AUTODUMP_TO")) autoTo = (u32)atoi(a);
    ramOnly = getenv("SR_TRACE_RAMONLY") != nullptr;   // snapshots: main RAM + meta only
    if (const char* w = getenv("SR_TRACE_WATCH")) { const char* p = w; while (*p) { { u32 a = (u32)strtoul(p, nullptr, 0); const char* col = strchr(p, ':'); const char* cm = strchr(p, ','); u32 len = (col && (!cm || col < cm)) ? (u32)strtoul(col + 1, nullptr, 0) : 4; watchRanges.push_back({a, len}); } const char* c = strchr(p, ','); if (!c) break; p = c + 1; } wf = fopen((dir + "/watch.txt").c_str(), "w"); WatchActive = wf != nullptr; }
    if (const char* w = getenv("SR_TRACE_RWATCH")) { const char* p = w; while (*p) { { u32 a = (u32)strtoul(p, nullptr, 0); const char* col = strchr(p, ':'); const char* cm = strchr(p, ','); u32 len = (col && (!cm || col < cm)) ? (u32)strtoul(col + 1, nullptr, 0) : 4; rwatchAddrs.push_back({a, len}); } const char* c = strchr(p, ','); if (!c) break; p = c + 1; } RWatchActive = true; }
    if (const char* w = getenv("SR_TRACE_RLOGPC")) { const char* p = w; while (*p) { rlogPCs.push_back((u32)strtoul(p, nullptr, 0)); const char* c = strchr(p, ','); if (!c) break; p = c + 1; } rlf = fopen((dir + "/rlog.txt").c_str(), "w"); RLogActive = rlf != nullptr; }
    if (const char* w = getenv("SR_TRACE_POKE")) { const char* p = w; while (*p) { Poke k; char* e; k.a = (u32)strtoul(p, &e, 0); k.v = (u32)strtoul(e + 1, &e, 0); k.sz = (*e == ':') ? (u32)strtoul(e + 1, &e, 0) : 4; pokes.push_back(k); const char* c = strchr(p, ','); if (!c) break; p = c + 1; } }
    if (const char* w = getenv("SR_TRACE_POKEFROM")) pokeFrom = (u32)atoi(w);
    if (const char* w = getenv("SR_TRACE_POKEADD")) { const char* p = w; while (*p) { PokeAdd k; char* e; k.a = (u32)strtoul(p, &e, 0); k.d = (s32)strtol(e + 1, &e, 0); k.sz = (*e == ':') ? (u32)strtoul(e + 1, &e, 0) : 4; pokeAdds.push_back(k); const char* c = strchr(p, ','); if (!c) break; p = c + 1; } }
    if (getenv("SR_REGLOG")) HookActive = true;
    if (const char* w = getenv("SR_TRACE_REGADD")) { const char* p = w; while (*p) { RegAdd k; char* e; k.pc = (u32)strtoul(p, &e, 0); k.reg = (u32)strtoul(e + 1, &e, 0); k.d = (s32)strtol(e + 1, &e, 0); regAdds.push_back(k); HookActive = true; const char* c = strchr(p, ','); if (!c) break; p = c + 1; } }
    if (const char* w = getenv("SR_TRACE_REGADDFROM")) regAddFrom = (u32)atoi(w);
    CapOn = getenv("SR_CAPTURE") != nullptr;
    if (const char* w = getenv("SR_TRACE_LINES")) linesTarget = (u32)atoi(w);
    if (const char* w = getenv("SR_TRACE_DISPAND_A")) dispAndA = (u32)strtoul(w, nullptr, 0);
    if (const char* w = getenv("SR_TRACE_DISPAND_B")) dispAndB = (u32)strtoul(w, nullptr, 0);
    enabled = true;
    fprintf(stderr, "[trace] writing to %s (autodump every %u frames; create %s/dump_now for a snapshot)\n", d, autodump, d);
}

void Capture(GPU2D& g, EngState& s)
{
    memset(&s, 0, sizeof(s));
    s.dispcnt = g.DispCnt;
    for (int i = 0; i < 4; i++) { s.bgcnt[i] = g.BGCnt[i]; s.bgx[i] = g.BGXPos[i]; s.bgy[i] = g.BGYPos[i]; }
    for (int i = 0; i < 2; i++)
    {
        s.bgxref[i] = g.BGXRef[i]; s.bgyref[i] = g.BGYRef[i];
        s.rotA[i] = g.BGRotA[i]; s.rotB[i] = g.BGRotB[i]; s.rotC[i] = g.BGRotC[i]; s.rotD[i] = g.BGRotD[i];
        s.mosaicBG[i] = g.BGMosaicSize[i]; s.mosaicOBJ[i] = g.OBJMosaicSize[i];
    }
    memcpy(s.win0, g.Win0Coords, 4); memcpy(s.win1, g.Win1Coords, 4); memcpy(s.wincnt, g.WinCnt, 4);
    s.win0act = g.Win0Active; s.win1act = g.Win1Active;
    s.blendcnt = g.BlendCnt; s.blendalpha = g.BlendAlpha; s.evy = g.EVY;
}

u64 Hash(const u8* p, size_t n)  // FNV-1a
{
    u64 h = 1469598103934665603ULL;
    for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 1099511628211ULL; }
    return h;
}

void WriteState(FILE* f, const EngState& s)
{
    fprintf(f, "{\"dispcnt\":%u,\"bgcnt\":[%u,%u,%u,%u],\"bgx\":[%u,%u,%u,%u],\"bgy\":[%u,%u,%u,%u],"
               "\"aff\":[%d,%d,%d,%d,%d,%d,%d,%d,%d,%d],\"win0\":[%u,%u,%u,%u],\"win1\":[%u,%u,%u,%u],"
               "\"wincnt\":[%u,%u,%u,%u],\"winact\":[%u,%u],\"blend\":[%u,%u,%u],\"mosaic\":[%u,%u,%u,%u]}",
            s.dispcnt, s.bgcnt[0], s.bgcnt[1], s.bgcnt[2], s.bgcnt[3], s.bgx[0], s.bgx[1], s.bgx[2], s.bgx[3],
            s.bgy[0], s.bgy[1], s.bgy[2], s.bgy[3],
            s.bgxref[0], s.bgyref[0], s.rotA[0], s.rotB[0], s.rotC[0], s.rotD[0], s.bgxref[1], s.bgyref[1], s.rotA[1], s.rotD[1],
            s.win0[0], s.win0[1], s.win0[2], s.win0[3], s.win1[0], s.win1[1], s.win1[2], s.win1[3],
            s.wincnt[0], s.wincnt[1], s.wincnt[2], s.wincnt[3], s.win0act, s.win1act,
            s.blendcnt, s.blendalpha, s.evy, s.mosaicBG[0], s.mosaicBG[1], s.mosaicOBJ[0], s.mosaicOBJ[1]);
}

// number of OAM entries that are not hidden (attr0 bits 8-9 == 2 means disabled)
int VisibleSprites(const u8* oam)
{
    int n = 0;
    for (int i = 0; i < 128; i++)
    {
        u16 a0 = *(const u16*)&oam[i * 8];
        if (((a0 >> 8) & 3) != 2) n++;
    }
    return n;
}

void Blob(const std::string& name, const void* p, size_t n)
{
    FILE* f = fopen((dir + "/" + name).c_str(), "wb");
    if (!f) return;
    fwrite(p, 1, n, f); fclose(f);
}

void Snapshot(GPU& gpu, u64 fr)
{
    char pre[64]; snprintf(pre, sizeof(pre), "snap_%06llu_", (unsigned long long)fr);
    std::string p = pre;
    static const size_t vsz[9] = {128*1024, 128*1024, 128*1024, 128*1024, 64*1024, 16*1024, 16*1024, 32*1024, 16*1024};
    if (!ramOnly) {
    Blob(p + "oam.bin", gpu.OAM, sizeof(gpu.OAM));
    Blob(p + "pal.bin", gpu.Palette, sizeof(gpu.Palette));
    for (int i = 0; i < 9; i++) { std::string n = p + "vram_" + std::string(1, 'a' + i) + ".bin"; Blob(n, gpu.VRAM[i], vsz[i]); }
    }
    Blob(p + "mainram.bin", gpu.NDS.MainRAM, gpu.NDS.MainRAMMask + 1);
    FILE* f = fopen((dir + "/" + p + "meta.json").c_str(), "w");
    if (f)
    {
        fprintf(f, "{\"frame\":%llu,\"powcnt1\":%u,\"vramcnt\":[", (unsigned long long)fr, gpu.NDS.PowerControl9);
        for (int i = 0; i < 9; i++) fprintf(f, "%s%u", i ? "," : "", gpu.VRAMCNT[i]);
        fprintf(f, "],\"engA\":"); WriteState(f, baseline[0]); fprintf(f, ",\"engB\":"); WriteState(f, baseline[1]);
        fprintf(f, ",\"ramsize\":%u}\n", gpu.NDS.MainRAMMask + 1); fclose(f);
    }
    fprintf(stderr, "[trace] snapshot written: %s*\n", pre);
}
std::map<std::tuple<u32,u32,u32,u32>, std::pair<u64,u32>> scrollPC;  // (engine, reg, pc, lr) -> (count, last value)
void FlushScroll()
{
    FILE* f = fopen((dir + "/scrollpc.txt").c_str(), "w"); if (!f) return;
    fprintf(f, "engine reg(0x10=BG0HOFS,0x12=BG0VOFS,0x14=BG1HOFS,0x16=BG1VOFS,...) arm9_pc arm9_lr count lastval\n");
    for (auto& kv : scrollPC)
        fprintf(f, "%c %03x %08x %08x %llu %u\n", 'A' + std::get<0>(kv.first), std::get<1>(kv.first), std::get<2>(kv.first), std::get<3>(kv.first),
                (unsigned long long)kv.second.first, kv.second.second);
    fclose(f);
}
} // namespace

void SetHookDelta(s32 d) { for (auto& k : regAdds) k.d = d; }
void SetHookDeltaAt(u32 pc, u32 reg, s32 d) { SetHookDeltaAtCond(pc, reg, d, 0); }
void SetHookDeltaAtCond(u32 pc, u32 reg, s32 d, u32 cond) { for (auto& k : regAdds) if (k.pc == pc && k.reg == reg && k.cond == cond) { k.d = d; return; } RegAdd n; n.pc = pc; n.reg = reg; n.d = d; n.cond = cond; regAdds.push_back(n); HookActive = true; }
void SetDispAnd(u32 m) { dispAndA = m; dispAndB = m; }
// reg | 0x200: SET the register to d (| 0x800: keep the register's low 8 bits = sub-pixel fraction of a 24.8 value)
// reg | 0x200: SET the register to d (d == 0x80000000 = off) instead of adding
// reg | 0x1000: REPLACE: if R[reg] == cond then R[reg] = d (d == 0x80000000 = off)
// reg | 0x100: conditional hook, skipped for screen-fixed sprites (r6 & 0x80, e.g. HUD) in the sprite world->screen routine
static u32 regLogPC = getenv("SR_REGLOG") ? (u32)strtoul(getenv("SR_REGLOG"), nullptr, 0) : 0; static u32 regLogPC2 = getenv("SR_REGLOG2") ? (u32)strtoul(getenv("SR_REGLOG2"), nullptr, 0) : 1;
NDS* gNDS = nullptr; static int regLogF0 = getenv("SR_REGLOG_FROM") ? atoi(getenv("SR_REGLOG_FROM")) : 0, regLogF1 = getenv("SR_REGLOG_TO") ? atoi(getenv("SR_REGLOG_TO")) : 0;
static FILE* regLogF = nullptr;
void PCHook(u32* R, u32 pc) {
    if ((regLogPC == pc || regLogPC2 == pc) && (int)CurFrameForHook >= regLogF0 && (int)CurFrameForHook <= regLogF1) { if (!regLogF) regLogF = fopen((dir + "/reglog.txt").c_str(), "w");
        if (regLogF) { fprintf(regLogF, "f%llu", (unsigned long long)CurFrameForHook); for (int i = 0; i < 15; i++) fprintf(regLogF, " %08x", R[i]); if (gNDS) fprintf(regLogF, " pc=%08x sl2c=%08x sl0=%08x", pc, gNDS->ARM9Read32(R[10] + 0x2c), gNDS->ARM9Read32(R[10])); if (gNDS && getenv("SR_REGLOG_MEMREG")) { int mr = atoi(getenv("SR_REGLOG_MEMREG")); auto rd32 = [&](u32 a) -> s32 { auto& a9 = gNDS->ARM9; if (a >= a9.DTCMBase && a < a9.DTCMBase + 0x4000) return *(s32*)&a9.DTCM[a & 0x3FFC]; return (s32)gNDS->ARM9Read32(a); }; fprintf(regLogF, " mem=%d,%d,%d,%d", rd32(R[mr]), rd32(R[mr] + 4), rd32(R[mr] + 8), rd32(R[mr] + 12)); } fprintf(regLogF, "\n"); } }
 for (auto& k : regAdds) if (k.pc == pc && CurFrameForHook >= regAddFrom && (!k.cond || (k.reg & 0x1000) || R[0] == k.cond) && !((k.reg & 0x100) && (R[6] & 0x80))) { if (k.reg & 0x1000) { if (k.d != (s32)0x80000000 && R[k.reg & 15] == k.cond) R[k.reg & 15] = (u32)k.d; } else if (k.reg & 0x200) { if (k.d != (s32)0x80000000) R[k.reg & 15] = (k.reg & 0x800) ? (((u32)k.d & ~0xFFu) | (R[k.reg & 15] & 0xFFu)) : (u32)k.d; } else R[k.reg & 15] += k.d; } }
bool HookActive = false;
bool WatchActive = false, RWatchActive = false, RLogActive = false;
void MemReadLog(NDS& nds, u32 addr, u32 pc)
{
    for (u32 p : rlogPCs) if (p == pc || p == pc - 8) {
        if (rlogN++ > 20000) return;
        u32 v; { auto& a9 = nds.ARM9; if (addr >= a9.DTCMBase && addr < a9.DTCMBase + 0x4000) v = *(u32*)&a9.DTCM[addr & 0x3FFC]; else v = nds.ARM9Read32(addr); }
        fprintf(rlf, "f%llu lr=%08x pc=%08x addr=%08x val=%d (%.2f px) camx=%.1f camy=%.1f\n", (unsigned long long)frame, nds.ARM9.R[14], pc, addr, (int)v, (int)v / 256.0, (s32)nds.ARM9Read32(0x0236aadc)/256.0, (s32)nds.ARM9Read32(0x0236aae0)/256.0);
        return; }
}
void MemRead(u32 addr, u32 size, u32 pc, u32 lr)
{
    for (auto& r : rwatchAddrs)
        if (addr < r.first + r.second && addr + size > r.first) { auto& st = readPC[std::make_tuple(r.first, size, pc, lr)]; st.n++; if (addr < st.lo) st.lo = addr; if (addr > st.hi) st.hi = addr; return; }
}
void FlushReads()
{
    FILE* f = fopen((dir + "/readpc.txt").c_str(), "w"); if (!f) return;
    for (auto& kv : readPC) fprintf(f, "%08x %u pc=%08x lr=%08x %llu %08x %08x\n", std::get<0>(kv.first), std::get<1>(kv.first), std::get<2>(kv.first), std::get<3>(kv.first), (unsigned long long)kv.second.n, kv.second.lo, kv.second.hi);
    fclose(f);
}
void MemWrite(NDS& nds, u32 addr, u32 val, u32 size, u32 pc, u32 lr)
{
    for (auto& r : watchRanges) { u32 a = r.first;
        if (addr < a + r.second && addr + size > a) { fprintf(wf, "f%llu lr=%08x pc=%08x lr=%08x [%08x]+%u <- %08x\n", (unsigned long long)frame, pc, lr, addr, size, val); return; } }
}

void ScrollWrite(GPU& gpu, u32 engine, u32 addr, u32 val)
{
    if (!inited) Init();
    if (!enabled || !getenv("SR_TRACE_SCROLLPC")) return;
    auto k = std::make_tuple(engine, addr & 0xFFE, gpu.NDS.ARM9.R[15], gpu.NDS.ARM9.R[14]);
    auto& e = scrollPC[k]; e.first++; e.second = val;
}

void Scanline(GPU& gpu, u32 line)
{
    gNDS = &gpu.NDS;
    if (!inited) Init();
    if (!enabled) return;
    gpu.GPU2D_A.DispCnt &= dispAndA; gpu.GPU2D_B.DispCnt &= dispAndB;   // optional layer masking for isolating layers
    Capture(gpu.GPU2D_A, cur[0]); Capture(gpu.GPU2D_B, cur[1]);
    if (linesTarget) { if (line == 0) { lineLog[0].clear(); lineLog[1].clear(); } for (int e = 0; e < 2; e++) lineLog[e].push_back({(u16)line, cur[e]}); }
    if (line == 0) { baseline[0] = cur[0]; baseline[1] = cur[1]; deltas.clear(); return; }
    static EngState prev[2];
    if (line == 1) { prev[0] = baseline[0]; prev[1] = baseline[1]; }
    for (int e = 0; e < 2; e++)
        if (memcmp(&cur[e], &prev[e], sizeof(EngState)) != 0)
        {
            if (deltas.size() < 2000) deltas.push_back({(u16)line, (u8)e, cur[e]});
            prev[e] = cur[e];
        }
}

void VBlank(GPU& gpu)
{
    if (!inited) Init();
    if (!enabled) return;
    frame++; CurFrameForHook = frame;
    if (frame >= pokeFrom) for (auto& k : pokeAdds) { u8* r = gpu.NDS.MainRAM + ((k.a - 0x02000000) & gpu.NDS.MainRAMMask); if (k.sz == 4) *(s32*)r += k.d; else if (k.sz == 2) *(s16*)r += (s16)k.d; }
    for (auto& k : pokes) { u8* r = gpu.NDS.MainRAM + ((k.a - 0x02000000) & gpu.NDS.MainRAMMask); if (k.sz == 1) *r = (u8)k.v; else if (k.sz == 2) *(u16*)r = (u16)k.v; else *(u32*)r = k.v; }
    // one JSON line per frame
    fprintf(jf, "{\"f\":%llu,\"powcnt1\":%u,\"vramcnt\":[", (unsigned long long)frame, gpu.NDS.PowerControl9);
    for (int i = 0; i < 9; i++) fprintf(jf, "%s%u", i ? "," : "", gpu.VRAMCNT[i]);
    fprintf(jf, "],\"engA\":"); WriteState(jf, baseline[0]);
    fprintf(jf, ",\"engB\":"); WriteState(jf, baseline[1]);
    fprintf(jf, ",\"midframe\":%zu,\"deltas\":[", deltas.size());
    size_t shown = deltas.size() < 64 ? deltas.size() : 64;   // first 64 mid-frame register changes, enough to spot HBlank effects
    for (size_t i = 0; i < shown; i++)
    {
        fprintf(jf, "%s{\"line\":%u,\"eng\":%u,\"st\":", i ? "," : "", deltas[i].line, deltas[i].eng);
        WriteState(jf, deltas[i].st); fprintf(jf, "}");
    }
    static const size_t vsz[9] = {128*1024, 128*1024, 128*1024, 128*1024, 64*1024, 16*1024, 16*1024, 32*1024, 16*1024};
    fprintf(jf, "],\"oamA\":%d,\"oamB\":%d,\"oamHash\":\"%016llx\",\"palHash\":\"%016llx\",\"vramHash\":[",
            VisibleSprites(gpu.OAM), VisibleSprites(gpu.OAM + 1024),
            (unsigned long long)Hash(gpu.OAM, sizeof(gpu.OAM)), (unsigned long long)Hash(gpu.Palette, sizeof(gpu.Palette)));
    for (int i = 0; i < 9; i++) fprintf(jf, "%s\"%08llx\"", i ? "," : "", (unsigned long long)(Hash(gpu.VRAM[i], vsz[i]) & 0xFFFFFFFF));
    fprintf(jf, "],\"poly\":%u,\"disp3d\":%u}\n", gpu.GPU3D.RenderNumPolygons, gpu.GPU3D.RenderDispCnt);
    if ((frame & 15) == 0) fflush(jf);
    if ((frame % 300) == 0 && getenv("SR_TRACE_SCROLLPC")) FlushScroll();
    if ((frame % 300) == 0 && RWatchActive) FlushReads();

    if (linesTarget && frame == linesTarget)
    {
        FILE* lf = fopen((dir + "/lines_" + std::to_string(frame) + ".csv").c_str(), "w");
        fprintf(lf, "eng,line,dispcnt,bg0,bg1,bg2,bg3,x0,y0,x1,y1,x2,y2,x3,y3,xref2,yref2,xref3,yref3,a2,b2,c2,d2,a3,b3,c3,d3,mosaicbg\n");
        for (int e = 0; e < 2; e++) for (auto& pr : lineLog[e]) { const EngState& t = pr.second;
            fprintf(lf, "%d,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%u\n", e, pr.first, t.dispcnt, t.bgcnt[0], t.bgcnt[1], t.bgcnt[2], t.bgcnt[3],
              t.bgx[0], t.bgy[0], t.bgx[1], t.bgy[1], t.bgx[2], t.bgy[2], t.bgx[3], t.bgy[3],
              (int)t.bgxref[0], (int)t.bgyref[0], (int)t.bgxref[1], (int)t.bgyref[1], (int)t.rotA[0], (int)t.rotB[0], (int)t.rotC[0], (int)t.rotD[0], (int)t.rotA[1], (int)t.rotB[1], (int)t.rotC[1], (int)t.rotD[1], (unsigned)t.mosaicBG[0]); }
        fclose(lf);
    }
    bool snap = false;
    std::string flag = dir + "/dump_now";
    if (FILE* f = fopen(flag.c_str(), "rb")) { fclose(f); remove(flag.c_str()); snap = true; }
    if (autodump && (frame % autodump) == 0 && frame >= autoFrom && frame <= autoTo) snap = true;
    if (snap) Snapshot(gpu, frame);
}
} // namespace TraceOracle
} // namespace melonDS
