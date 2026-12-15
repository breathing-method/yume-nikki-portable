#!/usr/bin/env python3
"""Check the installer's ZIP (web/test/install-e2e.js) against a staged copy:
STAGED, default dist/YUME_NIKKI.

- The file lists match.
- Every file but the MP3s is byte-identical. The rebuilt images are checked
  by pixels instead (PNG/zlib encoders differ).
- Each MP3 has the same loop trailer and decoded length. Its error against
  its source WAV is reported next to staging's.

  python3 web/test/install-compare.py OUT.zip
"""
import io, math, os, struct, subprocess, sys, zipfile, zlib
from pathlib import Path

# STAGED: a copy made by scripts/stage.sh (STAGE_DIR=... to keep dist/ as is).
dist = Path(os.environ.get("STAGED", Path(__file__).resolve().parents[2] / "dist/YUME_NIKKI"))
game = Path(os.environ.get("GAME_SRC", Path.home() / ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki"))
z = zipfile.ZipFile(sys.argv[1])
assert z.testzip() is None, "corrupt ZIP"
got = {i.filename[len("YUME_NIKKI/"):]: i for i in z.infolist()}
want = {str(p.relative_to(dist)): p for p in dist.rglob("*") if p.is_file()}
print(f"files: zip {len(got)}, dist {len(want)}")
print("only in zip: ", sorted(set(got) - set(want)))
print("only in dist:", sorted(set(want) - set(got)))

def pixels(name, data):
    if name.lower().endswith(".xyz"):
        w, h = struct.unpack("<HH", data[4:8]); raw = zlib.decompress(data[8:])
        return [(0, 0, 0, 0) if i == 0 else tuple(raw[i*3:i*3+3]) + (255,) for i in raw[768:768 + w*h]]
    from PIL import Image
    return Image.open(io.BytesIO(data)).convert("RGBA").tobytes()

def pcm(data_or_path, skip=False):
    src = ["-i", str(data_or_path)] if isinstance(data_or_path, Path) else ["-i", "-"]
    p = subprocess.run(["ffmpeg", "-v", "error"] + (["-flags2", "+skip_manual"] if skip else []) + src +
                       ["-f", "s16le", "-ac", "1", "-ar", "44100", "-"],
                       input=None if isinstance(data_or_path, Path) else data_or_path,
                       capture_output=True, check=True)
    return struct.unpack("<%dh" % (len(p.stdout) // 2), p.stdout)

def err_db(x, ref):
    n = min(len(x), len(ref)); idx = range(0, n, 5)
    sig = math.sqrt(sum(ref[i] ** 2 for i in idx) / len(idx)) or 1
    e = math.sqrt(sum((x[i] - ref[i]) ** 2 for i in idx) / len(idx))
    return 20 * math.log10(max(e, 1e-3) / sig)

music = {p.stem.lower(): p for p in (game / "Music").iterdir() if p.suffix.lower() == ".wav"}
diff, pix, rows = [], [], []
for rel in sorted(set(got) & set(want)):
    a = z.read(got[rel]); b = want[rel].read_bytes()
    if not rel.lower().endswith(".mp3"):
        if a == b: continue
        if rel.lower().endswith((".png", ".xyz")) and pixels(rel, a) == pixels(rel, b):
            pix.append(rel); continue
        diff.append(rel); continue
    if a[-16:] != b[-16:]:
        diff.append(f"{rel} trailer {struct.unpack('<4sIII', a[-16:])} vs {struct.unpack('<4sIII', b[-16:])}")
        continue
    x = pcm(a[:-16], True); y = pcm(b[:-16], True)
    src = music.get(Path(rel).stem.lower())
    if src is None:
        rows.append((rel, len(x) == len(y), None, None, err_db(x, y))); continue
    # The decoded MP3 starts at the first source sample (skip_manual + the
    # trailer's delay); the source is resampled to 44100 by ffmpeg.
    d = struct.unpack("<4sIII", a[-16:])[2]
    s = pcm(src)
    rows.append((rel, len(x) == len(y), err_db(x[d:], s), err_db(y[d:], s), err_db(x, y)))
print("byte-different, same pixels:", pix)
print("DIFFERENT:", diff)
print("MP3s: same decoded length, then error vs the source WAV: installer / staging (dB), and installer vs staging")
for r in rows:
    flag = "" if r[1] else "  LENGTH DIFFERS"
    if r[2] is None: print(f"  {r[0]:28s}  (MIDI/MP3 source)          vs staging {r[4]:6.1f}{flag}")
    else: print(f"  {r[0]:28s}  {r[2]:6.1f} / {r[3]:6.1f}   vs staging {r[4]:6.1f}{flag}")
wav = [r for r in rows if r[2] is not None]
print(f"WAV-source MP3s: installer mean {sum(r[2] for r in wav)/len(wav):.1f} dB, staging mean {sum(r[3] for r in wav)/len(wav):.1f} dB")
sys.exit(1 if diff or not all(r[1] for r in rows) else 0)
