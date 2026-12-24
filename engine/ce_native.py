# -*- coding: utf-8 -*-
"""Standard CP932 codec with safe-lead enforcement for Alice PSV.

The PSV game's native CP932 table agrees with Microsoft CP932 on all
Python-encodable pairs whose lead byte is in 0x81..0x9F or 0xE0..0xEA.
Only those pairs are emitted.  Characters that CP932 cannot encode safely
(including characters whose Microsoft CP932 encoding uses the extension
leads 0xED/0xEE/0xF0..0xFC) are transported through carrier characters
chosen from JIS X 0208 level-2 (safe leads 0xE0..0xE9).

No game-binary table is bundled: this module uses Python's standard cp932
codec only.  The carrier-selection policy constants are code, not game data.
"""
import struct

SAFE_LEADS = tuple(range(0x81, 0xA0)) + tuple(range(0xE0, 0xEB))
CARRIER_LEADS = tuple(range(0xE0, 0xEA))  # JIS X 0208 level-2 rows, safe
UNSAFE_LEADS = frozenset((0xED, 0xEE)) | frozenset(range(0xF0, 0xFD))
TABLE_ROWS = 60
TABLE_COLS = 188


class StandardCp932:
    def __init__(self):
        self.decode2 = {}
        self.encode2 = {}
        for lead in SAFE_LEADS:
            for trail in list(range(0x40, 0x7F)) + list(range(0x80, 0xFD)):
                try:
                    s = bytes((lead, trail)).decode('cp932')
                except Exception:
                    continue
                if len(s) != 1:
                    continue
                cp = ord(s)
                self.decode2[(lead, trail)] = cp
                self.encode2.setdefault(cp, bytes((lead, trail)))

    def decode(self, data: bytes) -> str:
        return data.decode('cp932')

    def encode_char(self, ch):
        o = ord(ch)
        if o < 0x80:
            return bytes((o,))
        if 0xFF61 <= o <= 0xFF9F:
            return bytes((0xA1 + o - 0xFF61,))
        try:
            b = ch.encode('cp932')
        except Exception:
            return None
        if len(b) == 1:
            return b
        if len(b) == 2 and b[0] not in UNSAFE_LEADS and (0x81 <= b[0] <= 0x9F or 0xE0 <= b[0] <= 0xEA):
            return b
        return None

    def safe(self, ch):
        return self.encode_char(ch) is not None

    def carrier_candidates(self):
        """JIS level-2 characters encodable by safe CP932 pairs."""
        out = []
        for (lead, trail), cp in self.decode2.items():
            if lead in CARRIER_LEADS:
                out.append(chr(cp))
        return sorted(set(out))


def load_from_table(path=None):
    """Backward-compatible factory: no external table is required."""
    return StandardCp932()


if __name__ == '__main__':
    nc = StandardCp932()
    print('safe pairs', len(nc.decode2), 'safe chars', len(nc.encode2),
          'level2 carrier chars', len(nc.carrier_candidates()))
