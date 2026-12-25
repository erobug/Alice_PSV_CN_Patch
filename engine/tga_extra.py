# -*- coding: utf-8 -*-
"""Programmatic generation of the extra TGA assets (no pre-rendered image files).

The renderer scripts in engine/tga_render are executed against original game TGA
resources materialized in a temporary workspace.  Clean backgrounds needed by the
scripts are reconstructed from the original images; only fonts and the scripts are
inputs.  The only fixed image asset retained by the build is the original game TGA.
"""
from __future__ import annotations
import csv, hashlib, json, os, shutil, sys, tempfile
from pathlib import Path
from PIL import Image
import numpy as np
import qpk_codec
from hkt_names import read_hkt_tga
from ce_native import StandardCp932

HERE = Path(__file__).resolve().parent
_BASE = Path(getattr(sys, '_MEIPASS', HERE))
RENDER = _BASE / 'tga_render' if (_BASE / 'tga_render').is_dir() else HERE / 'tga_render'
REPO = HERE.parent
TITLE_CATS = ('TGA_SCREEN_COMMON', 'TGA_SCREEN_SYSMENU', 'TGA_SCREEN_TITLE')
BG_CATS = ('TGA_EVENT_BGIMAGE',)
CG_CATS = ('TGA_EVENT_CG',)

# System-menu item descriptions (CSV.QPI/QPK live entry 11).
CSV_TRANS = {
    'ゲームの進行内容を保存します': '保存游戏进度',
    'セーブした場所からゲームを再開します': '从存档位置继续游戏',
    'フォント・文字表示・自動ページ送りの速度を設定します': '设置字体、文字显示和自动翻页速度',
    '選択肢・好感度アニメ・主人公の表示を設定します': '设置选项、好感度动画和主人公显示',
    'スキップに関する項目を設定します': '设置与跳过相关的项目',
    'ゲームで流れる各種サウンドの音量を設定します': '设置游戏中播放的各种声音的音量',
    'キャラクターごとの音量を設定します': '设置每个角色的音量',
    'タイトル画面に戻ります': '返回标题画面',
    '表示するテキストのフォントを設定します': '设置显示文本的字体',
    'テキストの表示速度を設定します': '设置文本显示速度',
    '自動ページ送りの待ち時間を設定します': '设置自动翻页的等待时间',
    '既読選択肢の表示変更を設定します': '设置已读选项的显示更改',
    '好感度の上昇時に再生されるアニメを設定します': '设置好感度上升时播放的动画',
    'ウィンドウ上の主人公の表示を設定します': '设置窗口中主人公的显示',
    '文章をスキップさせる範囲を設定します': '设置跳过文章的范围',
    '選択肢通過後の自動スキップの継続を設定します': '设置通过选项后自动跳过是否继续',
    'キャラクター音声の再生を設定します': '设置角色语音的播放',
    'システム音の音量を設定します': '设置系统音的音量',
    'ＢＧＭの音量を設定します': '设置BGM的音量',
    '効果音の音量を設定します': '设置音效的音量',
    'ブラッドのボイス音量を設定します': '设置布拉德的语音音量',
    'エリオットのボイス音量を設定します': '设置艾略特的语音音量',
    'ディー＆ダムのボイス音量を設定します': '设置迪＆达姆的语音音量',
    'ビバルディのボイス音量を設定します': '设置维瓦尔第的语音音量',
    'ペーターのボイス音量を設定します': '设置彼得的语音音量',
    'エースのボイス音量を設定します': '设置艾斯的语音音量',
    'ゴーランドのボイス音量を設定します': '设置戈兰德的语音音量',
    'ボリスのボイス音量を設定します': '设置鲍里斯的语音音量',
    'ユリウスのボイス音量を設定します': '设置尤利乌斯的语音音量',
    'ナイトメアのボイス音量を設定します': '设置奈特梅尔的语音音量',
    'モブのボイス音量を設定します': '设置路人的语音音量',
}


def _min_alpha(paths):
    arrs = [np.array(Image.open(p).convert('RGBA')) for p in paths]
    a = np.stack([x[:, :, 3] for x in arrs], 0)
    idx = a.argmin(0)
    out = np.zeros_like(arrs[0]); h, w = a.shape[1:]
    for y in range(h):
        for x in range(w):
            out[y, x] = arrs[int(idx[y, x])][y, x]
    return Image.fromarray(out, 'RGBA')


def _inpaint_pair(im, mask, radius=3):
    import cv2
    rgb = cv2.inpaint(im[:, :, :3], mask, radius, cv2.INPAINT_TELEA)
    al = cv2.inpaint(im[:, :, 3], mask, radius, cv2.INPAINT_TELEA)
    return np.dstack([rgb, al])


def _helper_common_726(work):
    sc = work / 'resource_unpack/icons_ui/TGA_SCREEN_COMMON'
    rows = list(csv.DictReader((work / 'image_screen_common/screen_common_726_translations.csv').open(encoding='utf-8-sig')))
    _min_alpha([sc / r['image'].replace('.tga', '.png') for r in rows]).save(work / 'image_screen_common/clean_bg_726x214.png')


def _helper_common_rest(work):
    import cv2
    sc = work / 'resource_unpack/icons_ui/TGA_SCREEN_COMMON'
    # kaku: inpaint the old text inside the periodic pink pattern
    im = np.array(Image.open(sc / 'sys_name_kaku.png').convert('RGBA'))
    yy, xx = np.indices(im.shape[:2]); lum = im[:, :, :3].astype(int).sum(2) / 3
    m = ((yy >= 40) & (yy <= 130) & (xx >= 110) & (xx <= 510) & ((lum < 150) | (lum > 245))).astype(np.uint8) * 255
    m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2)
    Image.fromarray(_inpaint_pair(im, m), 'RGBA').save(work / 'image_screen_common/clean_bg_kaku.png')
    # reject: horizontal interpolation across the old text
    im = np.array(Image.open(sc / 'sys_name_reject.png').convert('RGBA')).astype(np.float32)
    out = im.copy()
    for (x0, x1, y0, y1) in [(155, 315, 20, 70), (155, 315, 90, 140)]:
        for y in range(y0, min(y1, im.shape[0])):
            c0 = im[y, max(0, x0 - 1)]; c1 = im[y, min(im.shape[1] - 1, x1 + 1)]
            for x in range(x0, min(x1, im.shape[1])):
                t = (x - (x0 - 1)) / ((x1 + 1) - (x0 - 1)) if x1 + 1 > x0 - 1 else 0
                out[y, x] = c0 * (1 - t) + c1 * t
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGBA').save(work / 'image_screen_common/clean_bg_reject.png')
    # bg2: use the text-free corresponding area of sys_name_bg
    base = np.array(Image.open(sc / 'sys_name_bg2.png').convert('RGBA'))
    donor = np.array(Image.open(sc / 'sys_name_bg.png').convert('RGBA'))
    out = base.copy(); out[270:430, 250:780, :] = donor[270:430, 250:780, :]
    Image.fromarray(out, 'RGBA').save(work / 'image_screen_common/clean_bg_bg2.png')


def _helper_sysmenu(work):
    import cv2
    ss = work / 'resource_unpack/icons_ui/TGA_SCREEN_SYSMENU'
    # first five centred buttons: horizontal interpolation / transparent top
    im = np.array(Image.open(ss / 'sys_btn01.png').convert('RGBA')).astype(np.float32)
    out = im.copy(); out[15:61, 220:346, :] = 0
    for y in range(68, 113):
        x0, x1 = 220, 346; c0 = im[y, x0 - 1]; c1 = im[y, x1]
        for x in range(x0, x1):
            t = (x - (x0 - 1)) / ((x1) - (x0 - 1)); out[y, x] = c0 * (1 - t) + c1 * t
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGBA').save(work / 'image_screen_sysmenu/clean_btn01_05.png')
    # small buttons 06-10: transparent top + filled bottom bar, keeping the original border
    src = np.array(Image.open(ss / 'sys_btn06.png').convert('RGBA'))
    out = np.zeros_like(src); out[32:, :, :] = src[32:, :, :]
    out[34:62, 2:102, :] = (226, 88, 130, 179)
    Image.fromarray(out, 'RGBA').save(work / 'image_screen_sysmenu/clean_btn06_10.png')
    # bgm/voice left buttons: bottom state from sys_check01
    base = Image.new('RGBA', (236, 156), (0, 0, 0, 0))
    base.alpha_composite(Image.open(ss / 'sys_check01.png').convert('RGBA'), (0, 78))
    base.save(work / 'image_screen_sysmenu/clean_btn_bgm_voice.png')
    # vname: clear the old mob name, inpainting both colour and alpha
    im = np.array(Image.open(ss / 'sys_vname_cha99.png').convert('RGBA'))
    yy, xx = np.indices(im.shape[:2]); lum = im[:, :, :3].astype(int).sum(2) / 3
    m = (((yy >= 15) & (yy <= 70) | (yy >= 90) & (yy <= 145)) & (xx >= 125) & (xx <= 230) & ((lum < 150) | (lum > 245))).astype(np.uint8) * 255
    m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2)
    Image.fromarray(_inpaint_pair(im, m), 'RGBA').save(work / 'image_screen_sysmenu/vname_clean_cha99.png')


def _extract_originals(game, work, names_by_category):
    data = game / 'DATA'
    entries = [e for e in qpk_codec.parse((data/'TGA.QPI').read_bytes(), (data/'TGA.QPK').read_bytes()) if e['live']]
    cats, names = read_hkt_tga(game/'IDX'/'DATA0.HKT')
    pos = 0; target = {}
    for cat, ns in cats:
        for j, n in enumerate(ns):
            target[(cat, n)] = pos + j
        pos += len(ns)
    group = {'TGA_SCREEN_COMMON':'icons_ui','TGA_SCREEN_SYSMENU':'icons_ui','TGA_SCREEN_TITLE':'icons_ui',
             'TGA_EVENT_BGIMAGE':'backgrounds','TGA_EVENT_CG':'cg'}
    for cat, nameset in names_by_category.items():
        for n in nameset:
            p = target.get((cat, n))
            if p is None:
                raise RuntimeError('original TGA missing: %s/%s' % (cat, n))
            im = Image.open(__import__('io').BytesIO(entries[p]['raw'])).convert('RGBA')
            d = work / 'resource_unpack' / group[cat] / cat; d.mkdir(parents=True, exist_ok=True)
            im.save(d / (n + '.png'))
            if cat == 'TGA_EVENT_BGIMAGE' and n.startswith('eff_text'):
                ex = work / 'extract_tga'; ex.mkdir(exist_ok=True)
                im.save(ex / (n + '.png'))


def _read_names(work):
    common = []
    for f in ['screen_common_726_translations.csv','screen_common_rest_translations.csv']:
        for r in csv.DictReader((work/'image_screen_common'/f).open(encoding='utf-8-sig')):
            common.append(r['image'].replace('.tga',''))
    sys_ = []
    for f in ['screen_sysmenu_translations.csv','screen_sysbtn_center_translations.csv','screen_sysbtn_scene_translations.csv','screen_plate_translations.csv','screen_top_translations.csv','screen_vname_translations.csv']:
        for r in csv.DictReader((work/'image_screen_sysmenu'/f).open(encoding='utf-8-sig')):
            sys_.append(r['image'].replace('.tga',''))
    sys_.append('sys_reset')
    eff = [r['image'].replace('.tga','') for r in csv.DictReader((work/'image_eff_text/eff_text_translations.csv').open(encoding='utf-8-sig'))]
    eve = [Path(r['filename']).stem for r in csv.DictReader((work/'image_eve_samples/eye_eve_texts.csv').open(encoding='utf-8-sig')) if r['filename'].startswith('eye_eve_')]
    return common, sys_, eff, eve


def _run_script(path, argv_extra=None, env=None):
    import runpy
    old_argv = sys.argv[:]
    old_path = sys.path[:]
    try:
        sys.argv = [str(path)] + list(argv_extra or [])
        sys.path.insert(0, str(Path(path).parent))
        if env:
            os.environ.update(env)
        runpy.run_path(str(path), run_name='__main__')
    finally:
        sys.argv = old_argv
        sys.path[:] = old_path


def _run_renderers(work, fonts):
    env = {'ALICE_FONT_IMG_COMMON': str(fonts['img_common']), 'ALICE_FONT_IMG_COMMON_REST': str(fonts['img_common_rest']),
           'ALICE_FONT_IMG_SYSMENU': str(fonts['img_sysmenu']), 'ALICE_FONT_IMG_EVE': str(fonts['img_eve']),
           'ALICE_FONT_IMG_EFF': str(fonts['img_eff'])}
    # run (tree setup and helper generation already done by patch_tga_extra)
    _run_script(work/'image_screen_common/render_screen_common_726.py', env=env)
    _run_script(work/'image_screen_common/render_screen_common_rest.py', env=env)
    for s in ['render_sys_btn.py','render_sys_btn_center.py','render_sys_btn_scene.py','render_sys_plate.py','render_sys_reset.py','render_sys_top.py','render_sys_vname.py']:
        _run_script(work/'image_screen_sysmenu'/s, env=env)
    _run_script(work/'image_eff_text/render_eff_text.py', env=env)
    _run_script(work/'image_eve/render_all.py', env=env)


def _patch_csv_desc(game, out, transport_path, progress):
    import sys
    transport = json.loads(Path(transport_path).read_text(encoding='utf-8'))
    carriers = {k: bytes.fromhex(v['bytes']) for k, v in transport['carriers'].items()}
    nc = StandardCp932()
    def enc(text):
        b = bytearray()
        for ch in text:
            x = carriers.get(ch)
            if x is None: x = nc.encode_char(ch)
            if x is None: raise ValueError('cannot encode U+%04X' % ord(ch))
            b.extend(x)
        return bytes(b)
    data_dir = game/'DATA'
    idx = (data_dir/'CSV.QPI').read_bytes(); data = (data_dir/'CSV.QPK').read_bytes()
    live = [e for e in qpk_codec.parse(idx, data) if e['live']]
    target = next(e for e in live if e['index'] == 11)
    text = target['raw'].decode('cp932')
    for old, new in CSV_TRANS.items():
        if text.count(old) != 1: raise RuntimeError('CSV replacement count %d: %r' % (text.count(old), old))
        text = text.replace(old, new)
    raw = enc(text)
    nidx, ndata, _ = qpk_codec.build(idx, data, {11: raw})
    nlive = [e for e in qpk_codec.parse(nidx, ndata) if e['live']]
    if next(e for e in nlive if e['index'] == 11)['raw'] != raw: raise RuntimeError('CSV verify failed')
    for a, b in zip(live, nlive):
        if a['index'] != 11 and a['raw'] != b['raw']: raise RuntimeError('untouched CSV changed')
    (out/'DATA').mkdir(parents=True, exist_ok=True)
    (out/'DATA'/'CSV.QPI').write_bytes(nidx); (out/'DATA'/'CSV.QPK').write_bytes(ndata)
    return {'changed_entries':1, 'CSV.QPI':{'size':len(nidx),'sha256':hashlib.sha256(nidx).hexdigest()}, 'CSV.QPK':{'size':len(ndata),'sha256':hashlib.sha256(ndata).hexdigest()}}


def patch_tga_extra(game_dir, out_dir, fonts, progress=None):
    if progress is None: progress = print
    game = Path(game_dir); data = game/'DATA' if (game/'DATA').is_dir() else game
    out = Path(out_dir)
    # use a temp work dir; original game TGA is never modified
    tmp_root = Path(tempfile.mkdtemp(prefix='alice_tga_'))
    try:
        work = tmp_root
        # names
        # read CSVs from local copies in work after copy; create renderer tree first
        for name in ['eff_text','eye_eve','screen_common','screen_sysmenu']:
            shutil.copytree(RENDER/name, work/name)
        # Need the CSV files for name discovery: use RENDER copies directly, but renderer copy will later be moved.
        # create names before moving is awkward; just use RENDER paths now
        # Write helper code requires work/image_screen_*; create by moving copies now
        # (do the same tree setup as _run_renderers, then helper step)
        shutil.move(str(work/'screen_common'), str(work/'image_screen_common'))
        shutil.move(str(work/'screen_sysmenu'), str(work/'image_screen_sysmenu'))
        shutil.move(str(work/'eff_text'), str(work/'image_eff_text'))
        shutil.move(str(work/'eye_eve'), str(work/'image_eve'))
        (work/'image_eve_samples').mkdir(exist_ok=True)
        shutil.copy2(RENDER/'eye_eve'/'eye_eve_texts.csv', work/'image_eve_samples'/'eye_eve_texts.csv')
        common, sysnames, eff, eve = _read_names(work)
        names = {'TGA_SCREEN_COMMON': set(common) | {'sys_name_bg'}, 'TGA_SCREEN_SYSMENU': set(sysnames) | {'sys_check01','sys_top_bg99'}, 'TGA_SCREEN_TITLE': {'caution'},
                 'TGA_EVENT_BGIMAGE': set(eff) | {'map_bg_a','map_bg_b','map_bg_c'}, 'TGA_EVENT_CG': set(eve)}
        _extract_originals(game, work, names)
        _helper_common_726(work); _helper_common_rest(work); _helper_sysmenu(work)
        _run_renderers(work, fonts)
        # map prompt (pure procedural, Gemini-authored)
        from tga_map_prompt import render_map_prompt
        mapdir = work/'image_map_prompt/out'; mapdir.mkdir(parents=True, exist_ok=True)
        for n in ['map_bg_a','map_bg_b','map_bg_c']:
            src = work/'resource_unpack/backgrounds/TGA_EVENT_BGIMAGE'/(n+'.png')
            im = Image.open(src).convert('RGBA')
            render_map_prompt(im, fonts['img_map_prompt']).save(mapdir/(n+'.tga'), format='TGA', compression=None)
        # collect generated TGA paths
        outputs = {}
        dirs = [
            ('image_screen_common/out_726', 'TGA_SCREEN_COMMON'),
            ('image_screen_common/out_rest', 'TGA_SCREEN_COMMON'),
            ('image_screen_sysmenu/out_btn12', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_btn_center', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_btn_scene', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_plate', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_reset', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_top', 'TGA_SCREEN_SYSMENU'),
            ('image_screen_sysmenu/out_vname', 'TGA_SCREEN_SYSMENU'),
            ('image_eff_text/out', 'TGA_EVENT_BGIMAGE'),
            ('image_eve/out', 'TGA_EVENT_CG'),
            ('image_map_prompt/out', 'TGA_EVENT_BGIMAGE'),
        ]
        for rel, cat in dirs:
            for f in (work/rel).glob('*.tga'):
                outputs[(cat, f.stem)] = f
        # patch extra TGA entries into the out TGA (already contains TGA_EVENT_SELECT)
        idx_path = out/'DATA'/'TGA.QPI'; data_path = out/'DATA'/'TGA.QPK'
        idx = idx_path.read_bytes(); dat = data_path.read_bytes()
        live = [e for e in qpk_codec.parse(idx, dat) if e['live']]
        cats, names_ = read_hkt_tga(game/'IDX'/'DATA0.HKT')
        target = {}; pos = 0
        for cat, ns in cats:
            for j, n in enumerate(ns): target[(cat, n)] = pos + j
            pos += len(ns)
        repl = {}
        for (cat, n), p in outputs.items():
            tpos = target.get((cat, n))
            if tpos is None: raise RuntimeError('generated asset not in HKT: %s/%s' % (cat, n))
            repl[live[tpos]['index']] = p.read_bytes()
        nidx, ndat, _ = qpk_codec.build(idx, dat, repl)
        nlive = [e for e in qpk_codec.parse(nidx, ndat) if e['live']]
        for (cat, n), p in outputs.items():
            if nlive[target[(cat, n)]]['raw'] != p.read_bytes(): raise RuntimeError('extra verify failed %s/%s'%(cat,n))
        if len(repl) != len(outputs): raise RuntimeError('duplicate TGA target')
        for i, (a, b) in enumerate(zip(live, nlive)):
            if a['index'] not in repl and a['raw'] != b['raw']: raise RuntimeError('untouched TGA changed %d'%i)
        idx_path.write_bytes(nidx); data_path.write_bytes(ndat)
        progress('      TGA extra: generated %d assets from original TGA + fonts' % len(outputs))
        # update report
        rp = out/'reports'/'tga-report.json'
        report = json.loads(rp.read_text(encoding='utf-8')) if rp.exists() else {}
        report['changed_assets'] = int(report.get('changed_assets', 0)) + len(outputs)
        report['fonts'] = {k: str(v) for k,v in fonts.items() if k.startswith('img_')}
        report['programmatic_extra'] = True
        report['TGA.QPI'] = {'size':len(nidx),'sha256':hashlib.sha256(nidx).hexdigest()}
        report['TGA.QPK'] = {'size':len(ndat),'sha256':hashlib.sha256(ndat).hexdigest()}
        report['assets'] = report.get('assets', []) + [{'category':c,'name':n} for c,n in sorted(outputs)]
        report['csv_ui'] = _patch_csv_desc(game, out, out/'reports'/'transport-map.json', progress)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        return report
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
