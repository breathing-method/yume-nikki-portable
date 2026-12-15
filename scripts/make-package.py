#!/usr/bin/env python3
"""Write the files the web installer downloads into web/package/ (git-ignored),
and the same files as build/package.zip, the release asset the GitHub Pages
workflow publishes (.github/workflows/pages.yml):

  EBOOT.PBP        build/player/EBOOT.PBP
  bgm.sf2          FluidR3_GM cut to the presets the BGM MIDIs use
                   (scripts/sf2-subset.py), checked byte-identical when rendered
  assets/...       the port's own files (assets/port-assets.json and what it lists)
  manifest.json    port version, pipeline versions, supported game data, and
                   the size and sha256 of every file above

The installer records port_version, audio_pipeline and game_assets in the
install's port_version.json. An update needs the game folder again only when
audio_pipeline or game_assets changed; otherwise it ships the port's files.

  AUDIO_PIPELINE  bump when anything changes how BGM/SE are converted
                  (encode-bgm.py, vagenc.c, web/js/{midi,mp3,vag,install}.js)
  game_assets     computed: the rebuild_2x/patch_xyz part of port-assets.json and
                  the patch files

Usage: python3 scripts/make-package.py [--skip-check]
Environment: GAME_SRC (the Yume Nikki folder), SOUNDFONT (full FluidR3_GM.sf2).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 2: only the BGM/SE the game can play; MP3-sourced BGM encoded too.
AUDIO_PIPELINE = 2
# Game data versions the EBOOT supports: SHA-256 of RPG_RT.ldb and .lmt.
GAME_NAME = "Yume Nikki 0.10a (Steam)"

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web/package"


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find(folder: Path, name: str) -> Path | None:
    for p in folder.iterdir():
        if p.name.lower() == name.lower():
            return p
    return None


def main() -> int:
    game = Path(os.environ.get("GAME_SRC", str(
        Path.home() / ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki")))
    soundfont = Path(os.environ.get("SOUNDFONT", "/usr/share/soundfonts/FluidR3_GM.sf2"))
    eboot = ROOT / "build/player/EBOOT.PBP"
    # The version the EBOOT was built with (scripts/build-player.sh writes
    # it), so the manifest names what it ships: PORT_VERSION plus the commit.
    built = ROOT / "build/player/port-version.txt"
    if built.exists():
        version = built.read_text().strip()
    else:
        version = (ROOT / "PORT_VERSION").read_text().strip()
        try:
            version += "-" + subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "--short=6", "HEAD"],
                capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            pass
        print(f"warning: {built} missing (rebuild the EBOOT); using {version}", file=sys.stderr)
    for path, what in ((game / "RPG_RT.ldb", "game data (GAME_SRC)"),
                       (soundfont, "FluidR3_GM soundfont (SOUNDFONT)"),
                       (eboot, "the game EBOOT (scripts/build-player.sh)")):
        if not path.exists():
            print(f"missing {what}: {path}", file=sys.stderr)
            return 1

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "assets").mkdir(parents=True)
    shutil.copy2(eboot, OUT / "EBOOT.PBP")

    # The port's own files.
    spec = json.loads((ROOT / "assets/port-assets.json").read_text())
    listed = (["port-assets.json", "game-assets.json"] + spec["copy"]
              + [p["patch"] for p in spec["patch_xyz"]])
    for rel in listed:
        (OUT / "assets" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "assets" / rel, OUT / "assets" / rel)
    h = hashlib.sha256(json.dumps({k: spec[k] for k in ("rebuild_2x", "patch_xyz")},
                                  sort_keys=True).encode())
    for p in spec["patch_xyz"]:
        h.update((ROOT / "assets" / p["patch"]).read_bytes())
    # Which game files ship (scripts/asset-usage.py) is part of the install too.
    h.update((ROOT / "assets/game-assets.json").read_bytes())
    game_assets = h.hexdigest()[:16]

    # Soundfont subset for the MIDI BGM.
    encode = load("encode_bgm", "encode-bgm.py")
    subset = load("sf2_subset", "sf2-subset.py")
    mids = []
    for name in json.loads((ROOT / "assets/game-assets.json").read_text())["folders"]["Music"]:
        src = encode.find_source(game / "Music", name)
        if src and src.suffix.lower() in (".mid", ".midi"):
            mids.append(src)
    wanted: set[tuple[int, int]] = set()
    for m in mids:
        wanted |= subset.midi_programs(m.read_bytes())
    (OUT / "bgm.sf2").write_bytes(subset.subset(soundfont.read_bytes(), wanted))
    if "--skip-check" not in sys.argv:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="yn-sf2-") as tmp:
            for m in mids:
                a = subset.render(soundfont, m, Path(tmp) / "full.wav")
                b = subset.render(OUT / "bgm.sf2", m, Path(tmp) / "subset.wav")
                if a != b:
                    print(f"soundfont subset renders {m.name} differently", file=sys.stderr)
                    return 1
        print(f"soundfont subset: {len(mids)} tracks render identically")

    files = {}
    for path in sorted(OUT.rglob("*")):
        if path.is_file():
            rel = path.relative_to(OUT).as_posix()
            files[rel] = {"size": path.stat().st_size, "sha256": sha256(path)}
    manifest = {
        "port_version": version,
        "audio_pipeline": AUDIO_PIPELINE,
        "game_assets": game_assets,
        "games": [{
            "name": GAME_NAME,
            "RPG_RT.ldb": sha256(find(game, "RPG_RT.ldb")),
            "RPG_RT.lmt": sha256(find(game, "RPG_RT.lmt")),
        }],
        "files": files,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent="\t") + "\n")
    # The release asset the Pages workflow unpacks into the site's package/.
    import zipfile
    release = ROOT / "build/package.zip"
    release.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(release, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(OUT.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(OUT).as_posix())
    total = sum(f["size"] for f in files.values())
    print(f"{release}: for `gh release create v{version} {release.relative_to(ROOT)}`")
    print(f"{OUT}: port {version}, audio_pipeline {AUDIO_PIPELINE}, game_assets {game_assets}, "
          f"{len(files)} files, {total / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
