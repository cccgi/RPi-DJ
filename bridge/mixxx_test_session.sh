#!/bin/bash
# Switch Mixxx between the normal supervised appliance mode and a test session with files on decks 1/2.
#   sudo ./mixxx_test_session.sh stop              pause the supervisor (mixxx_resident.py) and quit Mixxx cleanly
#   sudo ./mixxx_test_session.sh start A.mp3 B.mp3 start Mixxx as dj (same env/args as the supervisor) + files
#   sudo ./mixxx_test_session.sh restore           quit the test Mixxx, resume the supervisor (it relaunches Mixxx)
#   sudo ./mixxx_test_session.sh cfg-enable NAME   enable the RPi-DJ Bridge mapping for controller NAME (Mixxx stopped)
set -euo pipefail
SETTINGS=/var/lib/rpi-dj/profiles/2gb/mixxx
BIN=/usr/bin/mixxx.rpi-dj-patched
# The python process itself, NOT its 'sh -c' parent: stopping only the sh left the supervisor running, it
# relaunched a 2nd Mixxx next to the test one, and two Mixxx on 2 GB froze the Pi (2026-12-08).
SUP=$(pgrep -f "^/usr/bin/python3 /usr/local/libexec/rpi-dj/mixxx_resident.py" | head -1 || true)

quit_mixxx() {
    local pid
    pid=$(pgrep -r R,S,D -f "^$BIN" | head -1 || true)
    [ -z "$pid" ] && return 0
    kill -TERM "$pid"
    # a quit Mixxx stays a zombie while the supervisor is paused (kill -0 still succeeds): check the state
    for _ in $(seq 1 180); do
        st=$(ps -o stat= -p "$pid" 2>/dev/null || true)
        case "$st" in ""|Z*) return 0 ;; esac
        sleep 0.5
    done
    echo "Mixxx did not quit in 90 s" >&2
    return 1
}

case "${1:-}" in
stop)
    [ -n "$SUP" ] || { echo "supervisor not found, refusing" >&2; exit 1; }
    kill -STOP "$SUP"
    quit_mixxx
    sleep 3
    if pgrep -r R,S,D -f "^$BIN" >/dev/null; then echo "a Mixxx is still running, refusing" >&2; exit 1; fi
    echo "stopped (supervisor $SUP paused)"
    ;;
start)
    shift
    if pgrep -r R,S,D -f "^$BIN" >/dev/null; then echo "Mixxx already running; run stop first" >&2; exit 1; fi
    U=1001
    sudo -u dj env -i HOME=/home/dj USER=dj LOGNAME=dj LANG=en_US.UTF-8 PATH=/usr/bin:/bin \
        XDG_RUNTIME_DIR=/run/user/$U WAYLAND_DISPLAY=wayland-1 XDG_SESSION_TYPE=wayland \
        DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus NO_AT_BRIDGE=1 RPI_DJ_SILENT_SOUND=1 \
        setsid "$BIN" --full-screen --settings-path "$SETTINGS" "$@" </dev/null >/tmp/mixxx-test.out 2>&1 &
    sleep 1
    echo "test Mixxx started: $(pgrep -r R,S,D -f "^$BIN" | head -1)"
    ;;
restore)
    quit_mixxx
    if [ -n "$SUP" ]; then
        kill -CONT "$SUP"
        echo "supervisor $SUP resumed; it relaunches Mixxx in ~2 s"
    fi
    ;;
cfg-enable)
    NAME="$2"
    CFG=$SETTINGS/mixxx.cfg
    [ -f "$CFG.bak-mpl" ] || cp -p "$CFG" "$CFG.bak-mpl"
    python3 - "$CFG" "$NAME" <<'EOF'
import sys
path, name = sys.argv[1], sys.argv[2]
lines = open(path, encoding="utf-8").read().split("\n")
def put(section, key, value):
    global lines
    try:
        i = lines.index(f"[{section}]")
    except ValueError:
        lines += ["", f"[{section}]", f"{key} {value}"]
        return
    j = i + 1
    while j < len(lines) and lines[j].strip() and not lines[j].startswith("["):
        if lines[j].split(" ", 1)[0] == key:
            lines[j] = f"{key} {value}"
            return
        j += 1
    lines.insert(j, f"{key} {value}")
put("Controller", name, "1")
put("ControllerPreset", name, "RPi-DJ-Bridge.midi.xml")
open(path, "w", encoding="utf-8").write("\n".join(lines))
print("enabled", name)
EOF
    ;;
*)
    echo "usage: $0 stop|start FILES...|restore|cfg-enable NAME" >&2
    exit 2
    ;;
esac
