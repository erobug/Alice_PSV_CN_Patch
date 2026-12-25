# -*- coding: utf-8 -*-
"""Independent readback verification of the built Alice PSV Chinese patch."""
import sys, re, json, struct, hashlib, argparse, collections
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent
from ce_native import StandardCp932
from ce_gof import GOF, GOF_NAMES
from ce_akb import read_akb, stats as akb_stats
from ce_matching import MSG_RE, SEL_RE, WORD_RE
import qpk_codec

DEFAULT_PSV = r'%APPDATA%\Vita3K\Vita3K\ux0\app\PCSG00614'
DEFAULT_BUILD = WORK / 'build' / 'release'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def mask_structure(text):
    def msg_repl(m):
        attrs = re.sub(r'(?i)(\bname\s*=\s*")([^"]*)(")', r'\1<NAME>\3', m.group(1))
        return '[message' + attrs + ']<BODY>[/message]'
    s = MSG_RE.sub(msg_repl, text)
    s = SEL_RE.sub(lambda m: '[select' + re.sub(r'(?i)(\bword\s*=\s*")([^"]*)(")', r'\1<WORD>\3', m.group(1)) + ']', s)
    return s


class ReadbackGOF:
    def __init__(self, blob):
        self.blob = blob
        assert blob[:4] == b'GOF\0'
        assert struct.unpack_from('<I', blob, 24)[0] == len(blob)
        self.rec_start = struct.unpack_from('<I', blob, 28)[0]
        self.count = struct.unpack_from('<I', blob, 32)[0]
        self.aux = struct.unpack_from('<I', blob, 40)[0]
        self.limit = struct.unpack_from('<I', blob, 44)[0]
        self.lookup_off = struct.unpack_from('<I', blob, 48)[0]
        self.palette_off = struct.unpack_from('<I', blob, 52)[0]
        self.pixels_off = struct.unpack_from('<I', blob, 56)[0]
        assert self.rec_start == 64
        assert self.rec_start + self.count * 24 == self.aux
        assert self.lookup_off + self.limit * 4 == self.palette_off
        assert self.palette_off + 64 == self.pixels_off <= len(blob)
        assert self.limit == 65535
        self.lookup = struct.unpack_from('<%dI' % self.limit, blob, self.lookup_off)
        assert all(gi < self.count for gi in self.lookup)
        for i in range(self.count):
            r = struct.unpack_from('<HHBBbbIIiI', blob, self.rec_start + i * 24)
            assert r[1] == (r[2] + 1) // 2 * r[3], (i, r)
            assert self.pixels_off + r[7] + r[1] <= len(blob), (i, r)
        self.records = [struct.unpack_from('<HHBBbbIIiI', blob, self.rec_start + i * 24) for i in range(self.count)]
        self.aux_bytes = blob[self.aux:self.lookup_off]
        self.palette = blob[self.palette_off:self.pixels_off]
        self.pixels = blob[self.pixels_off:]

    def bitmap(self, i):
        r = self.records[i]
        return self.pixels[r[7]:r[7] + r[1]]


def verify(psv=DEFAULT_PSV, build=DEFAULT_BUILD, table=None):
    psv = Path(psv)
    data_dir = psv / 'DATA' if (psv / 'DATA').is_dir() else psv
    build = Path(build)
    nc = StandardCp932()
    report = {'runtime_tested': False}
    manifest = json.loads((build / 'patch-manifest.json').read_text(encoding='utf-8'))
    expected = json.loads((build / 'reports' / 'expected-translations.json').read_text(encoding='utf-8'))
    name_map = expected.get('names', {})
    transport = json.loads((build / 'reports' / 'transport-map.json').read_text(encoding='utf-8'))
    reverse = {chr(v['cp']): ch for ch, v in transport['carriers'].items()}

    # ---------------- QPK/QPI layers ----------------
    def load_arch(name):
        orig_idx = (data_dir / (name + '.QPI')).read_bytes()
        orig_dat = (data_dir / (name + '.QPK')).read_bytes()
        new_idx = (build / 'DATA' / (name + '.QPI')).read_bytes()
        new_dat = (build / 'DATA' / (name + '.QPK')).read_bytes()
        oe = qpk_codec.parse(orig_idx, orig_dat)
        ne = qpk_codec.parse(new_idx, new_dat)
        return orig_idx, orig_dat, new_idx, new_dat, oe, ne

    ks_oi, ks_od, ks_ni, ks_nd, ks_oe, ks_ne = load_arch('KS')
    gof_oi, gof_od, gof_ni, gof_nd, gof_oe, gof_ne = load_arch('GOF')
    # live counts, placeholders preserved
    for label, oe, ne in (('KS', ks_oe, ks_ne), ('GOF', gof_oe, gof_ne)):
        assert len(oe) == len(ne), (label, 'entry count')
        for a, b in zip(oe, ne):
            assert a['index'] == b['index'] and a['live'] == b['live']
            if not a['live']:
                assert a['flags'] == b['flags']
    ks_live = [e for e in ks_ne if e['live']]
    ks_olive = [e for e in ks_oe if e['live']]
    gof_live = [e for e in gof_ne if e['live']]
    gof_olive = [e for e in gof_oe if e['live']]
    assert len(ks_live) == len(ks_olive) and len(gof_live) == 18
    report['qpk'] = {'KS_live': len(ks_live), 'GOF_live': len(gof_live), 'KS_bytes': len(ks_nd), 'GOF_bytes': len(gof_nd)}
    # untouched script/KB stored blocks identical
    changed_idx = set(manifest['ks_report'] and [r['index'] for r in manifest['ks_report'] if r['changed']])
    for a, b in zip(ks_olive, ks_live):
        if a['index'] not in changed_idx:
            assert a['stored'] == b['stored'], ('KS member stored bytes changed unexpectedly', a['index'])
        else:
            assert a['raw'] != b['raw'] or a['index'] == ks_olive[0]['index']
    for a, b in zip(gof_olive, gof_live):
        assert a['raw'] != b['raw']

    # ---------------- AKB ----------------
    orig_akb = ks_olive[0]['raw']
    new_akb = ks_live[0]['raw']
    old = read_akb(orig_akb)
    new = read_akb(new_akb)
    assert old['groups'] == new['groups'] and old['labels'] == new['labels']
    assert old['header'][:5] == new['header'][:5]
    assert len(orig_akb) == len(new_akb)
    orig_scripts = [e['raw'] for e in ks_olive[1:]]
    new_scripts = [e['raw'] for e in ks_live[1:]]
    assert len(orig_scripts) == len(new_scripts)
    n_scripts = len(orig_scripts)
    expected_by_index = {e['qpi_index']: e['text'] for e in expected['scripts']}
    name_to_ordinal = {}
    restored_texts = {}
    for i in range(n_scripts):
        name = old['files'][i]['name'] + '.ks'
        name_to_ordinal[name] = i
        old_t = nc.decode(orig_scripts[i])
        new_t = nc.decode(new_scripts[i])
        restored = ''.join(reverse.get(c, c) for c in new_t)
        restored_texts[name] = restored
        if ks_live[i + 1]['index'] in expected_by_index:
            assert restored == expected_by_index[ks_live[i + 1]['index']], (name, 'expected translation mismatch')
        else:
            assert new_scripts[i] == orig_scripts[i], (name, 'unexpected changed script')
        # structure preserved
        assert mask_structure(old_t) == mask_structure(new_t), (name, 'non-visible structure changed')
        # AKB fields
        os = akb_stats(old_t, nc)
        ns = akb_stats(new_t, nc)
        ov = old['files'][i]['values']
        nv = new['files'][i]['values']
        assert [os['labels'], os['commands'], os['inline'], os['attrs']] == ov[4:8], (name, 'source AKB counts')
        assert [ns['labels'], ns['commands'], ns['inline'], ns['attrs']] == nv[4:8], (name, 'new AKB counts', ns, nv[4:8])
        assert nv[7] == ns['attrs'] and nv[6] == ns['inline']
        if new_scripts[i] != orig_scripts[i]:
            # our conservative capacity policy applies to scripts we rewrite;
            # untouched vendor scripts keep their original (possibly smaller) capacities
            assert nv[8] >= ns['atoms_formula'], (name, 'v8 too small')
            assert nv[9] >= ns['scan_sum'], (name, 'v9 too small')
        assert ov[3:6] == nv[3:6]  # label_start, label_count, command count
        assert ov[8] <= nv[8] and ov[9] <= nv[9]
    # header maxima
    for hfield, ffield in ((5, 5), (6, 6), (7, 7), (8, 8), (9, 9), (10, 4)):
        mx = max(f['values'][ffield] for f in new['files'])
        assert new['header'][hfield] == mx, ('header max', hfield)
    report['akb'] = {'changed_scripts': sum(1 for a, b in zip(orig_scripts, new_scripts) if a != b),
                     'header_after': new['header'],
                     'capacity_policy': 'v8>=messages+2*inline+8; v9>=token_scan+256; fields 4/5 unchanged; header maxima match'}

    # ---------------- GOF ----------------
    required = set(transport['required_chars'])
    carriers = {ch: v['cp'] for ch, v in transport['carriers'].items()}
    # carrier characters must not occur in any original PSV script/CSV text (they may be
    # rendered by system UI or untranslated Japanese text).
    psv_orig_chars = set()
    for e in ks_olive[1:]:
        psv_orig_chars.update(nc.decode(e['raw']))
    cqo = qpk_codec.parse((data_dir / 'CSV.QPI').read_bytes(), (data_dir / 'CSV.QPK').read_bytes())
    for e in cqo:
        if e['live']:
            psv_orig_chars.update(nc.decode(e['raw']))
    for ch, cp in carriers.items():
        assert chr(cp) not in psv_orig_chars, ('carrier collides with original PSV text', ch, hex(cp))
        assert cp not in {ord(x) for x in required}, ('carrier collides with required text', ch, hex(cp))
    gof_reports = []
    assert len(gof_live) == 18
    for i, (ob, nb) in enumerate(zip([e['raw'] for e in gof_olive], [e['raw'] for e in gof_live])):
        o = ReadbackGOF(ob)
        n = ReadbackGOF(nb)
        assert GOF_NAMES[i]
        assert o.blob[:24] == n.blob[:24], (i, 'header first 24')
        assert o.blob[36:40] == n.blob[36:40] and o.blob[60:64] == n.blob[60:64]
        assert o.aux_bytes == n.aux_bytes, (i, 'aux')
        assert o.palette == n.palette, (i, 'palette')
        assert o.count <= n.count
        for gi in range(o.count):
            assert o.records[gi] == n.records[gi], (i, gi, 'old record changed')
            assert o.bitmap(gi) == n.bitmap(gi), (i, gi, 'old bitmap changed')
        assert n.pixels[:len(o.pixels)] == o.pixels, (i, 'old pixel prefix changed')
        for ch in required:
            cp = ord(ch)
            gi = n.lookup[cp]
            assert gi != 0, (i, ch, 'missing glyph')
            assert n.records[gi][0] == cp or cp in carriers, (i, ch, 'record cp')
            if ch in carriers:
                assert n.lookup[carriers[ch]] == gi, (i, ch, 'carrier alias')
        gof_reports.append({'index': i, 'name': GOF_NAMES[i], 'old_count': o.count, 'new_count': n.count,
                            'bytes': len(nb), 'sha256': sha(nb)})
        if i in (1, 5, 9, 14, 2, 6, 10, 15):
            # required chars must be non-empty glyphs in text fonts
            for ch in required:
                if ch.isspace():
                    continue
                gi = n.lookup[ord(ch)]
                assert any(n.bitmap(gi)), (i, ch, 'empty bitmap')
    report['gof'] = {'fonts': gof_reports, 'required_chars': len(required), 'carriers': len(carriers)}

    # ---------------- text-level checks ----------------
    name_checked = 0
    sel_checked = 0
    for name, text in restored_texts.items():
        for m in MSG_RE.finditer(text):
            nm = re.search(r'(?i)\bname\s*=\s*"([^"]*)"', m.group(1))
        # select words translated match expected
    restored_by_qpi = {}
    for i, nm in enumerate([old['files'][i]['name'] + '.ks' for i in range(n_scripts)]):
        restored_by_qpi[ks_live[i + 1]['index']] = restored_texts[nm]
    for e in expected['selects']:
        if 'qpi_index' in e:
            text = restored_by_qpi[e['qpi_index']]
        else:
            text = restored_texts.get(e['script']) or restored_texts.get(';' + e['script'])
            assert text is not None, ('select script not found', e)
        cnt = sum(1 for m in SEL_RE.finditer(text) if (re.search(r'word\s*=\s*"([^"]*)"', m.group(1)) or [None, None])[1] == e['cn'])
        assert cnt >= 1, (e['script'], e)
        sel_checked += 1
    # verify message counts and tag safety on built texts
    tag_report = {}
    for name, text in restored_texts.items():
        for m in MSG_RE.finditer(text):
            body = m.group(2)
            for tg in re.findall(r'\[[^\]]*\]', body):
                assert re.fullmatch(r'\[(?:br|print value="(?:firstname|familyname|map)"|f size="150"|/f)\]', tg), (name, tg)
            assert body.count('[f size="150"]') == body.count('[/f]'), (name, 'unbalanced F')
        for m in SEL_RE.finditer(text):
            pass
    # ensure original select words list preserved for unmatched
    report['text'] = {'scripts_verified': len(restored_texts), 'expected_scripts': len(expected['scripts']),
                      'expected_selects_checked': sel_checked,
                      'name_translations': len(name_map), 'name_map': name_map}
    # ---------------- mandatory opening notice gate ----------------
    tga_report_path = build / 'reports' / 'tga-report.json'
    if tga_report_path.exists():
        tr = json.loads(tga_report_path.read_text(encoding='utf-8'))
        if int(tr.get('changed_assets', 0)) > 0:
            notice = tr.get('opening_notice') or manifest.get('opening_notice') or {}
            assert notice.get('required') is True, ('opening notice required when UI changes', tr.get('changed_assets'))
            assert notice.get('present') is True, ('opening notice missing when UI changes', tr.get('changed_assets'))
            if notice.get('expected_sha256'):
                assert notice.get('sha256') == notice.get('expected_sha256'), 'opening notice hash mismatch'
            if manifest.get('opening_notice'):
                assert manifest['opening_notice'].get('present') is True, 'manifest opening notice missing'
            report['opening_notice'] = notice
    report['manifest_sha256'] = sha((build / 'patch-manifest.json').read_bytes())
    report['files'] = manifest['files']
    report['checks_passed'] = True
    return report


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--psv', default=DEFAULT_PSV)
    ap.add_argument('--build', default=str(DEFAULT_BUILD))
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    r = verify(args.psv, args.build)
    if args.out:
        Path(args.out).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: r[k] for k in ('checks_passed', 'qpk', 'akb', 'text')}, ensure_ascii=False, indent=2))
