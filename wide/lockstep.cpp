// Minimal headless runner for the trace oracle: boots a ROM (FreeBIOS, direct boot) and runs N frames.
// Usage: headless rom.nds frames [script]   script lines: "<frame> <keys>" with keys from A B s(elect) S(tart) R L U D r l
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>
#include <sstream>
#include <memory>
#include <map>
#include "NDS.h"
#include "Savestate.h"
#include "TraceOracle.h"
#include "NDSCart.h"
#include "Args.h"
using namespace melonDS;
int main(int argc, char** argv)
{
    if (argc < 3) { fprintf(stderr, "usage: headless rom.nds frames [script]\n"); return 1; }
    std::ifstream f(argv[1], std::ios::binary); std::vector<char> rom((std::istreambuf_iterator<char>(f)), {});
    auto buf = std::make_unique<u8[]>(rom.size()); memcpy(buf.get(), rom.data(), rom.size());
    fprintf(stderr,"rom %zu bytes\n",rom.size());
    NDSArgs args; args.JIT = std::nullopt;
    auto ndsp = std::make_unique<NDS>(std::move(args)); NDS& nds = *ndsp; fprintf(stderr,"nds created\n");
    auto cart = NDSCart::ParseROM(std::move(buf), (u32)rom.size());
    if (!cart) { fprintf(stderr, "ROM parse failed\n"); return 2; }
    fprintf(stderr,"cart parsed\n"); nds.SetNDSCart(std::move(cart)); fprintf(stderr,"cart set\n");
    nds.Reset(); nds.SetupDirectBoot(argv[1]); fprintf(stderr,"reset+boot ok\n"); nds.Start(); fprintf(stderr,"started\n");
    int frames = atoi(argv[2]);
    // script: hold keys from frame N until next entry
    std::map<int, std::string> script; if (argc > 3) { std::ifstream s(argv[3]); int fr; std::string k; while (s >> fr) { std::getline(s, k); script[fr] = k; } }
    int shot = getenv("SR_SHOT_EVERY") ? atoi(getenv("SR_SHOT_EVERY")) : 0; const char* shotdir = getenv("SR_TRACE_DIR") ? getenv("SR_TRACE_DIR") : ".";
    u32 mask = 0xFFF;
    auto bit = [](char c) -> int { switch (c) { case 'A': return 0; case 'B': return 1; case 's': return 2; case 'S': return 3; case 'r': return 4; case 'l': return 5; case 'U': return 6; case 'D': return 7; case 'R': return 8; case 'L': return 9; } return -1; };
    FILE* df = getenv("SR_DUMP") ? fopen(getenv("SR_DUMP"), "wb") : nullptr; int dfrom = getenv("SR_DUMP_FROM") ? atoi(getenv("SR_DUMP_FROM")) : 0;
    // lockstep: every frame is rendered from the same saved state at camera offsets -256,0,+256 for layers full/3D/OBJ; only the D=0 full run advances the game
    const char* od = getenv("SR_LOCK_OUT") ? getenv("SR_LOCK_OUT") : "."; FILE* fo[3][3]; const char* tg[3] = {"m256","p0","p256"}; const char* ln[3] = {"full","d3","obj"};
    u32 lm[3] = {0xFFFFFFFF, 0xFFFFE1FF, 0xFFFFF0FF}; int Ds[3] = {-256, 0, 256};
    for (int d = 0; d < 3; d++) for (int l = 0; l < 3; l++) { char n[512]; snprintf(n, sizeof n, "%s/%s_%s.bin", od, ln[l], tg[d]); fo[d][l] = fopen(n, "wb"); }
    int HF = getenv("SR_HOOKFRAMES") ? atoi(getenv("SR_HOOKFRAMES")) : 99;
    int LAG = getenv("SR_LAG") ? atoi(getenv("SR_LAG")) : 2; std::unique_ptr<melonDS::Savestate> ring[16];
    auto keyAt = [&](int j) { u32 m = 0xFFF; int best = -1; for (auto& kv : script) if (kv.first <= j && kv.first > best) best = kv.first; if (best >= 0) for (char c : script[best]) { int b = bit(c); if (b >= 0) m &= ~(1u << b); } return m; };
    auto loadSt = [&](melonDS::Savestate* sv) { melonDS::Savestate ld(sv->Buffer(), sv->Length(), false); if (!nds.DoSavestate(&ld)) fprintf(stderr, "load failed\n"); };
    for (int i = 0; i < frames; i++)
    {
        auto it = script.find(i);
        if (it != script.end()) { mask = 0xFFF; for (char c : it->second) { int b = bit(c); if (b >= 0) mask &= ~(1u << b); } nds.SetKeyMask(mask); }
        if (i >= dfrom - LAG) { ring[i % 16] = std::make_unique<melonDS::Savestate>(); if (!nds.DoSavestate(ring[i % 16].get())) fprintf(stderr, "save failed\n"); ring[i % 16]->Finish(); }
        bool rec = i >= dfrom + 0;
        auto cap = [&](int d, int l) {
            void *t = nullptr, *b = nullptr;
            if (nds.GPU.GetFramebuffers(&t, &b) && t && b) {
                auto rd = [&](u32 a) { return *(s32*)(nds.MainRAM + (a - 0x02000000)); };
                s32 hdr[6] = { i, rd(0x236aadc), rd(0x236aae0), rd(0x236ab44), (s32)nds.PowerControl9, rd(0x236aae0 - 4 + 0x2c) };
                fwrite(hdr, 4, 6, fo[d][l]); fwrite(t, 4, 256*192, fo[d][l]); fwrite(b, 4, 256*192, fo[d][l]); } };
        if (rec) for (int d : {0, 2, 1}) for (int l = 0; l < 3; l++) {
            if (d == 1 && l == 0) continue;
            loadSt(ring[(i - LAG) % 16].get());
            for (int j = i - LAG; j <= i; j++) { melonDS::TraceOracle::SetHookDelta(j > i - HF ? Ds[d] * 256 : 0); nds.SetKeyMask(keyAt(j)); melonDS::TraceOracle::SetDispAnd(j == i ? lm[l] : 0xFFFFFFFF); nds.RunFrame(); }
            cap(d, l);
        }
        if (rec) loadSt(ring[i % 16].get());
        nds.SetKeyMask(keyAt(i));
        melonDS::TraceOracle::SetHookDelta(0); melonDS::TraceOracle::SetDispAnd(0xFFFFFFFF);
        nds.RunFrame(); if (rec) cap(1, 0);
    }
    for (int d = 0; d < 3; d++) for (int l = 0; l < 3; l++) fclose(fo[d][l]);
    fprintf(stderr, "ran %d frames\n", frames);
    return 0;
}
