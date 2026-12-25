# -*- coding: utf-8 -*-
"""Remaining TGA_SCREEN_COMMON text images (runyuan75, style per original)."""
from __future__ import annotations
import argparse, csv
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'resource_unpack' / 'icons_ui' / 'TGA_SCREEN_COMMON'
DEFAULT_CSV = HERE / 'screen_common_rest_translations.csv'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_COMMON_REST') or '')


def split_lines(s):
    return [x.strip() for x in s.replace('\\n','\n').replace('[br]','\n').split('\n') if x.strip()]


def centered_layer(canvas_size, text, font, cx, cy, fill, stroke, sw=2, right_edge=None, glow=None):
    w, h = canvas_size
    tmp = Image.new('RGBA', (w * 2, h * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((20, 20), text, font=font, fill=fill, stroke_width=sw, stroke_fill=stroke)
    bb = tmp.getbbox()
    if not bb:
        return Image.new('RGBA', (w, h), (0, 0, 0, 0))
    glyph = tmp.crop(bb)
    gw, gh = glyph.size
    x = (right_edge - gw) if right_edge is not None else int(round(cx - gw / 2.0))
    y = int(round(cy - gh / 2.0))
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    layer.alpha_composite(glyph, (x, y))
    return layer


def blur_glow(layer, color, radius=4, opacity=0.55):
    alpha = layer.getchannel('A').filter(ImageFilter.GaussianBlur(radius))
    alpha = alpha.point(lambda v: int(v * opacity))
    glow = Image.new('RGBA', layer.size, (*color, 0))
    glow.putalpha(alpha)
    return glow


def render(row, bg_cache):
    stem = row['image'].replace('.tga','')
    src = Image.open(SRC/(stem+'.png')).convert('RGBA')
    w, h = src.size
    style = row['style']; size = int(row['font_size'])
    lines = split_lines(row['chinese'])
    font = ImageFont.truetype(str(FONT), size)
    if row['background'] == 'transparent':
        base = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    else:
        base = bg_cache[row['background']].convert('RGBA').copy()
    layers = []
    if style == 'dlog_btn':
        # top normal: dark olive + white outline; bottom selected: pink + white outline + pink glow
        top = centered_layer((w,h), lines[0], font, 104.5, 25.0, (58,52,29,255), (255,255,255,255), 2)
        bot = centered_layer((w,h), lines[0], font, 104.5, 74.5, (235,69,107,255), (255,255,255,255), 2)
        layers.append(blur_glow(bot, (250, 140, 180), 4, 0.35))
        layers += [top, bot]
    elif style == 'ban_orange':
        # transparent white background: orange fill, white outline; right aligned
        lay = centered_layer((w,h), lines[0], font, 0, 26.5, (212,107,18,255), (255,255,255,255), 2, right_edge=951)
        layers.append(lay)
    elif style == 'dark_white_outline':
        lay = centered_layer((w,h), lines[0], font, 290.5, 61.5, (54,48,26,255), (255,255,255,255), 2)
        layers.append(lay)
    elif style == 'reject_two_state':
        top = centered_layer((w,h), lines[0], font, 227.0, 45.5, (61,59,36,255), (242,151,161,255), 2)
        bot = centered_layer((w,h), lines[0], font, 227.0, 115.5, (235,70,110,255), (255,255,255,255), 2)
        layers.append(blur_glow(bot, (255, 120, 160), 4, 0.35))
        layers += [top, bot]
    elif style == 'bg2_instructions':
        # left block 2 lines, right block 3 lines; bottom-left square icon stays from clean bg
        if len(lines) != 5:
            raise ValueError('bg2 needs 5 lines')
        left_x, right_x = 350.0, 642.0
        ys = [303.5, 342.5, 382.5]
        layers.append(centered_layer((w,h), lines[0], font, left_x, ys[0], (50,45,20,255), (255,255,255,255), 2))
        layers.append(centered_layer((w,h), lines[1], font, left_x, ys[1], (50,45,20,255), (255,255,255,255), 2))
        for i in range(3):
            layers.append(centered_layer((w,h), lines[2+i], font, right_x, ys[i], (50,45,20,255), (255,255,255,255), 2))
    else:
        raise ValueError('unknown style ' + style)
    out = base
    for lay in layers:
        out = Image.alpha_composite(out, lay)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(DEFAULT_CSV))
    ap.add_argument('--out', default=str(HERE / 'out_rest'))
    ap.add_argument('--preview', default=str(HERE / 'preview_rest'))
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    prev = Path(args.preview); prev.mkdir(parents=True, exist_ok=True)
    bg_cache = {}
    for p in ['clean_bg_kaku.png','clean_bg_reject.png','clean_bg_bg2.png']:
        bg_cache[p] = Image.open(HERE/p).convert('RGBA')
    label = (ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    rows = list(csv.DictReader(Path(args.csv).open(encoding='utf-8-sig')))
    for row in rows:
        stem = row['image'].replace('.tga','')
        im = render(row, bg_cache)
        im.save(out/(stem+'.png'))
        im.save(out/(stem+'.tga'), format='TGA', compression=None)
        src = Image.open(SRC/(stem+'.png')).convert('RGBA')
        sheet = Image.new('RGB', (max(im.width,src.width)+20, im.height+src.height+80), (40,40,40)); d=ImageDraw.Draw(sheet)
        d.text((6,4), stem+' ORIGINAL', fill=(255,220,80), font=label); sheet.paste(_flat(src), (10,28))
        d.text((6,src.height+40), stem+' CN (FZ Lantingyuan)', fill=(150,240,150), font=label); sheet.paste(_flat(im), (10, src.height+64))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png')))
        print(stem, row['style'])
    print('done ->', out)


def _flat(im):
    bg = Image.new('RGBA', im.size, (40,40,40,255)); bg.alpha_composite(im.convert('RGBA')); return bg.convert('RGB')


if __name__ == '__main__':
    main()
