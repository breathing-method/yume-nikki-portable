# Yume Nikki: Portable

Port of the original Yume Nikki data (RPG Maker 2003) to the PlayStation Portable. 

**Not affiliated with KIKIYAMA, Playism, or EasyRPG.** Based on a heavily altered version of <a href="https://easyrpg.org/" rel="noopener">EasyRPG's Player</a>. 

<img src="./assets/Picture/UMD3.png" width="400">

## Donations

<b>No donations</b> will ever be accepted for this port, and it is distributed free of charge.

## Installing

The web installer (GitHub Pages) converts a local Steam copy in the browser 
and serves a ZIP with all you need. Copy into `PSP/GAME`.

## Updating

Before updating, always backup your local `SaveXX.lsd` from your PSP's memory stick.

Upload your `port_version.json` from your PSP/GAME folder, and you'll be served
an archive with the updated files needed. Merge this folder into `PSP/GAME/YUME_NIKKI`, replacing old files.

## Controls

Normal gameplay:

| PSP | Action | PC key |
|---|---|---|
| D-pad | Move | Arrows |
| Cross | Confirm / decision | Z / Enter |
| Circle | Cancel / menu | X / Esc |
| R | Use effect action | 1 |
| Select | Secondary effect action | 3 |
| Triangle | Drop the equipped effect (the game allows it only in the Nexus) | 5 |
| Square | Wake up (pinch cheek) | 9 |
| Analog stick | Look ahead (maps shown at 2x only) | |
| L | Lock / unlock the look-ahead | |

There is no fast-forward.

### Look-ahead

Look-ahead is an optional new feature, to alleviate cramped FOV for 2x scale on large maps.

On a map shown at 2x, push the analog stick to slide the view
that way; let go and it eases back. **L** keeps the current look after you let go
of the stick; press **L** again to release. A map change recentres and
releases it. Only the viewport moves.

## Available Options

- **Effect Control** swaps the two effect keys: **R + SELECT** is R = effect
  action, SELECT = secondary; **SELECT + R** is the reverse.
- **Map Scale** picks how maps are shown (see Screen scaling): **Variable**
  (default; 2x for small maps and 1.5x for large), **1x (experimental)** or **2x**.
- **Bilinear Filter** **Sharp** (default) or **None**: Sharp bilinear for
  everything shown at 1.5x.

Circle returns to the left list, saves choices to
`PSP/GAME/YUME_NIKKI/psp_options.ini`, and applies a new Map Scale option at once.

## Layout

```
patches/              EasyRPG Player PSP patch (cumulative)
scripts/              build, stage, autotest, BGM render and run helpers
external/             cloned sources (not committed)
build/                CMake build trees (not committed)
dist/YUME_NIKKI/      the single standard staged EBOOT + game data + encoded audio
tools/bin/            local PPSSPP AppImage (not committed)
assets/               the port's own art and asset recipes (port-assets.json)
web/                  the browser installer (static site; web/test/ for its tests)
PORT_VERSION          the port's release version; builds append -<commit> (EBOOT, installer manifest)
```

The PSP backend is maintained as a patch against upstream EasyRPG Player
`f7dc476` (v0.8.1), not as a long-lived fork.

`patches/easyrpg-psp.patch` is cumulative.

## Prerequisites

- Linux x86_64.
- pspdev toolchain, tested with release `v20261101` (GCC 15.2.0).
  Install or extract it to `~/pspdev`; override with `PSPDEV=/path`.
- CMake ≥ 3.16 and Ninja.
- Git.
- The original game data. The default path is the Steam install:
  `~/.local/share/Steam/steamapps/common/Yume Nikki/yumenikki`.
  Override with `GAME_SRC=/path/to/yumenikki`.
- PPSSPP is optional but recommended for testing. The scripts expect
  `tools/bin/PPSSPP.AppImage`; set `PPSSPP=/path/to/binary` otherwise.

## Build

```bash
source scripts/env.sh

# One-time: inih + liblcf for the PSP, installed into $PSPDEV/psp
bash scripts/build-deps.sh

# Clone/checkout EasyRPG Player, apply the PSP patch, build the EBOOT
bash scripts/build-player.sh

# Copy the original game data + EBOOT into dist/YUME_NIKKI
bash scripts/stage.sh
```

Output: `build/player/EBOOT.PBP` and the single standard folder
`dist/YUME_NIKKI/`. `stage.sh` keeps only the assets the game can load
(`assets/game-assets.json`),
encodes the BGM it plays to MP3 and its sound effects to VAG (requires
`ffmpeg` and `fluidsynth`).
Copy the **whole** `dist/YUME_NIKKI` folder to the PSP; copying only
`EBOOT.PBP` leaves the encoded audio behind.

The PSP build now packages a **plain ELF** (the format used by the known-good
OpenLua EBOOT), sets `MEMSIZE=2` and uses a short `APP_VER=1.00`. This avoids
the XMB "Corrupted Data" format seen with the experimental PRX build. A PRX
variant is available with `PSP_BUILD_PRX=ON`, but the ELF build is the default.
For an on-screen FPS counter, build with
`PSP_SHOW_FPS=ON bash scripts/build-player.sh`.

## Run in PPSSPP/hardware (dev)

Copy `dist/YUME_NIKKI` to PPSSPP's memstick folder (`PSP/GAME/YUME_NIKKI/`)
and launch it from the game list. 

On a real PSP, copy `dist/YUME_NIKKI` to `ms0:/PSP/GAME/YUME_NIKKI/` and launch
the EBOOT from the XMB (custom firmware required).

## Current behavior

| Area | State |
|---|---|
| Engine boot / game detection | Working |
| Title / menus / messages | Working |
| GU presentation (480×272) | Working; Map Scale Variable / 1x / 2x |
| New Game → tutorial → dream world | Working |
| Walking / map transitions | Working |
| Effect keys (R = 1, Select = 3, Triangle = 5) | Working |
| Look-ahead (analog stick, L lock; 2x maps) | Working |
| Frame-rate telemetry (`.../YUME_NIKKI/fps.log`) | Working |
| Audio: WAV SFX | Working via `sceAudio`; 22050 Hz mix, hardware SRC to 44100 |
| Audio: BGM | Pre-rendered 22.05 kHz WAV (FmMidi disabled) |
| MIDI / EasyRPG native synth | Disabled - replaced by WAV overlays |
| Save / `.lsd` | Working |
| Sleep mode (power switch) | Experimental: works on the title and in maps |

Steady-state presentation is ~59.94 fps (16.68 ms).

## Known issues

- Map transitions may cause short hitches while the next map/chipset is loaded.
- BGM requires the rendered 22.05 kHz `Music/*.WAV` overlays (~28 MiB).
- Audio uses `sceAudioSRCChReserve` at 22050 Hz. If the SRC is unavailable the
  code falls back to 44100 and BGM pitch will be high.
- Media Engine `sceMp3` was evaluated but `sceMp3InitResource()` costs about
  1.7 MiB of user RAM, which is not viable with resource constrained devices like 
  the 32 MiB PSP-1000. WAV BGM is used for M2.

## Experimental features

- Sleep mode. The port holds the power switch until a safe
  point between frames, closes its open files, and restores display and audio
  after the wake. No file may stay open on the Memory Stick across a sleep:
  the first write to it after the wake hangs the stick driver. For that reason
  EasyRPG's own `EasyRPG-Player.log` is disabled on PSP (the port's
  `easyrpg.log` has the same lines) and `fps.log` is closed at the first sleep.
- 1x zoom. There are a number of transition glitches and rendering glitches which may
  present themselves.

## Screen scaling

Maps follow the **Map Scale** option (pause menu → Options):

| Map Scale | Maps | Viewport |
|---|---|---|
| Variable (default) | Rooms up to 20×15 tiles at 2×, larger maps at 1.5× | 240×136 or 320×240 |
| 1x (experimental) | Every map at stock 1×, centred with a black border | 320×240 |
| 2x | Every map at 2×, like the bedroom | 240×136 |

Menus, message windows, the title and the tutorial are always at 1.5×.

- On 2× maps pictures go to the 1.5× UI layer with the windows; a picture at
  a map position is placed where RPG_RT's own 320×240 camera would show it.
- On 1× maps pictures stay with the map at 1× (pixel-exact as on PC); only
  windows are drawn at 1.5× over it.
- 1× shows all 240 rows, so large maps draw more than at 1.5×; 2× draws
  less.

Set `PSP_REFLOW_UI=OFF` for the older “fit UI scenes” behavior,
`PSP_ZOOM_CROP=OFF` for integer/fit scaling, or `PSP_STRETCH=ON` for a
distorted full-screen stretch.

## Memory overlay

Every build now draws the newlib heap readout inside the visible band:

```
MEM 2.8M free 0.6M
```

It is sampled every 30 frames (`mallinfo`) and is enabled by default. Disable
it for release with `-DPSP_MEM_OVERLAY=OFF`. `fps.log` still records
`heap_used` / `heap_free` on every 120-frame sample.

