// RPi-DJ Bridge (patch-free engine bridge for Mixxx 2.5).
// rpi-dj-core writes SysEx F0 7D <ascii text> F7 to a virtual MIDI port (snd-virmidi). Text = commands joined by ';':
//   S|group|key|value      engine.setValue(group, key, value)
//   G|id|group|key         reply F0 7D "R|id|value" F7
//   E|id|group|key         reply "R|id|1" if the control exists, "R|id|0" if not
//   P|id                   ping, reply "R|id|pong"
//   W|group|key            watch: reply "C|group|key|value" now and on every change (changes are batched and
//                          flushed every 40 ms, last value wins). Watches last until Mixxx restarts; after a
//                          restart init() says "R|0|hello" again so core re-sends its watches.
// Replies go out on the same port. Max 1024 bytes per SysEx (Mixxx MIXXX_SYSEX_BUFFER_LEN).
// This script runs on Mixxx's controller thread (shared with the FLX-10 mapping): keep every handler cheap.
var RPiDJBridge = {};
RPiDJBridge.watched = {};
RPiDJBridge.pending = {};
RPiDJBridge.pendingCount = 0;
RPiDJBridge.timer = 0;

RPiDJBridge.init = function(id, debugging) {
    RPiDJBridge.reply("R|0|hello");
};

RPiDJBridge.shutdown = function() {};

RPiDJBridge.onChange = function(value, group, key) {
    var k = group + "|" + key;
    if (!(k in RPiDJBridge.pending)) {
        RPiDJBridge.pendingCount++;
    }
    RPiDJBridge.pending[k] = value;
    if (RPiDJBridge.timer === 0) {
        RPiDJBridge.timer = engine.beginTimer(40, RPiDJBridge.flush, true);
    }
};

RPiDJBridge.flush = function() {
    RPiDJBridge.timer = 0;
    var out = [];
    for (var k in RPiDJBridge.pending) {
        out.push("C|" + k + "|" + RPiDJBridge.pending[k]);
    }
    RPiDJBridge.pending = {};
    RPiDJBridge.pendingCount = 0;
    RPiDJBridge.sendBatched(out);
};

RPiDJBridge.sendBatched = function(replies) {
    var buf = "";
    for (var r = 0; r < replies.length; r++) {
        if (buf.length + replies[r].length + 1 > 900) {
            RPiDJBridge.reply(buf);
            buf = "";
        }
        buf += (buf ? ";" : "") + replies[r];
    }
    if (buf) {
        RPiDJBridge.reply(buf);
    }
};

RPiDJBridge.reply = function(text) {
    var out = [0xF0, 0x7D];
    for (var i = 0; i < text.length; i++) {
        out.push(text.charCodeAt(i) & 0x7F);
    }
    out.push(0xF7);
    midi.sendSysexMsg(out, out.length);
};

RPiDJBridge.incomingData = function(data, length) {
    var d = (data instanceof ArrayBuffer) ? new Uint8Array(data) : data;
    if (length < 3 || d[0] !== 0xF0 || d[1] !== 0x7D) {
        return;
    }
    var text = "";
    for (var i = 2; i < length && d[i] !== 0xF7; i++) {
        text += String.fromCharCode(d[i]);
    }
    var cmds = text.split(";");
    var replies = [];
    for (var c = 0; c < cmds.length; c++) {
        var f = cmds[c].split("|");
        if (f[0] === "S" && f.length === 4) {
            engine.setValue(f[1], f[2], parseFloat(f[3]));
        } else if (f[0] === "G" && f.length === 4) {
            replies.push("R|" + f[1] + "|" + engine.getValue(f[2], f[3]));
        } else if (f[0] === "E" && f.length === 4) {
            // exists? engine.getValue returns 0 for unknown controls; makeConnection returns nothing for them
            var conn = engine.makeConnection(f[2], f[3], function() {});
            var ok = (conn !== undefined && conn !== null && conn !== false);
            if (ok && conn.disconnect) {
                conn.disconnect();
            }
            replies.push("R|" + f[1] + "|" + (ok ? 1 : 0));
        } else if (f[0] === "P" && f.length === 2) {
            replies.push("R|" + f[1] + "|pong");
        } else if (f[0] === "W" && f.length === 3) {
            var wk = f[1] + "|" + f[2];
            if (!(wk in RPiDJBridge.watched)) {
                var wc = engine.makeConnection(f[1], f[2], RPiDJBridge.onChange);
                RPiDJBridge.watched[wk] = (wc !== undefined && wc !== null && wc !== false);
            }
            if (RPiDJBridge.watched[wk]) {
                replies.push("C|" + wk + "|" + engine.getValue(f[1], f[2]));
            }
        }
    }
    // one reply SysEx per request batch, split if long
    RPiDJBridge.sendBatched(replies);
};
