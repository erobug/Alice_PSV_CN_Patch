# -*- coding: utf-8 -*-
"""Generate the mandatory custom caution notice as a TGA asset (fallback path)."""
from __future__ import annotations
import io, hashlib, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import qpk_codec
from hkt_names import read_hkt_tga
NOTICE_CATEGORY = 'TGA_SCREEN_TITLE'
NOTICE_NAME = 'caution'
NOTICE_TEXT = ('本补丁已在 GitHub 免费公开发布。\n'
               '如果有人向你收费出售本补丁，那么你被骗了。\n'
               '如果你明明可以从公开仓库获取，却选择从封闭社区获取——shame on you.')

W, H = 960, 545
SS = 2
WHITE = (255, 255, 255, 255)
GREEN = (50, 240, 90, 255)
RED = (255, 35, 35, 255)
LINES = [
    [('本补丁已在 GitHub ', WHITE), ('免费', GREEN), ('公开发布。', WHITE)],
    [('如果有人向你', WHITE), ('收费', RED), ('出售本补丁，那么你', WHITE), ('被骗', RED), ('了。', WHITE)],
    [('如果你明明可以从', WHITE), ('公开仓库', GREEN), ('获取，却选择从', WHITE), ('封闭社区', RED), ('获取——', WHITE), ('shame on you', RED), ('.', WHITE)],
]


def _notice_image(src, font_path):
    base = src.convert('RGBA').copy()
    for y in range(180, 350):
        base.paste(src.crop((0, y - 135, W, y - 134)), (0, y))
    font = ImageFont.truetype(str(font_path), 26 * SS)
    canvas = Image.new('RGBA', (W * SS, H * SS), (0, 0, 0, 0))
    asc, desc = font.getmetrics(); line_h = asc + desc; spacing = 52 * SS
    top = (H * SS - (line_h + spacing * 2)) // 2
    for li, spans in enumerate(LINES):
        text = ''.join(s for s, _ in spans)
        width = font.getlength(text)
        x = (W * SS - width) / 2; y = top + li * spacing
        glow = Image.new('L', (W * SS, H * SS), 0); gd = ImageDraw.Draw(glow)
        gd.text((x, y), text, font=font, fill=255, stroke_width=8, stroke_fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.85))
        bl = Image.new('RGBA', (W * SS, H * SS), (0, 0, 0, 0)); bl.putalpha(glow)
        canvas = Image.alpha_composite(canvas, bl)
        black = Image.new('RGBA', (W * SS, H * SS), (0, 0, 0, 0)); bd = ImageDraw.Draw(black)
        bd.text((x, y), text, font=font, fill=(0, 0, 0, 255), stroke_width=8, stroke_fill=(0, 0, 0, 255))
        canvas = Image.alpha_composite(canvas, black)
        draw = ImageDraw.Draw(canvas); off = 0.0
        for s, c in spans:
            draw.text((x + off, y), s, font=font, fill=c); off += font.getlength(s)
    return Image.alpha_composite(base, canvas.resize((W, H), Image.Resampling.LANCZOS))


def patch_tga_notice(out_dir, game_dir, font_path, progress=None):
    if progress is None:
        progress = print
    game = Path(game_dir)
    data_dir = game / 'DATA' if (game / 'DATA').is_dir() else game
    out = Path(out_dir); out_data = out / 'DATA'
    idx = (out_data / 'TGA.QPI').read_bytes(); data = (out_data / 'TGA.QPK').read_bytes()
    live = [e for e in qpk_codec.parse(idx, data) if e['live']]
    cats, names = read_hkt_tga(game / 'IDX' / 'DATA0.HKT')
    pos = 0; target = None
    for cat, ns in cats:
        for j, n in enumerate(ns):
            if cat == NOTICE_CATEGORY and n == NOTICE_NAME:
                target = pos + j
        pos += len(ns)
    if target is None:
        raise RuntimeError('caution asset not found')
    src = Image.open(io.BytesIO(live[target]['raw'])).convert('RGBA')
    out_im = _notice_image(src, font_path)
    buf = io.BytesIO(); out_im.save(buf, format='TGA', compression=None)
    raw = buf.getvalue()
    new_idx, new_data, _ = qpk_codec.build(idx, data, {live[target]['index']: raw})
    new_live = [e for e in qpk_codec.parse(new_idx, new_data) if e['live']]
    if new_live[target]['raw'] != raw:
        raise RuntimeError('notice verify failed')
    (out_data / 'TGA.QPI').write_bytes(new_idx); (out_data / 'TGA.QPK').write_bytes(new_data)
    report_path = out / 'reports' / 'tga-report.json'
    report = json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {}
    report['changed_assets'] = int(report.get('changed_assets', 0)) + 1
    report['TGA.QPI'] = {'size': len(new_idx), 'sha256': hashlib.sha256(new_idx).hexdigest()}
    report['TGA.QPK'] = {'size': len(new_data), 'sha256': hashlib.sha256(new_data).hexdigest()}
    report['opening_notice'] = {'required': True, 'present': True, 'asset': NOTICE_CATEGORY + '/' + NOTICE_NAME,
                                'sha256': hashlib.sha256(raw).hexdigest(), 'text': NOTICE_TEXT}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      TGA notice: generated mandatory opening notice; QPI=%s QPK=%s' % (
        report['TGA.QPI']['sha256'][:16], report['TGA.QPK']['sha256'][:16]))
    return report
