#!/bin/sh
# Keeps the RPi-DJ touch + HDMI browser UI running inside Sway (exec'd from /etc/rpi-dj/sway.conf).
# The UI is a pure view of rpi-dj-core: killing or crashing it never touches audio.
cd /opt/rpi-dj/ui || exit 1
export QT_QPA_PLATFORM=wayland
while :; do
    start=$(date +%s)
    /usr/bin/python3 -m rpidj_ui >>/tmp/rpidj-ui.log 2>&1
    # crash loop guard: a run shorter than 10 s waits 10 s before the next try
    if [ $(( $(date +%s) - start )) -lt 10 ]; then sleep 10; else sleep 2; fi
done
