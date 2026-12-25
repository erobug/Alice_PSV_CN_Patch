# -*- coding: utf-8 -*-
"""Render the 12 shared-background TGA_SCREEN_COMMON 726x214 panels.

The shared no-text background was built by taking, per pixel, the minimum-alpha
member across the 12 original images (white text/outline has alpha 255 while the
pink panel background has alpha 217).  Chinese text is then drawn on that clean
background using 方正锐正圆 简 Bold (user-selected for this 12-panel group).
"""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'resource_unpack' / 'icons_ui' / 'TGA_SCREEN_COMMON'
BG = HERE / 'clean_bg_726x214.png'
DEFAULT_CSV = HERE / 'screen_common_726_translations.csv'
DEFAULT_FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_COMMON') or '')
STROKE = 2
FILL_RGB = (50, 45, 20)
STROKE_RGB = (255, 255, 255)
SHADOW_BLUR = 2


def split_lines(text):
    return [x.strip() for x in text.replace('\\n', '\n').replace('[br]', '\n').split('\n') if x.strip()]


def line_centers(im):
    w, h = im.size
    px = im.load()
    rows = []
    for y in range(h):
        xs = [x for x in range(w) if px[x, y][3] > 240 and min(px[x, y][:3]) > 235]
        rows.append((min(xs), max(xs)) if xs else None)
    segs = []
    st = prev = None
    for y, v in enumerate(rows):
        if v:
            if st is None:
                st = prev = y
            elif y == prev + 1:
                prev = y
            else:
                segs.append((st, prev)); st = prev = y
    if st is not None:
        segs.append((st, prev))
    merged = []
    for s, e in segs:
        if merged and s - merged[-1][1] <= 5:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    out = []
    for s, e in merged:
        ys = []
        for y in range(s, e + 1):
            if any(px[x, y][3] > 240 and min(px[x, y][:3]) > 235 for x in range(w)):
                ys.append(y)
        if ys:
            out.append((min(ys) + max(ys)) / 2.0)
    return out


def render_one(src, bg, lines, font, size, centers):
    w, h = bg.size
    if len(lines) != len(centers):
        raise ValueError('%s: lines=%d original=%d' % (src.name, len(lines), len(centers)))
    text = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(text)
    placed = []
    for line, cy in zip(lines, centers):
        tmp = Image.new('L', (w * 4, h * 2), 0)
        dt = ImageDraw.Draw(tmp)
        dt.text((10, 10), line, font=font, fill=255, stroke_width=STROKE, stroke_fill=255)
        bb = tmp.getbbox()
        if not bb:
            continue
        glyph = tmp.crop(bb)
        gw, gh = glyph.size
        x = int(round(w / 2.0 - gw / 2.0)); y = int(round(cy - gh / 2.0))
        if x < 0 or y < 0 or x + gw > w or y + gh > h:
            raise ValueError('%s: line overflow %r (%dx%d at %d,%d)' % (src.name, line, gw, gh, x, y))
        # draw via high-res mask for antialias
        white = Image.new('RGBA', (gw, gh), (255, 255, 255, 0))
        white.putalpha(glyph)
        # stroke/outline layer: draw text with dark stroke, then white fill
        layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        dl = ImageDraw.Draw(layer)
        dl.text((w/2.0, cy), line, font=font, fill=(*FILL_RGB, 255),
                stroke_width=STROKE, stroke_fill=(*STROKE_RGB, 255), anchor='mm')
        # We use the layer's own bbox to align to the ink center (same as mask placement).
        lb = layer.getbbox()
        if lb:
            lw, lh = lb[2]-lb[0], lb[3]-lb[1]
            # shift the layer so its ink centers exactly at (w/2, cy)
            layer = layer.crop(lb)
            text.alpha_composite(layer, (int(round(w/2.0 - lw/2.0)), int(round(cy - lh/2.0))))
        placed.append({'line': line, 'center_y': cy, 'width': gw, 'height': gh})
    out = Image.alpha_composite(bg.convert('RGBA'), text)
    return out, {'size': [w, h], 'lines': placed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(DEFAULT_CSV))
    ap.add_argument('--font', default=str(DEFAULT_FONT))
    ap.add_argument('--out', default=str(HERE / 'out_726'))
    ap.add_argument('--preview', default=str(HERE / 'preview_726'))
    ap.add_argument('--only', default='')
    args = ap.parse_args()
    font_path = Path(args.font)
    if not font_path.exists():
        raise SystemExit('font not found: ' + str(font_path))
    bg = Image.open(BG).convert('RGBA')
    out_dir = Path(args.out); out_dir.mkdir(parents=True, exist_ok=True)
    prev_dir = Path(args.preview); prev_dir.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(Path(args.csv).open(encoding='utf-8-sig')))
    only = {x.strip().replace('.tga','') for x in args.only.split(',') if x.strip()}
    label_font = (ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 20))
    for row in rows:
        stem = row['image'].replace('.tga','')
        if only and stem not in only:
            continue
        src_im = Image.open(SRC / (stem + '.png')).convert('RGBA')
        size = int(row['font_size'])
        font = ImageFont.truetype(str(font_path), size)
        lines = split_lines(row['chinese'])
        out, info = render_one(SRC / (stem + '.png'), bg, lines, font, size, line_centers(src_im))
        out.save(out_dir / (stem + '.png'))
        out.save(out_dir / (stem + '.tga'), format='TGA', compression=None)
        # original + new preview
        W = bg.width + 20; H = bg.height*2 + 70
        sheet = Image.new('RGB', (W, H), (40,40,40)); sd = ImageDraw.Draw(sheet)
        sd.text((6,4), 'ORIGINAL', fill=(255,220,80), font=label_font)
        sheet.paste(_flat(src_im), (10,30))
        sd.text((6,bg.height+40), 'CN (ruizhengyuan, clean bg)', fill=(150,240,150), font=label_font)
        sheet.paste(_flat(out), (10, bg.height+66))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev_dir / (stem + '_preview.png')))
        print(stem, 'size', size, 'lines', len(lines))
    print('done ->', out_dir)


def _flat(im):
    bg = Image.new('RGBA', im.size, (40,40,40,255)); bg.alpha_composite(im.convert('RGBA')); return bg.convert('RGB')


if __name__ == '__main__':
    main()
