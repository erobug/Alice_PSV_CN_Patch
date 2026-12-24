# -*- coding: utf-8 -*-
"""Font selection helpers + optional Tk dialog.

Font config JSON: {"a": "<font file>", "b": ..., "c": ..., "d": ...,
                   "dbg": ..., "sys": ...}
Empty/absent family -> built-in default (Source Han / system fonts).
Paths may be absolute or filenames inside %WINDIR%/Fonts.
"""
import os
import json
from pathlib import Path

FONT_DIR = Path(os.environ.get('WINDIR') or 'C:/Windows') / 'Fonts'
FAMILIES = ['a', 'b', 'c', 'd', 'dbg', 'sys', 'img_map', 'img_sel']
FAMILY_LABELS = {
    'a': '正文 A（常规/Medium）',
    'b': '正文 B（强调/SemiBold）',
    'c': '正文 C（Regular）',
    'd': '正文 D（Medium）',
    'dbg': '调试字体 dbg',
    'sys': '系统字体 sys',
    'img_map': '图片字体·地图按钮（圆体）',
    'img_sel': '图片字体·选项卡（圆体）',
}

DEFAULT_CHOICES = {
    'a': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'b': ('SourceHanSerifSC-SemiBold.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'c': ('SourceHanSerifSC-Regular.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'd': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'dbg': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
    'sys': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
}

IMAGE_FONT_LIBRARY = Path(r'E:\BDRIP\超级字体整合包 XZ\完整包\Founder Type（方正）')
RECOMMENDED_IMG_MAP = str(IMAGE_FONT_LIBRARY / r'简繁\ttf\方正兰亭圆_GBK_中粗.ttf')
RECOMMENDED_IMG_SEL = str(IMAGE_FONT_LIBRARY / r'简繁\otf\方正粗圆_GBK.OTF')

# 当前 Alice 补丁实际使用的文本/图片字体；GUI 的“推荐”预设即此组合
ALICE_RECOMMENDED = {
    'a': r'E:\BDRIP\超级字体整合包 XZ\完整包\Adobe\CJK\SourceHanSansSC-Regular.otf',
    'b': r'C:\Windows\Fonts\SourceHanSansSC-Bold.otf',
    'c': r'E:\BDRIP\超级字体整合包 XZ\完整包\Adobe\CJK\SourceHanSansSC-Regular.otf',
    'd': r'E:\BDRIP\超级字体整合包 XZ\完整包\Adobe\CJK\SourceHanSansSC-Regular.otf',
    'dbg': r'C:\Windows\Fonts\SourceHanSansSC-Bold.otf',
    'sys': r'C:\Windows\Fonts\SourceHanSansSC-Bold.otf',
    'img_map': RECOMMENDED_IMG_MAP,
    'img_sel': RECOMMENDED_IMG_SEL,
}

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


def normalize_config(cfg):
    out = {}
    for fam, val in (cfg or {}).items():
        if fam not in FAMILIES:
            raise ValueError('unknown font family: %s (expected %s)' % (fam, '/'.join(FAMILIES)))
        p = resolve_font(val)
        if p:
            validate_font(p)
            out[fam] = p
    return out


def load_config(path):
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    raw = json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(raw, dict):
        return {}
    return normalize_config(raw)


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
        return {k: resolve_font(v) for k, v in ALICE_RECOMMENDED.items() if resolve_font(v)}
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

    vars_ = {fam: tk.StringVar(value=(cfg.get(fam) or (ALICE_RECOMMENDED.get(fam, '') if fam in ('img_map', 'img_sel') else ''))) for fam in FAMILIES}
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
        if name in ('Alice 当前推荐', '当前补丁推荐'):
            for fam in FAMILIES:
                vars_[fam].set(got.get(fam, ''))
        else:
            for fam in ('a', 'b', 'c', 'd', 'dbg', 'sys'):
                vars_[fam].set(got.get(fam, ''))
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

    ttk.Button(frm, text='全部恢复推荐（当前补丁）', command=clear_all).grid(row=10, column=0, sticky='w', pady=(8, 4))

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
