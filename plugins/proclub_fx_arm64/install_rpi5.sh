#!/usr/bin/env bash
set -euo pipefail

# Build & install Pro Club FX (all 36 Rekordbox-style Beat FX) natively on Raspberry Pi 5 (arm64)
# Usage: bash install_rpi5.sh [mixxx_user_home]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DJ_HOME="${1:-/home/dj}"

if ! dpkg -s lv2-dev >/dev/null 2>&1; then
  echo "[ProClub FX] Installing lv2-dev header package..."
  sudo apt-get update && sudo apt-get install -y lv2-dev g++ make
fi

cd "$SCRIPT_DIR"
make clean
make

echo "[ProClub FX] Installing LV2 bundle to /usr/local/lib/lv2/proclub_fx.lv2/..."
sudo make install

MIXXX_DEFAULTS="$DJ_HOME/.mixxx/effects/defaults"
echo "[ProClub FX] Installing 36 Mixxx default XML presets to $MIXXX_DEFAULTS..."
sudo -u dj mkdir -p "$MIXXX_DEFAULTS" 2>/dev/null || mkdir -p "$MIXXX_DEFAULTS"
cp -f "$SCRIPT_DIR"/defaults/urn-proclub-fx-*.xml "$MIXXX_DEFAULTS/"
if id -u dj >/dev/null 2>&1; then
  sudo chown -R dj:dj "$MIXXX_DEFAULTS"
fi

echo "[ProClub FX] Verifying LV2 discovery (if lv2ls is installed)..."
if command -v lv2ls >/dev/null 2>&1; then
  lv2ls | grep -i "urn:proclub:fx:" | wc -l | xargs -I{} echo "  Detected {} / 36 Pro Club FX LV2 plugins!"
fi
echo "[ProClub FX] Done! Restart Mixxx to load all 36 PC * Beat FX."
