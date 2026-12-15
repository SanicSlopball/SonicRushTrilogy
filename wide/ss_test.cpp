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
    auto keyAt = [&](int j) { u32 m = 0xFFF; int best = -1; for (auto& kv : script) if (kv.first <= j && kv.first > best) best = kv.first; if (best >= 0) for (char c : script[best]) { int b = bit(c); if (b >= 0) m &= ~(1u << b); } return m; };
    auto rd = [&](u32 a) { return *(s32*)(nds.MainRAM + (a - 0x02000000)); };
    for (int i = 0; i < 1500; i++) { nds.SetKeyMask(keyAt(i)); nds.RunFrame(); }
    melonDS::Savestate sv; nds.DoSavestate(&sv); sv.Finish();
    std::vector<s32> r[3];
    for (int k = 0; k < 3; k++) {
        { melonDS::Savestate ld(sv.Buffer(), sv.Length(), false); nds.DoSavestate(&ld); }
        for (int i = 1500; i < 1560; i++) { nds.SetKeyMask(keyAt(i)); nds.RunFrame(); r[k].push_back(rd(0x236aadc)); }
    }
    for (int k = 1; k < 3; k++) { int d = -1; for (int i = 0; i < 60; i++) if (r[k][i] != r[0][i]) { d = i; break; } printf("run%d vs run0 first diff at %d\n", k, d); }
    if (r[1] == r[2]) printf("run1==run2\n");
    fprintf(stderr, "ran %d frames\n", frames);
    return 0;
}
