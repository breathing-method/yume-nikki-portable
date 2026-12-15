#!/usr/bin/env bash
# Clone (if needed), patch, and build EasyRPG Player for the PSP.
set -euo pipefail

source "$(dirname "$0")/env.sh"

PLAYER="$PROJECT_ROOT/external/player"
PATCH="$PROJECT_ROOT/patches/easyrpg-psp.patch"
# PSP_TESTKIT=ON builds the test EBOOT (map sweep) into its own build dir
# and dist/YN_TEST/; the game build is unchanged.
if [ "${PSP_TESTKIT:-OFF}" = "ON" ]; then
	BUILD_DIR="${PLAYER_BUILD_DIR:-$PROJECT_ROOT/build/player-test}"
else
	BUILD_DIR="${PLAYER_BUILD_DIR:-$PROJECT_ROOT/build/player}"
fi
if [[ "$BUILD_DIR" != /* ]]; then
	BUILD_DIR="$PROJECT_ROOT/$BUILD_DIR"
fi
PIN="f7dc476f919752f01b6e80424e09d012e8ea844b" # EasyRPG Player 0.8.1

if [ ! -d "$PLAYER/.git" ]; then
	git clone https://github.com/EasyRPG/Player.git "$PLAYER"
	git -C "$PLAYER" checkout "$PIN"
fi

# Apply the cumulative PSP patch once. PSP_AUTOTEST only exists in the M1+
# patch, so it is a reliable marker.
if ! grep -q "PSP_AUTOTEST" "$PLAYER/CMakeLists.txt"; then
	if grep -q "src/platform/psp/ui.cpp" "$PLAYER/CMakeLists.txt"; then
		echo "The existing Player tree has the M0 patch only." >&2
		echo "Reset it before applying the cumulative M1 patch:" >&2
		echo "  git -C \"$PLAYER\" reset --hard $PIN && git -C \"$PLAYER\" clean -fd" >&2
		exit 1
	fi
	git -C "$PLAYER" apply "$PATCH"
fi

# The port version: PORT_VERSION plus the commit it is built from, e.g.
# alpha1-9fa3cd. Shown on the Options screen and in the web installer.
PORT_VERSION_FULL="$(tr -d '[:space:]' < "$PROJECT_ROOT/PORT_VERSION")"
if HASH="$(git -C "$PROJECT_ROOT" rev-parse --short=6 HEAD 2>/dev/null)"; then
	PORT_VERSION_FULL="$PORT_VERSION_FULL-$HASH"
fi

psp-cmake -S "$PLAYER" -B "$BUILD_DIR" -G Ninja \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_C_FLAGS_RELEASE="-Os -DNDEBUG" \
	-DCMAKE_CXX_FLAGS_RELEASE="-Os -DNDEBUG" \
	-DPLAYER_AUDIO_BACKEND="${PLAYER_AUDIO_BACKEND:-psp}" \
	-DPLAYER_ENABLE_FMMIDI=OFF \
	-DPLAYER_WITH_OGGVORBIS="${PLAYER_WITH_OGGVORBIS:-OFF}" \
	-DPLAYER_WITH_MPG123="${PLAYER_WITH_MPG123:-OFF}" \
	-DPLAYER_WITH_LIBSNDFILE="${PLAYER_WITH_LIBSNDFILE:-OFF}" \
	-DPLAYER_WITH_OPUS="${PLAYER_WITH_OPUS:-OFF}" \
	-DPLAYER_WITH_XMP="${PLAYER_WITH_XMP:-OFF}" \
	-DPLAYER_WITH_LHASA=OFF \
	-DPLAYER_WITH_FREETYPE=OFF \
	-DPLAYER_WITH_HARFBUZZ=OFF \
	-DPLAYER_WITH_BAEKMUK=OFF \
	-DPLAYER_WITH_WQY=OFF \
	-DPLAYER_ENABLE_TESTS=OFF \
	-DPLAYER_BUILD_LIBLCF=OFF \
	-DPSP_AUTOTEST="${PSP_AUTOTEST:-OFF}" \
	-DPSP_TESTKIT="${PSP_TESTKIT:-OFF}" \
	-DPSP_AUDIO_METRICS="${PSP_AUDIO_METRICS:-OFF}" \
	-DPSP_DEBUG_FRAME_DUMP=OFF \
	-DPSP_SHOW_FPS="${PSP_SHOW_FPS:-OFF}" \
	-DPSP_MEM_OVERLAY="${PSP_MEM_OVERLAY:-OFF}" \
	-DPSP_GC_SECTIONS="${PSP_GC_SECTIONS:-ON}" \
	-DPSP_ME_PROBE="${PSP_ME_PROBE:-OFF}" \
	-DPSP_ME_PROBE_ATRAC="${PSP_ME_PROBE_ATRAC:-OFF}" \
	-DPSP_PICTURE_16="${PSP_PICTURE_16:-OFF}" \
	-DPSP_PIXEL_16="${PSP_PIXEL_16:-OFF}" \
	-DPSP_ZOOM_CROP="${PSP_ZOOM_CROP:-ON}" \
	-DPSP_REFLOW_UI="${PSP_REFLOW_UI:-ON}" \
	-DPSP_STRETCH="${PSP_STRETCH:-OFF}" \
	-DPSP_BUILD_PRX="${PSP_BUILD_PRX:-OFF}" \
	-DBUILD_PRX="${PSP_BUILD_PRX:-OFF}" \
	-DPSP_MEMSIZE="${PSP_MEMSIZE:-1}" \
	-DPSP_SHELVES="${PSP_SHELVES:-ON}" \
	-DPSP_APP_VER="${PSP_APP_VER:-1.00}" \
	-DPSP_PORT_VERSION="$PORT_VERSION_FULL"

cmake --build "$BUILD_DIR" -j"$(nproc)"
# The version the EBOOT carries, for scripts/make-package.py's manifest.
printf '%s\n' "$PORT_VERSION_FULL" > "$BUILD_DIR/port-version.txt"

if [ -f "$BUILD_DIR/EBOOT.PBP" ] && [ "$BUILD_DIR" = "$PROJECT_ROOT/build/player" ]; then
	cp "$BUILD_DIR/EBOOT.PBP" \
		"$PROJECT_ROOT/dist/YUME_NIKKI/EBOOT.PBP" 2>/dev/null || true
fi
if [ -f "$BUILD_DIR/EBOOT.PBP" ] && [ "$BUILD_DIR" = "$PROJECT_ROOT/build/player-test" ]; then
	mkdir -p "$PROJECT_ROOT/dist/YN_TEST"
	cp "$BUILD_DIR/EBOOT.PBP" "$PROJECT_ROOT/dist/YN_TEST/EBOOT.PBP"
	if [ ! -f "$PROJECT_ROOT/dist/YN_TEST/sweep.ini" ]; then
		cat > "$PROJECT_ROOT/dist/YN_TEST/sweep.ini" <<'INI'
# Map sweep settings (see scripts/lcf-inventory.py for sweep.txt).
# maps: all, or a list/ranges such as 3,10-20,155
maps=all
# scales: any of var, 1x, 2x (comma separated). Variable is the default
# pass: 1x is experimental and 2x is assumed to work.
scales=var
# seconds on each map
dwell=8
# one PNG per map and scale
shots=1
seed=1234
# results go to results/<run>/; a new name starts a new run
run=run1
INI
	fi
fi

echo "Built: $BUILD_DIR/EBOOT.PBP"
