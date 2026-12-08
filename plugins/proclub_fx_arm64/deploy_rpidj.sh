#!/usr/bin/env bash
# RPi-DJ deploy for Pro Club FX (our ARM64 build). Run ON THE PI as the admin user (sudo), from this folder.
# Builds, runs the test harness (aborts on failure), installs the LV2 bundle root-owned, the 36 Mixxx presets
# and the visible-effects list into OUR profile (not ~/.mixxx). Does NOT restart Mixxx: the caller restarts
# it via the core (op audio_buffer with the current index), which refuses while a deck is playing and
# restores the loaded decks.
set -euo pipefail
cd "$(dirname "$0")"
PROFILE=/var/lib/rpi-dj/profiles/2gb/mixxx
TS=$(date +%Y%m%d-%H%M%S)

make -s clean && make -s
g++ -O2 -std=c++17 -Wall test/fxtest.cpp -o build/fxtest -ldl
nice -n 10 ./build/fxtest build/proclub_fx.lv2/proclub_fx.so | tail -3   # set -e: aborts on FAIL

sudo make -s install                                   # -> /usr/local/lib/lv2/proclub_fx.lv2 (root, 755/644)

sudo -u dj mkdir -p "$PROFILE/effects/defaults"
sudo install -o dj -g dj -m 664 defaults/urn-proclub-fx-*.xml "$PROFILE/effects/defaults/"

if sudo test -f "$PROFILE/effects.xml"; then sudo cp -p "$PROFILE/effects.xml" "$PROFILE/effects.xml.bak-$TS"; fi
sudo install -o dj -g dj -m 644 mixxx/effects.xml "$PROFILE/effects.xml"

echo "installed: $(ls /usr/local/lib/lv2/proclub_fx.lv2 | tr '\n' ' ')"
echo "presets:   $(sudo ls "$PROFILE/effects/defaults" | grep -c proclub)"
echo "restart Mixxx via the core to load them."
