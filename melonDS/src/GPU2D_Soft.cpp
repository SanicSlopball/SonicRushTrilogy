#include <algorithm>
#include <cmath>
/*
    Copyright 2016-2026 melonDS team

    This file is part of melonDS.

    melonDS is free software: you can redistribute it and/or modify it under
    the terms of the GNU General Public License as published by the Free
    Software Foundation, either version 3 of the License, or (at your option)
    any later version.

    melonDS is distributed in the hope that it will be useful, but WITHOUT ANY
    WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
    FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

    You should have received a copy of the GNU General Public License along
    with melonDS. If not, see http://www.gnu.org/licenses/.
*/

#include "GPU_Soft.h"
#include "GPU_ColorOp.h"
#include "TraceOracle.h"

namespace melonDS
{
u32 ArtTxtCnt[2][4] = {{0}}; float ArtTxtCov[2][4] = {{0}}; u16 ArtTxtX[2][4] = {{0}}; int ArtTxtStill[2][4] = {{0}};   // m299: frames the BG's X scroll has not changed   // m294: text-BG pixels drawn per frame (coverage: which text BG is a full-screen picture)
int Shift2DX = 0; bool Shift2DObj = true;   // Addendum 117: Rush 1 final boss: BG only (its sprites are shifted by the game's sprite camera hooks)   // widescreen (Addendum 108): horizontal view shift for BG and OBJ (set by the worker in boss arenas)


SoftRenderer2D::SoftRenderer2D(melonDS::GPU2D& gpu2D, SoftRenderer& parent)
    : Renderer2D(gpu2D), Parent(parent)
{
    // mosaic table is initialized at compile-time
}

SoftRenderer2D::~SoftRenderer2D()
{
}

void SoftRenderer2D::Reset()
{
    memset(BGOBJLine, 0, sizeof(BGOBJLine));
    memset(WindowMask, 0, sizeof(WindowMask));
    memset(OBJLine, 0, sizeof(OBJLine));
    memset(OBJWindow, 0, sizeof(OBJWindow));

    NumSprites = 0;
}

u32 SoftRenderer2D::ColorComposite(int i, u32 val1, u32 val2) const
{
    u32 coloreffect = 0;
    u32 eva, evb;

    u32 flag1 = val1 >> 24;
    u32 flag2 = val2 >> 24;

    u32 blendCnt = GPU2D.BlendCnt;

    u32 target2;
    if      (flag2 & 0x80) target2 = 0x1000;
    else if (flag2 & 0x40) target2 = 0x0100;
    else                   target2 = flag2 << 8;

    if ((flag1 & 0x80) && (blendCnt & target2))
    {
        // sprite blending

        coloreffect = 1;

        if (flag1 & 0x40)
        {
            eva = flag1 & 0x1F;
            evb = 16 - eva;
        }
        else
        {
            eva = GPU2D.EVA;
            evb = GPU2D.EVB;
        }
    }
    else if ((flag1 & 0x40) && (blendCnt & target2))
    {
        // 3D layer blending

        coloreffect = 4;
    }
    else
    {
        if      (flag1 & 0x80) flag1 = 0x10;
        else if (flag1 & 0x40) flag1 = 0x01;

        if ((blendCnt & flag1) && (WindowMask[i] & 0x20))
        {
            coloreffect = (blendCnt >> 6) & 0x3;

            if (coloreffect == 1)
            {
                if (blendCnt & target2)
                {
                    eva = GPU2D.EVA;
                    evb = GPU2D.EVB;
                }
                else
                    coloreffect = 0;
            }
        }
    }

    switch (coloreffect)
    {
        case 0: return val1;
        case 1: return ColorBlend4(val1, val2, eva, evb);
        case 2: return ColorBrightnessUp(val1, GPU2D.EVY, 0x8);
        case 3: return ColorBrightnessDown(val1, GPU2D.EVY, 0x7);
        case 4: return ColorBlend5(val1, val2);
    }

    return val1;
}

void SoftRenderer2D::DrawScanline(u32 line)
{
    if (TraceOracle::NoRender) return;   // Addendum 117: picture and capture unused (two-screen boss view, side / lower workers)
    u32* dst = Parent.Output2D[GPU2D.Num];

    if (!GPU2D.Enabled)
    {
        // if this 2D unit is disabled in POWCNT, the output is a fixed color
        // (black for unit A, white for unit B)
        u32 fillcolor = (GPU2D.Num == 0) ? 0xFF000000 : 0xFF3F3F3F;
        for (int i = 0; i < 256; i++)
            dst[i] = fillcolor;

        return;
    }

    if (GPU2D.ForcedBlank)
    {
        // forced blank
        for (int i = 0; i < 256; i++)
            dst[i] = 0xFF3F3F3F;

        return;
    }

    if (GPU2D.Num == 0)
    {
        auto bgDirty = GPU.VRAMDirty_ABG.DeriveState(GPU.VRAMMap_ABG, GPU);
        GPU.MakeVRAMFlat_ABGCoherent(bgDirty);
        auto bgExtPalDirty = GPU.VRAMDirty_ABGExtPal.DeriveState(GPU.VRAMMap_ABGExtPal, GPU);
        GPU.MakeVRAMFlat_ABGExtPalCoherent(bgExtPalDirty);
        auto objExtPalDirty = GPU.VRAMDirty_AOBJExtPal.DeriveState(&GPU.VRAMMap_AOBJExtPal, GPU);
        GPU.MakeVRAMFlat_AOBJExtPalCoherent(objExtPalDirty);
    }
    else
    {
        auto bgDirty = GPU.VRAMDirty_BBG.DeriveState(GPU.VRAMMap_BBG, GPU);
        GPU.MakeVRAMFlat_BBGCoherent(bgDirty);
        auto bgExtPalDirty = GPU.VRAMDirty_BBGExtPal.DeriveState(GPU.VRAMMap_BBGExtPal, GPU);
        GPU.MakeVRAMFlat_BBGExtPalCoherent(bgExtPalDirty);
        auto objExtPalDirty = GPU.VRAMDirty_BOBJExtPal.DeriveState(&GPU.VRAMMap_BOBJExtPal, GPU);
        GPU.MakeVRAMFlat_BOBJExtPalCoherent(objExtPalDirty);
    }

    // render BG layers and sprites
    DrawScanline_BGOBJ(line, dst);
}

#define DoDrawBG(type, line, num) \
    do \
    { \
        if ((bgCnt[num] & (1<<6)) && (GPU2D.BGMosaicSize[0] > 0)) \
        { \
            DrawBG_##type<true>(line, num); \
        } \
        else \
        { \
            DrawBG_##type<false>(line, num); \
        } \
    } while (false)

#define DoDrawBG_Large(line) \
    do \
    { \
        if ((bgCnt[2] & (1<<6)) && (GPU2D.BGMosaicSize[0] > 0)) \
        { \
            DrawBG_Large<true>(line); \
        } \
        else \
        { \
            DrawBG_Large<false>(line); \
        } \
    } while (false)

template<u32 bgmode>
void SoftRenderer2D::DrawScanlineBGMode(u32 line)
{
    u32 dispCnt = GPU2D.DispCnt;
    u16* bgCnt = GPU2D.BGCnt;
    for (int i = 3; i >= 0; i--)
    {
        if ((bgCnt[3] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<3))
            {
                if (bgmode >= 3)
                    DoDrawBG(Extended, line, 3);
                else if (bgmode >= 1)
                    DoDrawBG(Affine, line, 3);
                else
                    DoDrawBG(Text, line, 3);
            }
        }
        if ((bgCnt[2] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<2))
            {
                if (bgmode == 5)
                    DoDrawBG(Extended, line, 2);
                else if (bgmode == 4 || bgmode == 2)
                    DoDrawBG(Affine, line, 2);
                else
                    DoDrawBG(Text, line, 2);
            }
        }
        if ((bgCnt[1] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<1))
            {
                DoDrawBG(Text, line, 1);
            }
        }
        if ((bgCnt[0] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<0))
            {
                if (!GPU2D.Num && (dispCnt & 0x8))
                    DrawBG_3D();
                else
                    DoDrawBG(Text, line, 0);
            }
        }
        if ((GPU2D.LayerEnable & (1<<4)) && NumSprites)
        {
            InterleaveSprites(i);
        }

    }
}

void SoftRenderer2D::DrawScanlineBGMode6(u32 line)
{
    u32 dispCnt = GPU2D.DispCnt;
    u16* bgCnt = GPU2D.BGCnt;
    for (int i = 3; i >= 0; i--)
    {
        if ((bgCnt[2] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<2))
            {
                DoDrawBG_Large(line);
            }
        }
        if ((bgCnt[0] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<0))
            {
                if ((!GPU2D.Num) && (dispCnt & 0x8))
                    DrawBG_3D();
            }
        }
        if ((GPU2D.LayerEnable & (1<<4)) && NumSprites)
        {
            InterleaveSprites(i);
        }
    }
}

void SoftRenderer2D::DrawScanlineBGMode7(u32 line)
{
    u32 dispCnt = GPU2D.DispCnt;
    u16* bgCnt = GPU2D.BGCnt;
    // mode 7 only has text-mode BG0 and BG1

    for (int i = 3; i >= 0; i--)
    {
        if ((bgCnt[1] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<1))
            {
                DoDrawBG(Text, line, 1);
            }
        }
        if ((bgCnt[0] & 0x3) == i)
        {
            if (GPU2D.LayerEnable & (1<<0))
            {
                if (!GPU2D.Num && (dispCnt & 0x8))
                    DrawBG_3D();
                else
                    DoDrawBG(Text, line, 0);
            }
        }
        if ((GPU2D.LayerEnable & (1<<4)) && NumSprites)
        {
            InterleaveSprites(i);
        }
    }
}

void SoftRenderer2D::DrawScanline_BGOBJ(u32 line, u32* dst)
{
    u64 backdrop;
    if (GPU2D.Num)
        backdrop = *(u16*)&GPU.Palette[0x400];
    else
        backdrop = *(u16*)&GPU.Palette[0];

    {
        u8 r = (backdrop & 0x001F) << 1;
        u8 g = ((backdrop & 0x03E0) >> 4) | ((backdrop & 0x8000) >> 15);
        u8 b = (backdrop & 0x7C00) >> 9;

        backdrop = r | (g << 8) | (b << 16) | 0x20000000;
        backdrop |= (backdrop << 32);

        for (int i = 0; i < 256; i+=2)
            *(u64*)&BGOBJLine[i] = backdrop;
        for (int i = 256; i < 512; i+=2)
            *(u64*)&BGOBJLine[i] = 0;
    }

    if (GPU2D.DispCnt & 0xE000)
        GPU2D.CalculateWindowMask(WindowMask, OBJWindow);
    else
        memset(WindowMask, 0xFF, 256);
    if (TraceOracle::ArtPassOn)   // m294: art pass - the screen's window mask at art column a = screen column a * 256 / 340; text BGs (drawn 1:1, centred) only inside the screen's 256 columns
    {
        u8 wm_[256]; memcpy(wm_, WindowMask, 256); const int k_ = TraceOracle::ArtPassK; const u32 md_ = GPU2D.DispCnt & 7;
        u8 txt_ = 0x02; if (!(GPU2D.Num == 0 && (GPU2D.DispCnt & 8))) txt_ |= 0x01; if (md_ == 0 || md_ == 1 || md_ == 3) txt_ |= 0x04; if (md_ == 0) txt_ |= 0x08;
        static const bool tx_ = getenv("SR_ART_NOEXT") == nullptr; u8 ext_ = txt_; if (tx_ || TraceOracle::ArtBoss)   /* m299 (user: the act card / results' empty sides look broken): full-screen text BGs continue everywhere (SR_ART_NOEXT=1: menus not) */ for (int b_ = 0; b_ < 4; b_++) if (ArtTxtCov[GPU2D.Num][b_] >= 0.85f) ext_ &= ~(1 << b_);
        { static const bool aa_ = getenv("SR_ARENA_TXTPART") == nullptr; if (aa_ && TraceOracle::ArtBoss && TraceOracle::ArtW > TraceOracle::ArtWW) ext_ = 0; }   /* m308: boss arenas - every text BG is scenery (the HUD is sprites): partial ones (Planet Wisp's cloud band, Starlight Carnival's fleet) continue too; SR_ARENA_TXTPART=1: m307 rule */   // (user: no extended view on the menus) text BGs only where the DS shows them; SR_ART_TXTEXT=1: full-screen ones continue
        { const int AW_ = TraceOracle::ArtW, EX_ = (AW_ - TraceOracle::ArtWW) / 2, MG_ = (AW_ - 256) / 2;   /* m308: art width 340 or the wide arena width */
          for (int i = 0; i < 256; i++) { const int a_ = 256 * k_ + i; if (a_ >= AW_) { WindowMask[i] = 0; continue; } u8 w_ = wm_[std::max(0, std::min(255, ((a_ - EX_) * 256) / TraceOracle::ArtWW))]; if (a_ < MG_ || a_ >= MG_ + 256) w_ &= ~ext_; WindowMask[i] = w_; } }
        { static const bool el_ = getenv("SR_ARTEXTLOG") != nullptr; if (el_ && line == 50 && k_ == 0) fprintf(stderr, "ARTEXT e%d boss %d txt %x ext %x cov %.2f %.2f %.2f %.2f wm0 %x wm100 %x\n", GPU2D.Num, (int)TraceOracle::ArtBoss, txt_, ext_, ArtTxtCov[GPU2D.Num][0], ArtTxtCov[GPU2D.Num][1], ArtTxtCov[GPU2D.Num][2], ArtTxtCov[GPU2D.Num][3], wm_[0], wm_[100]); }   /* text BGs: 1:1, centred; full-screen ones continue past the DS's 256 columns */
    }

    ApplySpriteMosaicX();
    CurBGXMosaicTable = MosaicTable[GPU2D.BGMosaicSize[0]].data();
    const bool skipBG_ = TraceOracle::SkipBG && TraceOracle::CapOn && !GPU.CaptureEnable;   // Addendum 117: nobody sees this worker's picture (no display capture either)

    if (!skipBG_) switch (GPU2D.DispCnt & 0x7)
    {
        case 0: DrawScanlineBGMode<0>(line); break;
        case 1: DrawScanlineBGMode<1>(line); break;
        case 2: DrawScanlineBGMode<2>(line); break;
        case 3: DrawScanlineBGMode<3>(line); break;
        case 4: DrawScanlineBGMode<4>(line); break;
        case 5: DrawScanlineBGMode<5>(line); break;
        case 6: DrawScanlineBGMode6(line); break;
        case 7: DrawScanlineBGMode7(line); break;
    }

    if (TraceOracle::CapOn && line < 192)
    {
        { u16* L = TraceOracle::CapLine[GPU2D.Num][line];
          for (int k = 0; k < 4; k++) { L[k] = GPU2D.BGXPos[k]; L[4 + k] = GPU2D.BGYPos[k]; }
          L[8] = GPU2D.BlendCnt; L[9] = GPU2D.EVA | (GPU2D.EVB << 8); L[10] = GPU2D.EVY; L[11] = GPU2D.Num ? GPU.MasterBrightnessB : GPU.MasterBrightnessA;
          u16* bp = (u16*)&GPU.Palette[GPU2D.Num ? 0x400 : 0]; u32 sum = 0; for (int k = 0; k < 256; k++) sum = sum * 31 + bp[k]; L[12] = (u16)(sum ^ (sum >> 16));
          { u16* op_ = (u16*)&GPU.Palette[GPU2D.Num ? 0x600 : 0x200]; u32 s2_ = 0; for (int k = 0; k < 256; k++) s2_ = s2_ * 31 + op_[k]; TraceOracle::CapObjPalHash[GPU2D.Num][line] = (u16)(s2_ ^ (s2_ >> 16));
            s16& cl_ = TraceOracle::CapObjPalLine[GPU2D.Num]; if (line == 0) cl_ = -1; else if (cl_ < 0 && TraceOracle::CapObjPalHash[GPU2D.Num][line] != TraceOracle::CapObjPalHash[GPU2D.Num][0]) cl_ = (s16)line;
            if (line == 191) memcpy(TraceOracle::CapObjPalBot[GPU2D.Num], op_, 512); }
          L[13] = (u16)GPU2D.DispCnt; L[14] = GPU2D.BGCnt[1]; L[15] = GPU2D.BGCnt[2];
          for (int k = 0; k < 2; k++) { s32 xr = GPU2D.BGXRef[k], yr = GPU2D.BGYRef[k]; L[16 + 4*k] = (u16)xr; L[17 + 4*k] = (u16)(xr >> 16); L[18 + 4*k] = (u16)yr; L[19 + 4*k] = (u16)(yr >> 16); } }   /* BG2/BG3 affine reference points (24.8) */
        u32* co = &TraceOracle::CapObj[GPU2D.Num][line * 256]; u32* c3 = &TraceOracle::CapD3[GPU2D.Num][line * 256]; u32* cn = &TraceOracle::CapObjNH[GPU2D.Num][line * 256];
        u16* opal = (u16*)&GPU.Palette[GPU2D.Num ? 0x600 : 0x200]; u16* oext = GPU2D.GetOBJExtPal();
        auto x8 = [](u32 v) { return (v << 2) | (v >> 4); };
        if (TraceOracle::CapNH) for (int i = 0; i < 256; i++)   // m142: the HUD-free line in the capture format (colour, priority, palette)
        {
            u32 p = NHLine[i]; cn[i] = 0;
            if (!(GPU2D.DispCnt & 0x1000) || !(p & OBJ_IsOpaque) || ((p & OBJ_DirectColor) && TraceOracle::SkipBitmapObj)) continue;
            u16 color = (p & OBJ_DirectColor) ? (p & 0x7FFF) : ((p & OBJ_StandardPal) ? opal[p & 0xFF] : oext[p & 0xFFF]);
            u32 r = (color & 0x1F) << 1, g2 = ((color & 0x3E0) >> 4) | ((color & 0x8000) >> 15), b = (color & 0x7C00) >> 9;
            cn[i] = 0x80000000u | (((p >> 16) & 3) << 24) | x8(r) | (x8(g2) << 8) | (x8(b) << 16);
            if ((p & 0xC0000000) == 0x80000000) cn[i] |= 0x20000000u;
            if (!(p & OBJ_DirectColor)) cn[i] |= ((((p & OBJ_StandardPal) ? (p >> 4) : (p >> 8)) & 7) << 26);
        }
        for (int i = 0; i < 256; i++)
        {
            co[i] = 0; c3[i] = 0;
            u32 p = OBJLine[i];
            if ((GPU2D.DispCnt & 0x1000) && (p & OBJ_IsOpaque) && (p & OBJ_DirectColor) && TraceOracle::SkipBitmapObj) { TraceOracle::BitmapObjPx++; }   // Addendum 122: bitmap sprites = display-captured 3D (a frame-old copy of the 3D layer)
            else if ((GPU2D.DispCnt & 0x1000) && (p & OBJ_IsOpaque))
            {
                u16 color = (p & OBJ_DirectColor) ? (p & 0x7FFF) : ((p & OBJ_StandardPal) ? opal[p & 0xFF] : oext[p & 0xFFF]);
                u32 r = (color & 0x1F) << 1, g2 = ((color & 0x3E0) >> 4) | ((color & 0x8000) >> 15), b = (color & 0x7C00) >> 9;
                co[i] = 0x80000000u | (((p >> 16) & 3) << 24) | x8(r) | (x8(g2) << 8) | (x8(b) << 16);
                if ((p & 0xC0000000) == 0x80000000) co[i] |= 0x20000000u;   // semi-transparent sprite pixel (OBJ mode 1; Addendum 76)
                if (!(p & OBJ_DirectColor)) co[i] |= ((((p & OBJ_StandardPal) ? (p >> 4) : (p >> 8)) & 7) << 26);   // Addendum 121: OBJ palette number (low 3 bits): tells the Super aura from objects touching the player
                if (((TraceOracle::HudAnyPal && (p & OBJ_IsSprite) && !(p & 0x80000000) && (p & 0xF0) <= (u32)(TraceOracle::HudPalMax << 4)) || ((p & OBJ_StandardPal) && !(p & OBJ_DirectColor) && (p & 0xF0) == 0x10)) && ((p >> 16) & 3) == 0) co[i] |= 0x40000000u;   // HUD palette mark (Addendum 63)
            }
            if (GPU2D.Num == 0 && (GPU2D.DispCnt & 0x8) && (GPU2D.DispCnt & 0x100))
            {
                u32 c = Parent.Output3D[i];
                if (c >> 24) c3[i] = ((c >> 24) << 24) | x8(c & 0x3F) | (x8((c >> 8) & 0x3F) << 8) | (x8((c >> 16) & 0x3F) << 16);
            }
        }
    }

    { static const bool fl_ = getenv("SR_ARTFLAGLOG") != nullptr; if (fl_ && TraceOracle::ArtPassOn && GPU2D.Num == 0 && line == 50 && TraceOracle::ArtPassK == 0) fprintf(stderr, "ARTFL %08x %08x %08x %08x under %08x %08x %08x wm %x %x | 3d %08x %08x %08x\n", BGOBJLine[0], BGOBJLine[20], BGOBJLine[100], BGOBJLine[200], BGOBJLine[256], BGOBJLine[276], BGOBJLine[356], WindowMask[0], WindowMask[100], Parent.Output3D[0], Parent.Output3D[20], Parent.Output3D[100]); }
    if (TraceOracle::ArtPassOn) for (int i = 0; i < 256; i++) { TraceOracle::ArtBD[i] = (BGOBJLine[i] & 0xFF000000) == 0x20000000; const u32 f_ = BGOBJLine[i] >> 24; TraceOracle::Art3D[i] = ((f_ & 0xC0) == 0x40) ? 1 : ((f_ & 0x90) ? 0 : ((f_ & 0x0F) ? (((GPU2D.BGCnt[__builtin_ctz(f_ & 0x0F)] & 3) > (GPU2D.BGCnt[0] & 3) || ((GPU2D.BGCnt[__builtin_ctz(f_ & 0x0F)] & 3) == (GPU2D.BGCnt[0] & 3) && (f_ & 0x0E))) ? 2 : 0) : 2)); }   // m301 (3D pixels carry 0x40 | their alpha in the flag byte - 0x41 .. 0x5F - so 0x40 is tested first): 2 = a BG behind the 3D layer (or the backdrop) is on top: the hi-res 3D may cover it; 0 = a sprite or a BG in front of the 3D   // (m298: the 3D pixel's flag byte is 0x41 = 3D | BG0; the m294 test '== 0x40' never matched, so the 3D mask was empty and every art hi-res frame showed the 1x 3D)   // m298: 1 = 3D on top, 2 = a BG / backdrop on top (the hi-res 3D may reach over it), 0 = a sprite   // m294: columns showing only the backdrop
    if (TraceOracle::ArtPassOn && TraceOracle::ArtPlainDS) {   // m310: squeezed content (affine / bitmap BGs, affine sprites) drawn past the DS screen's 256 columns
        const int AW_ = TraceOracle::ArtW, MG_ = (AW_ - 256) / 2, k_ = TraceOracle::ArtPassK; const u32 md_ = GPU2D.DispCnt & 7;
        u8 txt_ = 0x02; if (!(GPU2D.Num == 0 && (GPU2D.DispCnt & 8))) txt_ |= 0x01; if (md_ == 0 || md_ == 1 || md_ == 3) txt_ |= 0x04; if (md_ == 0) txt_ |= 0x08;
        for (int i = 0; i < 256; i++) { const int a_ = 256 * k_ + i; if (a_ >= AW_ || (a_ >= MG_ && a_ < MG_ + 256)) continue; const u32 f_ = BGOBJLine[i] >> 24;
            if ((f_ & 0xC0) == 0x40 || f_ == 0x20) continue;
            if ((f_ & 0x90) || ((f_ & 0x0F) && !(txt_ & (f_ & 0x0F)))) TraceOracle::ArtOvfLine++; } }
    if (!TraceOracle::ArtPassOn && line == 191) { for (int b_ = 0; b_ < 4; b_++) { if (GPU2D.BGXPos[b_] == ArtTxtX[GPU2D.Num][b_]) ArtTxtStill[GPU2D.Num][b_]++; else ArtTxtStill[GPU2D.Num][b_] = 0; ArtTxtX[GPU2D.Num][b_] = GPU2D.BGXPos[b_]; }
        for (int b_ = 0; b_ < 4; b_++) { ArtTxtCov[GPU2D.Num][b_] = ArtTxtCnt[GPU2D.Num][b_] / (256.f * 192.f); ArtTxtCnt[GPU2D.Num][b_] = 0; }
        static const bool cl_ = getenv("SR_ARTCOVLOG") != nullptr; static int fc_[2] = {0, 0}; if (cl_ && (++fc_[GPU2D.Num] % 100) == 0) fprintf(stderr, "COV e%d dc %08x cnt %04x %04x %04x %04x cov %.2f %.2f %.2f %.2f x %d %d %d %d\n", GPU2D.Num, GPU2D.DispCnt, GPU2D.BGCnt[0], GPU2D.BGCnt[1], GPU2D.BGCnt[2], GPU2D.BGCnt[3], ArtTxtCov[GPU2D.Num][0], ArtTxtCov[GPU2D.Num][1], ArtTxtCov[GPU2D.Num][2], ArtTxtCov[GPU2D.Num][3], GPU2D.BGXPos[0], GPU2D.BGXPos[1], GPU2D.BGXPos[2], GPU2D.BGXPos[3]); }   // m294
    // color special effects
    // can likely be optimized

    if (skipBG_) { for (int i = 0; i < 256; i++) dst[i] = 0; return; }
    for (int i = 0; i < 256; i++)
    {
        u32 val1 = BGOBJLine[i];
        u32 val2 = BGOBJLine[256+i];

        dst[i] = ColorComposite(i, val1, val2);
    }
}


void SoftRenderer2D::DrawPixel(u32* dst, u16 color, u32 flag)
{
    u8 r = (color & 0x001F) << 1;
    u8 g = ((color & 0x03E0) >> 4) | ((color & 0x8000) >> 15);
    u8 b = (color & 0x7C00) >> 9;

    *(dst+256) = *dst;
    *dst = r | (g << 8) | (b << 16) | flag;
}

void SoftRenderer2D::DrawBG_3D()
{
    if (TraceOracle::BGOnlyA && GPU2D.Num == 0) return;   // Addendum 117: engine A picture = BG only (Rush 1 final boss backdrop)
    for (int i = 0; i < 256; i++)
    {
        u32 c = Parent.Output3D[i];

        if ((c >> 24) == 0) continue;
        if (!(WindowMask[i] & 0x01)) continue;

        BGOBJLine[i+256] = BGOBJLine[i];
        BGOBJLine[i] = c | 0x40000000;
    }
}

template<bool mosaic>
void SoftRenderer2D::DrawBG_Text(u32 line, u32 bgnum)
{
    // workaround for backgrounds missing on aarch64 with lto build
    asm volatile ("" : : : "memory");

    u16 bgcnt = GPU2D.BGCnt[bgnum];

    u32 tilesetaddr, tilemapaddr;
    u16* pal;
    u32 extpal, extpalslot;

    u16 xoff = GPU2D.BGXPos[bgnum] + Shift2DX;   // widescreen: per-worker view shift (boss arenas)
    u16 yoff = GPU2D.BGYPos[bgnum];

    if (bgcnt & (1<<6))
        yoff += GPU2D.BGMosaicLine;
    else
        yoff += line;
    /*u16 yoff = GPU2D.BGYPos[bgnum] + line;

    if (bgcnt & (1<<6))
    {
        // vertical mosaic
        yoff -= GPU2D.BGMosaicY;
    }*/

    u32 widexmask = (bgcnt & (1<<14)) ? 0x100 : 0;

    extpal = (GPU2D.DispCnt & (1<<30));
    if (extpal) extpalslot = ((bgnum<2) && (bgcnt&0x2000)) ? (2+bgnum) : bgnum;

    u8* bgvram;
    u32 bgvrammask;
    GPU2D.GetBGVRAM(bgvram, bgvrammask);
    if (GPU2D.Num)
    {
        tilesetaddr = ((bgcnt & 0x003C) << 12);
        tilemapaddr = ((bgcnt & 0x1F00) << 3);

        pal = (u16*)&GPU.Palette[0x400];
    }
    else
    {
        tilesetaddr = ((GPU2D.DispCnt & 0x07000000) >> 8) + ((bgcnt & 0x003C) << 12);
        tilemapaddr = ((GPU2D.DispCnt & 0x38000000) >> 11) + ((bgcnt & 0x1F00) << 3);

        pal = (u16*)&GPU.Palette[0];
    }

    // adjust Y position in tilemap
    if (bgcnt & (1<<15))
    {
        tilemapaddr += ((yoff & 0x1F8) << 3);
        if (bgcnt & (1<<14))
            tilemapaddr += ((yoff & 0x100) << 3);
    }
    else
        tilemapaddr += ((yoff & 0xF8) << 3);

    u32 wu_ = 0;   // m294/m301: art pass: a 512-wide map whose right page holds only the scroll slice on this row (the picture is ~256 wide) wraps at its
    // m308: kept in wide arenas too - a streaming map's used width is the best guess when the compositor cannot place the ROM picture (it replaces the sides when it can)
    if (TraceOracle::ArtPassOn && widexmask) {   //  used width past the DS's columns, as the map itself repeats when it scrolls (m299's mirror is gone:
        int last_ = -1; for (int t_ = 0; t_ < 32; t_++) if (*(u16*)&bgvram[(tilemapaddr + 0x800 + t_ * 2) & bgvrammask] != 0) last_ = t_;   //  user: mirrored sides do not scroll right)
        if (last_ < 16) wu_ = 256 + 8 * (last_ + 1); }
    auto MX_ = [wu_](u32 x) -> u32 { return wu_ ? ((x & 0x1FF) % wu_) : x; };

    u16 curtile;
    u16* curpal;
    u32 pixelsaddr;
    u8 color;
    u32 lastxpos;

    if (bgcnt & (1<<7))
    {
        // 256-color

        // preload shit as needed
        if ((xoff & 0x7) || mosaic)
        {
            curtile = *(u16*)&bgvram[(tilemapaddr + ((MX_(xoff) & 0xF8) >> 2) + ((MX_(xoff) & widexmask) << 3)) & bgvrammask];

            if (extpal) curpal = GPU2D.GetBGExtPal(extpalslot, curtile>>12);
            else        curpal = pal;

            pixelsaddr = tilesetaddr + ((curtile & 0x03FF) << 6)
                                     + (((curtile & (1<<11)) ? (7-(yoff&0x7)) : (yoff&0x7)) << 3);
        }

        if (mosaic) lastxpos = xoff;

        for (int i = 0; i < 256; i++)
        {
            u32 xpos;
            if (mosaic) xpos = xoff - CurBGXMosaicTable[i];
            else        xpos = xoff;

            if (wu_ || (!mosaic && (!(xpos & 0x7))) ||
                (mosaic && ((xpos >> 3) != (lastxpos >> 3))))
            {
                // load a new tile
                curtile = *(u16*)&bgvram[(tilemapaddr + ((MX_(xpos) & 0xF8) >> 2) + ((MX_(xpos) & widexmask) << 3)) & bgvrammask];

                if (extpal) curpal = GPU2D.GetBGExtPal(extpalslot, curtile>>12);
                else        curpal = pal;

                pixelsaddr = tilesetaddr + ((curtile & 0x03FF) << 6)
                                         + (((curtile & (1<<11)) ? (7-(yoff&0x7)) : (yoff&0x7)) << 3);

                if (mosaic) lastxpos = xpos;
            }

            // draw pixel
            if (WindowMask[i] & (1<<bgnum))
            {
                u32 tilexoff = (curtile & (1<<10)) ? (7-(MX_(xpos)&0x7)) : (MX_(xpos)&0x7);
                color = bgvram[(pixelsaddr + tilexoff) & bgvrammask];

                if (color)
                { DrawPixel(&BGOBJLine[i], curpal[color], 0x01000000<<bgnum); if (!TraceOracle::ArtPassOn) ArtTxtCnt[GPU2D.Num][bgnum]++; }
            }

            xoff++;
        }
    }
    else
    {
        // 16-color

        // preload shit as needed
        if ((xoff & 0x7) || mosaic)
        {
            curtile = *(u16*)&bgvram[((tilemapaddr + ((MX_(xoff) & 0xF8) >> 2) + ((MX_(xoff) & widexmask) << 3))) & bgvrammask];
            curpal = pal + ((curtile & 0xF000) >> 8);
            pixelsaddr = tilesetaddr + ((curtile & 0x03FF) << 5)
                                     + (((curtile & (1<<11)) ? (7-(yoff&0x7)) : (yoff&0x7)) << 2);
        }

        if (mosaic) lastxpos = xoff;

        for (int i = 0; i < 256; i++)
        {
            u32 xpos;
            if (mosaic) xpos = xoff - CurBGXMosaicTable[i];
            else        xpos = xoff;

            if (wu_ || (!mosaic && (!(xpos & 0x7))) ||
                (mosaic && ((xpos >> 3) != (lastxpos >> 3))))
            {
                // load a new tile
                curtile = *(u16*)&bgvram[(tilemapaddr + ((MX_(xpos) & 0xF8) >> 2) + ((MX_(xpos) & widexmask) << 3)) & bgvrammask];
                curpal = pal + ((curtile & 0xF000) >> 8);
                pixelsaddr = tilesetaddr + ((curtile & 0x03FF) << 5)
                                         + (((curtile & (1<<11)) ? (7-(yoff&0x7)) : (yoff&0x7)) << 2);

                if (mosaic) lastxpos = xpos;
            }

            // draw pixel
            if (WindowMask[i] & (1<<bgnum))
            {
                u32 tilexoff = (curtile & (1<<10)) ? (7-(MX_(xpos)&0x7)) : (MX_(xpos)&0x7);
                if (tilexoff & 0x1)
                {
                    color = bgvram[(pixelsaddr + (tilexoff >> 1)) & bgvrammask] >> 4;
                }
                else
                {
                    color = bgvram[(pixelsaddr + (tilexoff >> 1)) & bgvrammask] & 0x0F;
                }

                if (color)
                { DrawPixel(&BGOBJLine[i], curpal[color], 0x01000000<<bgnum); if (!TraceOracle::ArtPassOn) ArtTxtCnt[GPU2D.Num][bgnum]++; }
            }

            xoff++;
        }
    }
}

template<bool mosaic>
void SoftRenderer2D::DrawBG_Affine(u32 line, u32 bgnum)
{
    u16 bgcnt = GPU2D.BGCnt[bgnum];

    u32 tilesetaddr, tilemapaddr;
    u16* pal;

    u32 coordmask;
    u32 yshift;
    switch ((bgcnt >> 14) & 0x3)
    {
        case 0: coordmask = 0x07800; yshift = 7; break;
        case 1: coordmask = 0x0F800; yshift = 8; break;
        case 2: coordmask = 0x1F800; yshift = 9; break;
        case 3: coordmask = 0x3F800; yshift = 10; break;
    }

    u32 overflowmask;
    if (bgcnt & (1<<13)) overflowmask = 0;
    else                 overflowmask = ~(coordmask | 0x7FF);

    s16 rotA = GPU2D.BGRotA[bgnum-2];
    s16 rotC = GPU2D.BGRotC[bgnum-2];

    s32 rotX = GPU2D.BGXRefInternal[bgnum-2] + Shift2DX * GPU2D.BGRotA[bgnum-2];
    s32 rotY = GPU2D.BGYRefInternal[bgnum-2];

    u8* bgvram;
    u32 bgvrammask;
    GPU2D.GetBGVRAM(bgvram, bgvrammask);

    if (GPU2D.Num)
    {
        tilesetaddr = ((bgcnt & 0x003C) << 12);
        tilemapaddr = ((bgcnt & 0x1F00) << 3);

        pal = (u16*)&GPU.Palette[0x400];
    }
    else
    {
        tilesetaddr = ((GPU2D.DispCnt & 0x07000000) >> 8) + ((bgcnt & 0x003C) << 12);
        tilemapaddr = ((GPU2D.DispCnt & 0x38000000) >> 11) + ((bgcnt & 0x1F00) << 3);

        pal = (u16*)&GPU.Palette[0];
    }

    u16 curtile;
    u8 color;

    yshift -= 3;

    for (int i = 0; i < 256; i++)
    {
        if (WindowMask[i] & (1<<bgnum))
        {
            s32 finalX, finalY;
            if (mosaic)
            {
                int im = CurBGXMosaicTable[i];
                finalX = rotX - (im * rotA);
                finalY = rotY - (im * rotC);
            }
            else
            {
                finalX = rotX;
                finalY = rotY;
            }

            if ((!((finalX|finalY) & overflowmask)))
            {
                curtile = bgvram[(tilemapaddr + ((((finalY & coordmask) >> 11) << yshift) + ((finalX & coordmask) >> 11))) & bgvrammask];

                // draw pixel
                u32 tilexoff = (finalX >> 8) & 0x7;
                u32 tileyoff = (finalY >> 8) & 0x7;

                color = bgvram[(tilesetaddr + (curtile << 6) + (tileyoff << 3) + tilexoff) & bgvrammask];

                if (color)
                    DrawPixel(&BGOBJLine[i], pal[color], 0x01000000<<bgnum);
            }
        }

        rotX += rotA;
        rotY += rotC;
    }
}

template<bool mosaic>
void SoftRenderer2D::DrawBG_Extended(u32 line, u32 bgnum)
{
    u16 bgcnt = GPU2D.BGCnt[bgnum];

    u32 tilesetaddr, tilemapaddr;
    u16* pal;
    u32 extpal;

    u8* bgvram;
    u32 bgvrammask;
    GPU2D.GetBGVRAM(bgvram, bgvrammask);

    extpal = (GPU2D.DispCnt & (1<<30));

    s16 rotA = GPU2D.BGRotA[bgnum-2];
    s16 rotC = GPU2D.BGRotC[bgnum-2];

    s32 rotX = GPU2D.BGXRefInternal[bgnum-2] + Shift2DX * GPU2D.BGRotA[bgnum-2];
    s32 rotY = GPU2D.BGYRefInternal[bgnum-2];

    if (bgcnt & (1<<7))
    {
        // bitmap modes
        rotX -= Shift2DX * GPU2D.BGRotA[bgnum-2];   // widescreen (Addendum 110): bitmaps (display captures of the already shifted 3D) are not shifted again

        u32 xmask, ymask;
        u32 yshift;
        switch ((bgcnt >> 14) & 0x3)
        {
            case 0: xmask = 0x07FFF; ymask = 0x07FFF; yshift = 7; break;
            case 1: xmask = 0x0FFFF; ymask = 0x0FFFF; yshift = 8; break;
            case 2: xmask = 0x1FFFF; ymask = 0x0FFFF; yshift = 9; break;
            case 3: xmask = 0x1FFFF; ymask = 0x1FFFF; yshift = 9; break;
        }

        u32 ofxmask, ofymask;
        if (bgcnt & (1<<13))
        {
            ofxmask = 0;
            ofymask = 0;
        }
        else
        {
            ofxmask = ~xmask;
            ofymask = ~ymask;
        }

        tilemapaddr = ((bgcnt & 0x1F00) << 6);

        if (bgcnt & (1<<2))
        {
            // direct color bitmap

            u16 color;

            for (int i = 0; i < 256; i++)
            {
                if (WindowMask[i] & (1<<bgnum))
                {
                    s32 finalX, finalY;
                    if (mosaic)
                    {
                        int im = CurBGXMosaicTable[i];
                        finalX = rotX - (im * rotA);
                        finalY = rotY - (im * rotC);
                    }
                    else
                    {
                        finalX = rotX;
                        finalY = rotY;
                    }

                    if (!(finalX & ofxmask) && !(finalY & ofymask))
                    {
                        color = *(u16*)&bgvram[(tilemapaddr + (((((finalY & ymask) >> 8) << yshift) + ((finalX & xmask) >> 8)) << 1)) & bgvrammask];

                        if (color & 0x8000)
                            DrawPixel(&BGOBJLine[i], color & 0x7FFF, 0x01000000<<bgnum);
                    }
                }

                rotX += rotA;
                rotY += rotC;
            }
        }
        else
        {
            // 256-color bitmap

            if (GPU2D.Num) pal = (u16*)&GPU.Palette[0x400];
            else           pal = (u16*)&GPU.Palette[0];

            u8 color;

            for (int i = 0; i < 256; i++)
            {
                if (WindowMask[i] & (1<<bgnum))
                {
                    s32 finalX, finalY;
                    if (mosaic)
                    {
                        int im = CurBGXMosaicTable[i];
                        finalX = rotX - (im * rotA);
                        finalY = rotY - (im * rotC);
                    }
                    else
                    {
                        finalX = rotX;
                        finalY = rotY;
                    }

                    if (!(finalX & ofxmask) && !(finalY & ofymask))
                    {
                        color = bgvram[(tilemapaddr + (((finalY & ymask) >> 8) << yshift) + ((finalX & xmask) >> 8)) & bgvrammask];

                        if (color)
                            DrawPixel(&BGOBJLine[i], pal[color], 0x01000000<<bgnum);
                    }
                }

                rotX += rotA;
                rotY += rotC;
            }
        }
    }
    else
    {
        // mixed affine/text mode

        u32 coordmask;
        u32 yshift;
        switch ((bgcnt >> 14) & 0x3)
        {
            case 0: coordmask = 0x07800; yshift = 7; break;
            case 1: coordmask = 0x0F800; yshift = 8; break;
            case 2: coordmask = 0x1F800; yshift = 9; break;
            case 3: coordmask = 0x3F800; yshift = 10; break;
        }

        u32 overflowmask;
        if (bgcnt & (1<<13)) overflowmask = 0;
        else                 overflowmask = ~(coordmask | 0x7FF);

        if (GPU2D.Num)
        {
            tilesetaddr = ((bgcnt & 0x003C) << 12);
            tilemapaddr = ((bgcnt & 0x1F00) << 3);

            pal = (u16*)&GPU.Palette[0x400];
        }
        else
        {
            tilesetaddr = ((GPU2D.DispCnt & 0x07000000) >> 8) + ((bgcnt & 0x003C) << 12);
            tilemapaddr = ((GPU2D.DispCnt & 0x38000000) >> 11) + ((bgcnt & 0x1F00) << 3);

            pal = (u16*)&GPU.Palette[0];
        }

        u16 curtile;
        u16* curpal;
        u8 color;

        yshift -= 3;

        for (int i = 0; i < 256; i++)
        {
            if (WindowMask[i] & (1<<bgnum))
            {
                s32 finalX, finalY;
                if (mosaic)
                {
                    int im = CurBGXMosaicTable[i];
                    finalX = rotX - (im * rotA);
                    finalY = rotY - (im * rotC);
                }
                else
                {
                    finalX = rotX;
                    finalY = rotY;
                }

                if ((!((finalX|finalY) & overflowmask)))
                {
                    curtile = *(u16*)&bgvram[(tilemapaddr + (((((finalY & coordmask) >> 11) << yshift) + ((finalX & coordmask) >> 11)) << 1)) & bgvrammask];

                    if (extpal) curpal = GPU2D.GetBGExtPal(bgnum, curtile>>12);
                    else        curpal = pal;

                    // draw pixel
                    u32 tilexoff = (finalX >> 8) & 0x7;
                    u32 tileyoff = (finalY >> 8) & 0x7;

                    if (curtile & (1<<10)) tilexoff = 7-tilexoff;
                    if (curtile & (1<<11)) tileyoff = 7-tileyoff;

                    color = bgvram[(tilesetaddr + ((curtile & 0x03FF) << 6) + (tileyoff << 3) + tilexoff) & bgvrammask];

                    if (color)
                        DrawPixel(&BGOBJLine[i], curpal[color], 0x01000000<<bgnum);
                }
            }

            rotX += rotA;
            rotY += rotC;
        }
    }
}

template<bool mosaic>
void SoftRenderer2D::DrawBG_Large(u32 line) // BG is always BG2
{
    u16 bgcnt = GPU2D.BGCnt[2];

    u16* pal;

    // large BG sizes:
    // 0: 512x1024
    // 1: 1024x512
    // 2: 512x256
    // 3: 512x512
    u32 xmask, ymask;
    u32 yshift;
    switch ((bgcnt >> 14) & 0x3)
    {
        case 0: xmask = 0x1FFFF; ymask = 0x3FFFF; yshift = 9; break;
        case 1: xmask = 0x3FFFF; ymask = 0x1FFFF; yshift = 10; break;
        case 2: xmask = 0x1FFFF; ymask = 0x0FFFF; yshift = 9; break;
        case 3: xmask = 0x1FFFF; ymask = 0x1FFFF; yshift = 9; break;
    }

    u32 ofxmask, ofymask;
    if (bgcnt & (1<<13))
    {
        ofxmask = 0;
        ofymask = 0;
    }
    else
    {
        ofxmask = ~xmask;
        ofymask = ~ymask;
    }

    s16 rotA = GPU2D.BGRotA[0];
    s16 rotC = GPU2D.BGRotC[0];

    s32 rotX = GPU2D.BGXRefInternal[0] + Shift2DX * GPU2D.BGRotA[0];
    s32 rotY = GPU2D.BGYRefInternal[0];

    u8* bgvram;
    u32 bgvrammask;
    GPU2D.GetBGVRAM(bgvram, bgvrammask);

    // 256-color bitmap

    if (GPU2D.Num) pal = (u16*)&GPU.Palette[0x400];
    else           pal = (u16*)&GPU.Palette[0];

    u8 color;

    for (int i = 0; i < 256; i++)
    {
        if (WindowMask[i] & (1<<2))
        {
            s32 finalX, finalY;
            if (mosaic)
            {
                int im = CurBGXMosaicTable[i];
                finalX = rotX - (im * rotA);
                finalY = rotY - (im * rotC);
            }
            else
            {
                finalX = rotX;
                finalY = rotY;
            }

            if (!(finalX & ofxmask) && !(finalY & ofymask))
            {
                color = bgvram[((((finalY & ymask) >> 8) << yshift) + ((finalX & xmask) >> 8)) & bgvrammask];

                if (color)
                    DrawPixel(&BGOBJLine[i], pal[color], 0x01000000<<2);
            }
        }

        rotX += rotA;
        rotY += rotC;
    }
}


void SoftRenderer2D::ApplySpriteMosaicX()
{
    /*
     * apply X mosaic if needed
     * X mosaic for sprites is applied after all sprites are rendered
     *
     * rules:
     * pixels are processed from left to right
     * current pixel value is latched if:
     * - the X mosaic counter is 0
     * - the current pixel doesn't receive sprite mosaic
     * - the current pixel receives sprite mosaic and the previous one didn't, or vice versa
     * - the current BG-relative priority value is lower than the previous one
     */

    u8 mosw = GPU2D.OBJMosaicSize[0];
    if (mosw == 0) return;

    u8 mosx = 0;
    u32 latchcolor;
    for (int i = 0; i < 256; i++)
    {
        u32 curcolor = OBJLine[i];
        bool latch = false;

        if (mosx == 0)
            latch = true;
        else if (!(curcolor & OBJ_Mosaic))
            latch = true;
        else if (!(latchcolor & OBJ_Mosaic))
            latch = true;
        else if ((curcolor & OBJ_BGPrioMask) < (latchcolor & OBJ_BGPrioMask))
            latch = true;

        if (latch)
            latchcolor = curcolor;

        OBJLine[i] = latchcolor;

        if (mosx == mosw)
            mosx = 0;
        else
            mosx++;
    }
}

void SoftRenderer2D::InterleaveSprites(u32 prio)
{
    if (TraceOracle::BGOnlyA && GPU2D.Num == 0) return;   // Addendum 117: engine A picture = BG only (Rush 1 final boss backdrop)
    u32 attrmask = (prio << 16) | OBJ_IsOpaque;
    u16* pal = (u16*)&GPU.Palette[GPU2D.Num ? 0x600 : 0x200];
    u16* extpal = GPU2D.GetOBJExtPal();

    for (u32 i = 0; i < 256; i++)
    {
        if ((OBJLine[i] & OBJ_OpaPrioMask) != attrmask)
            continue;
        if (!(WindowMask[i] & 0x10))
            continue;

        u16 color;
        u32 pixel = OBJLine[i];

        if (pixel & OBJ_DirectColor)
            color = pixel & 0x7FFF;
        else if (pixel & OBJ_StandardPal)
            color = pal[pixel & 0xFF];
        else
            color = extpal[pixel & 0xFFF];

        DrawPixel(&BGOBJLine[i], color, pixel & 0xFF000000);
    }
}

#define DoDrawSprite(type, ...) \
    do \
    { \
        if (iswin) \
        { \
            DrawSprite_##type<true>(__VA_ARGS__); \
        } \
        else \
        { \
            DrawSprite_##type<false>(__VA_ARGS__); \
        } \
    } while (0)

void SoftRenderer2D::DrawSprites(u32 line)
{   // wideworker m142: with TraceOracle::CapNH the line is drawn a second time without HUD-class sprites (what lies under the HUD)
    DrawSprites0(line);
    if (TraceOracle::CapNH && !TraceOracle::HideHudPal && !TraceOracle::NoRender)
    {
        static u32 sl_[256]; static u8 sw_[256]; u32 sn_ = NumSprites;
        memcpy(sl_, OBJLine, sizeof sl_); memcpy(sw_, OBJWindow, sizeof sw_);
        TraceOracle::HideHudPal = true; DrawSprites0(line); TraceOracle::HideHudPal = false;
        memcpy(NHLine, OBJLine, sizeof NHLine);
        memcpy(OBJLine, sl_, sizeof sl_); memcpy(OBJWindow, sw_, sizeof sw_); NumSprites = sn_;
    }
}

void SoftRenderer2D::DrawSprites0(u32 line)
{
    if (TraceOracle::NoRender) return;   // Addendum 117
    // the OBJ buffers don't get updated at all if the 2D engine is disabled
    if (!GPU2D.Enabled)
        return;

    if (GPU2D.Num == 0)
    {
        auto objDirty = GPU.VRAMDirty_AOBJ.DeriveState(GPU.VRAMMap_AOBJ, GPU);
        GPU.MakeVRAMFlat_AOBJCoherent(objDirty);
    }
    else
    {
        auto objDirty = GPU.VRAMDirty_BOBJ.DeriveState(GPU.VRAMMap_BOBJ, GPU);
        GPU.MakeVRAMFlat_BOBJCoherent(objDirty);
    }

    NumSprites = 0;
    memset(OBJLine, 0, sizeof(OBJLine));
    memset(OBJWindow, 0, sizeof(OBJWindow));

    if (!GPU2D.OBJEnable)
        return;

    u16* oam = (u16*)&GPU.OAM[GPU2D.Num ? 0x400 : 0];

    const s32 spritewidth[16] =
    {
        8, 16, 8, 8,
        16, 32, 8, 8,
        32, 32, 16, 8,
        64, 64, 32, 8
    };
    const s32 spriteheight[16] =
    {
        8, 8, 16, 8,
        16, 8, 32, 8,
        32, 16, 32, 8,
        64, 32, 64, 8
    };

    for (int sprnum = 0; sprnum < 128; sprnum++)
    {
        u16* attrib = &oam[sprnum*4];

        u16 sprtype = (attrib[0] >> 8) & 0x3;
        if (sprtype == 2) // disabled
            continue;
        if (TraceOracle::HideHudPal && (TraceOracle::HudAnyPal ? (((attrib[0] >> 10) & 3) != 1 && (attrib[2] >> 12) <= TraceOracle::HudPalMax) : (!(attrib[0] & 0x2000) && (attrib[2] >> 12) == 1)) && ((attrib[2] >> 10) & 3) == 0) continue;   /* SRA: semi-transparent sprites (water) are never HUD (Addendum 76) */   // wideworker (Addendum 63): HUD sprites (palette 1, prio 0) hidden in side workers

        bool iswin = (((attrib[0] >> 10) & 0x3) == 2);

        u32 sizeparam = (attrib[0] >> 14) | ((attrib[1] & 0xC000) >> 12);
        s32 width = spritewidth[sizeparam];
        s32 height = spriteheight[sizeparam];
        s32 boundwidth = width;
        s32 boundheight = height;

        if (sprtype == 3) // double-size rotscale sprite
        {
            boundwidth <<= 1;
            boundheight <<= 1;
        }

        // TODO checkme (128-tall sprite overflow thing)
        s32 ypos = attrib[0] & 0xFF;
        if (((line - ypos) & 0xFF) >= boundheight)
            continue;

        s32 xpos = ((s32)(attrib[1] << 23) >> 23) - (Shift2DObj ? Shift2DX : 0);
        if (xpos <= -boundwidth || xpos >= 256)
            continue;

        if ((attrib[0] & (1<<12)) && (!iswin))
        {
            // adjust Y position for sprite mosaic
            // (sprite mosaic does not apply to OBJ-window sprites)
            // a ypos greater than the sprite height means we underflowed, due to OBJMosaicLine being
            // latched before the sprite's top, so we clamp it to 0
            ypos = (GPU2D.OBJMosaicLine - ypos) & 0xFF;
            if (ypos >= boundheight) ypos = 0;
        }
        else
            ypos = (line - ypos) & 0xFF;

        if (sprtype & 1)
            DoDrawSprite(Rotscale, sprnum, boundwidth, boundheight, width, height, xpos, ypos);
        else
            DoDrawSprite(Normal, sprnum, width, height, xpos, ypos);

        NumSprites++;
    }
}

template<bool window>
void SoftRenderer2D::DrawSpritePixel(int color, u32 pixelattr, s32 xpos)
{
    if (window)
    {
        if (color != -1)
            OBJWindow[xpos] = 1;
    }
    else
    {
        u32 oldpixel = OBJLine[xpos];
        bool oldisopaque = !!(oldpixel & OBJ_IsOpaque);
        bool newisopaque = (color != -1);
        bool priocheck = (pixelattr & OBJ_BGPrioMask) < (oldpixel & OBJ_BGPrioMask);

        if (newisopaque && (!oldisopaque || priocheck))
        {
            OBJLine[xpos] = color | pixelattr;
        }
        else if (!newisopaque && !oldisopaque)
        {
            OBJLine[xpos] &= ~(OBJ_Mosaic | OBJ_BGPrioMask);
            OBJLine[xpos] |= (pixelattr & (OBJ_IsSprite | OBJ_Mosaic | OBJ_BGPrioMask));
        }
    }
}

template<bool window>
void SoftRenderer2D::DrawSprite_Rotscale(u32 num, u32 boundwidth, u32 boundheight, u32 width, u32 height, s32 xpos, s32 ypos)
{
    u16* oam = (u16*)&GPU.OAM[GPU2D.Num ? 0x400 : 0];
    u16* attrib = &oam[num * 4];
    u16* rotparams = &oam[(((attrib[1] >> 9) & 0x1F) * 16) + 3];

    u32 pixelattr = ((attrib[2] & 0x0C00) << 6) | OBJ_IsSprite | OBJ_IsOpaque;
    u32 tilenum = attrib[2] & 0x03FF;
    u32 spritemode = window ? 0 : ((attrib[0] >> 10) & 0x3);

    u32 ytilefactor;

    u8* objvram;
    u32 objvrammask;
    GPU2D.GetOBJVRAM(objvram, objvrammask);

    s32 centerX = boundwidth >> 1;
    s32 centerY = boundheight >> 1;

    if ((attrib[0] & (1<<12)) && !window)
    {
        // apply Y mosaic
        pixelattr |= OBJ_Mosaic;
    }

    u32 xoff;
    if (xpos >= 0)
    {
        xoff = 0;
        if ((xpos+boundwidth) > 256)
            boundwidth = 256-xpos;
    }
    else
    {
        xoff = -xpos;
        xpos = 0;
    }

    s16 rotA = (s16)rotparams[0];
    s16 rotB = (s16)rotparams[4];
    s16 rotC = (s16)rotparams[8];
    s16 rotD = (s16)rotparams[12];

    s32 rotX = ((xoff-centerX) * rotA) + ((ypos-centerY) * rotB) + (width << 7);
    s32 rotY = ((xoff-centerX) * rotC) + ((ypos-centerY) * rotD) + (height << 7);

    width <<= 8;
    height <<= 8;

    u16 color = 0; // transparent in all cases

    if (spritemode == 3)
    {
        u32 alpha = attrib[2] >> 12;
        if (!alpha) return;
        alpha++;

        pixelattr |= (0xC0000000 | (alpha << 24));

        u32 pixelsaddr;
        if (GPU2D.DispCnt & 0x40)
        {
            if (GPU2D.DispCnt & 0x20)
            {
                // 'reserved'
                // draws nothing

                return;
            }
            else
            {
                pixelsaddr = tilenum << (7 + ((GPU2D.DispCnt >> 22) & 0x1));
                ytilefactor = ((width >> 8) * 2);
            }
        }
        else
        {
            if (GPU2D.DispCnt & 0x20)
            {
                pixelsaddr = ((tilenum & 0x01F) << 4) + ((tilenum & 0x3E0) << 7);
                ytilefactor = (256 * 2);
            }
            else
            {
                pixelsaddr = ((tilenum & 0x00F) << 4) + ((tilenum & 0x3F0) << 7);
                ytilefactor = (128 * 2);
            }
        }

        for (; xoff < boundwidth;)
        {
            if ((u32)rotX < width && (u32)rotY < height)
            {
                color = *(u16*)&objvram[(pixelsaddr + ((rotY >> 8) * ytilefactor) + ((rotX >> 8) << 1)) & objvrammask];

                DrawSpritePixel<window>((color&0x8000) ? color : -1, pixelattr, xpos);
            }

            rotX += rotA;
            rotY += rotC;
            xoff++;
            xpos++;
        }
    }
    else
    {
        u32 pixelsaddr = tilenum;
        if (GPU2D.DispCnt & (1<<4))
        {
            pixelsaddr <<= ((GPU2D.DispCnt >> 20) & 0x3);
            ytilefactor = (width >> 11) << ((attrib[0] & 0x2000) ? 1:0);
        }
        else
        {
            ytilefactor = 0x20;
        }

        if (spritemode == 1) pixelattr |= 0x80000000;
        else                 pixelattr |= 0x10000000;

        ytilefactor <<= 5;
        pixelsaddr <<= 5;

        if (attrib[0] & (1<<13))
        {
            // 256-color

            if (!window)
            {
                if (!(GPU2D.DispCnt & (1<<31)))
                    pixelattr |= OBJ_StandardPal;
                else
                    pixelattr |= ((attrib[2] & 0xF000) >> 4);
            }

            for (; xoff < boundwidth;)
            {
                if ((u32)rotX < width && (u32)rotY < height)
                {
                    color = objvram[(pixelsaddr + ((rotY>>11)*ytilefactor) + ((rotY&0x700)>>5) + ((rotX>>11)*64) + ((rotX&0x700)>>8)) & objvrammask];

                    DrawSpritePixel<window>(color ? color : -1, pixelattr, xpos);
                }

                rotX += rotA;
                rotY += rotC;
                xoff++;
                xpos++;
            }
        }
        else
        {
            // 16-color
            if (!window)
            {
                pixelattr |= OBJ_StandardPal;
                pixelattr |= ((attrib[2] & 0xF000) >> 8);
            }

            for (; xoff < boundwidth;)
            {
                if ((u32)rotX < width && (u32)rotY < height)
                {
                    color = objvram[(pixelsaddr + ((rotY>>11)*ytilefactor) + ((rotY&0x700)>>6) + ((rotX>>11)*32) + ((rotX&0x700)>>9)) & objvrammask];
                    if (rotX & 0x100)
                        color >>= 4;
                    else
                        color &= 0x0F;

                    DrawSpritePixel<window>(color ? color : -1, pixelattr, xpos);
                }

                rotX += rotA;
                rotY += rotC;
                xoff++;
                xpos++;
            }
        }
    }
}

template<bool window>
void SoftRenderer2D::DrawSprite_Normal(u32 num, u32 width, u32 height, s32 xpos, s32 ypos)
{
    u16* oam = (u16*)&GPU.OAM[GPU2D.Num ? 0x400 : 0];
    u16* attrib = &oam[num * 4];

    u32 pixelattr = ((attrib[2] & 0x0C00) << 6) | OBJ_IsSprite | OBJ_IsOpaque;
    u32 tilenum = attrib[2] & 0x03FF;
    u32 spritemode = window ? 0 : ((attrib[0] >> 10) & 0x3);

    u32 wmask = width - 8; // really ((width - 1) & ~0x7)

    if ((attrib[0] & (1<<12)) && !window)
    {
        // apply Y mosaic
        pixelattr |= OBJ_Mosaic;
    }

    u8* objvram;
    u32 objvrammask;
    GPU2D.GetOBJVRAM(objvram, objvrammask);

    // yflip
    if (attrib[1] & (1<<13))
        ypos = height-1 - ypos;

    u32 xoff;
    u32 xend = width;
    if (xpos >= 0)
    {
        xoff = 0;
        if ((xpos+xend) > 256)
            xend = 256-xpos;
    }
    else
    {
        xoff = -xpos;
        xpos = 0;
    }

    u16 color = 0; // transparent in all cases

    if (spritemode == 3)
    {
        // bitmap sprite

        u32 alpha = attrib[2] >> 12;
        if (!alpha) return;
        alpha++;

        pixelattr |= (0xC0000000 | (alpha << 24));

        u32 pixelsaddr = tilenum;
        if (GPU2D.DispCnt & 0x40)
        {
            if (GPU2D.DispCnt & 0x20)
            {
                // 'reserved'
                // draws nothing

                return;
            }
            else
            {
                pixelsaddr <<= (7 + ((GPU2D.DispCnt >> 22) & 0x1));
                pixelsaddr += (ypos * width * 2);
            }
        }
        else
        {
            if (GPU2D.DispCnt & 0x20)
            {
                pixelsaddr = ((tilenum & 0x01F) << 4) + ((tilenum & 0x3E0) << 7);
                pixelsaddr += (ypos * 256 * 2);
            }
            else
            {
                pixelsaddr = ((tilenum & 0x00F) << 4) + ((tilenum & 0x3F0) << 7);
                pixelsaddr += (ypos * 128 * 2);
            }
        }

        s32 pixelstride;

        if (attrib[1] & (1<<12)) // xflip
        {
            pixelsaddr += ((width-1) << 1);
            pixelsaddr -= (xoff << 1);
            pixelstride = -2;
        }
        else
        {
            pixelsaddr += (xoff << 1);
            pixelstride = 2;
        }

        for (; xoff < xend;)
        {
            color = *(u16*)&objvram[pixelsaddr & objvrammask];

            pixelsaddr += pixelstride;

            DrawSpritePixel<window>((color&0x8000) ? color : -1, pixelattr, xpos);

            xoff++;
            xpos++;
        }
    }
    else
    {
        u32 pixelsaddr = tilenum;
        if (GPU2D.DispCnt & (1<<4))
        {
            pixelsaddr <<= ((GPU2D.DispCnt >> 20) & 0x3);
            pixelsaddr += ((ypos >> 3) * (width >> 3)) << ((attrib[0] & 0x2000) ? 1:0);
        }
        else
        {
            pixelsaddr += ((ypos >> 3) * 0x20);
        }

        if (spritemode == 1) pixelattr |= 0x80000000;
        else                 pixelattr |= 0x10000000;

        if (attrib[0] & (1<<13))
        {
            // 256-color
            pixelsaddr <<= 5;
            pixelsaddr += ((ypos & 0x7) << 3);
            s32 pixelstride;

            if (!window)
            {
                if (!(GPU2D.DispCnt & (1<<31)))
                    pixelattr |= OBJ_StandardPal;
                else
                    pixelattr |= ((attrib[2] & 0xF000) >> 4);
            }

            if (attrib[1] & (1<<12)) // xflip
            {
                pixelsaddr += (((width-1) & wmask) << 3);
                pixelsaddr += ((width-1) & 0x7);
                pixelsaddr -= ((xoff & wmask) << 3);
                pixelsaddr -= (xoff & 0x7);
                pixelstride = -1;
            }
            else
            {
                pixelsaddr += ((xoff & wmask) << 3);
                pixelsaddr += (xoff & 0x7);
                pixelstride = 1;
            }

            for (; xoff < xend;)
            {
                color = objvram[pixelsaddr & objvrammask];

                pixelsaddr += pixelstride;

                DrawSpritePixel<window>(color ? color : -1, pixelattr, xpos);

                xoff++;
                xpos++;
                if (!(xoff & 0x7)) pixelsaddr += (56 * pixelstride);
            }
        }
        else
        {
            // 16-color
            pixelsaddr <<= 5;
            pixelsaddr += ((ypos & 0x7) << 2);
            s32 pixelstride;

            if (!window)
            {
                pixelattr |= OBJ_StandardPal;
                pixelattr |= ((attrib[2] & 0xF000) >> 8);
            }

            // TODO: optimize VRAM access!!
            // TODO: do xflip better? the 'two pixels per byte' thing makes it a bit shitty

            if (attrib[1] & (1<<12)) // xflip
            {
                pixelsaddr += (((width-1) & wmask) << 2);
                pixelsaddr += (((width-1) & 0x7) >> 1);
                pixelsaddr -= ((xoff & wmask) << 2);
                pixelsaddr -= ((xoff & 0x7) >> 1);
                pixelstride = -1;
            }
            else
            {
                pixelsaddr += ((xoff & wmask) << 2);
                pixelsaddr += ((xoff & 0x7) >> 1);
                pixelstride = 1;
            }

            for (; xoff < xend;)
            {
                if (attrib[1] & (1<<12))
                {
                    if (xoff & 0x1) { color = objvram[pixelsaddr & objvrammask] & 0x0F; pixelsaddr--; }
                    else              color = objvram[pixelsaddr & objvrammask] >> 4;
                }
                else
                {
                    if (xoff & 0x1) { color = objvram[pixelsaddr & objvrammask] >> 4; pixelsaddr++; }
                    else              color = objvram[pixelsaddr & objvrammask] & 0x0F;
                }

                DrawSpritePixel<window>(color ? color : -1, pixelattr, xpos);

                xoff++;
                xpos++;
                if (!(xoff & 0x7)) pixelsaddr += ((attrib[1] & 0x1000) ? -28 : 28);
            }
        }
    }
}

}


namespace melonDS
{
// ---------------------------------------------------------------- m294 (wideworker): Colors screens at art width
// Colors draws a 340-column world into 256 screen columns (affine BGs and sprites with pa = 340). Here a squeezed line is drawn again in two
// passes of 256 columns (art columns 0-255, 256-339) with the squeeze taken out: affine BGs and sprite matrices get pa, pc * 256/340 and the
// reference point of the pass; affine sprites keep their centre at its art place (double-size boxes, so the wider sprite is not clipped);
// plain sprites keep their 1:1 layout around the centre of each touching group (UI text); text BGs are drawn 1:1, centred (art columns 42-297).
bool SoftRenderer2D::ArtSqueezed()
{
    const u32 dc_ = GPU2D.DispCnt; const int md_ = dc_ & 7;
    for (int b_ = 0; b_ < 2; b_++) { const bool aff_ = (b_ == 0) ? (md_ >= 2 && md_ <= 5) : (md_ >= 1 && md_ <= 5); if (aff_ && (dc_ & (0x400u << b_)) && GPU2D.BGRotA[b_] == 340) return true; }
    if (!(dc_ & 0x1000)) return false;
    const u8* oam_ = &GPU.OAM[GPU2D.Num ? 0x400 : 0]; int n340_ = 0, naff_ = 0;
    for (int k_ = 0; k_ < 128; k_++) { const u16 a0_ = *(const u16*)(oam_ + k_ * 8); if ((a0_ & 0x300) == 0x200 || !(a0_ & 0x100)) continue; naff_++; const u16 a1_ = *(const u16*)(oam_ + k_ * 8 + 2); const int g_ = (a1_ >> 9) & 31; if (*(const s16*)(oam_ + g_ * 32 + 6) == 340) n340_++; }
    return n340_ >= 3 && n340_ * 2 >= naff_;
}

void SoftRenderer2D::ArtScanline(u32 line, int k)
{
    static const s32 SW[16] = {8, 16, 8, 8, 16, 32, 8, 8, 32, 32, 16, 8, 64, 64, 32, 8}, SH[16] = {8, 8, 16, 8, 16, 8, 32, 8, 32, 16, 32, 8, 64, 32, 64, 8};
    u8* oamp_ = &GPU.OAM[GPU2D.Num ? 0x400 : 0];
    // the modified OAM for this pass (cached while the OAM is unchanged)
    static u8 cacheSrc_[2][1024]; static u8 cacheOut_[2][3][1024]; static bool cacheOk_[2][3] = {{false, false, false}, {false, false, false}}; static int cacheW_[2] = {0, 0};
    const int e_ = GPU2D.Num; const int AW_ = TraceOracle::ArtW, EX_ = (AW_ - TraceOracle::ArtWW) / 2, MG_ = (AW_ - 256) / 2; const double WW_ = TraceOracle::ArtWW;   /* m316: the ROM's own stage scale: 256 = original game, 340 = zoom-out patch */   // m308: wide arenas: the world centred (EX_ more art columns each side)
    if (memcmp(cacheSrc_[e_], oamp_, 1024) != 0 || cacheW_[e_] != AW_) { memcpy(cacheSrc_[e_], oamp_, 1024); cacheW_[e_] = AW_; cacheOk_[e_][0] = cacheOk_[e_][1] = cacheOk_[e_][2] = false; }
    if (!cacheOk_[e_][k]) {
        u8* o_ = cacheOut_[e_][k]; memcpy(o_, oamp_, 1024); u16* w_ = (u16*)o_;
        // plain sprites: groups of touching boxes (screen px)
        int idx_[128], n_ = 0; s32 x0_[128], y0_[128], x1_[128], y1_[128]; int par_[128];
        for (int s_ = 0; s_ < 128; s_++) { const u16 a0 = w_[s_ * 4], a1 = w_[s_ * 4 + 1]; if ((a0 & 0x300) != 0) continue; const u32 sz = (a0 >> 14) | ((a1 & 0xC000) >> 12);
            s32 x = (s32)(a1 << 23) >> 23, y = a0 & 0xFF; if (y >= 192) y -= 256; idx_[n_] = s_; x0_[n_] = x; y0_[n_] = y; x1_[n_] = x + SW[sz]; y1_[n_] = y + SH[sz]; par_[n_] = n_; n_++; }
        auto fnd_ = [&](int i) { while (par_[i] != i) { par_[i] = par_[par_[i]]; i = par_[i]; } return i; };
        for (int i = 0; i < n_; i++) for (int j = i + 1; j < n_; j++)
            if (EX_ > 0 && (y1_[i] <= 18 && x0_[i] >= 168) != (y1_[j] <= 18 && x0_[j] >= 168)) continue; else   // m316 (Aquarium Park boss: the 'Down + B' hint touches the clock and took it along): the arena clock is a group of its own
            if (x0_[i] <= x1_[j] + 2 && x0_[j] <= x1_[i] + 2 && y0_[i] <= y1_[j] + 2 && y0_[j] <= y1_[i] + 2) { int a = fnd_(i), b = fnd_(j); if (a != b) par_[a] = b; }
        s32 gx0_[128], gx1_[128]; for (int i = 0; i < n_; i++) { gx0_[i] = 1 << 20; gx1_[i] = -(1 << 20); }
        for (int i = 0; i < n_; i++) { int r = fnd_(i); gx0_[r] = std::min(gx0_[r], x0_[i]); gx1_[r] = std::max(gx1_[r], x1_[i]); }
        // m308: wide arenas - the HUD goes to the wide view's edges: groups of priority-0 sprites inside the DS HUD bands, joined into
        // clusters (vertical overlap, horizontal gap <= 24 px: the Eggman icon with its bar, a row of Wisp icons), move by -EX_ when the
        // cluster starts in the left 64 columns, else +EX_. Everything else keeps its world place (centre). SR_WIDEBOSS_HUDSTAY=1: no move.
        s32 hsh_[128]; for (int i = 0; i < n_; i++) hsh_[i] = 0; s32 hshA_[128]; for (int i = 0; i < 128; i++) hshA_[i] = 0;
        static const bool hst_ = getenv("SR_WIDEBOSS_HUDSTAY") != nullptr;
        if (EX_ > 0 && !hst_) {
            // items: plain-sprite groups (by root) and affine sprites (visible box: centre +- the squeezed width / height); HUD item = all its
            // sprites priority 0, inside the DS HUD bands
            struct It { s32 x0, y0, x1, y1; bool hud; int plainRoot, aff; }; It it_[256]; int ni_ = 0; int itOfRoot_[128];
            for (int i = 0; i < n_; i++) itOfRoot_[i] = -1;
            for (int i = 0; i < n_; i++) { const int r = fnd_(i); if (itOfRoot_[r] < 0) { itOfRoot_[r] = ni_; it_[ni_++] = It{1 << 20, 1 << 20, -(1 << 20), -(1 << 20), true, r, -1}; }
                It& t = it_[itOfRoot_[r]]; t.x0 = std::min(t.x0, x0_[i]); t.y0 = std::min(t.y0, y0_[i]); t.x1 = std::max(t.x1, x1_[i]); t.y1 = std::max(t.y1, y1_[i]); if (((w_[idx_[i] * 4 + 2] >> 10) & 3) != 0) t.hud = false; }
            for (int s_ = 0; s_ < 128; s_++) { const u16 a0 = w_[s_ * 4], a1 = w_[s_ * 4 + 1], a2 = w_[s_ * 4 + 2]; if ((a0 & 0x300) == 0x200 || !(a0 & 0x100)) continue; const u32 sz = (a0 >> 14) | ((a1 & 0xC000) >> 12);
                const s32 w = SW[sz], h = SH[sz]; const bool dbl = (a0 & 0x200) != 0; const s32 bw = dbl ? 2 * w : w, bh = dbl ? 2 * h : h; s32 x = (s32)(a1 << 23) >> 23, y = a0 & 0xFF; if (y >= 192) y -= 256;
                const s32 cx = x + bw / 2, cy = y + bh / 2, hw = std::max(1, (w * 256 / TraceOracle::ArtWW) / 2), hh = h / 2;
                it_[ni_++] = It{cx - hw, cy - hh, cx + hw, cy + hh, ((a2 >> 10) & 3) == 0, -1, s_}; }
            bool isH_[256]; for (int q = 0; q < ni_; q++) isH_[q] = it_[q].hud && ((it_[q].y1 <= 30 && (it_[q].x1 <= 64 || it_[q].x0 >= 168)) || it_[q].y0 >= 156 || it_[q].x1 <= 64 || it_[q].x0 >= 196);
            int cl_[256]; for (int q = 0; q < ni_; q++) cl_[q] = q;
            auto cf_ = [&](int q) { while (cl_[q] != q) { cl_[q] = cl_[cl_[q]]; q = cl_[q]; } return q; };
            for (int q = 0; q < ni_; q++) if (isH_[q]) for (int u = q + 1; u < ni_; u++) if (isH_[u])
                if (it_[q].y0 <= it_[u].y1 + 2 && it_[u].y0 <= it_[q].y1 + 2 && it_[q].x0 <= it_[u].x1 + 24 && it_[u].x0 <= it_[q].x1 + 24) { int a = cf_(q), b = cf_(u); if (a != b) cl_[a] = b; }
            s32 cx0_[256]; for (int q = 0; q < ni_; q++) cx0_[q] = 1 << 20;
            for (int q = 0; q < ni_; q++) if (isH_[q]) { int c = cf_(q); cx0_[c] = std::min(cx0_[c], it_[q].x0); }
            for (int q = 0; q < ni_; q++) if (isH_[q]) { const s32 d = cx0_[cf_(q)] < 64 ? -EX_ : EX_; if (it_[q].aff >= 0) hshA_[it_[q].aff] = d; else for (int i = 0; i < n_; i++) if (fnd_(i) == it_[q].plainRoot) hsh_[i] = d; }
            { static const bool hl_ = getenv("SR_WBHUDLOG") != nullptr; static int hc_ = 0; if (hl_ && k == 0 && (++hc_ % 50) == 0) for (int q = 0; q < ni_; q++) fprintf(stderr, "WBHUD e%d it %d aff %d box %d,%d-%d,%d hud %d isH %d sh %d\n", e_, q, it_[q].aff, it_[q].x0, it_[q].y0, it_[q].x1, it_[q].y1, (int)it_[q].hud, (int)isH_[q], isH_[q] ? (cx0_[cf_(q)] < 64 ? -EX_ : EX_) : 0); }
        }
        for (int i = 0; i < n_; i++) { int r = fnd_(i); const double gc = (gx0_[r] + gx1_[r]) / 2.0; const s32 nx = TraceOracle::ArtPlainDS ? (x0_[i] + MG_ - 256 * k) : ((s32)std::lround(gc * WW_ / 256.0 + (x0_[i] - gc)) + EX_ + hsh_[i] - 256 * k);   /* m310: ArtPlainDS - menus: plain sprites (UI) exactly at their DS column (text BGs are 1:1 at MG too) */
            u16& a0 = w_[idx_[i] * 4]; u16& a1 = w_[idx_[i] * 4 + 1]; if (nx < -256 || nx > 255) { a0 = (a0 & ~0x300) | 0x200; continue; } a1 = (a1 & ~0x1FF) | (u16)(nx & 0x1FF); }
        // affine sprites: centre at its art place, double-size box
        for (int s_ = 0; s_ < 128; s_++) { u16& a0 = w_[s_ * 4]; u16& a1 = w_[s_ * 4 + 1]; if ((a0 & 0x300) == 0x200 || !(a0 & 0x100)) continue; const u32 sz = (a0 >> 14) | ((a1 & 0xC000) >> 12);
            const s32 w = SW[sz], h = SH[sz]; const bool dbl = (a0 & 0x200) != 0; const s32 bw = dbl ? 2 * w : w; s32 x = (s32)(a1 << 23) >> 23, y = a0 & 0xFF; if (y >= 192) y -= 256;
            const double cx = x + bw / 2.0; const s32 cxa = (s32)std::lround(cx * WW_ / 256.0) + EX_ + hshA_[s_] - 256 * k;
            if (!dbl) { a0 |= 0x200; y -= h / 2; }
            const s32 nx = cxa - w;   // double-size box: 2w wide
            if (nx < -256 || nx > 255 || y < -128) { a0 = (a0 & ~0x300) | 0x200; continue; }
            a1 = (a1 & ~0x1FF) | (u16)(nx & 0x1FF); a0 = (a0 & ~0xFF) | (u16)(y & 0xFF); }
        for (int g_ = 0; g_ < 32; g_++) { s16* pa = (s16*)&w_[g_ * 16 + 3]; s16* pc = (s16*)&w_[g_ * 16 + 11]; *pa = (s16)std::lround(*pa * 256.0 / WW_); *pc = (s16)std::lround(*pc * 256.0 / WW_); }
        cacheOk_[e_][k] = true;
    }
    // save
    static u8 oamBak_[1024]; memcpy(oamBak_, oamp_, 1024);
    s16 ra_[2] = {GPU2D.BGRotA[0], GPU2D.BGRotA[1]}, rc_[2] = {GPU2D.BGRotC[0], GPU2D.BGRotC[1]}; s32 xr_[2] = {GPU2D.BGXRefInternal[0], GPU2D.BGXRefInternal[1]}, yr_[2] = {GPU2D.BGYRefInternal[0], GPU2D.BGYRefInternal[1]};
    u16 xp_[4]; for (int b = 0; b < 4; b++) xp_[b] = GPU2D.BGXPos[b];
    static u32 objl_[256]; static u8 objw_[256]; memcpy(objl_, OBJLine, sizeof objl_); memcpy(objw_, OBJWindow, sizeof objw_); const u32 ns_ = NumSprites;
    // modify
    memcpy(oamp_, cacheOut_[e_][k], 1024);
    for (int b = 0; b < 2; b++) {
        GPU2D.BGRotA[b] = (s16)std::lround(ra_[b] * 256.0 / WW_); GPU2D.BGRotC[b] = (s16)std::lround(rc_[b] * 256.0 / WW_);
        GPU2D.BGXRefInternal[b] = xr_[b] + (s32)std::lround((256.0 * k - EX_) * ra_[b] * 256.0 / WW_); GPU2D.BGYRefInternal[b] = yr_[b] + (s32)std::lround((256.0 * k - EX_) * rc_[b] * 256.0 / WW_); }
    for (int b = 0; b < 4; b++) GPU2D.BGXPos[b] = (u16)(xp_[b] + 256 * k - MG_);
    TraceOracle::ArtPassOn = true; TraceOracle::ArtPassK = k;
    const bool hh_ = TraceOracle::HideHudPal; TraceOracle::HideHudPal = false;
    DrawSprites0(line);
    DrawScanline(line);
    TraceOracle::HideHudPal = hh_; TraceOracle::ArtPassOn = false;
    // restore
    memcpy(oamp_, oamBak_, 1024);
    for (int b = 0; b < 2; b++) { GPU2D.BGRotA[b] = ra_[b]; GPU2D.BGRotC[b] = rc_[b]; GPU2D.BGXRefInternal[b] = xr_[b]; GPU2D.BGYRefInternal[b] = yr_[b]; }
    for (int b = 0; b < 4; b++) GPU2D.BGXPos[b] = xp_[b];
    memcpy(OBJLine, objl_, sizeof objl_); memcpy(OBJWindow, objw_, sizeof objw_); NumSprites = ns_;
}
}
