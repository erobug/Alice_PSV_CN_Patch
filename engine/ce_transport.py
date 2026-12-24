# -*- coding: utf-8 -*-
"""Compute required characters and transport carrier map."""
import sys, json, hashlib
from pathlib import Path
WORK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORK / 'qoo_tool'))
sys.path.insert(0, str(WORK / 'ceproj'))
from ce_native import load_from_table
from ce_matching import NAME_MAP
from ce_gof import GOF

PSV = Path(r"%APPDATA%\Vita3K\Vita3K\ux0\app\PCSG00481\DATA")


def required_chars_from_mapping(mapping, name_map=NAME_MAP):
    required = set()
    for sc in mapping['scripts']:
        for m in sc['messages']:
            if not m['match']:
                continue
            for ch in m['match']['cn']:
                if ord(ch) >= 0x20 and not ch.isspace():
                    required.add(ch)
    for sc in mapping['selects']:
        for s in sc['selects']:
            if s['match']:
                for ch in s['match']['cn']:
                    if ord(ch) >= 0x20 and not ch.isspace():
                        required.add(ch)
    for v in name_map.values():
        for ch in v:
            if ch != '\u3000':
                required.add(ch)
    required.discard('\u3000')
    return required


def compute_transport(required, nc, psv_chars, gof_mapped=None):
    direct = set()
    need = set()
    for ch in required:
        if nc.encode_char(ch) is not None:
            direct.add(ch)
        else:
            need.add(ch)
    # Carriers are restricted to JIS X 0208 level-2 characters with safe CP932
    # leads (0xE0..0xE9).  This avoids colliding with system UI strings, which
    # use kana and level-1 kanji only, without bundling any game-derived list.
    cand = []
    for ch in nc.carrier_candidates():
        cp = ord(ch)
        if cp >= 0xFFFD:
            continue
        if ch in psv_chars or ch in required:
            continue
        cand.append(ch)
    if len(cand) < len(need):
        raise RuntimeError('not enough carrier characters: %d < %d' % (len(cand), len(need)))
    carrier_for = {}
    used = set()
    for ch in sorted(need):
        # deterministic: pick the lowest-codepoint unused level-2 candidate
        for c in cand:
            if c not in used:
                used.add(c)
                carrier_for[ch] = ord(c)
                break
    mapping = {ch: chr(cp) for ch, cp in carrier_for.items()}
    return {
        'required_count': len(required),
        'direct_count': len(direct),
        'carrier_count': len(need),
        'candidate_count': len(cand),
        'carriers': {ch: {'cp': cp, 'bytes': nc.encode2[cp].hex(), 'char': chr(cp)} for ch, cp in carrier_for.items()},
        'mapping': mapping,
        'carrier_for': carrier_for,
        'required_chars': ''.join(sorted(required)),
        'direct_chars': ''.join(sorted(direct)),
        'need_chars': ''.join(sorted(need)),
        'carrier_policy': 'JIS X 0208 level-2 (safe leads 0xE0..0xE9); lowest codepoint not used by PSV KS/CSV text or required translated text',
    }


def main():
    import json
    nc = load_from_table()
    mp = json.loads((WORK / 'analysis_text' / 'mapping.json').read_text(encoding='utf-8'))
    from qpk import QPK
    q = QPK(PSV / 'KS.QPI', PSV / 'KS.QPK')
    cq = QPK(PSV / 'CSV.QPI', PSV / 'CSV.QPK')
    psv_chars = set()
    for en in q.entries:
        d = q.extract(en)
        if d[:4] == b'AKB\0':
            continue
        psv_chars.update(d.decode('cp932'))
    for e in cq.entries:
        psv_chars.update(cq.extract(e).decode('cp932'))
    required = required_chars_from_mapping(mp)
    tr = compute_transport(required, nc, psv_chars)
    out = {k: v for k, v in tr.items() if k != 'carrier_for'}
    out['codec'] = 'standard CP932; safe leads 0x81-0x9F, 0xE0-0xEA; carriers from level-2 0xE0-0xE9'
    out['psv_chars_count'] = len(psv_chars)
    p = WORK / 'analysis_text' / 'transport-map.json'
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print('required', tr['required_count'], 'direct', tr['direct_count'], 'carriers', tr['carrier_count'],
          'candidates', tr['candidate_count'])
    print('saved', p)
    for ch, cp in tr['carrier_for'].items():
        c = chr(cp)
        b = c.encode('cp932')
        assert len(b) == 2 and b[0] in range(0xE0, 0xEA)
        assert c not in psv_chars and c not in required


if __name__ == '__main__':
    main()
