#!/usr/bin/env python3
"""Encode staged WAV sound effects to Sony VAG ADPCM for the PSP build.

Each VAG is written next to its WAV, and the WAV is then removed: the PSP
build looks for .vag before .wav (filefinder.h SOUND_TYPES), so a WAV with a
VAG is never opened. A WAV whose encoding fails stays as the fallback.
sceSasCore plays VAG directly, which keeps the SE cache at ~1/4 of the
decoded PCM size. The staged folder is STAGE_DIR (default dist/YUME_NIKKI).
"""

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOUND = Path(os.environ.get("STAGE_DIR", ROOT / "dist" / "YUME_NIKKI")) / "Sound"
SRC = ROOT / "scripts" / "vagenc.c"
BIN = ROOT / "build" / "vagenc"


def main() -> int:
    if not SOUND.is_dir():
        print(f"No Sound directory at {SOUND}", file=sys.stderr)
        return 0
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("cc")
    if not cc:
        print("No C compiler; skipping VAG SE encoding", file=sys.stderr)
        return 0

    BIN.parent.mkdir(parents=True, exist_ok=True)
    rebuild_encoder = not BIN.exists() or BIN.stat().st_mtime < SRC.stat().st_mtime
    if rebuild_encoder:
        subprocess.run([cc, "-O2", "-o", str(BIN), str(SRC), "-lm"], check=True)

    wavs = [Path(p) for p in glob.glob(str(SOUND / "*"))
            if p.lower().endswith(".wav")]
    count = 0
    for wav in wavs:
        out = wav.with_suffix(".vag")
        if (not rebuild_encoder and out.exists()
                and out.stat().st_mtime >= wav.stat().st_mtime):
            continue
        result = subprocess.run([str(BIN), str(wav), str(out)],
                                capture_output=True, text=True)
        if result.returncode != 0:
            print(f"vagenc failed for {wav.name}: {result.stderr.strip()}",
                  file=sys.stderr)
            continue
        count += 1
    removed = 0
    for wav in wavs:
        if wav.with_suffix(".vag").exists():
            wav.unlink()
            removed += 1
    print(f"VAG SE: {count} encoded, {len(wavs)} WAV sources, "
          f"{len(wavs) - removed} WAV kept (no VAG)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
