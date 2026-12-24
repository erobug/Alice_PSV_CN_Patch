# -*- coding: utf-8 -*-
"""Read TGA category/name order from IDX/DATA0.HKT.

Only the HKT name table is needed by the build pipeline (TGA_EVENT_SELECT image
redraw). The full local TGA unpacker is kept as a local, untracked helper.
"""
from __future__ import annotations

import re
from pathlib import Path

TGA_DIR_RE = re.compile(rb"DIR_BEGIN_(TGA_[A-Za-z0-9_]+)")


def read_hkt_tga(hkt: Path):
    data = Path(hkt).read_bytes()
    categories = []
    names = []
    for m in TGA_DIR_RE.finditer(data):
        cat = m.group(1).decode("ascii")
        end = data.find(b"DIR_END_" + m.group(1), m.end())
        if end < 0:
            raise ValueError(f"missing DIR_END for {cat} in {hkt}")
        ns = [x.decode("ascii", "ignore") for x in data[m.end():end].split(b"\x00") if x.strip()]
        if ns:
            categories.append((cat, ns))
            names.extend(ns)
    return categories, names
