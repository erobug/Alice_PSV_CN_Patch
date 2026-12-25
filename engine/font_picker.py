# -*- coding: utf-8 -*-
"""Font selection helpers + optional Tk dialog.

Font config JSON: {"a": "<font file>", "b": ..., "c": ..., "d": ...,
                   "dbg": ..., "sys": ...}
Empty/absent family -> built-in default (Source Han / system fonts).
Paths may be absolute or filenames inside %WINDIR%/Fonts.
"""
import os
import sys
import json
from pathlib import Path

FONT_DIR = Path(os.environ.get('WINDIR') or 'C:/Windows') / 'Fonts'
IMAGE_FALLBACK_FONTS = (
    'SourceHanSansSC-Bold.otf',
    'SourceHanSansSC-Regular.otf',
    'msyhbd.ttc',
    'msyh.ttc',
    'simhei.ttf',
    'simsun.ttc',
)
FAMILIES = ['a', 'b', 'c', 'd', 'dbg', 'sys', 'img_map', 'img_sel', 'img_eve', 'img_notice', 'img_sysmenu', 'img_common', 'img_common_rest', 'img_eff', 'img_map_prompt']
FAMILY_LABELS = {
    'a': '正文 A（思源黑体 SC Regular / SourceHanSansSC-Regular.otf）',
    'b': '正文 B（思源黑体 SC Bold / SourceHanSansSC-Bold.otf）',
    'c': '正文 C（思源黑体 SC Regular / SourceHanSansSC-Regular.otf）',
    'd': '正文 D（思源黑体 SC Regular / SourceHanSansSC-Regular.otf）',
    'dbg': '调试字体 dbg（思源黑体 SC Bold / SourceHanSansSC-Bold.otf）',
    'sys': '系统字体 sys（思源黑体 SC Bold / SourceHanSansSC-Bold.otf）',
    'img_map': '图片字体·地图按钮（方正兰亭圆 中粗 / 方正兰亭圆_GBK_中粗.ttf）',
    'img_sel': '图片字体·选项卡（方正粗圆 / 方正粗圆_GBK.OTF）',
    'img_eve': '图片字体·eye_eve 结局标题（方正兰亭圆 粗 / 方正兰亭圆_GBK_粗.ttf）',
    'img_notice': '图片字体·开场声明 caution（思源黑体 SC Bold / SourceHanSansSC-Bold.otf）',
    'img_sysmenu': '图片字体·系统菜单（方正兰亭圆 中粗 / 方正兰亭圆_GBK_中粗.ttf）',
    'img_common': '图片字体·共通界面标题（方正锐正圆 简 Bold / 方正锐正圆 简 Bold.OTF）',
    'img_common_rest': '图片字体·共通界面正文（方正兰亭圆 中粗 / 方正兰亭圆_GBK_中粗.ttf）',
    'img_eff': '图片字体·eff_text（汉仪润圆 75W / 汉仪润圆-75W.ttf）',
    'img_map_prompt': '图片字体·地图提示（方正准圆 / 方正准圆_GBK.ttf）',
}

DEFAULT_CHOICES = {
    'a': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'b': ('SourceHanSerifSC-SemiBold.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'c': ('SourceHanSerifSC-Regular.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'd': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'dbg': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
    'sys': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
}

# 当前 Alice 补丁实际使用的文本/图片字体（只写文件名，不含本机绝对路径）
RECOMMENDED_IMG_MAP = '方正兰亭圆_GBK_中粗.ttf'
RECOMMENDED_IMG_SEL = '方正粗圆_GBK.OTF'

ALICE_RECOMMENDED = {
    'a': 'SourceHanSansSC-Regular.otf',
    'b': 'SourceHanSansSC-Bold.otf',
    'c': 'SourceHanSansSC-Regular.otf',
    'd': 'SourceHanSansSC-Regular.otf',
    'dbg': 'SourceHanSansSC-Bold.otf',
    'sys': 'SourceHanSansSC-Bold.otf',
    'img_map': RECOMMENDED_IMG_MAP,
    'img_sel': RECOMMENDED_IMG_SEL,
    'img_eve': '方正兰亭圆_GBK_粗.ttf',
    'img_notice': 'SourceHanSansSC-Bold.otf',
    'img_sysmenu': '方正兰亭圆_GBK_中粗.ttf',
    'img_common': '方正锐正圆 简 Bold.OTF',
    'img_common_rest': '方正兰亭圆_GBK_中粗.ttf',
    'img_eff': '汉仪润圆-75W.ttf',
    'img_map_prompt': '方正准圆_GBK.ttf',
}


def _recommended_paths():
    """本机字体配置优先；path 文件本身已在 .gitignore 中排除。"""
    out = []
    env = os.environ.get('ALICE_FONT_CONFIG')
    if env:
        out.append(Path(env))
    if getattr(sys, 'frozen', False):
        out.append(Path(sys.executable).resolve().parent / 'font_config.json')
    else:
        out.append(Path(__file__).resolve().parent.parent / 'font_config.json')
    return out

FONT_EXT = ('.ttf', '.otf', '.ttc')
COMMON_KEYWORDS = ('SourceHan', 'Noto', 'msyh', 'simsun', 'simhei', 'simkai', 'simfang',
                   'DengXian', 'Deng', 'YaHei', 'YuGothic', 'YuMincho', 'Meiryo', 'MSMincho',
                   'MS Gothic', 'KaiTi', 'FangSong')


def resolve_font(value):
    """Resolve a font path/filename; return None for empty, raise if missing."""
    if value is None:
        return None
    v = str(value).strip().strip('"')
    if not v:
        return None
    p = Path(v)
    if p.exists():
        return str(p.resolve())
    q = FONT_DIR / v
    if q.exists():
        return str(q.resolve())
    raise FileNotFoundError('font not found: %s' % value)


def validate_font(path):
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(str(path), 24)
        w = f.getbbox('\u4e2d\u6587\u6d4b\u8bd5Aa123')
        if not w:
            raise ValueError('empty sample')
        return True
    except Exception as e:
        raise ValueError('font cannot render sample: %s (%s)' % (path, e))


def normalize_config(cfg, strict=True):
    out = {}
    missing = {}
    for fam, val in (cfg or {}).items():
        if fam not in FAMILIES:
            if strict:
                raise ValueError('unknown font family: %s (expected %s)' % (fam, '/'.join(FAMILIES)))
            continue
        try:
            p = resolve_font(val)
            if p:
                validate_font(p)
                out[fam] = p
        except Exception as e:
            if strict:
                raise
            missing[fam] = str(e)
    return out if strict else (out, missing)


def resolve_fallback_font(candidates=IMAGE_FALLBACK_FONTS):
    """Find the first valid installed fallback CJK font on this machine."""
    for name in candidates:
        try:
            p = resolve_font(name)
            if p:
                validate_font(p)
                return p
        except Exception:
            continue
    return None


def load_config(path, strict=True):
    if not path:
        return {} if strict else ({}, {})
    p = Path(path)
    if not p.exists():
        return {} if strict else ({}, {})
    raw = json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(raw, dict):
        return {} if strict else ({}, {})
    return normalize_config(raw, strict=strict)


def save_config(path, cfg):
    cfg = normalize_config(cfg)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return str(p)


def discover_fonts():
    """Return likely CJK font files under the Windows font directory."""
    out = []
    if FONT_DIR.is_dir():
        for p in sorted(FONT_DIR.iterdir()):
            if p.suffix.lower() not in FONT_EXT:
                continue
            name = p.name.lower()
            if any(k.lower() in name for k in COMMON_KEYWORDS):
                out.append(str(p))
    return out


def preset(name):
    """Return {family: resolved path} for a named preset ('' if missing)."""
    if name in ('Alice 当前推荐', '当前补丁推荐'):
        merged = {}
        for pth in _recommended_paths():
            if pth.exists():
                try:
                    merged.update(load_config(str(pth)))
                except Exception:
                    pass
        for k, v in ALICE_RECOMMENDED.items():
            if k in merged:
                continue
            try:
                r = resolve_font(v)
            except Exception:
                r = None
            if r:
                merged[k] = r
        return merged
    base = {
        'msyh': ('msyh.ttc', 'msyhbd.ttc'),
        'simhei': ('simhei.ttf', 'simhei.ttf'),
        'simsun': ('simsun.ttc', 'simsun.ttc'),
    }
    if name == '默认（思源宋体）':
        return {}
    key = {'微软雅黑': 'msyh', '黑体 SimHei': 'simhei', '宋体 SimSun': 'simsun'}.get(name)
    if not key:
        return {}
    reg, bold = base[key]
    pr, pb = FONT_DIR / reg, FONT_DIR / bold
    if not pr.exists():
        return {}
    bold_path = pb if pb.exists() else pr
    out = {}
    for fam in ('a', 'c', 'd'):
        out[fam] = str(pr.resolve())
    out['b'] = str(bold_path.resolve())
    out['dbg'] = str(bold_path.resolve())
    out['sys'] = str(bold_path.resolve())
    for fam in FAMILIES:
        if fam.startswith('img_'):
            out[fam] = str(bold_path.resolve())
    return out


def open_dialog(parent=None, current_path=None, default_dir=None):
    """Open the font chooser dialog; returns saved config path or None."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    own_root = parent is None
    if own_root:
        top = tk.Tk()
        top.withdraw()
    win = tk.Toplevel(parent) if parent is not None else tk.Toplevel(top)
    win.title('字体选择（统一中文字体）')
    win.geometry('880x700')
    win.transient(parent) if parent is not None else None

    cfg = {}
    if current_path and Path(current_path).exists():
        try:
            cfg = load_config(current_path)
        except Exception:
            cfg = {}

    vars_ = {fam: tk.StringVar(value=(cfg.get(fam) or (ALICE_RECOMMENDED.get(fam, '') if fam.startswith('img_') else ''))) for fam in FAMILIES}
    frm = ttk.Frame(win, padding=10)
    frm.pack(fill='both', expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text='预设：').grid(row=0, column=0, sticky='w', pady=4)
    preset_var = tk.StringVar(value='Alice 当前推荐')
    preset_box = ttk.Combobox(frm, textvariable=preset_var, state='readonly',
                              values=['Alice 当前推荐', '默认（思源宋体）', '微软雅黑', '黑体 SimHei', '宋体 SimSun', '自选'])
    preset_box.grid(row=0, column=1, sticky='ew', padx=4, pady=4)
    ttk.Label(frm, text='推荐预设 = 当前补丁实际字体（文本：思源黑体；图片：方正兰亭圆/粗圆）；选择“自选”可逐项浏览。', foreground='#555').grid(row=1, column=0, columnspan=2, sticky='w', pady=(0, 6))

    def apply_preset(*_):
        name = preset_var.get()
        if name == '自选':
            return
        got = preset(name)
        fallback_img = resolve_fallback_font() or ''
        if name in ('Alice 当前推荐', '当前补丁推荐'):
            for fam in FAMILIES:
                val = got.get(fam, '')
                if not val and fam.startswith('img_'):
                    val = fallback_img
                vars_[fam].set(val)
        else:
            for fam in ('a', 'b', 'c', 'd', 'dbg', 'sys'):
                vars_[fam].set(got.get(fam, ''))
            for fam in FAMILIES:
                if fam.startswith('img_'):
                    cur = vars_[fam].get().strip()
                    cur_ok = False
                    if cur:
                        try:
                            cur_ok = bool(resolve_font(cur))
                        except Exception:
                            cur_ok = False
                    if not cur_ok:
                        vars_[fam].set(got.get(fam, '') or fallback_img)
        update_preview()

    preset_box.bind('<<ComboboxSelected>>', apply_preset)

    def browse(fam):
        p = filedialog.askopenfilename(title='选择字体文件', initialdir=str(FONT_DIR),
                                       filetypes=[('Font', '*.ttf *.otf *.ttc'), ('All', '*.*')])
        if p:
            vars_[fam].set(p)
            preset_var.set('自选')
            update_preview()

    for i, fam in enumerate(FAMILIES, start=2):
        ttk.Label(frm, text=FAMILY_LABELS[fam]).grid(row=i, column=0, sticky='w', pady=4)
        ttk.Entry(frm, textvariable=vars_[fam]).grid(row=i, column=1, sticky='ew', padx=4, pady=4)
        ttk.Button(frm, text='浏览…', command=lambda f=fam: browse(f)).grid(row=i, column=2, padx=4, pady=4)

    def clear_all():
        got = preset('Alice 当前推荐')
        for fam in FAMILIES:
            vars_[fam].set(got.get(fam, ''))
        preset_var.set('Alice 当前推荐')
        update_preview()

    ttk.Button(frm, text='全部恢复推荐（当前补丁）', command=clear_all).grid(row=len(FAMILIES)+2, column=0, sticky='w', pady=(8, 4))

    prev_frame = ttk.LabelFrame(win, text='预览（使用正文 A 字体）')
    prev_frame.pack(fill='x', padx=10, pady=4)
    prev_label = ttk.Label(prev_frame, text='—')
    prev_label.pack(anchor='w', padx=6, pady=6)
    photo_holder = {'img': None}

    def update_preview(*_):
        try:
            from PIL import Image, ImageDraw, ImageFont, ImageTk
            chosen = vars_['a'].get().strip()
            if chosen:
                fp = resolve_font(chosen)
            else:
                fp = None
                for cand in DEFAULT_CHOICES['a']:
                    q = FONT_DIR / cand
                    if q.exists():
                        fp = str(q)
                        break
            if not fp:
                prev_label.config(text='未找到预览字体', image='')
                return
            img = Image.new('RGB', (760, 64), 'white')
            d = ImageDraw.Draw(img)
            font = ImageFont.truetype(fp, 32)
            d.text((8, 10), '中文测试 字体统一 Text 123', fill=(20, 20, 20), font=font)
            ph = ImageTk.PhotoImage(img)
            photo_holder['img'] = ph
            prev_label.config(image=ph, text='')
        except Exception:
            try:
                prev_label.config(text='预览不可用', image='')
            except Exception:
                pass

    # update preview when entries change
    for fam in ('a', 'b', 'c', 'd', 'dbg', 'sys'):
        vars_[fam].trace_add('write', lambda *_: update_preview())

    def save():
        try:
            out_cfg = {}
            for fam in FAMILIES:
                val = vars_[fam].get().strip()
                p = resolve_font(val)
                if p:
                    validate_font(p)
                    out_cfg[fam] = p
        except Exception as e:
            messagebox.showerror('字体无效', str(e))
            return
        init_dir = Path(default_dir) if default_dir else Path(os.environ.get('APPDATA', str(Path.home()))) / 'AlicePSVPatcher'
        init_dir.mkdir(parents=True, exist_ok=True)
        initial = Path(current_path).name if current_path else 'font_config.json'
        p = filedialog.asksaveasfilename(title='保存字体配置', initialdir=str(init_dir), initialfile=initial,
                                         defaultextension='.json', filetypes=[('JSON', '*.json')])
        if not p:
            return
        try:
            save_config(p, out_cfg)
        except Exception as e:
            messagebox.showerror('保存失败', str(e))
            return
        win.result = p
        win.destroy()

    btns = ttk.Frame(win, padding=(10, 4))
    btns.pack(fill='x')
    ttk.Button(btns, text='保存配置并返回', command=save).pack(side='right', padx=4)
    ttk.Button(btns, text='取消', command=win.destroy).pack(side='right', padx=4)

    win.result = None
    update_preview()
    if parent is not None:
        parent.wait_window(win)
    else:
        win.protocol('WM_DELETE_WINDOW', win.destroy)
        win.wait_window()
        try:
            top.destroy()
        except Exception:
            pass
    return getattr(win, 'result', None)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Font selection helper')
    ap.add_argument('--list-fonts', action='store_true')
    ap.add_argument('--config', default=None)
    ap.add_argument('--save-config', default=None)
    ap.add_argument('--font', default=None)
    a = ap.parse_args()
    if a.list_fonts:
        for f in discover_fonts():
            print(f)
    elif a.config:
        print(json.dumps(load_config(a.config), ensure_ascii=False, indent=2))
    elif a.save_config:
        cfg = {}
        if a.font:
            for fam in ('a', 'b', 'c', 'd'):
                cfg[fam] = a.font
        print(save_config(a.save_config, cfg))
    else:
        print(open_dialog())
