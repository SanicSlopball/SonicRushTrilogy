/* m244: the Rush 1 menu / cutscene model cleanup (wideplay._screen_hires, 'nbr_') in C. A bit-exact port of the numpy code (the old loops are the reference);
   separate library (srnbr.so|.dll) so that a failed load only costs speed (wideplay runs the numpy code). */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#define EXP __declspec(dllexport)
#else
#define EXP __attribute__((visibility("default")))
#endif

static inline int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }
static inline int adiff3(const uint8_t* a, const uint8_t* b) {
    int d0 = a[0] > b[0] ? a[0] - b[0] : b[0] - a[0], d1 = a[1] > b[1] ? a[1] - b[1] : b[1] - a[1], d2 = a[2] > b[2] ? a[2] - b[2] : b[2] - a[2];
    int m = d0 > d1 ? d0 : d1; return m > d2 ? m : d2;
}

/* n1: H x W uint32 (the 3D: a<<24 | b<<16 | g<<8 | r, a = 5 bit alpha); S: H x W x 3 uint8 (the screen); src: H x W u8 (1 = clean background, >= 3 px from the 3D);
   by / bx: H x W int32 nearest clean pixel (NULL: no fringe step); outS: H x W x 3, a copy of S (changed pixels written here).
   Returns the number of changed pixels. */
EXP int sr_nbr_clean(const uint32_t* n1, const uint8_t* S, int H, int W, const int32_t* by, const int32_t* bx, const uint8_t* src, uint8_t* outS)
{
    int changed = 0;
    /* 1. opaque 3D the screen shows a few levels off, with a 3x3 neighbour (opaque 3D) within 40: 3D; 2D continuing outside (clean pixel within 4 px, colour within 12) stays 2D */
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        size_t p = (size_t)y * W + x; uint32_t v = n1[p];
        if (((v >> 24) & 31) != 31) continue;
        uint8_t rg[3] = { (uint8_t)(v & 255), (uint8_t)((v >> 8) & 255), (uint8_t)((v >> 16) & 255) };
        const uint8_t* c = S + p * 3;
        if (adiff3(c, rg) <= 12) continue;
        int ok = 0;
        for (int dy = -1; dy <= 1 && !ok; dy++) for (int dx = -1; dx <= 1 && !ok; dx++) {
            size_t q = (size_t)clampi(y + dy, 0, H - 1) * W + clampi(x + dx, 0, W - 1); uint32_t w = n1[q];
            if (((w >> 24) & 31) != 31) continue;
            uint8_t rq[3] = { (uint8_t)(w & 255), (uint8_t)((w >> 8) & 255), (uint8_t)((w >> 16) & 255) };
            if (adiff3(c, rq) <= 40) ok = 1;
        }
        if (!ok) continue;
        int cont = 0;
        for (int dy = -4; dy <= 4 && !cont; dy++) for (int dx = -4; dx <= 4 && !cont; dx++) {
            size_t q = (size_t)clampi(y + dy, 0, H - 1) * W + clampi(x + dx, 0, W - 1);
            if (src[q] && adiff3(c, S + q * 3) <= 12) cont = 1;
        }
        if (cont) continue;
        memcpy(outS + p * 3, rg, 3); changed++;
    }
    if (!by || !bx) return changed;
    /* 2. the fringe just outside the model (a == 0, not clean): a blend of the model edge colour and the background takes the background */
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        size_t p = (size_t)y * W + x;
        if (((n1[p] >> 24) & 31) != 0 || src[p]) continue;
        const uint8_t* c = S + p * 3; const uint8_t* bg = S + ((size_t)by[p] * W + bx[p]) * 3;
        const uint8_t* mc = NULL;
        for (int dy = -2; dy <= 2 && !mc; dy++) for (int dx = -2; dx <= 2 && !mc; dx++) {
            size_t q = (size_t)clampi(y + dy, 0, H - 1) * W + clampi(x + dx, 0, W - 1);
            if (((n1[q] >> 24) & 31) == 31) mc = S + q * 3;                       /* first opaque model pixel in scan order (dy outer, dx inner) */
        }
        if (!mc) continue;
        int in = 1;
        for (int k = 0; k < 3; k++) {
            int lo = (bg[k] < mc[k] ? bg[k] : mc[k]) - 16, hi = (bg[k] > mc[k] ? bg[k] : mc[k]) + 16;
            if (c[k] < lo || c[k] > hi) { in = 0; break; }
        }
        if (!in || adiff3(c, bg) <= 8) continue;
        int cont = 0;                                                             /* 2D whose colour continues away from the model is not fringe */
        for (int dy = -4; dy <= 4 && !cont; dy++) for (int dx = -4; dx <= 4 && !cont; dx++) {
            size_t q = (size_t)clampi(y + dy, 0, H - 1) * W + clampi(x + dx, 0, W - 1);
            if (!src[q]) continue;
            if (adiff3(c, S + q * 3) > 12) continue;
            const uint8_t* bq = S + ((size_t)by[q] * W + bx[q]) * 3;
            if (adiff3(c, bq) > 8) cont = 1;
        }
        if (cont) continue;
        memcpy(outS + p * 3, bg, 3); changed++;
    }
    return changed;
}
