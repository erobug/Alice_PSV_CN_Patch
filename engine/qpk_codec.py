# -*- coding: utf-8 -*-
"""Strict title-specific QPI/QPK codec with low-memory streaming support.

Preserves non-target stored blocks verbatim without decompressing them when
using the streaming file-based API (`parse_index_file`, `extract_entry`,
`extract_entries_from_files`, `build_stream`, `verify_archive_stream`).
"""
from pathlib import Path
import hashlib
import os
import struct
import zlib

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming buffer
FLAG_PLACEHOLDER = 0x80000000
FLAG_COMPRESSED = 0x40000000
SIZE_MASK = 0x3FFFFFFF


def _require(cond, msg):
    if not cond:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(CHUNK_SIZE)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _check_zero_gap_stream(fp, start, end, number):
    remaining = end - start
    if remaining <= 0:
        return
    fp.seek(start)
    while remaining > 0:
        chunk = fp.read(min(remaining, CHUNK_SIZE))
        _require(len(chunk) > 0, f'unexpected EOF in gap before entry {number}')
        if chunk.strip(b'\x00'):
            raise ValueError(f'entry {number}: unexpected non-zero gap data')
        remaining -= len(chunk)


def _copy_and_hash_stream(src_fp, dst_fp, start, length):
    h = hashlib.sha256()
    src_fp.seek(start)
    remaining = length
    while remaining > 0:
        chunk = src_fp.read(min(remaining, CHUNK_SIZE))
        _require(len(chunk) > 0, 'unexpected EOF while copying QPK stored block')
        h.update(chunk)
        if dst_fp is not None:
            dst_fp.write(chunk)
        remaining -= len(chunk)
    return h.hexdigest()


def _hash_range_stream(fp, start, length):
    return _copy_and_hash_stream(fp, None, start, length)


def parse_index_file(qpi_path, qpk_path):
    """Validate QPI/QPK structure without decompressing or loading payloads into RAM."""
    qpi_path = Path(qpi_path)
    qpk_path = Path(qpk_path)
    index = qpi_path.read_bytes()
    _require(index[:4] == b'QPI\x00', f'bad QPI magic in {qpi_path}')
    count = struct.unpack_from('<I', index, 4)[0]
    _require(len(index) == 20 + (count + 1) * 8, f'QPI length mismatch in {qpi_path}')

    file_size = qpk_path.stat().st_size
    entries = []
    with qpk_path.open('rb') as fp:
        hdr = fp.read(20)
        _require(len(hdr) == 20 and hdr[:4] == b'QPK\x00', f'bad QPK magic in {qpk_path}')
        _require(index[4:20] == hdr[4:20], f'QPI/QPK header mismatch: {qpi_path}')
        last_end = 20
        for number in range(count + 1):
            offset, flags = struct.unpack_from('<II', index, 20 + number * 8)
            live = bool(flags and not (flags & FLAG_PLACEHOLDER))
            item = {'index': number, 'offset': offset, 'flags': flags, 'live': live}
            if live:
                size = flags & SIZE_MASK
                _require(offset >= last_end and offset % 2048 == 0,
                         f'entry {number}: invalid offset {offset} (last_end={last_end})')
                if offset > last_end:
                    _check_zero_gap_stream(fp, last_end, offset, number)
                compressed = bool(flags & FLAG_COMPRESSED)
                if compressed:
                    fp.seek(offset)
                    czl = fp.read(12)
                    _require(len(czl) == 12 and czl[:4] == b'CZL\x00',
                             f'entry {number}: missing CZL header at {offset}')
                    packed, original = struct.unpack_from('<II', czl, 4)
                    _require(original == size,
                             f'entry {number}: CZL original size {original} != flag size {size}')
                    stored_len = 12 + packed
                else:
                    stored_len = size
                end = offset + stored_len
                _require(end <= file_size,
                         f'entry {number}: end {end} exceeds QPK file size {file_size}')
                item.update(size=size, compressed=compressed, stored_len=stored_len, end=end)
                last_end = end
            else:
                _require(offset == last_end,
                         f'placeholder {number}: offset {offset} != last_end {last_end}')
            entries.append(item)
        _require(last_end == file_size,
                 f'unparsed QPK tail: last_end={last_end}, file_size={file_size}')
    return index[:20], entries


def extract_entry(qpk_fp, entry):
    """Read and decompress a single live entry from an open QPK binary file."""
    _require(entry['live'], f"entry {entry['index']} is not live")
    offset = entry['offset']
    if entry['compressed']:
        qpk_fp.seek(offset)
        czl = qpk_fp.read(12)
        _require(len(czl) == 12 and czl[:4] == b'CZL\x00',
                 f"entry {entry['index']}: missing CZL header")
        packed, original = struct.unpack_from('<II', czl, 4)
        _require(original == entry['size'], f"entry {entry['index']}: CZL size mismatch")
        compressed = qpk_fp.read(packed)
        _require(len(compressed) == packed, f"entry {entry['index']}: truncated CZL stream")
        dec = zlib.decompressobj()
        raw = dec.decompress(compressed) + dec.flush()
        _require(dec.eof and (not dec.unused_data) and (not dec.unconsumed_tail),
                 f"entry {entry['index']}: incomplete or trailing zlib stream")
    else:
        qpk_fp.seek(offset)
        raw = qpk_fp.read(entry['size'])
    _require(len(raw) == entry['size'],
             f"entry {entry['index']}: unpacked size {len(raw)} != {entry['size']}")
    return raw


def extract_entries_from_files(qpi_path, qpk_path, wanted_indices):
    """Extract only the requested entry indices via random-access seek."""
    wanted = set(wanted_indices)
    _, entries = parse_index_file(qpi_path, qpk_path)
    out = {}
    if not wanted:
        return out
    by_idx = {e['index']: e for e in entries if e['live']}
    missing = wanted - set(by_idx)
    _require(not missing, f'requested live QPK indices not found: {sorted(missing)[:10]}')
    with Path(qpk_path).open('rb') as fp:
        for idx in sorted(wanted):
            out[idx] = extract_entry(fp, by_idx[idx])
    return out


def _read_replacement_bytes(val):
    if isinstance(val, (bytes, bytearray, memoryview)):
        return bytes(val)
    return Path(val).read_bytes()


def build_stream(in_qpi, in_qpk, out_qpi, out_qpk, replacements, verify=True):
    """Stream-rebuild QPI/QPK from disk to disk with O(single-entry) memory.

    `replacements`: dict[int, bytes | Path] mapping live QPI entry index to
    uncompressed replacement payload (or a file Path whose bytes are read
    lazily on demand).
    """
    in_qpi = Path(in_qpi)
    in_qpk = Path(in_qpk)
    out_qpi = Path(out_qpi)
    out_qpk = Path(out_qpk)
    out_qpi.parent.mkdir(parents=True, exist_ok=True)
    out_qpk.parent.mkdir(parents=True, exist_ok=True)

    header20, entries = parse_index_file(in_qpi, in_qpk)
    live_indices = {x['index'] for x in entries if x['live']}
    extra_keys = set(replacements) - live_indices
    _require(not extra_keys, f'replacement keys not in live entries: {sorted(extra_keys)[:10]}')

    tmp_qpi = out_qpi.with_name(out_qpi.name + '.tmp')
    tmp_qpk = out_qpk.with_name(out_qpk.name + '.tmp')
    new_index = bytearray(header20)
    report = []
    unchanged_stored_sha = {}
    changed_raw_sha = {}
    changed_raw_size = {}

    try:
        with in_qpk.open('rb') as src_fp, tmp_qpk.open('wb') as dst_fp:
            dst_fp.write(b'QPK\x00' + header20[4:])
            cur_pos = 20
            for item in entries:
                number = item['index']
                flags = item['flags']
                if not item['live']:
                    new_index.extend(struct.pack('<II', cur_pos, flags))
                    continue

                pad = -cur_pos % 2048
                if pad:
                    dst_fp.write(b'\x00' * pad)
                    cur_pos += pad
                offset = cur_pos

                if number in replacements:
                    orig_raw = extract_entry(src_fp, item)
                    new_raw = _read_replacement_bytes(replacements[number])
                    changed = new_raw != orig_raw
                    orig_sha = sha(orig_raw)
                    orig_size = len(orig_raw)
                    del orig_raw
                    if changed:
                        _require(len(new_raw) < FLAG_COMPRESSED,
                                 f'entry {number}: payload too large ({len(new_raw)})')
                        if flags & FLAG_COMPRESSED:
                            compressed = zlib.compress(new_raw, 9)
                            stored = b'CZL\x00' + struct.pack('<II', len(compressed), len(new_raw)) + compressed
                            del compressed
                        else:
                            stored = new_raw
                        new_flags = (flags & (FLAG_PLACEHOLDER | FLAG_COMPRESSED)) | len(new_raw)
                        new_index.extend(struct.pack('<II', offset, new_flags))
                        dst_fp.write(stored)
                        cur_pos += len(stored)
                        del stored
                        target_sha = sha(new_raw)
                        target_size = len(new_raw)
                        changed_raw_sha[number] = target_sha
                        changed_raw_size[number] = target_size
                    else:
                        new_index.extend(struct.pack('<II', offset, flags))
                        st_sha = _copy_and_hash_stream(src_fp, dst_fp, item['offset'], item['stored_len'])
                        cur_pos += item['stored_len']
                        unchanged_stored_sha[number] = st_sha
                        target_sha = orig_sha
                        target_size = orig_size
                    del new_raw
                    report.append({
                        'index': number, 'changed': changed,
                        'source_sha256': orig_sha, 'target_sha256': target_sha,
                        'stored_unchanged': not changed,
                        'source_size': orig_size, 'target_size': target_size,
                    })
                else:
                    new_index.extend(struct.pack('<II', offset, flags))
                    st_sha = _copy_and_hash_stream(src_fp, dst_fp, item['offset'], item['stored_len'])
                    cur_pos += item['stored_len']
                    unchanged_stored_sha[number] = st_sha
                    report.append({
                        'index': number, 'changed': False,
                        'stored_unchanged': True,
                        'source_size': item['size'], 'target_size': item['size'],
                    })

        tmp_qpi.write_bytes(bytes(new_index))

        if verify:
            _, rebuilt = parse_index_file(tmp_qpi, tmp_qpk)
            _require(len(rebuilt) == len(entries), 'rebuilt entry count mismatch')
            with tmp_qpk.open('rb') as new_fp:
                for old, new in zip(entries, rebuilt):
                    _require(old['index'] == new['index'] and old['live'] == new['live'],
                             f"entry {old['index']}: live state mismatch after rebuild")
                    if not old['live']:
                        _require(old['flags'] == new['flags'],
                                 f"placeholder {old['index']}: flags changed")
                        continue
                    idx = old['index']
                    if idx in changed_raw_sha:
                        got_raw = extract_entry(new_fp, new)
                        _require(len(got_raw) == changed_raw_size[idx] and sha(got_raw) == changed_raw_sha[idx],
                                 f'entry {idx}: rebuilt payload verification failed')
                    else:
                        _require(new['stored_len'] == old['stored_len'],
                                 f'entry {idx}: untouched stored_len changed')
                        got_st_sha = _hash_range_stream(new_fp, new['offset'], new['stored_len'])
                        _require(got_st_sha == unchanged_stored_sha[idx],
                                 f'entry {idx}: untouched stored bytes verification failed')

        os.replace(tmp_qpi, out_qpi)
        os.replace(tmp_qpk, out_qpk)
    except Exception:
        for p in (tmp_qpi, tmp_qpk):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        raise

    return {
        'qpi': {'size': out_qpi.stat().st_size, 'sha256': _sha_file(out_qpi)},
        'qpk': {'size': out_qpk.stat().st_size, 'sha256': _sha_file(out_qpk)},
        'live_entries': len(live_indices),
        'changed_entries': len(changed_raw_sha),
        'entries': report,
    }


def verify_archive_stream(orig_qpi, orig_qpk, new_qpi, new_qpk,
                          changed_indices=None, expected_raw_sha256=None):
    """Independently verify a rebuilt QPI/QPK pair against originals in O(1) RAM."""
    _, orig_entries = parse_index_file(orig_qpi, orig_qpk)
    _, new_entries = parse_index_file(new_qpi, new_qpk)
    _require(len(orig_entries) == len(new_entries), 'archive entry count mismatch')
    changed_set = set(changed_indices or ())
    expected_sha = dict(expected_raw_sha256 or {})
    changed_set |= set(expected_sha)

    live_count = 0
    actual_changed = 0
    with Path(orig_qpk).open('rb') as ofp, Path(new_qpk).open('rb') as nfp:
        for old, new in zip(orig_entries, new_entries):
            _require(old['index'] == new['index'] and old['live'] == new['live'],
                     f"entry {old['index']}: live flag mismatch")
            if not old['live']:
                _require(old['flags'] == new['flags'],
                         f"placeholder {old['index']}: flags mismatch")
                continue
            live_count += 1
            idx = old['index']
            if idx in expected_sha:
                raw = extract_entry(nfp, new)
                got = sha(raw)
                _require(got == expected_sha[idx],
                         f'entry {idx}: expected sha256 {expected_sha[idx]}, got {got}')
                actual_changed += 1
            elif idx in changed_set:
                # Verify compressed stream decompresses cleanly
                _ = extract_entry(nfp, new)
                actual_changed += 1
            else:
                _require(old['stored_len'] == new['stored_len'],
                         f'entry {idx}: untouched stored_len changed ({old["stored_len"]} -> {new["stored_len"]})')
                osha = _hash_range_stream(ofp, old['offset'], old['stored_len'])
                nsha = _hash_range_stream(nfp, new['offset'], new['stored_len'])
                _require(osha == nsha, f'entry {idx}: untouched stored bytes changed')
    return {
        'live_entries': live_count,
        'verified_changed': actual_changed,
        'qpi_size': Path(new_qpi).stat().st_size,
        'qpk_size': Path(new_qpk).stat().st_size,
    }


def parse(index, data):
    """In-memory QPI/QPK parser (recommended for small archives like KS/GOF/CSV)."""
    _require(index[:4] == b'QPI\x00' and data[:4] == b'QPK\x00', 'bad QPI/QPK magic')
    count = struct.unpack_from('<I', index, 4)[0]
    _require(len(index) == 20 + (count + 1) * 8, 'QPI length mismatch')
    _require(index[4:20] == data[4:20], 'QPI/QPK header mismatch')
    entries = []
    last_end = 20
    for number in range(count + 1):
        offset, flags = struct.unpack_from('<II', index, 20 + number * 8)
        live = bool(flags and (not flags & FLAG_PLACEHOLDER))
        item = {'index': number, 'offset': offset, 'flags': flags, 'live': live}
        if live:
            size = flags & SIZE_MASK
            _require(offset >= last_end and offset % 2048 == 0,
                     f'entry {number}: invalid offset {offset}')
            if data[last_end:offset].strip(b'\x00'):
                raise ValueError(f'entry {number}: unexpected gap data')
            if flags & FLAG_COMPRESSED:
                _require(data[offset:offset + 4] == b'CZL\x00',
                         f'entry {number}: missing CZL header')
                packed, original = struct.unpack_from('<II', data, offset + 4)
                _require(original == size, f'entry {number}: CZL size mismatch')
                end = offset + 12 + packed
                compressed = data[offset + 12:end]
                dec = zlib.decompressobj()
                raw = dec.decompress(compressed) + dec.flush()
                _require(dec.eof and (not dec.unused_data) and (not dec.unconsumed_tail),
                         f'entry {number}: bad zlib stream')
            else:
                end = offset + size
                raw = data[offset:end]
            _require(len(raw) == size and end <= len(data),
                     f'entry {number}: size/end mismatch')
            item.update(raw=raw, stored=data[offset:end])
            last_end = end
        else:
            _require(offset == last_end, f'placeholder {number}: offset {offset} != {last_end}')
        entries.append(item)
    _require(last_end == len(data), f'unparsed tail: {last_end} != {len(data)}')
    return entries


def build(index, data, replacements):
    """In-memory QPI/QPK rebuild (for small archives like KS/GOF/CSV)."""
    entries = parse(index, data)
    live_set = {x['index'] for x in entries if x['live']}
    _require(set(replacements) <= live_set, 'replacement key not in live entries')
    new_index = bytearray(index[:20])
    new_data = bytearray(data[:20])
    report = []
    for item in entries:
        number, flags = (item['index'], item['flags'])
        if not item['live']:
            new_index.extend(struct.pack('<II', len(new_data), flags))
            continue
        raw = replacements.get(number, item['raw'])
        changed = raw != item['raw']
        if changed:
            _require(len(raw) < FLAG_COMPRESSED, f'entry {number}: payload too large')
            if flags & FLAG_COMPRESSED:
                compressed = zlib.compress(raw, 9)
                stored = b'CZL\x00' + struct.pack('<II', len(compressed), len(raw)) + compressed
            else:
                stored = raw
            flags = flags & (FLAG_PLACEHOLDER | FLAG_COMPRESSED) | len(raw)
        else:
            stored = item['stored']
        new_data.extend(b'\x00' * (-len(new_data) % 2048))
        offset = len(new_data)
        new_index.extend(struct.pack('<II', offset, flags))
        new_data.extend(stored)
        report.append({
            'index': number, 'changed': changed,
            'source_sha256': sha(item['raw']), 'target_sha256': sha(raw),
            'stored_unchanged': not changed,
            'source_size': len(item['raw']), 'target_size': len(raw),
        })
    out_idx = bytes(new_index)
    out_dat = bytes(new_data)
    del new_index, new_data
    rebuilt = parse(out_idx, out_dat)
    for old, new in zip(entries, rebuilt):
        _require(old['live'] == new['live'], f"entry {old['index']}: live mismatch")
        if old['live']:
            _require(new['raw'] == replacements.get(old['index'], old['raw']),
                     f"entry {old['index']}: rebuilt raw mismatch")
            if old['index'] not in replacements:
                _require(new['stored'] == old['stored'],
                         f"entry {old['index']}: untouched stored changed")
    return (out_idx, out_dat, report)


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    for pack in ('KS', 'CSV', 'GOF'):
        source_index = (root / f'source/DATA/{pack}.QPI').read_bytes()
        source_data = (root / f'source/DATA/{pack}.QPK').read_bytes()
        a, b, report = build(source_index, source_data, {})
        _require(a == source_index and b == source_data, f'{pack} roundtrip failed')
        print(pack, 'exact source roundtrip', len(report))
