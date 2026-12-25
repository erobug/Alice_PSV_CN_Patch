# -*- coding: utf-8 -*-
"""Nameplate translation miner for pretranslation DBs (local, deterministic).

Signals, high to low:
  glossary : explicit shared glossary override
  prefix   : speaker-prefix gold (only when prefix_mode == 'speaker')
  direct   : exact quoted label rows 「name」 / （name）, delimiter rows
             (A=name / name=B), body-only speaker-prefix rows name「...」
  context  : CJK runs enriched in translations of rows whose source mentions
             the Japanese name, scored against DB background frequency.

A candidate is auto-applied when:
  - confidence is high (glossary / prefix / direct / strong context), or
  - allow_low_confidence=True and a non-empty candidate exists (medium/low).
"""
import re
import math
import json
import sqlite3
import collections
from pathlib import Path
from urllib.parse import quote as _url_quote

CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]+')
QUOTES = [('\u300c', '\u300d'), ('\u300e', '\u300f'), ('\uff08', '\uff09'),
          ('(', ')'), ('\u201c', '\u201d')]
BAD_EDGE = set('\u7684\u4e86\u5728\u548c\u4e0e\u8ddf\u5bf9\u5411\u628a\u88ab\u7ed9\u8ba9'
               '\u53c8\u4e5f\u90fd\u5f88\u592a\u5c31\u624d\u53ea\u8fd8\u800c\u4f46\u4e14\u6216\u53ca\u4e4b\u5176')
BAD_INNER = set('\u7684\u4e86\u548c\u4e0e\u8ddf\u540c\u53ca\u6216\u800c\u4f46\u4e14\u4e4b\u5176'
                '\u5f88\u592a\u628a\u88ab\u7ed9\u8ba9\u5bf9\u5411\u5728\u662f\u6709\u8fd9\u90a3')
BAD_START = re.compile(
    '^(' + '|'.join([
        '\u7684', '\u548c', '\u4e0e', '\u662f', '\u6211', '\u4f60', '\u4ed6', '\u5979',
        '\u5b83', '\u8fd9', '\u90a3', '\u8ba9', '\u628a', '\u5bf9', '\u5728', '\u7ed9',
        '\u5411', '\u8ddf', '\u53c8', '\u4e5f', '\u90fd', '\u5c31', '\u624d', '\u53ea',
        '\u8fd8', '\u88ab', '\u4e3a', '\u4e00\u4e2a', '\u4e00\u4f4d', '\u90a3\u4f4d',
        '\u8fd9\u4f4d', '\u90a3\u4e2a', '\u8fd9\u4e2a', '\u67d0', '\u4f4d', '\u540d',
        '\u9762\u5bf9', '\u53eb', '\u8bf4', '\u4e0d\u662f', '\u5f88', '\u592a', '\u771f',
        '\u597d', '\u4e2a', '\u4e9b', '\u7fa4', '\u5e2e', '\u59b9\u59b9', '\u59b9',
        '\u59d0\u59d0', '\u59d0', '\u54e5\u54e5', '\u54e5', '\u5f1f\u5f1f', '\u5f1f']) + ')')


def norm(s):
    return (s.replace(' ', '').replace('\u3000', '').replace('\r', '')
             .replace('\n', '').replace('\t', ''))


def load_db_rows(db_path, normalize_punct=False, max_rows=None):
    """Return (id, source, translation, norm_source, norm_translation) tuples."""
    uri = 'file:' + _url_quote(Path(db_path).resolve().as_posix(), safe=':/') + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    try:
        sql = 'SELECT id, source, machineTrans FROM artificialtrans ORDER BY id'
        if max_rows:
            sql += ' LIMIT %d' % int(max_rows)
        raw = con.execute(sql).fetchall()
    finally:
        con.close()
    out = []
    for rid, src, mt in raw:
        try:
            tr = json.loads(mt)['rengong']
        except Exception:
            continue
        ns = norm(src)
        nt = norm(tr)
        if normalize_punct:
            for a, b in (('\uff1f', '?'), ('\uff01', '!'), ('\uff08', '('),
                         ('\uff09', ')'), ('\u2026', '...'), ('\uff5e', '~')):
                ns = ns.replace(a, b)
                nt = nt.replace(a, b)
        out.append((rid, src, tr, ns, nt))
    return out


def psv_names(psv_data, nc=None):
    """Count name attributes in PSV scripts (requires ce_matching)."""
    from ce_native import StandardCp932
    from ce_matching import load_psv_scripts, MSG_RE
    nc = nc or StandardCp932()
    scripts = load_psv_scripts(psv_data, nc)
    names = collections.Counter()
    for sc in scripts:
        for m in MSG_RE.finditer(sc['text']):
            nm = re.search(r'(?i)\bname\s*=\s*"([^"]*)"', m.group(1))
            if nm:
                names[nm.group(1)] += 1
    return names


def _speaker_pairs(rows, valid_names):
    pairs = collections.defaultdict(collections.Counter)
    evidence = collections.defaultdict(list)
    for rid, src, tr, ns, nt in rows:
        m = re.match('^([^\u300c\uff08(\\s]{1,12}?)([\u300c\uff08(])', ns)
        if not m:
            continue
        spk = m.group(1)
        if spk not in valid_names:
            continue
        mm = re.match('^([^\\s\u300c\uff08(\uff1a:]{1,12}?)\\s*([\u300c\uff08(])', nt)
        if not mm:
            continue
        cn = mm.group(1)
        if 1 <= len(cn) <= 8 and cn != spk:
            pairs[spk][cn] += 1
            if len(evidence[spk]) < 3:
                evidence[spk].append({'db_id': rid, 'kind': 'speaker-prefix',
                                      'source': src[:160], 'translation': tr[:160]})
    return pairs, evidence


def _direct_evidence(name, rows):
    cands = collections.Counter()
    evidence = []

    def add(cn, votes, rid, src, tr, kind):
        if not cn or len(cn) > 12:
            return
        cands[cn] += votes
        if len(evidence) < 8:
            evidence.append({'db_id': rid, 'kind': kind, 'source': src[:160], 'translation': tr[:160]})

    esc = re.escape(name)
    for rid, src, tr, ns, nt in rows:
        if name not in ns:
            continue
        matched = False
        for a, b in QUOTES:
            the_q = a + name + b
            if ns == the_q:
                t = nt.strip()
                cn = t[1:-1].strip() if (t.startswith(a) and t.endswith(b)) else t
                add(cn, 3, rid, src, tr, 'exact-label')
                matched = True
                break
        if matched:
            continue
        m = re.search('[\uff1d=\u30fb]' + esc + '(?=[\u300d\u300f\uff09)\u3002\u3001\uff01\uff1f!?]|$)', ns)
        if m:
            for mm in re.finditer('[\uff1d=\u30fb]([\u4e00-\u9fff]{1,8})(?=[\u300d\u300f\uff09)\u3002\u3001\uff01\uff1f!?]|$)', nt):
                add(mm.group(1), 2, rid, src, tr, 'delimiter-after')
        m2 = re.search('(?:^|[\u300d\u300f\uff08(\u300c])' + esc + '[\uff1d=\u30fb]', ns)
        if m2:
            for mm in re.finditer('(?:^|[\u300d\u300f\uff08(\u300c])([\u4e00-\u9fff]{1,8})[\uff1d=\u30fb]', nt):
                add(mm.group(1), 2, rid, src, tr, 'delimiter-before')
        if ns.startswith(name + '\u300c') and len(ns) <= len(name) + 40:
            idx = nt.find('\u300c')
            if idx > 0:
                x = nt[:idx].strip('\uff1a: ')
                if 1 <= len(x) <= 8 and not re.search('[\uff0c\u3002\u3001\uff01\uff1f!?]', x):
                    add(x, 1, rid, src, tr, 'speaker-prefix')
    return cands, evidence


def all_runs(text, min_len=2, max_len=6):
    out = set()
    for run in CJK_RUN_RE.findall(text):
        L = len(run)
        for n in range(min_len, min(max_len, L) + 1):
            for i in range(L - n + 1):
                out.add(run[i:i + n])
    return out


def candidate_ok(g):
    if len(g) < 2:
        return False
    if g[0] in BAD_EDGE or g[-1] in BAD_EDGE:
        return False
    if any(ch in BAD_INNER for ch in g):
        return False
    if BAD_START.match(g):
        return False
    return True


def is_onomatopoeia(name):
    if not name:
        return False
    if len(name) >= 4 and name == name[:2] * (len(name) // 2) + name[:len(name) % 2]:
        return True
    return len(set(name)) == 1


def _right_context(name, rows, bg, total, min_rows=2, topk=8):
    hit = 0
    counts = collections.Counter()
    ev = {}
    for rid, src, tr, ns, nt in rows:
        if name not in ns:
            continue
        hit += 1
        for g in all_runs(nt):
            counts[g] += 1
            if g not in ev:
                ev[g] = {'db_id': rid, 'kind': 'context', 'source': src[:160], 'translation': tr[:160]}
    if hit < min_rows:
        return [], hit
    scored = []
    for g, c in counts.items():
        if c < min_rows:
            continue
        cov = c / hit
        if cov < 0.3:
            continue
        if not candidate_ok(g):
            continue
        bgc = bg.get(g, 0)
        p1 = c / hit
        p0 = (bgc + 0.5) / (total + 1)
        ratio = (p1 + 1e-9) / (p0 + 1e-9)
        score = (math.log(ratio) * (0.5 + cov)) + 0.6 * len(g)
        scored.append({'g': g, 'score': round(score, 2), 'ratio': round(ratio, 1),
                       'cov': round(cov, 2), 'count': c, 'bg': bgc, 'evidence': ev[g]})
    scored.sort(key=lambda x: x['score'], reverse=True)
    # Prefer a longer form when a shorter suffix/prefix has nearly the same coverage
    # (e.g. 包店 -> 面包店 / 装店 -> 服装店).
    filtered = []
    for c in scored:
        g = c['g']
        if any((g != o['g'] and g in o['g'] and len(o['g']) == len(g) + 1 and
                o['cov'] >= c['cov'] * 0.6) for o in scored):
            continue
        filtered.append(c)
    if filtered:
        scored = filtered
    return scored[:topk], hit


def collect_names(names, rows, glossary=None, prefix_mode='none', allow_low_confidence=False,
                  min_rows=2, min_cov_auto=0.6, min_ratio_auto=25, occurrence=None):
    """Mine candidates for the given Japanese name attributes.

    Returns dict name -> {name, occ, cn, source, confidence, applied,
      rows_with_name, score, ratio, cov, votes, variants, evidence, alternatives}
    `applied` is True for high-confidence candidates, or when
    allow_low_confidence=True and a non-empty candidate exists.
    """
    glossary = glossary or {}
    names = list(dict.fromkeys(names))
    occurrence = occurrence or {}
    pref, pref_ev = _speaker_pairs(rows, set(names)) if prefix_mode == 'speaker' else ({}, {})
    bg = collections.Counter()
    for rid, src, tr, ns, nt in rows:
        for g in all_runs(nt):
            if candidate_ok(g):
                bg[g] += 1
    total = len(rows)
    out = {}
    for name in names:
        row = {'name': name, 'occ': occurrence.get(name)}
        if glossary.get(name):
            row.update({'cn': glossary[name], 'source': 'glossary', 'confidence': 'high',
                        'applied': True, 'evidence': [], 'alternatives': []})
            out[name] = row
            continue
        if pref.get(name) and sum(pref[name].values()) >= 2:
            cn, votes = pref[name].most_common(1)[0]
            row.update({'cn': cn, 'source': 'prefix', 'confidence': 'high', 'applied': True,
                        'votes': votes, 'variants': dict(pref[name]),
                        'evidence': pref_ev.get(name, []),
                        'alternatives': [[k, v, 0] for k, v in pref[name].most_common(5)[1:]]})
            out[name] = row
            continue
        ev, evd = _direct_evidence(name, rows)
        ng, hit = _right_context(name, rows, bg, total)
        row['rows_with_name'] = hit
        if ev:
            cn, votes = ev.most_common(1)[0]
            row.update({'cn': cn, 'source': 'direct', 'confidence': 'high', 'applied': True,
                        'votes': votes, 'evidence': evd[:5],
                        'alternatives': [[k, v, 0] for k, v in ev.most_common(5)[1:]]})
        elif ng:
            top = ng[0]
            short_name = len(name) <= 1
            onom = is_onomatopoeia(name)
            high = (not short_name and not onom and '\u306e' not in name and
                    top['cov'] >= min_cov_auto and
                    top['ratio'] >= min_ratio_auto and hit >= max(3, min_rows))
            medium = (top['cov'] >= 0.4 and top['ratio'] >= 8)
            conf = 'high' if high else ('medium' if medium else 'low')
            applied = conf == 'high'
            if allow_low_confidence and conf in ('medium', 'low') and top['g']:
                applied = True
            row.update({'cn': top['g'], 'source': 'context', 'confidence': conf,
                        'applied': applied, 'score': top['score'], 'ratio': top['ratio'],
                        'cov': top['cov'], 'rows': hit, 'evidence': [top['evidence']],
                        'alternatives': [[x['g'], x['ratio'], x['count']] for x in ng[1:5]]})
        else:
            row.update({'cn': None, 'source': 'none', 'confidence': 'none',
                        'applied': False, 'evidence': [], 'alternatives': []})
        out[name] = row
    return out


def summarize(results):
    """Compact summary for build reports (no giant evidence arrays)."""
    counts = collections.Counter()
    applied = {}
    applied_low = []
    unresolved = []
    for name, r in results.items():
        counts['total'] += 1
        conf = r.get('confidence') or 'none'
        counts[conf] += 1
        if r.get('applied') and r.get('cn'):
            applied[name] = {'cn': r['cn'], 'source': r.get('source'), 'confidence': conf}
            counts['applied'] += 1
            if conf != 'high':
                counts['applied_low'] += 1
                applied_low.append(name)
        else:
            counts['unresolved'] += 1
            unresolved.append({
                'name': name, 'occ': r.get('occ'), 'candidate': r.get('cn'),
                'confidence': conf, 'source': r.get('source'),
                'ratio': r.get('ratio'), 'cov': r.get('cov'),
                'rows_with_name': r.get('rows_with_name'),
                'alternatives': r.get('alternatives') or [],
                'evidence': (r.get('evidence') or [])[:2],
            })
    return {'counts': dict(counts), 'applied': applied,
            'applied_low_confidence': applied_low, 'unresolved': unresolved}


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Dump mined nameplate candidates from a DB')
    ap.add_argument('--db', required=True)
    ap.add_argument('--psv', help='PSV DATA dir; if omitted use --names-json')
    ap.add_argument('--names-json', help='JSON list of names or {name: count}')
    ap.add_argument('--out', required=True)
    ap.add_argument('--allow-low-confidence', action='store_true')
    ap.add_argument('--prefix-mode', choices=['auto', 'speaker', 'none'], default='none')
    a = ap.parse_args()
    if a.psv:
        occ = psv_names(a.psv)
        names = list(occ)
    else:
        raw = json.loads(Path(a.names_json).read_text(encoding='utf-8'))
        occ = raw if isinstance(raw, dict) else {}
        names = list(occ) if isinstance(raw, dict) else list(raw)
    rows = load_db_rows(a.db)
    res = collect_names(names, rows, prefix_mode=a.prefix_mode,
                        allow_low_confidence=a.allow_low_confidence, occurrence=occ)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summarize(res)['counts'], ensure_ascii=False))
