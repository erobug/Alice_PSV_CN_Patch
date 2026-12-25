# -*- coding: utf-8 -*-
"""Apply the local TGA asset pack (256? localized images) onto the original TGA archive.

The pack is an external local data pack (manifest.csv + per-category TGA files).
It is intentionally not committed because the repo does not ship localized game art.
If any UI asset is replaced, the mandatory opening notice caution asset must be
present and match the known hash; otherwise the build is refused.
"""
from __future__ import annotations
import csv, hashlib, json
from pathlib import Path
import qpk_codec
from hkt_names import read_hkt_tga

NOTICE_CATEGORY = 'TGA_SCREEN_TITLE'
NOTICE_NAME = 'caution'
NOTICE_SHA256 = '6454523033f4c05d512ecc0dfa930df5940655ff285d5ce285a0a39652a0b537'
NOTICE_TEXT = ('本补丁已在 GitHub 免费公开发布。\n'
               '如果有人向你收费出售本补丁，那么你被骗了。\n'
               '如果你明明可以从公开仓库获取，却选择从封闭社区获取——shame on you.')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def patch_tga_pack(game_dir, out_dir, pack_dir, progress=None):
    """Replace all entries listed in pack_dir/manifest.csv in the game's TGA archive.

    Requires the mandatory opening notice when any UI asset is changed.
    """
    if progress is None:
        progress = print
    game = Path(game_dir)
    data_dir = game / 'DATA' if (game / 'DATA').is_dir() else game
    pack = Path(pack_dir)
    manifest_path = pack / 'manifest.csv'
    if not manifest_path.is_file():
        raise FileNotFoundError('TGA pack manifest not found: %s' % manifest_path)
    rows = list(csv.DictReader(manifest_path.open(encoding='utf-8-sig')))
    if not rows:
        raise RuntimeError('TGA pack is empty')
    rowfiles = {}
    notice_raw = None
    for r in rows:
        cat, name = r['category'], r['name']
        raw = (pack / r['file']).read_bytes()
        if sha(raw) != r['sha256']:
            raise RuntimeError('TGA pack file hash mismatch: %s/%s' % (cat, name))
        rowfiles[(cat, name)] = raw
        if (cat, name) == (NOTICE_CATEGORY, NOTICE_NAME):
            notice_raw = raw
    if notice_raw is None:
        raise RuntimeError('UI changes refused: mandatory opening notice is missing from TGA pack')
    notice_sha = sha(notice_raw)
    if notice_sha != NOTICE_SHA256:
        raise RuntimeError('UI changes refused: opening notice hash mismatch (%s)' % notice_sha)

    idx_path = data_dir / 'TGA.QPI'; qpk_path = data_dir / 'TGA.QPK'
    idx = idx_path.read_bytes(); data = qpk_path.read_bytes()
    entries = qpk_codec.parse(idx, data)
    live = [e for e in entries if e['live']]
    cats, names = read_hkt_tga(game / 'IDX' / 'DATA0.HKT')
    if len(names) != len(live):
        raise RuntimeError('HKT TGA names %d != TGA live entries %d' % (len(names), len(live)))
    target_pos = {}
    pos = 0
    for cat, ns in cats:
        for j, n in enumerate(ns):
            target_pos[(cat, n)] = pos + j
        pos += len(ns)
    repl = {}
    for (cat, name), raw in rowfiles.items():
        pos = target_pos.get((cat, name))
        if pos is None:
            raise RuntimeError('TGA pack asset not in HKT: %s/%s' % (cat, name))
        repl[live[pos]['index']] = raw
    new_idx, new_data, _ = qpk_codec.build(idx, data, repl)
    new_live = [e for e in qpk_codec.parse(new_idx, new_data) if e['live']]
    for (cat, name), raw in rowfiles.items():
        pos = target_pos[(cat, name)]
        if new_live[pos]['raw'] != raw:
            raise RuntimeError('TGA pack verify failed: %s/%s' % (cat, name))
    changed = {live[target_pos[(cat, name)]]['index'] for (cat, name) in rowfiles}
    for i, (old, new) in enumerate(zip(live, new_live)):
        if old['index'] not in changed and old['raw'] != new['raw']:
            raise RuntimeError('untouched TGA entry changed at %d' % i)
    out = Path(out_dir); out_data = out / 'DATA'; out_data.mkdir(parents=True, exist_ok=True)
    (out_data / 'TGA.QPI').write_bytes(new_idx)
    (out_data / 'TGA.QPK').write_bytes(new_data)
    # Optional external CSV-UI localization (system menu descriptions).
    csv_note = None
    csv_file = pack / 'csv_sysmenu_desc.bin'
    if csv_file.is_file():
        cidx = (data_dir / 'CSV.QPI').read_bytes(); cdata = (data_dir / 'CSV.QPK').read_bytes()
        craw = csv_file.read_bytes()
        cnew_idx, cnew_data, _ = qpk_codec.build(cidx, cdata, {11: craw})
        clive = [e for e in qpk_codec.parse(cidx, cdata) if e['live']]
        cnlive = [e for e in qpk_codec.parse(cnew_idx, cnew_data) if e['live']]
        # target entry by codec index 11, not list position
        if next(e for e in qpk_codec.parse(cnew_idx, cnew_data) if e['live'] and e['index'] == 11)['raw'] != craw:
            raise RuntimeError('CSV UI description verify failed')
        for ce_old, ce_new in zip(clive, cnlive):
            if ce_old['index'] != 11 and ce_old['raw'] != ce_new['raw']:
                raise RuntimeError('untouched CSV entry changed')
        (out_data / 'CSV.QPI').write_bytes(cnew_idx)
        (out_data / 'CSV.QPK').write_bytes(cnew_data)
        csv_note = {'changed_entries': 1, 'CSV.QPI': {'size': len(cnew_idx), 'sha256': hashlib.sha256(cnew_idx).hexdigest()},
                    'CSV.QPK': {'size': len(cnew_data), 'sha256': hashlib.sha256(cnew_data).hexdigest()},
                    'assets': ['system_menu_descriptions']}
    notice = {
        'required': True, 'present': True, 'asset': NOTICE_CATEGORY + '/' + NOTICE_NAME,
        'sha256': notice_sha, 'expected_sha256': NOTICE_SHA256, 'text': NOTICE_TEXT,
    }
    report = {
        'source_game': str(game), 'changed_assets': len(rowfiles),
        'qpk_live_entries': len(live),
        'TGA.QPI': {'size': len(new_idx), 'sha256': hashlib.sha256(new_idx).hexdigest()},
        'TGA.QPK': {'size': len(new_data), 'sha256': hashlib.sha256(new_data).hexdigest()},
        'pack': str(pack), 'opening_notice': notice, 'csv_ui': csv_note,
        'assets': [{'category': c, 'name': n, 'sha256': sha(raw)} for (c, n), raw in rowfiles.items()],
    }
    reports = out / 'reports'; reports.mkdir(parents=True, exist_ok=True)
    (reports / 'tga-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      TGA pack: replaced %d entries; opening notice verified; QPI=%s QPK=%s' % (
        len(rowfiles), report['TGA.QPI']['sha256'][:16], report['TGA.QPK']['sha256'][:16]))
    return report
