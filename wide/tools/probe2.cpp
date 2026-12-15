// Minimal headless runner for the trace oracle: boots a ROM (FreeBIOS, direct boot) and runs N frames.
// Usage: headless rom.nds frames [script]   script lines: "<frame> <keys>" with keys from A B s(elect) S(tart) R L U D r l
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>
#include <sstream>
#include <memory>
#include <map>
#include <set>
#include <string>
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
    nds.Reset(); if (getenv("SR_SAVE")) { std::ifstream sf(getenv("SR_SAVE"), std::ios::binary); std::vector<u8> sd((std::istreambuf_iterator<char>(sf)), {}); if (!sd.empty()) nds.SetNDSSave(sd.data(), (u32)sd.size()); fprintf(stderr,"save %zu\n", sd.size()); } nds.SetupDirectBoot(argv[1]); fprintf(stderr,"reset+boot ok\n"); nds.Start(); fprintf(stderr,"started\n");
    int frames = atoi(argv[2]);
    // script: hold keys from frame N until next entry
    std::map<int, std::string> script; if (argc > 3) { std::ifstream s(argv[3]); int fr; std::string k; while (s >> fr) { std::getline(s, k); script[fr] = k; } }
    // probe: generic for any DS ROM. env PROBE_AT="f1,f2,..." -> at each listed frame writes PROBE_DIR/ram_<f>.bin (4 MB main RAM) and scr_<f>.raw (2 screens BGRA)
    std::string dir = getenv("PROBE_DIR") ? getenv("PROBE_DIR") : ".";
    std::set<int> at; if (getenv("PROBE_AT")) { std::string s = getenv("PROBE_AT"); size_t p = 0; while (p < s.size()) { at.insert(atoi(s.c_str() + p)); p = s.find(',', p); if (p == std::string::npos) break; p++; } }
    u32 mask = 0xFFF;
    auto bit = [](char c) -> int { switch (c) { case 'A': return 0; case 'B': return 1; case 's': return 2; case 'S': return 3; case 'r': return 4; case 'l': return 5; case 'U': return 6; case 'D': return 7; case 'R': return 8; case 'L': return 9; } return -1; };
    for (int i = 0; i < frames; i++)
    {
        auto it = script.find(i);
        if (it != script.end()) { mask = 0xFFF; for (char c : it->second) { int b = bit(c); if (b >= 0) mask &= ~(1u << b); } nds.SetKeyMask(mask); int tx,ty; size_t tp=it->second.find('T'); if (tp!=std::string::npos && sscanf(it->second.c_str()+tp+1,"%d,%d",&tx,&ty)==2) nds.TouchScreen(tx,ty); else nds.ReleaseScreen(); }
        if (const char* pk=getenv("POKE8")) { int fr; unsigned a,v; const char* q=pk; while (sscanf(q,"%d:%x:%x",&fr,&a,&v)==3) { if (fr<=i) nds.MainRAM[a-0x02000000]=(u8)v; const char* c=strchr(q,','); if(!c)break; q=c+1; } }
        nds.RunFrame();
        if (at.count(i)) {
            char n[512]; snprintf(n, sizeof n, "%s/ram_%d.bin", dir.c_str(), i); FILE* o = fopen(n, "wb"); fwrite(nds.MainRAM, 1, 4 << 20, o); fclose(o);
            void *t = nullptr, *b = nullptr;
            if (nds.GPU.GetFramebuffers(&t, &b) && t && b) { snprintf(n, sizeof n, "%s/scr_%d.raw", dir.c_str(), i); o = fopen(n, "wb"); fwrite(t, 4, 256*192, o); fwrite(b, 4, 256*192, o); fclose(o); }
        }
    }
    printf("ran %d frames\n", frames); return 0;
}
