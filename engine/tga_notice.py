# -*- coding: utf-8 -*-
"""Generate the mandatory custom caution notice as a TGA asset (fallback path)."""
from __future__ import annotations
import io, hashlib, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import qpk_codec
from hkt_names import read_hkt_tga, resolve_psv_dirs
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


def render_tga_notice(game_dir, font_path, progress=None, live_entries=None, categories=None,
                      src_qpi=None, src_qpk=None):
    """Render the mandatory opening notice TGA via single-entry random-access extraction.

    Returns (codec_index, raw_tga_bytes, notice_info).
    """
    if progress is None:
        progress = print
    _, data_dir, hkt = resolve_psv_dirs(game_dir)
    qpi_path = Path(src_qpi) if src_qpi else (data_dir / 'TGA.QPI')
    qpk_path = Path(src_qpk) if src_qpk else (data_dir / 'TGA.QPK')
    if categories is None:
        categories, _ = read_hkt_tga(hkt)
    if live_entries is None:
        _, entries = qpk_codec.parse_index_file(qpi_path, qpk_path)
        live_entries = [e for e in entries if e['live']]
    pos = 0
    target = None
    for cat, ns in categories:
        for j, n in enumerate(ns):
            if cat == NOTICE_CATEGORY and n == NOTICE_NAME:
                target = pos + j
        pos += len(ns)
    if target is None:
        raise RuntimeError('caution asset not found')
    codec_index = live_entries[target]['index']
    orig_raw = qpk_codec.extract_entries_from_files(qpi_path, qpk_path, [codec_index])[codec_index]
    src = Image.open(io.BytesIO(orig_raw)).convert('RGBA')
    out_im = _notice_image(src, font_path)
    buf = io.BytesIO()
    out_im.save(buf, format='TGA', compression=None)
    raw = buf.getvalue()
    sha256_hex = hashlib.sha256(raw).hexdigest()
    notice_info = {
        'required': True,
        'present': True,
        'asset': NOTICE_CATEGORY + '/' + NOTICE_NAME,
        'live_pos': target,
        'codec_index': codec_index,
        'sha256': sha256_hex,
        'expected_sha256': sha256_hex,
        'text': NOTICE_TEXT,
    }
    return codec_index, raw, notice_info


def patch_tga_notice(out_dir, game_dir, font_path, progress=None):
    if progress is None:
        progress = print
    out = Path(out_dir)
    out_data = out / 'DATA'
    qpi_path = out_data / 'TGA.QPI'
    qpk_path = out_data / 'TGA.QPK'
    codec_index, raw, notice_info = render_tga_notice(
        game_dir, font_path, progress=progress, src_qpi=qpi_path, src_qpk=qpk_path)
    res = qpk_codec.build_stream(qpi_path, qpk_path, qpi_path, qpk_path, {codec_index: raw}, verify=True)
    report_path = out / 'reports' / 'tga-report.json'
    report = json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {}
    report['changed_assets'] = int(report.get('changed_assets', 0)) + 1
    report['TGA.QPI'] = res['qpi']
    report['TGA.QPK'] = res['qpk']
    report['opening_notice'] = notice_info
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      TGA notice: generated mandatory opening notice; QPI=%s QPK=%s' % (
        report['TGA.QPI']['sha256'][:16], report['TGA.QPK']['sha256'][:16]))
    return report
