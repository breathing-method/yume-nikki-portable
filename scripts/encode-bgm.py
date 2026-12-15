#!/usr/bin/env python3
"""Encode the BGM Yume Nikki can play to PSP MP3s in the staged Music folder.

    python3 scripts/encode-bgm.py [GAME_DIR] [DEST_MUSIC]

The PSP build plays only Music/*.mp3 (sceMp3, Media Engine). For every name
in the Music list of assets/game-assets.json (scripts/asset-usage.py), the
source in the game's Music folder is found as EasyRPG would (.wav before
.mid before .mp3, any case):
  .wav             encoded as it is
  .mid / .midi     rendered by fluidsynth: 22050 Hz, gain 1.0, SOUNDFONT
  anything else    (.mp3: seven map BGMs) decoded by ffmpeg to 44100 Hz
then encoded at 44100 Hz, 96 kbit/s CBR, with no ID3 tags (sceMp3 needs the
stream to start with a frame), and a 16-byte "YNLP" trailer:
  struct.pack("<4sIII", b"YNLP", 1, 1105, source_frames)
with the encoder delay and the source length at 44100 Hz, so the PSP loops
exactly. Every other file in DEST_MUSIC is removed. The web installer does
the same (web/js/install.js, mp3.js, midi.js).

Defaults: GAME_DIR from GAME_SRC (the Steam folder), DEST_MUSIC
dist/YUME_NIKKI/Music. Needs ffmpeg; fluidsynth for MIDI sources.

This is a local asset step. Do not redistribute the encoded audio.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BITRATE = "96k"
RATE = 44100
ENCODER_DELAY = 1105
LOOP_MAGIC = b"YNLP"
MUSIC_EXTS = [".opus", ".oga", ".ogg", ".wav", ".mid", ".midi", ".mp3",
              ".mod", ".xm", ".s3m", ".it", ".wma"]


def find_source(music: Path, name: str) -> Path | None:
    files = {p.name.lower(): p for p in music.iterdir() if p.is_file()}
    for ext in MUSIC_EXTS:
        if (name + ext).lower() in files:
            return files[(name + ext).lower()]
    return None


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main() -> int:
    game = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
        "GAME_SRC", Path.home() / ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki"))
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "dist/YUME_NIKKI/Music"
    soundfont = Path(os.environ.get("SOUNDFONT", "/usr/share/soundfonts/FluidR3_GM.sf2"))
    names = json.loads((ROOT / "assets/game-assets.json").read_text())["folders"]["Music"]
    dest.mkdir(parents=True, exist_ok=True)

    outputs = set()
    missing = []
    with tempfile.TemporaryDirectory(prefix="yn-bgm-") as tmp:
        for name in names:
            src = find_source(game / "Music", name)
            if src is None:
                missing.append(name)
                continue
            ext = src.suffix.lower()
            pcm = Path(tmp) / "pcm.wav"
            if ext == ".wav":
                pcm = src
            elif ext in (".mid", ".midi"):
                if not soundfont.exists():
                    print(f"missing soundfont for {src.name}: {soundfont}", file=sys.stderr)
                    return 1
                run(["fluidsynth", "-ni", "-F", str(pcm), "-r", "22050", "-g", "1.0",
                     str(soundfont), str(src)])
            else:
                run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                     "-ar", str(RATE), "-c:a", "pcm_s16le", str(pcm)])
            out = dest / f"{src.stem}.mp3"
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(pcm),
                 "-codec:a", "libmp3lame", "-b:a", BITRATE, "-ar", str(RATE),
                 "-id3v2_version", "0", "-write_id3v1", "0", "-map_metadata", "-1",
                 str(out)])
            with wave.open(str(pcm), "rb") as w:
                frames = int(round(w.getnframes() * RATE / w.getframerate()))
            with out.open("ab") as f:
                f.write(struct.pack("<4sIII", LOOP_MAGIC, 1, ENCODER_DELAY, frames))
            outputs.add(out.name)
            print(f"encoded {src.name} -> {out.name} ({frames} frames)")

    removed = 0
    for p in dest.iterdir():
        if p.is_file() and p.name not in outputs:
            p.unlink()
            removed += 1
    print(f"BGM: {len(outputs)} encoded, {removed} other files removed"
          + (f", no source for {', '.join(missing)} (missing from the game too)" if missing else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
