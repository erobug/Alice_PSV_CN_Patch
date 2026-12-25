# -*- coding: utf-8 -*-
"""Purely procedural generator for the Alice PSV map prompt ("要移动到哪里？").

Reconstructs the map prompt region live from an original map_bg_{a,b,c} image
using only Pillow + numpy (no OpenCV, no pre-baked prompt bitmaps, no reference
assets at runtime):
1. Detects the original Japanese prompt ("どこに移動しますか?") opaque text +
   cream-outline silhouette inside the prompt wave band while protecting the
   white rabbit and red heart ribbon.
2. Analytically un-blends the original outer glow (#D55F6C) from surrounding
   pixels to restore the untouched background detail.
3. Repairs the opaque text mask via vertical-biased Red-Black SOR harmonic
   inpainting plus subtle zero-mean local high-pass texture transfer.
4. Renders "要移动到哪里？" at 4x supersampling with a smooth Flag sine-wave
   warp, global vertical red gradient (#EF6C7C -> #B6363D -> #7C0000), exact
   circular rounded cream outline (#FFFDE3), and calibrated outer glow (#D55F6C).
"""

from __future__ import annotations

import argparse
import os
from collections import deque
from pathlib import Path
from typing import Union

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET_SIZE = (960, 544)
PROMPT_TEXT = "要移动到哪里？"

# Measured original prompt palette
COLOR_GRAD_TOP = np.array([239.0, 108.0, 124.0], dtype=np.float32)  # #EF6C7C
COLOR_GRAD_MID = np.array([182.0, 54.0, 61.0], dtype=np.float32)    # #B6363D
COLOR_GRAD_BOT = np.array([124.0, 0.0, 0.0], dtype=np.float32)      # #7C0000
COLOR_STROKE = np.array([255.0, 253.0, 227.0], dtype=np.float32)    # #FFFDE3
COLOR_GLOW = np.array([213.0, 95.0, 108.0], dtype=np.float32)       # #D55F6C

# Prompt ROI inside 960x544 (strictly outside this box, 0 pixels are modified)
ROI_BOX = (650, 405, 960, 510)  # (x0, y0, x1, y1)

# Default rounded CJK fonts under Windows Fonts (used only by CLI fallback)
DEFAULT_FONT_CANDIDATES = (
    "方正准圆_GBK.ttf",
    "HYZhengYuan-65S.otf",
    "HYZhengYuan-75S.otf",
    "方正兰亭圆_GBK_中粗.ttf",
    "方正粗圆_GBK.OTF",
    "幼圆.TTF",
    "SourceHanSansSC-Bold.otf",
    "msyhbd.ttc",
)


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill interior holes of a 2D boolean mask via 4-connected border BFS."""
    h, w = mask.shape
    outside = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if not mask[0, x]:
            outside[0, x] = True
            q.append((0, x))
        if not mask[h - 1, x]:
            outside[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if not mask[y, 0]:
            outside[y, 0] = True
            q.append((y, 0))
        if not mask[y, w - 1]:
            outside[y, w - 1] = True
            q.append((y, w - 1))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not outside[ny, nx] and not mask[ny, nx]:
                outside[ny, nx] = True
                q.append((ny, nx))
    return ~outside


def _bounded_edt(inside: np.ndarray, r_max: int) -> np.ndarray:
    """Exact separable 2D Euclidean distance transform up to r_max (pure numpy)."""
    inf = float((r_max + 2) * (r_max + 2) * 4)
    d2 = np.where(inside, 0.0, inf).astype(np.float32)

    d2_x = d2.copy()
    for dx in range(1, r_max + 1):
        c = float(dx * dx)
        d2_x[:, dx:] = np.minimum(d2_x[:, dx:], d2[:, :-dx] + c)
        d2_x[:, :-dx] = np.minimum(d2_x[:, :-dx], d2[:, dx:] + c)

    d2_xy = d2_x.copy()
    for dy in range(1, r_max + 1):
        c = float(dy * dy)
        d2_xy[dy:, :] = np.minimum(d2_xy[dy:, :], d2_x[:-dy, :] + c)
        d2_xy[:-dy, :] = np.minimum(d2_xy[:-dy, :], d2_x[dy:, :] + c)

    return np.sqrt(d2_xy)


def _disk_dilate_alpha(alpha_f: np.ndarray, radius_px: float) -> np.ndarray:
    """Anti-aliased circular dilation of a float32 alpha mask [0, 1]."""
    r_max = int(np.ceil(radius_px)) + 2
    dist = _bounded_edt(alpha_f >= 0.5, r_max)
    stroke_alpha = np.clip(radius_px + 0.5 - dist, 0.0, 1.0)
    return np.maximum(stroke_alpha, alpha_f)


def _outer_glow_alpha(mask: np.ndarray, for_removal: bool = False) -> np.ndarray:
    """Compute Photoshop-style outer glow alpha from a binary silhouette mask.

    Combines distance-calibrated falloff (accurate at thin glyph tips) with a
    wide Gaussian envelope (accurate along broad convex/concave edges).
    """
    dist = _bounded_edt(mask, 22)
    t = np.clip(dist / 18.0, 0.0, 1.0)
    a_dist = 0.88 * ((1.0 - t) ** 2.15)
    a_dist_im = Image.fromarray(np.clip(a_dist * 255.0, 0.0, 255.0).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(1.2)
    )
    a_dist = np.array(a_dist_im, dtype=np.float32) / 255.0

    if not for_removal:
        return np.clip(a_dist, 0.0, 0.88)

    # For de-glowing, fuse with wide Gaussian blur so concave pockets between
    # Japanese characters are also completely un-blended.
    a_gauss = (
        np.array(
            Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(8.5)),
            dtype=np.float32,
        )
        / 255.0
    )
    a_gauss = np.clip(a_gauss * 1.75, 0.0, 0.88)
    return np.clip(np.maximum(a_dist, a_gauss), 0.0, 0.88)


def _detect_protect_mask(roi: np.ndarray, x0: int, y0: int) -> np.ndarray:
    """Build exact protection mask for the white rabbit (left) and red heart ribbon (bottom)."""
    h, w = roi.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    x_abs = xx + x0
    y_abs = yy + y0
    r, g, b = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]

    is_cream = (r > 205.0) & (g > 195.0) & (b > 160.0)
    is_brown = (r > 60.0) & ((r - g) > 12.0) & (g > 25.0) & (b < 80.0)

    # Rabbit coat & tail: strictly left of x=671, below y=462, connected to ROI left edge.
    rabbit_cand = (x_abs <= 671) & (y_abs >= 462) & (is_cream | is_brown)
    rabbit = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for y in range(h):
        for x in range(min(5, w)):
            if rabbit_cand[y, x]:
                rabbit[y, x] = True
                q.append((y, x))
    while q:
        cy, cx = q.popleft()
        for ny, nx in (
            (cy - 1, cx),
            (cy + 1, cx),
            (cy, cx - 1),
            (cy, cx + 1),
            (cy - 1, cx - 1),
            (cy - 1, cx + 1),
            (cy + 1, cx - 1),
            (cy + 1, cx + 1),
        ):
            if 0 <= ny < h and 0 <= nx < w and not rabbit[ny, nx] and rabbit_cand[ny, nx]:
                rabbit[ny, nx] = True
                q.append((ny, nx))
    rabbit = _fill_holes(rabbit)
    rabbit = (
        np.array(Image.fromarray((rabbit * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3)))
        > 127
    ) & (x_abs <= 671)

    # Red heart ribbon: connected to bottom edge y1-1 at y >= 491.
    is_heart_red = (r > 120.0) & ((r - g) > 70.0) & ((r - b) > 70.0)
    heart_cand = (y_abs >= 491) & (is_cream | is_heart_red | (y_abs >= 496))
    heart = np.zeros((h, w), dtype=bool)
    q.clear()
    for x in range(w):
        if heart_cand[h - 1, x]:
            heart[h - 1, x] = True
            q.append((h - 1, x))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not heart[ny, nx] and heart_cand[ny, nx]:
                heart[ny, nx] = True
                q.append((ny, nx))
    heart = _fill_holes(heart)
    heart = (
        np.array(Image.fromarray((heart * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3)))
        > 127
    ) & (y_abs >= 491)

    return rabbit | heart


def _harmonic_inpaint_textured(
    img_rgb: np.ndarray, mask: np.ndarray, n_iter: int = 400, omega: float = 1.75
) -> np.ndarray:
    """Vertical-biased Red-Black SOR Laplace inpainting + subtle zero-mean local texture."""
    out = img_rgb.copy()
    h, w, _ = out.shape
    known = ~mask

    # Fast iterative boundary diffusion to initialize masked interior
    alpha = known.astype(np.float32)
    val = out * alpha[:, :, None]
    for _ in range(40):
        vs = np.zeros_like(val)
        as_ = np.zeros_like(alpha)
        vs[1:, :] += val[:-1, :]
        as_[1:, :] += alpha[:-1, :]
        vs[:-1, :] += val[1:, :]
        as_[:-1, :] += alpha[1:, :]
        vs[:, 1:] += val[:, :-1]
        as_[:, 1:] += alpha[:, :-1]
        vs[:, :-1] += val[:, 1:]
        as_[:, :-1] += alpha[:, 1:]
        upd = (alpha < 1e-6) & (as_ > 1e-6)
        if not upd.any():
            break
        val[upd] = vs[upd] / as_[upd, None]
        alpha[upd] = 1.0
    out[mask] = val[mask]

    yy, xx = np.mgrid[0:h, 0:w]
    red_m = mask & (((yy + xx) % 2) == 0)
    blk_m = mask & (((yy + xx) % 2) == 1)
    red_m[0, :] = red_m[-1, :] = red_m[:, 0] = red_m[:, -1] = False
    blk_m[0, :] = blk_m[-1, :] = blk_m[:, 0] = blk_m[:, -1] = False

    # Slightly stronger vertical coupling preserves vertical paths/foliage continuity
    wy, wx = 0.28, 0.22
    for _ in range(n_iter):
        for cm in (red_m, blk_m):
            avg = wy * (out[:-2, 1:-1] + out[2:, 1:-1]) + wx * (out[1:-1, :-2] + out[1:-1, 2:])
            sm = cm[1:-1, 1:-1]
            out[1:-1, 1:-1][sm] = (1.0 - omega) * out[1:-1, 1:-1][sm] + omega * avg[sm]

    # Subtle high-pass painterly texture transfer from unmasked border pixels above/below
    blur_bg = np.array(
        Image.fromarray(np.clip(out, 0.0, 255.0).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(3.5)
        ),
        dtype=np.float32,
    )
    hp = (img_rgb - blur_bg) * known[:, :, None]
    dist_in = _bounded_edt(known, 25)
    fade = np.clip((dist_in - 1.0) / 5.0, 0.0, 1.0) * mask

    tex = np.zeros_like(out)
    for x in range(w):
        col_m = np.where(mask[:, x])[0]
        if col_m.size == 0:
            continue
        y_top, y_bot = int(col_m[0]), int(col_m[-1])
        for y in col_m:
            yi = int(y)
            dt = yi - y_top + 1
            db = y_bot - yi + 1
            if dt <= db:
                sy = max(0, y_top - 2 - (dt % 14))
            else:
                sy = min(h - 1, y_bot + 2 + (db % 14))
            if known[sy, x]:
                tex[yi, x] = hp[sy, x]
    tex = np.clip(tex, -16.0, 16.0)
    out = out + 0.40 * fade[:, :, None] * tex
    return np.clip(out, 0.0, 255.0)


def _erase_original_prompt(roi: np.ndarray, protect: np.ndarray, x0: int, y0: int) -> np.ndarray:
    """Detect and cleanly erase the original Japanese prompt + cream stroke + outer glow."""
    h, w = roi.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    x_abs = xx + x0
    y_abs = yy + y0

    # Wave band enclosing the original "どこに移動しますか?" prompt
    yc_orig = 456.5 + 9.5 * np.sin(2.0 * np.pi * (x_abs - 805.0) / 300.0)
    in_band = (
        (x_abs >= 671)
        & (x_abs <= 936)
        & (np.abs(y_abs - yc_orig) <= 23.5)
        & (y_abs <= 490)
        & (~((x_abs < 674) & (y_abs > 468)))
        & (~protect)
    )

    r, g, b = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
    cream = (r > 228.0) & (g > 218.0) & (b > 182.0) & (r >= g - 3.0) & (g >= b + 5.0) & in_band
    cream_closed = (
        np.array(
            Image.fromarray((cream * 255).astype(np.uint8))
            .filter(ImageFilter.MaxFilter(3))
            .filter(ImageFilter.MinFilter(3))
        )
        > 127
    )
    det = _fill_holes(cream_closed) & (~protect)

    if not det.any():
        return roi.copy()

    # Step 1: Analytically un-blend the outer glow ring outside the opaque text mask
    glow_old = _outer_glow_alpha(det, for_removal=True)

    # Close narrow concave pockets between characters and expand by 2px to cover cream AA fringe
    det_closed = (
        np.array(
            Image.fromarray((det * 255).astype(np.uint8))
            .filter(ImageFilter.MaxFilter(7))
            .filter(ImageFilter.MinFilter(7))
        )
        > 127
    )
    inpaint_mask = (
        np.array(
            Image.fromarray((det_closed * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
        )
        > 127
    ) & (~protect)

    deglow = roi.copy()
    out_glow = (~inpaint_mask) & (~protect) & (glow_old > 0.004)
    a3 = glow_old[out_glow, None]
    deglow[out_glow] = np.clip((roi[out_glow] - a3 * COLOR_GLOW) / (1.0 - a3), 0.0, 255.0)

    # Step 2: Repair opaque text footprint from the cleanly de-glowed border
    clean = _harmonic_inpaint_textured(deglow, inpaint_mask, n_iter=400, omega=1.75)
    clean[protect] = roi[protect]
    return clean


def _render_chinese_prompt_layers(
    roi_w: int,
    roi_h: int,
    x0: int,
    y0: int,
    font_path: Union[str, Path],
    text: str = PROMPT_TEXT,
) -> tuple[np.ndarray, np.ndarray]:
    """Render supersampled warped Chinese text + cream stroke + outer glow alpha.

    Returns:
        text_rgba: float32 (roi_h, roi_w, 4) in [0, 255]
        glow_alpha: float32 (roi_h, roi_w) in [0, 1]
    """
    ss = 4
    rw, rh = roi_w * ss, roi_h * ss
    fs = 38 * ss
    h_scale = 0.94
    font = ImageFont.truetype(str(font_path), fs)

    # Render each glyph tightly by ink bbox so full-width "？" sits naturally next to "里"
    glyphs: list[tuple[str, Image.Image, int, int, int, int]] = []
    for ch in text:
        tmp = Image.new("L", (fs * 2, fs * 2), 0)
        ImageDraw.Draw(tmp).text((fs // 2, fs // 2), ch, font=font, fill=255)
        bb = tmp.getbbox()
        if bb is None:
            raise ValueError(f"Font {font_path!r} is missing glyph {ch!r}")
        crop_im = tmp.crop(bb)
        gw, gh = bb[2] - bb[0], bb[3] - bb[1]
        nw = max(1, int(round(gw * h_scale)))
        crop_im = crop_im.resize((nw, gh), Image.Resampling.LANCZOS)
        glyphs.append((ch, crop_im, bb[0], bb[1], nw, gh))

    # Normalize vertical size if a third-party font has unusual cap/CJK height
    cjk_heights = [g[5] for g in glyphs[:-1]] or [glyphs[0][5]]
    med_h = float(np.median(cjk_heights))
    target_h = 33.5 * ss
    if abs(med_h - target_h) > 3.0 * ss:
        v_sc = target_h / max(1.0, med_h)
        glyphs = [
            (
                ch,
                im.resize(
                    (max(1, int(round(gw * v_sc))), max(1, int(round(gh * v_sc)))),
                    Image.Resampling.LANCZOS,
                ),
                int(round(bx0 * v_sc)),
                int(round(by0 * v_sc)),
                max(1, int(round(gw * v_sc))),
                max(1, int(round(gh * v_sc))),
            )
            for ch, im, bx0, by0, gw, gh in glyphs
        ]

    gaps = [2.8 * ss] * max(0, len(glyphs) - 2) + ([1.8 * ss] if len(glyphs) >= 2 else [])
    total_w = sum(g[4] for g in glyphs) + sum(gaps)

    # Auto-fit horizontally so arbitrary fonts stay centered inside the safe prompt span
    max_w = 238.0 * ss
    if total_w > max_w:
        sc = max_w / total_w
        glyphs = [
            (
                ch,
                im.resize((max(1, int(round(gw * sc))), gh), Image.Resampling.LANCZOS),
                bx0,
                by0,
                max(1, int(round(gw * sc))),
                gh,
            )
            for ch, im, bx0, by0, gw, gh in glyphs
        ]
        gaps = [g * sc for g in gaps]
        total_w = sum(g[4] for g in glyphs) + sum(gaps)

    cx_local = (801.0 - x0) * ss
    cy_local = (456.8 - y0) * ss
    start_x = cx_local - total_w / 2.0

    cjk_mids = [(g[3] + g[5] / 2.0) for g in glyphs[:-1]] or [glyphs[0][3] + glyphs[0][5] / 2.0]
    ref_mid_y = float(np.median(cjk_mids))

    flat_mask = Image.new("L", (rw, rh), 0)
    cur_x = start_x
    for idx, (_ch, crop_im, _bx0, by0, gw, _gh) in enumerate(glyphs):
        gy = int(round(cy_local + (by0 - ref_mid_y)))
        gx = int(round(cur_x))
        flat_mask.paste(crop_im, (gx, gy))
        if idx < len(gaps):
            cur_x += gw + gaps[idx]

    # Smooth Flag sine-wave vertical warp via bilinear interpolation at 4x
    flat_arr = np.array(flat_mask, dtype=np.float32) / 255.0
    xs_s = np.arange(rw, dtype=np.float32)
    x_abs_s = xs_s / ss + x0
    dy_s = (8.8 * np.sin(2.0 * np.pi * (x_abs_s - 808.0) / 278.0)) * ss

    ys_s = np.arange(rh, dtype=np.float32)[:, None]
    src_y = ys_s - dy_s[None, :]
    y0_i = np.floor(src_y).astype(np.int32)
    fy = src_y - y0_i
    y0_c = np.clip(y0_i, 0, rh - 1)
    y1_c = np.clip(y0_i + 1, 0, rh - 1)
    valid = (src_y >= 0.0) & (src_y <= float(rh - 1))
    cols = np.arange(rw, dtype=np.int32)[None, :]
    warped = (1.0 - fy) * flat_arr[y0_c, cols] + fy * flat_arr[y1_c, cols]
    warped = np.where(valid, warped, 0.0).astype(np.float32)

    # Uniform circular cream outline (#FFFDE3, radius 3.5px at 1x)
    stroke_a = _disk_dilate_alpha(warped, 3.5 * ss)

    # Global vertical red gradient (#EF6C7C -> #B6363D -> #7C0000) across warped glyph span
    wy_idx = np.where(warped > 0.3)[0]
    gy_min = float(wy_idx.min()) if wy_idx.size else 0.0
    gy_max = float(wy_idx.max()) if wy_idx.size else float(rh - 1)
    t_y = np.clip((ys_s - gy_min) / max(1.0, gy_max - gy_min), 0.0, 1.0)
    t3 = t_y[:, :, None]
    grad_rgb = np.where(
        t3 <= 0.5,
        COLOR_GRAD_TOP * (1.0 - 2.0 * t3) + COLOR_GRAD_MID * (2.0 * t3),
        COLOR_GRAD_MID * (2.0 - 2.0 * t3) + COLOR_GRAD_BOT * (2.0 * t3 - 1.0),
    )

    # Composite red glyph interior over cream stroke at 4x, then downsample with Lanczos
    safe_a = np.maximum(stroke_a, 1e-6)
    text_rgb = (
        warped[:, :, None] * grad_rgb + (stroke_a - warped)[:, :, None] * COLOR_STROKE
    ) / safe_a[:, :, None]
    text_rgba_ss = np.dstack(
        [np.clip(text_rgb, 0.0, 255.0), np.clip(stroke_a * 255.0, 0.0, 255.0)]
    ).astype(np.uint8)
    text_1x = Image.fromarray(text_rgba_ss, mode="RGBA").resize(
        (roi_w, roi_h), Image.Resampling.LANCZOS
    )
    text_rgba = np.array(text_1x, dtype=np.float32)

    # Distance-calibrated red outer glow (#D55F6C) from the 1x stroke silhouette
    sil_1x_bool = (
        np.array(
            Image.fromarray(np.clip(stroke_a * 255.0, 0.0, 255.0).astype(np.uint8)).resize(
                (roi_w, roi_h), Image.Resampling.LANCZOS
            )
        )
        > 127
    )
    glow_alpha = _outer_glow_alpha(sil_1x_bool, for_removal=False)
    return text_rgba, glow_alpha


def render_map_prompt(
    original_image: Union[Image.Image, str, Path],
    font_path: Union[str, Path],
    text: str = PROMPT_TEXT,
) -> Image.Image:
    """Redraw the map prompt ("要移动到哪里？") purely procedurally onto an original map image.

    Args:
        original_image: Original 960x544 map_bg_{a,b,c} PIL Image (or file path).
        font_path: Path to a TrueType/OpenType CJK font supporting "要移动到哪里？".
        text: Prompt text to draw (defaults to "要移动到哪里？").

    Returns:
        960x544 RGBA PIL.Image.Image with the original Japanese prompt removed
        and replaced by the styled Chinese prompt.
    """
    if isinstance(original_image, (str, Path)):
        src = Image.open(original_image).convert("RGBA")
    else:
        src = original_image.convert("RGBA")

    if src.size != TARGET_SIZE:
        raise ValueError(f"Expected {TARGET_SIZE} map image, got {src.size}")

    base = np.array(src, dtype=np.float32)
    x0, y0, x1, y1 = ROI_BOX
    roi = base[y0:y1, x0:x1, :3].copy()
    roi_h, roi_w = roi.shape[:2]

    protect = _detect_protect_mask(roi, x0, y0)
    clean_roi = _erase_original_prompt(roi, protect, x0, y0)

    text_rgba, glow_alpha = _render_chinese_prompt_layers(
        roi_w, roi_h, x0, y0, font_path, text=text
    )
    glow_alpha[protect] = 0.0

    # Normal alpha composite: glow over repaired background, then text+stroke over glow
    comp = (1.0 - glow_alpha[:, :, None]) * clean_roi + glow_alpha[:, :, None] * COLOR_GLOW
    t_alpha = text_rgba[:, :, 3:4] / 255.0
    t_alpha[protect] = 0.0
    comp = (1.0 - t_alpha) * comp + t_alpha * text_rgba[:, :, :3]
    comp[protect] = roi[protect]

    out = base.copy()
    out[y0:y1, x0:x1, :3] = np.clip(comp, 0.0, 255.0)
    out[:, :, 3] = 255.0
    return Image.fromarray(out.astype(np.uint8), mode="RGBA")


def resolve_default_font() -> Path:
    """Locate a suitable rounded CJK font from Windows Fonts for CLI testing."""
    win_fonts = Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"
    for name in DEFAULT_FONT_CANDIDATES:
        cand = win_fonts / name
        if cand.is_file():
            try:
                ImageFont.truetype(str(cand), 24)
                return cand
            except OSError:
                continue
    raise FileNotFoundError("No usable Chinese rounded font found in Windows Fonts")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Procedural Alice PSV map prompt renderer")
    ap.add_argument(
        "--src-dir",
        type=Path,
        default=Path(
            str(Path.cwd() / "src")
        ),
        help="Directory containing original map_bg_{a,b,c}.png/.tga",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path(
            str(Path.cwd() / "out")
        ),
        help="Output directory for generated test images",
    )
    ap.add_argument("--font", type=Path, default=None, help="Path to TTF/OTF font file")
    args = ap.parse_args()

    font_file = args.font if args.font is not None else resolve_default_font()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Using font: {font_file}")

    for stem in ("map_bg_a", "map_bg_b", "map_bg_c"):
        src_path = args.src_dir / f"{stem}.png"
        if not src_path.is_file():
            src_path = args.src_dir / f"{stem}.tga"
        orig_im = Image.open(src_path).convert("RGBA")
        out_im = render_map_prompt(orig_im, font_file)
        png_out = args.out_dir / f"{stem}.png"
        tga_out = args.out_dir / f"{stem}.tga"
        out_im.save(png_out, format="PNG")
        out_im.save(tga_out, format="TGA", compression=None)
        print(f"Saved {png_out} and {tga_out} ({out_im.size} {out_im.mode})")
