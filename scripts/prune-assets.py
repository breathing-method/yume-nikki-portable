#!/usr/bin/env python3
"""Remove the files Yume Nikki can't load from a staged copy.

    python3 scripts/prune-assets.py DEST

assets/game-assets.json (scripts/asset-usage.py) lists, per asset folder, the
names the game can load. Every other file in those folders is removed: the
RPG Maker 2003 stock assets, battle/vehicle/game over graphics and sounds
(Yume Nikki has none of them), unreferenced pictures, Thumbs.db. Folders left
empty are removed. Music/ is left to scripts/encode-bgm.py, which writes the
MP3s and removes the sources. The web installer applies the same list
(web/js/install.js).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    dest = Path(sys.argv[1])
    keep = json.loads((ROOT / "assets/game-assets.json").read_text())["folders"]
    removed = kept = 0
    for folder in sorted(p for p in dest.iterdir() if p.is_dir()):
        names = next((v for k, v in keep.items() if k.lower() == folder.name.lower()), None)
        if names is None or folder.name.lower() == "music":
            continue
        wanted = {n.lower() for n in names}
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.stem.lower() not in wanted:
                f.unlink()
                removed += 1
            elif f.is_file():
                kept += 1
        if not any(folder.iterdir()):
            folder.rmdir()
    print(f"assets: kept {kept}, removed {removed} the game can't load")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
