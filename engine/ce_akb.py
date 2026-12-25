# -*- coding: utf-8 -*-
"""AKB (kslist.akb) parse/validate/rebuild for Alice PSV."""
import struct, re, zlib, hashlib, json
from pathlib import Path

MAGIC = 0x424B41
MSG_RE = re.compile(r'\[message\b([^\]]*)\](.*?)\[/message\]', re.S | re.I)
INLINE_NAMES = {'br', 'print', 'f', '/f'}


def _require(cond, msg):
    if not cond:
        raise ValueError(str(msg))


def scan(text):
    """Tokenize like the engine's KS scan; return list of (kind, value)."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == ';':
            j = text.find('\n', i)
            i = n if j < 0 else j + 1
        elif c == '[':
            j = text.find(']', i)
            if j < 0:
                break
            inner = text[i + 1:j]
            if inner.startswith('/'):
                m = re.match(r'/\s*([A-Za-z_0-9]+)', inner)
                if m:
                    out.append(('close', m.group(1)))
            else:
                m = re.match(r'([A-Za-z_0-9]+)', inner)
                if m:
                    out.append(('open', m.group(1)))
            for am in re.finditer(r'([A-Za-z_0-9]+)\s*=\s*("([^"]*)"|([^\s\]]+))', inner):
                out.append(('aname', am.group(1)))
                out.append(('aval', am.group(3) if am.group(3) is not None else am.group(4)))
            i = j + 1
        elif c == '*':
            j = i + 1
            while j < n and text[j] not in ' \t\r\n':
                j += 1
            out.append(('label', text[i + 1:j]))
            i = j
        elif c in ' \t\r\n':
            i += 1
        else:
            j = i
            while j < n and text[j] not in '[\r\n':
                j += 1
            s = text[i:j]
            if s:
                out.append(('text', s))
            i = j
    return out


def blen(s, nc=None):
    if nc is None:
        return len(s.encode('cp932')) + 1
    total = 1
    for c in s:
        b = nc.encode_char(c)
        if b is None:
            b = c.encode('cp932', 'ignore')
        total += len(b)
    return total


def stats(text, nc=None):
    """Return fields and estimates for one KS script."""
    tok = scan(text)
    labels = [s for k, s in tok if k == 'label']
    opens = [s for k, s in tok if k == 'open']
    attrs = sum(1 for k, s in tok if k == 'aname')
    inline = sum(1 for s in opens if s.lower() in INLINE_NAMES)
    inline += sum(1 for k, s in tok if k == 'close' and ('/' + s.lower()) in INLINE_NAMES)
    noninline = sum(1 for s in opens if s.lower() not in INLINE_NAMES)
    msgs = len(MSG_RE.findall(text))
    scan_sum = sum(blen(s, nc) for k, s in tok if k in ('open', 'aval', 'text', 'label')) + msgs
    return {
        'labels': len(labels),
        'commands': noninline,
        'inline': inline,
        'attrs': attrs,
        'messages': msgs,
        'atoms_formula': msgs + 2 * inline,
        'scan_sum': scan_sum,
    }


def read_akb(blob, expected_counts=None, verify_counts=True):
    _require(blob[:4] == b'AKB\0', 'bad AKB magic')
    _require(len(blob) >= 44, 'AKB too short')
    header = list(struct.unpack_from('<11I', blob, 0))
    _require(header[0] == MAGIC, 'bad AKB header magic')
    ng, nf, nl, pool = header[1:5]

    def cstr(off):
        end = blob.find(b'\0', off)
        _require(end >= off, f'unterminated AKB string at {off}')
        return blob[off:end].decode('cp932')

    groups_start = 44
    files_start = groups_start + ng * 8
    labels_start = files_start + nf * 40
    _require(labels_start + nl * 16 == pool, 'AKB region mismatch')
    groups = []
    for i in range(ng):
        nameoff, crc = struct.unpack_from('<2I', blob, groups_start + i * 8)
        name = cstr(pool + nameoff)
        _require(zlib.crc32(name.encode('cp932')) == crc, ('group crc', name))
        groups.append((name, nameoff, crc))
    files = []
    for i in range(nf):
        vals = list(struct.unpack_from('<10I', blob, files_start + i * 40))
        name = cstr(pool + vals[1])
        _require(zlib.crc32(name.encode('cp932')) == vals[2], ('file crc', name))
        files.append({'ordinal': i, 'name': name, 'values': vals,
                      'offset': files_start + i * 40})
    labels = []
    for i in range(nl):
        vals = list(struct.unpack_from('<4I', blob, labels_start + i * 16))
        name = cstr(pool + vals[1])
        _require(zlib.crc32(name.encode('cp932')) == vals[2], ('label crc', name))
        labels.append({'ordinal': i, 'name': name, 'values': vals})
    _require(all(f['values'][0] < ng for f in files), 'AKB file group index out of bounds')
    for f in files:
        vs = f['values']
        _require(vs[3] + vs[4] <= nl, ('label range', f['name']))
        _require(all(labels[j]['values'][0] == f['ordinal'] for j in range(vs[3], vs[3] + vs[4])), ('label owner', f['name']))
    expected_maxima = [max(f['values'][j] for f in files) for j in (5, 6, 7, 8, 9, 4)]
    _require(header[5:] == expected_maxima, ('header maxima', header[5:], expected_maxima))
    return {'header': header, 'groups': groups, 'files': files, 'labels': labels,
            'pool_offset': pool, 'raw': blob}


def rebuild(original_akb, new_scripts, original_scripts, scripts_order, nc=None, report_path=None):
    """new_scripts / original_scripts: dict qpi/akb ordinal -> bytes, only changed needed.
    scripts_order: list of AKB file ordinals in qpk entry order (length == nf).
    Returns (new_akb_bytes, report)."""
    parsed = read_akb(original_akb)
    header = parsed['header']
    nf = header[2]
    _require(len(parsed['files']) == len(scripts_order) == nf, 'AKB script count mismatch')
    out = bytearray(original_akb)
    changed = []
    allowed = set()
    # validate original consistency
    for i, f in enumerate(parsed['files']):
        old_blob = original_scripts[i]
        st = stats((nc.decode(old_blob) if nc else old_blob.decode('cp932')), nc)
        v = f['values']
        _require([st['labels'], st['commands'], st['inline'], st['attrs']] == v[4:8], (f['name'], st, v[4:8]))
    for i, f in enumerate(parsed['files']):
        old_blob = original_scripts[i]
        new_blob = new_scripts.get(i, old_blob)
        if new_blob == old_blob:
            continue
        old_text = nc.decode(old_blob) if nc else old_blob.decode('cp932')
        new_text = nc.decode(new_blob) if nc else new_blob.decode('cp932')
        old_st = stats(old_text, nc)
        new_st = stats(new_text, nc)
        v = f['values']
        _require(old_st['labels'] == new_st['labels'], ('labels changed', f['name']))
        _require(old_st['commands'] == new_st['commands'], ('commands changed', f['name']))
        _require(old_st['messages'] == new_st['messages'], ('messages changed', f['name']))
        # recompute all fields 4..9; fields 4/5 must be unchanged
        _require(new_st['labels'] == v[4] and new_st['commands'] == v[5], ('label/command mismatch', f['name']))
        new_inline = new_st['inline']
        new_attrs = new_st['attrs']
        atoms = max(v[8], new_st['atoms_formula'] + 8)
        pool_cap = max(v[9], new_st['scan_sum'] + 256)
        vals = list(v)
        vals[6] = new_inline
        vals[7] = new_attrs
        vals[8] = atoms
        vals[9] = pool_cap
        base = f['offset']
        for k in range(6, 10):
            struct.pack_into('<I', out, base + k * 4, vals[k])
            allowed.update(range(base + k * 4, base + k * 4 + 4))
        changed.append({'ordinal': i, 'name': f['name'],
                        'old_size': len(old_blob), 'new_size': len(new_blob),
                        'old_inline': old_st['inline'], 'new_inline': new_inline,
                        'old_attrs': old_st['attrs'], 'new_attrs': new_attrs,
                        'old_v8': v[8], 'new_v8': atoms,
                        'old_v9': v[9], 'new_v9': pool_cap,
                        'scan_sum_old': old_st['scan_sum'], 'scan_sum_new': new_st['scan_sum']})
        f['values'] = vals
    # header maxima
    for hfield, ffield in ((5, 5), (6, 6), (7, 7), (8, 8), (9, 9), (10, 4)):
        mx = max(f['values'][ffield] for f in parsed['files'])
        struct.pack_into('<I', out, hfield * 4, mx)
        allowed.update(range(hfield * 4, hfield * 4 + 4))
    result = bytes(out)
    # validate
    final = read_akb(result)
    diff = [i for i, (a, b) in enumerate(zip(original_akb, result)) if a != b]
    _require(all(i in allowed for i in diff), 'non-capacity byte changed')
    _require(final['groups'] == parsed['groups'] and final['labels'] == parsed['labels'], 'AKB groups/labels changed')
    report = {'source_akb_sha256': hashlib.sha256(original_akb).hexdigest(),
              'patched_akb_sha256': hashlib.sha256(result).hexdigest(),
              'changed_scripts': changed, 'changed_byte_count': len(diff),
              'header_before': header, 'header_after': final['header'],
              'policy': 'field8=max(old, messages+2*inline+8); field9=max(old, scan_sum+256); '
                        'field6/7 recomputed; field4/5 preserved; header maxima recomputed.'}
    if report_path:
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return result, report
