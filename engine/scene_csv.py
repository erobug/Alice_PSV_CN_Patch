# -*- coding: utf-8 -*-
"""Scene-script CSV export/import with pretranslation match columns.

Rows are produced from the original PSV KS scripts (messages + word selects)
in script order, so the CSV follows the actual game scenes, speakers and
labels. Matching columns tie each row to a pretranslation DB row:

  script, row_no, row_type, label, window, name, voice, face,
  psv_text, psv_source, db_id, db_source, translation, status

- `translation` is the editable translation (raw DB `machineTrans.rengong`).
- Export includes all PSV messages/selects, matched or not.
- Import updates matched rows by `db_id`; an unmatched row with a non-empty
  `translation` is inserted as a new artificialtrans row using `psv_source`.
- Empty `translation` on a matched row writes an empty `rengong`.
- CSV is UTF-8 BOM. Rows are matched again with the same logic as the patch
  builder (profile prefix_mode/player/family/normalize_punct).
"""
import csv
import json
import re
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote as _url_quote

from ce_native import StandardCp932
from ce_akb import read_akb
import qpk_codec
from ce_pretrans import (build_mapping, load_rows, _candidates, MSG_RE, SEL_RE,
                         NAME_ATTR_RE, _norm_src)

HEADERS = [
    'script', 'row_no', 'row_type', 'label', 'window', 'name', 'voice', 'face',
    'psv_text', 'psv_source', 'db_id', 'db_source', 'translation', 'status',
]
ID_KEYS = ('db_id', 'id', 'ID', '编号')
TRANS_KEYS = ('translation', '译文', '中文', '中文译名', 'rengong')
PSV_SOURCE_KEYS = ('psv_source', 'source_key', 'psv原文', '原文')
DB_SOURCE_KEYS = ('db_source',)
LABEL_RE = re.compile(r'(?m)^\s*\*([^\r\n]*)')


def _attrs(text, key):
    m = re.search(r'(?i)\b%s\s*=\s*"([^"]*)"' % re.escape(key), text or '')
    return m.group(1) if m else ''


def _psv_text(body):
    if body is None:
        return ''
    return body.replace('\r\n', '\n').replace('\r', '\n').strip()


def _raw_db(db_path):
    """id -> (source, rengong) and list rows."""
    uri = 'file:' + _url_quote(Path(db_path).resolve().as_posix(), safe=':/') + '?mode=ro'
    usec = sqlite3.connect(uri, uri=True)
    try:
        rows = usec.execute('SELECT id, source, machineTrans, origin FROM artificialtrans ORDER BY id').fetchall()
    finally:
        usec.close()
    by_id = {}
    for rid, src, mt, org in rows:
        try:
            j = json.loads(mt)
            tr = j.get('rengong', '') if isinstance(j, dict) else ''
        except Exception:
            tr = ''
        by_id[rid] = (src, tr)
    return rows, by_id


def _load_psv_scripts_canonical(data_dir, nc):
    """Load KS scripts using unique canonical AKB filenames (avoids duplicate comment headers)."""
    entries = qpk_codec.parse((data_dir / 'KS.QPI').read_bytes(), (data_dir / 'KS.QPK').read_bytes())
    live = [e for e in entries if e['live']]
    akb = read_akb(live[0]['raw'])
    script_entries = live[1:]
    akb_files = akb['files']
    out = []
    for i, e in enumerate(script_entries):
        raw = e['raw']
        t = nc.decode(raw)
        if i < len(akb_files):
            name = akb_files[i]['name'] + '.ks'
        else:
            head = t.split('\r\n', 1)[0]
            name = head[2:].strip() if head.startswith('; ') else head.strip()
            if not name.endswith('.ks'):
                name += '.ks'
        out.append({'name': name, 'text': t, 'raw': raw, 'index': e['index']})
    return out


def export_scene_csv(psv, db_path, profile, csv_path):
    """Export PSV scripts as rows with speaker/voice and DB match columns."""
    psv_path = Path(psv)
    data_dir = psv_path / 'DATA' if (psv_path / 'DATA').is_dir() else psv_path
    if not (data_dir / 'KS.QPI').exists():
        raise FileNotFoundError('KS.QPI not found under: %s' % data_dir)
    nc = StandardCp932()
    scripts = _load_psv_scripts_canonical(data_dir, nc)
    prof = profile or {}
    mapping, report = build_mapping(
        scripts, db_path,
        player_src=prof.get('player_src') or '',
        family_src=prof.get('family_src') or '',
        player_cn=prof.get('player_cn'),
        family_cn=prof.get('family_cn'),
        prefix_mode=prof.get('prefix_mode') or 'auto',
        name_map_override=None,
        normalize_punct=bool(prof.get('normalize_punct', False)),
        nameplate_mode='off',
    )
    prefix_mode = report.get('prefix_mode') or 'none'
    normalize = bool(report.get('normalize_punct', False))
    player_src = prof.get('player_src') or ''
    family_src = prof.get('family_src') or ''
    _, raw_by_id = _raw_db(db_path)

    out = Path(csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {'rows': 0, 'message': 0, 'select': 0, 'matched': 0, 'unmatched': 0}
    with out.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for si_script, (sc, msc) in enumerate(zip(scripts, mapping['scripts'])):
            text = sc['text']
            labels = [(m.start(), m.group(1).strip()) for m in LABEL_RE.finditer(text)]

            def label_at(pos):
                cur = ''
                for lp, lv in labels:
                    if lp <= pos:
                        cur = lv
                    else:
                        break
                return cur

            msg_matches = list(MSG_RE.finditer(text))
            events = []
            for mi, rec in enumerate(msc['messages']):
                pos = msg_matches[mi].start() if mi < len(msg_matches) else 0
                attrs = rec.get('psv_attrs', '')
                body = rec.get('psv_body', '')
                psv_text = _psv_text(body)
                try:
                    cands = _candidates(attrs, body, player=player_src, family=family_src,
                                        prefix_mode=prefix_mode, normalize_punct=normalize)
                    psv_source = cands[0][0] if cands else ''
                except Exception:
                    psv_source = ''
                match = rec.get('match')
                db_id = match.get('db_id') if match else None
                db_source = ''
                trans = ''
                if db_id is not None:
                    db_source, trans = raw_by_id.get(db_id, ('', ''))
                events.append((pos, 0, {
                    'row_type': 'message',
                    'label': label_at(pos),
                    'window': _attrs(attrs, 'window'),
                    'name': _attrs(attrs, 'name'),
                    'voice': _attrs(attrs, 'voice'),
                    'face': _attrs(attrs, 'face'),
                    'psv_text': psv_text,
                    'psv_source': psv_source,
                    'db_id': db_id if db_id is not None else '',
                    'db_source': db_source,
                    'translation': trans,
                    'status': 'matched' if db_id is not None else 'unmatched',
                }))
            # selects for this script (positional 1:1 with scripts, avoids duplicate-name collision)
            sels_list = mapping.get('selects', [])
            sel_meta = sels_list[si_script] if si_script < len(sels_list) else None
            if sel_meta:
                for si, s in enumerate(sel_meta.get('selects', [])):
                    pos = s.get('psv_start', 0)
                    match = s.get('match')
                    db_id = match.get('db_id') if match else None
                    db_source = ''
                    trans = ''
                    if db_id is not None:
                        db_source, trans = raw_by_id.get(db_id, ('', ''))
                    word = s.get('psv_word') or ''
                    events.append((pos, 1, {
                        'row_type': 'select',
                        'label': label_at(pos),
                        'window': '', 'name': '', 'voice': '', 'face': '',
                        'psv_text': word,
                        'psv_source': word,
                        'db_id': db_id if db_id is not None else '',
                        'db_source': db_source,
                        'translation': trans,
                        'status': 'matched' if db_id is not None else 'unmatched',
                    }))
            events.sort(key=lambda x: (x[0], x[1]))
            for rn, (pos, _typ, row) in enumerate(events, start=1):
                row['script'] = sc['name']
                row['row_no'] = rn
                counts['rows'] += 1
                counts[row['row_type']] += 1
                counts['matched' if row['status'] == 'matched' else 'unmatched'] += 1
                w.writerow([row.get(k, '') for k in HEADERS])
    counts['scripts'] = len(scripts)
    counts['db_id_used'] = report.get('rows_used')
    counts['messages_total'] = report.get('messages_total')
    counts['selects_total'] = report.get('selects_total')
    return counts


def _backup_path(db):
    stamp = time.strftime('%Y%m%d_%H%M%S')
    p = db.with_name(db.name + '.bak_' + stamp)
    i = 1
    while p.exists():
        p = db.with_name(db.name + '.bak_%s_%d' % (stamp, i))
        i += 1
    return p


def _pick(fields, keys):
    for name in fields:
        if name and name.strip() in keys:
            return name
    return None


def import_scene_csv(csv_path, db_path, db_out=None, backup=True):
    """Apply scene CSV edits to the DB; insert unmatched rows when filled."""
    csv_p = Path(csv_path)
    db = Path(db_path)
    if not csv_p.exists():
        raise FileNotFoundError('scene CSV not found: %s' % csv_path)
    if not db.exists():
        raise FileNotFoundError('pretranslation sqlite not found: %s' % db_path)

    updates = {}
    sources = {}
    inserts = []
    duplicate_ids = 0
    conflicting_ids = 0
    invalid_rows = 0
    skipped_blank = 0
    skipped_no_source = 0
    with csv_p.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        id_key = _pick(fields, ID_KEYS)
        tr_key = _pick(fields, TRANS_KEYS)
        src_key = _pick(fields, PSV_SOURCE_KEYS)
        dbsrc_key = _pick(fields, DB_SOURCE_KEYS)
        if not tr_key or (not id_key and not src_key):
            raise ValueError('scene CSV 需要 translation 以及 db_id/psv_source 列（当前表头: %s）' % ', '.join(str(x) for x in fields))
        for row in reader:
            tr = row.get(tr_key)
            tr = '' if tr is None else str(tr)
            raw_id = (row.get(id_key) or '').strip() if id_key else ''
            if raw_id:
                try:
                    rid = int(raw_id)
                except ValueError:
                    invalid_rows += 1
                    continue
                if rid in updates:
                    duplicate_ids += 1
                    if updates[rid] != tr:
                        conflicting_ids += 1
                updates[rid] = tr
                continue
            # unmatched row: fill translation inserts a DB row
            if not tr.strip():
                skipped_blank += 1
                continue
            src = (row.get(src_key) or '').strip() if src_key else ''
            if not src and dbsrc_key:
                src = (row.get(dbsrc_key) or '').strip()
            if not src:
                skipped_no_source += 1
                continue
            inserts.append((src, tr))

    target = Path(db_out) if db_out else db
    backup_path = None
    if target.resolve() != db.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db, target)
    elif backup:
        backup_path = _backup_path(db)
        shutil.copy2(db, backup_path)

    con = sqlite3.connect(str(target))
    updated = unchanged = inserted = updated_by_source = missing_in_db = 0
    inserted_sources = {}
    try:
        db_rows = con.execute('SELECT id, source, machineTrans FROM artificialtrans ORDER BY id').fetchall()
        source_to_id = {}
        for rid, src, mt in db_rows:
            norm_k = _norm_src(src)
            if norm_k not in source_to_id:
                source_to_id[norm_k] = rid
        changed = []
        # handle explicit db_id updates
        id_to_mt = {rid: mt for rid, src, mt in db_rows}
        for rid, tr in updates.items():
            if rid not in id_to_mt:
                missing_in_db += 1
                continue
            obj = {}
            try:
                p = json.loads(id_to_mt[rid]) if id_to_mt[rid] else {}
                if isinstance(p, dict):
                    obj = p
            except Exception:
                obj = {}
            if obj.get('rengong') == tr:
                unchanged += 1
            else:
                obj['rengong'] = tr
                changed.append((json.dumps(obj, ensure_ascii=False), rid))
                updated += 1
        # handle unmatched rows with translation: update existing normalized source or insert
        for src, tr in inserts:
            norm_k = _norm_src(src)
            if norm_k in source_to_id:
                rid = source_to_id[norm_k]
                if rid in updates:
                    # an explicit db_id row already handles this row
                    continue
                obj = {}
                try:
                    p = json.loads(id_to_mt[rid]) if id_to_mt[rid] else {}
                    if isinstance(p, dict):
                        obj = p
                except Exception:
                    obj = {}
                if obj.get('rengong') == tr:
                    unchanged += 1
                else:
                    obj['rengong'] = tr
                    changed.append((json.dumps(obj, ensure_ascii=False), rid))
                    updated_by_source += 1
                id_to_mt[rid] = json.dumps(obj, ensure_ascii=False)
                continue
            if norm_k in inserted_sources:
                # duplicate unmatched source in the same CSV: last value wins
                rid = inserted_sources[norm_k]
                mt = json.dumps({'rengong': tr}, ensure_ascii=False)
                changed.append((mt, rid))
                updated_by_source += 1
                continue
            mt = json.dumps({'rengong': tr}, ensure_ascii=False)
            cur = con.execute('INSERT INTO artificialtrans(source,machineTrans,origin) VALUES(?,?,?)',
                              (src, mt, src))
            rid = cur.lastrowid
            inserted_sources[norm_k] = rid
            inserted += 1
        if changed:
            con.executemany('UPDATE artificialtrans SET machineTrans=? WHERE id=?', changed)
        con.commit()
        db_not_in_csv = sum(1 for rid, _src, _mt in db_rows if rid not in updates)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {
        'rows_csv': len(updates) + len(inserts),
        'updated': updated,
        'unchanged': unchanged,
        'inserted': inserted,
        'updated_by_source': updated_by_source,
        'missing_in_db': missing_in_db,
        'db_not_in_csv': db_not_in_csv,
        'duplicate_ids': duplicate_ids,
        'conflicting_ids': conflicting_ids,
        'invalid_rows': invalid_rows,
        'skipped_blank': skipped_blank,
        'skipped_no_source': skipped_no_source,
        'backup': str(backup_path) if backup_path else None,
        'target': str(target),
    }
