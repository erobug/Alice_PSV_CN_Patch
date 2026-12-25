"""Parameterized batch programmatic redraw for TGA_EVENT_SELECT (23 JP images + 13 verbatim copies).

Follows the user-accepted Round 1 standard strictly (Python + Pillow only, NO generative AI):
- map_btn01-04: 方正兰亭圆_GBK_中粗, fixed 29px;
    top: dark olive-brown fill + warm white outline + subtle cream halo;
    bot: coral-pink -> deep crimson vertical gradient fill + pure white rounded outline + soft pink glow;
    parchment ribbon texture restored via safe-band Laplace SOR inpainting + top->bottom interior copy.
- sel (19 JP cards): 方正粗圆_GBK, uniform fixed 21px, gap=2px;
    dark fill (top: 54,46,46; bot: 76,12,20) + pure white rounded outside stroke (~1.9px);
    cleaning & text compositing strictly clipped to inner rounded-rect safe mask (0 border pixels altered).
- Verbatim copy (byte-for-byte PNG & TGA): map_btn01-04_mask, sel05-12 (English), sel_kidoku.

Does NOT modify originals, DB, or TGA.QPK, and does NOT install to the game.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import struct
from collections import deque
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# Image fonts are supplied at runtime from font_config.json ("img_map", "img_sel").
FONT_MAP = None
FONT_SEL = None

# --- Fixed Round 1 parameters ---
MAP_FONT_SIZE = 29
MAP_CENTER_TOP = (158.0, 40.0)
MAP_CENTER_BOT = (158.0, 144.0)

SEL_FONT_SIZE = 21
SEL_LINE_GAP = 2
SEL_CENTER_TOP = (116.5, 200.5)
SEL_CENTER_BOT = (116.5, 455.5)
SEL_FILL_TOP = (54, 46, 46)
SEL_FILL_BOT = (76, 12, 20)

SUPERSAMPLE = 4

# (asset_name, source_jp, lines_cn, note)
JP_ITEMS: list[tuple[str, str, list[str], str]] = [
    ("map_btn01", "ハートの城", ["红心城"], "地图按钮（上/下双状态）"),
    ("map_btn02", "帽子屋屋敷", ["帽子屋宅邸"], "地图按钮（上/下双状态）"),
    ("map_btn03", "遊園地", ["游乐园"], "地图按钮（上/下双状态）"),
    ("map_btn04", "時計塔", ["时钟塔"], "地图按钮（上/下双状态）"),
    ("sel01", "ハートの城", ["红心城"], "地点选择卡"),
    ("sel02", "帽子屋屋敷", ["帽子屋宅邸"], "地点选择卡"),
    ("sel03", "遊園地", ["游乐园"], "地点选择卡"),
    ("sel13", "ペーターに会いに行く", ["去见彼得"], "选项卡"),
    ("sel14", "ユリウスに会いに行く", ["去见尤利乌斯"], "选项卡"),
    ("sel15", "ペーターを止める", ["阻止彼得"], "选项卡"),
    ("sel16", "エースを止める", ["阻止艾斯"], "选项卡"),
    ("sel17", "ゴーランドの演奏を聴きたい", ["想听", "戈兰德的演奏"], "选项卡（两行）"),
    ("sel18", "ボリスに従う", ["跟随鲍里斯"], "选项卡"),
    ("sel27", "泣き真似をする", ["假装哭"], "选项卡"),
    ("sel28", "更に溜め息をつく", ["再叹一口气"], "选项卡"),
    ("sel29", "分かった", ["明白了"], "选项卡"),
    ("sel30", "ちょっと待って", ["等一下"], "选项卡"),
    ("sel39", "喜んで", ["乐意"], "选项卡"),
    ("sel40", "戸惑う", ["困惑"], "选项卡"),
    ("sel47", "呆れる", ["无语"], "选项卡"),
    ("sel48", "照れる", ["害羞"], "选项卡"),
    ("sel51", "疑問に思う", ["感到疑惑"], "选项卡"),
    ("sel52", "怒る", ["生气"], "选项卡"),
]

JP_MAP = {name: (jp, lines, note) for name, jp, lines, note in JP_ITEMS}
VERBATIM_STEMS = [
    "map_btn01_mask", "map_btn02_mask", "map_btn03_mask", "map_btn04_mask",
    "sel05", "sel06", "sel07", "sel08", "sel09", "sel10", "sel11", "sel12",
    "sel_kidoku",
]


def check_glyphs(font_path: str, text: str) -> None:
    f = ImageFont.truetype(font_path, 32)
    seen = set()
    for ch in text:
        if ch in seen or ch.isspace():
            continue
        seen.add(ch)
        im = Image.new("L", (48, 48), 0)
        ImageDraw.Draw(im).text((24, 24), ch, font=f, fill=255, anchor="mm")
        if im.getbbox() is None:
            raise RuntimeError(f"Missing glyph {ch!r} in {font_path}")


def dilate_bool(mask: list[list[bool]], radius: int) -> list[list[bool]]:
    h, w = len(mask), len(mask[0])
    img = Image.new("L", (w, h), 0)
    px = img.load()
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if row[x]:
                px[x, y] = 255
    img = img.filter(ImageFilter.MaxFilter(2 * radius + 1))
    px = img.load()
    return [[px[x, y] > 127 for x in range(w)] for y in range(h)]


def erode_bool(mask: list[list[bool]], radius: int) -> list[list[bool]]:
    h, w = len(mask), len(mask[0])
    img = Image.new("L", (w, h), 0)
    px = img.load()
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if row[x]:
                px[x, y] = 255
    img = img.filter(ImageFilter.MinFilter(2 * radius + 1))
    px = img.load()
    return [[px[x, y] > 127 for x in range(w)] for y in range(h)]


def close_and_fill_holes(mask: list[list[bool]], close_r: int = 3) -> list[list[bool]]:
    h, w = len(mask), len(mask[0])
    closed = erode_bool(dilate_bool(mask, close_r), close_r)
    ext = [[False] * w for _ in range(h)]
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not closed[y][x] and not ext[y][x]:
                ext[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not closed[y][x] and not ext[y][x]:
                ext[y][x] = True
                q.append((x, y))
    while q:
        x, y = q.popleft()
        if x > 0 and not closed[y][x - 1] and not ext[y][x - 1]:
            ext[y][x - 1] = True; q.append((x - 1, y))
        if x < w - 1 and not closed[y][x + 1] and not ext[y][x + 1]:
            ext[y][x + 1] = True; q.append((x + 1, y))
        if y > 0 and not closed[y - 1][x] and not ext[y - 1][x]:
            ext[y - 1][x] = True; q.append((x, y - 1))
        if y < h - 1 and not closed[y + 1][x] and not ext[y + 1][x]:
            ext[y + 1][x] = True; q.append((x, y + 1))
    return [[not ext[y][x] for x in range(w)] for y in range(h)]


def circular_dilate_alpha(alpha_im: Image.Image, radius_px: float) -> Image.Image:
    r = int(round(radius_px))
    if r <= 0:
        return alpha_im.copy()
    w, h = alpha_im.size
    out = Image.new("L", (w, h), 0)
    bbox = alpha_im.getbbox()
    if bbox is None:
        return out
    pad = r + 2
    x0, y0 = max(0, bbox[0] - pad), max(0, bbox[1] - pad)
    x1, y1 = min(w, bbox[2] + pad), min(h, bbox[3] + pad)
    crop = alpha_im.crop((x0, y0, x1, y1))
    cw, ch = crop.size
    dil = crop.copy()
    r2 = (radius_px + 0.15) ** 2
    inner_r2 = (max(0.0, radius_px - 2.0)) ** 2
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            d2 = dx * dx + dy * dy
            if d2 <= r2 and (dx or dy):
                if d2 >= inner_r2 or (dx % 2 == 0 and dy % 2 == 0):
                    shifted = ImageChops.offset(crop, dx, dy)
                    if dx > 0: shifted.paste(0, (0, 0, dx, ch))
                    elif dx < 0: shifted.paste(0, (cw + dx, 0, cw, ch))
                    if dy > 0: shifted.paste(0, (0, 0, cw, dy))
                    elif dy < 0: shifted.paste(0, (0, ch + dy, cw, ch))
                    dil = ImageChops.lighter(dil, shifted)
    if radius_px >= 2:
        dil = dil.filter(ImageFilter.GaussianBlur(0.5))
    out.paste(dil, (x0, y0))
    return out


def laplace_inpaint_rgb(im: Image.Image, mask: list[list[bool]], iters: int = 700, x_range=None, y_range=None) -> Image.Image:
    out = im.copy()
    w, h = out.size
    px = out.load()
    x0, x1 = x_range if x_range else (0, w)
    y0, y1 = y_range if y_range else (0, h)
    rw, rh = x1 - x0, y1 - y0
    R = [[float(px[x0 + x, y0 + y][0]) for x in range(rw)] for y in range(rh)]
    G = [[float(px[x0 + x, y0 + y][1]) for x in range(rw)] for y in range(rh)]
    B = [[float(px[x0 + x, y0 + y][2]) for x in range(rw)] for y in range(rh)]
    M = [[mask[y0 + y][x0 + x] for x in range(rw)] for y in range(rh)]

    sr_seed = sg_seed = sb_seed = 0.0
    n_seed = 0
    for y in range(rh):
        for x in range(rw):
            if not M[y][x]:
                sr_seed += R[y][x]; sg_seed += G[y][x]; sb_seed += B[y][x]; n_seed += 1
    if n_seed:
        sr_seed /= n_seed; sg_seed /= n_seed; sb_seed /= n_seed

    masked_coords = []
    for y in range(rh):
        row_m = M[y]
        if not any(row_m):
            continue
        known_xs = [x for x in range(rw) if not row_m[x]]
        for x in range(rw):
            if not row_m[x]:
                continue
            masked_coords.append((x, y))
            if not known_xs:
                R[y][x], G[y][x], B[y][x] = sr_seed, sg_seed, sb_seed
                continue
            lx = rx = None
            for kx in known_xs:
                if kx < x: lx = kx
                elif kx > x: rx = kx; break
            if lx is not None and rx is not None:
                t = (x - lx) / (rx - lx)
                R[y][x] = R[y][lx] * (1.0 - t) + R[y][rx] * t
                G[y][x] = G[y][lx] * (1.0 - t) + G[y][rx] * t
                B[y][x] = B[y][lx] * (1.0 - t) + B[y][rx] * t
            elif lx is not None:
                R[y][x], G[y][x], B[y][x] = R[y][lx], G[y][lx], B[y][lx]
            else:
                R[y][x], G[y][x], B[y][x] = R[y][rx], G[y][rx], B[y][rx]

    if not masked_coords:
        return out

    omega = 1.75
    for _ in range(iters):
        for x, y in masked_coords:
            n = 0; sr = sg = sb = 0.0
            if x > 0: sr += R[y][x - 1]; sg += G[y][x - 1]; sb += B[y][x - 1]; n += 1
            if x < rw - 1: sr += R[y][x + 1]; sg += G[y][x + 1]; sb += B[y][x + 1]; n += 1
            if y > 0: sr += R[y - 1][x]; sg += G[y - 1][x]; sb += B[y - 1][x]; n += 1
            if y < rh - 1: sr += R[y + 1][x]; sg += G[y + 1][x]; sb += B[y + 1][x]; n += 1
            if n:
                R[y][x] += omega * (sr / n - R[y][x])
                G[y][x] += omega * (sg / n - G[y][x])
                B[y][x] += omega * (sb / n - B[y][x])

    for x, y in masked_coords:
        a = px[x0 + x, y0 + y][3]
        px[x0 + x, y0 + y] = (
            max(0, min(255, int(round(R[y][x])))),
            max(0, min(255, int(round(G[y][x])))),
            max(0, min(255, int(round(B[y][x])))),
            a,
        )
    return out


def build_map_safe_mask(im: Image.Image) -> list[list[bool]]:
    w, h = im.size
    px = im.load()
    safe = [[False] * w for _ in range(h)]
    for x in range(76, 242):
        y_top = next((y for y in range(8, 30) if px[x, y][3] > 220), None)
        y_bot_alpha = next((y for y in range(42, 76) if px[x, y][3] < 220), None)
        dx = x - 158.0
        y_top_fit = 13.0 + (dx / 75.0) ** 2 * 5.0
        y_bot_fit = 66.0 + (dx / 75.0) ** 2 * 5.5
        yt = max(y_top + 2, int(round(y_top_fit + 1.5))) if y_top is not None else int(round(y_top_fit + 1.5))
        yb = min(y_bot_alpha - 2, int(round(y_bot_fit - 2.5))) if (y_bot_alpha is not None and 98 <= x <= 218) else int(round(y_bot_fit - 2.5))
        for y in range(yt, yb + 1):
            if 0 <= y < h and px[x, y][3] == 255:
                safe[y][x] = True
    return safe


def clean_map_btn(im: Image.Image) -> Image.Image:
    w, h = im.size
    px = im.load()
    safe = build_map_safe_mask(im)
    glyph = [[False] * w for _ in range(h)]
    for y in range(18, 60):
        for x in range(78, 240):
            if safe[y][x] and max(px[x, y][:3]) < 125:
                glyph[y][x] = True
    clean_mask = dilate_bool(glyph, 3)
    for y in range(h):
        for x in range(w):
            clean_mask[y][x] = clean_mask[y][x] and safe[y][x] and (y <= 62)

    cleaned = laplace_inpaint_rgb(im, clean_mask, iters=600, x_range=(72, 246), y_range=(12, 70))
    cpx = cleaned.load()
    for y in range(h):
        for x in range(w):
            if safe[y][x] and y + 104 < h:
                sr, sg, sb, _ = cpx[x, y]
                ba = cpx[x, y + 104][3]
                if ba == 255 and max(sr, sg, sb) > 150:
                    cpx[x, y + 104] = (sr, sg, sb, ba)
    return cleaned


def render_map_text_layer(size: tuple[int, int], text: str, center: tuple[float, float], is_bottom: bool) -> Image.Image:
    w, h = size
    sw, sh = w * SUPERSAMPLE, h * SUPERSAMPLE
    font = ImageFont.truetype(FONT_MAP, MAP_FONT_SIZE * SUPERSAMPLE)

    tmp = Image.new("L", (sw, sh), 0)
    cx, cy = center[0] * SUPERSAMPLE, center[1] * SUPERSAMPLE
    ImageDraw.Draw(tmp).text((cx, cy), text, font=font, fill=255, anchor="mm")
    bb = tmp.getbbox()
    if bb is None:
        raise RuntimeError(f"Empty render for {text!r}")

    glyph_mask = ImageChops.offset(tmp, int(round(cx - (bb[0] + bb[2]) / 2.0)), int(round(cy - (bb[1] + bb[3]) / 2.0)))
    gb = glyph_mask.getbbox()
    layer_ss = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))

    if not is_bottom:
        stroke_mask = circular_dilate_alpha(glyph_mask, 1.7 * SUPERSAMPLE)
        halo_mask = stroke_mask.filter(ImageFilter.GaussianBlur(0.8 * SUPERSAMPLE))
        halo_layer = Image.new("RGBA", (sw, sh), (255, 250, 228, 255))
        halo_layer.putalpha(halo_mask.point(lambda v: int(v * 0.55)))
        layer_ss.alpha_composite(halo_layer)

        stroke_layer = Image.new("RGBA", (sw, sh), (255, 252, 238, 255))
        stroke_layer.putalpha(stroke_mask)
        layer_ss.alpha_composite(stroke_layer)

        fill_layer = Image.new("RGBA", (sw, sh), (56, 50, 28, 255))
        fill_layer.putalpha(glyph_mask)
        layer_ss.alpha_composite(fill_layer)
    else:
        stroke_mask = circular_dilate_alpha(glyph_mask, 1.8 * SUPERSAMPLE)
        glow_seed = circular_dilate_alpha(stroke_mask, 0.8 * SUPERSAMPLE)
        glow_blur = glow_seed.filter(ImageFilter.GaussianBlur(2.6 * SUPERSAMPLE))
        glow_layer = Image.new("RGBA", (sw, sh), (235, 92, 112, 255))
        glow_layer.putalpha(glow_blur.point(lambda v: min(255, int(v * 1.15))))
        layer_ss.alpha_composite(glow_layer)

        stroke_layer = Image.new("RGBA", (sw, sh), (255, 255, 255, 255))
        stroke_layer.putalpha(stroke_mask)
        layer_ss.alpha_composite(stroke_layer)

        grad = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        gy0, gy1 = gb[1], gb[3]
        span = max(1, gy1 - gy0)
        top_c, mid_c, bot_c = (232, 95, 112), (182, 42, 54), (126, 0, 2)
        for y in range(gy0, gy1 + 1):
            t = (y - gy0) / span
            if t < 0.5:
                u = t / 0.5
                c = tuple(int(round(top_c[i] * (1 - u) + mid_c[i] * u)) for i in range(3))
            else:
                u = (t - 0.5) / 0.5
                c = tuple(int(round(mid_c[i] * (1 - u) + bot_c[i] * u)) for i in range(3))
            gd.line([(gb[0], y), (gb[2], y)], fill=(*c, 255))
        grad.putalpha(glyph_mask)
        layer_ss.alpha_composite(grad)

    return layer_ss.resize((w, h), Image.LANCZOS)


def build_sel_inner_safe_mask(w: int, h: int) -> list[list[bool]]:
    safe = [[False] * w for _ in range(h)]
    for y_start, y_bot_border in [(160, 233), (415, 488)]:
        xL, xR = 51, 182
        yB = y_bot_border - 2
        R = 13.0
        cxL, cxR, cyB = 52 + R, 181 - R, yB - R
        for y in range(y_start, yB + 1):
            for x in range(xL, xR + 1):
                if y <= cyB:
                    inside = True
                elif x < cxL:
                    inside = (x - cxL) ** 2 + (y - cyB) ** 2 <= R * R
                elif x > cxR:
                    inside = (x - cxR) ** 2 + (y - cyB) ** 2 <= R * R
                else:
                    inside = True
                if inside:
                    safe[y][x] = True
    return safe


def clean_sel_card(im: Image.Image, safe: list[list[bool]]) -> Image.Image:
    w, h = im.size
    px = im.load()
    # First locate exact vertical band of original Japanese white-stroke text in top card
    # so single-line cards don't unnecessarily disturb portrait fade above the text!
    wt_ys = [y for y in range(166, 232) for x in range(51, 183) if safe[y][x] and min(px[x, y][:3]) > 215]
    if not wt_ys:
        return im.copy()
    band_y0 = max(166, min(wt_ys) - 4)
    band_y1 = min(231, max(wt_ys) + 4)

    total_mask = [[False] * w for _ in range(h)]
    for y0, y1 in [(band_y0, band_y1), (band_y0 + 255, band_y1 + 255)]:
        bg_samples = [px[x, y][:3] for x in range(60, 174, 2) for y in (min(y1 + 1, 231 if y1 < 300 else 486),) if safe[y][x]]
        if not bg_samples:
            bg_samples = [px[117, 229 if y1 < 300 else 484][:3]]
        bg_samples.sort(key=lambda c: c[0] + c[1] + c[2])
        bg = bg_samples[len(bg_samples) // 4]
        bg_lum = (bg[0] + bg[1] + bg[2]) / 3.0

        local_h = y1 - y0 + 1
        local_w = 182 - 51 + 1
        white = [[False] * local_w for _ in range(local_h)]
        for ly in range(local_h):
            y = y0 + ly
            for lx in range(local_w):
                x = 51 + lx
                if not safe[y][x]:
                    continue
                r, g, b, _ = px[x, y]
                lum = (r + g + b) / 3.0
                if (min(r, g, b) > 95 and (max(r, g, b) - min(r, g, b)) < 55) or lum > bg_lum + 45:
                    white[ly][lx] = True

        filled = dilate_bool(close_and_fill_holes(white, close_r=3), 1)
        for ly in range(local_h):
            y = y0 + ly
            for lx in range(local_w):
                x = 51 + lx
                if filled[ly][lx] and safe[y][x]:
                    total_mask[y][x] = True

    cleaned = laplace_inpaint_rgb(im, total_mask, iters=700, x_range=(51, 183), y_range=(max(165, band_y0 - 2), min(232, band_y1 + 2)))
    cleaned = laplace_inpaint_rgb(cleaned, total_mask, iters=700, x_range=(51, 183), y_range=(max(420, band_y0 + 253), min(487, band_y1 + 257)))
    return cleaned


def render_sel_text_layer(size: tuple[int, int], lines: list[str], center: tuple[float, float], fill_rgb: tuple[int, int, int]) -> Image.Image:
    w, h = size
    sw, sh = w * SUPERSAMPLE, h * SUPERSAMPLE
    font = ImageFont.truetype(FONT_SEL, SEL_FONT_SIZE * SUPERSAMPLE)

    line_masks, line_heights = [], []
    for line in lines:
        tmp = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(tmp).text((sw / 2.0, sh / 2.0), line, font=font, fill=255, anchor="mm")
        bb = tmp.getbbox()
        if bb is None:
            raise RuntimeError(f"Empty render for {line!r}")
        line_masks.append(tmp.crop(bb))
        line_heights.append(bb[3] - bb[1])

    gap_ss = SEL_LINE_GAP * SUPERSAMPLE
    total_h = sum(line_heights) + gap_ss * (len(lines) - 1)
    cx, cy = center[0] * SUPERSAMPLE, center[1] * SUPERSAMPLE
    y_cur = cy - total_h / 2.0

    glyph_mask = Image.new("L", (sw, sh), 0)
    for lm, lh in zip(line_masks, line_heights):
        glyph_mask.paste(lm, (int(round(cx - lm.size[0] / 2.0)), int(round(y_cur))), lm)
        y_cur += lh + gap_ss

    stroke_mask = circular_dilate_alpha(glyph_mask, 1.9 * SUPERSAMPLE)
    layer_ss = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    stroke_layer = Image.new("RGBA", (sw, sh), (255, 255, 255, 255))
    stroke_layer.putalpha(stroke_mask)
    layer_ss.alpha_composite(stroke_layer)
    fill_layer = Image.new("RGBA", (sw, sh), (*fill_rgb, 255))
    fill_layer.putalpha(glyph_mask)
    layer_ss.alpha_composite(fill_layer)
    return layer_ss.resize((w, h), Image.LANCZOS)


def composite_preserve_alpha(base: Image.Image, text_layer: Image.Image, clip_mask: list[list[bool]] | None = None) -> Image.Image:
    orig_a = base.getchannel("A")
    tl = text_layer
    if clip_mask is not None:
        tl = text_layer.copy()
        tpx = tl.load()
        w, h = tl.size
        for y in range(h):
            row = clip_mask[y]
            for x in range(w):
                if not row[x]:
                    r, g, b, _ = tpx[x, y]
                    tpx[x, y] = (r, g, b, 0)
    tmp = base.copy()
    tmp.alpha_composite(tl)
    tmp.putalpha(orig_a)
    return tmp


def _render_one(src_im: Image.Image, name: str, lines: list[str]) -> Image.Image:
    if name.startswith("map_btn"):
        cleaned = clean_map_btn(src_im)
        top_txt = render_map_text_layer(src_im.size, lines[0], MAP_CENTER_TOP, is_bottom=False)
        bot_txt = render_map_text_layer(src_im.size, lines[0], MAP_CENTER_BOT, is_bottom=True)
        out = composite_preserve_alpha(cleaned, top_txt)
        return composite_preserve_alpha(out, bot_txt)
    safe_sel = build_sel_inner_safe_mask(*src_im.size)
    cleaned = clean_sel_card(src_im, safe_sel)
    top_txt = render_sel_text_layer(src_im.size, lines, SEL_CENTER_TOP, SEL_FILL_TOP)
    bot_txt = render_sel_text_layer(src_im.size, lines, SEL_CENTER_BOT, SEL_FILL_BOT)
    out = composite_preserve_alpha(cleaned, top_txt, clip_mask=safe_sel)
    return composite_preserve_alpha(out, bot_txt, clip_mask=safe_sel)


def render_tga_event_select(game_dir, font_map, font_sel, progress=None, preview_dir=None,
                            live_entries=None, categories=None):
    """Render the 23 JP TGA_EVENT_SELECT images via random-access QPK extraction.

    Returns (repl, rows, meta) where repl maps codec_index -> raw TGA bytes.
    """
    global FONT_MAP, FONT_SEL
    if progress is None:
        progress = print
    if not font_map or not Path(font_map).is_file():
        raise FileNotFoundError('image map font not found: %r' % (font_map,))
    if not font_sel or not Path(font_sel).is_file():
        raise FileNotFoundError('image sel font not found: %r' % (font_sel,))
    FONT_MAP, FONT_SEL = str(font_map), str(font_sel)
    check_glyphs(FONT_MAP, ''.join(''.join(lines) for name, _, lines, _ in JP_ITEMS if name.startswith('map_btn')))
    check_glyphs(FONT_SEL, ''.join(''.join(lines) for name, _, lines, _ in JP_ITEMS if name.startswith('sel')))
    import qpk_codec
    from hkt_names import read_hkt_tga, resolve_psv_dirs
    game, data_dir, hkt = resolve_psv_dirs(game_dir)
    idx_path = data_dir / 'TGA.QPI'
    qpk_path = data_dir / 'TGA.QPK'
    for p in (hkt, idx_path, qpk_path):
        if not p.exists():
            raise FileNotFoundError(str(p))
    if categories is None:
        categories, names = read_hkt_tga(hkt)
    else:
        names = [n for _, ns in categories for n in ns]
    if live_entries is None:
        _, entries = qpk_codec.parse_index_file(idx_path, qpk_path)
        live_entries = [e for e in entries if e['live']]
    if len(names) != len(live_entries):
        raise RuntimeError('HKT TGA names %d != TGA live entries %d' % (len(names), len(live_entries)))
    target_pos = {}
    pos = 0
    for cat, ns in categories:
        if cat == 'TGA_EVENT_SELECT':
            for j, n in enumerate(ns):
                target_pos[n] = pos + j
        pos += len(ns)
    needed = [name for name, _, _, _ in JP_ITEMS]
    missing = [n for n in needed if n not in target_pos]
    if missing:
        raise RuntimeError('TGA_EVENT_SELECT entries missing: ' + ', '.join(missing))
    wanted_indices = [live_entries[target_pos[name]]['index'] for name in needed]
    extracted = qpk_codec.extract_entries_from_files(idx_path, qpk_path, wanted_indices)
    if preview_dir:
        Path(preview_dir).mkdir(parents=True, exist_ok=True)
    repl = {}
    rows = []
    for name, jp, lines, note in JP_ITEMS:
        pos = target_pos[name]
        entry = live_entries[pos]
        orig_raw = extracted.pop(entry['index'])
        src_im = Image.open(io.BytesIO(orig_raw)).convert('RGBA')
        out_im = _render_one(src_im, name, lines)
        buf = io.BytesIO()
        out_im.save(buf, format='TGA', compression=None)
        raw = buf.getvalue()
        repl[entry['index']] = raw
        if preview_dir:
            out_im.save(Path(preview_dir) / (name + '.png'))
        rows.append({'asset': name, 'category': 'TGA_EVENT_SELECT', 'source_jp': jp,
                     'translation': ' / '.join(lines), 'note': note,
                     'live_pos': pos, 'codec_index': entry['index'],
                     'source_sha256': hashlib.sha256(orig_raw).hexdigest(),
                     'target_sha256': hashlib.sha256(raw).hexdigest()})
        progress('      image %-9s -> %s' % (name, ' / '.join(lines)))
    meta = {'source_game': str(game), 'qpk_live_entries': len(live_entries),
            'fonts': {'img_map': FONT_MAP, 'img_sel': FONT_SEL}}
    return repl, rows, meta


def patch_tga_event_select(game_dir, out_dir, font_map, font_sel, progress=None, preview_dir=None):
    """Render the 23 JP TGA_EVENT_SELECT images from the game's original TGA archive
    and stream-write patched DATA/TGA.QPI + TGA.QPK into out_dir.
    """
    if progress is None:
        progress = print
    import qpk_codec
    from hkt_names import resolve_psv_dirs
    game, data_dir, _ = resolve_psv_dirs(game_dir)
    repl, rows, meta = render_tga_event_select(
        game_dir, font_map, font_sel, progress=progress, preview_dir=preview_dir)
    out_dir = Path(out_dir)
    out_data = out_dir / 'DATA'
    out_data.mkdir(parents=True, exist_ok=True)
    res = qpk_codec.build_stream(
        data_dir / 'TGA.QPI', data_dir / 'TGA.QPK',
        out_data / 'TGA.QPI', out_data / 'TGA.QPK',
        repl, verify=True,
    )
    report = {
        'source_game': meta['source_game'],
        'changed_assets': len(repl),
        'qpk_live_entries': meta['qpk_live_entries'],
        'TGA.QPI': res['qpi'],
        'TGA.QPK': res['qpk'],
        'fonts': meta['fonts'],
        'assets': rows,
    }
    reports = out_dir / 'reports'
    reports.mkdir(parents=True, exist_ok=True)
    (reports / 'tga-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      TGA: replaced %d entries; QPI=%s QPK=%s' % (
        len(repl), res['qpi']['sha256'][:16], res['qpk']['sha256'][:16]))
    return report
