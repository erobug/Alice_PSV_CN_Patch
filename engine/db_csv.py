# -*- coding: utf-8 -*-
"""Export/import the pretranslation database as an editable CSV.

CSV columns: id, source, translation, origin

- `translation` is the editable column (`machineTrans.rengong`).
- Import only updates `machineTrans.rengong` for matching `id`; other keys in
  `machineTrans` and the `source`/`origin` columns are preserved untouched.
- Empty translation is written as an empty `rengong` (explicitly blank).
- In-place import always creates a timestamped backup first unless db_out is
  given (db_out writes a modified copy and leaves the original file untouched).
"""
import csv
import json
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote as _url_quote

HEADERS = ['id', 'source', 'translation', 'origin']
ID_KEYS = ('id', 'ID', '编号', '序号')
TRANS_KEYS = ('translation', '译文', '中文', '中文译名', 'rengong', 'trans')
SOURCE_KEYS = ('source', '原文', '日文', 'source_text')
ORIGIN_KEYS = ('origin', '原始', '原件')


def _connect_ro(db_path):
    uri = 'file:' + _url_quote(Path(db_path).resolve().as_posix(), safe=':/') + '?mode=ro'
    return sqlite3.connect(uri, uri=True)


def export_db_csv(db_path, csv_path):
    """Export every row of artificialtrans to UTF-8-BOM CSV. Returns row count."""
    db = Path(db_path)
    if not db.exists():
        raise FileNotFoundError('pretranslation sqlite not found: %s' % db_path)
    out = Path(csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    con = _connect_ro(db)
    try:
        cur = con.execute('SELECT id, source, machineTrans, origin FROM artificialtrans ORDER BY id')
        n = 0
        with out.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(HEADERS)
            for rid, src, mt, org in cur:
                tr = ''
                try:
                    obj = json.loads(mt)
                    if isinstance(obj, dict):
                        v = obj.get('rengong', '')
                        tr = v if isinstance(v, str) else ('' if v is None else str(v))
                except Exception:
                    tr = ''
                w.writerow([rid, src, tr, org])
                n += 1
        return n
    finally:
        con.close()


def _pick_head(fieldnames, keys):
    for name in fieldnames:
        if name is None:
            continue
        if name.strip() in keys:
            return name
    return None


def _backup_path(db):
    stamp = time.strftime('%Y%m%d_%H%M%S')
    base = db.with_name(db.name + '.bak_' + stamp)
    p = base
    i = 1
    while p.exists():
        p = db.with_name(db.name + '.bak_%s_%d' % (stamp, i))
        i += 1
    return p


def import_db_csv(csv_path, db_path, db_out=None, backup=True, source_check=True):
    """Write CSV `translation` values back into artificialtrans.machineTrans.

    Returns a report dict:
      rows_csv, updated, unchanged, missing_in_db, db_not_in_csv,
      source_mismatch, duplicate_ids, backup, target, invalid_rows
    """
    csv_p = Path(csv_path)
    db = Path(db_path)
    if not csv_p.exists():
        raise FileNotFoundError('translation CSV not found: %s' % csv_path)
    if not db.exists():
        raise FileNotFoundError('pretranslation sqlite not found: %s' % db_path)

    # read CSV first into memory (id -> translation / source)
    updates = {}
    sources = {}
    duplicate_ids = []
    invalid_rows = 0
    with csv_p.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        id_key = _pick_head(fields, ID_KEYS)
        tr_key = _pick_head(fields, TRANS_KEYS)
        src_key = _pick_head(fields, SOURCE_KEYS)
        if not id_key or not tr_key:
            raise ValueError('CSV 需要 id 与 translation 列（当前表头: %s）' % ', '.join(str(x) for x in fields))
        for row in reader:
            raw_id = (row.get(id_key) or '').strip()
            if not raw_id:
                continue
            try:
                rid = int(raw_id)
            except ValueError:
                invalid_rows += 1
                continue
            tr = row.get(tr_key)
            tr = '' if tr is None else str(tr)
            if rid in updates:
                duplicate_ids.append(rid)
            updates[rid] = tr
            if src_key:
                sources[rid] = '' if row.get(src_key) is None else str(row.get(src_key))

    target = Path(db_out) if db_out else db
    backup_path = None
    if target.resolve() != db.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db, target)
    elif backup:
        backup_path = _backup_path(db)
        shutil.copy2(db, backup_path)

    con = sqlite3.connect(str(target))
    updated = unchanged = missing_in_db = source_mismatch = 0
    try:
        db_rows = con.execute('SELECT id, source, machineTrans FROM artificialtrans').fetchall()
        db_ids = set()
        changed = []
        for rid, src, mt in db_rows:
            db_ids.add(rid)
            if rid not in updates:
                continue
            tr = updates[rid]
            obj = {}
            if mt:
                try:
                    parsed = json.loads(mt)
                    if isinstance(parsed, dict):
                        obj = parsed
                except Exception:
                    obj = {}
            old = obj.get('rengong')
            if old == tr:
                unchanged += 1
            else:
                obj['rengong'] = tr
                changed.append((json.dumps(obj, ensure_ascii=False), rid))
                updated += 1
            if source_check and rid in sources and sources[rid] and sources[rid] != src:
                source_mismatch += 1
        if changed:
            con.executemany('UPDATE artificialtrans SET machineTrans=? WHERE id=?', changed)
            con.commit()
        missing_in_db = len([rid for rid in updates if rid not in db_ids])
        db_not_in_csv = len([rid for rid in db_ids if rid not in updates])
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {
        'rows_csv': len(updates),
        'updated': updated,
        'unchanged': unchanged,
        'missing_in_db': missing_in_db,
        'missing_examples': sorted([rid for rid in updates if rid not in db_ids])[:10],
        'db_not_in_csv': db_not_in_csv,
        'source_mismatch': source_mismatch,
        'duplicate_ids': len(duplicate_ids),
        'invalid_rows': invalid_rows,
        'backup': str(backup_path) if backup_path else None,
        'target': str(target),
    }
