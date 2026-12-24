#!/usr/bin/env python3
"""CLI wrapper for engine/tga_unpack.py (PSV TGA resource unpacker)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
from tga_unpack import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
