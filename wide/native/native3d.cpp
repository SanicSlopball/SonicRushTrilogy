// native3d.cpp - Phase 1 native 3D renderer for the Sonic Rush DS trilogy widescreen player (Addendum 135).
//
// The centre worker exports every polygon the game submits, before the DS clips it to the 256x192 screen (melonDS GPU3D Exp3D*).
// This library draws that list with OpenGL into the whole 16:9 view at any integer scale (1x = 683x384, 4x = 2732x1536),
// with DS rules: texture formats decoded in the shader from a copy of texture VRAM (nearest texel, no filtering), modulate /
// decal / toon / highlight, polygon alpha + texture alpha, alpha test, DS translucency blending, translucent polygon IDs,
// depth-write bit for translucent polygons, depth-equal test, shadow masks, edge marking and fog in a final pass.
// The output is packed exactly like the workers' 3D capture layer (CapD3): A = 5-bit alpha, B G R = 6-bit colour expanded to 8,
// so the compositor can use it in place of the stitched 3D layer.
//
// C API (ctypes):  n3d_init(W, H, scale) -> 0 ok;  n3d_render(state, vram, polys, npolys, ox, r0, flags, out);  n3d_info() -> GL renderer
// Context: headless EGL (Linux, Android) or a hidden WGL window (Windows). The renderer owns its context and FBO.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <vector>
#include <string>
#include <algorithm>
#include <cmath>
#include <mutex>
#include "glad/glad.h"
#ifdef _WIN32
#include <windows.h>
#else
#include "glad/glad_egl.h"
#endif

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef int16_t s16; typedef int32_t s32;
struct Exp3DVert { s32 p[4]; u8 c[3]; u8 pad; s16 t[2]; };
struct Exp3DPoly { u32 attr, texparam, texpal; u16 vp[4]; u8 nv, flags; s16 shy, shx; u8 pad2[2]; Exp3DVert v[4]; };
struct Exp3DState { u32 dispcnt, alpharef, clear1, clear2, fogcolor, fogoffset, flush; s32 shown3dy; u16 toon[32]; u16 edge[8]; u8 fogdensity[34]; u8 pad[2]; };
static_assert(sizeof(Exp3DVert) == 24, "vert"); static_assert(sizeof(Exp3DPoly) == 124, "poly"); static_assert(sizeof(Exp3DState) == 148, "state");

#if defined(_WIN32)
#define N3D_API extern "C" __declspec(dllexport)
#else
#define N3D_API extern "C" __attribute__((visibility("default")))
#endif

static int gW = 0, gH = 0, gS = 1, gFW = 0, gFH = 0; static bool gOK = false; static std::string gInfo, gErr;
static GLuint fbo = 0, texCol = 0, texAttr = 0, texDep = 0, rbDepth = 0, fboOut = 0, texOut = 0, texVram = 0, vao = 0, vbo = 0, vaoFull = 0;
static GLuint progPoly = 0, progFinal = 0, progClear = 0, progDown = 0, progHi = 0, progPresent = 0;
static GLuint fboSmall = 0, texSmall = 0, fboHi = 0, texHi = 0, texFin = 0, texUnd = 0, texMask = 0, texLut = 0;
static float gGeoXk = 1.f, gGeoX0 = 0.f;   // m292: art geometry of the next render (n3d_render_art)
static GLuint texArt = 0; static int gArtW = 0, gArtH = 0, gArtXk = 256; static bool gArtOn = false;   // m250: Colors terrain at art resolution (one use per n3d_set_art)
typedef void (*PFN_TB)(void); static PFN_TB pTextureBarrier = nullptr;
// Addendum 140: direct presentation. The renderer's context shares objects with the window's GL context (registered by n3d_share_current
// on the window's thread); the full-resolution frame stays on the GPU in one of 3 textures (texHiN), fences order producer and consumer.
static std::recursive_mutex gMx;   // compose thread (render / hires / rebuild) vs window thread (present)
static void* gShare = nullptr; static int gSharePF = 0; static void* gWinDC = nullptr; static void* gWinDpy = nullptr; static void* gWinDraw = nullptr; static void* gWinRead = nullptr;   // m131: the window's context, re-asserted when presenting   // m131: the window's pixel format (Windows): contexts share most reliably on the same format
 static int gShareGen = 0, gCtxGen = 0; static bool gShared = false;
#define NHI 6   /* m157: frame texture ring (two screens per frame in the two-screen scenes, GPU only) */
static GLuint texHiN[NHI] = {0}, fboHiN[NHI] = {0}; static GLsync fenceProd[NHI] = {0}, fenceCons[NHI] = {0}; static int hiNext = 0, hiLatest = -1;

// ---------------------------------------------------------------- context
#ifdef _WIN32
static HWND hwnd_; static HDC hdc_; static HGLRC hrc_;
static void* gl_proc(const char* n) { void* p = (void*)wglGetProcAddress(n); if (!p || p == (void*)1 || p == (void*)2 || p == (void*)3 || p == (void*)-1) { static HMODULE m = LoadLibraryA("opengl32.dll"); p = (void*)GetProcAddress(m, n); } return p; }
static bool make_context() {
    WNDCLASSA wc = {}; wc.lpfnWndProc = DefWindowProcA; wc.hInstance = GetModuleHandleA(nullptr); wc.lpszClassName = "n3dwnd"; RegisterClassA(&wc);
    hwnd_ = CreateWindowA("n3dwnd", "n3d", WS_OVERLAPPEDWINDOW, 0, 0, 16, 16, nullptr, nullptr, wc.hInstance, nullptr); if (!hwnd_) { gErr = "CreateWindow"; return false; }
    hdc_ = GetDC(hwnd_); PIXELFORMATDESCRIPTOR pfd = {}; pfd.nSize = sizeof pfd; pfd.nVersion = 1; pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER; pfd.iPixelType = PFD_TYPE_RGBA; pfd.cColorBits = 32; pfd.cDepthBits = 24;
    { int pf_ = gSharePF > 0 ? gSharePF : ChoosePixelFormat(hdc_, &pfd); PIXELFORMATDESCRIPTOR d_ = {}; DescribePixelFormat(hdc_, pf_, sizeof d_, &d_);
      if (!SetPixelFormat(hdc_, pf_, &d_)) SetPixelFormat(hdc_, ChoosePixelFormat(hdc_, &pfd), &pfd); }
    HGLRC tmp = wglCreateContext(hdc_); wglMakeCurrent(hdc_, tmp);
    typedef HGLRC (WINAPI *PFNCCA)(HDC, HGLRC, const int*); PFNCCA cca = (PFNCCA)wglGetProcAddress("wglCreateContextAttribsARB");
    if (cca) { const int at[] = {0x2091, 3, 0x2092, 3, 0x9126, 0x00000001, 0}; HGLRC c = getenv("N3D_NOSHARE") ? nullptr : cca(hdc_, (HGLRC)gShare, at); gShared = c && gShare; if (!c && gShare) c = cca(hdc_, nullptr, at); if (c) { wglMakeCurrent(nullptr, nullptr); wglDeleteContext(tmp); tmp = c; wglMakeCurrent(hdc_, c); } }
    hrc_ = tmp; return gladLoadGLLoader((GLADloadproc)gl_proc) != 0; }
static void make_current() { wglMakeCurrent(hdc_, hrc_); }
// m126 fix (Addendum 137): the caller (the compositor's moderngl context) must keep its own context: save it, use ours, restore it
struct CtxGuard { HGLRC prc; HDC pdc; CtxGuard() { prc = wglGetCurrentContext(); pdc = wglGetCurrentDC(); if (prc != hrc_) wglMakeCurrent(hdc_, hrc_); }
    ~CtxGuard() { if (prc != hrc_) wglMakeCurrent(prc ? pdc : nullptr, prc); } };
#else
static EGLDisplay dpy_ = EGL_NO_DISPLAY; static EGLContext ctx_ = EGL_NO_CONTEXT;
static bool make_context() {
    if (!gladLoadEGL()) { gErr = "libEGL not found"; return false; }
    typedef EGLDisplay (*PFNGPD)(EGLenum, void*, const EGLint*); PFNGPD gpd = (PFNGPD)eglGetProcAddress("eglGetPlatformDisplayEXT");
    if (gpd) dpy_ = gpd(0x31DD /* EGL_PLATFORM_SURFACELESS_MESA */, EGL_DEFAULT_DISPLAY, nullptr);
    if (gShare && gWinDpy && getenv("N3D_WINDPY")) dpy_ = (EGLDisplay)gWinDpy;   // m232 test aid (Linux): share with the window through its own display
    if (dpy_ == EGL_NO_DISPLAY) dpy_ = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLint mj, mn; if (!eglInitialize(dpy_, &mj, &mn)) { gErr = "eglInitialize"; return false; }
    gladLoadEGL();   // again, now with the display's extensions
    eglBindAPI(EGL_OPENGL_API);
    EGLint ca[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_NONE}; EGLConfig cfg = nullptr; EGLint n = 0;
    eglChooseConfig(dpy_, ca, &cfg, 1, &n);
    EGLint xa[] = {0x3098 /* MAJOR */, 3, 0x30FB /* MINOR */, 3, 0x30FD /* PROFILE_MASK */, 1, EGL_NONE};
    // N3D_NOSHARE (test aid): behave as if the driver refused to share
    ctx_ = (gShare && !getenv("N3D_NOSHARE")) ? eglCreateContext(dpy_, n ? cfg : nullptr, (EGLContext)gShare, xa) : EGL_NO_CONTEXT;
    gShared = ctx_ != EGL_NO_CONTEXT;
    if (ctx_ == EGL_NO_CONTEXT) ctx_ = eglCreateContext(dpy_, n ? cfg : nullptr, EGL_NO_CONTEXT, xa);
    if (ctx_ == EGL_NO_CONTEXT) { gErr = "eglCreateContext"; return false; }
    if (!eglMakeCurrent(dpy_, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx_)) { gErr = "eglMakeCurrent"; return false; }
    return gladLoadGLLoader((GLADloadproc)eglGetProcAddress) != 0; }
static void make_current() { eglMakeCurrent(dpy_, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx_); }
struct CtxGuard { EGLDisplay pd; EGLContext pc; EGLSurface pdr, prd;   // m126 fix (Addendum 137): restore the caller's context afterwards
    CtxGuard() { pd = eglGetCurrentDisplay(); pc = eglGetCurrentContext(); pdr = eglGetCurrentSurface(EGL_DRAW); prd = eglGetCurrentSurface(EGL_READ); if (pc != ctx_) make_current(); }
    ~CtxGuard() { if (pc == ctx_) return; if (pc != EGL_NO_CONTEXT) eglMakeCurrent(pd, pdr, prd, pc); else eglMakeCurrent(dpy_, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT); } };
static void* gl_proc(const char* n) { return (void*)eglGetProcAddress(n); }
#endif

// ---------------------------------------------------------------- shaders
static const char* VS_POLY = R"(#version 330 core
layout(location=0) in vec4 aPos;      // DS clip space (worker shift included)
layout(location=1) in vec3 aCol;      // vertex colour 0..31
layout(location=2) in vec2 aTex;      // texcoord, 1/16 texel
layout(location=3) in uvec4 aPoly;    // attr, texparam, texpal, flags
layout(location=4) in vec4 aVP;       // viewport x0, y0 (top), width, height
uniform vec2 uView;                   // view size in 1x px
uniform vec2 uOrg;                    // view position of the DS screen's (0,0): ox, band row
uniform float uXk; uniform float uX0;  // m292: art geometry (Colors): X * xk - x0 (1, 0 = the DS-shaped view)
out vec3 vCol; out vec2 vTex; out float vW; out float vZ; flat out uvec4 fPoly;
void main() {
    float w = aPos.w;
    // DS viewport: X = vp0 + (x/w + 1) * vpw/2, Y = vp1 + (1 - y/w) * vph/2 (screen px, top-left origin); then the 16:9 view
    float X = ((uOrg.x + aVP.x) * w + (aPos.x + w) * aVP.z * 0.5) * uXk - uX0 * w;
    float Y = (uOrg.y + aVP.y) * w + (w - aPos.y) * aVP.w * 0.5;
    gl_Position = vec4(X * 2.0 / uView.x - w, w - Y * 2.0 / uView.y, aPos.z, w);
    vCol = vec3(aCol.r > 0.0 ? aCol.r * 16.0 + 15.0 : 0.0, aCol.g > 0.0 ? aCol.g * 16.0 + 15.0 : 0.0, aCol.b > 0.0 ? aCol.b * 16.0 + 15.0 : 0.0);
    vTex = aTex; vW = w; vZ = aPos.z; fPoly = aPoly;
})";

static const char* FS_POLY = R"(#version 330 core
in vec3 vCol; in vec2 vTex; in float vW; in float vZ; flat in uvec4 fPoly;
uniform usampler2D uVram;     // 1024 x 640 bytes: texture VRAM (rows 0-511), palette VRAM (rows 512-639)
uniform usampler2D uColIn;    // previous colour (r6 g6 b6 a5), translucent pass only
uniform usampler2D uAttrIn;   // previous attr: x opaque id, y translucent id + 1 (0 none), z fog, w stencil
uniform sampler2D uDepIn;     // previous depth (DS 24-bit units)
uniform uint uDispCnt; uniform uint uAlphaRef; uniform uint uToon[32]; uniform uint uWBuf; uniform int uPass;  // 0 bulk opaque, 1 ordered
uniform uint uSupLo; uniform uint uSupHi; uniform sampler2D uLutP;   // m159: polygons with these IDs take the recolour lookup (player model)
layout(location=0) out uvec4 oCol; layout(location=1) out uvec4 oAttr; layout(location=2) out vec4 oDep;
uint rd8(uint a) { a &= 0x7FFFFu; return texelFetch(uVram, ivec2(int(a & 1023u), int(a >> 10)), 0).r; }
uint rd16(uint a) { return rd8(a) | (rd8(a + 1u) << 8); }
uint pal16(uint a) { a &= 0x1FFFFu; a += 0x80000u; return texelFetch(uVram, ivec2(int(a & 1023u), int(a >> 10)), 0).r | (texelFetch(uVram, ivec2(int((a + 1u) & 1023u), int((a + 1u) >> 10)), 0).r << 8); }
uint mix555(uint c0, uint c1, uint k0, uint k1, uint sh) {
    uint r = (((c0 & 31u) * k0 + (c1 & 31u) * k1) >> sh) & 31u, g = ((((c0 >> 5) & 31u) * k0 + ((c1 >> 5) & 31u) * k1) >> sh) & 31u, b = ((((c0 >> 10) & 31u) * k0 + ((c1 >> 10) & 31u) * k1) >> sh) & 31u;
    return r | (g << 5) | (b << 10); }
void texlookup(uint tp, uint pal, int s, int t, out uint color, out uint alpha) {
    uint addr = (tp & 0xFFFFu) << 3; int width = 8 << int((tp >> 20) & 7u), height = 8 << int((tp >> 23) & 7u);
    s >>= 4; t >>= 4;
    if ((tp & (1u << 16)) != 0u) { if ((tp & (1u << 18)) != 0u) s = ((s & width) != 0) ? (width - 1) - (s & (width - 1)) : (s & (width - 1)); else s &= width - 1; } else s = clamp(s, 0, width - 1);
    if ((tp & (1u << 17)) != 0u) { if ((tp & (1u << 19)) != 0u) t = ((t & height) != 0) ? (height - 1) - (t & (height - 1)) : (t & (height - 1)); else t &= height - 1; } else t = clamp(t, 0, height - 1);
    uint us = uint(s), ut = uint(t), uw = uint(width);
    uint alpha0 = ((tp & (1u << 29)) != 0u) ? 0u : 31u; uint fmt = (tp >> 26) & 7u;
    if (fmt == 1u) { uint px = rd8(addr + ut * uw + us); color = pal16((pal << 4) + ((px & 31u) << 1)); alpha = ((px >> 3) & 0x1Cu) + (px >> 6); }
    else if (fmt == 2u) { uint px = (rd8(addr + ((ut * uw + us) >> 2)) >> ((us & 3u) << 1)) & 3u; color = pal16((pal << 3) + (px << 1)); alpha = px == 0u ? alpha0 : 31u; }
    else if (fmt == 3u) { uint px = rd8(addr + ((ut * uw + us) >> 1)); px = (us & 1u) != 0u ? px >> 4 : px & 15u; color = pal16((pal << 4) + (px << 1)); alpha = px == 0u ? alpha0 : 31u; }
    else if (fmt == 4u) { uint px = rd8(addr + ut * uw + us); color = pal16((pal << 4) + (px << 1)); alpha = px == 0u ? alpha0 : 31u; }
    else if (fmt == 5u) {
        uint va = addr + ((ut & 0x3FCu) * (uw >> 2)) + (us & 0x3FCu) + (ut & 3u); va &= 0x7FFFFu;
        uint s1 = 0x20000u + ((va & 0x1FFFCu) >> 1); if (va >= 0x40000u) s1 += 0x10000u;
        uint val = (va >= 0x20000u && va < 0x40000u) ? 0u : (rd8(va) >> (2u * (us & 3u)));
        uint pi = rd16(s1); uint po = (pi & 0x3FFFu) << 2; uint pb = (pal << 4) + po; uint mode = pi >> 14; val &= 3u; alpha = 31u;
        if (val == 0u) color = pal16(pb);
        else if (val == 1u) color = pal16(pb + 2u);
        else if (val == 2u) { if (mode == 1u) color = mix555(pal16(pb), pal16(pb + 2u), 1u, 1u, 1u); else if (mode == 3u) color = mix555(pal16(pb), pal16(pb + 2u), 5u, 3u, 3u); else color = pal16(pb + 4u); }
        else { if (mode == 2u) color = pal16(pb + 6u); else if (mode == 3u) color = mix555(pal16(pb), pal16(pb + 2u), 3u, 5u, 3u); else { color = 0u; alpha = 0u; } }
    }
    else if (fmt == 6u) { uint px = rd8(addr + ut * uw + us); color = pal16((pal << 4) + ((px & 7u) << 1)); alpha = px >> 3; }
    else { uint px = rd16(addr + ((ut * uw + us) << 1)); color = px; alpha = (px & 0x8000u) != 0u ? 31u : 0u; }
}
uvec3 x6(uint c) { uint r = (c << 1) & 0x3Eu, g = (c >> 4) & 0x3Eu, b = (c >> 9) & 0x3Eu; if (r != 0u) r++; if (g != 0u) g++; if (b != 0u) b++; return uvec3(r, g, b); }
void main() {
    uint attr = fPoly.x, tp = fPoly.y, tpal = fPoly.z, pflags = fPoly.w;
    uvec3 v = uvec3(floor(vCol / 8.0)); v = min(v, uvec3(63u));
    uint mode = (attr >> 4) & 3u, pa = (attr >> 16) & 31u; bool wire = pa == 0u;
    if (mode == 2u) { if ((uDispCnt & 2u) != 0u) { v.g = v.r; v.b = v.r; } else v = x6(uToon[v.r >> 1]); }
    uvec3 c; uint a;
    uint fmt = (tp >> 26) & 7u;
    if ((uDispCnt & 1u) != 0u && fmt != 0u) {
        uint tc, ta; texlookup(tp, tpal, int(floor(vTex.x)), int(floor(vTex.y)), tc, ta); uvec3 t = x6(tc);
        if ((mode & 1u) != 0u) { if (ta == 0u) c = v; else if (ta == 31u) c = t; else c = (t * ta + v * (31u - ta)) >> 5; a = pa; }
        else { c = ((t + 1u) * (v + 1u) - 1u) >> 6; a = ((ta + 1u) * (pa + 1u) - 1u) >> 5; }
    } else { c = v; a = pa; }
    if (mode == 2u && (uDispCnt & 2u) != 0u) c = min(c + x6(uToon[v.r >> 1]), uvec3(63u));
    if (wire) a = 31u;
    { uint pid_ = (attr >> 24) & 63u; bool sm_ = pid_ < 32u ? ((uSupLo >> pid_) & 1u) != 0u : ((uSupHi >> (pid_ - 32u)) & 1u) != 0u;
      if (sm_) { uint ix_ = min(c.r, 63u) | (min(c.g, 63u) << 6) | (min(c.b, 63u) << 12); vec4 l_ = texelFetch(uLutP, ivec2(int(ix_ & 511u), int(ix_ >> 9)), 0); c = uvec3(l_.rgb * 255.0 + 0.5) >> 2; } }
    if (a <= uAlphaRef) discard;
    // depth in DS 24-bit units: z-buffer (z/w) or w-buffer
    float dz = uWBuf != 0u ? clamp(vW, 0.0, 16777215.0) : clamp(floor((vZ / vW) * 16384.0 + 16383.0) * 512.0, 0.0, 16777215.0);
    uint pid = (attr >> 24) & 63u; uint fog = (attr >> 15) & 1u;
    if (uPass == 0) { gl_FragDepth = dz / 16777216.0; oCol = uvec4(c, a); oAttr = uvec4(pid, 0u, fog, 0u); oDep = vec4(dz); return; }
    ivec2 P = ivec2(gl_FragCoord.xy); uvec4 dc = texelFetch(uColIn, P, 0); uvec4 da = texelFetch(uAttrIn, P, 0); float dd = texelFetch(uDepIn, P, 0).r;
    bool eq = (attr & (1u << 14)) != 0u; bool pass_ = eq ? (uWBuf != 0u ? abs(dd - dz) <= 255.0 : abs(dd - dz) <= 512.0) : (dz < dd);
    bool smask = (pflags & 16u) != 0u, shadow = (pflags & 32u) != 0u;
    if (smask) { if (pass_) discard; oCol = dc; oAttr = uvec4(da.xyz, 1u); oDep = vec4(dd); return; }   // shadow mask: stencil where the depth test fails
    if (!pass_) discard;
    if (shadow) { if (da.w == 0u) discard; if (da.y != 0u ? (da.y == pid + 1u) : (da.x == pid)) discard; }
    if (a == 31u) { oCol = uvec4(c, a); oAttr = uvec4(pid, 0u, fog, shadow ? 0u : da.w); oDep = vec4(dz); return; }
    if (!shadow && da.y == pid + 1u) discard;
    uint fo = fog & da.z; uvec3 rc = c; uint ra = a;
    if (dc.a != 0u) {
        if ((uDispCnt & 8u) != 0u) rc = (c * (a + 1u) + dc.rgb * (31u - a)) >> 5;
        ra = max(a, dc.a);
    }
    oCol = uvec4(rc, ra); oAttr = uvec4(da.x, pid + 1u, fo, shadow ? 0u : da.w); oDep = vec4(((attr & (1u << 11)) != 0u) ? dz : dd);
})";

static const char* VS_FULL = R"(#version 330 core
out vec2 uv; void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); uv = p; gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); })";
static const char* FS_CLEAR = R"(#version 330 core
uniform uvec4 uClr; uniform uint uClrId; uniform uint uClrFog; uniform float uClrZ;
layout(location=0) out uvec4 oCol; layout(location=1) out uvec4 oAttr; layout(location=2) out vec4 oDep;
void main() { oCol = uClr; oAttr = uvec4(uClrId, 0u, uClrFog, 0u); oDep = vec4(uClrZ); gl_FragDepth = uClrZ / 16777216.0; })";
static const char* FS_FINAL = R"(#version 330 core
uniform usampler2D uCol; uniform usampler2D uAttr; uniform sampler2D uDep;
uniform uint uDispCnt; uniform uint uEdge[8]; uniform uint uFogColor; uniform uint uFogOffset; uniform uint uFogDen[34]; uniform int uEW; uniform uint uClrId; uniform float uClrZ;
uniform ivec2 uSize; uniform int uSeam;   // uSeam: 1 = no edge marking against the rows outside the DS band (SeamNoEdge)
uniform uint uSupLoF; uniform uint uSupHiF; uniform sampler2D uLutF;   // m166: the outline of the recoloured (Super) polygons takes the lookup too
out vec4 o;
uvec3 x6(uint c) { uint r = (c << 1) & 0x3Eu, g = (c >> 4) & 0x3Eu, b = (c >> 9) & 0x3Eu; if (r != 0u) r++; if (g != 0u) g++; if (b != 0u) b++; return uvec3(r, g, b); }
uint idAt(ivec2 p) { return (p.x < 0 || p.y < 0 || p.x >= uSize.x || p.y >= uSize.y) ? uClrId : texelFetch(uAttr, p, 0).x; }
float dAt(ivec2 p) { return (p.x < 0 || p.y < 0 || p.x >= uSize.x || p.y >= uSize.y) ? uClrZ : texelFetch(uDep, p, 0).r; }
uint x8(uint v) { return (v << 2) | (v >> 4); }
void main() {
    ivec2 P = ivec2(gl_FragCoord.xy); uvec4 c = texelFetch(uCol, P, 0); uvec4 at = texelFetch(uAttr, P, 0); float z = texelFetch(uDep, P, 0).r;
    if ((uDispCnt & (1u << 5)) != 0u && c.a != 0u) {
        uint id = at.x; bool e = false;
        ivec2 n[4] = ivec2[4](ivec2(-uEW, 0), ivec2(uEW, 0), ivec2(0, -uEW), ivec2(0, uEW));
        for (int k = 0; k < 4; k++) { ivec2 q = P + n[k]; if (idAt(q) != id && z < dAt(q)) e = true; }
        if (e) { c.rgb = x6(uEdge[id >> 3]);
            bool sm_ = id < 32u ? ((uSupLoF >> id) & 1u) != 0u : ((uSupHiF >> (id - 32u)) & 1u) != 0u;
            if (sm_) { uint ix_ = min(c.r, 63u) | (min(c.g, 63u) << 6) | (min(c.b, 63u) << 12); vec4 l_ = texelFetch(uLutF, ivec2(int(ix_ & 511u), int(ix_ >> 9)), 0); c.rgb = uvec3(l_.rgb * 255.0 + 0.5) >> 2; } }
    }
    if ((uDispCnt & (1u << 7)) != 0u && at.z != 0u) {
        uint zi = uint(z); uint did = 0u, dfr = 0u;
        if (zi >= uFogOffset) { uint zz = ((zi - uFogOffset) >> 2) << ((uDispCnt >> 8) & 15u); did = zz >> 17; if (did >= 32u) { did = 32u; dfr = 0u; } else dfr = zz & 0x1FFFFu; }
        uint den = (uFogDen[did] * (0x20000u - dfr) + uFogDen[did + 1u] * dfr) >> 17; if (den >= 127u) den = 128u;
        uvec3 fc = x6(uFogColor); uint fa = (uFogColor >> 16) & 31u;
        if ((uDispCnt & (1u << 6)) == 0u) c.rgb = (fc * den + c.rgb * (128u - den)) >> 7;
        c.a = (fa * den + c.a * (128u - den)) >> 7;
    }
    if (c.a == 0u) { o = vec4(0.0); return; }
    o = vec4(float(x8(c.r)), float(x8(c.g)), float(x8(c.b)), float(c.a)) / 255.0;
})";

static const char* FS_DOWN = R"(#version 330 core
uniform sampler2D uSrc; uniform int uS; out vec4 o;
void main() { ivec2 P = ivec2(gl_FragCoord.xy); o = texelFetch(uSrc, P * uS + ivec2(uS / 2), 0); })";
// hi-res frame: 2D from the 1x picture (whole-step upscale), native 3D where it can show (mask bit 0), Super lookup (bit 1), translucent drop (bit 2)
static const char* FS_HI = R"(#version 330 core
uniform sampler2D uFin; uniform sampler2D uUnd; uniform usampler2D uMask; uniform sampler2D u3D; uniform sampler2D uLut; uniform int uS; uniform ivec2 uShift; uniform int uHasLut; uniform ivec2 uHi;
uniform sampler2D uArt; uniform int uArtOn; uniform int uArtXk;   // m250: mask bit 3 = terrain art on top: sampled at its own resolution (art column = output column * xk / (256 * S))
out vec4 o;
void main() {
    ivec2 P = ivec2(gl_FragCoord.xy);   // Addendum 139: GL row r holds image row r, so the readback is top-down with no flip
    ivec2 Q = P / uS; ivec2 Qf = Q;   /* 1x inputs uploaded top-down: texture row 0 = top */
    uint m = texelFetch(uMask, Qf, 0).r; vec3 c = texelFetch(uFin, Qf, 0).rgb;
    bool art = false; vec3 av = vec3(0.0);
    if (uArtOn != 0 && (m & 8u) != 0u) { ivec2 ap = ivec2((P.x * uArtXk) / (256 * uS), Q.y); if (ap.x < textureSize(uArt, 0).x) { vec4 t = texelFetch(uArt, ap, 0); if (t.a > 0.5) { art = true; av = t.rgb; c = av; } } }
    if ((m & 1u) != 0u) {
        vec3 u = art ? av : texelFetch(uUnd, Qf, 0).rgb;
        ivec2 S3 = P - uShift * uS; vec4 d = vec4(0.0);
        if (S3.x >= 0 && S3.y >= 0 && S3.x < uHi.x && S3.y < uHi.y) d = texelFetch(u3D, ivec2(S3.x, uHi.y - 1 - S3.y), 0);
        float a = floor(d.a * 255.0 + 0.5);
        if ((m & 4u) != 0u && a < 31.0) a = 0.0;
        vec3 rgb = d.rgb;
        if ((m & 2u) != 0u && uHasLut != 0 && a > 0.0) { ivec3 k = ivec3(floor(rgb * 255.0 + 0.5)) >> 2; int idx = k.r | (k.g << 6) | (k.b << 12); rgb = texelFetch(uLut, ivec2(idx & 511, idx >> 9), 0).rgb; }
        c = a > 0.0 ? floor((a * rgb * 255.0 + (31.0 - a) * u * 255.0) / 31.0) / 255.0 : u;
    }
    o = vec4(c, 1.0);
})";

static const char* VS_PRESENT = R"(#version 330 core
out vec2 uv; void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); uv = vec2(p.x, 1.0 - p.y); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); })";
static const char* FS_PRESENT = R"(#version 330 core
uniform sampler2D t; uniform vec4 src;   // source rectangle in texture coordinates (x, y, w, h), row 0 = top of the picture
in vec2 uv; out vec4 o; void main() { o = texture(t, src.xy + uv * src.zw); })";

static GLuint compile(GLenum t, const char* src) {
    GLuint s = glCreateShader(t); glShaderSource(s, 1, &src, nullptr); glCompileShader(s); GLint ok = 0; glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) { char log[4096]; glGetShaderInfoLog(s, 4096, nullptr, log); gErr += std::string("shader: ") + log; fprintf(stderr, "native3d shader error: %s\n", log); }
    return s; }
static GLuint link(const char* vs, const char* fs) {
    GLuint p = glCreateProgram(); GLuint a = compile(GL_VERTEX_SHADER, vs), b = compile(GL_FRAGMENT_SHADER, fs); glAttachShader(p, a); glAttachShader(p, b); glLinkProgram(p);
    GLint ok = 0; glGetProgramiv(p, GL_LINK_STATUS, &ok); if (!ok) { char log[4096]; glGetProgramInfoLog(p, 4096, nullptr, log); gErr += std::string("link: ") + log; fprintf(stderr, "native3d link error: %s\n", log); }
    return p; }
static GLuint mktex(GLenum ifmt, GLenum fmt, GLenum type, int w, int h) {
    GLuint t; glGenTextures(1, &t); glBindTexture(GL_TEXTURE_2D, t); glTexImage2D(GL_TEXTURE_2D, 0, ifmt, w, h, 0, fmt, type, nullptr);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE); return t; }

// m133: asynchronous readback of the full-resolution frame (compatible SDL display path): pixel-pack buffers, read one frame later
static GLuint pboN[3] = {0, 0, 0}; static GLsync pboFence[3] = {0, 0, 0}; static int pboSerial[3] = {0, 0, 0}, pboNext = 0, pboPend = -1, pboMapped = -1; static size_t pboSize = 0;
static void free_pbos() {
    if (pboMapped >= 0 && pboN[pboMapped]) { glBindBuffer(GL_PIXEL_PACK_BUFFER, pboN[pboMapped]); glUnmapBuffer(GL_PIXEL_PACK_BUFFER); glBindBuffer(GL_PIXEL_PACK_BUFFER, 0); }
    for (int k = 0; k < 3; k++) { if (pboFence[k]) glDeleteSync(pboFence[k]); pboFence[k] = 0; }
    if (pboN[0]) glDeleteBuffers(3, pboN); for (int k = 0; k < 3; k++) pboN[k] = 0; pboPend = pboMapped = -1; pboNext = 0; pboSize = 0; }
static void free_targets() {
    GLuint ts[] = {texCol, texAttr, texDep, texOut, texSmall, texFin, texUnd, texMask}; glDeleteTextures(8, ts); glDeleteRenderbuffers(1, &rbDepth);
    GLuint fs[] = {fbo, fboOut, fboSmall}; glDeleteFramebuffers(3, fs);
    for (int k = 0; k < NHI; k++) { if (fenceProd[k]) glDeleteSync(fenceProd[k]); if (fenceCons[k]) glDeleteSync(fenceCons[k]); fenceProd[k] = fenceCons[k] = 0; }
    glDeleteTextures(NHI, texHiN); glDeleteFramebuffers(NHI, fboHiN); for (int k = 0; k < NHI; k++) texHiN[k] = fboHiN[k] = 0; hiLatest = -1;
    free_pbos();
    texCol = texAttr = texDep = texOut = rbDepth = fbo = fboOut = texSmall = texHi = texFin = texUnd = texMask = fboSmall = fboHi = 0; if (texArt) glDeleteTextures(1, &texArt); texArt = 0; gArtW = gArtH = 0; gArtOn = false; }
static bool make_targets() {
    gFW = gW * gS; gFH = gH * gS;
    texCol = mktex(GL_RGBA8UI, GL_RGBA_INTEGER, GL_UNSIGNED_BYTE, gFW, gFH); texAttr = mktex(GL_RGBA8UI, GL_RGBA_INTEGER, GL_UNSIGNED_BYTE, gFW, gFH);
    texDep = mktex(GL_R32F, GL_RED, GL_FLOAT, gFW, gFH); texOut = mktex(GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, gFW, gFH);
    glGenRenderbuffers(1, &rbDepth); glBindRenderbuffer(GL_RENDERBUFFER, rbDepth); glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT32F, gFW, gFH);
    glGenFramebuffers(1, &fbo); glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texCol, 0); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1, GL_TEXTURE_2D, texAttr, 0);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2, GL_TEXTURE_2D, texDep, 0); glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, rbDepth);
    GLenum db[3] = {GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1, GL_COLOR_ATTACHMENT2}; glDrawBuffers(3, db);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) { gErr = "fbo incomplete"; return false; }
    glGenFramebuffers(1, &fboOut); glBindFramebuffer(GL_FRAMEBUFFER, fboOut); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texOut, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return false;
    texSmall = mktex(GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, gW, gH); glGenFramebuffers(1, &fboSmall); glBindFramebuffer(GL_FRAMEBUFFER, fboSmall); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texSmall, 0);
    for (int k = 0; k < NHI; k++) { texHiN[k] = mktex(GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, gFW, gFH); glGenFramebuffers(1, &fboHiN[k]); glBindFramebuffer(GL_FRAMEBUFFER, fboHiN[k]); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texHiN[k], 0); }
    texHi = texHiN[0]; fboHi = fboHiN[0]; hiNext = 0; hiLatest = -1;
    texFin = mktex(GL_RGB8, GL_RGB, GL_UNSIGNED_BYTE, gW, gH); texUnd = mktex(GL_RGB8, GL_RGB, GL_UNSIGNED_BYTE, gW, gH); texMask = mktex(GL_R8UI, GL_RED_INTEGER, GL_UNSIGNED_BYTE, gW, gH);
    return glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE; }

N3D_API const char* n3d_info() { return gOK ? gInfo.c_str() : gErr.c_str(); }

static int n3d_init_(int W, int H, int scale);
static void destroy_all() {   std::lock_guard<std::recursive_mutex> lk_(gMx);   // Addendum 140: the window's context changed: rebuild the renderer's context sharing with the new one
    if (!gOK) return; { CtxGuard g_; free_targets(); GLuint tv[] = {texVram, texLut}; glDeleteTextures(2, tv); glDeleteProgram(progPoly); glDeleteProgram(progFinal); glDeleteProgram(progClear);
        glDeleteProgram(progDown); glDeleteProgram(progHi); glDeleteProgram(progPresent); glDeleteVertexArrays(1, &vao); glDeleteVertexArrays(1, &vaoFull); glDeleteBuffers(1, &vbo); }
#ifdef _WIN32
    if (wglGetCurrentContext() == hrc_) wglMakeCurrent(nullptr, nullptr); wglDeleteContext(hrc_); ReleaseDC(hwnd_, hdc_); DestroyWindow(hwnd_); hrc_ = nullptr;
#else
    if (eglGetCurrentContext() == ctx_) eglMakeCurrent(dpy_, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT); eglDestroyContext(dpy_, ctx_); ctx_ = EGL_NO_CONTEXT;
#endif
    gOK = false; gErr.clear(); }
static int ensure_ctx() { if (gOK && gCtxGen != gShareGen) { int W = gW, H = gH, S = gS; destroy_all(); return n3d_init_(W, H, S); } return 0; }
static int n3d_init_(int W, int H, int scale) {
    if (gOK) { CtxGuard g_; if (W == gW && H == gH && scale == gS) return 0; free_targets(); gW = W; gH = H; gS = scale; return make_targets() ? 0 : -3; }
    gW = W; gH = H; gS = std::max(1, scale);
#ifdef _WIN32
    struct Restore { HGLRC c; HDC d; ~Restore() { wglMakeCurrent(c ? d : nullptr, c); } } restore_{wglGetCurrentContext(), wglGetCurrentDC()};   // Addendum 137
#else
    struct Restore { EGLDisplay d; EGLContext c; EGLSurface a, b; ~Restore() { if (c != EGL_NO_CONTEXT) eglMakeCurrent(d, a, b, c); else if (dpy_ != EGL_NO_DISPLAY) eglMakeCurrent(dpy_, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT); } }
        restore_{eglGetCurrentDisplay(), eglGetCurrentContext(), eglGetCurrentSurface(EGL_DRAW), eglGetCurrentSurface(EGL_READ)};
#endif
    if (!make_context()) { if (gErr.empty()) gErr = "no OpenGL 3.3 context"; return -1; }
    gInfo = std::string((const char*)glGetString(GL_RENDERER)) + " / " + (const char*)glGetString(GL_VERSION);
    pTextureBarrier = (PFN_TB)gl_proc("glTextureBarrier"); if (!pTextureBarrier) pTextureBarrier = (PFN_TB)gl_proc("glTextureBarrierNV");
    if (!pTextureBarrier) gInfo += " (no texture barrier: translucent overlaps approximate)";
    progPoly = link(VS_POLY, FS_POLY); progFinal = link(VS_FULL, FS_FINAL); progClear = link(VS_FULL, FS_CLEAR); progDown = link(VS_FULL, FS_DOWN); progHi = link(VS_FULL, FS_HI); progPresent = link(VS_PRESENT, FS_PRESENT);
    texLut = mktex(GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, 512, 512);
    if (!gErr.empty()) return -2;
    texVram = mktex(GL_R8UI, GL_RED_INTEGER, GL_UNSIGNED_BYTE, 1024, 640);
    glGenVertexArrays(1, &vao); glGenVertexArrays(1, &vaoFull); glGenBuffers(1, &vbo);
    if (!make_targets()) return -3;
    gOK = true; gCtxGen = gShareGen; return 0; }
N3D_API int n3d_init(int W, int H, int scale) { std::lock_guard<std::recursive_mutex> lk_(gMx); if (gOK && gCtxGen != gShareGen) { destroy_all(); } return n3d_init_(W, H, scale); }

struct GV { float p[4]; float c[3]; float t[2]; u32 poly[4]; float vp[4]; };   // 80 bytes per GL vertex

#include <chrono>
static double gTm[6] = {0, 0, 0, 0, 0, 0};   // m150: ms per phase of the last n3d_render: context, upload, vertices, draws, final, readback
static double nowMs() { return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
N3D_API void n3d_times(double* o) { for (int i = 0; i < 6; i++) o[i] = gTm[i]; }
static GLsync gFetchFence = 0; static GLuint gFetchPbo = 0; static int gFetchW = 0, gFetchH = 0;   // m164: pending asynchronous 1x readback
N3D_API int n3d_render_fetch(u8* out) {   // m164: wait for the readback started by n3d_render(flags 64) and copy it (flipped to top-down rows)
    if (!gFetchPbo || !gFetchFence) return -1; CtxGuard g_; double t0 = nowMs();
    glClientWaitSync(gFetchFence, GL_SYNC_FLUSH_COMMANDS_BIT, 1000000000ull); glDeleteSync(gFetchFence); gFetchFence = 0;
    glBindBuffer(GL_PIXEL_PACK_BUFFER, gFetchPbo); const u8* src = (const u8*)glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, (GLsizeiptr)gFetchW * gFetchH * 4, GL_MAP_READ_BIT);
    if (src) { const size_t rb = (size_t)gFetchW * 4; for (int y = 0; y < gFetchH; y++) memcpy(out + (size_t)y * rb, src + (size_t)(gFetchH - 1 - y) * rb, rb); glUnmapBuffer(GL_PIXEL_PACK_BUFFER); }
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0); gTm[5] += nowMs() - t0; return src ? 0 : -2; }
static u32 gSupLo = 0, gSupHi = 0;   // m159: polygon IDs recoloured with the lookup when n3d_render flags bit 5 is set
N3D_API void n3d_set_super_ids(u32 lo, u32 hi) { gSupLo = lo; gSupHi = hi; }
N3D_API int n3d_render(const void* st_, const u8* vram, const void* polys_, int npolys, float ox, float r0, int flags, u8* out) {
    // flags: bit0 = upload VRAM (texture + palette, 640 KB), bit1 = skip readback, bit2 = no edge marking, bit3 = no fog
    double t0 = nowMs(); if (ensure_ctx() != 0 || !gOK) return -1; CtxGuard g_; double t1 = nowMs(); gTm[0] = t1 - t0;
    const Exp3DState& st = *(const Exp3DState*)st_; const Exp3DPoly* polys = (const Exp3DPoly*)polys_;
    if (flags & 1) { glBindTexture(GL_TEXTURE_2D, texVram); glPixelStorei(GL_UNPACK_ALIGNMENT, 1); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1024, 640, GL_RED_INTEGER, GL_UNSIGNED_BYTE, vram); }
    double t2 = nowMs(); gTm[1] = t2 - t1;
    bool wbuf = (st.flush & 2) != 0, manual = (st.flush & 1) != 0;
    // build the GL vertex list: opaque polygons first (one draw), then the ordered rest (translucent, depth-equal, shadow), DS order
    struct PI { int idx; float key; bool ord; };
    std::vector<PI> op, ord; op.reserve(npolys); ord.reserve(256);
    for (int i = 0; i < npolys; i++) {
        const Exp3DPoly& p = polys[i]; if (p.nv < 3 || (p.flags & 2)) continue;   // degenerate / hidden (HideTranslucent3D)
        bool trans = p.flags & 1; bool eq = (p.attr & (1u << 14)) != 0; bool shadowish = ((p.attr >> 4) & 3) == 3;
        float ytop = 1e9f, ybot = -1e9f; for (int k = 0; k < p.nv; k++) { const Exp3DVert& v = p.v[k]; float w = (float)v.p[3]; if (w <= 0) { ytop = -1e9f; ybot = 1e9f; break; }
            float Y = p.vp[1] + (1.f - v.p[1] / w) * p.vp[3] * 0.5f; ytop = std::min(ytop, Y); ybot = std::max(ybot, Y); }
        ytop = std::max(ytop + r0, -1.f); ybot = std::min(ybot + r0, (float)gH + 1.f);
        PI e{i, std::floor(ybot) * 1024.f + std::floor(ytop), trans || eq || shadowish};
        (e.ord ? ord : op).push_back(e); }
    if (!manual) std::stable_sort(ord.begin(), ord.end(), [](const PI& a, const PI& b) { return a.key < b.key; });
    std::vector<GV> gv; gv.reserve((op.size() + ord.size()) * 6); std::vector<std::pair<int,int>> ordRange; ordRange.reserve(ord.size());
    int bdK = (int)std::ceil(std::max(ox, (float)gW - ox - 256.f) / 256.f);   // Colors arena backdrop quads (flag 64): repeated every 256 px across the view
    auto emit = [&](const Exp3DPoly& p) { bool smask = (p.attr & 0x3F000030u) == 0x30u, shadow = ((p.attr & 0x30u) == 0x30u) && !smask;
        u32 fl = p.flags | (smask ? 16u : 0u) | (shadow ? 32u : 0u);
        int kr = (p.flags & 64) ? bdK : 0;
        for (int rep = -kr; rep <= kr; rep++)
        for (int k = 1; k + 1 < p.nv; k++) { int id[3] = {0, k, k + 1}; for (int j : id) { const Exp3DVert& v = p.v[j]; GV g;
            for (int q = 0; q < 4; q++) g.p[q] = (float)v.p[q]; for (int q = 0; q < 3; q++) g.c[q] = (float)v.c[q]; g.t[0] = (float)v.t[0]; g.t[1] = (float)v.t[1];   /* 12.4 texel units (texlookup shifts) */
            g.poly[0] = p.attr; g.poly[1] = p.texparam; g.poly[2] = p.texpal; g.poly[3] = fl; g.vp[0] = p.vp[0] + 256.f * rep; g.vp[1] = p.vp[1]; g.vp[2] = p.vp[2]; g.vp[3] = p.vp[3]; gv.push_back(g); } } };
    for (auto& e : op) emit(polys[e.idx]); int nOp = (int)gv.size();
    // m149: ordered polygons whose screen boxes do not overlap share one draw (no texture barrier between them: each pixel is read and
    // written once, by the fragment that reads it). Coarse 8x8-px tile occupancy, conservative. One barrier per polygon was ~10 ms at 4x.
    { const int TS = 8, TW = (gW + TS - 1) / TS + 2, TH = (gH + TS - 1) / TS + 2; std::vector<u8> occ((size_t)TW * TH, 0); bool any = false; int a0 = (int)gv.size();
      static const bool noBatch = getenv("SR_N3_NOBATCH") != nullptr;
      for (auto& e : ord) { const Exp3DPoly& p = polys[e.idx];
        float x0 = 1e9f, x1 = -1e9f, y0 = 1e9f, y1 = -1e9f; bool full = (p.flags & 64) != 0 || noBatch;
        for (int k = 0; k < p.nv && !full; k++) { const Exp3DVert& v = p.v[k]; float w = (float)v.p[3]; if (w <= 0) { full = true; break; }
            float X = (ox + p.vp[0] + (v.p[0] / w + 1.f) * p.vp[2] * 0.5f) * gGeoXk - gGeoX0, Y = r0 + p.vp[1] + (1.f - v.p[1] / w) * p.vp[3] * 0.5f;
            x0 = std::min(x0, X); x1 = std::max(x1, X); y0 = std::min(y0, Y); y1 = std::max(y1, Y); }
        int tx0, tx1, ty0, ty1;
        if (full) { tx0 = 0; ty0 = 0; tx1 = TW - 1; ty1 = TH - 1; }
        else { tx0 = std::max(0, std::min(TW - 1, (int)std::floor((x0 - 2.f) / TS) + 1)); tx1 = std::max(0, std::min(TW - 1, (int)std::floor((x1 + 2.f) / TS) + 1));
               ty0 = std::max(0, std::min(TH - 1, (int)std::floor((y0 - 2.f) / TS) + 1)); ty1 = std::max(0, std::min(TH - 1, (int)std::floor((y1 + 2.f) / TS) + 1)); }
        bool hit = full && any;
        for (int ty = ty0; ty <= ty1 && !hit; ty++) for (int tx = tx0; tx <= tx1; tx++) if (occ[(size_t)ty * TW + tx]) { hit = true; break; }
        if (hit) { ordRange.push_back({a0, (int)gv.size() - a0}); a0 = (int)gv.size(); std::fill(occ.begin(), occ.end(), 0); }
        for (int ty = ty0; ty <= ty1; ty++) memset(&occ[(size_t)ty * TW + tx0], 1, tx1 - tx0 + 1);
        any = true; emit(p);
        if (full) { ordRange.push_back({a0, (int)gv.size() - a0}); a0 = (int)gv.size(); std::fill(occ.begin(), occ.end(), 0); any = false; } }
      if ((int)gv.size() > a0) ordRange.push_back({a0, (int)gv.size() - a0});
      static const bool stats = getenv("SR_N3_STATS") != nullptr; static int sc = 0;
      if (stats && (++sc % 60) == 0) { double area = 0; for (int i = 0; i < npolys; i++) { const Exp3DPoly& p = polys[i]; if (p.nv < 3 || (p.flags & 2)) continue; double a2 = 0; bool ok = true;
            float X[16], Y[16]; for (int k = 0; k < p.nv && k < 16; k++) { const Exp3DVert& v = p.v[k]; float w = (float)v.p[3]; if (w <= 0) { ok = false; break; } X[k] = p.vp[0] + (v.p[0] / w + 1.f) * p.vp[2] * 0.5f; Y[k] = p.vp[1] + (1.f - v.p[1] / w) * p.vp[3] * 0.5f; }
            if (!ok) continue; int n = std::min((int)p.nv, 16); for (int k = 0; k < n; k++) { int j = (k + 1) % n; a2 += X[k] * Y[j] - X[j] * Y[k]; } area += std::fabs(a2) * 0.5 * ((p.flags & 64) ? 2 * bdK + 1 : 1); }
        fprintf(stderr, "N3STATS polys %d opaque %d ordered %d draws %d area1x %.0f (view %d) verts %d\n", npolys, (int)op.size(), (int)ord.size(), (int)ordRange.size(), area, gW * gH, (int)gv.size()); } }
    glBindVertexArray(vao); glBindBuffer(GL_ARRAY_BUFFER, vbo); glBufferData(GL_ARRAY_BUFFER, gv.size() * sizeof(GV), gv.data(), GL_STREAM_DRAW);
    glEnableVertexAttribArray(0); glVertexAttribPointer(0, 4, GL_FLOAT, GL_FALSE, sizeof(GV), (void*)0);
    glEnableVertexAttribArray(1); glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, sizeof(GV), (void*)16);
    glEnableVertexAttribArray(2); glVertexAttribPointer(2, 2, GL_FLOAT, GL_FALSE, sizeof(GV), (void*)28);
    glEnableVertexAttribArray(3); glVertexAttribIPointer(3, 4, GL_UNSIGNED_INT, sizeof(GV), (void*)36);
    glEnableVertexAttribArray(4); glVertexAttribPointer(4, 4, GL_FLOAT, GL_FALSE, sizeof(GV), (void*)52);
    double t3 = nowMs(); gTm[2] = t3 - t2;

    glBindFramebuffer(GL_FRAMEBUFFER, fbo); glViewport(0, 0, gFW, gFH); glDisable(GL_BLEND); glDisable(GL_CULL_FACE); glDisable(GL_SCISSOR_TEST);
    // clear: colour / alpha / opaque id / fog flag / depth from the clear registers
    u32 c1 = st.clear1; u32 cr = (c1 << 1) & 0x3E, cg = (c1 >> 4) & 0x3E, cb = (c1 >> 9) & 0x3E; if (cr) cr++; if (cg) cg++; if (cb) cb++;
    float clrz = (float)(((st.clear2 & 0x7FFF) * 0x200) + 0x1FF); u32 clrid = (c1 >> 24) & 63;
    glUseProgram(progClear); glUniform4ui(glGetUniformLocation(progClear, "uClr"), cr, cg, cb, (c1 >> 16) & 31); glUniform1ui(glGetUniformLocation(progClear, "uClrId"), clrid);
    glUniform1ui(glGetUniformLocation(progClear, "uClrFog"), (c1 >> 15) & 1); glUniform1f(glGetUniformLocation(progClear, "uClrZ"), clrz);
    glBindVertexArray(vaoFull); glEnable(GL_DEPTH_TEST); glDepthFunc(GL_ALWAYS); glDepthMask(GL_TRUE); glDrawArrays(GL_TRIANGLES, 0, 3);
    glBindVertexArray(vao);

    glUseProgram(progPoly);
    glUniform2f(glGetUniformLocation(progPoly, "uView"), (float)gW, (float)gH); glUniform2f(glGetUniformLocation(progPoly, "uOrg"), ox, r0);
    glUniform1f(glGetUniformLocation(progPoly, "uXk"), gGeoXk); glUniform1f(glGetUniformLocation(progPoly, "uX0"), gGeoX0);
    glUniform1ui(glGetUniformLocation(progPoly, "uDispCnt"), st.dispcnt); glUniform1ui(glGetUniformLocation(progPoly, "uAlphaRef"), (st.dispcnt & 4) ? st.alpharef : 0);
    glUniform1ui(glGetUniformLocation(progPoly, "uWBuf"), wbuf ? 1 : 0); { u32 tt[32]; for (int i = 0; i < 32; i++) tt[i] = st.toon[i]; glUniform1uiv(glGetUniformLocation(progPoly, "uToon"), 32, tt); }
    glUniform1i(glGetUniformLocation(progPoly, "uVram"), 0); glUniform1i(glGetUniformLocation(progPoly, "uColIn"), 1); glUniform1i(glGetUniformLocation(progPoly, "uAttrIn"), 2); glUniform1i(glGetUniformLocation(progPoly, "uDepIn"), 3);
    glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, texVram);
    { const bool sup_ = (flags & 32) != 0; glUniform1ui(glGetUniformLocation(progPoly, "uSupLo"), sup_ ? gSupLo : 0u); glUniform1ui(glGetUniformLocation(progPoly, "uSupHi"), sup_ ? gSupHi : 0u);
      glActiveTexture(GL_TEXTURE4); glBindTexture(GL_TEXTURE_2D, texLut); glUniform1i(glGetUniformLocation(progPoly, "uLutP"), 4); glActiveTexture(GL_TEXTURE0); }   // m159
    GLint locPass = glGetUniformLocation(progPoly, "uPass");
    // pass 0: opaque, GL depth test (LESS on the DS depth value)
    glUniform1i(locPass, 0); glDepthFunc(GL_LESS); glDepthMask(GL_TRUE);
    if (nOp) glDrawArrays(GL_TRIANGLES, 0, nOp);
    // pass 1: ordered polygons, read-modify-write of the targets with a texture barrier between polygons
    if (!ordRange.empty()) {
        glDisable(GL_DEPTH_TEST); glDepthMask(GL_FALSE); glUniform1i(locPass, 1);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, texCol); glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, texAttr); glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, texDep);
        for (auto& r : ordRange) { if (pTextureBarrier) pTextureBarrier(); glDrawArrays(GL_TRIANGLES, r.first, r.second); }
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, 0);
    }
    double t4 = nowMs(); gTm[3] = t4 - t3;
    // final pass: edge marking, fog, pack to the capture format
    glDisable(GL_DEPTH_TEST); glBindFramebuffer(GL_FRAMEBUFFER, fboOut); glViewport(0, 0, gFW, gFH);
    glUseProgram(progFinal); glBindVertexArray(vaoFull);
    u32 dc = st.dispcnt; if (flags & 4) dc &= ~(1u << 5); if (flags & 8) dc &= ~(1u << 7);
    glUniform1ui(glGetUniformLocation(progFinal, "uDispCnt"), dc); { u32 e[8]; for (int i = 0; i < 8; i++) e[i] = st.edge[i]; glUniform1uiv(glGetUniformLocation(progFinal, "uEdge"), 8, e); }
    glUniform1ui(glGetUniformLocation(progFinal, "uFogColor"), st.fogcolor); glUniform1ui(glGetUniformLocation(progFinal, "uFogOffset"), st.fogoffset);
    { u32 f[34]; for (int i = 0; i < 34; i++) f[i] = st.fogdensity[i]; glUniform1uiv(glGetUniformLocation(progFinal, "uFogDen"), 34, f); }
    glUniform1i(glGetUniformLocation(progFinal, "uEW"), gS); glUniform1ui(glGetUniformLocation(progFinal, "uClrId"), clrid); glUniform1f(glGetUniformLocation(progFinal, "uClrZ"), clrz);
    glUniform2i(glGetUniformLocation(progFinal, "uSize"), gFW, gFH);
    glUniform1i(glGetUniformLocation(progFinal, "uCol"), 1); glUniform1i(glGetUniformLocation(progFinal, "uAttr"), 2); glUniform1i(glGetUniformLocation(progFinal, "uDep"), 3);
    { const bool sup_ = (flags & 32) != 0; glUniform1ui(glGetUniformLocation(progFinal, "uSupLoF"), sup_ ? gSupLo : 0u); glUniform1ui(glGetUniformLocation(progFinal, "uSupHiF"), sup_ ? gSupHi : 0u);
      glActiveTexture(GL_TEXTURE4); glBindTexture(GL_TEXTURE_2D, texLut); glUniform1i(glGetUniformLocation(progFinal, "uLutF"), 4); }   // m166
    glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, texCol); glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, texAttr); glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, texDep);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE0);
    double t5 = nowMs(); gTm[4] = t5 - t4; gTm[5] = 0;
    if (!(flags & 2) && (out || (flags & 64))) {   // (m293: the asynchronous readback needs no buffer)
        // flags bit 4: read the full-resolution layer; otherwise the 1x layer (centre sample of each S x S block) for the compositor
        int rw = gFW, rh = gFH;
        if (!(flags & 16)) {
            rw = gW; rh = gH; glBindFramebuffer(GL_FRAMEBUFFER, fboSmall); glViewport(0, 0, gW, gH); glUseProgram(progDown); glBindVertexArray(vaoFull);
            glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, texOut); glUniform1i(glGetUniformLocation(progDown, "uSrc"), 1); glUniform1i(glGetUniformLocation(progDown, "uS"), gS);
            glDrawArrays(GL_TRIANGLES, 0, 3); glBindTexture(GL_TEXTURE_2D, 0); glActiveTexture(GL_TEXTURE0);
        } else glBindFramebuffer(GL_FRAMEBUFFER, fboOut);
        if (flags & 64) {   // m164: asynchronous: read into a pixel-pack buffer with a fence; n3d_render_fetch() waits and copies later
            static GLuint pbo1x = 0; static size_t pbo1xSz = 0; size_t sz_ = (size_t)rw * rh * 4;
            if (!pbo1x) glGenBuffers(1, &pbo1x);
            glBindBuffer(GL_PIXEL_PACK_BUFFER, pbo1x); if (pbo1xSz != sz_) { glBufferData(GL_PIXEL_PACK_BUFFER, (GLsizeiptr)sz_, nullptr, GL_STREAM_READ); pbo1xSz = sz_; }
            glPixelStorei(GL_PACK_ALIGNMENT, 4); glReadPixels(0, 0, rw, rh, GL_RGBA, GL_UNSIGNED_BYTE, (void*)0); glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
            if (gFetchFence) glDeleteSync(gFetchFence); gFetchFence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0); glFlush();
            gFetchPbo = pbo1x; gFetchW = rw; gFetchH = rh; gTm[5] = nowMs() - t5;
            GLenum e2 = glGetError(); return e2 == GL_NO_ERROR ? (int)(gv.size() / 3) : -(int)e2; }
        glPixelStorei(GL_PACK_ALIGNMENT, 4); glReadPixels(0, 0, rw, rh, GL_RGBA, GL_UNSIGNED_BYTE, out);
        gTm[5] = nowMs() - t5;
        std::vector<u8> tmp((size_t)rw * 4); for (int y = 0; y < rh / 2; y++) { u8* a = out + (size_t)y * rw * 4; u8* b = out + (size_t)(rh - 1 - y) * rw * 4; memcpy(tmp.data(), a, rw * 4); memcpy(a, b, rw * 4); memcpy(b, tmp.data(), rw * 4); }
    }
    GLenum err = glGetError(); return err == GL_NO_ERROR ? (int)(gv.size() / 3) : -(int)err;
}

N3D_API int n3d_size(int* w, int* h) { *w = gFW; *h = gFH; return gS; }

// Super / Burning Blaze recolour lookup: 512 x 512 RGBA8, index r6 | g6 << 6 | b6 << 12 (the 3D layer's 6-bit colours)
N3D_API void n3d_set_lut(const u8* rgba) { if (!gOK) return; CtxGuard g_; glBindTexture(GL_TEXTURE_2D, texLut); glPixelStorei(GL_UNPACK_ALIGNMENT, 1); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 512, 512, GL_RGBA, GL_UNSIGNED_BYTE, rgba); }

// The full-resolution frame: fin / und = the compositor's 1x picture and the same picture painted without 3D (W x H x 3, top-down),
// mask (W x H): bit0 3D may show here (nothing in front, no overlay drawn after the layer mix), bit1 recolour, bit2 drop translucent 3D.
// dx, dy: the compositor's 3D shift (1x px). out: (W*S) x (H*S) x 3, top-down (null: leave it in the GL target).
N3D_API int n3d_hires(const u8* fin, const u8* und, const u8* mask, int dx, int dy, int useLut, u8* out) {
    if (ensure_ctx() != 0 || !gOK) return -1; CtxGuard g_;
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    // upload 1x inputs flipped to GL's bottom-up rows (row order handled in the shader: Qf)
    glBindTexture(GL_TEXTURE_2D, texFin); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, gW, gH, GL_RGB, GL_UNSIGNED_BYTE, fin);
    glBindTexture(GL_TEXTURE_2D, texUnd); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, gW, gH, (useLut & 2) ? GL_RGBA : GL_RGB, GL_UNSIGNED_BYTE, und);   // m165: useLut bit 1 = und is RGBA (the painter's readback as it is)
    glBindTexture(GL_TEXTURE_2D, texMask); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, gW, gH, GL_RED_INTEGER, GL_UNSIGNED_BYTE, mask);
    std::lock_guard<std::recursive_mutex> lk_(gMx);
    int k_ = hiNext; hiNext = (hiNext + 1) % NHI;   // Addendum 140: next of the frame textures (m157: 6); wait until the window has finished showing it
    if (fenceCons[k_]) { glWaitSync(fenceCons[k_], 0, GL_TIMEOUT_IGNORED); glDeleteSync(fenceCons[k_]); fenceCons[k_] = 0; }
    fboHi = fboHiN[k_]; texHi = texHiN[k_];
    glBindFramebuffer(GL_FRAMEBUFFER, fboHi); glViewport(0, 0, gFW, gFH); glDisable(GL_DEPTH_TEST); glUseProgram(progHi); glBindVertexArray(vaoFull);
    glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, texFin); glActiveTexture(GL_TEXTURE2); glBindTexture(GL_TEXTURE_2D, texUnd);
    glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, texMask); glActiveTexture(GL_TEXTURE4); glBindTexture(GL_TEXTURE_2D, texOut); glActiveTexture(GL_TEXTURE5); glBindTexture(GL_TEXTURE_2D, texLut);
    glUniform1i(glGetUniformLocation(progHi, "uFin"), 1); glUniform1i(glGetUniformLocation(progHi, "uUnd"), 2); glUniform1i(glGetUniformLocation(progHi, "uMask"), 3);
    glUniform1i(glGetUniformLocation(progHi, "u3D"), 4); glUniform1i(glGetUniformLocation(progHi, "uLut"), 5); glUniform1i(glGetUniformLocation(progHi, "uS"), gS);
    glUniform2i(glGetUniformLocation(progHi, "uShift"), dx, dy); glUniform1i(glGetUniformLocation(progHi, "uHasLut"), useLut & 1); glUniform2i(glGetUniformLocation(progHi, "uHi"), gFW, gFH);
    { const bool on_ = gArtOn && texArt; glActiveTexture(GL_TEXTURE6); glBindTexture(GL_TEXTURE_2D, on_ ? texArt : 0); glUniform1i(glGetUniformLocation(progHi, "uArt"), 6);
      glUniform1i(glGetUniformLocation(progHi, "uArtOn"), on_ ? 1 : 0); glUniform1i(glGetUniformLocation(progHi, "uArtXk"), gArtXk); gArtOn = false; }   // m250: valid for this call only
    glDrawArrays(GL_TRIANGLES, 0, 3);
    for (int u = 6; u >= 1; u--) { glActiveTexture(GL_TEXTURE0 + u); glBindTexture(GL_TEXTURE_2D, 0); } glActiveTexture(GL_TEXTURE0);
    if (fenceProd[k_]) glDeleteSync(fenceProd[k_]);
    fenceProd[k_] = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0); glFlush(); hiLatest = k_;
    if (out) { glPixelStorei(GL_PACK_ALIGNMENT, 4); glReadPixels(0, 0, gFW, gFH, GL_BGRA, GL_UNSIGNED_BYTE, out); }   // Addendum 139: 4-byte BGRA (the window's own layout), top-down
    GLenum err = glGetError(); return err == GL_NO_ERROR ? 0 : -(int)err;
}

// m133: n3d_hires, then the frame is read into a pixel-pack buffer without waiting. Returns the previous call's frame (mapped, BGRA top-down,
// valid until the next call) when that call had serial - 1, else null. No CPU/GPU stall: the GPU finished that frame during this compose.
N3D_API const u8* n3d_hires_async(const u8* fin, const u8* und, const u8* mask, int dx, int dy, int useLut, int serial) {
    if (ensure_ctx() != 0 || !gOK) return nullptr;
    { CtxGuard g0_; if (pboMapped >= 0) { glBindBuffer(GL_PIXEL_PACK_BUFFER, pboN[pboMapped]); glUnmapBuffer(GL_PIXEL_PACK_BUFFER); glBindBuffer(GL_PIXEL_PACK_BUFFER, 0); pboMapped = -1; } }
    if (n3d_hires(fin, und, mask, dx, dy, useLut, nullptr) != 0) return nullptr;
    CtxGuard g_; std::lock_guard<std::recursive_mutex> lk_(gMx);
    size_t sz = (size_t)gFW * gFH * 4;
    if (!pboN[0] || pboSize != sz) {
        free_pbos(); glGenBuffers(3, pboN); pboSize = sz;
        for (int k = 0; k < 3; k++) { glBindBuffer(GL_PIXEL_PACK_BUFFER, pboN[k]); glBufferData(GL_PIXEL_PACK_BUFFER, (GLsizeiptr)sz, nullptr, GL_STREAM_READ); }
    }
    int k = pboNext; pboNext = (pboNext + 1) % 3;
    glBindFramebuffer(GL_READ_FRAMEBUFFER, fboHiN[hiLatest]); glBindBuffer(GL_PIXEL_PACK_BUFFER, pboN[k]); glPixelStorei(GL_PACK_ALIGNMENT, 4);
    glReadPixels(0, 0, gFW, gFH, GL_BGRA, GL_UNSIGNED_BYTE, (void*)0);
    if (pboFence[k]) glDeleteSync(pboFence[k]); pboFence[k] = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0); pboSerial[k] = serial; glFlush();
    const u8* r = nullptr; int p = pboPend; pboPend = k;
    if (p >= 0 && p != k && pboSerial[p] == serial - 1 && pboFence[p]) {
        glClientWaitSync(pboFence[p], GL_SYNC_FLUSH_COMMANDS_BIT, 100000000ull);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, pboN[p]); r = (const u8*)glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, (GLsizeiptr)sz, GL_MAP_READ_BIT);
        if (r) pboMapped = p;
    }
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0); glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    return r;
}

// Addendum 139 (test aid): compile and link a shader pair in the renderer's context; "ok" or the driver's log
N3D_API const char* n3d_check_shader(const char* vs, const char* fs) {
    static std::string r_; if (!gOK) return "no context"; CtxGuard g_; std::string keep_ = gErr; gErr.clear();
    GLuint p = link(vs, fs); r_ = gErr.empty() ? "ok" : gErr; glDeleteProgram(p); gErr = keep_; return r_.c_str(); }

// ---------------------------------------------------------------- Addendum 140: direct presentation (called on the window's thread, window context current)
N3D_API int n3d_share_current() {   // register the calling thread's current GL context (the window's); the renderer rebuilds its context to share with it
#ifdef _WIN32
    void* c = (void*)wglGetCurrentContext();
    { HDC wd_ = wglGetCurrentDC(); if (wd_) gSharePF = GetPixelFormat(wd_); gWinDC = (void*)wd_; }
#else
    void* c = (void*)eglGetCurrentContext(); gWinDpy = (void*)eglGetCurrentDisplay(); gWinDraw = (void*)eglGetCurrentSurface(EGL_DRAW); gWinRead = (void*)eglGetCurrentSurface(EGL_READ);
#endif
    if (!c) return -1;
    if (!gladLoadGLLoader((GLADloadproc)gl_proc)) return -2;   // m131: the window thread's GL functions (the renderer may not have started yet)
    if (c != gShare) { gShare = c; gShareGen++; } return 0; }
N3D_API int n3d_shared() { return (gOK && gShared && gCtxGen == gShareGen) ? 1 : 0; }   // 1 = frames can be shown with n3d_present_hi
static GLuint winVao = 0, winTex = 0, winProg = 0; static void* winCtx = nullptr; static int winTexW = 0, winTexH = 0; static std::string winInfo, winErr;
static bool win_prepare() {   // m131: everything the window draws with lives in the window's own context (no dependence on the renderer's context)
    if (!glad_glGenVertexArrays) { winErr = "GL functions not loaded"; return false; }
#ifdef _WIN32
    void* c = (void*)wglGetCurrentContext();
#else
    void* c = (void*)eglGetCurrentContext();
#endif
    if (!c) { winErr = "no current context"; return false; }
    if (c != winCtx) {
        winCtx = c; winTexW = winTexH = 0; std::string keep_ = gErr; gErr.clear();
        winProg = link(VS_PRESENT, FS_PRESENT); if (!gErr.empty()) { winErr = "present shader: " + gErr; winProg = 0; }
        gErr = keep_; glGenVertexArrays(1, &winVao); glGenTextures(1, &winTex);
        const char* r_ = (const char*)glGetString(GL_RENDERER); const char* v_ = (const char*)glGetString(GL_VERSION);
        winInfo = std::string(r_ ? r_ : "?") + " / " + (v_ ? v_ : "?"); }
    return winProg != 0; }
#ifdef _WIN32
static int ownKept_get();
#endif
static bool n3dCtxCurrent() {
#ifdef _WIN32
    return wglGetCurrentContext() != nullptr;
#else
    return true;
#endif
}
N3D_API const char* n3d_present_status() {   // m131: for the log: window GL, sharing, renderer state, last GL error in the window context
    static std::string s_; char b[200]; snprintf(b, sizeof b, " | shared %d (renderer ok %d, share gen %d/%d) | GL error 0x%x", (gOK && gShared) ? 1 : 0, gOK ? 1 : 0, gCtxGen, gShareGen, (glad_glGetError && n3dCtxCurrent()) ? (unsigned)glGetError() : 0u);   /* m179: only with a GL context current on this thread (the SDL path called it without one: access violation in the perf log header) */
#ifdef _WIN32
    snprintf(b + strlen(b), sizeof b - strlen(b), " | own keep %d", ownKept_get());
#endif
    s_ = "window: " + (winInfo.empty() ? std::string("-") : winInfo) + (winErr.empty() ? std::string("") : " | " + winErr) + b + " | renderer: " + (gOK ? gInfo : gErr); return s_.c_str(); }
// m134: "own" presentation (Windows): the renderer's own context is made current on the game window's DC on the compose thread, draws the
// frame and swaps. No second context, no cross-thread sharing: on some drivers a shared context's work stalled while the window thread
// waited for VSync in SwapBuffers (user logs: 10-40 ms of native 3D calls per frame with the direct window, under 1 ms on the SDL path).
static bool own_current() {
#ifdef _WIN32
    return gOK && hrc_ && wglGetCurrentContext() == hrc_ && gWinDC && wglGetCurrentDC() == (HDC)gWinDC;
#else
    return false;
#endif
}
#ifdef _WIN32
static HGLRC ownPrevRC = nullptr; static HDC ownPrevDC = nullptr; static int ownVsync = -1, ownGen = -1; static const bool ownKeep = getenv("N3D_OWN_RESTORE") == nullptr; static int ownKept = 0;
#endif
N3D_API int n3d_present_own_begin(int fbw, int fbh, float r, float g, float b, int vsync) {
#ifdef _WIN32
    if (ensure_ctx() != 0 || !gOK || !gWinDC) return -2;
    ownPrevRC = wglGetCurrentContext(); ownPrevDC = wglGetCurrentDC();
    if (ownKeep && ownPrevRC == hrc_ && ownPrevDC == (HDC)gWinDC) { ownPrevRC = nullptr; ownPrevDC = nullptr; }   // m149: already current here (kept from the last frame)
    else if (!wglMakeCurrent((HDC)gWinDC, hrc_)) { winErr = "own present: wglMakeCurrent failed (" + std::to_string((unsigned)GetLastError()) + ")"; wglMakeCurrent(ownPrevRC ? ownPrevDC : nullptr, ownPrevRC); return -3; }
    if (vsync != ownVsync || ownGen != gCtxGen) {
        typedef BOOL (WINAPI *PFNSI)(int); PFNSI si = (PFNSI)wglGetProcAddress("wglSwapIntervalEXT"); if (si) si(vsync ? 1 : 0); ownVsync = vsync; ownGen = gCtxGen; }
    if (!win_prepare()) { wglMakeCurrent(ownPrevRC ? ownPrevDC : nullptr, ownPrevRC); return -1; }
    glBindFramebuffer(GL_FRAMEBUFFER, 0); glViewport(0, 0, fbw, fbh);
    glDisable(GL_DEPTH_TEST); glDisable(GL_SCISSOR_TEST); glDisable(GL_BLEND); glClearColor(r, g, b, 1.0f); glClear(GL_COLOR_BUFFER_BIT); return 0;
#else
    (void)fbw; (void)fbh; (void)r; (void)g; (void)b; (void)vsync; return -1;
#endif
}
N3D_API int n3d_present_own_end() {   // swap the game window and give the compose thread its context back
#ifdef _WIN32
    int r = own_current() ? (SwapBuffers((HDC)gWinDC) ? 0 : -1) : -2;
    // m149: keep the renderer's context current on the game window afterwards. Switching it back to its hidden window (and again to the
    // game window for the next present) made the driver wait for the pending VSync'd swap at the next native 3D call: 10-15 ms of every
    // frame at 4x in the user's logs (native3d=14.5 with the direct window, under 1 ms on the SDL path). All rendering is to FBOs.
    if (ownKeep && r != -2 && (ownPrevRC == nullptr || ownPrevRC == hrc_)) { ownKept = 1; return r; }
    if (ownKeep && ownPrevRC) ownKept = -1;   // another context was current on the compose thread: restored (old behaviour)
    wglMakeCurrent(ownPrevRC ? ownPrevDC : nullptr, ownPrevRC); return r;
#else
    return -1;
#endif
}
#ifdef _WIN32
static int ownKept_get() { return ownKept; }
#endif
N3D_API int n3d_present_own_ok() {
#ifdef _WIN32
    return (gWinDC && !getenv("N3D_NOOWN")) ? 1 : 0;
#else
    return 0;
#endif
}
N3D_API int n3d_present_begin(int fbo, int fbw, int fbh, float r, float g, float b) {
#ifdef _WIN32
    if (gShare && wglGetCurrentContext() != (HGLRC)gShare && gWinDC) wglMakeCurrent((HDC)gWinDC, (HGLRC)gShare);   // m131: draw into the game window's context
#else
    if (gShare && eglGetCurrentContext() != (EGLContext)gShare && gWinDpy) eglMakeCurrent((EGLDisplay)gWinDpy, (EGLSurface)gWinDraw, (EGLSurface)gWinRead, (EGLContext)gShare);
#endif
    if (!win_prepare()) return -1; glBindFramebuffer(GL_FRAMEBUFFER, (GLuint)fbo); glViewport(0, 0, fbw, fbh);
    glDisable(GL_DEPTH_TEST); glDisable(GL_SCISSOR_TEST); glDisable(GL_BLEND); glClearColor(r, g, b, 1.0f); glClear(GL_COLOR_BUFFER_BIT); return 0; }
static void win_draw(GLuint tex, int fbh, int x, int y, int w, int h, float sx, float sy, float sw, float sh, int linear, int blend) {
    glViewport(x, fbh - y - h, w, h); glUseProgram(winProg); glBindVertexArray(winVao);
    glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, tex);
    GLint f = linear ? GL_LINEAR : GL_NEAREST; glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, f); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, f);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glUniform1i(glGetUniformLocation(winProg, "t"), 0); glUniform4f(glGetUniformLocation(winProg, "src"), sx, sy, sw, sh);
    if (blend) { glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA); } else glDisable(GL_BLEND);
    glDrawArrays(GL_TRIANGLES, 0, 3); glDisable(GL_BLEND); }
// the latest full-resolution frame, source rectangle (sx, sy, sw, sh) in its pixels (row 0 = top), into window rectangle (x, y, w, h) (y from the top)
// m250: Colors terrain at art resolution for the next n3d_hires call (rgba: w x h top-down, A = 255 where terrain is opaque; xk = art columns per 256 1x columns)
N3D_API int n3d_set_art(const u8* rgba, int w, int h, int xk) {
    if (ensure_ctx() != 0 || !gOK) return -1; CtxGuard g_;
    if (!rgba) { gArtOn = false; return 0; }
    if (!texArt || w != gArtW || h != gArtH) { if (texArt) glDeleteTextures(1, &texArt); texArt = mktex(GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, w, h); gArtW = w; gArtH = h; }
    glBindTexture(GL_TEXTURE_2D, texArt); glPixelStorei(GL_UNPACK_ALIGNMENT, 1); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, rgba); glBindTexture(GL_TEXTURE_2D, 0);
    gArtXk = xk; gArtOn = true; GLenum e = glGetError(); return e == GL_NO_ERROR ? 0 : -(int)e; }
N3D_API int n3d_caps() { return 1 | 4 | 8 | 16; }   // m294: bit 4 = n3d_present_hia_k   // m292: bit 3 = art geometry (n3d_render_art / n3d_hires_art / n3d_present_hia)   // m250: bit 2 = n3d_set_art   // m165: bit 0 = n3d_hires takes an RGBA 'und' picture (useLut bit 1)
N3D_API int n3d_hi_latest() { return hiLatest; }   // m157: the frame texture the last n3d_hires wrote
static int gPresentK = -1;
N3D_API int n3d_present_hi_k(int k, int fbh, int x, int y, int w, int h, int sx, int sy, int sw, int sh, int linear);
N3D_API int n3d_present_hi(int fbh, int x, int y, int w, int h, int sx, int sy, int sw, int sh, int linear) {
    std::lock_guard<std::recursive_mutex> lk_(gMx);
    int k = gPresentK >= 0 ? gPresentK : hiLatest; if (k < 0 || !texHiN[k] || ((!gShared || gCtxGen != gShareGen) && !own_current())) return -1; if (!win_prepare()) return -1;
    if (fenceProd[k]) glWaitSync(fenceProd[k], 0, GL_TIMEOUT_IGNORED);
    // texture row 0 = top of the picture (written top-down)
    win_draw(texHiN[k], fbh, x, y, w, h, (float)sx / gFW, (float)sy / gFH, (float)sw / gFW, (float)sh / gFH, linear, 0);
    if (fenceCons[k]) glDeleteSync(fenceCons[k]); fenceCons[k] = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0); return 0; }
// a CPU picture (fmt 0 RGB, 1 BGRA, 2 RGBA; rows top-down) into window rectangle (x, y, w, h); blend = alpha-blend (overlays)
N3D_API int n3d_present_img(const void* data, int iw, int ih, int fmt, int fbh, int x, int y, int w, int h, int linear, int blend) {
    if (!win_prepare()) return -1; glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, winTex);
    GLenum ef = fmt == 0 ? GL_RGB : (fmt == 1 ? GL_BGRA : GL_RGBA); glPixelStorei(GL_UNPACK_ALIGNMENT, 1); glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    if (iw != winTexW || ih != winTexH) { glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, iw, ih, 0, ef, GL_UNSIGNED_BYTE, data); winTexW = iw; winTexH = ih; }
    else glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, iw, ih, ef, GL_UNSIGNED_BYTE, data);
    if (fmt == 0) { GLint sw[4] = {GL_RED, GL_GREEN, GL_BLUE, GL_ONE}; glTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_RGBA, sw); }
    else { GLint sw[4] = {GL_RED, GL_GREEN, GL_BLUE, GL_ALPHA}; glTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_RGBA, sw); }
    win_draw(winTex, fbh, x, y, w, h, 0.f, 0.f, 1.f, 1.f, linear, blend); return 0; }
N3D_API int n3d_present_error() { return (int)glGetError(); }

N3D_API int n3d_present_hi_k(int k, int fbh, int x, int y, int w, int h, int sx, int sy, int sw, int sh, int linear) {   // m157: a given frame texture
    if (k < 0 || k >= NHI) return -1; gPresentK = k; int r = n3d_present_hi(fbh, x, y, w, h, sx, sy, sw, sh, linear); gPresentK = -1; return r; }

// ---------------------------------------------------------------- m292: Colors art geometry (second target set)
// The DS-shaped targets stay for the compositor's 1x 3D layer; the art set (AW x AH at scale S) holds the 3D drawn with X * xk - x0, the
// full-resolution frame built from the art-resolution 2D picture, and its frame ring for presentation (n3d_present_hia).
struct TSlot { int W = 0, H = 0, S = 1, FW = 0, FH = 0; GLuint fbo = 0, texCol = 0, texAttr = 0, texDep = 0, rbDepth = 0, fboOut = 0, texOut = 0, fboSmall = 0, texSmall = 0, fboHi = 0, texHi = 0, texFin = 0, texUnd = 0, texMask = 0;
    GLuint texHiN[NHI] = {0}, fboHiN[NHI] = {0}; GLsync fenceProd[NHI] = {0}, fenceCons[NHI] = {0}; int hiNext = 0, hiLatest = -1; int gen = -1; };
static TSlot gArtSlot;
static void swap_slot(TSlot& t) {
    std::swap(gW, t.W); std::swap(gH, t.H); std::swap(gS, t.S); std::swap(gFW, t.FW); std::swap(gFH, t.FH);
    std::swap(fbo, t.fbo); std::swap(texCol, t.texCol); std::swap(texAttr, t.texAttr); std::swap(texDep, t.texDep); std::swap(rbDepth, t.rbDepth); std::swap(fboOut, t.fboOut); std::swap(texOut, t.texOut);
    std::swap(fboSmall, t.fboSmall); std::swap(texSmall, t.texSmall); std::swap(fboHi, t.fboHi); std::swap(texHi, t.texHi); std::swap(texFin, t.texFin); std::swap(texUnd, t.texUnd); std::swap(texMask, t.texMask);
    for (int k = 0; k < NHI; k++) { std::swap(texHiN[k], t.texHiN[k]); std::swap(fboHiN[k], t.fboHiN[k]); std::swap(fenceProd[k], t.fenceProd[k]); std::swap(fenceCons[k], t.fenceCons[k]); }
    std::swap(hiNext, t.hiNext); std::swap(hiLatest, t.hiLatest); }
static void free_slot_objs() {   // the active slot's objects (not the shared ones)
    GLuint ts[] = {texCol, texAttr, texDep, texOut, texSmall, texFin, texUnd, texMask}; glDeleteTextures(8, ts); glDeleteRenderbuffers(1, &rbDepth);
    GLuint fs[] = {fbo, fboOut, fboSmall}; glDeleteFramebuffers(3, fs);
    for (int k = 0; k < NHI; k++) { if (fenceProd[k]) glDeleteSync(fenceProd[k]); if (fenceCons[k]) glDeleteSync(fenceCons[k]); fenceProd[k] = fenceCons[k] = 0; }
    glDeleteTextures(NHI, texHiN); glDeleteFramebuffers(NHI, fboHiN); for (int k = 0; k < NHI; k++) texHiN[k] = fboHiN[k] = 0; hiLatest = -1;
    texCol = texAttr = texDep = texOut = rbDepth = fbo = fboOut = texSmall = texHi = texFin = texUnd = texMask = fboSmall = fboHi = 0; }
// swap the art slot in (created / resized as needed); returns false if it cannot be made
static bool art_in(int AW, int AH, int S) {
    if (gArtSlot.gen != gCtxGen) { TSlot z; z.gen = gCtxGen; gArtSlot = z; }   // a rebuilt context: the old objects are gone with it
    swap_slot(gArtSlot);
    if (gW != AW || gH != AH || gS != S || !fbo) { if (fbo) free_slot_objs(); gW = AW; gH = AH; gS = std::max(1, S); if (!make_targets()) { swap_slot(gArtSlot); return false; } }
    return true; }
static void art_out() { swap_slot(gArtSlot); }
N3D_API int n3d_render_art(const void* st, const u8* vram, const void* polys, int npolys, float ox, float r0, int flags, float xk, float ax0, int AW, int AH, int S) {
    std::lock_guard<std::recursive_mutex> lk_(gMx); if (ensure_ctx() != 0 || !gOK) return -1;
    { CtxGuard g_; if (!art_in(AW, AH, S)) return -3; }
    gGeoXk = xk; gGeoX0 = ax0; int r = n3d_render(st, vram, polys, npolys, ox, r0, (flags & 64) ? flags : (flags | 2), nullptr);   // m293: bit 6 = asynchronous 1x readback (n3d_render_fetch)
    gGeoXk = 1.f; gGeoX0 = 0.f;   // m297: back to DS geometry (the reset sat inside the comment above: after a Colors stage every later plain render - menus, results, cut-scenes, boss screens - was drawn 340/256 wide and its hi-res match failed: 1x 3D)
    art_out(); return r; }
N3D_API int n3d_hires_art(const u8* fin, const u8* und, const u8* mask, int dx, int dy, int useLut, int AW, int AH, int S, u8* out) {
    std::lock_guard<std::recursive_mutex> lk_(gMx); if (ensure_ctx() != 0 || !gOK) return -1;
    { CtxGuard g_; if (!art_in(AW, AH, S)) return -3; }
    gArtOn = false; int r = n3d_hires(fin, und, mask, dx, dy, useLut, out);
    art_out(); return r; }
N3D_API int n3d_present_hia(int fbh, int x, int y, int w, int h, int linear) {   // the latest art frame, whole, into window rectangle (x, y, w, h)
    std::lock_guard<std::recursive_mutex> lk_(gMx);
    if (gArtSlot.gen != gCtxGen || !gArtSlot.fbo || gArtSlot.hiLatest < 0) return -1;
    swap_slot(gArtSlot); int r = n3d_present_hi(fbh, x, y, w, h, 0, 0, gFW, gFH, linear); swap_slot(gArtSlot); return r; }
N3D_API int n3d_present_hia_k(int k, int fbh, int x, int y, int w, int h, int linear) {   // m294: art frame texture k of the ring (boss arena screens, one held per screen)
    std::lock_guard<std::recursive_mutex> lk_(gMx);
    if (gArtSlot.gen != gCtxGen || !gArtSlot.fbo || k < 0 || k >= NHI || !gArtSlot.texHiN[k]) return -1;
    swap_slot(gArtSlot); const int pk = gPresentK; gPresentK = k; int r = n3d_present_hi(fbh, x, y, w, h, 0, 0, gFW, gFH, linear); gPresentK = pk; swap_slot(gArtSlot); return r; }
N3D_API int n3d_art_size(int* w, int* h) { *w = gArtSlot.FW; *h = gArtSlot.FH; return gArtSlot.hiLatest; }
