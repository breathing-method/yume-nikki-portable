#!/usr/bin/env bash
# Run the installer in headless Chromium (Ungoogled Chromium flatpak, or
# CHROME=/path/to/chrome) and check its ZIPs against dist/YUME_NIKKI.
#   web/test/run-browser-e2e.sh [OUT_DIR]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$(mktemp -d)}"
mkdir -p "$OUT"
PORT=8765
OUT_DIR="$OUT" timeout 900 python3 "$ROOT/web/test/serve-e2e.py" $PORT &
SERVER=$!
sleep 1
if [ -n "${CHROME:-}" ]; then
	PROFILE="$OUT/profile"
	BROWSER=("$CHROME")
else
	PROFILE="$HOME/.var/app/io.github.ungoogled_software.ungoogled_chromium/cache/yn-e2e-profile"
	BROWSER=(flatpak run io.github.ungoogled_software.ungoogled_chromium)
fi
rm -rf "$PROFILE"; mkdir -p "$PROFILE"
"${BROWSER[@]}" --headless=new --disable-gpu --no-first-run --enable-logging=stderr \
	--user-data-dir="$PROFILE" "http://127.0.0.1:$PORT/test/browser-e2e.html" > "$OUT/browser.log" 2>&1 &
BROWSER_PID=$!
wait $SERVER || true
pkill -f "user-data-dir=$PROFILE" || true
wait $BROWSER_PID 2>/dev/null || true
grep -h "CONSOLE" "$OUT/browser.log" | grep -iv "download the react" || true
[ -f "$OUT/install.zip" ] || { echo "no install.zip"; exit 1; }
python3 "$ROOT/web/test/install-compare.py" "$OUT/install.zip"
unzip -l "$OUT/quick.zip"
