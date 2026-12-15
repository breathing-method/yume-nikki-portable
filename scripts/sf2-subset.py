#!/usr/bin/env python3
"""Cut a SoundFont 2 down to the presets a set of MIDI files can select.

The browser installer renders Yume Nikki's MIDI BGM with fluidsynth and
FluidR3_GM (MIT licence), but the full soundfont is 141 MB, over GitHub Pages'
file limit. This keeps every preset at the (bank, program) pairs the tracks
use, plus the fallbacks fluidsynth may choose (bank 0 and the drum bank 128 at
the same program, and program 0 of each), with only their instruments and
samples. Sample data is copied unchanged, so fluidsynth renders the same
audio: scripts/sf2-subset.py --check renders every track with both
soundfonts and compares the WAVs byte for byte.

Usage:
  sf2-subset.py SOUNDFONT OUT.sf2 TRACK.mid... [--check]
"""
from __future__ import annotations

import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------- MIDI ----

def midi_programs(data: bytes) -> set[tuple[int, int]]:
    """(bank, program) pairs a Standard MIDI File can select (GS bank select:
    CC0; channel 10 is the drum bank 128, as fluidsynth's default)."""
    if data[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    hlen = struct.unpack(">I", data[4:8])[0]
    pos = 8 + hlen
    used: set[tuple[int, int]] = set()
    for ch in range(16):
        used.add((128 if ch == 9 else 0, 0))
    while pos + 8 <= len(data):
        cid, clen = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + clen]
        pos += 8 + clen
        if cid != b"MTrk":
            continue
        bank = [0] * 16
        i = 0
        status = 0

        def varlen() -> int:
            nonlocal i
            v = 0
            while True:
                b = body[i]
                i += 1
                v = (v << 7) | (b & 0x7F)
                if not b & 0x80:
                    return v

        while i < len(body):
            varlen()
            b = body[i]
            if b & 0x80:
                status = b
                i += 1
            if status == 0xFF:
                i += 1
                n = varlen()
                i += n
                continue
            if status in (0xF0, 0xF7):
                n = varlen()
                i += n
                continue
            kind, ch = status & 0xF0, status & 0x0F
            if kind in (0xC0, 0xD0):
                arg = body[i]
                i += 1
                if kind == 0xC0:
                    used.add((128 if ch == 9 else bank[ch], arg))
            else:
                a, v = body[i], body[i + 1]
                i += 2
                if kind == 0xB0 and a == 0:
                    bank[ch] = v
    return used


# ---------------------------------------------------------------- SF2 -----

def chunks(data: bytes, pos: int, end: int):
    while pos + 8 <= end:
        cid = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        yield cid, pos + 8, size
        pos += 8 + size + (size & 1)


def records(raw: bytes, size: int) -> list[bytes]:
    return [raw[i:i + size] for i in range(0, len(raw), size)]


def subset(sf2: bytes, wanted: set[tuple[int, int]]) -> bytes:
    if sf2[:4] != b"RIFF" or sf2[8:12] != b"sfbk":
        raise ValueError("not a SoundFont 2 file")
    lists: dict[bytes, tuple[int, int]] = {}
    for cid, body, size in chunks(sf2, 12, len(sf2)):
        if cid == b"LIST":
            lists[sf2[body:body + 4]] = (body + 4, body + size)
    info = sf2[lists[b"INFO"][0] - 12:lists[b"INFO"][1]]
    sdta: dict[bytes, bytes] = {}
    for cid, body, size in chunks(sf2, *lists[b"sdta"]):
        sdta[cid] = sf2[body:body + size]
    pd: dict[bytes, bytes] = {}
    for cid, body, size in chunks(sf2, *lists[b"pdta"]):
        pd[cid] = sf2[body:body + size]

    phdr = records(pd[b"phdr"], 38)
    pbag = records(pd[b"pbag"], 4)
    pmod = records(pd[b"pmod"], 10)
    pgen = records(pd[b"pgen"], 4)
    inst = records(pd[b"inst"], 22)
    ibag = records(pd[b"ibag"], 4)
    imod = records(pd[b"imod"], 10)
    igen = records(pd[b"igen"], 4)
    shdr = records(pd[b"shdr"], 46)

    def u16(rec: bytes, off: int) -> int:
        return struct.unpack_from("<H", rec, off)[0]

    # Fallbacks fluidsynth can pick when a (bank, program) is missing.
    want = set(wanted)
    for bank, prog in wanted:
        want |= {(0, prog), (128, prog), (0, 0), (128, 0)}

    keep_presets = [i for i in range(len(phdr) - 1)
                    if (u16(phdr[i], 22), u16(phdr[i], 20)) in want]

    # Instruments the kept presets use (generator 41).
    keep_inst: list[int] = []
    for p in keep_presets:
        for b in range(u16(phdr[p], 24), u16(phdr[p + 1], 24)):
            for g in range(u16(pbag[b], 0), u16(pbag[b + 1], 0)):
                if u16(pgen[g], 0) == 41 and u16(pgen[g], 2) not in keep_inst:
                    keep_inst.append(u16(pgen[g], 2))
    keep_inst.sort()
    inst_map = {old: new for new, old in enumerate(keep_inst)}

    # Samples those instruments use (generator 53), with stereo partners.
    keep_smp: set[int] = set()
    for n in keep_inst:
        for b in range(u16(inst[n], 20), u16(inst[n + 1], 20)):
            for g in range(u16(ibag[b], 0), u16(ibag[b + 1], 0)):
                if u16(igen[g], 0) == 53:
                    keep_smp.add(u16(igen[g], 2))
    for s in list(keep_smp):
        link, kind = struct.unpack_from("<HH", shdr[s], 42)
        if kind & 0x0E and link < len(shdr) - 1:
            keep_smp.add(link)
    smp_list = sorted(keep_smp)
    smp_map = {old: new for new, old in enumerate(smp_list)}

    # Sample data: each sample's range plus the 46 guard points after it.
    smpl = sdta[b"smpl"]
    sm24 = sdta.get(b"sm24")
    new_smpl = bytearray()
    new_sm24 = bytearray()
    new_shdr: list[bytes] = []
    for s in smp_list:
        name = shdr[s][:20]
        start, end, ls, le, rate = struct.unpack_from("<IIIII", shdr[s], 20)
        pitch, corr, link, kind = struct.unpack_from("<BbHH", shdr[s], 40)
        stop = min(end + 46, len(smpl) // 2)
        base = len(new_smpl) // 2
        new_smpl += smpl[start * 2:stop * 2]
        if sm24 is not None:
            new_sm24 += sm24[start:stop]
        shift = base - start
        new_shdr.append(name + struct.pack("<IIIIIBbHH", start + shift, end + shift,
            ls + shift, le + shift, rate, pitch, corr, smp_map.get(link, 0), kind))
    new_shdr.append(shdr[-1])

    # Instruments.
    new_inst, new_ibag, new_imod, new_igen = [], [], [], []
    for n in keep_inst:
        new_inst.append(inst[n][:20] + struct.pack("<H", len(new_ibag)))
        for b in range(u16(inst[n], 20), u16(inst[n + 1], 20)):
            new_ibag.append(struct.pack("<HH", len(new_igen), len(new_imod)))
            new_imod += imod[u16(ibag[b], 2):u16(ibag[b + 1], 2)]
            for g in range(u16(ibag[b], 0), u16(ibag[b + 1], 0)):
                rec = igen[g]
                if u16(rec, 0) == 53:
                    rec = rec[:2] + struct.pack("<H", smp_map[u16(rec, 2)])
                new_igen.append(rec)
    new_inst.append(inst[-1][:20] + struct.pack("<H", len(new_ibag)))
    new_ibag.append(struct.pack("<HH", len(new_igen), len(new_imod)))
    new_imod.append(imod[-1])
    new_igen.append(igen[-1])

    # Presets.
    new_phdr, new_pbag, new_pmod, new_pgen = [], [], [], []
    for p in keep_presets:
        new_phdr.append(phdr[p][:24] + struct.pack("<H", len(new_pbag)) + phdr[p][26:])
        for b in range(u16(phdr[p], 24), u16(phdr[p + 1], 24)):
            new_pbag.append(struct.pack("<HH", len(new_pgen), len(new_pmod)))
            new_pmod += pmod[u16(pbag[b], 2):u16(pbag[b + 1], 2)]
            for g in range(u16(pbag[b], 0), u16(pbag[b + 1], 0)):
                rec = pgen[g]
                if u16(rec, 0) == 41:
                    rec = rec[:2] + struct.pack("<H", inst_map[u16(rec, 2)])
                new_pgen.append(rec)
    new_phdr.append(phdr[-1][:24] + struct.pack("<H", len(new_pbag)) + phdr[-1][26:])
    new_pbag.append(struct.pack("<HH", len(new_pgen), len(new_pmod)))
    new_pmod.append(pmod[-1])
    new_pgen.append(pgen[-1])

    def chunk(cid: bytes, body: bytes) -> bytes:
        return cid + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")

    def lst(kind: bytes, body: bytes) -> bytes:
        return chunk(b"LIST", kind + body)

    sdta_body = chunk(b"smpl", bytes(new_smpl))
    if sm24 is not None:
        sdta_body += chunk(b"sm24", bytes(new_sm24))
    pdta_body = b"".join(chunk(cid, b"".join(recs)) for cid, recs in (
        (b"phdr", new_phdr), (b"pbag", new_pbag), (b"pmod", new_pmod), (b"pgen", new_pgen),
        (b"inst", new_inst), (b"ibag", new_ibag), (b"imod", new_imod), (b"igen", new_igen),
        (b"shdr", new_shdr)))
    body = b"sfbk" + info + lst(b"sdta", sdta_body) + lst(b"pdta", pdta_body)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def render(sf2: Path, mid: Path, out: Path) -> bytes:
    subprocess.run(["fluidsynth", "-ni", "-F", str(out), "-r", "22050", "-g", "1.0",
                    str(sf2), str(mid)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out.read_bytes()


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--check"]
    if len(args) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    src, out, mids = Path(args[0]), Path(args[1]), [Path(a) for a in args[2:]]
    wanted: set[tuple[int, int]] = set()
    for m in mids:
        wanted |= midi_programs(m.read_bytes())
    data = subset(src.read_bytes(), wanted)
    out.write_bytes(data)
    print(f"{out}: {len(data) / 1e6:.1f} MB for {len(mids)} tracks, "
          f"programs {sorted(wanted)}")
    if "--check" in sys.argv:
        bad = 0
        with tempfile.TemporaryDirectory(prefix="sf2-check-") as tmp:
            for m in mids:
                a = render(src, m, Path(tmp) / "full.wav")
                b = render(out, m, Path(tmp) / "subset.wav")
                same = a == b
                bad += not same
                print(f"{'identical' if same else 'DIFFERENT'}  {m.name}")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
