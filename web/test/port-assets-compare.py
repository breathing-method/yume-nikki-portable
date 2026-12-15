#!/usr/bin/env python3
"""Compare the installer's port files (OUT_DIR, from port-assets-out.js) with
the staged ones in dist/YUME_NIKKI: identical pixels, and identical bytes for
copied files."""
import os, struct, sys, zlib
from pathlib import Path
from PIL import Image

out = Path(os.environ["OUT_DIR"]); dist = Path(__file__).resolve().parents[2] / "dist/YUME_NIKKI"
def xyz(p):
    d = p.read_bytes(); w, h = struct.unpack("<HH", d[4:8]); raw = zlib.decompress(d[8:])
    pal, idx = raw[:768], raw[768:]
    return [(0, 0, 0, 0) if i == 0 else tuple(pal[i*3:i*3+3]) + (255,) for i in idx]
bad = 0
for f in sorted(out.iterdir()):
    rel = f.name.replace("__", "/"); ref = dist / rel
    if rel.endswith(".xyz"):
        ok = xyz(f) == xyz(ref)
    elif rel.startswith("Title/") and rel.split("/")[1][0].isdigit():
        ok = f.read_bytes() == ref.read_bytes()
    else:
        ok = Image.open(f).convert("RGBA").tobytes() == Image.open(ref).convert("RGBA").tobytes()
    print(("same   " if ok else "DIFFER ") + rel); bad += not ok
sys.exit(1 if bad else 0)
