#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Alice PSV Chinese patch generator (standalone).

Usage:
  python alice_psv_patcher.py --psv "<ux0/app/PCSG00614>" --pretrans "<...>.sqlite" --out "<output>"
  python alice_psv_patcher.py --psv ... --pretrans ... --out ... --name-csv "<nameplates.csv>"
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
ENGINE = HERE / 'engine'
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

TITLE_RE = re.compile(r'PCS[GH]\d{5}')


def detect_title_id(psv):
    from hkt_names import resolve_psv_dirs
    game_root, _, _ = resolve_psv_dirs(psv)
    for c in (game_root, game_root.parent):
        m = TITLE_RE.search(c.name)
        if m:
            return m.group(0)
    sfo = game_root / 'sce_sys' / 'param.sfo'
    if sfo.exists():
        b = sfo.read_bytes()
        m = TITLE_RE.search(b.decode('utf-8', 'ignore'))
        if m:
            return m.group(0)
    return None


ALICE_TITLE = '新装版ハートの国のアリス ～Wonderful Wonder World～'
ALICE_TITLE_ID = 'PCSG00614'
ALICE_PROFILE_FILE = HERE / 'profiles' / 'alice.json'
DEFAULT_NAME_CSV = APP_DIR / 'nameplates.csv'
DEFAULT_FONT_CONFIG = APP_DIR / 'font_config.json'


def load_alice_profile():
    """Alice 固定 profile（无 profile 选择器）。"""
    p = ALICE_PROFILE_FILE
    prof = json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
    prof.update({
        'name': 'ハートの国のアリス', 'title': ALICE_TITLE, 'title_id': ALICE_TITLE_ID,
        'player_src': 'アリス', 'family_src': 'リデル',
        'player_cn': '爱丽丝', 'family_cn': '利德尔',
        'prefix_mode': 'none', 'placeholder_fixes': [],
        '_dir': str(p.parent), '_name': 'alice',
    })
    prof.pop('name_map', None)
    prof.pop('nameplate_mode', None)
    return prof


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def install(out, psv, log=print):
    from hkt_names import resolve_psv_dirs
    out = Path(out)
    _, data, _ = resolve_psv_dirs(psv)
    data.mkdir(parents=True, exist_ok=True)
    backup = out / 'backup_original'
    backup.mkdir(parents=True, exist_ok=True)
    names = ['KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK', 'TGA.QPI', 'TGA.QPK', 'CSV.QPI', 'CSV.QPK']
    # Pre-flight: verify all source patch files exist before touching PSV directory
    missing_src = [n for n in names if not (out / 'DATA' / n).is_file()]
    if missing_src:
        raise FileNotFoundError('built output is missing: ' + ', '.join(missing_src))
    # Phase 1: complete all backups BEFORE overwriting any game file
    need_backup = [n for n in names if (data / n).exists() and not (backup / n).exists()]
    if need_backup:
        need_bytes = sum((data / n).stat().st_size for n in need_backup)
        free_bytes = shutil.disk_usage(backup).free
        if free_bytes < need_bytes + 32 * 1024 * 1024:
            raise OSError('insufficient disk space for backup: need %.1f MB, free %.1f MB' % (
                need_bytes / 1048576.0, free_bytes / 1048576.0))
        for name in need_backup:
            shutil.copy2(data / name, backup / name)
            log('[backup]  %s -> %s' % (name, backup / name))
    # Phase 2: copy all patched files into PSV DATA
    for name in names:
        src = out / 'DATA' / name
        dst = data / name
        shutil.copy2(src, dst)
        log('[install] %s -> %s (%s)' % (name, dst, sha256(dst)[:16]))


def restore_originals(backup, psv, log=print):
    """Restore original KS/GOF/TGA/CSV files from a backup_original directory into the PSV dir."""
    from hkt_names import resolve_psv_dirs
    b = Path(backup)
    _, data, _ = resolve_psv_dirs(psv)
    names = ['KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK', 'TGA.QPI', 'TGA.QPK', 'CSV.QPI', 'CSV.QPK']
    if b.resolve() == data.resolve():
        raise ValueError('backup directory and target PSV DATA directory are the same')
    missing = [n for n in names if not (b / n).is_file()]
    if missing:
        raise FileNotFoundError('backup is missing: ' + ', '.join(missing))
    data.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = b / name
        dst = data / name
        shutil.copy2(src, dst)
        log('[restore] %s -> %s (%s)' % (name, dst, sha256(dst)[:16]))


def main(argv=None, log=print):
    ap = argparse.ArgumentParser(description='Alice PSV 汉化补丁生成器（独立版）')
    ap.add_argument('--psv', required=False, default='', help='PSV game dir (ux0/app/PCSG00614) or its DATA dir')
    ap.add_argument('--pretrans', required=False, default='', help='pretranslation sqlite (artificialtrans/rengong)')
    ap.add_argument('--name-csv', default=None, help='外置姓名牌 CSV（日文名,中文译名,备注）；默认项目根目录 nameplates.csv')
    ap.add_argument('--no-unify-fonts', action='store_true',
                    help='legacy mode: only add glyphs missing from the original Japanese font; do not re-render existing glyphs with the Chinese font')
    ap.add_argument('--font', default=None, help='font file for all text families a/b/c/d (ttf/otf/ttc)')
    ap.add_argument('--font-debug', default=None, help='font file for debug font family dbg')
    ap.add_argument('--font-system', default=None, help='font file for system font family sys')
    ap.add_argument('--font-image-map', default=None, help='font file for image map_btn labels (img_map)')
    ap.add_argument('--font-image-sel', default=None, help='font file for image sel card labels (img_sel)')
    ap.add_argument('--font-config', default=None, help='JSON font config {a,b,c,d,dbg,sys,img_*: path}')
    ap.add_argument('--list-fonts', action='store_true', help='list discovered CJK font files and exit')
    ap.add_argument('--allow-patched-source', action='store_true',
                    help='allow using a PSV dir whose KS scripts already contain Chinese (normally refused)')
    ap.add_argument('--export-db-csv', default=None,
                    help='export the pretranslation sqlite (artificialtrans) to editable CSV (id, source, translation, origin) and exit')
    ap.add_argument('--import-db-csv', default=None,
                    help='write an edited translation CSV back into the pretranslation sqlite (requires --pretrans)')
    ap.add_argument('--export-scene-csv', default=None,
                    help='export PSV scene scripts (messages/selects, speaker/chapter columns) + pretranslation matches to CSV')
    ap.add_argument('--import-scene-csv', default=None,
                    help='write an edited scene CSV back into the pretranslation sqlite (matched rows by db_id; filled unmatched rows inserted)')
    ap.add_argument('--db-out', default=None,
                    help='with --import-db-csv: write modified DB to this path (original stays untouched)')
    ap.add_argument('--manage-names', action='store_true',
                    help='open the standalone nameplate CSV manager window (needs --psv and optionally --name-csv)')
    ap.add_argument('--install', action='store_true', help='copy generated KS/GOF/TGA/CSV files into the PSV dir (backup original first)')
    ap.add_argument('--restore-originals', action='store_true',
                    help='restore original KS/GOF/TGA/CSV files into --psv from --backup-dir or --out/backup_original')
    ap.add_argument('--backup-dir', default=None, help='backup_original directory for --restore-originals (default: --out/backup_original)')
    ap.add_argument('--out', default=None, help='output directory')
    args = ap.parse_args(argv)

    if args.list_fonts:
        import font_picker
        for _f in font_picker.discover_fonts():
            print(_f)
        return 0
    if args.restore_originals:
        if not args.psv or not Path(args.psv).exists():
            raise SystemExit('--psv <PSV game dir> is required for --restore-originals')
        backup = Path(args.backup_dir) if args.backup_dir else ((Path(args.out) / 'backup_original') if args.out else None)
        if backup is None:
            raise SystemExit('--out or --backup-dir is required for --restore-originals')
        try:
            restore_originals(backup, args.psv)
        except Exception as e:
            raise SystemExit('restore failed: %s' % e)
        return 0
    if args.export_db_csv or args.import_db_csv or args.import_scene_csv:
        import db_csv
        if sum(bool(x) for x in (args.export_db_csv, args.import_db_csv, args.import_scene_csv)) > 1:
            raise SystemExit('use only one of --export-db-csv / --import-db-csv / --import-scene-csv')
        if not args.pretrans or not Path(args.pretrans).exists():
            raise SystemExit('--pretrans <sqlite> is required (and must exist) for CSV/DB operations')
        if args.export_db_csv:
            n = db_csv.export_db_csv(args.pretrans, args.export_db_csv)
            log('translation CSV -> %s (%d rows)' % (args.export_db_csv, n))
            return 0
        if args.import_scene_csv:
            import scene_csv
            rep = scene_csv.import_scene_csv(args.import_scene_csv, args.pretrans, db_out=args.db_out, backup=True)
            log('scene CSV -> DB: updated=%d unchanged=%d inserted=%d updated_by_source=%d missing_in_db=%d db_not_in_csv=%d duplicate_ids=%d conflicting_ids=%d invalid_rows=%d skipped_blank=%d skipped_no_source=%d' % (
                rep['updated'], rep['unchanged'], rep['inserted'], rep['updated_by_source'],
                rep['missing_in_db'], rep['db_not_in_csv'], rep['duplicate_ids'],
                rep['conflicting_ids'], rep['invalid_rows'], rep['skipped_blank'], rep['skipped_no_source']))
            log('target: %s' % rep['target'])
            if rep.get('backup'):
                log('backup: %s' % rep['backup'])
            return 0
        rep = db_csv.import_db_csv(args.import_db_csv, args.pretrans, db_out=args.db_out, backup=True)
        log('translation CSV -> DB: updated=%d unchanged=%d missing_in_db=%d db_not_in_csv=%d source_mismatch=%d duplicate_ids=%d invalid_rows=%d' % (
            rep['updated'], rep['unchanged'], rep['missing_in_db'], rep['db_not_in_csv'],
            rep['source_mismatch'], rep['duplicate_ids'], rep['invalid_rows']))
        log('target: %s' % rep['target'])
        if rep.get('backup'):
            log('backup: %s' % rep['backup'])
        if rep.get('missing_examples'):
            log('missing id examples: %s' % rep['missing_examples'])
        return 0
    prof = load_alice_profile()
    if args.manage_names:
        if not args.psv or not Path(args.psv).exists():
            raise SystemExit('--psv <PSV game dir> is required for --manage-names')
        name_csv = Path(args.name_csv) if args.name_csv else DEFAULT_NAME_CSV
        import nameplate_manager
        return nameplate_manager.run_manager(args.psv, name_csv, on_save=None)
    if not args.psv or not args.pretrans:
        raise SystemExit('--psv and --pretrans are required')
    if not Path(args.psv).exists():
        raise SystemExit('PSV dir not found: %s' % args.psv)
    if not Path(args.pretrans).exists():
        raise SystemExit('pretranslation sqlite not found: %s' % args.pretrans)
    if not args.out and not args.export_scene_csv:
        raise SystemExit('--out is required for building')
    out = Path(args.out) if args.out else Path('.')

    import build_patch as bp
    import ce_pretrans as pt
    import verify_patch as vp
    import font_picker
    import tga_select

    bp.WORK = HERE
    name_csv = Path(args.name_csv) if args.name_csv else DEFAULT_NAME_CSV
    if not name_csv.exists():
        raise SystemExit('nameplate CSV not found: %s' % name_csv)
    # fonts: project default (non-strict so stale local paths do not block CLI/fallback)
    # -> CLI font-config (strict) -> per-family overrides -> recommended/system fallback
    font_cfg = {}
    default_fc = DEFAULT_FONT_CONFIG
    if default_fc.exists() and not args.font_config:
        loaded_def, missing_def = font_picker.load_config(str(default_fc), strict=False)
        font_cfg.update(loaded_def)
        if missing_def:
            log('[font] warning: ignored missing fonts in %s: %s' % (default_fc.name, ', '.join(sorted(missing_def))))
    if args.font_config:
        if not Path(args.font_config).exists():
            raise SystemExit('font config not found: %s' % args.font_config)
        font_cfg.update(font_picker.load_config(args.font_config, strict=True))
    try:
        if args.font:
            fp = font_picker.resolve_font(args.font); font_picker.validate_font(fp)
            for _fam in ('a', 'b', 'c', 'd'):
                font_cfg[_fam] = fp
        if args.font_debug:
            fp = font_picker.resolve_font(args.font_debug); font_picker.validate_font(fp); font_cfg['dbg'] = fp
        if args.font_system:
            fp = font_picker.resolve_font(args.font_system); font_picker.validate_font(fp); font_cfg['sys'] = fp
        for key, val in (('img_map', args.font_image_map), ('img_sel', args.font_image_sel)):
            if val:
                fp = font_picker.resolve_font(val); font_picker.validate_font(fp); font_cfg[key] = fp
        # 图片字体：优先配置/项目推荐，缺失时优雅回退到本机已安装的通用中文字体
        fallback_img = None
        for key in ('img_map', 'img_sel', 'img_notice', 'img_eve', 'img_sysmenu', 'img_common', 'img_common_rest', 'img_eff', 'img_map_prompt'):
            if not font_cfg.get(key):
                rec = font_picker.ALICE_RECOMMENDED.get(key)
                if rec:
                    try:
                        font_cfg[key] = font_picker.resolve_font(rec)
                    except FileNotFoundError:
                        pass
            if not font_cfg.get(key):
                if fallback_img is None:
                    fallback_img = font_picker.resolve_fallback_font()
                if fallback_img:
                    font_cfg[key] = fallback_img
                    log('[font] fallback %s -> %s' % (key, Path(fallback_img).name))
            if not font_cfg.get(key):
                raise FileNotFoundError('image font missing for %s (and no fallback CJK font found); set via --font-config' % key)
            font_picker.validate_font(font_cfg[key])
    except Exception as _e:
        raise SystemExit('font error: %s' % _e)
    if args.export_scene_csv:
        import scene_csv
        rep = scene_csv.export_scene_csv(args.psv, args.pretrans, prof, args.export_scene_csv)
        log('scene CSV -> %s rows=%d (message=%d select=%d matched=%d unmatched=%d scripts=%d)' % (
            args.export_scene_csv, rep['rows'], rep['message'], rep['select'], rep['matched'], rep['unmatched'], rep.get('scripts', 0)))
        return 0

    bp.GAME_TITLE = prof.get('title') or ALICE_TITLE
    bp.GAME_TITLE_ID = prof.get('title_id') or ALICE_TITLE_ID
    bp.PRETRANS_PLAYER = prof.get('player_src') or 'アリス'
    bp.PRETRANS_FAMILY = prof.get('family_src') or 'リデル'
    bp.PRETRANS_PLAYER_CN = prof.get('player_cn') or '爱丽丝'
    bp.PRETRANS_FAMILY_CN = prof.get('family_cn') or '利德尔'
    bp.PRETRANS_PREFIX_MODE = prof.get('prefix_mode') or 'none'
    bp.PRETRANS_NAME_MAP_FILE = name_csv
    bp.PRETRANS_NORMALIZE_PUNCT = bool(prof.get('normalize_punct', False))
    bp.PRETRANS_NAMEPLATE_MODE = 'off'
    bp.PRETRANS_NAMEPLATE_GLOSSARY = {}
    bp.FONT_UNIFY = bool(prof.get('font_unify', True)) and not args.no_unify_fonts
    bp.FONT_OVERRIDES = font_cfg
    bp.ALLOW_PATCHED_SOURCE = bool(args.allow_patched_source)
    pt.MANUAL_FIRSTNAME_FIXES = {}
    for fx in prof.get('placeholder_fixes', []):
        key = (fx['script'], int(fx['ordinal']))
        find, repl = fx['find'], fx['replace']
        pt.MANUAL_FIRSTNAME_FIXES[key] = (lambda t, find=find, repl=repl: t.replace(find, repl, 1))

    log('=== Alice PSV 汉化补丁生成器 ===')
    log('title_id: %s | name_csv: %s' % (bp.GAME_TITLE_ID, name_csv))
    log('player: %s -> %s | family: %s -> %s' % (bp.PRETRANS_PLAYER, bp.PRETRANS_PLAYER_CN, bp.PRETRANS_FAMILY, bp.PRETRANS_FAMILY_CN))
    log('fonts: %s' % ({k: Path(v).name for k, v in sorted(font_cfg.items())},))
    t0 = time.time()
    meta = bp.build(psv=str(args.psv), out=str(out), pretrans=str(args.pretrans), progress=log)
    # 单次流式 TGA + CSV 图片/UI 管线（避免三轮整包读写 1.2 GB TGA.QPK）
    import tga_extra
    tga_report = tga_extra.patch_tga_all(
        args.psv, out, font_cfg, progress=log, preview_dir=out / 'tga_preview')
    # 强制校验：只要修改了 UI，就必须包含自定义开场声明
    notice = tga_report.get('opening_notice') or {}
    if int(tga_report.get('changed_assets', 0)) > 0:
        if not (notice.get('required') and notice.get('present')):
            raise RuntimeError('UI patch refused: mandatory opening notice is missing')
        if notice.get('expected_sha256') and notice.get('sha256') != notice.get('expected_sha256'):
            raise RuntimeError('UI patch refused: opening notice hash mismatch')
    # 把声明与 TGA/CSV 字段写入 patch-manifest，供独立 verify 检查
    mf = out / 'patch-manifest.json'
    if mf.exists():
        m = json.loads(mf.read_text(encoding='utf-8'))
        m['opening_notice'] = notice
        m['tga'] = {'changed_assets': tga_report.get('changed_assets'),
                    'TGA.QPI': tga_report.get('TGA.QPI'), 'TGA.QPK': tga_report.get('TGA.QPK')}
        if tga_report.get('csv_ui'):
            m['csv_ui'] = tga_report['csv_ui']
        mf.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding='utf-8')
    vr = vp.verify(psv=str(args.psv), build=str(out))
    (out / 'reports' / 'verify-report.json').write_text(json.dumps(vr, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.install:
        install(out, args.psv, log=log)
    m = meta.get('mapping', {})
    l = meta.get('layout', {})
    log('=== DONE in %.1fs ===' % (time.time() - t0))
    log('messages: %d / %d (%.2f%%)' % (m.get('matched', 0), m.get('psv_messages', 0), 100.0 * m.get('matched', 0) / max(1, m.get('psv_messages', 0))))
    log('word selects: %d / %d' % (m.get('selects_matched', 0), m.get('psv_selects_total', 0)))
    nm_map = (meta.get('pretrans') or {}).get('name_map') or {}
    log('name map entries: %d' % len(nm_map))
    log('layout ok=%s failures=%s' % (l.get('ok'), meta.get('layout_failures')))
    log('verify: %s | images: %s' % (vr['checks_passed'], tga_report.get('changed_assets')))
    for n in ('KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK', 'TGA.QPI', 'TGA.QPK', 'CSV.QPI', 'CSV.QPK'):
        p = out / 'DATA' / n
        if p.exists():
            log('  %s %s %d' % (n, sha256(p)[:16], p.stat().st_size))
    log('out: %s' % out)
    return 0


def gui_settings_path():
    base = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
    return Path(base) / 'AlicePSVPatcher' / 'settings.json'


def load_gui_settings():
    try:
        p = gui_settings_path()
        if p.exists():
            data = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_gui_settings(data):
    try:
        p = gui_settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except Exception:
        pass


def run_gui():
    """Small tkinter front-end used when the exe is double-clicked."""
    import io
    import queue
    import threading
    import traceback
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.title('Alice PSV 汉化补丁生成器')
    root.geometry('920x820')
    root.minsize(760, 600)

    settings = load_gui_settings()
    history = settings.get('history') if isinstance(settings.get('history'), dict) else {}
    psv_var = tk.StringVar(value=settings.get('psv', ''))
    db_var = tk.StringVar(value=settings.get('pretrans', ''))
    out_var = tk.StringVar(value=settings.get('out', ''))
    install_var = tk.BooleanVar(value=bool(settings.get('install', True)))
    name_csv_var = tk.StringVar(value=settings.get('name_csv') or (str(DEFAULT_NAME_CSV) if DEFAULT_NAME_CSV.exists() else ''))
    unify_var = tk.BooleanVar(value=bool(settings.get('unify', True)))
    font_cfg_var = tk.StringVar(value=settings.get('font_config') or (str(DEFAULT_FONT_CONFIG) if DEFAULT_FONT_CONFIG.exists() else ''))

    frm = ttk.Frame(root, padding=10)
    frm.pack(fill='both', expand=True)
    frm.columnconfigure(1, weight=1)

    def add_path_row(row, label, var, kind, hist_key):
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky='w', pady=4)
        box = ttk.Combobox(frm, textvariable=var)
        box['values'] = list(history.get(hist_key, []) or [])
        box.grid(row=row, column=1, sticky='ew', padx=4, pady=4)
        def browse():
            if kind == 'dir':
                p = filedialog.askdirectory(title=label)
            else:
                p = filedialog.askopenfilename(title=label, filetypes=[('SQLite', '*.sqlite'), ('SQLite DB', '*.db'), ('All', '*.*')])
            if p:
                var.set(p)
        ttk.Button(frm, text='浏览…', command=browse).grid(row=row, column=2, padx=4, pady=4)

    add_path_row(0, 'PSV 游戏目录（PCSGxxxxx）', psv_var, 'dir', 'psv')
    add_path_row(1, '预翻译 sqlite', db_var, 'file', 'pretrans')
    add_path_row(2, '输出目录', out_var, 'dir', 'out')
    ttk.Label(frm, text='姓名牌 CSV（外置管理）').grid(row=3, column=0, sticky='w', pady=4)
    ttk.Entry(frm, textvariable=name_csv_var).grid(row=3, column=1, sticky='ew', padx=4, pady=4)
    nm_btns = ttk.Frame(frm)
    nm_btns.grid(row=3, column=2, padx=4, pady=4)
    ttk.Button(nm_btns, text='浏览…', width=7).pack(side='left')
    ttk.Button(nm_btns, text='管理姓名牌…', width=12).pack(side='left', padx=(2, 0))
    ttk.Checkbutton(frm, text='统一中文字体（重绘译文用字）', variable=unify_var).grid(row=6, column=0, sticky='w', padx=4, pady=2)
    ttk.Checkbutton(frm, text='生成后安装到 PSV 目录（自动备份原版 KS/GOF/TGA/CSV）', variable=install_var).grid(row=6, column=1, sticky='w', padx=4, pady=2)
    trans_btns = ttk.Frame(frm)
    trans_btns.grid(row=7, column=0, columnspan=3, sticky='w', padx=4, pady=2)
    ttk.Label(trans_btns, text='CSV 编辑：').pack(side='left')
    btn_exp_db = ttk.Button(trans_btns, text='导出翻译 CSV…', command=lambda: export_trans_csv())
    btn_exp_db.pack(side='left', padx=3)
    btn_imp_db = ttk.Button(trans_btns, text='导入翻译 CSV…', command=lambda: import_trans_csv())
    btn_imp_db.pack(side='left', padx=3)
    btn_exp_sc = ttk.Button(trans_btns, text='导出场景 CSV…', command=lambda: export_scene_csv_gui())
    btn_exp_sc.pack(side='left', padx=3)
    btn_imp_sc = ttk.Button(trans_btns, text='导入场景 CSV…', command=lambda: import_scene_csv_gui())
    btn_imp_sc.pack(side='left', padx=3)

    asset_btns = ttk.Frame(frm)
    asset_btns.grid(row=8, column=0, columnspan=3, sticky='w', padx=4, pady=2)
    ttk.Label(asset_btns, text='资源工具：').pack(side='left')
    restore_btn = ttk.Button(asset_btns, text='还原日版…', command=lambda: restore_jp_gui())
    restore_btn.pack(side='left', padx=3)

    ttk.Label(frm, text='独立 Alice 专用版：仅使用日版 PSV + 预翻译 sqlite；姓名牌由外置 CSV 管理。不包含/不分发游戏数据与翻译 DB。', wraplength=780, foreground='#555').grid(row=9, column=0, columnspan=3, sticky='w', pady=(4, 6))

    log = scrolledtext.ScrolledText(frm, height=20, wrap='word', font=('Consolas', 9))
    log.grid(row=11, column=0, columnspan=3, sticky='nsew', pady=6)
    frm.rowconfigure(11, weight=1)

    status_var = tk.StringVar(value='就绪')
    ttk.Label(frm, textvariable=status_var).grid(row=10, column=0, columnspan=2, sticky='w')

    q = queue.Queue()
    busy = {'v': False}
    action_buttons = []

    def set_busy(flag):
        busy['v'] = flag
        st = 'disabled' if flag else 'normal'
        for b in action_buttons:
            b.config(state=st)

    def append_log(text):
        log.insert('end', text)
        log.see('end')

    def poll_queue():
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == 'log':
                    append_log(payload)
                elif kind == 'done':
                    rc, text, err = payload
                    if text:
                        append_log(text)
                    set_busy(False)
                    status_var.set('完成' if rc == 0 else '失败')
                    if rc == 0:
                        messagebox.showinfo('完成', '补丁生成成功：\n' + out_var.get())
                    else:
                        messagebox.showerror('失败', err or ('生成失败，退出码 %s\n请查看日志。' % rc))
        except queue.Empty:
            pass
        root.after(100, poll_queue)

    def worker(argv):
        rc = 0
        err = None

        def emit(*parts, sep=' ', end='\n'):
            q.put(('log', sep.join(str(x) for x in parts) + end))

        try:
            rc = main(argv, log=emit)
        except SystemExit as e:
            if isinstance(e.code, str):
                emit(e.code)
                err = e.code
                rc = 1
            else:
                rc = e.code if isinstance(e.code, int) else 1
        except Exception:
            rc = 1
            err = traceback.format_exc()
            emit('\n' + err, end='')
        finally:
            q.put(('done', (rc, '', err)))

    def collect_history():
        h = {k: list(history.get(k, []) or []) for k in ('psv', 'pretrans', 'out')}
        for k, val in (('psv', psv_var.get().strip()), ('pretrans', db_var.get().strip()), ('out', out_var.get().strip())):
            if val:
                h[k] = [val] + [x for x in h.get(k, []) if x != val]
                h[k] = h[k][:8]
        return h

    def persist_settings():
        save_gui_settings({
            'psv': psv_var.get().strip(),
            'pretrans': db_var.get().strip(),
            'out': out_var.get().strip(),
            'name_csv': name_csv_var.get().strip(),
            'font_config': font_cfg_var.get().strip(),
            'install': bool(install_var.get()),
            'unify': bool(unify_var.get()),
            'history': collect_history(),
        })

    def restore_jp_gui():
        if busy['v']:
            messagebox.showinfo('正在处理', '当前有任务在运行，请稍候。')
            return
        psv = psv_var.get().strip()
        if not psv or not Path(psv).exists():
            messagebox.showwarning('缺少参数', '请先填写存在的 PSV 游戏目录。')
            return
        target = out_var.get().strip()
        backup = (Path(target) / 'backup_original') if target else None
        if not backup or not backup.is_dir():
            msg = '在输出目录下没有找到 backup_original：\n%s\n\n请手动选择原版备份文件夹。' % (backup if backup else '(输出目录未填写)')
            messagebox.showinfo('选择原版备份', msg)
            picked = filedialog.askdirectory(title='选择 backup_original 文件夹', parent=root)
            if not picked:
                return
            backup = Path(picked)
        missing = [n for n in ('KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK', 'TGA.QPI', 'TGA.QPK', 'CSV.QPI', 'CSV.QPK') if not (backup / n).is_file()]
        if missing:
            messagebox.showerror('备份不完整', '备份目录缺少：' + '、'.join(missing))
            return
        if not messagebox.askyesno('确认还原日版', '将从以下备份恢复原版 KS/GOF/TGA/CSV：\n%s\n\n目标 PSV 目录：\n%s\n\n当前游戏目录中的 KS/GOF/TGA/CSV 将被覆盖。继续？' % (backup, psv)):
            return
        try:
            logs = []
            restore_originals(backup, psv, log=lambda m: logs.append(m))
            append_log('\n'.join(logs) + '\n')
            status_var.set('已还原日版 KS/GOF/TGA/CSV')
            messagebox.showinfo('还原完成', '已用原版备份恢复 KS/GOF/TGA/CSV：\n' + psv)
        except Exception as e:
            messagebox.showerror('还原失败', str(e))

    def start():
        if busy['v']:
            return
        psv = psv_var.get().strip()
        db = db_var.get().strip()
        out = out_var.get().strip()
        if not psv or not db or not out:
            messagebox.showwarning('缺少参数', '请填写 PSV 游戏目录、预翻译 sqlite 和输出目录。')
            return
        argv = ['--psv', psv, '--pretrans', db, '--out', out]
        if name_csv_var.get().strip():
            argv += ['--name-csv', name_csv_var.get().strip()]
        if font_cfg_var.get().strip():
            argv += ['--font-config', font_cfg_var.get().strip()]
        if not unify_var.get():
            argv.append('--no-unify-fonts')
        if install_var.get():
            argv.append('--install')
        persist_settings()
        set_busy(True)
        status_var.set('生成中…（完整构建通常 1–2 分钟）')
        log.delete('1.0', 'end')
        threading.Thread(target=worker, args=(argv,), daemon=True).start()

    def browse_name_csv():
        p = filedialog.askopenfilename(title='选择姓名牌 CSV', filetypes=[('CSV', '*.csv'), ('All', '*.*')])
        if p:
            name_csv_var.set(p)

    def open_nameplates():
        if busy['v']:
            messagebox.showinfo('正在处理', '当前有任务在运行，请稍候。')
            return
        psv = psv_var.get().strip()
        if not psv:
            messagebox.showwarning('缺少参数', '请先填写 PSV 游戏目录。')
            return
        target = name_csv_var.get().strip() or str(DEFAULT_NAME_CSV)
        cmd = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(Path(__file__).resolve())]
        cmd += ['--psv', psv, '--name-csv', target, '--manage-names']
        proc = subprocess.Popen(cmd)
        status_var.set('已打开姓名牌管理器…')

        def check_proc():
            if proc.poll() is None:
                root.after(250, check_proc)
            else:
                if Path(target).exists():
                    name_csv_var.set(target)
                    status_var.set('姓名牌 CSV 已更新: ' + target)
                else:
                    status_var.set('就绪')
        root.after(250, check_proc)

    nm_btns.winfo_children()[0].config(command=browse_name_csv)
    nm_btns.winfo_children()[1].config(command=open_nameplates)
    def run_main_capture(argv):
        lines = []
        err = None

        def emit(*parts, sep=' ', end='\n'):
            lines.append(sep.join(str(x) for x in parts) + end)

        try:
            rc = main(argv, log=emit)
        except SystemExit as e:
            if isinstance(e.code, str):
                emit(e.code)
                err = e.code
                rc = 1
            else:
                rc = e.code if isinstance(e.code, int) else 1
        except Exception:
            rc = 1
            err = traceback.format_exc()
            emit('\n' + err, end='')
        return rc, ''.join(lines), err

    def export_trans_csv():
        db = db_var.get().strip()
        if not db or not Path(db).exists():
            messagebox.showwarning('缺少预翻译 sqlite', '请先选择预翻译 sqlite。')
            return
        import db_csv
        init = Path(db).with_name(Path(db).stem + '_translations.csv')
        p = filedialog.asksaveasfilename(title='导出翻译 CSV', initialdir=str(init.parent),
                                         initialfile=init.name, defaultextension='.csv',
                                         filetypes=[('CSV', '*.csv')])
        if not p:
            return
        try:
            n = db_csv.export_db_csv(db, p)
            status_var.set('已导出翻译 CSV: %s（%d 行）' % (p, n))
            messagebox.showinfo('导出完成', '已导出 %d 行翻译表：\n%s\n\n修改 translation 列后，可用“导入翻译 CSV”写回 DB。' % (n, p))
        except Exception as e:
            messagebox.showerror('导出失败', str(e))

    def import_trans_csv():
        db = db_var.get().strip()
        if not db or not Path(db).exists():
            messagebox.showwarning('缺少预翻译 sqlite', '请先选择预翻译 sqlite。')
            return
        p = filedialog.askopenfilename(title='导入翻译 CSV', filetypes=[('CSV', '*.csv'), ('All', '*.*')])
        if not p:
            return
        if not messagebox.askyesno('确认写回', '将把 CSV 的 translation 写回预翻译 sqlite：\n%s\n\n导入前会自动备份原 DB。继续？' % db):
            return
        import db_csv
        try:
            rep = db_csv.import_db_csv(p, db, backup=True)
        except Exception as e:
            messagebox.showerror('导入失败', str(e))
            return
        msg = '更新 %d 行，未变 %d 行；CSV 缺失于 DB %d 行；DB 中未在 CSV %d 行；重复 id %d；无效行 %d。' % (
            rep['updated'], rep['unchanged'], rep['missing_in_db'], rep['db_not_in_csv'],
            rep['duplicate_ids'], rep['invalid_rows'])
        if rep.get('backup'):
            msg += '\n备份: ' + rep['backup']
        status_var.set('翻译 CSV 已写回 DB（更新 %d 行）' % rep['updated'])
        messagebox.showinfo('导入完成', msg)

    def export_scene_csv_gui():
        psv = psv_var.get().strip()
        db = db_var.get().strip()
        if not psv or not Path(psv).exists() or not db or not Path(db).exists():
            messagebox.showwarning('缺少路径', '请先选择 PSV 游戏目录和预翻译 sqlite。')
            return
        init = Path(db).with_name(Path(db).stem + '_scene.csv')
        p = filedialog.asksaveasfilename(title='导出场景脚本 CSV', initialdir=str(init.parent),
                                         initialfile=init.name, defaultextension='.csv',
                                         filetypes=[('CSV', '*.csv')])
        if not p:
            return
        argv = ['--psv', psv, '--pretrans', db, '--export-scene-csv', p]
        rc, out, err = run_main_capture(argv)
        append_log(out)
        if rc == 0:
            status_var.set('已导出场景 CSV: ' + p)
            messagebox.showinfo('导出完成', out[-2500:])
        else:
            status_var.set('场景 CSV 导出失败')
            messagebox.showerror('导出失败', err or out[-2500:])

    def import_scene_csv_gui():
        db = db_var.get().strip()
        if not db or not Path(db).exists():
            messagebox.showwarning('缺少预翻译 sqlite', '请先选择预翻译 sqlite。')
            return
        p = filedialog.askopenfilename(title='导入场景脚本 CSV', filetypes=[('CSV', '*.csv'), ('All', '*.*')])
        if not p:
            return
        if not messagebox.askyesno('确认写回', '将把场景 CSV 的修改写回预翻译 sqlite：\n%s\n\n已匹配行按 db_id 更新；未匹配但填了译文的行会新增 DB 行；导入前自动备份。继续？' % db):
            return
        argv = ['--pretrans', db, '--import-scene-csv', p]
        rc, out, err = run_main_capture(argv)
        append_log(out)
        if rc == 0:
            status_var.set('场景 CSV 已写回 DB')
            messagebox.showinfo('导入完成', out[-2500:])
        else:
            status_var.set('场景 CSV 写回失败')
            messagebox.showerror('导入失败', err or out[-2500:])

    def choose_fonts():
        if busy['v']:
            messagebox.showinfo('正在处理', '当前有任务在运行，请稍候。')
            return
        import font_picker
        p = font_picker.open_dialog(root, current_path=font_cfg_var.get().strip() or None,
                                    default_dir=out_var.get().strip() or None)
        if p:
            font_cfg_var.set(p)
            status_var.set('字体配置已保存: ' + p)
    font_btn = ttk.Button(frm, text='字体选择…', command=choose_fonts)
    font_btn.grid(row=6, column=2, sticky='e', padx=4, pady=2)
    start_btn = ttk.Button(frm, text='开始生成', command=start, width=18)
    start_btn.grid(row=10, column=2, sticky='e', padx=4, pady=4)
    action_buttons.extend([
        start_btn, restore_btn, font_btn,
        btn_exp_db, btn_imp_db, btn_exp_sc, btn_imp_sc,
        nm_btns.winfo_children()[0], nm_btns.winfo_children()[1],
    ])

    def on_close():
        if busy['v']:
            if not messagebox.askyesno('正在生成', '还在生成中，确定关闭吗？'):
                return
        persist_settings()
        root.destroy()
    root.protocol('WM_DELETE_WINDOW', on_close)
    poll_queue()
    root.mainloop()


if __name__ == '__main__':
    if len(sys.argv) == 1:
        run_gui()
    else:
        sys.exit(main())
