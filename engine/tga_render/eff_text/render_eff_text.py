# -*- coding: utf-8 -*-
"""Render eff_text image copy from external translation CSV (programmatic, Pillow only).

Font: 汉仪润圆 75W @ 28px (Chinese analog for the original UDDigi textbook style).
Style: pure white glyphs + black soft shadow (1px spread, Gaussian blur 8),
transparent background, original canvas size and per-line vertical centers.
"""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC_DIR = ROOT / 'extract_tga'
DEFAULT_CSV = HERE / 'eff_text_translations.csv'
DEFAULT_FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_EFF') or '')
FONT_SIZE = 28
SHADOW_DILATE = 3          # MaxFilter(3) = 1px spread
SHADOW_BLUR = 8


def split_lines(text):
    text = text.replace('\\n', '\n').replace('[br]', '\n')
    return [x.strip() for x in text.split('\n') if x.strip()]


def white_mask(im):
    """Mask of white glyph fill in an original eff_text image."""
    w, h = im.size
    out = Image.new('L', (w, h), 0)
    src = im.load(); dst = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = src[x, y]
            if a > 150 and min(r, g, b) > 150:
                dst[x, y] = 255
    return out


def original_line_centers(im):
    """Vertical centers of the white text lines in an original eff_text image."""
    w, h = im.size
    mask = white_mask(im); px = mask.load()
    rows = []
    for y in range(h):
        xs = [x for x in range(w) if px[x, y] > 0]
        rows.append((sum(xs) / len(xs), min(xs), max(xs)) if xs else None)
    segments = []
    st = prev = None
    for y, v in enumerate(rows):
        if v is not None:
            if st is None:
                st = prev = y
            elif y == prev + 1:
                prev = y
            else:
                segments.append((st, prev)); st = prev = y
        # gaps between separate lines are much larger than glyph gaps
    if st is not None:
        segments.append((st, prev))
    merged = []
    for s, e in segments:
        if merged and s - merged[-1][1] <= 6:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    centers = []
    for s, e in merged:
        ys = [y for y in range(s, e + 1) if any(px[x, y] > 0 for x in range(w))]
        if ys:
            centers.append((min(ys) + max(ys)) / 2.0)
    return centers


def render_image(src_path, lines, font, size, centers, x_center=None):
    src = Image.open(src_path).convert('RGBA')
    w, h = src.size
    if x_center is None:
        x_center = w / 2.0
    text_mask = Image.new('L', (w, h), 0)
    placed = []
    if len(lines) != len(centers):
        raise ValueError('%s: translation lines=%d but original lines=%d' % (src_path.name, len(lines), len(centers)))
    for line, cy in zip(lines, centers):
        tmp = Image.new('L', (w * 4, h * 2), 0)
        d = ImageDraw.Draw(tmp)
        d.text((10, 10), line, font=font, fill=255)
        bb = tmp.getbbox()
        if not bb:
            continue
        glyph = tmp.crop(bb)
        gw, gh = glyph.size
        px = int(round(x_center - gw / 2.0))
        py = int(round(cy - gh / 2.0))
        if px < 0 or px + gw > w or py < 0 or py + gh > h:
            raise ValueError('%s: line %r overflows canvas (%dx%d at %d,%d)' % (src_path.name, line, gw, gh, px, py))
        text_mask.paste(glyph, (px, py))
        placed.append({'line': line, 'center_y': cy, 'width': gw, 'height': gh, 'x': px, 'y': py})
    shadow = text_mask.filter(ImageFilter.MaxFilter(SHADOW_DILATE)).filter(ImageFilter.GaussianBlur(SHADOW_BLUR))
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    black = Image.new('RGBA', (w, h), (0, 0, 0, 0)); black.putalpha(shadow)
    white = Image.new('RGBA', (w, h), (255, 255, 255, 0)); white.putalpha(text_mask)
    out = Image.alpha_composite(out, black)
    out = Image.alpha_composite(out, white)
    return out, {'size': [w, h], 'lines': placed}


def make_preview(original, rendered, out_path, label_font):
    w = max(original.width, rendered.width)
    h = original.height + rendered.height + 46
    bg = (42, 42, 42, 255)
    sheet = Image.new('RGB', (w + 24, h + 20), bg[:3])
    d = ImageDraw.Draw(sheet)
    d.text((8, 4), 'ORIGINAL', fill=(255, 220, 80), font=label_font)
    sheet.paste(_comp(original), (12, 24))
    y2 = 24 + original.height + 6
    d.text((8, y2), 'CN', fill=(160, 240, 160), font=label_font)
    sheet.paste(_comp(rendered), (12, y2 + 22))
    sheet = sheet.resize((sheet.width * 2, sheet.height * 2), Image.Resampling.LANCZOS)
    (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(out_path))


def _comp(im):
    bg = Image.new('RGBA', im.size, (42, 42, 42, 255))
    bg.alpha_composite(im.convert('RGBA'))
    return bg.convert('RGB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(DEFAULT_CSV))
    ap.add_argument('--font', default=str(DEFAULT_FONT))
    ap.add_argument('--out', default=str(HERE / 'out'))
    ap.add_argument('--preview', default=str(HERE / 'preview'))
    ap.add_argument('--only', default='', help='comma separated image stems/names; default all')
    args = ap.parse_args()
    font_path = Path(args.font)
    if not font_path.exists():
        raise SystemExit('font not found: %s' % font_path)
    font = ImageFont.truetype(str(font_path), FONT_SIZE)
    label_font = (ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 16))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    preview = Path(args.preview); preview.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(Path(args.csv).open(encoding='utf-8-sig')))
    only = {x.strip().replace('.tga','').replace('.png','') for x in args.only.split(',') if x.strip()}
    report = []
    for row in rows:
        stem = row['image'].replace('.tga','')
        if only and stem not in only:
            continue
        src = SRC_DIR / (stem + '.png')
        original = Image.open(src).convert('RGBA')
        lines = split_lines(row['chinese'])
        centers = original_line_centers(original)
        rendered, info = render_image(src, lines, font, FONT_SIZE, centers)
        out_png = out / (stem + '.png')
        rendered.save(out_png)
        # TGA is also emitted for future packing; preview is PNG.
        rendered.save(out / (stem + '.tga'), format='TGA', compression=None)
        if only and stem in only:
            make_preview(original, rendered, preview / (stem + '_preview.png'), label_font)
        report.append({'image': row['image'], 'chinese': row['chinese'], 'font': str(font_path),
                       'font_size': FONT_SIZE, **info})
        print(stem, 'lines', len(lines), 'fit', 'ok')
    (HERE / 'render_report.json').write_text(json.dumps({'font': str(font_path), 'font_size': FONT_SIZE,
        'shadow': {'dilate': SHADOW_DILATE, 'blur': SHADOW_BLUR}, 'items': report}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('done ->', out)


if __name__ == '__main__':
    main()
