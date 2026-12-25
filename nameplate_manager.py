# -*- coding: utf-8 -*-
"""Alice 外置姓名牌 CSV 管理器（全量译文，不依赖预翻译数据库）。"""
import csv
import sys
import threading
import traceback
from pathlib import Path

HERE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
ENGINE = HERE / 'engine'
for p in (ENGINE, HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

HEADERS = ['日文名', '中文译名', '备注']
# 开发测试脚本中的乱码占位名，正常游戏流程不使用，扫描时忽略。
IGNORE_NAMES = {'難難難難難難難', '難難難', '名名名名名名'}
NAME_KEYS = ('日文名', 'name', '日文', '原文', 'speaker')
CN_KEYS = ('中文译名', 'cn', 'translation', '译文', '中文')


def read_csv(path):
    p = Path(path)
    if not p.exists():
        return []
    text = None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'gbk'):
        try:
            text = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = p.read_text(encoding='utf-8', errors='replace')
    import io
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() if f else '' for f in (reader.fieldnames or [])]
    reader.fieldnames = fields
    name_key = next((f for f in fields if f in NAME_KEYS), None)
    cn_key = next((f for f in fields if f in CN_KEYS), None)
    note_key = next((f for f in fields if f in ('备注', 'note', '备注说明')), None)
    if not name_key:
        raise ValueError('姓名牌 CSV 需要“日文名”列')
    if not cn_key:
        cn_key = '中文译名'
    out = []
    for row in reader:
        name = (row.get(name_key) or '').strip()
        if not name:
            continue
        out.append({'name': name, 'cn': (row.get(cn_key) or '').strip(),
                    'note': (row.get(note_key) or '').strip() if note_key else ''})
    return out


def write_csv(path, rows):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for r in rows:
            w.writerow([r.get('name', ''), r.get('cn', ''), r.get('note', '')])
    return str(p)


def default_csv_path():
    base = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else HERE
    return base / 'nameplates.csv'


def run_manager(psv=None, name_csv_path=None, on_save=None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title('Alice 姓名牌管理（外置 CSV）')
    root.geometry('980x700')
    root.minsize(820, 560)

    psv_var = tk.StringVar(value=str(psv or ''))
    csv_var = tk.StringVar(value=str(name_csv_path or default_csv_path()))
    count_var = tk.StringVar(value='未扫描 PSV（可点击“扫描 PSV”）')
    status_var = tk.StringVar(value='就绪')
    rows = []
    occ = {}

    frm = ttk.Frame(root, padding=8)
    frm.pack(fill='both', expand=True)
    top = ttk.Frame(frm); top.pack(fill='x')
    ttk.Label(top, text='PSV 目录').grid(row=0, column=0, sticky='w')
    ttk.Entry(top, textvariable=psv_var, width=52).grid(row=0, column=1, sticky='ew', padx=4)
    ttk.Label(top, text='姓名牌 CSV').grid(row=1, column=0, sticky='w')
    ttk.Entry(top, textvariable=csv_var, width=52).grid(row=1, column=1, sticky='ew', padx=4)
    top.columnconfigure(1, weight=1)

    def browse_psv():
        p = filedialog.askdirectory(title='选择 PSV 游戏目录')
        if p:
            psv_var.set(p)

    def browse_csv():
        p = filedialog.askopenfilename(title='选择姓名牌 CSV', filetypes=[('CSV', '*.csv'), ('All', '*.*')])
        if p:
            csv_var.set(p)
            load_csv()

    ttk.Button(top, text='浏览…', command=browse_psv).grid(row=0, column=2, padx=2)
    ttk.Button(top, text='浏览…', command=browse_csv).grid(row=1, column=2, padx=2)

    bar = ttk.Frame(frm); bar.pack(fill='x', pady=4)
    ttk.Label(bar, textvariable=count_var).pack(side='left')
    scan_btn = ttk.Button(bar, text='扫描 PSV', command=lambda: scan_psv())
    scan_btn.pack(side='right')

    mid = ttk.Frame(frm); mid.pack(fill='both', expand=True)
    cols = ('name', 'occ', 'cn', 'state')
    tree = ttk.Treeview(mid, columns=cols, show='headings', height=18)
    for c, t, w in [('name', '日文名', 200), ('occ', '出现次数', 90), ('cn', '中文译名', 220), ('state', '状态', 120)]:
        tree.heading(c, text=t); tree.column(c, width=w, anchor='w')
    tree.pack(side='left', fill='both', expand=True)
    sb = ttk.Scrollbar(mid, orient='vertical', command=tree.yview)
    tree.configure(yscrollcommand=sb.set); sb.pack(side='right', fill='y')

    edit = ttk.LabelFrame(frm, text='编辑所选姓名')
    edit.pack(fill='x', pady=4)
    ttk.Label(edit, text='中文译名').grid(row=0, column=0, sticky='w', padx=6, pady=6)
    cn_var = tk.StringVar()
    ttk.Entry(edit, textvariable=cn_var, width=36).grid(row=0, column=1, sticky='w', padx=4, pady=6)
    note_var = tk.StringVar()
    ttk.Label(edit, text='备注').grid(row=1, column=0, sticky='w', padx=6, pady=6)
    ttk.Entry(edit, textvariable=note_var, width=52).grid(row=1, column=1, sticky='ew', padx=4, pady=6)
    edit.columnconfigure(1, weight=1)

    buttons = ttk.Frame(frm); buttons.pack(fill='x', pady=4)
    ttk.Button(buttons, text='应用修改', command=lambda: apply_selected()).pack(side='left', padx=2)
    ttk.Button(buttons, text='重新加载 CSV', command=lambda: load_csv()).pack(side='left', padx=2)
    ttk.Button(buttons, text='保存 CSV', command=lambda: save()).pack(side='right', padx=2)
    ttk.Button(buttons, text='另存为…', command=lambda: save_as()).pack(side='right', padx=2)
    ttk.Button(buttons, text='关闭', command=lambda: root.destroy()).pack(side='right', padx=2)
    ttk.Label(frm, textvariable=status_var, foreground='#555').pack(anchor='w', pady=(4, 0))

    state = {'selected': None, 'busy': False}

    def refresh():
        tree.delete(*tree.get_children())
        for i, r in enumerate(rows):
            name = r['name']
            cn = r.get('cn', '')
            st = '已译' if cn else '未译'
            if occ:
                st += ' / PSV未出现' if name not in occ else ''
            tree.insert('', 'end', iid=str(i), values=(name, occ.get(name, ''), cn, st))
        if state['selected'] is not None and 0 <= state['selected'] < len(rows):
            tree.selection_set(str(state['selected']))
        count_var.set('CSV %d 条%s' % (len(rows), '；已扫描 PSV %d 个姓名' % len(occ) if occ else '；未扫描 PSV（可点击“扫描 PSV”）'))

    def show_selected(_=None):
        sel = tree.selection()
        if not sel:
            return
        i = int(sel[0]); state['selected'] = i
        r = rows[i]
        cn_var.set(r.get('cn', ''))
        note_var.set(r.get('note', ''))

    def apply_selected():
        i = state['selected']
        if i is None or i < 0 or i >= len(rows):
            return
        rows[i]['cn'] = cn_var.get().strip()
        rows[i]['note'] = note_var.get().strip()
        refresh()
        status_var.set('已更新 %s（尚未保存）' % rows[i]['name'])

    def load_csv():
        p = csv_var.get().strip()
        try:
            loaded = read_csv(p)
        except Exception as e:
            messagebox.showerror('读取失败', str(e)); return
        rows[:] = loaded
        state['selected'] = 0 if rows else None
        refresh()
        if rows:
            tree.selection_set('0'); show_selected()
        status_var.set('已加载 %s（%d 条）' % (p, len(rows)))

    def scan_psv():
        psv = psv_var.get().strip()
        if not psv or not Path(psv).exists():
            messagebox.showwarning('缺少参数', '请先选择存在的 PSV 游戏目录。'); return
        if state['busy']:
            return
        state['busy'] = True
        scan_btn.config(state='disabled')
        status_var.set('正在扫描 PSV 姓名…')

        def worker():
            try:
                from nameplate_miner import psv_names
                d = Path(psv) / 'DATA' if (Path(psv) / 'DATA').is_dir() else Path(psv)
                co = psv_names(d)
                root.after(0, lambda: on_scanned(co))
            except Exception:
                err = traceback.format_exc()
                root.after(0, lambda: on_scan_error(err))

        def on_scanned(co):
            occ.clear(); occ.update(co)
            have = {r['name'] for r in rows}
            for name in co:
                if name in IGNORE_NAMES:
                    continue
                if name not in have:
                    rows.append({'name': name, 'cn': '', 'note': ''})
            state['busy'] = False; scan_btn.config(state='normal')
            refresh(); status_var.set('PSV 扫描完成，共 %d 个姓名' % len(co))

        def on_scan_error(err):
            state['busy'] = False; scan_btn.config(state='normal')
            status_var.set('PSV 扫描失败'); messagebox.showerror('扫描失败', err)

        threading.Thread(target=worker, daemon=True).start()

    def save():
        if state['selected'] is not None and 0 <= state['selected'] < len(rows):
            rows[state['selected']]['cn'] = cn_var.get().strip()
            rows[state['selected']]['note'] = note_var.get().strip()
        p = csv_var.get().strip()
        if not p:
            messagebox.showwarning('缺少路径', '请填写姓名牌 CSV 路径。'); return
        try:
            write_csv(p, rows)
        except Exception as e:
            messagebox.showerror('保存失败', str(e)); return
        status_var.set('已保存: ' + p)
        if on_save:
            try: on_save(p)
            except Exception: pass

    def save_as():
        p = filedialog.asksaveasfilename(title='另存姓名牌 CSV', defaultextension='.csv',
                                         initialfile=Path(csv_var.get()).name,
                                         filetypes=[('CSV', '*.csv')])
        if p:
            csv_var.set(p); save(); refresh()

    tree.bind('<<TreeviewSelect>>', show_selected)
    load_csv()
    root.mainloop()
    return 0


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--psv', default='')
    ap.add_argument('--name-csv', default=None)
    a = ap.parse_args()
    run_manager(a.psv, a.name_csv)
