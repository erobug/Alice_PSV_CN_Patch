# -*- coding: utf-8 -*-
"""PC translation matching helpers and PSV script text utilities (legacy helpers retained for layout/verification)."""
import sys, re, json, collections, difflib, hashlib
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent
from qpk import QPK

MSG_RE = re.compile(r'\[message\b([^\]]*)\](.*?)\[/message\]', re.S | re.I)
SEL_RE = re.compile(r'\[select\b([^\]]*)\]', re.S | re.I)
TAG_RE = re.compile(r'\[/?[a-z]+\b[^\]]*\]', re.I)
F_RE = re.compile(r'\[/?f\b[^\]]*\]', re.I)
PRINT_RE = re.compile(r'\[print\b[^\]]*\]|\[(?:first|family|last)name\]', re.I)
BR_RE = re.compile(r'\s*\[br[^\]]*\]\s*|\s*\[r\]\s*', re.I)
WORD_RE = re.compile(r'word\s*=\s*"([^"]*)"', re.S)
TABSPACE = re.compile(r'[\r\n\t ]+')



def norm_body(s):
    s = PRINT_RE.sub('<NAME>', s)
    s = F_RE.sub('', s)
    s = BR_RE.sub('', s)
    s = s.replace('\r', '').replace('\n', '').replace('\t', '').replace(' ', '')
    return s.strip()


def norm_word(s):
    s = s.replace('\r', '').replace('\n', '').strip()
    if s.startswith('「') and s.endswith('」'):
        s = s[1:-1]
    return s.strip()


def select_key(s):
    s = norm_word(s)
    s = s.strip('…‥・、。，．！？!?　 ')
    return s


def load_pc_pairs(pc_jp_dir, pc_cn_dir):
    """Yield (tag, jp_text, cn_text). Directories contain the three xp3 archives
    or extracted trees."""
    out = []
    for base in ('scenario', 'respatch', 'data'):
        jp = _open_pc_archive(Path(pc_jp_dir), base)
        cn = _open_pc_archive(Path(pc_cn_dir), base)
        if jp is None or cn is None:
            continue
        jp_map = jp['scripts']
        cn_map = cn['scripts']
        for rel, jt in jp_map.items():
            ct = cn_map.get(rel)
            if ct is None:
                continue
            out.append((f'{base}/{rel}', jt, ct))
    return out


def _open_pc_archive(root, base):
    """Return {'scripts': {rel: utf16 text}}. Accepts xp3 archive or extracted tree."""
    if root.is_dir():
        xp3 = root / f'{base}.xp3'
        if xp3.exists():
            return _read_xp3(xp3)
        for cand in (root / f'xp3_text_verified', root / 'xp3_text_verified'):
            if cand.is_dir():
                scripts = {}
                for p in cand.rglob('*.ks'):
                    try:
                        scripts[p.relative_to(cand).as_posix()] = p.read_bytes().decode('utf-16le')
                    except Exception:
                        pass
                return {'scripts': scripts}
        # maybe root is itself extracted tree
        ks = list(root.rglob('*.ks'))
        if ks:
            scripts = {}
            for p in ks:
                try:
                    scripts[p.relative_to(root).as_posix()] = p.read_bytes().decode('utf-16le')
                except Exception:
                    pass
            return {'scripts': scripts}
        return None
    return None


def _read_xp3(path):
    import xp3_read
    arc = xp3_read.XP3Archive(path)
    scripts = {}
    for e in arc.entries:
        name = e['name'].replace('\\', '/')
        if not name.lower().endswith('.ks'):
            continue
        raw = None
        try:
            raw = arc.read_member(e['name'])
        except Exception:
            # PC archive fallback: zlib members may be XOR-obfuscated per file.
            parts = []
            with arc.path.open('rb') as f:
                for seg in e['segments']:
                    f.seek(seg['offset'])
                    seg_raw = f.read(seg['stored_size'])
                    if seg['flags'] == 1:
                        parts.append(xp3_read.inflate_exact(seg_raw, seg['original_size'], where=name))
                    else:
                        parts.append(seg_raw)
            raw = b''.join(parts)
            if len(raw) >= 2:
                k = raw[0] ^ 0xFF
                if (raw[1] ^ 0xFE) == k:
                    raw = bytes(b ^ k for b in raw)
        try:
            scripts[name] = raw.decode('utf-16le')
        except Exception:
            continue
    return {'scripts': scripts}

from pathlib import PurePosixPath


def PurePosix(name):
    return name


def load_psv_scripts(psv_data_dir, nc):
    q = QPK(Path(psv_data_dir) / 'KS.QPI', Path(psv_data_dir) / 'KS.QPK')
    out = []
    for en in q.entries:
        d = q.extract(en)
        if d[:4] == b'AKB\0':
            continue
        t = nc.decode(d)
        head = t.split('\r\n', 1)[0]
        name = head[2:].strip() if head.startswith('; ') else head.strip()
        if not name.endswith('.ks'):
            name = name + '.ks'
        out.append({'name': name, 'text': t, 'raw': d})
    return out


class PcIndex:
    def __init__(self, pairs):
        self.msgs = []
        self.sel = []
        for tag, jt, ct in pairs:
            jm = list(MSG_RE.finditer(jt))
            cm = list(MSG_RE.finditer(ct))
            if len(jm) != len(cm):
                continue
            for i, (a, b) in enumerate(zip(jm, cm)):
                self.msgs.append({'tag': tag, 'i': i, 'jp': a.group(2), 'cn': b.group(2),
                                  'key': norm_body(a.group(2))})
            js = SEL_RE.findall(jt)
            cs = SEL_RE.findall(ct)
            if len(js) != len(cs):
                continue
            for i, (ja, ca) in enumerate(zip(js, cs)):
                jw = WORD_RE.search(ja)
                cw = WORD_RE.search(ca)
                if jw and cw:
                    self.sel.append({'tag': tag, 'i': i, 'jp': jw.group(1), 'cn': cw.group(1),
                                     'key': norm_word(jw.group(1)),
                                     'skey': select_key(jw.group(1))})
        self.msg_idx = collections.defaultdict(list)
        for m in self.msgs:
            self.msg_idx[m['key']].append(m)
        self.sel_idx = collections.defaultdict(list)
        self.sel_skey = collections.defaultdict(list)
        for s in self.sel:
            self.sel_idx[s['key']].append(s)
            self.sel_skey[s['skey']].append(s)

    def top_sources(self, script_name, comp):
        c = comp.get(script_name)
        if not c:
            return []
        return [t for t, _ in c.most_common(8)]


def match_all(psv_scripts, pc_index, fuzzy=True):
    """Return mapping dict and statistics."""
    MSG = MSG_RE
    # first pass: composition by unique-key matches
    comp = {}
    for sc in psv_scripts:
        c = collections.Counter()
        for m in MSG.finditer(sc['text']):
            v = pc_index.msg_idx.get(norm_body(m.group(2)))
            if v and len(v) == 1:
                c[v[0]['tag']] += 1
        comp[sc['name']] = c

    result = []
    stats = collections.Counter()
    for sc in psv_scripts:
        text = sc['text']
        msgs = list(MSG.finditer(text))
        keys = [norm_body(m.group(2)) for m in msgs]
        srcs = pc_index.top_sources(sc['name'], comp)
        src_set = set(srcs)
        # reliable anchors
        anchors = {}
        for i, k in enumerate(keys):
            v = pc_index.msg_idx.get(k)
            if v and len(v) == 1:
                anchors[i] = v[0]
        out_msgs = []
        # anchor index lists per file for fuzzy order checks
        for i, (m, k) in enumerate(zip(msgs, keys)):
            v = pc_index.msg_idx.get(k)
            rec = {'ordinal': i, 'psv_attrs': m.group(1), 'psv_body': m.group(2),
                   'psv_start': m.start(), 'psv_end': m.end(),
                   'body_start': m.start(2), 'body_end': m.end(2),
                   'match': None}
            if v:
                cns = {norm_body(x['cn']) for x in v}
                if len(v) == 1:
                    rec['match'] = dict(v[0], kind='exact')
                    stats['exact_unique'] += 1
                elif len(cns) == 1:
                    rec['match'] = dict(v[0], kind='exact_multi_same_cn')
                    stats['exact_multi_same'] += 1
                else:
                    chosen = None
                    before = [anchors[j] for j in range(i - 1, -1, -1) if j in anchors]
                    after = [anchors[j] for j in range(i + 1, len(keys)) if j in anchors]
                    if before and after and before[0]['tag'] == after[0]['tag']:
                        tag = before[0]['tag']
                        lo, hi = before[0]['i'], after[0]['i']
                        fits = [x for x in v if x['tag'] == tag and lo < x['i'] < hi]
                        if len(fits) == 1:
                            chosen = fits[0]
                    if chosen is None and before:
                        tag = before[0]['tag']
                        fits = [x for x in v if x['tag'] == tag and x['i'] > before[0]['i']]
                        if fits:
                            best = min(fits, key=lambda x: x['i'] - before[0]['i'])
                            if best['i'] - before[0]['i'] < 200:
                                chosen = best
                    if chosen is None and after:
                        tag = after[0]['tag']
                        fits = [x for x in v if x['tag'] == tag and x['i'] < after[0]['i']]
                        if fits:
                            best = max(fits, key=lambda x: x['i'])
                            if after[0]['i'] - best['i'] < 200:
                                chosen = best
                    if chosen is None:
                        top = comp[sc['name']].most_common(1)
                        if top:
                            tag = top[0][0]
                            fits = [x for x in v if x['tag'] == tag]
                            if len(fits) == 1:
                                chosen = fits[0]
                    if chosen is not None:
                        rec['match'] = dict(chosen, kind='exact_context')
                        stats['exact_context'] += 1
                    else:
                        stats['exact_ambiguous_unresolved'] += 1
            if rec['match'] is None and k:
                jp_norm = k
                # fuzzy candidates from top source files using shared 4-gram index
                if not hasattr(match_all, '_inv'):
                    inv = collections.defaultdict(set)
                    for mi, mm in enumerate(pc_index.msgs):
                        kk = mm['key']
                        if len(kk) < 4:
                            continue
                        for j in range(0, len(kk) - 3, 2):
                            inv[kk[j:j + 4]].add(mi)
                    match_all._inv = inv
                inv = match_all._inv
                overlap = collections.Counter()
                grams = [jp_norm[j:j + 4] for j in range(0, max(0, len(jp_norm) - 3), 2)]
                for g in grams:
                    for mi in inv.get(g, ()):
                        if pc_index.msgs[mi]['tag'] in src_set:
                            overlap[mi] += 1
                cands = []
                for mi, ov in overlap.most_common(30):
                    if ov < max(1, len(grams) // 4):
                        continue
                    mm = pc_index.msgs[mi]
                    if abs(len(mm['key']) - len(jp_norm)) > max(6, int(len(jp_norm) * 0.3)):
                        continue
                    r = difflib.SequenceMatcher(None, jp_norm, mm['key'], autojunk=False).ratio()
                    if r >= 0.80:
                        cands.append((r, mm))
                cands.sort(key=lambda x: -x[0])
                if cands:
                    best_r, best_m = cands[0]
                    second = cands[1][0] if len(cands) > 1 else 0
                    # order constraint relative to anchors
                    order_ok = True
                    before = [anchors[j] for j in range(i - 1, -1, -1) if j in anchors]
                    after = [anchors[j] for j in range(i + 1, len(keys)) if j in anchors]
                    if before and after and before[0]['tag'] == after[0]['tag'] == best_m['tag']:
                        order_ok = before[0]['i'] < best_m['i'] < after[0]['i']
                    elif before and before[0]['tag'] == best_m['tag']:
                        order_ok = best_m['i'] > before[0]['i']
                    elif after and after[0]['tag'] == best_m['tag']:
                        order_ok = best_m['i'] < after[0]['i']
                    # ignore repeated identical PC keys (same CN) - choose first in order
                    if fuzzy and best_r >= 0.90 and best_r - second >= 0.02 and order_ok:
                        if len(cands) > 1 and second >= 0.90 and abs(best_r - second) < 0.02:
                            stats['fuzzy_margin_reject'] += 1
                        else:
                            rec['match'] = dict(best_m, kind='fuzzy', similarity=round(best_r, 4))
                            stats['fuzzy'] += 1
                    else:
                        stats['fuzzy_reject'] += 1
                else:
                    stats['no_candidate'] += 1
            out_msgs.append(rec)
        result.append({'name': sc['name'], 'text': text, 'messages': out_msgs})

    # selects
    sel_result = []
    for sc in psv_scripts:
        text = sc['text']
        srcs = pc_index.top_sources(sc['name'], comp)
        src_set = set(srcs)
        rows = []
        for m in SEL_RE.finditer(text):
            attrs = m.group(1)
            wm = WORD_RE.search(attrs)
            rec = {'psv_start': m.start(1), 'psv_end': m.end(1), 'attrs': attrs,
                   'word': wm.group(1) if wm else None, 'match': None}
            if wm:
                w = wm.group(1)
                key = norm_word(w)
                skey = select_key(w)
                cands = pc_index.sel_idx.get(key) or pc_index.sel_skey.get(skey) or []
                if len(cands) == 1:
                    rec['match'] = dict(cands[0], kind='exact')
                elif cands:
                    cns = {x['cn'] for x in cands}
                    if len(cns) == 1:
                        rec['match'] = dict(cands[0], kind='exact_multi_same_cn')
                    else:
                        fits = [x for x in cands if x['tag'] in src_set]
                        if len(fits) == 1:
                            rec['match'] = dict(fits[0], kind='exact_context')
                        elif fits:
                            # pick most common CN
                            cc = collections.Counter(x['cn'] for x in fits)
                            rec['match'] = dict(fits[0], kind='exact_context_majority')
                if rec['match'] is None:
                    # fuzzy against select keys
                    best = None
                    scored = []
                    for x in pc_index.sel:
                        if x['tag'] not in src_set:
                            continue
                        r = difflib.SequenceMatcher(None, skey, x['skey'], autojunk=False).ratio()
                        if r >= 0.80:
                            scored.append((r, x))
                    scored.sort(key=lambda z: -z[0])
                    if scored:
                        br, bx = scored[0]
                        sec = scored[1][0] if len(scored) > 1 else 0
                        if fuzzy and br >= 0.90 and br - sec >= 0.02 and len(skey) >= 3:
                            rec['match'] = dict(bx, kind='fuzzy', similarity=round(br, 4))
            rows.append(rec)
        sel_result.append({'name': sc['name'], 'selects': rows})

    report = {
        'pc_source_files': len({m['tag'] for m in pc_index.msgs}),
        'pc_messages': len(pc_index.msgs),
        'pc_word_selects': len(pc_index.sel),
        'psv_scripts': len(psv_scripts),
        'stats': dict(stats),
        'source_composition': {name: comp[name].most_common(6) for name in comp},
    }
    return {'scripts': result, 'selects': sel_result, 'report': report}


def count_final(mapping):
    tot = matched = 0
    kinds = collections.Counter()
    sel_tot = sel_m = 0
    sel_kinds = collections.Counter()
    for sc in mapping['scripts']:
        for m in sc['messages']:
            tot += 1
            if m['match']:
                matched += 1
                kinds[m['match']['kind']] += 1
    for sc in mapping['selects']:
        for s in sc['selects']:
            sel_tot += 1
            if s['match']:
                sel_m += 1
                sel_kinds[s['match']['kind']] += 1
            elif s['word']:
                sel_kinds['unmatched_word'] += 1
    return tot, matched, kinds, sel_tot, sel_m, sel_kinds


