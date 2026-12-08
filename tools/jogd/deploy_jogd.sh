#!/bin/sh
# Deploy rpi-dj-jogd to the Pi. Run from the repo root on the PC:  sh tools/jogd/deploy_jogd.sh
# Does NOT change the Mixxx mapping (jogWaveformMode) — that is deployed separately with the controller files.
set -e
PI=${PI:-rpi@192.168.0.159}
D=$(dirname "$0")
scp "$D/rpidj_jogd.py" "$D/rpi-dj-jogd.service" "$D/92-rpi-dj-flx10-hidraw.rules" "$D/jog_art.jpg" "$PI:/tmp/"
ssh "$PI" 'set -e
sudo apt-get install -y -q python3-usb >/dev/null
sudo install -d /opt/rpi-dj/jogd /usr/local/share/rpi-dj
sudo install -m 0644 /tmp/rpidj_jogd.py /opt/rpi-dj/jogd/rpidj_jogd.py
sudo install -m 0644 /tmp/jog_art.jpg /usr/local/share/rpi-dj/jog_art.jpg
sudo install -m 0644 /tmp/92-rpi-dj-flx10-hidraw.rules /etc/udev/rules.d/
sudo install -m 0644 /tmp/rpi-dj-jogd.service /etc/systemd/system/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
sudo systemctl daemon-reload
ls -l /dev/hidraw* || true
echo "deployed; start with: sudo systemctl enable --now rpi-dj-jogd"'
