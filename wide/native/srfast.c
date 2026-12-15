/* Addendum 127: native helpers for the compositor (ctypes; Python fallback when missing). Bit-exact ports of the numpy code. */
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#ifdef _WIN32
#define EXP __declspec(dllexport)
#else
#define EXP __attribute__((visibility("default")))
#endif

/* Compositor.long_runs: img H x W uint32, rows (u8, may be NULL), out H x W u8 (zeroed here). */
EXP int sr_long_runs(const uint32_t* img, int H, int W, int n, const uint8_t* rows, uint8_t* out)
{
    memset(out, 0, (size_t)H * W);
    int* c = (int*)malloc(sizeof(int) * H * 3 + 16); int* c2 = c + H; int nc = 0, nc2 = 0;
    uint8_t* in1 = (uint8_t*)calloc(H, 1);
    for (int y = 0; y < H; y++) {
        if (rows && !rows[y]) continue;
        const uint32_t* r = img + (size_t)y * W; int nz = 0; for (int x = 0; x < W; x++) nz += r[x] != 0;
        if (nz < n) continue;
        int eq = 0; for (int x = 1; x < W; x++) eq += (r[x] == r[x - 1]) && r[x] != 0;
        if (eq >= n - 1) { c[nc++] = y; in1[y] = 1; }
    }
    if (nc < 3) { free(c); free(in1); return 0; }
    for (int k = 0; k < nc; k++) {
        int y = c[k];
        int a = (y - 1 >= 0 && in1[y - 1]), b = (y + 1 < H && in1[y + 1]), a2 = (y - 2 >= 0 && in1[y - 2]), b2 = (y + 2 < H && in1[y + 2]);
        if (!((a && b) || (b && b2) || (a && a2))) continue;
        const uint32_t* r = img + (size_t)y * W; const uint32_t* p = img + (size_t)(y > 0 ? y - 1 : 0) * W; int d = 0;
        for (int x = 0; x < W; x++) d += (r[x] != p[x]) && r[x] != 0;
        if (d >= n) c2[nc2++] = y;
    }
    free(in1);
    if (!nc2) { free(c); return 0; }
    uint8_t* sel = (uint8_t*)calloc(H, 1);
    for (int k = 0; k < nc2; k++) { int y = c2[k]; for (int dy = -1; dy <= 1; dy++) { int yy = y + dy; if (yy < 0) yy = 0; if (yy > H - 1) yy = H - 1; sel[yy] = 1; } }
    int* idx = c; int h = 0; for (int y = 0; y < H; y++) if (sel[y]) idx[h++] = y;
    free(sel);
    uint8_t* run = (uint8_t*)calloc((size_t)h * W, 1); uint8_t* fl = (uint8_t*)calloc((size_t)h * W, 1);
    uint8_t* rr = (uint8_t*)malloc((size_t)h * W); uint8_t* band = (uint8_t*)malloc((size_t)h * W);
    for (int i = 0; i < h; i++) {
        const uint32_t* r = img + (size_t)idx[i] * W; int s = 0;
        while (s < W) { int e = s + 1; while (e < W && r[e] == r[s]) e++; if (e - s >= n && r[s] != 0) memset(run + (size_t)i * W + s, 1, e - s); s = e; }
    }
    for (int i = 1; i < h; i++) if (idx[i] - idx[i - 1] == 1) {
        const uint32_t* r = img + (size_t)idx[i] * W; const uint32_t* p = img + (size_t)idx[i - 1] * W;
        for (int x = 0; x < W; x++) if (r[x] == p[x]) { fl[(size_t)i * W + x] = 1; fl[(size_t)(i - 1) * W + x] = 1; }
    }
    for (size_t k = 0; k < (size_t)h * W; k++) rr[k] = run[k] && !fl[k];
    for (int i = 0; i < h; i++) for (int x = 0; x < W; x++) {
        size_t k = (size_t)i * W + x; uint8_t v = rr[k];
        if (i == 0 || i == h - 1) v = 0;
        else { v = v && rr[k - W] && (idx[i] - idx[i - 1] == 1) && rr[k + W] && (idx[i + 1] - idx[i] == 1); }
        band[k] = v;
    }
    for (int i = 0; i < h; i++) {
        uint8_t* o = out + (size_t)idx[i] * W;
        for (int x = 0; x < W; x++) {
            size_t k = (size_t)i * W + x; uint8_t v = band[k];
            if (i > 0 && idx[i] - idx[i - 1] == 1 && band[k - W]) v = 1;
            if (i < h - 1 && idx[i + 1] - idx[i] == 1 && band[k + W]) v = 1;
            o[x] = v;
        }
    }
    free(run); free(fl); free(rr); free(band); free(c);
    return h;
}

/* Compositor.place_view_sparse, one (pass, engine) record. flags: 1 = fx (compare with the centre pass), 2 = obj long-run test,
   4 = kind is d3 (count fixed/total), 8 = box filter, 16 = need filter. stats[0] += fixed3, stats[1] += tot3. */
EXP void sr_place(const int64_t* idx, const uint32_t* val, int n, const uint32_t* dimg, const uint32_t* ref0, const uint32_t* refm,
                  const uint32_t* reff, const uint8_t* need, const int* box, int flags, int r0, int c0, int xs0c, int xs1c, int nr,
                  int H, int W, uint32_t* out, int64_t* stats)
{
    uint8_t* s0 = (uint8_t*)malloc(n > 0 ? n : 1); uint8_t* keep = (uint8_t*)malloc(n > 0 ? n : 1);
    int rc[192]; memset(rc, 0, sizeof rc);
    for (int k = 0; k < n; k++) {
        int64_t ix = idx[k]; int y = (int)(ix >> 8), x = (int)(ix & 255); int vy = r0 + y, vx = c0 + x; uint8_t ok = 1;
        if (flags & 8) ok = vy >= box[0] && vy < box[1] && vx >= box[2] && vx < box[3];
        if (ok && (flags & 16)) ok = vy < H && vx >= 0 && vx < W && x >= xs0c && x < xs1c && need[(size_t)vy * W + vx];
        keep[k] = ok; uint32_t v = val[k];
        s0[k] = ok && (flags & 1) && v != 0 && ref0[ix] == v;
        if (ok && (flags & 4) && (flags & 1)) { stats[0] += s0[k]; stats[1] += v != 0; }
        if (s0[k] && y < 192) rc[y]++;
    }
    uint8_t* lr = NULL;
    if ((flags & 2) && (flags & 1)) {
        uint8_t rows[192]; int any = 0; for (int y = 0; y < 192; y++) { rows[y] = rc[y] >= 24; any |= rows[y]; }
        if (any) {
            uint8_t r2[192]; memcpy(r2, rows, 192);
            for (int y = 1; y < 192; y++) if (r2[y - 1]) rows[y] = 1;      /* rows_[1:] |= rows_[:-1].copy() */
            memcpy(r2, rows, 192);
            for (int y = 0; y < 191; y++) if (r2[y + 1]) rows[y] = 1;      /* rows_[:-1] |= rows_[1:].copy() */
            lr = (uint8_t*)malloc(192 * 256); sr_long_runs(dimg, 192, 256, 24, rows, lr);
        }
    }
    for (int k = 0; k < n; k++) {
        if (!keep[k]) continue;
        int64_t ix = idx[k]; uint32_t v = val[k]; if (!v) continue;
        int y = (int)(ix >> 8), x = (int)(ix & 255);
        if (x < xs0c || x >= xs1c || y >= nr) continue;
        uint8_t l = lr ? lr[ix] : 0, drop = 0;
        if (s0[k] && !l) drop = 1;
        if (!drop && refm && refm[ix] == v && !l) drop = 1;
        if (!drop && reff && reff[ix] == v) drop = 1;
        if (!drop) out[(size_t)(r0 + y) * W + c0 + x] = v;
    }
    free(lr); free(s0); free(keep);
}

#include <math.h>
/* Super aura shape selection (compose_view, Addendum 121/125): per palette present in so&near, 4-connected components of so&(pal==pv);
   a component is kept when it lies near the body (see the Python). keep is h x w u8 (zeroed here). */
EXP void sr_aura(const uint8_t* so, const uint8_t* pal, const uint8_t* near_, int h, int w, double pcy, double pcx, double prad, int newc, uint8_t* keep)
{
    size_t N = (size_t)h * w; memset(keep, 0, N);
    int present[8] = {0}; for (size_t k = 0; k < N; k++) if (so[k] && near_[k]) present[pal[k] & 7] = 1;
    int* lab = (int*)malloc(sizeof(int) * N); int* stack = (int*)malloc(sizeof(int) * N);
    int cap = 256; double* st = (double*)malloc(sizeof(double) * 8 * cap);
    for (int pv = 0; pv < 8; pv++) {
        if (!present[pv]) continue;
        for (size_t k = 0; k < N; k++) lab[k] = 0;
        int nl = 0;
        for (size_t k0 = 0; k0 < N; k0++) {
            if (!so[k0] || pal[k0] != pv || lab[k0]) continue;
            nl++; if (nl >= cap) { cap *= 2; st = (double*)realloc(st, sizeof(double) * 8 * cap); }
            double* s = st + 8 * nl; s[0] = s[1] = s[2] = s[3] = 0; s[4] = 1e9; s[5] = -1; s[6] = 1e9; s[7] = -1;
            int sp = 0; stack[sp++] = (int)k0; lab[k0] = nl;
            while (sp) {
                int k = stack[--sp]; int y = k / w, x = k % w;
                s[0] += 1; s[1] += near_[k] ? 1 : 0; s[2] += y; s[3] += x;
                if (y < s[4]) s[4] = y; if (y > s[5]) s[5] = y; if (x < s[6]) s[6] = x; if (x > s[7]) s[7] = x;
                int nb[4] = {k - w, k + w, k - 1, k + 1}; int ok[4] = {y > 0, y < h - 1, x > 0, x < w - 1};
                for (int q = 0; q < 4; q++) { if (!ok[q]) continue; int kk = nb[q]; if (so[kk] && pal[kk] == pv && !lab[kk]) { lab[kk] = nl; stack[sp++] = kk; } }
            }
        }
        if (!nl) continue;
        uint8_t* sel = (uint8_t*)calloc(nl + 1, 1); int any = 0;
        for (int i = 1; i <= nl; i++) {
            double* s = st + 8 * i; double t = s[0], n = s[1], cy = s[2] / (t > 1 ? t : 1), cx = s[3] / (t > 1 ? t : 1);
            double d = hypot(cy - pcy, cx - pcx); double lim = 0.45 * prad; if (lim < 10.0) lim = 10.0;
            int k = n >= 0.4 * t && (d <= lim || (newc && t <= 6000 && n >= 0.5 * t && ((s[4] <= pcy && pcy < s[5] + 1 && s[6] <= pcx && pcx < s[7] + 1) || d <= 0.8 * prad)));
            sel[i] = (uint8_t)k; any |= k;
        }
        if (any) for (size_t k = 0; k < N; k++) if (lab[k] && sel[lab[k]]) keep[k] = 1;
        free(sel);
    }
    free(lab); free(stack); free(st);
}

/* Phase 2 (native2d.py): draw the single-pass sprite list of the whole view in the compositor's sprite-layer format (capture format:
   0x80000000 | prio << 24 | 6-bit colour expanded | semi 0x20000000 | palette low 3 bits << 26). ents: n x 28-byte entries
   (s32 x, y; u16 attr0, attr1, attr2, pad; u32 engine; s16 pa, pb, pc, pd). vram: 0x60000 bytes (A 256 KB, B 128 KB), cols: 2 x 256 (+ 16 per virtual palette)
   capture-format colours (OBJ palettes A, B), dc: DISPCNT A, B. Lower index wins at equal priority; engine A over B. Returns sprites drawn. */
typedef struct { int32_t x, y; uint16_t a0, a1, a2, pad; uint32_t eng; int16_t aff[4]; } P2Ent;
static const int SZW[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}, SZH[3][4] = {{8, 16, 32, 64}, {8, 8, 16, 32}, {16, 32, 32, 64}};
EXP int sr_draw_sprites(const uint8_t* entsb, int n, const uint8_t* vram, const uint32_t* cols, const uint32_t* dc, int skip_hud, uint32_t* out, uint8_t* prio, int W, int H)
{
    const P2Ent* ents = (const P2Ent*)entsb; int drawn = 0;
    memset(out, 0, (size_t)W * H * 4); memset(prio, 9, (size_t)W * H);
    for (int pass = 0; pass < 2; pass++)                               /* engine B first, then A on top; within an engine the last entry first */
    for (int k = n - 1; k >= 0; k--) {
        const P2Ent* e = &ents[k]; int eng = e->eng & 1; if (eng != (pass == 0 ? 1 : 0)) continue;
        unsigned a0 = e->a0, a1 = e->a1, a2 = e->a2;
        if ((a0 & 0x300) == 0x200) continue;
        int mode = (a0 >> 10) & 3, shape = a0 >> 14; if (shape == 3 || mode >= 2) continue;
        int pr = (a2 >> 10) & 3, palno = a2 >> 12, c256 = (a0 >> 13) & 1;
        int hud_ = skip_hud && pr == 0 && mode != 1 && palno >= (skip_hud & 0xFF) && palno <= ((skip_hud >> 8) & 0xFF) && !(c256 && (skip_hud & 0x20000));   /* HUD rule: priority 0, palette lo..hi (bit 17: 4 bpp only) */
        if (hud_ && !(skip_hud & 0x40000)) continue;                     /* bit 18: mark (0x40000000, as the workers' capture) instead of skipping */
        int w = SZW[shape][a1 >> 14], h = SZH[shape][a1 >> 14], aff = (a0 >> 8) & 1, dbl = aff && (a0 & 0x200);
        int bw = dbl ? 2 * w : w, bh = dbl ? 2 * h : h;
        if (!(dc[eng] & 0x1000)) continue;                                /* the engine shows no sprites (DISPCNT OBJ off) */
        uint32_t d = dc[eng]; const uint8_t* vr = vram + (eng ? 0x40000 : 0); uint32_t vl = eng ? 0x20000 : 0x40000;
        int oned = (d >> 4) & 1; uint32_t bnd = 32u << ((d >> 20) & 3); unsigned tile = (a2 & 0x3FF) | (eng ? 0u : ((e->eng >> 10) & 3u) << 10);   /* m191: tile high bits (sprite graphics beyond 64 KB) */
        int hf = !aff && (a1 & 0x1000), vf = !aff && (a1 & 0x2000);
        const uint32_t* pal = cols + eng * 256; int vk = e->pad >> 8;   /* m190: virtual OBJ palette k + 1 (after the 512 colours of A and B) */
        int pbase = palno * 16; if (vk && !c256) { pal = cols + 512 + (vk - 1) * 16; pbase = 0; }   /* m193: engine B pieces of such an object too (one slot number for both engines: the B slot 15 drew black) */
        uint32_t extra = 0x80000000u | ((uint32_t)pr << 24) | (mode == 1 ? 0x20000000u : 0) | (c256 ? 0 : ((uint32_t)(palno & 7) << 26)) | (hud_ ? 0x40000000u : 0);
        drawn++;
        for (int yy = 0; yy < bh; yy++) {
            int Y = e->y + yy; if (Y < 0 || Y >= H) continue;
            for (int xx = 0; xx < bw; xx++) {
                int X = e->x + xx; if (X < 0 || X >= W) continue;
                int sx, sy;
                if (aff) { int dx = xx - bw / 2, dy = yy - bh / 2; sx = ((e->aff[0] * dx + e->aff[1] * dy) >> 8) + w / 2; sy = ((e->aff[2] * dx + e->aff[3] * dy) >> 8) + h / 2;
                           if (sx < 0 || sx >= w || sy < 0 || sy >= h) continue; }
                else { sx = hf ? w - 1 - xx : xx; sy = vf ? h - 1 - yy : yy; }
                uint32_t addr;
                if (oned) { uint32_t t = (sy >> 3) * (w >> 3) + (sx >> 3); addr = tile * bnd + (c256 ? t * 64 + (sy & 7) * 8 + (sx & 7) : t * 32 + (sy & 7) * 4 + ((sx & 7) >> 1)); }
                else addr = c256 ? (tile & ~1u) * 32 + ((sy >> 3) * 32 + (sx >> 3) * 2) * 32 + (sy & 7) * 8 + (sx & 7) : tile * 32 + ((sy >> 3) * 32 + (sx >> 3)) * 32 + (sy & 7) * 4 + ((sx & 7) >> 1);
                uint8_t b = vr[addr % vl]; unsigned idx = c256 ? b : ((sx & 1) ? b >> 4 : b & 15); if (!idx) continue;
                size_t o = (size_t)Y * W + X; if (pr > prio[o]) continue;
                out[o] = extra | pal[c256 ? idx : pbase + idx]; prio[o] = (uint8_t)pr;
            }
        }
    }
    return drawn;
}

/* m292 (user: Colors must match its art 1:1): the same sprite list drawn at the art's own resolution. Colors draws a 340-column world
   slice into 256 screen columns: every stage sprite is affine with pa = 340, pd = 256 (the squeeze), so the DS screen drops one art column
   in four. Here an entry at screen x is placed at art x = x * xk / 256 - x0 and its matrix loses the squeeze (pa, pc * 256 / xk): a sprite
   whose matrix is only the squeeze maps one art pixel to one texel. Centres are rounded to whole art pixels (no half-pixel phase).
   Non-affine entries keep 1:1 texels at the scaled place. Same output format and priority rules as sr_draw_sprites. */
EXP int sr_draw_sprites_art(const uint8_t* entsb, int n, const uint8_t* vram, const uint32_t* cols, const uint32_t* dc, int skip_hud, uint32_t* out, uint8_t* prio, int W, int H, int xk, int x0, const uint8_t* artx)
{
    const P2Ent* ents = (const P2Ent*)entsb; int drawn = 0;
    memset(out, 0, (size_t)W * H * 4); memset(prio, 9, (size_t)W * H);
    for (int pass = 0; pass < 2; pass++)
    for (int k = n - 1; k >= 0; k--) {
        const P2Ent* e = &ents[k]; int eng = e->eng & 1; if (eng != (pass == 0 ? 1 : 0)) continue;
        unsigned a0 = e->a0, a1 = e->a1, a2 = e->a2;
        if ((a0 & 0x300) == 0x200) continue;
        int mode = (a0 >> 10) & 3, shape = a0 >> 14; if (shape == 3 || mode >= 2) continue;
        int pr = (a2 >> 10) & 3, palno = a2 >> 12, c256 = (a0 >> 13) & 1;
        int hud_ = skip_hud && pr == 0 && mode != 1 && palno >= (skip_hud & 0xFF) && palno <= ((skip_hud >> 8) & 0xFF) && !(c256 && (skip_hud & 0x20000));
        if (hud_ && !(skip_hud & 0x40000)) continue;
        int w = SZW[shape][a1 >> 14], h = SZH[shape][a1 >> 14], aff = (a0 >> 8) & 1, dbl = aff && (a0 & 0x200);
        int bw = dbl ? 2 * w : w, bh = dbl ? 2 * h : h;
        if (!(dc[eng] & 0x1000)) continue;
        uint32_t d = dc[eng]; const uint8_t* vr = vram + (eng ? 0x40000 : 0); uint32_t vl = eng ? 0x20000 : 0x40000;
        int oned = (d >> 4) & 1; uint32_t bnd = 32u << ((d >> 20) & 3); unsigned tile = (a2 & 0x3FF) | (eng ? 0u : ((e->eng >> 10) & 3u) << 10);
        int hf = !aff && (a1 & 0x1000), vf = !aff && (a1 & 0x2000);
        const uint32_t* pal = cols + eng * 256; int vk = e->pad >> 8;
        int pbase = palno * 16; if (vk && !c256) { pal = cols + 512 + (vk - 1) * 16; pbase = 0; }
        uint32_t extra = 0x80000000u | ((uint32_t)pr << 24) | (mode == 1 ? 0x20000000u : 0) | (c256 ? 0 : ((uint32_t)(palno & 7) << 26)) | (hud_ ? 0x40000000u : 0);
        drawn++;
        int64_t pa = e->aff[0], pb = e->aff[1], pc = e->aff[2], pd = e->aff[3];
        int ax0, axn;   /* art columns of the box */
        int64_t cxa = 0;
        if (aff) {
            int64_t c2 = (int64_t)(2 * e->x + bw) * xk;  /* 2 * centre * xk (screen) */
            cxa = (c2 + 256) / 512 - x0; if (c2 + 256 < 0) cxa = -((-(c2 + 256) + 511) / 512) - x0;   /* round(centre * xk / 256) - x0 */
            int hw = (int)(((int64_t)bw * xk + 511) / 512) + 2; ax0 = (int)cxa - hw; axn = 2 * hw;
        } else { int64_t c2 = (int64_t)e->x * xk; ax0 = (int)((c2 >= 0 ? c2 + 128 : c2 - 128) / 256) - x0; axn = w; }
        if (artx && artx[k]) {   /* artx[k] = 1: x is already an art column (strip rows laid edge to edge by the caller) */
            if (aff) { cxa = e->x + bw / 2 - x0; int hw = (int)(((int64_t)bw * xk + 511) / 512) + 2; ax0 = (int)cxa - hw; axn = 2 * hw; } else { ax0 = e->x - x0; axn = w; } }
        for (int yy = 0; yy < bh; yy++) {
            int Y = e->y + yy; if (Y < 0 || Y >= H) continue;
            for (int xi = 0; xi < axn; xi++) {
                int X = ax0 + xi; if (X < 0 || X >= W) continue;
                int sx, sy;
                if (aff) {
                    int64_t dxa = X - cxa, dy = yy - bh / 2;   /* art px from the centre; screen dx = dxa * 256 / xk */
                    int64_t nx = pa * dxa * 256 + pb * dy * xk, ny = pc * dxa * 256 + pd * dy * xk, den = (int64_t)xk * 256;
                    int64_t fx = nx >= 0 ? nx / den : -((-nx + den - 1) / den), fy = ny >= 0 ? ny / den : -((-ny + den - 1) / den);
                    sx = (int)fx + w / 2; sy = (int)fy + h / 2;
                    if (sx < 0 || sx >= w || sy < 0 || sy >= h) continue;
                } else { if (xi >= w) continue; sx = hf ? w - 1 - xi : xi; sy = vf ? h - 1 - yy : yy; }
                uint32_t addr;
                if (oned) { uint32_t t = (sy >> 3) * (w >> 3) + (sx >> 3); addr = tile * bnd + (c256 ? t * 64 + (sy & 7) * 8 + (sx & 7) : t * 32 + (sy & 7) * 4 + ((sx & 7) >> 1)); }
                else addr = c256 ? (tile & ~1u) * 32 + ((sy >> 3) * 32 + (sx >> 3) * 2) * 32 + (sy & 7) * 8 + (sx & 7) : tile * 32 + ((sy >> 3) * 32 + (sx >> 3)) * 32 + (sy & 7) * 4 + ((sx & 7) >> 1);
                uint8_t b = vr[addr % vl]; unsigned idx = c256 ? b : ((sx & 1) ? b >> 4 : b & 15); if (!idx) continue;
                size_t o = (size_t)Y * W + X; if (pr > prio[o]) continue;
                out[o] = extra | pal[c256 ? idx : pbase + idx]; prio[o] = (uint8_t)pr;
            }
        }
    }
    return drawn;
}

/* m146: per-screen masks of screen_hires (Colors / Rush Adventure arena screens at full resolution), the numpy steps in one pass.
   n1: the 1x render of the chosen 3D list (alpha 5 bits << 24 | rgb), S: the DS screen (rgb, uint8 x3), both h x w (a crop).
   und (out, rgb): the screen without 3D (translucent 3D un-blended, unknown pixels from the nearest known one, multi-source BFS);
   show (out): 1 = the full-resolution 3D replaces this pixel. Same rules as the numpy version: opaque 3D the screen does not show
   (|diff| > 12 in a channel) is kept 1x after a 1-iteration cross opening; silhouettes grow by one pixel (cross) into a == 0 pixels. */
EXP int sr_screen_masks(const uint32_t* n1, const uint8_t* S, int h, int w, uint8_t* und, uint8_t* show)
{
    int n = h * w; uint8_t* a = (uint8_t*)malloc(n); uint8_t* src = (uint8_t*)malloc(n); uint8_t* mis = (uint8_t*)malloc(n); uint8_t* tmp = (uint8_t*)malloc(n);
    int* q = (int*)malloc(sizeof(int) * n); if (!a || !src || !mis || !tmp || !q) { free(a); free(src); free(mis); free(tmp); free(q); return -1; }
    int qh = 0, qt = 0;
    for (int i = 0; i < n; i++) {
        uint32_t v = n1[i]; int al = (v >> 24) & 31; a[i] = (uint8_t)al;
        int r = v & 255, g = (v >> 8) & 255, b = (v >> 16) & 255; const uint8_t* s = S + 3 * i; uint8_t* u = und + 3 * i;
        u[0] = s[0]; u[1] = s[1]; u[2] = s[2]; show[i] = 0; mis[i] = 0; src[i] = 0;
        if (al == 31) {   /* m149: a match anywhere in the screen's 3x3 neighbourhood (texel choices of two rasterisers differ by a pixel) */
            /* m165: only the bucket of the minimum matters (<= 12 / <= 64 / more): the centre first, stop at the first neighbour <= 12 (same result) */
            /* (best > 64: the result is 3 whatever the other way gives, so it is skipped; best in 13..64: only whether the other way is > 64 matters) */
            static const int NB[9][2] = { {0, 0}, {-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, -1}, {1, 0}, {1, 1} };
            int y0 = i / w, x0 = i % w, best = 999, in_ = y0 > 0 && y0 < h - 1 && x0 > 0 && x0 < w - 1;
            for (int k9 = 0; k9 < 9 && best > 12; k9++) { int yy = y0 + NB[k9][0], xx = x0 + NB[k9][1]; if (!in_ && (yy < 0 || yy >= h || xx < 0 || xx >= w)) continue;
                const uint8_t* t = S + 3 * (yy * w + xx); int d = abs(t[0] - r); int d1 = abs(t[1] - g), d2 = abs(t[2] - b); if (d1 > d) d = d1; if (d2 > d) d = d2; if (d < best) best = d; }
            int best2 = 999, th2 = best <= 12 ? 12 : 64;   /* and the other way: the screen's pixel must appear in the 3D's 3x3 neighbourhood (thin 2D in front: HUD text) */
            if (best <= 64) for (int k9 = 0; k9 < 9 && best2 > th2; k9++) { int yy = y0 + NB[k9][0], xx = x0 + NB[k9][1]; if (!in_ && (yy < 0 || yy >= h || xx < 0 || xx >= w)) continue;
                uint32_t v2 = n1[yy * w + xx]; if (((v2 >> 24) & 31) != 31) continue;
                int d = abs(s[0] - (int)(v2 & 255)); int d1 = abs(s[1] - (int)((v2 >> 8) & 255)), d2 = abs(s[2] - (int)((v2 >> 16) & 255)); if (d1 > d) d = d1; if (d2 > d) d = d2; if (d < best2) best2 = d; }
            if (best2 > best) best = best2;
            mis[i] = best > 12 ? (best > 64 ? 3 : 1) : 0; }   /* 3: far from everything near (2D in front: HUD text): kept by the opening */
        else if (al > 0) {
            int ok = 1, uu[3]; int c3[3] = { r, g, b };
            for (int k = 0; k < 3; k++) { int x = (s[k] * 31 - c3[k] * al); int dn = 31 - al; int qv = x >= 0 ? x / dn : -((-x + dn - 1) / dn); uu[k] = qv; if (qv < -12 || qv > 267) ok = 0; }
            if (ok) { for (int k = 0; k < 3; k++) u[k] = (uint8_t)(uu[k] < 0 ? 0 : uu[k] > 255 ? 255 : uu[k]); src[i] = 1; show[i] = 1; }
        } else src[i] = 1;
        if (src[i]) q[qt++] = i;
    }
    /* unknown pixels: value of the nearest known one (BFS, 8 neighbours) */
    /* m165: same visiting order; interior pixels without bounds tests, no division per pixel */
    if (qt < n) { const int off[8] = { -w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1 }; const int ody[8] = { -1, -1, -1, 0, 0, 1, 1, 1 }, odx[8] = { -1, 0, 1, -1, 1, -1, 0, 1 };
        while (qh < qt) { int i = q[qh++]; int y = i / w, x = i - y * w; const uint8_t* ui = und + 3 * i;
            if (y > 0 && y < h - 1 && x > 0 && x < w - 1) {
                for (int k = 0; k < 8; k++) { int j = i + off[k]; if (src[j]) continue; src[j] = 2; uint8_t* uj = und + 3 * j; uj[0] = ui[0]; uj[1] = ui[1]; uj[2] = ui[2]; q[qt++] = j; }
            } else {
                for (int k = 0; k < 8; k++) { int yy = y + ody[k], xx = x + odx[k]; if (yy < 0 || yy >= h || xx < 0 || xx >= w) continue;
                    int j = yy * w + xx; if (src[j]) continue; src[j] = 2; uint8_t* uj = und + 3 * j; uj[0] = ui[0]; uj[1] = ui[1]; uj[2] = ui[2]; q[qt++] = j; }
            } } }
    /* opening of mis (cross, 1 iteration; outside = 0) */
    /* (rows / columns as nested loops below; the conditions are the same) */
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { int i = y * w + x;
        tmp[i] = mis[i] && y > 0 && mis[i - w] && y < h - 1 && mis[i + w] && x > 0 && mis[i - 1] && x < w - 1 && mis[i + 1]; }
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { int i = y * w + x;
        mis[i] = tmp[i] || (y > 0 && tmp[i - w]) || (y < h - 1 && tmp[i + w]) || (x > 0 && tmp[i - 1]) || (x < w - 1 && tmp[i + 1]) || (mis[i] == 3); }
    for (int i = 0; i < n; i++) if (a[i] == 31 && !mis[i]) show[i] = 1;
    memcpy(tmp, show, n);
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { int i = y * w + x; if (a[i] != 0 || show[i]) continue;
        if ((y > 0 && tmp[i - w]) || (y < h - 1 && tmp[i + w]) || (x > 0 && tmp[i - 1]) || (x < w - 1 && tmp[i + 1])) show[i] = 1; }
    free(a); free(src); free(mis); free(tmp); free(q); return 0;
}

/* m165: the full-resolution frame's per-pixel mask in one pass (was _rgb_same + ~front & same + two shifted ORs over the view):
   bit 0 = 3D may show (vis[i * vstride] > vthr) and the final picture equals the layer mix there (nothing drawn after it),
   bit 1 = rec[i] (recolour), bit 2 = drop[i] (drop translucent 3D). fin / pnt: H x W x 3; rec / drop may be NULL. */
EXP void sr_hires_mask(const uint8_t* fin, const uint8_t* pnt, const uint8_t* vis, int vstride, int vthr, const uint8_t* rec, const uint8_t* drop, int n, uint8_t* out)
{
    for (int i = 0; i < n; i++) {                                         /* branch-free (the data is noisy: mispredicted branches cost 3x) */
        const uint8_t* a = fin + 3 * (size_t)i; const uint8_t* b = pnt + 3 * (size_t)i;
        unsigned d = (unsigned)(a[0] ^ b[0]) | (unsigned)(a[1] ^ b[1]) | (unsigned)(a[2] ^ b[2]);
        out[i] = (uint8_t)((vis[(size_t)i * vstride] > vthr) & (d == 0));
    }
    if (rec) for (int i = 0; i < n; i++) out[i] |= (uint8_t)((rec[i] != 0) << 1);
    if (drop) for (int i = 0; i < n; i++) out[i] |= (uint8_t)((drop[i] != 0) << 2);
}

/* m165: HUD element boxes: m (H x W bytes, nonzero = HUD pixel) -> 4 px tiles (any), dilated twice with the cross, 4-connected components
   in raster order of their first tile (scipy label order); out[4k..4k+3] = y0, y1, x0, x1 in pixels (tile box * 4). Returns the count
   (at most maxn). Same boxes as nd.find_objects(nd.label(nd.binary_dilation(tiles, iterations=2))). */
EXP int sr_tile_boxes(const uint8_t* m, int H, int W, int* out, int maxn)
{
    int th = H / 4, tw = W / 4, n = th * tw; if (n <= 0) return 0;
    uint8_t* a = (uint8_t*)calloc(n, 1); uint8_t* b = (uint8_t*)calloc(n, 1); int* lab = (int*)calloc(n, sizeof(int)); int* q = (int*)malloc(sizeof(int) * n);
    if (!a || !b || !lab || !q) { free(a); free(b); free(lab); free(q); return -1; }
    for (int y = 0; y < th * 4; y++) for (int x = 0; x < tw * 4; x++) if (m[(size_t)y * W + x]) a[(y >> 2) * tw + (x >> 2)] = 1;
    for (int it = 0; it < 2; it++) {
        for (int y = 0; y < th; y++) for (int x = 0; x < tw; x++) { int i = y * tw + x;
            b[i] = a[i] || (y > 0 && a[i - tw]) || (y < th - 1 && a[i + tw]) || (x > 0 && a[i - 1]) || (x < tw - 1 && a[i + 1]); }
        memcpy(a, b, n);
    }
    int nl = 0;
    for (int s = 0; s < n; s++) {
        if (!a[s] || lab[s]) continue;
        int id = ++nl, qh = 0, qt = 0, y0 = th, y1 = -1, x0 = tw, x1 = -1; lab[s] = id; q[qt++] = s;
        while (qh < qt) { int i = q[qh++], y = i / tw, x = i % tw;
            if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x;
            int nb[4] = { y > 0 ? i - tw : -1, y < th - 1 ? i + tw : -1, x > 0 ? i - 1 : -1, x < tw - 1 ? i + 1 : -1 };
            for (int k = 0; k < 4; k++) { int j = nb[k]; if (j >= 0 && a[j] && !lab[j]) { lab[j] = id; q[qt++] = j; } } }
        if (nl <= maxn) { int* o = out + 4 * (nl - 1); o[0] = y0 * 4; o[1] = (y1 + 1) * 4; o[2] = x0 * 4; o[3] = (x1 + 1) * 4; }
    }
    free(a); free(b); free(lab); free(q); return nl < maxn ? nl : maxn;
}

/* m165: screen_hires' list match score: every 3rd opaque pixel of the 1x render (raster order), ok when some pixel of the screen's 3x3
   neighbourhood (coordinates clamped to the screen, as np.clip) is within 12 in every channel. Returns the opaque count; *nok / *ns = ok / sampled. */
EXP int sr_match_score(const uint32_t* n1, const uint8_t* S, int h, int w, int* nok, int* ns)
{
    int n = h * w, cnt = 0, ok = 0, smp = 0;
    for (int i = 0; i < n; i++) {
        uint32_t v = n1[i]; if (((v >> 24) & 31) != 31) continue;
        if (cnt++ % 3) continue;
        smp++; int r = v & 255, g = (v >> 8) & 255, b = (v >> 16) & 255, y0 = i / w, x0 = i % w, hit = 0;
        static const int NB[9][2] = { {0, 0}, {0, 1}, {0, -1}, {1, 0}, {-1, 0}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1} };
        for (int k = 0; k < 9 && !hit; k++) { int yy = y0 + NB[k][0], xx = x0 + NB[k][1]; yy = yy < 0 ? 0 : yy > h - 1 ? h - 1 : yy; xx = xx < 0 ? 0 : xx > w - 1 ? w - 1 : xx;
            const uint8_t* t = S + 3 * ((size_t)yy * w + xx); hit = abs(t[0] - r) <= 12 && abs(t[1] - g) <= 12 && abs(t[2] - b) <= 12; }
        ok += hit;
    }
    *nok = ok; *ns = smp; return cnt;
}

/* m165: the boss arena painter (compose_boss bpaint_) in one pass: base (n x 3 int32: black, sky panorama or space backdrop), the 3D layer at
   priority p3 (5-bit alpha blend over what is below), sprites by priority (objv: bit 31 present, bits 24-25 priority); priorities 3 -> 0.
   canvas = the picture; und (may be NULL) = the same without 3D; cov (may be NULL) = 1 where an opaque 3D pixel would be the top layer. */
EXP void sr_boss_paint(const int32_t* base, const uint32_t* d3v, const uint32_t* objv, int n, int p3, uint8_t* canvas, uint8_t* und, uint8_t* cov)
{
    for (int i = 0; i < n; i++) {
        int c0 = base[3 * i], c1 = base[3 * i + 1], c2 = base[3 * i + 2], u0 = c0, u1 = c1, u2 = c2, cv = 0;
        uint32_t o = objv[i], d = d3v[i]; int op = (o >> 31) == 1, opr = (o >> 24) & 3, a = (d >> 24) & 31;
        for (int p = 3; p >= 0; p--) {
            if (p == p3) {
                if (a > 0) { c0 = (a * (int)(d & 255) + (31 - a) * c0) / 31; c1 = (a * (int)((d >> 8) & 255) + (31 - a) * c1) / 31; c2 = (a * (int)((d >> 16) & 255) + (31 - a) * c2) / 31; }
                cv = 1;
            }
            if (op && opr == p) { c0 = u0 = (int)(o & 255); c1 = u1 = (int)((o >> 8) & 255); c2 = u2 = (int)((o >> 16) & 255); cv = 0; }
        }
        canvas[3 * i] = (uint8_t)c0; canvas[3 * i + 1] = (uint8_t)c1; canvas[3 * i + 2] = (uint8_t)c2;
        if (und) { und[3 * i] = (uint8_t)u0; und[3 * i + 1] = (uint8_t)u1; und[3 * i + 2] = (uint8_t)u2; }
        if (cov) cov[i] = (uint8_t)cv;
    }
}

/* m221 (user perf log: Colors act-clear results 53 ms / frame at 4x): the results screen's brightening (c + (255 - c) * e, a 256-entry
   table) on the hi-res 3D pixels: img (H*s x W*s, ch channels, row stride in bytes), mask (H x W, 1 = brighten), box y0..y1 x0..x1 at 1x. */
EXP void sr_bright(unsigned char* img, int stride, int ch, const unsigned char* mask, int mw, int y0, int y1, int x0, int x1, int s, const unsigned char* lut)
{
    for (int y = y0; y < y1; y++) for (int sy = 0; sy < s; sy++) {
        unsigned char* row = img + (size_t)(y * s + sy) * stride; const unsigned char* mr = mask + (size_t)y * mw;
        for (int x = x0; x < x1; x++) { if (!mr[x]) continue; unsigned char* p = row + (size_t)x * s * ch;
            for (int sx = 0; sx < s; sx++, p += ch) { p[0] = lut[p[0]]; p[1] = lut[p[1]]; p[2] = lut[p[2]]; } } }
}
