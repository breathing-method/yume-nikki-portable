#!/usr/bin/env python3
"""Add the port's own files to a staged game folder.

Follows assets/port-assets.json:
- copy: port art from assets/ (the tutorial pages);
- rebuild_2x: images rebuilt from the player's own game files (the 480x272
  title and boot splash are regions of Title/00000005.xyz at 2x), so the
  repo and the installer never carry game art;
- patch_xyz: game pictures with a few pixels changed (the console quit hint),
  from a list of the changed pixels only.

The web installer (web/js/port-assets.js) does the same from the same JSON;
keep the two in step.

Usage: apply-port-assets.py GAME_DIR DEST_DIR
GAME_DIR is the original game folder (the source of the rebuilt and patched
files). DEST_DIR is the staged folder written to.
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def find_case_insensitive(base: Path, rel: str) -> Path:
    """The game's file names are not consistently cased."""
    path = base
    for part in Path(rel).parts:
        match = path / part
        if not match.exists() and path.is_dir():
            for entry in path.iterdir():
                if entry.name.lower() == part.lower():
                    match = entry
                    break
        path = match
    if not path.exists():
        raise FileNotFoundError(f"{rel} not found in {base}")
    return path


def decode_xyz(data: bytes) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """RGBA pixels; palette index 0 is transparent."""
    if data[:4] != b"XYZ1":
        raise ValueError("not an XYZ image")
    width, height = struct.unpack("<HH", data[4:8])
    raw = zlib.decompress(data[8:])
    pal = raw[:768]
    idx = raw[768:768 + width * height]
    pixels = [(0, 0, 0, 0) if i == 0 else (pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2], 255)
              for i in idx]
    return width, height, pixels


def encode_xyz(width: int, height: int, pixels: list[tuple[int, int, int, int]]) -> bytes:
    """Index 0 for transparent pixels, then colours in first-use order."""
    palette: dict[tuple[int, int, int], int] = {}
    indices = bytearray(width * height)
    for n, (r, g, b, a) in enumerate(pixels):
        if a == 0:
            continue
        key = (r, g, b)
        if key not in palette:
            if len(palette) >= 255:
                raise ValueError("more than 255 colours")
            palette[key] = len(palette) + 1
        indices[n] = palette[key]
    pal = bytearray(768)
    for (r, g, b), i in palette.items():
        pal[i * 3:i * 3 + 3] = bytes((r, g, b))
    return b"XYZ1" + struct.pack("<HH", width, height) + zlib.compress(bytes(pal) + bytes(indices), 9)


def rebuild_2x(game: Path, spec: dict) -> Image.Image:
    width, height, pixels = decode_xyz(find_case_insensitive(game, spec["src"]).read_bytes())
    x0, y0, x1, y1 = spec["box"]
    ax, ay = spec["at"]
    out_w, out_h = spec["size"]
    clear = tuple(spec["transparent_rgb"])
    out = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    put = out.load()
    for sy in range(y0, y1):
        for sx in range(x0, x1):
            r, g, b, a = pixels[sy * width + sx]
            if a == 0 or (r, g, b) == clear:
                continue
            for dy in (0, 1):
                for dx in (0, 1):
                    put[ax + (sx - x0) * 2 + dx, ay + (sy - y0) * 2 + dy] = (r, g, b, 255)
    return out


def patch_xyz(game: Path, spec: dict) -> bytes:
    width, height, pixels = decode_xyz(find_case_insensitive(game, spec["file"]).read_bytes())
    patch = json.loads((ASSETS / spec["patch"]).read_text())
    if (patch["width"], patch["height"]) != (width, height):
        raise ValueError(f"{spec['file']}: unexpected size {width}x{height}")
    for x, y, r, g, b, a in patch["pixels"]:
        pixels[y * width + x] = (r, g, b, 255) if a else (0, 0, 0, 0)
    return encode_xyz(width, height, pixels)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    game = Path(sys.argv[1])
    dest = Path(sys.argv[2])
    spec = json.loads((ASSETS / "port-assets.json").read_text())

    for rel in spec["copy"]:
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ASSETS / rel, out)
        print(f"port asset: {rel}")
    for item in spec["rebuild_2x"]:
        out = dest / item["out"]
        out.parent.mkdir(parents=True, exist_ok=True)
        rebuild_2x(game, item).save(out, optimize=True)
        print(f"port asset: {item['out']} (rebuilt from {item['src']})")
    for item in spec["patch_xyz"]:
        out = find_case_insensitive(dest, item["file"]) if (dest / item["file"]).exists() \
            else dest / item["file"]
        out.write_bytes(patch_xyz(game, item))
        print(f"port asset: {item['file']} (patched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
