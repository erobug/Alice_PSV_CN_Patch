# -*- coding: utf-8 -*-
"""Build Chinese PSV resource patch for Alice (PCSG00614)."""
import sys, re, json, struct, hashlib, shutil, time, argparse, collections
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent

from ce_native import StandardCp932
from ce_matching import count_final, MSG_RE, SEL_RE, WORD_RE
from ce_transport import required_chars_from_mapping, compute_transport
from ce_layout import Metrics, layout_body, convert_select_word
from ce_gof import GOF, build_font, verify_original_roundtrip, GOF_NAMES, GOF_SIZES
from ce_akb import read_akb, rebuild as rebuild_akb, stats as akb_stats
from ce_pretrans import build_mapping as build_pretrans_mapping, DEFAULT_PRETRANS
from hkt_names import resolve_psv_dirs
from tga_extra import CSV_TRANS


def _require(cond, msg):
    if not cond:
        raise RuntimeError(str(msg))


def _is_commented_line(text, pos):
    ls = text.rfind('\n', 0, pos) + 1
    return ';' in text[ls:pos]


def _sanitize_nameplate(cn):
    w = cn.replace('\r', '').replace('\n', '')
    if '"' in w:
        w = re.sub(r'"([^"]*)"', '\u201c\\1\u201d', w).replace('"', '\u201d')
    if '[' in w or ']' in w:
        raise ValueError('unsafe bracket character in nameplate translation: %r' % (cn,))
    return w

GAME_TITLE = '新装版ハートの国のアリス ～Wonderful Wonder World～'
GAME_TITLE_ID = 'PCSG00614'
PRETRANS_PLAYER = 'アリス'
PRETRANS_FAMILY = 'リデル'
PRETRANS_PLAYER_CN = '爱丽丝'
PRETRANS_FAMILY_CN = '利德尔'
PRETRANS_PREFIX_MODE = 'none'
PRETRANS_NAME_MAP_FILE = WORK / 'nameplates.csv'
PRETRANS_NORMALIZE_PUNCT = False
PRETRANS_NAMEPLATE_MODE = 'off'
PRETRANS_NAMEPLATE_GLOSSARY = {}
FONT_UNIFY = True
FONT_OVERRIDES = {}
ALLOW_PATCHED_SOURCE = False
import qpk_codec

DEFAULT_PSV = r'%APPDATA%\Vita3K\Vita3K\ux0\app\PCSG00614'
DEFAULT_PRETRANS = r'<Alice-input>\新装版ハートの国のアリス ～Wonderful Wonder World～.sqlite'
DEFAULT_OUT = WORK / 'build' / 'release'


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def prefix_from_live(entries):
    """Return (akb_entry, script_entries, gof_entries) from parsed raw live entries."""
    live = [e for e in entries if e['live']]
    return live


class Encoder:
    def __init__(self, nc, carrier_for):
        self.nc = nc
        self.carrier_for = carrier_for
        self.carrier_bytes = {ch: nc.encode2[cp] for ch, cp in carrier_for.items()}
        self.reverse = {chr(cp): ch for ch, cp in carrier_for.items()}

    def encode(self, text):
        out = bytearray()
        for ch in text:
            b = self.carrier_bytes.get(ch)
            if b is None:
                b = self.nc.encode_char(ch)
            if b is None:
                raise ValueError('cannot encode character U+%04X %r' % (ord(ch), ch))
            out.extend(b)
        return bytes(out)

    def decode_restore(self, data):
        t = self.nc.decode(data)
        return ''.join(self.reverse.get(ch, ch) for ch in t)


def apply_spans_text(text, spans):
    """Return new_text given spans (start,end,old,new)."""
    spans = sorted(spans, key=lambda x: x[0])
    cur = 0
    out = []
    for start, end, old, new in spans:
        _require(cur <= start <= end <= len(text), ('overlap', start, end, cur))
        _require(text[start:end] == old, ('source mismatch', repr(text[start:end])[:80], repr(old)[:80]))
        out.append(text[cur:start])
        out.append(new)
        cur = end
    out.append(text[cur:])
    return ''.join(out)


def build(psv=DEFAULT_PSV, out=DEFAULT_OUT, table=None, fuzzy=True, progress=print, pretrans=None):
    t0 = time.time()
    out = Path(out)
    (out / 'DATA').mkdir(parents=True, exist_ok=True)
    (out / 'reports').mkdir(parents=True, exist_ok=True)
    _, data_dir, _ = resolve_psv_dirs(psv)
    nc = StandardCp932()
    if not pretrans:
        raise RuntimeError('pretranslation sqlite is required')
    progress('[1/8] loading pretranslation database ...')
    progress('      sqlite=%s' % pretrans)

    progress('[2/8] loading PSV scripts ...')
    ks_idx = (data_dir / 'KS.QPI').read_bytes()
    ks_qpk = (data_dir / 'KS.QPK').read_bytes()
    ks_entries = qpk_codec.parse(ks_idx, ks_qpk)
    ks_live = [e for e in ks_entries if e['live']]
    akb_entry = ks_live[0]
    akb_info = read_akb(akb_entry['raw'])
    akb_files = akb_info['files']
    script_entries = ks_live[1:]
    _require(len(script_entries) == len(akb_files),
             'KS script count %d != AKB file count %d' % (len(script_entries), len(akb_files)))
    psv_scripts = []
    for i, e in enumerate(script_entries):
        raw = e['raw']
        text = nc.decode(raw)
        name = akb_files[i]['name'] + '.ks'
        psv_scripts.append({'name': name, 'text': text, 'raw': raw, 'index': e['index']})

    if not ALLOW_PATCHED_SOURCE:
        hira = cjk = 0
        for sc in psv_scripts:
            for m in MSG_RE.finditer(sc['text']):
                for ch in m.group(2):
                    o = ord(ch)
                    if 0x3040 <= o <= 0x309F:
                        hira += 1
                    elif 0x4E00 <= o <= 0x9FFF:
                        cjk += 1
        hira_ratio = hira / max(1, hira + cjk)
        if cjk >= 10000 and hira_ratio < 0.15:
            raise RuntimeError(
                'source PSV DATA appears to be an already-patched Chinese build '
                '(message hiragana ratio=%.2f%%, hiragana=%d, CJK/carrier=%d); use the original Japanese PSV '
                'directory (or restore the original backup) and run again. '
                'If this is intentional, pass --allow-patched-source.' % (hira_ratio * 100.0, hira, cjk))

    if pretrans:
        progress('[3/8] matching pretranslation database <-> PSV ...')
        if PRETRANS_NAME_MAP_FILE.exists():
            if Path(PRETRANS_NAME_MAP_FILE).suffix.lower() == '.csv':
                from nameplate_csv import load_name_map_csv
                nm_override = load_name_map_csv(PRETRANS_NAME_MAP_FILE)
            else:
                nm_override = json.loads(PRETRANS_NAME_MAP_FILE.read_text(encoding='utf-8'))
        else:
            nm_override = None
        mapping, pretrans_report = build_pretrans_mapping(psv_scripts, pretrans, player_src=PRETRANS_PLAYER, family_src=PRETRANS_FAMILY, player_cn=PRETRANS_PLAYER_CN, family_cn=PRETRANS_FAMILY_CN, prefix_mode=PRETRANS_PREFIX_MODE, name_map_override=nm_override, normalize_punct=PRETRANS_NORMALIZE_PUNCT, nameplate_mode=PRETRANS_NAMEPLATE_MODE, nameplate_glossary=PRETRANS_NAMEPLATE_GLOSSARY)
        name_map = {k: _sanitize_nameplate(v) for k, v in mapping['name_map'].items()}
        mapping['name_map'] = name_map
        (out / 'reports' / 'pretrans-report.json').write_text(json.dumps(pretrans_report, ensure_ascii=False, indent=2), encoding='utf-8')
        progress('      DB rows=%d used=%d unused=%d; messages=%d matched=%d; selects=%d matched=%d; names=%d' % (
            pretrans_report['rows_total'], pretrans_report['rows_used'], pretrans_report['rows_unused'],
            pretrans_report['messages_total'], pretrans_report['messages_matched'],
            pretrans_report['selects_total'], pretrans_report['selects_matched'], len(name_map)))
        _nm = pretrans_report.get('name_mining') or {}
        if _nm.get('mode') and _nm.get('mode') != 'off':
            progress('      nameplates mode=%s counts=%s applied_low=%s' % (_nm.get('mode'), _nm.get('counts'), _nm.get('applied_low_confidence')))

    tot, matched, kinds, st, sm, sk = count_final(mapping)
    progress('      PSV messages=%d matched=%d %s' % (tot, matched, dict(kinds)))
    progress('      PSV selects total=%d matched=%d %s' % (st, sm, dict(sk)))
    mapping_compact = {
        'scripts': [{k: v for k, v in s.items() if k != 'text'} for s in mapping['scripts']],
        'selects': mapping['selects'],
        'name_map': mapping['name_map'],
        'pretrans_report': mapping.get('pretrans_report'),
    }
    (out / 'reports' / 'mapping.json').write_text(json.dumps(mapping_compact, ensure_ascii=False), encoding='utf-8')
    del mapping_compact

    progress('[4/8] computing transport map ...')
    q = qpk_codec.parse((data_dir / 'GOF.QPI').read_bytes(), (data_dir / 'GOF.QPK').read_bytes())
    gof_live = [e for e in q if e['live']]
    _require(len(gof_live) == len(GOF_NAMES), 'unexpected GOF count %d' % len(gof_live))
    gof_blobs = [e['raw'] for e in gof_live]
    verify_original_roundtrip(gof_blobs)
    gof_tables = {}
    for i, b in enumerate(gof_blobs):
        f = GOF(b)
        gof_tables[i] = (f.lookup, f.records)
    psv_chars = set()
    for sc in psv_scripts:
        psv_chars.update(sc['text'])
    if (data_dir / 'CSV.QPI').exists() and (data_dir / 'CSV.QPK').exists():
        cq = qpk_codec.parse((data_dir / 'CSV.QPI').read_bytes(), (data_dir / 'CSV.QPK').read_bytes())
        for e in cq:
            if e['live']:
                psv_chars.update(e['raw'].decode('cp932'))
    required = required_chars_from_mapping(mapping, name_map=name_map)
    # Include system-menu CSV UI descriptions so carriers and GOF glyphs are guaranteed
    # even when the scenario pretranslation DB is edited or partial.
    for _csv_cn in CSV_TRANS.values():
        for _ch in _csv_cn:
            if ord(_ch) >= 0x20 and not _ch.isspace():
                required.add(_ch)
    if pretrans and pretrans_report:
        # [print firstname/familyname] expands at runtime; make sure the default
        # Chinese player/family names also get Chinese glyphs in the unified font.
        for _nm in (pretrans_report.get('player_name_cn'), pretrans_report.get('family_name_cn')):
            if _nm:
                for _ch in _nm:
                    if ord(_ch) >= 0x20 and not _ch.isspace():
                        required.add(_ch)
    tr = compute_transport(required, nc, psv_chars)
    transport = {k: v for k, v in tr.items() if k != 'carrier_for'}
    transport['codec'] = 'standard CP932; safe leads 0x81-0x9F, 0xE0-0xEA; carriers from level-2 0xE0-0xE9'
    (out / 'reports' / 'transport-map.json').write_text(json.dumps(transport, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      required=%d direct=%d carriers=%d candidates=%d' % (tr['required_count'], tr['direct_count'], tr['carrier_count'], tr['candidate_count']))
    enc = Encoder(nc, tr['carrier_for'])
    metrics = Metrics(gof_tables)
    protected_names = None
    if pretrans:
        protected_names = sorted(set(name_map.values()) | {pretrans_report['player_name_cn'], pretrans_report['family_name_cn'], '女仆长', '副女仆长'})

    progress('[5/8] rewriting scripts and accumulating GOF requirements ...')
    new_scripts = {}
    script_reports = []
    layout_failures = []
    layout_stats = collections.Counter()
    name_used = collections.Counter()
    sel_stats = collections.Counter()
    expected_translations = {'scripts': [], 'names': dict(name_map), 'selects': []}
    for si, (sc, ment) in enumerate(zip(psv_scripts, mapping['scripts'])):
        text = sc['text']
        msgs = list(MSG_RE.finditer(text))
        _require(len(msgs) == len(ment['messages']), (sc['name'], 'message count mismatch'))
        sels = list(SEL_RE.finditer(text))
        sels_map = mapping['selects'][si]
        _require(len(sels) == len(sels_map['selects']), (sc['name'], 'select count mismatch'))
        spans = []
        exp_entries = []
        for mi, (m, mr) in enumerate(zip(msgs, ment['messages'])):
            _require(m.group(2) == mr['psv_body'], (sc['name'], mi, 'body drift'))
            if _is_commented_line(text, m.start()):
                continue
            attrs_start, attrs_end = m.start(1), m.end(1)
            # speaker name translation (all messages)
            nm = re.search(r'(?i)\bname\s*=\s*"([^"]*)"', m.group(1))
            if nm:
                src = nm.group(1)
                if src in name_map and name_map[src] != src:
                    a = attrs_start + nm.start(1)
                    b = attrs_start + nm.end(1)
                    spans.append((a, b, src, name_map[src]))
                    name_used[src] += 1
            if not mr['match']:
                continue
            cn_raw = mr['match']['cn']
            f_expected = bool(re.search(r'\[f\b', m.group(2), re.I))
            res = layout_body(cn_raw, f_expected, metrics, semantic=bool(pretrans), protected_names=protected_names)
            layout_stats['ok'] += 1
            if not res['ok']:
                layout_stats['fail_' + res['reason']] += 1
                layout_failures.append({'script': sc['name'], 'ordinal': mr['ordinal'],
                                        'kind': mr['match']['kind'], 'reason': res['reason']})
                layout_stats['ok'] -= 1
                continue
            layout_stats['f_true' if res['use_f'] else 'f_false'] += 1
            if res['use_f']:
                layout_stats['f_rows_%d' % res['lines']] += 1
            if res['merged']:
                layout_stats['merged_hardlines'] += 1
            layout_stats['rows_%d' % res['lines']] += 1
            if res.get('semantic'):
                for t in res.get('boundary_tiers', []):
                    layout_stats['break_tier_%d' % t] += 1
                layout_stats['short_lines'] += res.get('short_lines', 0)
            spans.append((m.start(2), m.end(2), m.group(2), res['body']))
            exp_entries.append({'ordinal': mr['ordinal'], 'old': m.group(2), 'new': res['body'],
                                'kind': mr['match']['kind'], 'layout': {'lines': res['lines'], 'use_f': res['use_f'], 'merged': res['merged'], 'widths': res['widths'],
                                                                        'boundary_tiers': res.get('boundary_tiers', []), 'short_lines': res.get('short_lines', 0), 'semantic': res.get('semantic', False)}})
        # selects
        for si2, (smat, sr) in enumerate(zip(sels, sels_map['selects'])):
            _require(sr['word'] is None or smat.group(1) == sr['attrs'], (sc['name'], 'select drift'))
            if _is_commented_line(text, smat.start()):
                continue
            if sr['word'] is None or not sr['match']:
                continue
            new_word = convert_select_word(sr['match']['cn'])
            if new_word is None:
                sel_stats['unsafe_cn_select'] += 1
                continue
            wm = WORD_RE.search(smat.group(1))
            _require(wm and wm.group(1) == sr['word'], (sc['name'], 'select word mismatch'))
            a = smat.start(1) + wm.start(1)
            b = smat.start(1) + wm.end(1)
            spans.append((a, b, wm.group(1), new_word))
            sel_stats[sr['match']['kind']] += 1
            expected_translations['selects'].append({'script': sc['name'], 'qpi_index': sc['index'], 'psv_word': sr['word'], 'cn': new_word, 'kind': sr['match']['kind']})
        if not spans:
            continue
        # validate no overlap
        spans.sort(key=lambda x: x[0])
        for x, y in zip(spans, spans[1:]):
            _require(x[1] <= y[0], (sc['name'], 'overlapping spans', x, y))
        expected_text = apply_spans_text(text, spans)
        # encode each replacement and splice bytes
        offsets = [0]
        for ch in text:
            b = nc.encode_char(ch)
            _require(b is not None, ('original char not encodable', ch))
            offsets.append(offsets[-1] + len(b))
        _require(offsets[-1] == len(sc['raw']), (sc['name'], 'byte offset length mismatch'))
        new_blob = bytearray()
        cur = 0
        for start, end, old, new in spans:
            new_blob.extend(sc['raw'][cur:offsets[start]])
            new_blob.extend(enc.encode(new))
            cur = offsets[end]
        new_blob.extend(sc['raw'][cur:])
        new_bytes = bytes(new_blob)
        restored = enc.decode_restore(new_bytes)
        _require(restored == expected_text, (sc['name'], 'roundtrip mismatch'))
        new_scripts[sc['index']] = new_bytes
        expected_translations['scripts'].append({'name': sc['name'], 'qpi_index': sc['index'], 'text': expected_text})
        script_reports.append({'name': sc['name'], 'qpi_index': sc['index'], 'spans': len(spans),
                               'old_sha256': sha256(sc['raw']), 'new_sha256': sha256(new_bytes),
                               'old_size': len(sc['raw']), 'new_size': len(new_bytes)})
    progress('      changed scripts=%d layout=%s selects=%s' % (len(new_scripts), dict(layout_stats), dict(sel_stats)))
    if layout_failures:
        progress('      WARNING layout failures=%d (messages left Japanese)' % len(layout_failures))
    (out / 'reports' / 'layout-report.json').write_text(json.dumps({'engine': 'semantic' if pretrans else 'greedy', 'game': GAME_TITLE, 'title_id': GAME_TITLE_ID, 'stats': dict(layout_stats), 'failures': layout_failures, 'nameplate_counts': dict(name_used), 'select_stats': dict(sel_stats),}, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'reports' / 'expected-translations.json').write_text(json.dumps(expected_translations, ensure_ascii=False), encoding='utf-8')
    # Release large text/mapping structures before font rendering and QPK packing
    del mapping, expected_translations, psv_scripts, gof_tables, metrics, script_reports

    progress('[6/8] rebuilding AKB ...')
    orig_akb = akb_entry['raw']
    orig_scripts = [e['raw'] for e in script_entries]
    akb_ordinals = {}
    for i, e in enumerate(script_entries):
        akb_ordinals[i] = e['index']
    # ce_akb.rebuild expects new_scripts keyed by AKB ordinal (0-based)
    new_by_ordinal = {}
    for i in range(len(script_entries)):
        idx = script_entries[i]['index']
        if idx in new_scripts:
            new_by_ordinal[i] = new_scripts[idx]
    new_akb, akb_report = rebuild_akb(orig_akb, new_by_ordinal, orig_scripts, list(range(len(script_entries))), nc=nc)
    akb_report['akb_qpi_index'] = akb_entry['index']
    (out / 'reports' / 'akb-report.json').write_text(json.dumps(akb_report, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('      AKB changed scripts=%d' % len(akb_report['changed_scripts']))

    progress('[7/8] rebuilding GOF fonts ...')
    # required glyph characters = all characters in final text (visible); use transport required set
    glyph_required = set(tr['required_chars'])
    carriers = tr['carrier_for']
    new_gof = {}
    font_reports = []
    from ce_gof import GlyphRenderer
    renderer = GlyphRenderer(font_overrides=FONT_OVERRIDES)
    for gi, blob in enumerate(gof_blobs):
        new_blob, rep = build_font(blob, gi, glyph_required, carriers, renderer, unify=FONT_UNIFY)
        new_gof[gof_live[gi]['index']] = new_blob
        font_reports.append(rep)
        progress('      %-12s +%d glyphs (%d unified existing; %d -> %d), %d -> %d bytes' % (GOF_NAMES[gi], rep['new_glyphs'], rep.get('unified_existing', 0), rep['old_count'], rep['new_count'], rep['old_size'], rep['new_size']))
    (out / 'reports' / 'font-build-report.json').write_text(json.dumps({'fonts': font_reports}, ensure_ascii=False, indent=2), encoding='utf-8')
    del renderer, gof_blobs, q, gof_live

    progress('[8/8] rebuilding QPK/QPI archives ...')
    changed_scripts_count = len(new_scripts)
    ks_repl = {akb_entry['index']: new_akb}
    ks_repl.update(new_scripts)
    new_ks_idx, new_ks_qpk, ks_rep = qpk_codec.build(ks_idx, ks_qpk, ks_repl)
    del ks_repl, new_scripts, orig_scripts, script_entries, ks_entries, ks_live
    gof_idx = (data_dir / 'GOF.QPI').read_bytes()
    gof_qpk = (data_dir / 'GOF.QPK').read_bytes()
    new_gof_idx, new_gof_qpk, gof_rep = qpk_codec.build(gof_idx, gof_qpk, new_gof)
    del new_gof, gof_idx, gof_qpk
    (out / 'DATA' / 'KS.QPI').write_bytes(new_ks_idx)
    (out / 'DATA' / 'KS.QPK').write_bytes(new_ks_qpk)
    (out / 'DATA' / 'GOF.QPI').write_bytes(new_gof_idx)
    (out / 'DATA' / 'GOF.QPK').write_bytes(new_gof_qpk)
    del new_ks_idx, new_ks_qpk, new_gof_idx, new_gof_qpk
    # manifest/report
    meta = {
        'title': GAME_TITLE + ' PSV full pretranslation migration',
        'title_id': GAME_TITLE_ID,
        'mode': 'pretranslation',
        'source': {'pretrans': str(pretrans), 'psv': str(psv)},
        'output': str(out),
        'mapping': {'psv_messages': tot, 'matched': matched, 'kinds': dict(kinds),
                    'psv_selects_total': st, 'selects_matched': sm, 'select_kinds': dict(sk)},
        'transport': {'required': tr['required_count'], 'direct': tr['direct_count'], 'carriers': tr['carrier_count']},
        'layout': dict(layout_stats), 'layout_engine': 'semantic' if pretrans else 'greedy', 'layout_failures': len(layout_failures),
        'changed_scripts': changed_scripts_count, 'font_reports': font_reports,
        'akb': {k: akb_report[k] for k in ('source_akb_sha256', 'patched_akb_sha256', 'changed_byte_count', 'header_before', 'header_after')},
        'ks_report': ks_rep,
        'gof_report': gof_rep,
        'files': {n: {'sha256': sha256((out / 'DATA' / n).read_bytes()), 'size': (out / 'DATA' / n).stat().st_size} for n in ('KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK')},
        'source_files': {n: {'sha256': sha256((data_dir / n).read_bytes()), 'size': (data_dir / n).stat().st_size} for n in ('KS.QPI', 'KS.QPK', 'GOF.QPI', 'GOF.QPK')},
        'pretrans': ({k: pretrans_report[k] for k in ('rows_total', 'rows_used', 'rows_unused', 'messages_matched', 'messages_unmatched', 'selects_matched', 'selects_unmatched', 'player_name_cn', 'family_name_cn', 'name_map', 'name_mining')} if pretrans_report else None),
        'runtime_tested': False,
        'elapsed_seconds': round(time.time() - t0, 1),
    }
    (out / 'patch-manifest.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    progress('DONE in %.1fs -> %s' % (time.time() - t0, out))
    return meta


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--psv', default=DEFAULT_PSV)
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--no-fuzzy', action='store_true')
    ap.add_argument('--pretrans', default=None, help='pretranslation sqlite database (full pretranslation mode)')
    args = ap.parse_args()
    meta = build(args.psv, args.out, fuzzy=not args.no_fuzzy, pretrans=args.pretrans)
    print(json.dumps({k: meta[k] for k in ('mapping', 'layout', 'changed_scripts', 'files')}, ensure_ascii=False, indent=2))
