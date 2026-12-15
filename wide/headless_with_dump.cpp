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
    for (int i = 0; i < frames; i++)
    {
        auto it = script.find(i);
        if (it != script.end()) { mask = 0xFFF; for (char c : it->second) { int b = bit(c); if (b >= 0) mask &= ~(1u << b); } nds.SetKeyMask(mask); }
        nds.RunFrame();
        if (df && i >= dfrom) { void *t = nullptr, *b = nullptr;
            if (nds.GPU.GetFramebuffers(&t, &b) && t && b) {
                auto rd = [&](u32 a) { return *(s32*)(nds.MainRAM + (a - 0x02000000)); };
                s32 hdr[6] = { i, rd(0x236aadc), rd(0x236aae0), rd(0x236ab44), (s32)nds.PowerControl9, rd(0x236aae0 - 4 + 0x2c) };
                fwrite(hdr, 4, 6, df); fwrite(t, 4, 256*192, df); fwrite(b, 4, 256*192, df); } }
        if (shot && i % shot == 0) {
            void *t = nullptr, *b = nullptr;
            if (nds.GPU.GetFramebuffers(&t, &b) && t && b) {
                char n[256]; snprintf(n, sizeof n, "%s/shot_%06d.raw", shotdir, i);
                FILE* o = fopen(n, "wb"); if (o) { fwrite(t, 4, 256*192, o); fwrite(b, 4, 256*192, o); fclose(o); }
                snprintf(n, sizeof n, "%s/shot_%06d.txt", shotdir, i); FILE* c = fopen(n, "w");
                if (c) { auto rd = [&](u32 a) { return *(s32*)(nds.MainRAM + (a - 0x02000000)); }; fprintf(c, "%d %d %d %d %u\n", rd(0x236aadc), rd(0x236aae0), rd(0x236ab40), rd(0x236ab44), nds.PowerControl9); fclose(c); }
            }
        }
    }
    fprintf(stderr, "ran %d frames\n", frames);
    return 0;
}
