# -*- coding: utf-8 -*-
"""CSV export/import for nameplate candidates (DB-linked local editing).

CSV columns:
  日文名, 中文译名, 候选译名, 置信度, 来源, 出现次数, DB行, 状态

- 中文译名 is the only editable/imported column.
- Non-empty => use this translation.
- Empty => explicit skip (keep Japanese; prevent automatic refill).
- 候选译名/置信度/来源/出现次数/DB行/状态 are reference info preserved from DB matching.
- UTF-8 BOM is written so Excel opens Japanese/Chinese correctly.
"""
import csv
import io
import json
from pathlib import Path

HEADERS = ['日文名', '中文译名', '候选译名', '置信度', '来源', '出现次数', 'DB行', '状态']
NAME_KEYS = ('日文名', 'name', '日文', '原文', 'speaker')
CN_KEYS = ('中文译名', 'cn', 'translation', '译文', '中文')


def _names_ordered(occ, manual=None):
    names = []
    if hasattr(occ, 'most_common'):
        names = [n for n, _ in occ.most_common()]
    elif isinstance(occ, dict):
        names = sorted(occ, key=lambda n: -occ.get(n, 0))
    seen = set(names)
    for n in (manual or {}):
        if n not in seen:
            names.append(n)
            seen.add(n)
    return names


def _effective(name, result, manual):
    r = result or {}
    if name in manual:
        cn = manual[name] if isinstance(manual[name], str) else ''
        cn = cn.strip()
        return cn, ('手动' if cn else '停用')
    if r.get('applied') and r.get('cn'):
        return str(r.get('cn')).strip(), '自动'
    if r.get('cn'):
        return '', '待定'
    return '', '无候选'


def write_rows_csv(path, occ, results, manual=None):
    """Write the current effective decisions + candidates to a CSV file."""
    manual = manual or {}
    results = results or {}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for name in _names_ordered(occ, manual):
            r = results.get(name) or {}
            cn, status = _effective(name, r, manual)
            ev = r.get('evidence') or []
            db_ids = []
            for e in ev[:3]:
                if e.get('db_id') is not None:
                    db_ids.append(str(e.get('db_id')))
            db_rows = r.get('rows_with_name')
            if db_rows is None:
                db_rows = occ.get(name, 0) if hasattr(occ, 'get') else 0
            w.writerow([
                name, cn, r.get('cn') or '', r.get('confidence') or '',
                r.get('source') or '', occ.get(name, r.get('occ', 0)) if hasattr(occ, 'get') else r.get('occ', 0),
                db_rows, status,
            ])
    return str(p)


def _read_text(path):
    p = Path(path)
    data = p.read_bytes()
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'gbk'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', errors='replace')


def load_name_map_csv(path):
    """Read an edited CSV and return {jp_name: cn}; empty means explicit skip."""
    text = _read_text(path)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV 没有表头 / empty CSV header')
    fields = [f.strip() if f else '' for f in reader.fieldnames]
    name_key = None
    cn_key = None
    for f in fields:
        if f in NAME_KEYS:
            name_key = name_key or f
        if f in CN_KEYS:
            cn_key = cn_key or f
    if not name_key or not cn_key:
        raise ValueError('CSV 需要包含“日文名”和“中文译名”列（当前表头: %s）' % (', '.join(fields),))
    out = {}
    for row in reader:
        name = (row.get(name_key) or '').strip()
        if not name:
            continue
        cn = (row.get(cn_key) or '').strip()
        out[name] = cn
    return out


def load_name_map_file(path):
    """Load a JSON name map or CSV name table (auto-detect by extension)."""
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    if p.suffix.lower() == '.csv':
        return load_name_map_csv(p)
    raw = json.loads(p.read_text(encoding='utf-8-sig'))
    if not isinstance(raw, dict):
        return {}
    if 'name_map' in raw and isinstance(raw['name_map'], dict):
        raw = raw['name_map']
    return raw
