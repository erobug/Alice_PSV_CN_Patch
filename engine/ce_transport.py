# -*- coding: utf-8 -*-
"""Compute required characters and transport carrier map."""
import sys, json, hashlib
from pathlib import Path
WORK = Path(__file__).resolve().parent.parent
from ce_native import load_from_table
from ce_gof import GOF



def required_chars_from_mapping(mapping, name_map=None):
    required = set()
    name_map = name_map or {}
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


