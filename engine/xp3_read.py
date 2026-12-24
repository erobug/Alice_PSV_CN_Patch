#!/usr/bin/env python3
"""Static XP3 reader for single and chained indexes, including empty leading blocks.

This utility does not execute game code. It validates the archive signature,
index blocks, record chunks, member extents, decompression boundaries, lengths,
and Adler-32 checksums before extracting selected text/script members.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import zlib
from collections import Counter
from pathlib import Path, PurePosixPath

SIGNATURE = b"XP3\r\n \n\x1a\x8bg\x01"
CHUNK_HEADER_SIZE = 12


class XP3Error(ValueError):
    pass


def read_exact(stream, size: int, what: str) -> bytes:
    if size < 0:
        raise XP3Error(f"negative size for {what}: {size}")
    value = stream.read(size)
    if len(value) != size:
        raise XP3Error(f"truncated {what}: expected {size}, received {len(value)}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def chunks(data: bytes, *, where: str):
    pos = 0
    while pos < len(data):
        if len(data) - pos < CHUNK_HEADER_SIZE:
            raise XP3Error(f"truncated chunk header at {where}+0x{pos:x}")
        tag, size = struct.unpack_from("<4sQ", data, pos)
        start = pos + CHUNK_HEADER_SIZE
        end = start + size
        if end > len(data):
            raise XP3Error(
                f"chunk {tag!r} escapes {where}: offset={pos}, size={size}, payload={len(data)}"
            )
        yield tag, data[start:end], pos, end
        pos = end
    if pos != len(data):
        raise XP3Error(f"chunk cursor mismatch in {where}")


def inflate_exact(raw: bytes, expected: int, *, where: str) -> bytes:
    dec = zlib.decompressobj()
    try:
        value = dec.decompress(raw)
        value += dec.flush()
    except zlib.error as exc:
        raise XP3Error(f"zlib failure in {where}: {exc}") from exc
    if not dec.eof or dec.unused_data or dec.unconsumed_tail:
        raise XP3Error(
            f"zlib boundary mismatch in {where}: eof={dec.eof}, "
            f"unused={len(dec.unused_data)}, unconsumed={len(dec.unconsumed_tail)}"
        )
    if len(value) != expected:
        raise XP3Error(f"zlib output length mismatch in {where}: {len(value)} != {expected}")
    return value


def safe_member_path(name: str) -> PurePosixPath:
    name = name.replace("\\", "/")
    if "\x00" in name:
        raise XP3Error(f"unsafe archive member name: {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise XP3Error(f"unsafe archive member name: {name!r}")
    if re.match(r"^[A-Za-z]:", name):
        raise XP3Error(f"drive-qualified archive member name: {name!r}")
    return path


class XP3Archive:
    def __init__(self, path: Path):
        self.path = path
        self.file_size = path.stat().st_size
        self.index_blocks: list[dict] = []
        self.entries: list[dict] = []
        with path.open("rb") as stream:
            signature = read_exact(stream, len(SIGNATURE), "XP3 signature")
            if signature != SIGNATURE:
                raise XP3Error(f"XP3 signature mismatch: {signature!r}")
            first_index = struct.unpack("<Q", read_exact(stream, 8, "first index pointer"))[0]
            self.first_index = first_index
            self._read_indexes(stream, first_index)
        names = [item["name"] for item in self.entries]
        if len(set(names)) != len(names):
            raise XP3Error("duplicate exact XP3 member names")
        folded: dict[str, list[str]] = {}
        for name in names:
            folded.setdefault(name.casefold(), []).append(name)
        self.case_collisions = [items for items in folded.values() if len(items) > 1]
        self.by_name = {item["name"]: item for item in self.entries}
        self._validate_ranges()

    def _read_indexes(self, stream, pointer: int) -> None:
        seen: set[int] = set()
        while True:
            if pointer in seen:
                raise XP3Error(f"index chain loop at 0x{pointer:x}")
            seen.add(pointer)
            if pointer < len(SIGNATURE) + 8 or pointer >= self.file_size:
                raise XP3Error(f"index pointer out of range: 0x{pointer:x}")
            stream.seek(pointer)
            flags = read_exact(stream, 1, "index flags")[0]
            mode = flags & 0x07
            if mode not in (0, 1) or flags & ~(0x80 | 0x07):
                raise XP3Error(f"unsupported index flags 0x{flags:02x} at 0x{pointer:x}")
            stored = struct.unpack("<Q", read_exact(stream, 8, "index stored size"))[0]
            original = (
                struct.unpack("<Q", read_exact(stream, 8, "index original size"))[0]
                if mode == 1
                else stored
            )
            raw = read_exact(stream, stored, "index payload")
            block_end = stream.tell()
            if mode == 1:
                payload = inflate_exact(raw, original, where=f"index@0x{pointer:x}")
            else:
                payload = raw
                if original != stored:
                    raise XP3Error(f"uncompressed index length mismatch at 0x{pointer:x}")
            self.index_blocks.append(
                {"offset": pointer, "flags": flags, "stored": stored, "original": original,
                 "end": block_end, "sha256": hashlib.sha256(payload).hexdigest()}
            )
            self._parse_index_payload(payload, pointer)
            if not flags & 0x80:
                break
            stream.seek(block_end)
            pointer = struct.unpack("<Q", read_exact(stream, 8, "next index pointer"))[0]

    def _parse_index_payload(self, payload: bytes, index_offset: int) -> None:
        for tag, record_blob, chunk_offset, _ in chunks(payload, where=f"index@0x{index_offset:x}"):
            if tag != b"File":
                raise XP3Error(f"unexpected index chunk {tag!r} at 0x{chunk_offset:x}")
            record: dict = {"index_offset": index_offset, "index_chunk_offset": chunk_offset}
            seen_children: set[bytes] = set()
            for subtag, subdata, suboffset, _ in chunks(record_blob, where=f"File@0x{chunk_offset:x}"):
                if subtag in seen_children:
                    raise XP3Error(f"duplicate {subtag!r} in File@0x{chunk_offset:x}")
                seen_children.add(subtag)
                if subtag == b"info":
                    if len(subdata) < 22:
                        raise XP3Error(f"short info chunk in File@0x{chunk_offset:x}")
                    entry_flags, original_size, stored_size, name_units = struct.unpack_from("<IQQH", subdata)
                    name_end = 22 + name_units * 2
                    if name_end > len(subdata):
                        raise XP3Error(f"info name escapes chunk in File@0x{chunk_offset:x}")
                    suffix = subdata[name_end:]
                    if suffix.strip(b"\x00"):
                        raise XP3Error(f"unexplained info suffix at 0x{suboffset:x}: {suffix.hex()}")
                    try:
                        name = subdata[22:name_end].decode("utf-16le", "strict")
                    except UnicodeDecodeError as exc:
                        raise XP3Error(f"invalid UTF-16LE member name at 0x{suboffset:x}") from exc
                    safe_member_path(name)
                    record.update(name=name, info_flags=entry_flags, original_size=original_size,
                                  stored_size=stored_size, name_units=name_units)
                elif subtag == b"segm":
                    if len(subdata) % 28:
                        raise XP3Error(f"segm size is not a multiple of 28 at 0x{suboffset:x}")
                    record["segments"] = [
                        {"flags": f, "offset": off, "original_size": orig, "stored_size": packed}
                        for f, off, orig, packed in
                        (struct.unpack_from("<IQQQ", subdata, pos) for pos in range(0, len(subdata), 28))
                    ]
                elif subtag == b"adlr":
                    if len(subdata) != 4:
                        raise XP3Error(f"adlr size is not 4 at 0x{suboffset:x}")
                    record["adler32"] = struct.unpack("<I", subdata)[0]
                elif subtag == b"time":
                    if len(subdata) != 8:
                        raise XP3Error(f"time size is not 8 at 0x{suboffset:x}")
                    record["filetime"] = struct.unpack("<Q", subdata)[0]
                else:
                    record.setdefault("unknown_subchunks", []).append(
                        {"tag": subtag.decode("ascii", "backslashreplace"), "size": len(subdata),
                         "offset": suboffset}
                    )
            missing = {"name", "segments", "original_size", "stored_size", "adler32"} - record.keys()
            if missing:
                raise XP3Error(f"File@0x{chunk_offset:x} missing fields: {sorted(missing)}")
            if sum(s["original_size"] for s in record["segments"]) != record["original_size"]:
                raise XP3Error(f"segment original-size sum mismatch: {record['name']}")
            if sum(s["stored_size"] for s in record["segments"]) != record["stored_size"]:
                raise XP3Error(f"segment stored-size sum mismatch: {record['name']}")
            self.entries.append(record)

    def _validate_ranges(self) -> None:
        reserved = sorted((block['offset'], block['end'] + (8 if block['flags'] & 0x80 else 0))
                          for block in self.index_blocks)
        for previous, current in zip(reserved, reserved[1:]):
            if previous[1] > current[0]:
                raise XP3Error('overlapping XP3 index blocks or chain pointers')
        spans: list[tuple[int, int, str]] = []
        for entry in self.entries:
            for seg in entry["segments"]:
                if seg["flags"] not in (0, 1):
                    raise XP3Error(f"unsupported segment flags 0x{seg['flags']:x}: {entry['name']}")
                start = seg["offset"]
                end = start + seg["stored_size"]
                if start < len(SIGNATURE) + 8 or end < start or end > self.file_size:
                    raise XP3Error(f"segment outside XP3 bounds: {entry['name']} [{start},{end})")
                if any(max(start, left) < min(end, right) for left, right in reserved):
                    raise XP3Error(f"member segment overlaps index: {entry['name']} [{start},{end})")
                spans.append((start, end, entry["name"]))
            unknown = entry.get("unknown_subchunks", [])
            if unknown:
                raise XP3Error(f"unknown subchunks for {entry['name']}: {unknown}")
        spans.sort()
        overlaps = []
        for previous, current in zip(spans, spans[1:]):
            if current[0] < previous[1]:
                if current[:2] != previous[:2]:
                    overlaps.append((previous, current))
        self.overlaps = overlaps

    def read_member(self, name: str, *, adlr_xor: bool = False) -> bytes:
        entry = self.by_name[name]
        parts: list[bytes] = []
        with self.path.open("rb") as stream:
            for index, seg in enumerate(entry["segments"]):
                stream.seek(seg["offset"])
                raw = read_exact(stream, seg["stored_size"], f"{name} segment {index}")
                if seg["flags"] == 1:
                    part = inflate_exact(raw, seg["original_size"], where=f"{name} segment {index}")
                else:
                    part = raw
                    if len(part) != seg["original_size"]:
                        raise XP3Error(f"raw segment length mismatch: {name} segment {index}")
                parts.append(part)
        value = b"".join(parts)
        if len(value) != entry["original_size"]:
            raise XP3Error(f"member length mismatch: {name}")
        if adlr_xor:
            key = entry["adler32"] & 0xFF
            value = bytes(byte ^ key for byte in value)
        if entry["adler32"] != 0 and zlib.adler32(value) & 0xFFFFFFFF != entry["adler32"]:
            raise XP3Error(f"member Adler-32 mismatch: {name}")
        return value


TEXT_EXTENSIONS = {".ks", ".tjs", ".csv", ".asd", ".txt", ".ini", ".xml", ".html", ".json"}


def write_new_text_members(archive: XP3Archive, work: Path, *, adlr_xor: bool = False) -> list[dict]:
    target = work / "xp3_text_verified"
    target.mkdir(parents=True, exist_ok=False)
    rows = []
    for entry in archive.entries:
        suffix = PurePosixPath(entry["name"]).suffix.lower()
        if suffix not in TEXT_EXTENSIONS:
            continue
        # This unusually long filename is an archive-owner warning payload,
        # not game dialogue or UI. Keep its index metadata in the audit only.
        if entry["name"].startswith("$$$ This is a protected archive."):
            continue
        rel = safe_member_path(entry["name"])
        windows_bad = set('<>:"|?*')
        needs_mapping = any(
            len(part) > 100 or any(char in windows_bad for char in part)
            or part.endswith((" ", ".")) or part.split(".", 1)[0].upper() in
            {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
            for part in rel.parts
        )
        output_rel = (PurePosixPath("__mapped__") /
                      f"{hashlib.sha256(entry['name'].encode('utf-8')).hexdigest()}{suffix}") if needs_mapping else rel
        dest = target.joinpath(*output_rel.parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise XP3Error(f"extraction collision: {entry['name']}")
        data = archive.read_member(entry["name"], adlr_xor=adlr_xor)
        with dest.open("xb") as stream:
            stream.write(data)
        rows.append({"name": entry["name"], "output_relative_path": output_rel.as_posix(), "size": len(data),
                     "sha256": hashlib.sha256(data).hexdigest(),
                     "adler32": f"{zlib.adler32(data) & 0xFFFFFFFF:08x}"})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xp3", type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument(
        "--adlr-low-byte-xor",
        action="store_true",
        help="explicitly apply XOR with each member's stored ADLR low byte after decompression and before checksum validation",
    )
    args = parser.parse_args()
    work = args.work.resolve()
    if not work.is_dir():
        raise SystemExit(f"work directory must already exist: {work}")
    if (work / "xp3_inventory.json").exists() or (work / "xp3_text_verified").exists():
        raise FileExistsError("Use a new work directory without a previous manifest or extraction")
    archive = XP3Archive(args.xp3)
    suffix_counts = Counter(PurePosixPath(e["name"]).suffix.lower() or "[none]" for e in archive.entries)
    root_counts = Counter(PurePosixPath(e["name"]).parts[0] for e in archive.entries)
    extension_rows = Counter()
    for e in archive.entries:
        extension_rows[PurePosixPath(e["name"]).suffix.lower() or "[none]"] += 1
    texts = write_new_text_members(archive, work, adlr_xor=args.adlr_low_byte_xor)
    inventory = {
        "source": str(args.xp3.resolve()),
        "source_size": archive.file_size,
        "source_sha256": sha256_file(args.xp3),
        "signature": SIGNATURE.hex(" "),
        "member_transform": "ADLR low-byte XOR after segment join" if args.adlr_low_byte_xor else "none",
        "first_index_offset": archive.first_index,
        "index_blocks": archive.index_blocks,
        "entry_count": len(archive.entries),
        "casefold_name_collisions": archive.case_collisions,
        "stored_extent_overlaps": archive.overlaps,
        "top_level_counts": dict(sorted(root_counts.items())),
        "extension_counts": dict(sorted(extension_rows.items())),
        "text_extensions": sorted(TEXT_EXTENSIONS),
        "text_members_extracted": len(texts),
        "text_members": texts,
        "entries": archive.entries,
    }
    manifest = work / "xp3_inventory.json"
    with manifest.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(inventory, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    summary = {key: inventory[key] for key in (
        "source", "source_size", "source_sha256", "signature", "first_index_offset",
        "index_blocks", "entry_count", "casefold_name_collisions", "stored_extent_overlaps",
        "top_level_counts", "extension_counts", "text_members_extracted")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"manifest={manifest}")
    print(f"text_root={work / 'xp3_text_verified'}")


if __name__ == "__main__":
    main()
