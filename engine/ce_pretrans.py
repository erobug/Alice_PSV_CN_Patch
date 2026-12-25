# -*- coding: utf-8 -*-
"""Build a PSV text mapping from the DeepSeek pretranslation SQLite database.

The database's `source` strings are the in-game display text:
    speaker_prefix + message body, with tags and line breaks removed and
    [print value="firstname"] / [print value="familyname"] substituted by
    the default name "アリス" / "リデル".
`machineTrans` is JSON: {"rengong": "<Chinese>"}.

This module reconstructs per-message Chinese bodies (speaker prefix removed,
print macros restored) and select words, plus a canonical speaker-name map
derived from the translated prefixes.
"""
import sys, re, json, sqlite3, collections
from pathlib import Path
from urllib.parse import quote as _url_quote

TAG_RE = re.compile(r'\[[^\]]*\]')
PREFIX_RE = re.compile(r'^([^「（(]{1,12}?)([「（(])')
FIRST_RE = re.compile(r'\[print\s+value="firstname"\]', re.I)
FAMILY_RE = re.compile(r'\[print\s+value="(?:familyname|lastname)"\]', re.I)
NAME_ATTR_RE = re.compile(r'(?i)\bname\s*=\s*"([^"]*)"')
PREFIX_LIKE_RE = re.compile(r'^([^「（(]{1,12}?)([「（(])')


def _norm_src(s, normalize_punct=False):
    s = s.replace(' ', '').replace('\u3000', '').replace('\r', '').replace('\n', '').replace('\t', '')
    if normalize_punct:
        s = (s.replace('？', '?').replace('！', '!').replace('（', '(').replace('）', ')')
              .replace('…', '...').replace('～', '~').replace('：', ':').replace('，', ',').replace('．', '.'))
    return s
WORD_RE = re.compile(r'word\s*=\s*"([^"]*)"', re.S)
MSG_RE = re.compile(r'\[message\b([^\]]*)\](.*?)\[/message\]', re.S | re.I)
SEL_RE = re.compile(r'\[select\b([^\]]*)\]', re.S | re.I)

DEFAULT_PRETRANS = r'<Alice-input>\新装版ハートの国のアリス ～Wonderful Wonder World～.sqlite'

# 人工修正：MT 漏掉玩家名宏的个别句（(script, ordinal) -> 函数）
MANUAL_FIRSTNAME_FIXES = {}



def _plain(body, first='アリス', family='リデル', normalize_punct=False):
    """Display form of a script body as used by the pretranslation DB."""
    s = body
    s = FIRST_RE.sub(first, s)
    s = FAMILY_RE.sub(family, s)
    s = TAG_RE.sub('', s)
    s = s.replace('\r', '').replace('\n', '').replace('\t', '')
    s = s.replace(' ', '').replace('\u3000', '')
    if normalize_punct:
        s = (s.replace('？', '?').replace('！', '!').replace('（', '(').replace('）', ')').replace('…', '...').replace('～', '~').replace('：', ':').replace('，', ',').replace('．', '.'))
    return s.strip()


def load_rows(sqlite_path, normalize_punct=False):
    uri = 'file:' + _url_quote(Path(sqlite_path).resolve().as_posix(), safe=':/') + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    try:
        rows = con.execute('SELECT id, source, machineTrans, origin FROM artificialtrans ORDER BY id').fetchall()
    finally:
        con.close()
    src2 = {}
    dup = 0
    bad = 0
    empty_tr = 0
    for rid, src, mt, origin in rows:
        try:
            j = json.loads(mt)
            tr = j['rengong']
        except Exception:
            bad += 1
            continue
        if not isinstance(tr, str) or not tr.strip():
            empty_tr += 1
            continue
        key = _norm_src(src, normalize_punct)
        if key in src2:
            dup += 1
            continue
        src2[key] = (rid, tr)
    return rows, src2, {'rows': len(rows), 'unique_source': len(src2), 'duplicate_source': dup, 'bad_json': bad, 'empty_translation': empty_tr}


def _candidates(attrs, body, player='アリス', family='リデル', prefix_mode='speaker', normalize_punct=False):
    b = _plain(body, first=player, family=family, normalize_punct=normalize_punct)
    if prefix_mode == 'none':
        return [(b, '', b)]
    nm = NAME_ATTR_RE.search(attrs)
    out = []
    if nm:
        out.append((nm.group(1) + b, nm.group(1), b))
    else:
        out.append((b, '', b))
        if b.startswith(('「', '（', '(')):
            out.append((player + b, player, b))
    return out


def build_mapping(psv_scripts, sqlite_path, player_src='アリス', family_src='リデル', player_cn=None, family_cn=None, prefix_mode='auto', name_map_override=None, normalize_punct=False, nameplate_mode='off', nameplate_glossary=None):
    rows, src2, db_stats = load_rows(sqlite_path, normalize_punct=normalize_punct)
    if prefix_mode == 'auto':
        pcount = sum(1 for k in src2 if PREFIX_LIKE_RE.match(k))
        prefix_mode = 'speaker' if src2 and pcount / len(src2) > 0.2 else 'none'
    # ---- pass 1: collect raw matches, prefixes, name variants, placeholders
    metas = []  # per script: list of message meta dicts
    sel_metas = []
    prefix_pairs = collections.Counter()
    name_variants = collections.defaultdict(collections.Counter)
    name_attr_occurrence = collections.Counter()
    fam_candidates = collections.Counter()
    used_rows = set()
    raw_unmatched = []
    for sc in psv_scripts:
        ms = []
        for mi, m in enumerate(MSG_RE.finditer(sc['text'])):
            attrs, body = m.group(1), m.group(2)
            hit = None
            for cand, psrc, b in _candidates(attrs, body, player=player_src, family=family_src, prefix_mode=prefix_mode, normalize_punct=normalize_punct):
                if cand in src2:
                    hit = (cand, psrc, b, src2[cand])
                    break
            rec = {'attrs': attrs, 'body': body, 'hit': hit, 'has_first': bool(FIRST_RE.search(body)),
                   'has_family': bool(FAMILY_RE.search(body)), 'name_attr': (NAME_ATTR_RE.search(attrs).group(1) if NAME_ATTR_RE.search(attrs) else None)}
            if hit:
                used_rows.add(hit[3][0])
                rid, tr = hit[3]
                psrc = hit[1]
                if psrc:
                    mm = PREFIX_RE.match(tr)
                    if mm:
                        tname = mm.group(1).rstrip('：: ')
                        tbody = tr[mm.end(1):]
                        prefix_pairs[(psrc, tname)] += 1
                        rec['prefix_src'] = psrc
                        rec['prefix_cn'] = tname
                        rec['trans_body'] = tbody
                    else:
                        rec['prefix_src'] = psrc
                        rec['trans_body'] = tr
                        rec['prefix_parse_failed'] = True
                else:
                    rec['prefix_src'] = ''
                    rec['trans_body'] = tr
                if rec['name_attr'] is not None:
                    name_attr_occurrence[rec['name_attr']] += 1
                    if rec.get('prefix_cn'):
                        name_variants[rec['name_attr']][rec['prefix_cn']] += 1
                # Family-name translation candidates (e.g. 雪拉·罗赞)
                if rec['has_family']:
                    for fm in re.finditer(re.escape(player_cn_guess(prefix_pairs, player_src)) + r'[·＝=]([^\s，。、！？!?）」』·]{1,6})', rec['trans_body']):
                        fam_candidates[fm.group(1)] += 1
            else:
                raw_unmatched.append((sc['name'], mi, body))
            ms.append(rec)
        metas.append({'script': sc['name'], 'messages': ms})
        sm = []
        for m in SEL_RE.finditer(sc['text']):
            wm = WORD_RE.search(m.group(0))
            if not wm:
                sm.append({'psv_start': m.start(), 'psv_end': m.end(), 'attrs': m.group(1), 'word': None,
                           'psv_word': None, 'match': None})
                continue
            w = wm.group(1)
            hit = src2.get(_norm_src(w, normalize_punct))
            if hit:
                used_rows.add(hit[0])
            sm.append({'psv_start': m.start(), 'psv_end': m.end(), 'attrs': m.group(1), 'word': w,
                       'psv_word': w, 'match': ({'cn': hit[1], 'kind': 'pretrans', 'db_id': hit[0]} if hit else None)})
        sel_metas.append({'name': sc['name'], 'selects': sm})

    # canonical player name and family name
    player_votes = collections.Counter()
    for (psrc, tname), cnt in prefix_pairs.items():
        if psrc == player_src:
            player_votes[tname] += cnt
    if player_cn is None:
        if player_votes:
            player_cn = player_votes.most_common(1)[0][0]
        else:
            pv = collections.Counter()
            short_re = re.compile(r'^[「（(]([\u4e00-\u9fff]{2,8})[」）)]$')
            for k, (rid, tr) in src2.items():
                if k in ('「%s」' % player_src, '（%s）' % player_src, '(%s)' % player_src):
                    m = short_re.match(tr)
                    if m: pv[m.group(1)] += 1
            player_cn = pv.most_common(1)[0][0] if pv else player_src
    if family_cn is None:
        if fam_candidates:
            family_cn = fam_candidates.most_common(1)[0][0]
        else:
            fv = collections.Counter()
            for k, (rid, tr) in src2.items():
                if family_src in k and player_cn in tr:
                    for fm in re.finditer(re.escape(player_cn) + r'[·＝=・]([\u4e00-\u9fff]{1,6})', tr):
                        fv[fm.group(1)] += 1
            family_cn = fv.most_common(1)[0][0] if fv else family_src
    explicit_skip = set()
    if name_map_override is not None:
        explicit_map = {k: v for k, v in name_map_override.items() if isinstance(v, str) and v}
        explicit_skip = {k for k, v in name_map_override.items() if not (isinstance(v, str) and v)}
        name_map = dict(explicit_map)
    else:
        name_map = {k: v.most_common(1)[0][0] for k, v in sorted(name_variants.items())}
    name_map_variants = {k: dict(v) for k, v in name_variants.items() if len(v) > 1}
    name_mining = {'mode': nameplate_mode}
    if nameplate_mode != 'off':
        missing = [n for n in sorted(name_attr_occurrence) if n not in name_map and n not in explicit_skip]
        if missing:
            from nameplate_miner import collect_names as mine_names, summarize as summarize_names
            miner_rows = []
            for rid, src, mt, origin in rows:
                try:
                    tr = json.loads(mt)['rengong']
                except Exception:
                    continue
                miner_rows.append((rid, src, tr, _norm_src(src, normalize_punct), _norm_src(tr, normalize_punct)))
            mined = mine_names(missing, miner_rows, glossary=nameplate_glossary,
                               prefix_mode=prefix_mode,
                               allow_low_confidence=(nameplate_mode == 'low'),
                               occurrence=name_attr_occurrence)
            for _name, _r in mined.items():
                if _r.get('applied') and _r.get('cn'):
                    name_map[_name] = _r['cn']
            name_mining = summarize_names(mined)
            name_mining['mode'] = nameplate_mode
    # ---- pass 2: build final message mapping with placeholder restoration
    placeholder_stats = collections.Counter()
    name_issues = []
    mapping_scripts = []
    unmatched_msgs = []
    body_stats = []
    for sc, meta in zip(psv_scripts, metas):
        out_msgs = []
        for mi, rec in enumerate(meta['messages']):
            hit = rec['hit']
            match = None
            if hit:
                cand, psrc, b, (rid, tr) = hit
                tb = rec.get('trans_body', tr)
                if rec.get('prefix_parse_failed'):
                    # keep translation intact; flag
                    placeholder_stats['prefix_parse_failed'] += 1
                if rec['has_first']:
                    if not player_cn:
                        placeholder_stats['firstname_empty_in_db'] += 1
                    else:
                        cnt = tb.count(player_cn)
                        if cnt:
                            tb = tb.replace(player_cn, '[print value="firstname"]')
                            placeholder_stats['firstname_restored'] += 1
                        else:
                            fix = MANUAL_FIRSTNAME_FIXES.get((sc['name'], mi))
                            if fix and fix(tb) != tb:
                                tb = fix(tb)
                                placeholder_stats['firstname_manual_fix'] += 1
                            else:
                                placeholder_stats['firstname_missing'] += 1
                                body_stats.append({'script': sc['name'], 'ordinal': mi, 'issue': 'firstname_missing', 'tr': tr[:120]})
                if rec['has_family']:
                    if not family_cn:
                        placeholder_stats['familyname_empty_in_db'] += 1
                    else:
                        cnt = tb.count(family_cn)
                        if cnt:
                            tb = tb.replace(family_cn, '[print value="familyname"]')
                            placeholder_stats['familyname_restored'] += 1
                        else:
                            placeholder_stats['familyname_missing'] += 1
                            body_stats.append({'script': sc['name'], 'ordinal': mi, 'issue': 'familyname_missing', 'tr': tr[:120]})
                match = {'cn': tb, 'kind': 'pretrans', 'db_id': rid, 'source': cand,
                         'prefix_src': psrc, 'prefix_cn': rec.get('prefix_cn', '')}
                if rec['name_attr'] is not None and rec['name_attr'] not in name_map:
                    name_issues.append((sc['name'], mi, rec['name_attr']))
            else:
                unmatched_msgs.append({'script': sc['name'], 'ordinal': mi, 'body': rec['body']})
            # positions are filled later by builder using its own regex; only content needed
            out_msgs.append({'ordinal': mi, 'psv_attrs': rec['attrs'], 'psv_body': rec['body'],
                             'match': match})
        mapping_scripts.append({'name': sc['name'], 'text': sc['text'], 'messages': out_msgs})
    mapping = {'scripts': mapping_scripts, 'selects': sel_metas, 'name_map': name_map}
    report = {
        'db': {'path': str(sqlite_path), **db_stats},
        'messages_total': sum(len(s['messages']) for s in mapping_scripts),
        'messages_matched': sum(1 for s in mapping_scripts for m in s['messages'] if m['match']),
        'messages_unmatched': len(unmatched_msgs),
        'unmatched_message_scripts': dict(collections.Counter(u['script'] for u in unmatched_msgs)),
        'unmatched_messages_sample': unmatched_msgs[:20],
        'selects_total': sum(len(s['selects']) for s in sel_metas),
        'selects_matched': sum(1 for s in sel_metas for x in s['selects'] if x['match']),
        'selects_unmatched': sum(1 for s in sel_metas for x in s['selects'] if not x['match']),
        'rows_used': len(used_rows),
        'rows_total': len(rows),
        'rows_unused': len(rows) - len(used_rows),
        'prefix_mode': prefix_mode, 'normalize_punct': normalize_punct,
        'player_name_src': player_src, 'player_name_cn': player_cn,
        'family_name_src': family_src, 'family_name_cn': family_cn,
        'name_map': name_map,
        'name_variants': name_map_variants,
        'name_mining': name_mining,
        'name_map_missing_for_test': [n for n in set(NAME_ATTR_RE.search(m.group(1)).group(1) for sc in psv_scripts for m in MSG_RE.finditer(sc['text']) if NAME_ATTR_RE.search(m.group(1))) if n not in name_map],
        'placeholder_stats': dict(placeholder_stats),
        'name_attr_issues': name_issues[:20],
        'translation_chars': len(set(''.join(m['match']['cn'] for s in mapping_scripts for m in s['messages'] if m['match']) + ''.join(v for v in name_map.values()))),
    }
    mapping['pretrans_report'] = report
    return mapping, report


_player_guess_cache = {}


def player_cn_guess(prefix_pairs, player_src='アリス'):
    # used only inside pass 1 for family candidate regex; derive current most common
    if prefix_pairs:
        votes = collections.Counter()
        for (psrc, tname), cnt in prefix_pairs.items():
            if psrc == player_src:
                votes[tname] += cnt
        if votes:
            return votes.most_common(1)[0][0]
    return '爱丽丝'


if __name__ == '__main__':
    from ce_native import StandardCp932
    from ce_matching import load_psv_scripts
    psv = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent / 'build' / 'original_psv' / 'DATA')
    db = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_PRETRANS
    nc = StandardCp932()
    scripts = load_psv_scripts(psv, nc)
    mapping, report = build_mapping(scripts, db)
    out = Path(__file__).resolve().parent.parent / 'analysis_pretrans'
    out.mkdir(exist_ok=True)
    (out / 'mapping.json').write_text(json.dumps({k: v for k, v in mapping.items() if k != 'scripts'}, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('messages_total', 'messages_matched', 'messages_unmatched', 'selects_total', 'selects_matched', 'selects_unmatched', 'rows_used', 'rows_total', 'rows_unused', 'player_name_cn', 'family_name_cn')}, ensure_ascii=False, indent=2))
    print('names', len(report['name_map']), 'variants', report['name_variants'])
    print('placeholders', report['placeholder_stats'])
