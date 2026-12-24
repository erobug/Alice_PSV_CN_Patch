#!/usr/bin/env python3
"""Unpack QuinRose PSV TGA resources.

Name/category lookup uses IDX/DATA0.HKT (DIR_BEGIN_TGA_* directories);
image data comes from DATA/TGA.QPI + TGA.QPK via engine/qpk.py.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
from qpk import QPK  # noqa: E402

try:
    from PIL import Image, ImageDraw
except ImportError:  # PNG/contact sheets are optional
    Image = None
    ImageDraw = None

TGA_DIR_RE = re.compile(rb"DIR_BEGIN_(TGA_[A-Za-z0-9_]+)")
GROUP_ORDER = ("icons_ui", "cg", "backgrounds", "cg_thumbnails", "memory", "other")


def read_hkt_tga(hkt: Path):
    data = hkt.read_bytes()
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


def group_for(cat: str) -> str:
    if cat.startswith("TGA_EVENT_CG"):
        return "cg"
    if cat.startswith("TGA_SCREEN_") or cat in {
        "TGA_EVENT_SELECT", "TGA_QO", "TGA_EFFECT", "TGA_EVENT_FACE"
    }:
        return "icons_ui"
    if cat == "TGA_EVENT_BGIMAGE":
        return "backgrounds"
    if cat == "TGA_VIEWER_CGMODE":
        return "cg_thumbnails"
    if cat == "TGA_VIEWER_MEMORY":
        return "memory"
    return "other"


def safe_name(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def make_contact(items, outpath: Path, cols=6, tile_w=180, tile_h=120, label_h=18, page_size=0):
    if Image is None:
        raise RuntimeError("Pillow is required for --contact")
    pages = [items] if not page_size or len(items) <= page_size else [
        items[i:i + page_size] for i in range(0, len(items), page_size)
    ]
    written = []
    for pi, page in enumerate(pages):
        path = outpath if len(pages) == 1 else outpath.with_name(f"{outpath.stem}_{pi + 1:02d}{outpath.suffix}")
        rows = (len(page) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tile_w, rows * (tile_h + label_h)), (35, 35, 35))
        draw = ImageDraw.Draw(sheet)
        for i, (label, img_path) in enumerate(page):
            try:
                im = Image.open(img_path).convert("RGB")
                im.thumbnail((tile_w, tile_h))
            except Exception:
                im = Image.new("RGB", (tile_w, tile_h), (80, 20, 20))
            x = (i % cols) * tile_w
            y = (i // cols) * (tile_h + label_h)
            sheet.paste(im, (x + (tile_w - im.width) // 2, y + (tile_h - im.height) // 2))
            draw.text((x + 2, y + tile_h + 2), label[:30], fill=(230, 230, 230))
        sheet.save(path)
        written.append(path)
    return written


def main():
    ap = argparse.ArgumentParser(description="Unpack QuinRose PSV TGA resources by HKT name order")
    ap.add_argument("--game-dir", required=True, type=Path, help="PSV app directory (contains DATA/ and IDX/)")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    ap.add_argument("--hkt", type=Path, help="override IDX/DATA0.HKT")
    ap.add_argument("--qpi", type=Path, help="override DATA/TGA.QPI")
    ap.add_argument("--qpk", type=Path, help="override DATA/TGA.QPK")
    ap.add_argument("--groups", default="all", help="comma list of icons_ui,cg,backgrounds,cg_thumbnails,memory,other or all")
    ap.add_argument("--no-png", action="store_true", help="do not convert TGA to PNG")
    ap.add_argument("--contact", action="store_true", help="generate per-category contact sheets (needs Pillow)")
    ap.add_argument("--contact-page-size", type=int, default=0, help="max images per contact sheet (0=one sheet per category)")
    ap.add_argument("--allow-count-mismatch", action="store_true", help="continue even if HKT name count differs from TGA entries")
    ap.add_argument("--list", action="store_true", help="list available categories/counts and exit without extracting")
    args = ap.parse_args()

    game = args.game_dir
    hkt = args.hkt or game / "IDX" / "DATA0.HKT"
    qpi = args.qpi or game / "DATA" / "TGA.QPI"
    qpk = args.qpk or game / "DATA" / "TGA.QPK"
    for p in (hkt, qpi, qpk):
        if not p.exists():
            ap.error(f"missing input: {p}")
    categories, names = read_hkt_tga(hkt)
    q = QPK(qpi, qpk)
    if len(names) != len(q.entries):
        msg = f"HKT names={len(names)} != TGA QPK entries={len(q.entries)}"
        if not args.allow_count_mismatch and not args.list:
            ap.error(msg + " (use --allow-count-mismatch to proceed)")
        print("WARNING:", msg, file=sys.stderr)

    selected = {x.strip() for x in args.groups.split(",") if x.strip() and x.strip() != "all"}
    valid = set(GROUP_ORDER)
    if selected - valid:
        ap.error(f"unknown group(s): {sorted(selected - valid)}; valid={GROUP_ORDER}")

    cat_counts = Counter()
    group_counts = Counter()
    for cat, ns in categories:
        cat_counts[cat] = len(ns)
    for cat, ns in categories:
        group_counts[group_for(cat)] += len(ns)

    if args.list:
        print(f"HKT TGA names: {len(names)}; QPK entries: {len(q.entries)}; categories: {len(categories)}")
        print("Groups:", dict(group_counts))
        for cat, ns in categories:
            print(f"  {cat}: {len(ns)}  ({group_for(cat)})")
        return

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    converted = 0
    png_errors = 0
    idx = 0
    for cat, ns in categories:
        group = group_for(cat)
        for name in ns:
            entry = q.entries[idx]
            idx += 1
            if selected and group not in selected:
                continue
            try:
                raw = q.extract(entry)
            except Exception as e:
                print(f"ERROR extracting {cat}/{name}: {e}", file=sys.stderr)
                png_errors += 1
                continue
            rel_dir = Path(group) / cat
            tga_path = safe_name(out / rel_dir / (name + ".tga"))
            tga_path.write_bytes(raw)
            width = int.from_bytes(raw[12:14], "little") if len(raw) >= 16 else 0
            height = int.from_bytes(raw[14:16], "little") if len(raw) >= 16 else 0
            bpp = raw[16] if len(raw) >= 17 else 0
            png_path = None
            mode = ""
            err = ""
            if not args.no_png:
                if Image is None:
                    err = "Pillow unavailable"
                    png_errors += 1
                else:
                    try:
                        im = Image.open(tga_path)
                        im.load()
                        width, height = im.size
                        mode = im.mode
                        png_path = tga_path.with_suffix(".png")
                        im.save(png_path)
                        converted += 1
                    except Exception as e:
                        err = str(e)
                        png_errors += 1
            rows.append({
                "group": group, "category": cat, "name": name, "index": idx - 1,
                "width": width, "height": height, "bpp": bpp, "mode": mode,
                "tga": str(tga_path.relative_to(out)), "png": str(png_path.relative_to(out)) if png_path else "",
                "png_error": err,
            })

    index_path = out / "index.csv"
    fields = ["group", "category", "name", "index", "width", "height", "bpp", "mode", "tga", "png", "png_error"]
    with index_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    if args.contact:
        if Image is None:
            print("WARNING: Pillow unavailable; skipping contact sheets", file=sys.stderr)
        else:
            by_cat = {}
            for r in rows:
                by_cat.setdefault(r["category"], []).append((r["name"], out / (r["png"] or r["tga"])))
            for cat, items in by_cat.items():
                make_contact(items, out / group_for(cat) / cat / "contact.png",
                             page_size=args.contact_page_size)

    summary = {
        "source": {"hkt": str(hkt), "qpi": str(qpi), "qpk": str(qpk)},
        "hkt_names": len(names),
        "qpk_entries": len(q.entries),
        "extracted": len(rows),
        "png_converted": converted,
        "errors": png_errors,
        "counts_by_group": dict(Counter(r["group"] for r in rows)),
        "counts_by_category": dict(Counter(r["category"] for r in rows)),
        "index": str(index_path),
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
