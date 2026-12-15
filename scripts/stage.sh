#!/usr/bin/env bash
# Copy the original Yume Nikki data and the built EBOOT into dist/YUME_NIKKI.
set -euo pipefail

source "$(dirname "$0")/env.sh"

GAME_SRC="${GAME_SRC:-$HOME/.local/share/Steam/steamapps/common/Yume Nikki/yumenikki}"
# STAGE_DIR stages elsewhere (for checks that must not touch dist/).
DEST="${STAGE_DIR:-$PROJECT_ROOT/dist/YUME_NIKKI}"
export STAGE_DIR="$DEST"

if [ ! -f "$GAME_SRC/RPG_RT.ldb" ]; then
	echo "Yume Nikki data not found at: $GAME_SRC" >&2
	echo "Set GAME_SRC to the directory containing RPG_RT.ldb." >&2
	exit 1
fi

mkdir -p "$DEST"

if command -v rsync >/dev/null; then
	rsync -a --delete --exclude 'EBOOT.PBP' "$GAME_SRC/" "$DEST/"
else
	# Portable fallback: copy over the existing tree.
	cp -a "$GAME_SRC/." "$DEST/"
fi

if [ -f "$PROJECT_ROOT/build/player/EBOOT.PBP" ]; then
	cp "$PROJECT_ROOT/build/player/EBOOT.PBP" "$DEST/EBOOT.PBP"
fi

# Debug map conversions (.emu) must never be shipped; the engine prefers them
# over the original .lmu and then fails to parse them.
find "$DEST" -maxdepth 1 -name '*.emu' -delete
# Only the assets the game can load (assets/game-assets.json, made by
# scripts/asset-usage.py): no RPG Maker 2003 stock files or battle assets.
python3 "$PROJECT_ROOT/scripts/prune-assets.py" "$DEST"
# The port's own files: tutorial art, the 480x272 title and splash (rebuilt
# from the game's title image) and the patched console quit hint. See
# assets/port-assets.json and docs/asset-overrides.md.
python3 "$PROJECT_ROOT/scripts/apply-port-assets.py" "$GAME_SRC" "$DEST"

# BGM: every track the game can play, from its WAV, MIDI or MP3 source, as
# 44100 Hz Media Engine MP3 with a loop trailer (sceMp3 requires 44.1 kHz
# unless the ELF declares a newer SDK). The PSP build plays only Music/*.mp3.
if command -v ffmpeg >/dev/null && command -v fluidsynth >/dev/null; then
	python3 "$PROJECT_ROOT/scripts/encode-bgm.py" "$GAME_SRC" "$DEST/Music"
else
	echo "Skipping BGM (ffmpeg/fluidsynth not found); BGM will be silent." >&2
fi

# PSP SFX: encode WAV -> Sony VAG ADPCM so sceSasCore decodes in hardware
# and the SE cache holds 1/4 the RAM of PCM. Each WAV with a VAG is removed.
python3 "$PROJECT_ROOT/scripts/encode-se-vag.py" || echo "VAG SE encoding skipped" >&2

echo "Staged: $DEST"
du -sh "$DEST"
