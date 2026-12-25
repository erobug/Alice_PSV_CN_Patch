# -*- coding: utf-8 -*-
"""GOF bitmap font parse/rebuild for Alice PSV (PCSG00614)."""
import os, struct, hashlib, json, statistics
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

GOF_NAMES = [
    'font_a_14', 'font_a_28', 'font_a_42', 'font_a_56',
    'font_b_14', 'font_b_28', 'font_b_42', 'font_b_56',
    'font_c_14', 'font_c_28', 'font_c_42', 'font_c_56',
    'font_dbg_22',
    'font_d_14', 'font_d_28', 'font_d_42', 'font_d_56',
    'font_sys_24',
]
GOF_SIZES = [14, 28, 42, 56, 14, 28, 42, 56, 14, 28, 42, 56, 22, 14, 28, 42, 56, 24]

FONT_DIR = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
FONT_CHOICES = {
    'a': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'b': ('SourceHanSerifSC-SemiBold.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'c': ('SourceHanSerifSC-Regular.otf', 'SourceHanSerifSC-Medium.otf', 'simsun.ttc', 'msyh.ttc'),
    'd': ('SourceHanSerifSC-Medium.otf', 'SourceHanSerifSC-Regular.otf', 'simsun.ttc', 'msyh.ttc'),
    'dbg': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
    'sys': ('SourceHanSansSC-Bold.otf', 'msyh.ttc', 'simhei.ttf'),
}


def family_for_index(idx):
    if idx in (0, 1, 2, 3):
        return 'a'
    if idx in (4, 5, 6, 7):
        return 'b'
    if idx in (8, 9, 10, 11):
        return 'c'
    if idx == 12:
        return 'dbg'
    if idx in (13, 14, 15, 16):
        return 'd'
    if idx == 17:
        return 'sys'
    raise ValueError(idx)


def _require(cond, msg):
    if not cond:
        raise ValueError(str(msg))


class GOF:
    def __init__(self, blob, idx=None):
        self.blob = bytes(blob)
        self.idx = idx
        _require(blob[:4] == b'GOF\0', 'bad GOF magic')
        h = struct.unpack_from('<16I', blob, 0)
        self.header = list(h)
        self.rec_start = h[7]
        self.count = h[8]
        self.aux = h[10]
        self.limit = h[11]
        self.lookup_off = h[12]
        self.palette_off = h[13]
        self.pixels_off = h[14]
        _require(self.rec_start == 64, f'unexpected GOF rec_start {self.rec_start}')
        _require(self.lookup_off - self.aux >= 0, 'invalid GOF lookup offset')
        self.records = [struct.unpack_from('<HHBBbbIIiI', blob, self.rec_start + i * 24)
                        for i in range(self.count)]
        self.lookup = list(struct.unpack_from('<%dI' % self.limit, blob, self.lookup_off))
        self.aux_bytes = blob[self.aux:self.lookup_off]
        self.palette = blob[self.palette_off:self.pixels_off]
        self.pixels = blob[self.pixels_off:]

    def record_bytes(self, i):
        return self.blob[self.rec_start + i * 24:self.rec_start + i * 24 + 24]

    def bitmap(self, i):
        r = self.records[i]
        return self.pixels[r[7]:r[7] + r[1]]


class GlyphRenderer:
    def __init__(self, font_overrides=None):
        self._font_cache = {}
        self._glyph_cache = {}
        self._ref_bottom_cache = {}
        self.font_overrides = {}
        for fam, val in (font_overrides or {}).items():
            if not val:
                continue
            vals = val if isinstance(val, (list, tuple)) else [val]
            self.font_overrides[fam] = [Path(v) for v in vals if v]

    def _choices(self, family):
        out = []
        for p in self.font_overrides.get(family, []):
            if p.exists():
                out.append(p)
        for fp in FONT_CHOICES[family]:
            q = Path(fp)
            out.append(q if q.is_absolute() else FONT_DIR / q)
        return out

    def _font(self, path, px):
        key = (str(path), px)
        if key not in self._font_cache:
            self._font_cache[key] = ImageFont.truetype(str(path), px)
        return self._font_cache[key]

    def _ref_bottom(self, path, px):
        """Bottom offset (relative to baseline) of a full-height CJK glyph.

        The GOF y coordinate is the bitmap top inside the em box, not
        'bottom aligned to the line'.  Using a fixed baseline derived from a
        full-height reference glyph keeps low glyphs such as '一' at their
        natural mid-height instead of putting them at the cell bottom.
        """
        key = (str(path), px)
        if key in self._ref_bottom_cache:
            return self._ref_bottom_cache[key]
        font = self._font(path, px)
        size = max(px * 3, 48)
        penx = px + 2
        base = px * 2
        ref = 0
        for ch in ('中', '国', 'M'):
            try:
                img = Image.new('L', (size, size), 0)
                ImageDraw.Draw(img).text((penx, base), ch, fill=255, font=font, anchor='ls')
                bbox = img.getbbox()
                if bbox:
                    ref = (bbox[3] - 1) - base
                    break
            except Exception:
                continue
        self._ref_bottom_cache[key] = ref
        return ref

    def render(self, ch, family, px, target_adv, target_bottom):
        key = (family, px, target_adv, target_bottom, ch)
        if key in self._glyph_cache:
            return self._glyph_cache[key]
        last_err = None
        for path in self._choices(family):
            if not path.exists():
                continue
            try:
                # Fit wide glyphs (e.g. Latin at CJK px, or MSYH CJK width 27
                # for an original advance 26) inside the original advance.
                # Negative x records render as blanks on PSV, so keep x >= 0
                # while preserving the layout advance.
                cur_px = px
                font = None
                bbox = None
                for _try in range(4):
                    font = self._font(path, cur_px)
                    size = max(cur_px * 3, 48)
                    img = Image.new('L', (size, size), 0)
                    d = ImageDraw.Draw(img)
                    penx = cur_px + 2
                    base = cur_px * 2
                    d.text((penx, base), ch, fill=255, font=font, anchor='ls')
                    bbox = img.getbbox()
                    if not bbox:
                        break
                    x0, y0, x1, y1 = bbox
                    w = (x1 - 1 - penx) - (x0 - penx) + 1
                    if target_adv <= 0 or w <= target_adv:
                        break
                    # Only reduce the font size for truly wide glyphs (e.g.
                    # Latin at CJK size, overflow > 3px).  CJK glyphs that are
                    # 1-2px wider keep their full height/size and are just
                    # condensed horizontally by 1-2px below, so they do not
                    # look visibly smaller than neighboring characters.
                    if w - target_adv <= 3:
                        break
                    nxt = max(6, int(cur_px * target_adv / w) - 1)
                    if nxt >= cur_px:
                        break
                    cur_px = nxt
                if not bbox:
                    last_err = 'empty glyph'
                    continue
                x0, y0, x1, y1 = bbox
                L = x0 - penx
                T = y0 - base
                R = x1 - 1 - penx
                B = y1 - 1 - base
                w = R - L + 1
                h = B - T + 1
                if w <= 0 or h <= 0 or w > 255 or h > 255:
                    last_err = 'bad bbox %s' % ((w, h),)
                    continue
                x = target_adv - w
                squeeze = False
                if target_adv > 0 and w > target_adv:
                    squeeze = True
                    w = target_adv
                    x = 0
                elif x < 0:
                    x = 0
                y = target_bottom - self._ref_bottom(path, cur_px) + T
                if y < -40 or y > 80:
                    y = max(-40, min(80, y))
                # crop glyph area (horizontally condense only if it still
                # exceeds the original advance by 1-3px)
                crop = img.crop((x0, y0, x1, y1))
                if squeeze:
                    crop = crop.resize((w, h), Image.LANCZOS)
                px_data = crop.load()
                stride = (w + 1) // 2
                data = bytearray(stride * h)
                for yy in range(h):
                    for xx in range(w):
                        a = px_data[xx, yy]
                        v = 0 if a == 0 else max(1, min(15, (a + 8) // 16))
                        if xx % 2 == 0:
                            data[yy * stride + xx // 2] |= (v << 4)
                        else:
                            data[yy * stride + xx // 2] |= v
                result = (w, h, x, y, bytes(data), str(path))
                self._glyph_cache[key] = result
                return result
            except Exception as e:
                last_err = repr(e)
                continue
        raise RuntimeError('cannot render glyph %r U+%04X family %s px %d: %s' % (ch, ord(ch), family, px, last_err))

    def render_bytes_for_gof(self, ch, family, px, target_adv, target_bottom):
        w, h, x, y, data, path = self.render(ch, family, px, target_adv, target_bottom)
        length = len(data)
        rec = struct.pack('<HHBBbbIIiI', ord(ch), length, w, h, x, y, 0, 0, -1, 0)
        return rec, data, (w, h, x, y, path)


def font_metrics(font):
    """Median advance and bottom of CJK glyphs in an original GOF."""
    adv, bottom, heights = [], [], []
    for cp in range(0x4E00, 0xA000):
        gi = font.lookup[cp] if cp < font.limit else 0
        if not gi or gi >= font.count:
            continue
        r = font.records[gi]
        w, h, x, y = r[2], r[3], r[4], r[5]
        if w == 0 or h == 0:
            continue
        adv.append(x + w)
        bottom.append(y + h)
        heights.append(h)
    if not adv:
        return font.header[1] >> 24, font.header[4] - 1
    return int(round(statistics.median(adv))), int(round(statistics.median(bottom)))


def build_font(original_blob, idx, required_chars, carriers, renderer, report_extra=None, unify=True):
    """Add glyphs for required chars (and carrier aliases). Returns (new_blob, report).

    When unify=True, every required character is re-rendered with the Chinese
    font family and redirected to the new glyph (existing original glyphs stay
    in the archive, untouched, for verification/backward compatibility). This
    makes all translated text use one font instead of mixing original Japanese
    glyphs with newly added Chinese-only glyphs.
    """
    gof = GOF(original_blob, idx)
    size = gof.header[1] >> 24
    family = family_for_index(idx)
    target_adv, target_bottom = font_metrics(gof)
    px = max(8, int(round(size * 0.95)))
    name = GOF_NAMES[idx]
    lookup = list(gof.lookup)
    records = list(gof.records)
    new_records_bytes = []
    pixels = bytearray(gof.pixels)
    new_glyphs = []
    added = {}
    unified_existing = 0
    missing_lookup = []
    for ch in sorted(required_chars):
        cp = ord(ch)
        if cp >= 65535:
            raise ValueError('codepoint out of lookup range: U+%04X' % cp)
        gi = lookup[cp]
        if gi != 0 and unify:
            # Re-render existing glyphs too, preserving the glyph's original
            # advance width so the semantic layout computed from the original
            # font metrics remains valid (no new overflow).
            orig = gof.records[gi] if gi < gof.count else None
            adv = (orig[4] + orig[2]) if orig else target_adv
            rec, data, meta = renderer.render_bytes_for_gof(ch, family, px, adv, target_bottom)
            new_gi = len(records)
            if new_gi >= 65535:
                raise ValueError('glyph count exceeded')
            offset = len(pixels)
            w, h, x, y, path = meta
            rec = struct.pack('<HHBBbbIIiI', cp, len(data), w, h, x, y, 0, offset, -1, 0)
            records.append(struct.unpack('<HHBBbbIIiI', rec))
            new_records_bytes.append(rec)
            pixels.extend(data)
            lookup[cp] = new_gi
            added[cp] = (w, h, x, y, offset, path)
            unified_existing += 1
            gi = new_gi
        elif gi == 0:
            rec, data, meta = renderer.render_bytes_for_gof(ch, family, px, target_adv, target_bottom)
            gi = len(records)
            if gi >= 65535:
                raise ValueError('glyph count exceeded')
            offset = len(pixels)
            w, h, x, y, path = meta
            rec = struct.pack('<HHBBbbIIiI', cp, len(data), w, h, x, y, 0, offset, -1, 0)
            records.append(struct.unpack('<HHBBbbIIiI', rec))
            new_records_bytes.append(rec)
            pixels.extend(data)
            lookup[cp] = gi
            added[cp] = (w, h, x, y, offset, path)
        if ch in carriers:
            kcp = carriers[ch]
            if kcp >= 65535:
                raise ValueError('carrier codepoint out of range: U+%04X' % kcp)
            # Carrier characters are unused level-2 kanji not present in any
            # PSV script/CSV text; their existing glyph is never displayed,
            # so the lookup slot is safely redirected to the Chinese glyph.
            lookup[kcp] = gi
    # assemble
    new_count = len(records)
    new_aux = 64 + new_count * 24
    new_lookup = new_aux + len(gof.aux_bytes)
    new_palette = new_lookup + 65535 * 4
    new_pixels = new_palette + len(gof.palette)
    header = bytearray(struct.pack('<16I', *gof.header))
    struct.pack_into('<I', header, 24, 0)  # placeholder total size
    struct.pack_into('<I', header, 32, new_count)
    struct.pack_into('<I', header, 40, new_aux)
    struct.pack_into('<I', header, 48, new_lookup)
    struct.pack_into('<I', header, 52, new_palette)
    struct.pack_into('<I', header, 56, new_pixels)
    blob = bytearray(header)
    # original records (preserve exact bytes)
    blob.extend(original_blob[gof.rec_start:gof.rec_start + gof.count * 24])
    for rec in new_records_bytes:
        blob.extend(rec)
    _require(len(blob) == new_aux, 'GOF aux offset mismatch')
    blob.extend(gof.aux_bytes)
    _require(len(blob) == new_lookup, 'GOF lookup offset mismatch')
    blob.extend(struct.pack('<65535I', *lookup))
    _require(len(blob) == new_palette, 'GOF palette offset mismatch')
    blob.extend(gof.palette)
    _require(len(blob) == new_pixels, 'GOF pixels offset mismatch')
    blob.extend(pixels)
    struct.pack_into('<I', blob, 24, len(blob))
    result = bytes(blob)
    report = {
        'index': idx, 'name': name, 'size': size, 'family': family, 'px': px,
        'target_advance': target_adv, 'target_bottom': target_bottom,
        'old_count': gof.count, 'new_count': new_count,
        'new_glyphs': len(new_records_bytes), 'unified_existing': unified_existing,
        'unify': bool(unify), 'required_chars': len(required_chars),
        'carrier_aliases': len(carriers),
        'render_font': (sorted({v[5] for v in added.values()}) if added else []),
        'old_size': len(original_blob), 'new_size': len(result),
        'sha256': hashlib.sha256(result).hexdigest(),
    }
    return result, report


def verify_original_roundtrip(blobs):
    """Sanity readback for every original font."""
    out = []
    for idx, blob in enumerate(blobs):
        g = GOF(blob, idx)
        for i, r in enumerate(g.records):
            _require(r[1] == (r[2] + 1) // 2 * r[3], f'GOF {idx} glyph {i} bitmap size mismatch')
            _require(g.pixels_off + r[7] + r[1] <= len(blob), f'GOF {idx} glyph {i} bitmap out of bounds')
        out.append((idx, g.count, len(blob)))
    return out
