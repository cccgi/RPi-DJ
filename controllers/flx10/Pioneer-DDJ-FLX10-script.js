// Pioneer-DDJ-FLX10-script.js
// MIDI mapping for Pioneer DDJ-FLX10
// Mixxx version 2.6
// =============================================================================
// Artist: Lougazi(Sweet Lou)   
// Version: 3.1 (Reorganized)
// =============================================================================
// Supporting: 4 decks, jog wheels, pad modes, mixer controls
// Features: Pad lights, scratch, seek, jog displays
// Uses: Component JS framework
// =============================================================================
//  What's left? 
//  Stems
//  Loop controls,  
//  Some more controls I don't use often, but want to
//  Some Led's to get working
//  More pad modes(not sure how or what modes yet)  
//      Need to see what works bestwith mixxx, and what we want
//  Effects (Mixxx's effects system is different than Rekordbox)
//  Display tinkering(sync_leader, key, yada, yada)
//  And finally the almighty HID mode (we will get there)
//  
//  This version out for Christmas 2025,  full and HID available in the coming 
//      weeks.
//  I will be updating regularily, daily, weekly, as this will be my main 
//      Mixxxing software that I want too use.
//  Enjoy  ;)
//=============================================================================
//
// eslint-disable-next-line no-var
var DDJFLX10 = {};
DDJFLX10.DDJFLX10 = DDJFLX10;
//
// =============================================================================
// ===== USER CONFIGURABLE OPTIONS =====
// =============================================================================
DDJFLX10.USER_CONFIG = {
    // Jog wheel settings
    jogWheelSensitivity: 1.0,
    vinylMode: true,
    
    // Display settings
    ledBrightness: 1,
    enableVuMeters: true,
    enableJogTime: false,
    // 2026-12-08: on again (MIDI path A). The "fuses the LCD" note was from the HID experiment, not plain MIDI.
    // Ch16 jog-display messages are de-duplicated in _outShort so playposition updates cost almost nothing.
    enableJogDisplay: true,
    // Digital Marker (the jog-screen "hands", MIDI list p7: BF 10-13 / 30-33 = 0-359 degrees).
    // "off": MIDI never sends it (default since 2026-12-08). The firmware already spins the hands from rpi-dj-jogd's
    //        HID xx27 clock. The old "track" angle (playposition x 359) snapped them back on every update = the glitch.
    // "platter": 33 1/3 rpm angle (1.8 s per turn) from the elapsed time, consistent with the firmware spin.
    // "track": the old whole-track progress angle (kept for the A/B record only).
    digitalMarker: "off",
    enableJogRingFlash: true,
    // Re-enabled: Mixxx → controller MIDI (LEDs/VU) now relay-paired
    enableMidiOut: true,
    
    // Performance settings
    quickJumpSize: 16, // Beats for quick jump
    jogRingFlashIntervalMs: 300,
    
    // Debug settings
    debugPadInput: false,      // Log pad input events
    debugJogDisplay: false,    // Log jog display updates
    debugMidi: false,          // Log all MIDI messages
    // Log FLX10_TRACK_LOAD / FLX10_POS / FLX10_BPM for flx10_screen_daemon.py
    // 2026-12-08: off -- no screen daemon exists; it only spammed mixxx.log (CPU + SD writes).
    enableHidDaemonIpc: false,
    // Rekordbox keepalive + per-deck init (harmless, keeps the controller in "software connected" state)
    enableRekordboxSysex: true,
    // 2026-12-08: OFF. The "LATE" SysEx (GLOBAL_B/GLOBAL_C/MODE_CONFIG/ENTER_HID) switches the jog screens into
    // HID waveform mode, where they IGNORE the ch16 MIDI readouts -> only the time showed, no BPM/key/marker.
    // HID mode belongs to a future separate waveform process (path B, bench test T13b), never to this script.
    enableHidScreenMode: false,
    // 2026-12-08: jog screens driven by the separate rpi-dj-jogd (HID interface 5, scrolling waveforms).
    // true = Serato-style handshake (ENTER_HID 03 01 + 50 31 keep-alive) and NO ch16 MIDI jog readouts
    // (in HID mode the firmware ignores them; jogd sends time/BPM/key inside xx 27). Overrides enableHidScreenMode.
    jogWaveformMode: true,
    // Re-send every jog readout this often (ms) so the screens recover from any controller-side reset.
    jogRefreshMs: 2000
};
// Mixxx 2.7: midi.sendShortMsg is read-only — do not assign to it.
// Chris: mute short MIDI-OUT for HID/rekordbox SysEx test; SysEx stays on.
DDJFLX10._jogOutCache = {};
DDJFLX10._outShort = function(status, data1, data2) {
    if (DDJFLX10.USER_CONFIG.enableMidiOut === false) {
        return;
    }
    if (status === 0xBF) {             // jog display CCs: send only on change (marker/time follow playposition)
        const k = data1;
        if (DDJFLX10._jogOutCache[k] === data2) {
            return;
        }
        DDJFLX10._jogOutCache[k] = data2;
    }
    midi.sendShortMsg(status, data1, data2);
};
// Jog wheel configuration (per Mixxx manual)
DDJFLX10.JOG_CONFIG = {
    RESOLUTION: 5760,        // Intervals per revolution for scratchEnable
    RPM: 33 + 1/3,           // 33⅓ rpm vinyl speed
    ALPHA: 1.0 / 32,         // Scratch filter (manual default)
    BETA: (1.0 / 32) / 64,   // Scratch acceleration filter
    BEND_SCALE: 0.025,       // Pitch bend sensitivity
    BEND_RESET_MS: 40        // Pitch bend reset timer
};
// =============================================================================
// ===== CONSTANTS & ENUMS =====
// =============================================================================

DDJFLX10.MIDI = {
    // Message types
    NOTE_ON: 0x90,
    NOTE_OFF: 0x80,
    CC: 0xB0,
    
    // Pad MIDI status bytes (Normal/Shifted for 4 decks)
    PAD_STATUS: [0x97, 0x98, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E],
    
    // Jog display (Channel 16)
    JOG_DISPLAY_CC: 0xBF,
    JOG_DISPLAY_NOTE: 0x9F,
    
    // LED states
    LED_OFF: 0x00,
    LED_ON: 0x7F
};

DDJFLX10.DECKS = {
    DECK_1: 1,
    DECK_2: 2,
    DECK_3: 3,
    DECK_4: 4,
    COUNT: 4
};

// =============================================================================
// ===== LOOKUP TABLES & ARRAYS =====
// =============================================================================
// Mixxx ChromaticKey 1-24 → Pioneer Sheet 6 Data2 0x01-0x18
DDJFLX10.PIONEER_KEY_FROM_MIXXX = {
    1: 0x01,  2: 0x03,  3: 0x05,  4: 0x07,  5: 0x09,  6: 0x0B,
    7: 0x0D,  8: 0x0F,  9: 0x11, 10: 0x13, 11: 0x15, 12: 0x17,
    13: 0x08, 14: 0x0A, 15: 0x0C, 16: 0x0E, 17: 0x10, 18: 0x12,
    19: 0x14, 20: 0x16, 21: 0x18, 22: 0x02, 23: 0x04, 24: 0x06
};

// Tempo ranges
DDJFLX10.TEMPO_RANGES = [0.06, 0.10, 0.16, 0.25];

// PadFX beat loop roll sizes (in beats) - Page 1 and Page 2
DDJFLX10.PADFX_SIZES = {
    // Page 1: Short loops (1/32 to 4 beats)
    1: [0.03125, 0.0625, 0.125, 0.25, 0.5, 1, 2, 4],
    // Page 2: Longer loops (1/16 to 32 beats)  
    2: [0.0625, 0.125, 0.25, 0.5, 1, 2, 4, 8]
};

// Beat Jump sizes (in beats) - for potential beat jump mode
DDJFLX10.BEATJUMP_SIZES = {
    1: [1, 2, 4, 8, 16, 32, 64, 128],
    2: [0.25, 0.5, 1, 2, 4, 8, 16, 32]
};

// Pad configuration
DDJFLX10.PAD_CONFIG = {
    MULTIPLIER: 0x08,
    COUNT: 16,          // Total pads (8 per page * 2 pages)
    PER_PAGE: 8
};

// Jog display controls (Channel 16 / CC 0xBF or Note 0x9F)
DDJFLX10.JOG_DISPLAY = {
    // Time display
    TIME_MIN: [0x42, 0x44, 0x46, 0x48],  // Deck 1-4
    TIME_SEC: [0x43, 0x45, 0x47, 0x49],  // Deck 1-4
    
    // Sheet 6 NOTE 0x9F
    MASTER: [0x18, 0x19, 0x1A, 0x1B],    // MASTER (Beat Sync)
    SYNC: [0x1C, 0x1D, 0x1E, 0x1F],      // SYNC (Beat Sync)
    KEYLOCK: [0x20, 0x21, 0x22, 0x23],   // Master tempo
    VISIBILITY: [0x5D, 0x5E, 0x5F, 0x60], // Display/hide jog info

    // Sheet 6 CC 0xBF
    RING: [0x09, 0x0A, 0x0B, 0x0C],      // Jog ring illumination
    CUE_MSB: [0x1C, 0x1D, 0x1E, 0x1F],
    CUE_LSB: [0x3C, 0x3D, 0x3E, 0x3F],

    // Sheet 6 deck-channel CC (Bn, not ch16)
    KEY: 0x49,
    KEY_CHANGE: 0x4A,
    KEY_FORMAT: 0x5B,

    // Jog display data (Sheet 6)
    MARKER_MSB: [0x10, 0x11, 0x12, 0x13], // Digital marker
    MARKER_LSB: [0x30, 0x31, 0x32, 0x33],
    BPM_MSB: [0x14, 0x15, 0x16, 0x17],     // BPM
    BPM_LSB: [0x34, 0x35, 0x36, 0x37],
    SPEED_MSB: [0x18, 0x19, 0x1A, 0x1B],   // Playing speed
    SPEED_LSB: [0x38, 0x39, 0x3A, 0x3B]
};

// Single comprehensive pad mode mapping system
DDJFLX10.PAD_MODES = {
    // Mode definitions
    HOTCUE: 'hotcue',
    BEATLOOP: 'beatloop',
    BEATJUMP: 'beatjump',
    SAMPLER: 'sampler',
    PADFX: 'padfx',
    
    // Mode to index mapping (for LED calculations)
    //  Can be changed
    TO_INDEX: {
        'hotcue': 0,
        'beatloop': 1,
        'beatjump': 2,
        'sampler': 3,
        'padfx': 4
    },
    
    // Index to mode/page mapping (for pad decoding)
    FROM_INDEX: [
        { mode: 'hotcue', page: 1 },  // 0: HotCue Page 1
        { mode: 'hotcue', page: 2 },  // 1: HotCue Page 2
        { mode: 'padfx', page: 1 },   // 2: PadFX Page 1
        { mode: 'padfx', page: 2 }    // 3: PadFX Page 2
    ]
};

// =============================================================================
// ===== GLOBAL STATE VARIABLES =====
// =============================================================================
// Component Containers
DDJFLX10.channelContainers = [];
DDJFLX10.padContainers = [];

// Pad modes per deck
DDJFLX10.padModes = {};

// Jog display state
DDJFLX10.timeModeState = [0x00, 0x00, 0x00, 0x00];

// Per-deck state
DDJFLX10.shiftButtonDown = [false, false, false, false];
DDJFLX10.loopAdjustIn = [false, false, false, false];
DDJFLX10.loopAdjustOut = [false, false, false, false];
DDJFLX10.activeLeftDeck = 1;
DDJFLX10.activeRightDeck = 2;

// Timers
DDJFLX10.timers = {};
DDJFLX10.bendResetTimers = {};
DDJFLX10.jogRingFlashTimers = {};

// VU meters
DDJFLX10.vuMeters = {};

// =============================================================================
// ===== HELPER FUNCTIONS =====
// =============================================================================
// Centralized debug handler
DDJFLX10.debug = function(category, message) {
    switch(category) {
        case 'pad':
            if (DDJFLX10.USER_CONFIG.debugPadInput) {
                console.log('[PAD] ' + message);
            }
            break;
        case 'jog':
            if (DDJFLX10.USER_CONFIG.debugJogDisplay) {
                console.log('[JOG] ' + message);
            }
            break;
        case 'midi':
            if (DDJFLX10.USER_CONFIG.debugMidi) {
                console.log('[MIDI] ' + message);
            }
            break;
        case 'jogmidi':
            if (DDJFLX10.USER_CONFIG.debugMidi || DDJFLX10.USER_CONFIG.debugJogDisplay) {
                console.log('[JOG-MIDI] ' + message);
            }
            break;
    }
};

// Extract deck number from group string
DDJFLX10.deckFromGroup = function(group) {
    let match = group.match(/\[Channel(\d+)\]/);
    return match ? parseInt(match[1]) : null;
};

// Encode pad info to MIDI message for LED output
DDJFLX10.encodePadMidi = function(deck, pad, modePageIndex, on) {
    const status = 0x97 + (deck - 1) * 2;
    const data1 = (modePageIndex * 8) + (pad - 1);
    const data2 = on ? 0x7F : 0x00;
    return { status, data1, data2 };
};

// Helper clamp function
DDJFLX10._clamp = function(value, min, max) {
    return Math.max(min, Math.min(max, value));
};

// Helper function to send MSB/LSB CC messages
DDJFLX10._sendMsbLsbCC = function(deckNum, msbControls, lsbControls, value14bit) {
    const index = deckNum - 1;
    if (index < 0 || index >= DDJFLX10.DECKS.COUNT) {
        return;
    }
    const msb = (value14bit >> 7) & 0x7F;
    const lsb = value14bit & 0x7F;
    
    if (DDJFLX10.USER_CONFIG.debugMidi || DDJFLX10.USER_CONFIG.debugJogDisplay) {
        DDJFLX10.debug('jogmidi', 'Sending jog CC: BF ' + msbControls[index].toString(16).toUpperCase() + ' ' + msb.toString(16) + 
                    ', BF ' + lsbControls[index].toString(16).toUpperCase() + ' ' + lsb.toString(16) + 
                    ' (deck=' + deckNum + ', value=' + value14bit + ')');
    }
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, msbControls[index], msb);
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, lsbControls[index], lsb);
};

// Send degrees as CC
DDJFLX10._sendDegreesCC = function(deckNum, msbControls, lsbControls, degrees) {
    const deg = DDJFLX10._clamp(Math.round(degrees), 0, 359);
    DDJFLX10._sendMsbLsbCC(deckNum, msbControls, lsbControls, deg);
};

// Pulse control helper
DDJFLX10.pulseControl = function(group, control) {
    engine.setValue(group, control, 1);
    engine.beginTimer(20, function() { engine.setValue(group, control, 0); }, true);
};

// =============================================================================
// ===== INPUT HANDLERS =====
// =============================================================================
// Pad input handler. rekordbox's own DDJ-FLX10.midi.csv (docs/research/rekordbox-flx10-re.md) is the authority:
// status 0x97/0x99/0x9B/0x9D = deck 1-4, +1 = with SHIFT; data1 = PAD MODE * 16 + pad index 0..15, where
// pads 9-16 (index 8-15) are the FLX-10's own page 2 (it pages HOT CUE / PAD FX itself and sends other notes).
// Modes: 0 HOT CUE, 1 PAD FX1, 2 BEAT JUMP, 3 SAMPLER, 4 KEYBOARD, 5 PAD FX2, 6 BEAT LOOP, 7 KEY SHIFT.
// Until 2026-12-09 only notes 0x00-0x1F were registered: 6 of the 8 pad modes did nothing.
DDJFLX10.PAD_MODE_NAMES = ['hotcue', 'padfx1', 'beatjump', 'sampler', 'keyboard', 'padfx2', 'beatloop', 'keyshift'];
DDJFLX10.BEATLOOP_PAGES = [[1 / 32, 1 / 16, 1 / 8, 1 / 4, 1 / 2, 1, 2, 4],
                           [1 / 4, 1 / 2, 1, 2, 4, 8, 16, 32],
                           [2, 4, 8, 16, 32, 64, 128, 256]];
DDJFLX10.KEYSHIFT_STEPS = [1, 2, 3, 4, -1, -2, -3, -4];                // KEY SHIFT pads; PAGE > / < = x2 / x3
DDJFLX10.PADFX2_ROLLS = [1 / 6, 1 / 3, 2 / 3, 4 / 3];                  // PAD FX2 pads 5-8: triplet loop rolls
// host-side pages (rekordbox: Parameter1Left/Right.<mode>), per deck
DDJFLX10.padPage = {};
DDJFLX10._padPageDefaults = function() {
    return {jump: 0, bank: 0, kb: 0, loop: 1, shift: 0};               // jump: base 2^jump beats; kb: octave-ish
};
DDJFLX10._pp = function(deck) {
    if (!DDJFLX10.padPage[deck]) {
        DDJFLX10.padPage[deck] = DDJFLX10._padPageDefaults();
    }
    return DDJFLX10.padPage[deck];
};

DDJFLX10.decodePadMidi = function(status, data1, data2) {
    const rel = status - 0x97;
    return {
        deck: Math.floor(rel / 2) + 1,
        shifted: (rel % 2) === 1,
        mode: data1 >> 4,
        idx: data1 & 0x0F,              // 0..15 (8..15 = FLX-10 page 2)
        pad: (data1 & 0x07) + 1,        // 1..8
        pressed: data2 > 0
    };
};

// semitone key set: reset, then step (pitch_up/pitch_down = 1 semitone; robust against pitch_adjust ranges)
DDJFLX10._setKeySemis = function(group, semis) {
    engine.setValue(group, 'reset_key', 1);
    const ctl = semis > 0 ? 'pitch_up' : 'pitch_down';
    for (let i = 0; i < Math.abs(semis); i++) {
        engine.setValue(group, ctl, 1);
    }
};

DDJFLX10._numSamplers = function() {
    return Math.max(0, Math.min(64, engine.getValue('[App]', 'num_samplers') || 8));
};

DDJFLX10.padInputHandler = function(channel, control, value, status) {
    if (DDJFLX10.USER_CONFIG.debugPadInput) {
        DDJFLX10.debug('pad', 'Status: 0x' + status.toString(16).toUpperCase() + ', Data1: 0x' +
                    control.toString(16).toUpperCase() + ', Data2: 0x' + value.toString(16).toUpperCase());
    }
    const p = DDJFLX10.decodePadMidi(status, control, value);
    const group = '[Channel' + p.deck + ']';
    const pp = DDJFLX10._pp(p.deck);
    switch (p.mode) {
    case 0: {                                                      // HOT CUE 1-16; SHIFT = delete
        if (!p.pressed) {
            engine.setValue(group, 'hotcue_' + (p.idx + 1) + '_activate', 0);
            return;
        }
        if (p.shifted) {
            DDJFLX10.pulseControl(group, 'hotcue_' + (p.idx + 1) + '_clear');
        } else {
            engine.setValue(group, 'hotcue_' + (p.idx + 1) + '_activate', 1);
        }
        break;
    }
    case 1: {                                                      // PAD FX1: loop rolls (slots 9-16 = longer)
        const sizes = DDJFLX10.PADFX_SIZES[p.idx < 8 ? 1 : 2];
        engine.setValue(group, 'beatlooproll_' + sizes[p.pad - 1] + '_activate', p.pressed ? 1 : 0);
        break;
    }
    case 2: {                                                      // BEAT JUMP: pairs REV/FWD, 1x 2x 4x 8x the range
        if (!p.pressed) return;
        const size = Math.pow(2, pp.jump + Math.floor((p.pad - 1) / 2));
        engine.setValue(group, 'beatjump_size', size);
        DDJFLX10.pulseControl(group, (p.pad % 2) ? 'beatjump_backward' : 'beatjump_forward');
        break;
    }
    case 3: {                                                      // SAMPLER: slot = bank*8 + pad; SHIFT = stop
        if (!p.pressed) return;
        const n = pp.bank * 8 + p.pad;
        if (n > DDJFLX10._numSamplers()) return;
        const sg = '[Sampler' + n + ']';
        if (p.shifted) {
            engine.setValue(sg, 'stop', 1);
        } else if (engine.getValue(sg, 'track_loaded')) {
            engine.setValue(sg, 'cue_gotoandplay', 1);
        } else {
            engine.setValue(sg, 'LoadSelectedTrack', 1);
        }
        DDJFLX10.refreshModePads(p.deck, 3);
        break;
    }
    case 4: {                                                      // KEYBOARD: play the focused hot cue at a key
        if (!p.pressed) return;
        if (p.shifted) {
            engine.setValue(group, 'reset_key', 1);
            return;
        }
        DDJFLX10._setKeySemis(group, pp.kb * 8 + (p.pad - 1));
        const f = engine.getValue(group, 'hotcue_focus');
        if (f > 0 && engine.getValue(group, 'hotcue_' + f + '_status') > 0) {
            DDJFLX10.pulseControl(group, 'hotcue_' + f + '_gotoandplay');
        } else {
            DDJFLX10.pulseControl(group, 'cue_gotoandplay');
        }
        DDJFLX10.refreshModePads(p.deck, 4);
        break;
    }
    case 5: {                                                      // PAD FX2: brake, spinback, censor, slip reverse,
        const deckNum = p.deck;                                    //          then triplet rolls
        switch (p.pad) {
        case 1: engine.brake(deckNum, p.pressed); break;
        case 2: engine.spinback(deckNum, p.pressed); break;
        case 3: engine.setValue(group, 'reverseroll', p.pressed ? 1 : 0); break;
        case 4: engine.setValue(group, 'slip_enabled', p.pressed ? 1 : 0);
            engine.setValue(group, 'reverse', p.pressed ? 1 : 0); break;
        default: {
            if (p.pressed) {
                DDJFLX10._rollRestore = DDJFLX10._rollRestore || {};
                DDJFLX10._rollRestore[deckNum] = engine.getValue(group, 'beatloop_size');
                engine.setValue(group, 'beatloop_size', DDJFLX10.PADFX2_ROLLS[p.pad - 5]);
                engine.setValue(group, 'beatlooproll_activate', 1);
            } else {
                engine.setValue(group, 'beatlooproll_activate', 0);
                if (DDJFLX10._rollRestore && DDJFLX10._rollRestore[deckNum]) {
                    engine.setValue(group, 'beatloop_size', DDJFLX10._rollRestore[deckNum]);
                }
            }
        }
        }
        break;
    }
    case 6: {                                                      // BEAT LOOP: toggle a loop of the page's size
        if (!p.pressed) return;
        const size = DDJFLX10.BEATLOOP_PAGES[pp.loop][p.pad - 1];
        if (p.shifted) {
            engine.setValue(group, 'reloop_toggle', 1);
        } else {
            engine.setValue(group, 'beatloop_' + size + '_toggle', 1);
        }
        engine.beginTimer(30, function() { DDJFLX10.refreshModePads(p.deck, 6); }, true);
        break;
    }
    case 7: {                                                      // KEY SHIFT: +1..+4 / -1..-4 (x page); SHIFT = reset
        if (!p.pressed) return;
        if (p.shifted) {
            engine.setValue(group, 'reset_key', 1);
        } else {
            DDJFLX10._setKeySemis(group, DDJFLX10.KEYSHIFT_STEPS[p.pad - 1] * (pp.shift + 1));
        }
        DDJFLX10.refreshModePads(p.deck, 7);
        break;
    }
    default:
        break;
    }
};

// PAGE < (9n 24..2B) / PAGE > (9n 2C..33), one note per pad mode. HOT CUE / PAD FX1 / PAD FX2 pages are kept by
// the FLX-10 itself (it sends pad notes 8..15); the others are host-side in rekordbox and here.
DDJFLX10.pageButton = function(channel, control, value, status, group) {
    if (!value) return;
    const deck = DDJFLX10.deckFromGroup(group);
    const mode = (control - 0x24) % 8;
    const dir = control < 0x2C ? -1 : 1;
    const pp = DDJFLX10._pp(deck);
    const clamp = DDJFLX10._clamp;
    switch (mode) {
    case 2: pp.jump = clamp(pp.jump + dir, -3, 3); break;                       // 1/8 .. 8 base beats
    case 3: pp.bank = clamp(pp.bank + dir, 0, Math.max(0, Math.ceil(DDJFLX10._numSamplers() / 8) - 1)); break;
    case 4: pp.kb = clamp(pp.kb + dir, -2, 1); break;                           // -16 .. +15 semitones
    case 6: pp.loop = clamp(pp.loop + dir, 0, DDJFLX10.BEATLOOP_PAGES.length - 1); break;
    case 7: pp.shift = clamp(pp.shift + dir, 0, 2); break;
    default: return;
    }
    DDJFLX10.refreshModePads(deck, mode);
};

// PAD MODE buttons (HOT CUE 9n1B, PAD FX1 1E, BEAT JUMP 20, SAMPLER 22; SHIFT: KEYBOARD 69, PAD FX2 6B,
// BEAT LOOP 6D, KEY SHIFT 6F). The FLX-10 switches modes itself (the pad notes carry the mode); this only
// repaints that mode's pad LEDs.
DDJFLX10.PAD_MODE_NOTES = {0x1B: 0, 0x1E: 1, 0x20: 2, 0x22: 3, 0x69: 4, 0x6B: 5, 0x6D: 6, 0x6F: 7};
// rekordbox csv "Permission flag of PAGE change" (output, per deck): the host allows PAGE < / > per pad mode.
// Order = pad mode 0..7 (HOT CUE 9n21, PAD FX1 6A, BEAT JUMP 6E, SAMPLER 75, KEYBOARD 63, PAD FX2 6C, BEAT LOOP 74,
// KEY SHIFT 76). Sent 7F for every mode at init: all our modes have pages.
DDJFLX10.PAGE_PERMISSION = [0x21, 0x6A, 0x6E, 0x75, 0x63, 0x6C, 0x74, 0x76];
DDJFLX10._sendPagePermissions = function() {
    for (let d = 0; d < DDJFLX10.DECKS.COUNT; d++) {
        DDJFLX10.PAGE_PERMISSION.forEach(function(no) { DDJFLX10._outShort(0x90 + d, no, 0x7F); });
    }
};
DDJFLX10._modeLeds = function(deck, mode) {
    Object.keys(DDJFLX10.PAD_MODE_NOTES).forEach(function(no) {
        DDJFLX10._outShort(0x90 + deck - 1, parseInt(no), DDJFLX10.PAD_MODE_NOTES[no] === mode ? 0x7F : 0);
    });
};
DDJFLX10.padModeButton = function(channel, control, value, status, group) {
    if (!value) return;
    const mode = DDJFLX10.PAD_MODE_NOTES[control];
    if (mode === undefined) return;
    DDJFLX10.padModes[group] = DDJFLX10.PAD_MODE_NAMES[mode];
    DDJFLX10._modeLeds(DDJFLX10.deckFromGroup(group), mode);
    DDJFLX10.refreshModePads(DDJFLX10.deckFromGroup(group), mode);
};

// Pad LEDs of one mode (same status/data1 as the pad). HOT CUE uses updatePadLed (colours).
DDJFLX10.refreshModePads = function(deck, mode) {
    if (!deck || deck > DDJFLX10.DECKS.COUNT) return;
    const group = '[Channel' + deck + ']';
    const status = 0x97 + (deck - 1) * 2;
    const pp = DDJFLX10._pp(deck);
    const ON = DDJFLX10.MIDI.LED_ON;
    const DIM = 0x20;
    if (mode === 0) {
        DDJFLX10.updateAllPadLeds(group);
        return;
    }
    for (let i = 0; i < 16; i++) {
        const pad = (i & 7) + 1;
        let v = DIM;
        if (mode === 3) {
            const sg = '[Sampler' + (pp.bank * 8 + pad) + ']';
            v = engine.getValue(sg, 'play') ? ON : (engine.getValue(sg, 'track_loaded') ? DIM : 0);
        } else if (mode === 6) {
            const size = DDJFLX10.BEATLOOP_PAGES[pp.loop][pad - 1];
            v = (engine.getValue(group, 'loop_enabled') &&
                 Math.abs(engine.getValue(group, 'beatloop_size') - size) < 1e-6) ? ON : DIM;
        }
        DDJFLX10._outShort(status, mode * 16 + i, v);
    }
};
DDJFLX10._padOutputsExtra = function() {
    DDJFLX10._sendPagePermissions();
    for (let d = 1; d <= DDJFLX10.DECKS.COUNT; d++) {
        const group = '[Channel' + d + ']';
        DDJFLX10._modeLeds(d, 0);
        DDJFLX10._outShort(0x90 + d - 1, 0x17, DDJFLX10.vinyl[d - 1] ? 0x7F : 0);
        DDJFLX10._outShort(0x90 + d - 1, 0x39, DDJFLX10.partIsoOn[d - 1] ? 0x7F : 0);
        engine.makeConnection(group, 'stem_count', function() { DDJFLX10._partLeds(d); });
        for (let k = 1; k <= 4; k++) {
            engine.makeConnection('[Channel' + d + '_Stem' + k + ']', 'mute', function() { DDJFLX10._partLeds(d); });
        }
        engine.makeConnection(group, 'loop_enabled', function() { DDJFLX10.refreshModePads(d, 6); });
        engine.makeConnection(group, 'beatloop_size', function() { DDJFLX10.refreshModePads(d, 6); });
    }
    const n = Math.min(DDJFLX10._numSamplers(), 32);
    for (let s = 1; s <= n; s++) {
        const f = function() {
            for (let d = 1; d <= DDJFLX10.DECKS.COUNT; d++) {
                DDJFLX10.refreshModePads(d, 3);
            }
        };
        engine.makeConnection('[Sampler' + s + ']', 'play', f);
        engine.makeConnection('[Sampler' + s + ']', 'track_loaded', f);
    }
};

// ----------------------------------------------------------------------------- deck buttons (rekordbox csv)
DDJFLX10.vinyl = [true, true, true, true];                 // VINYL (SHIFT + SLIP): jog touch scratches or not
DDJFLX10.gridMode = [null, null, null, null];              // 'adjust' (9n79) / 'slide' (9n0A) while the FLX-10 says so
DDJFLX10.vinylMode = function(channel, control, value, status, group) {
    if (!value) return;
    const i = DDJFLX10.deckFromGroup(group) - 1;
    DDJFLX10.vinyl[i] = !DDJFLX10.vinyl[i];
    DDJFLX10._outShort(0x90 + i, 0x17, DDJFLX10.vinyl[i] ? 0x7F : 0);
};
DDJFLX10.vinylState = function(channel, control, value, status, group) {      // "LED State of the Vinyl buttons"
    DDJFLX10.vinyl[DDJFLX10.deckFromGroup(group) - 1] = value > 0;
};
DDJFLX10.gridAdjust = function(channel, control, value, status, group) {
    DDJFLX10.gridMode[DDJFLX10.deckFromGroup(group) - 1] = value > 0 ? 'adjust' : null;
};
DDJFLX10.gridSlide = function(channel, control, value, status, group) {
    DDJFLX10.gridMode[DDJFLX10.deckFromGroup(group) - 1] = value > 0 ? 'slide' : null;
};
DDJFLX10._gridAcc = [0, 0, 0, 0];
DDJFLX10._gridJog = function(deckIdx, group, ticks) {           // returns true when the jog turn was consumed
    const m = DDJFLX10.gridMode[deckIdx];
    if (!m) return false;
    DDJFLX10._gridAcc[deckIdx] += ticks;
    while (Math.abs(DDJFLX10._gridAcc[deckIdx]) >= 8) {
        const up = DDJFLX10._gridAcc[deckIdx] > 0;
        DDJFLX10._gridAcc[deckIdx] -= up ? 8 : -8;
        if (m === 'adjust') {
            DDJFLX10.pulseControl(group, up ? 'beats_adjust_faster' : 'beats_adjust_slower');
        } else {
            DDJFLX10.pulseControl(group, up ? 'beats_translate_later' : 'beats_translate_earlier');
        }
    }
    return true;
};

// CH FADER START (on when the FLX-10's fader start utility is on): 9n66 = fader up -> play, 9n52 = down -> back to cue
DDJFLX10.faderStart = function(channel, control, value, status, group) {
    if (!value) return;
    if (control === 0x66) {
        engine.setValue(group, 'play', 1);
    } else {
        engine.setValue(group, 'cue_gotoandstop', 1);
    }
};

// SHIFT (9n3F) so script-side shift combos can see it
DDJFLX10.shiftButton = function(channel, control, value, status, group) {
    DDJFLX10.shiftButtonDown[DDJFLX10.deckFromGroup(group) - 1] = value > 0;
};

// CH3/CH4 INPUT SELECT switch: 9n55 USB A, 9n56 PHONO/LINE, 9n57 USB B -> PHONO/LINE = Mixxx passthrough
DDJFLX10.inputSelect = function(channel, control, value, status, group) {
    if (!value) return;
    engine.setValue(group, 'passthrough', control === 0x56 ? 1 : 0);
};

// ----------------------------------------------------------------------------- stems (Mixxx 2.6 [ChannelN_StemK])
// Stem order of .stem.mp4 files: 1 drums, 2 bass, 3 other, 4 vocals. ACTIVE PART / PART ISOLATOR parts:
DDJFLX10.PART_STEMS = {drums: [1], vocal: [4], inst: [2, 3]};
DDJFLX10.partIsoOn = [true, true, true, true];             // SHIFT + HEADPHONE CUE (9n39) toggles PART ISOLATOR
DDJFLX10._isoMsb = {};
DDJFLX10.activePart = function(channel, control, value, status, group) {
    if (!value) return;
    const part = {0x0D: 'drums', 0x0E: 'vocal', 0x0F: 'inst'}[control];
    const deck = DDJFLX10.deckFromGroup(group);
    if (!part || engine.getValue(group, 'stem_count') <= 0) return;
    const stems = DDJFLX10.PART_STEMS[part];
    const g0 = '[Channel' + deck + '_Stem' + stems[0] + ']';
    const mute = engine.getValue(g0, 'mute') > 0 ? 0 : 1;
    stems.forEach(function(k) { engine.setValue('[Channel' + deck + '_Stem' + k + ']', 'mute', mute); });
    DDJFLX10._partLeds(deck);
};
// ACTIVE PART LEDs (9n0D drums / 0E vocal / 0F inst): lit = that part is playing (not muted)
DDJFLX10._partLeds = function(deck) {
    const has = engine.getValue('[Channel' + deck + ']', 'stem_count') > 0;
    [['drums', 0x0D], ['vocal', 0x0E], ['inst', 0x0F]].forEach(function(pn) {
        const k = DDJFLX10.PART_STEMS[pn[0]][0];
        const on = has && !(engine.getValue('[Channel' + deck + '_Stem' + k + ']', 'mute') > 0);
        DDJFLX10._outShort(0x90 + deck - 1, pn[1], on ? 0x7F : 0);
    });
};
DDJFLX10.partIsolatorToggle = function(channel, control, value, status, group) {
    if (!value) return;
    const i = DDJFLX10.deckFromGroup(group) - 1;
    DDJFLX10.partIsoOn[i] = !DDJFLX10.partIsoOn[i];
    DDJFLX10._outShort(0x90 + i, 0x39, DDJFLX10.partIsoOn[i] ? 0x7F : 0);
    if (!DDJFLX10.partIsoOn[i]) {
        for (let k = 1; k <= 4; k++) {
            engine.setValue('[Channel' + (i + 1) + '_Stem' + k + ']', 'volume', 1);
        }
    }
};
// knobs Bn08 INST / Bn0C VOCAL / Bn10 DRUMS (+0x20 LSB): left of centre cuts that part to silence, right = full
DDJFLX10.partIsolator = function(channel, control, value, status, group) {
    const deck = DDJFLX10.deckFromGroup(group);
    const msbNo = control >= 0x20 ? control - 0x20 : control;
    const key = deck + ':' + msbNo;
    let v14;
    if (control >= 0x20) {
        v14 = ((DDJFLX10._isoMsb[key] || 0) << 7) | value;
    } else {
        DDJFLX10._isoMsb[key] = value;
        v14 = value << 7;
    }
    if (!DDJFLX10.partIsoOn[deck - 1]) return;
    const x = v14 / 16383;
    const vol = x >= 0.5 ? 1 : Math.pow(x * 2, 2);
    const part = {0x08: 'inst', 0x0C: 'vocal', 0x10: 'drums'}[msbNo];
    if (!part) return;
    DDJFLX10.PART_STEMS[part].forEach(function(k) {
        engine.setValue('[Channel' + deck + '_Stem' + k + ']', 'volume', vol);
    });
};

// SHIFT + ACTIVE PART = PART INSTANT DOUBLES (ch7 notes 0x24.. drums, 0x28.. vocal, 0x2C.. inst; +0..3 = deck 1..4):
// the deck clones the track (position, tempo) of the playing deck on the other side and plays only that part.
DDJFLX10.partInstantDouble = function(channel, control, value, status, group) {
    if (!value) return;
    const part = ['drums', 'vocal', 'inst'][(control - 0x24) >> 2];
    const deck = ((control - 0x24) & 0x03) + 1;
    if (!part) return;
    const layer = DDJFLX10.browserLayer || {left: 1, right: 2};
    const src = (deck % 2) ? layer.right : layer.left;
    const target = '[Channel' + deck + ']';
    engine.setValue(target, 'CloneFromDeck', src);
    engine.beginTimer(700, function() {
        if (engine.getValue(target, 'stem_count') <= 0) return;
        const keep = DDJFLX10.PART_STEMS[part];
        for (let k = 1; k <= 4; k++) {
            engine.setValue('[Channel' + deck + '_Stem' + k + ']', 'mute', keep.indexOf(k) < 0 ? 1 : 0);
        }
    }, true);
};

// ----------------------------------------------------------------------------- mixer / sampler section
DDJFLX10.masterCue = function(channel, control, value, status, group) {      // 9663 (SHIFT 9662)
    if (!value) return;
    const on = engine.getValue('[Master]', 'headMix') > -0.99;
    engine.setValue('[Master]', 'headMix', on ? -1 : 0);
    DDJFLX10._outShort(0x96, 0x63, on ? 0 : DDJFLX10.MIDI.LED_ON);
};
DDJFLX10.samplerCue = function(channel, control, value, status, group) {     // 9669: all samplers to headphones
    if (!value) return;
    const n = DDJFLX10._numSamplers();
    const on = n > 0 && engine.getValue('[Sampler1]', 'pfl') > 0 ? 0 : 1;
    for (let s = 1; s <= n; s++) {
        engine.setValue('[Sampler' + s + ']', 'pfl', on);
    }
    DDJFLX10._outShort(0x96, 0x69, on ? DDJFLX10.MIDI.LED_ON : 0);
};
DDJFLX10._samplerVolMsb = 0;
DDJFLX10.samplerVolume = function(channel, control, value, status, group) {  // B603 / B623
    let v14;
    if (control === 0x23) {
        v14 = (DDJFLX10._samplerVolMsb << 7) | value;
    } else {
        DDJFLX10._samplerVolMsb = value;
        v14 = value << 7;
    }
    const n = DDJFLX10._numSamplers();
    for (let s = 1; s <= n; s++) {
        engine.setValue('[Sampler' + s + ']', 'volume', v14 / 16383);
    }
};

// SOUND COLOR FX: CFX1..6 = SPACE, DUB ECHO, CRUSH, PITCH, NOISE, FILTER (9600..9605, SHIFT 9608..960D), one
// choice for all channels. Core (colorfx.py) loads the chosen effect into [QuickEffectRack1_[ChannelN]_Effect2];
// here the CFX knob (B617..B61A, LSB +0x20) drives FILTER (super1) or that effect's depth (meta = distance from centre).
DDJFLX10.cfx = 6;                                          // 6 = FILTER (default, also when none is lit)
DDJFLX10._cfxMsb = [64, 64, 64, 64];
DDJFLX10.cfxSelect = function(channel, control, value, status, group) {
    if (!value) return;
    const k = (control & 0x07) + 1;                        // 1..6
    DDJFLX10.cfx = (DDJFLX10.cfx === k) ? 6 : k;
    for (let c = 0; c < 6; c++) {
        DDJFLX10._outShort(0x96, c, (c + 1 === DDJFLX10.cfx && DDJFLX10.cfx !== 6) || (c === 5 && DDJFLX10.cfx === 6)
            ? DDJFLX10.MIDI.LED_ON : 0);
    }
    const reapply = function() {                           // each knob's position onto the new target; again
        for (let ch = 1; ch <= 4; ch++) {                  // after core (colorfx.py) has loaded the effect
            DDJFLX10._cfxApply(ch, DDJFLX10._cfxMsb[ch - 1] << 7);
        }
    };
    reapply();
    engine.beginTimer(600, reapply, true);
};
DDJFLX10._cfxApply = function(ch, v14) {
    const x = v14 / 16383;
    const qfx = '[QuickEffectRack1_[Channel' + ch + ']]';
    const slot = '[QuickEffectRack1_[Channel' + ch + ']_Effect2]';
    const parts = Object.keys(DDJFLX10.fxParts).filter(function(k) { return DDJFLX10.fxParts[k]; });
    if (DDJFLX10.cfx === 6 && parts.length && engine.getValue('[Channel' + ch + ']', 'stem_count') > 0) {
        // FX PART SELECT: the filter works on the chosen parts only (Mixxx 2.6 stem quick effect chains)
        engine.setValue(qfx, 'super1', 0.5);
        engine.setValue(slot, 'enabled', 0);
        let sel = [];
        parts.forEach(function(k) { sel = sel.concat(DDJFLX10.PART_STEMS[k]); });
        for (let k = 1; k <= 4; k++) {
            const sq = '[QuickEffectRack1_[Channel' + ch + '_Stem' + k + ']]';
            engine.setValue(sq, 'enabled', 1);
            engine.setValue(sq, 'super1', sel.indexOf(k) >= 0 ? x : 0.5);
        }
    } else if (DDJFLX10.cfx === 6) {
        engine.setValue(qfx, 'super1', x);
        engine.setValue(slot, 'enabled', 0);
        DDJFLX10._stemFxCentre(ch);
    } else {
        engine.setValue(qfx, 'super1', 0.5);
        const depth = Math.min(1, Math.abs(x - 0.5) * 2);
        engine.setValue(slot, 'meta', depth);
        engine.setValue(slot, 'enabled', depth > 0.03 ? 1 : 0);
    }
};
// FX PART SELECT VOCAL / DRUMS / INST (9696 1B/1C/1D, SHIFT 1E/1F/20): which parts SOUND COLOR FX acts on
DDJFLX10.fxParts = {vocal: false, drums: false, inst: false};
DDJFLX10._stemFxCentre = function(ch) {
    if (engine.getValue('[Channel' + ch + ']', 'stem_count') <= 0) return;
    for (let k = 1; k <= 4; k++) {
        engine.setValue('[QuickEffectRack1_[Channel' + ch + '_Stem' + k + ']]', 'super1', 0.5);
    }
};
DDJFLX10.fxPartSelect = function(channel, control, value, status, group) {
    if (!value) return;
    const part = {0x1B: 'vocal', 0x1C: 'drums', 0x1D: 'inst', 0x1E: 'vocal', 0x1F: 'drums', 0x20: 'inst'}[control];
    if (!part) return;
    DDJFLX10.fxParts[part] = !DDJFLX10.fxParts[part];
    DDJFLX10._outShort(0x96, {vocal: 0x1B, drums: 0x1C, inst: 0x1D}[part], DDJFLX10.fxParts[part] ? 0x7F : 0);
    for (let ch = 1; ch <= 4; ch++) {
        DDJFLX10._cfxApply(ch, DDJFLX10._cfxMsb[ch - 1] << 7);
    }
};
DDJFLX10.cfxKnob = function(channel, control, value, status, group) {
    const ch = (control & 0x1F) - 0x16;                    // 0x17..0x1A / 0x37..0x3A -> 1..4
    if (ch < 1 || ch > 4) return;
    let v14;
    if (control >= 0x37) {
        v14 = (DDJFLX10._cfxMsb[ch - 1] << 7) | value;
    } else {
        DDJFLX10._cfxMsb[ch - 1] = value;
        v14 = value << 7;
    }
    DDJFLX10._cfxApply(ch, v14);
};

// Cycle through tempo ranges (Shift + Tempo Reset)
DDJFLX10.cycleTempoRange = function(channel, control, value, status, group) {
    if (value === 0) return; // ignore release
    
    var currRange = engine.getValue(group, "rateRange");
    var idx = 0;
    
    for (var i = 0; i < DDJFLX10.TEMPO_RANGES.length; i++) {
        if (currRange <= DDJFLX10.TEMPO_RANGES[i]) {
            idx = (i + 1) % DDJFLX10.TEMPO_RANGES.length;
            break;
        }
    }
    engine.setValue(group, "rateRange", DDJFLX10.TEMPO_RANGES[idx]);
};

// Jog touch handler - enables/disables scratching
DDJFLX10.jogTouchHandler = function(channel, control, value, status, group) {
    var deckNumber = script.deckFromGroup(group);
    
    if ((status & 0xF0) === 0x90 && value > 0 && DDJFLX10.vinyl[deckNumber - 1]) {  // touch + VINYL on
        // Touch ON - enable scratching
        engine.scratchEnable(deckNumber, 
            DDJFLX10.JOG_CONFIG.RESOLUTION,
            DDJFLX10.JOG_CONFIG.RPM,
            DDJFLX10.JOG_CONFIG.ALPHA,
            DDJFLX10.JOG_CONFIG.BETA,
            true  // ramp: true for smooth speed transition
        );
    } else {
        // Touch OFF - disable scratching
        engine.scratchDisable(deckNumber, true);
    }
};

// Jog wheel rotation handler
DDJFLX10.jogInputHandler = function(channel, control, value, status, group) {
    var deckNumber = script.deckFromGroup(group);
    
    // 2026-12-08: SHIFT + jog turn (CC 0x1F) = jog screen ZOOM, owned by rpi-dj-core (flxinput) -> rpi-dj-jogd.
    // The user doesn't scratch/bend with SHIFT, so Mixxx ignores it here.
    if (control === 0x1F) {
        return;
    }

    // Convert to signed: CW = positive, CCW = negative
    var newValue = value - 64;

    // Beat Jump jog mode (CC 0x29)
    if (control === 0x29) {
        if (newValue === 0) {
            return;
        }
        engine.setValue(group, 'beatjump_size', DDJFLX10.USER_CONFIG.quickJumpSize);
        if (newValue > 0) {
            DDJFLX10.pulseControl(group, 'beatjump_forward');
        } else {
            DDJFLX10.pulseControl(group, 'beatjump_backward');
        }
        return;
    }
    
    // GRID ADJUST / GRID SLIDE held on the FLX-10: the jog edits the beat grid instead
    if (DDJFLX10._gridJog(deckNumber - 1, group, newValue)) {
        return;
    }
    // Register the movement
    if (engine.isScratching(deckNumber)) {
        engine.scratchTick(deckNumber, newValue);  // Scratch!
    } else {
        // Pitch bend
        engine.setValue(group, 'wheel', newValue * DDJFLX10.JOG_CONFIG.BEND_SCALE);

        var timerKey = String(deckNumber);
        if (DDJFLX10.bendResetTimers[timerKey]) {
            engine.stopTimer(DDJFLX10.bendResetTimers[timerKey]);
            DDJFLX10.bendResetTimers[timerKey] = null;
        }
        DDJFLX10.bendResetTimers[timerKey] = engine.beginTimer(
            DDJFLX10.JOG_CONFIG.BEND_RESET_MS,
            function() {
                engine.setValue(group, 'wheel', 0);
                DDJFLX10.bendResetTimers[timerKey] = null;
            },
            true
        );
    }
};

// Beat jump handlers
DDJFLX10.beatjump = function(direction, channel, control, value, status, group) {
    if (!value) {
        return;
    }
    var size = 4;
    if (control === 0x61 || control === 0x62) {
        size = 16;
    } else if (control === 0x70 || control === 0x71) {
        size = 32;
    }
    engine.setValue(group, 'beatjump_size', size);
    DDJFLX10.pulseControl(group, direction === 'forward' ? 'beatjump_forward' : 'beatjump_backward');
};

// Time mode handler (switches between elapsed/remaining)
DDJFLX10.timeModeHandler = function(channel, control, value, status, group) {
    // Control values: 0x00 = elapsed, 0x7F = remaining
    // Data1: 0x14=Deck1, 0x15=Deck2, 0x16=Deck3, 0x17=Deck4
    const deckNum = control - 0x14 + 1; // Convert 0x14-0x17 to 1-4
    
    if (deckNum >= 1 && deckNum <= DDJFLX10.DECKS.COUNT) {
        DDJFLX10.timeModeState[deckNum - 1] = value;
        // Force update time display with new mode
        const deckGroup = '[Channel' + deckNum + ']';
        DDJFLX10.updateJogTime(null, deckGroup, 'playposition');
    }
};

DDJFLX10.beatjumpBackward = function(channel, control, value, status, group) {
    DDJFLX10.beatjump('backward', channel, control, value, status, group);
};

DDJFLX10.beatjumpForward = function(channel, control, value, status, group) {
    DDJFLX10.beatjump('forward', channel, control, value, status, group);
};

// Waveform zoom (applies to all decks)
DDJFLX10.waveformZoom = function(channel, control, value, status, group) {
    var zoomControl = (value === 0x7F) ? "waveform_zoom_up" : "waveform_zoom_down";
    for (var i = 1; i <= DDJFLX10.DECKS.COUNT; i++) {
        engine.setValue("[Channel" + i + "]", zoomControl, 0.125); // 12.5% zoom per step
    }                                                              // needs testing
};

// =============================================================================
// ===== OUTPUT HANDLERS =====
// =============================================================================
// Pad LED update handler
DDJFLX10.updatePadLed = function(value, group, control) {
    let deck = DDJFLX10.deckFromGroup(group);
    if (!deck || deck > DDJFLX10.DECKS.COUNT) return;

    let numMatch = control.match(/_(\d+)_/);
    if (!numMatch) return;
    let num = parseInt(numMatch[1]);
    
    let page = Math.floor((num - 1) / DDJFLX10.PAD_CONFIG.PER_PAGE);
    let localPad = ((num - 1) % DDJFLX10.PAD_CONFIG.PER_PAGE) + 1;

    let colorKey = control.replace('status', 'color');
    let rgb = engine.getValue(group, colorKey) || 0xFFFFFF;
    
    let colorValue = value ? (DDJFLX10.mapColor ? DDJFLX10.mapColor(rgb) : DDJFLX10.MIDI.LED_ON) : DDJFLX10.MIDI.LED_OFF;

    const msg = DDJFLX10.encodePadMidi(deck, localPad, page, colorValue > 0);
    DDJFLX10._outShort(msg.status, msg.data1, colorValue);
};

// Update all pad LEDs for a group
DDJFLX10.updateAllPadLeds = function(group) {
    let mode = DDJFLX10.padModes[group];
    
    for (let p = 0; p < 2; p++) {
        for (let pad = 1; pad <= DDJFLX10.PAD_CONFIG.PER_PAGE; pad++) {
            let num = (p * DDJFLX10.PAD_CONFIG.PER_PAGE) + pad;
            if (mode === 'hotcue') {
                DDJFLX10.updatePadLed(
                    engine.getValue(group, 'hotcue_' + num + '_status'), 
                    group, 
                    'hotcue_' + num + '_status'
                );
            }
        }
    }
};

// Set pad mode
DDJFLX10.setPadMode = function(channel, control, value, status, group, mode) {
    if (value) {
        DDJFLX10.padModes[group] = mode;
        DDJFLX10.updateAllPadLeds(group);
    }
};

// Send pad LED message
DDJFLX10.sendPadLed = function(deck, pad, modePageIndex, colorValue) {
    const msg = DDJFLX10.encodePadMidi(deck, pad, modePageIndex, colorValue > 0);
    DDJFLX10._outShort(msg.status, msg.data1, colorValue);
};

// Jog marker (digital marker): playposition -> degrees
DDJFLX10.track_marker = function(value, group, control) {
    const deckNum = DDJFLX10.deckFromGroup(group);
    const position = engine.getValue(group, 'playposition');
    if (DDJFLX10.USER_CONFIG.debugJogDisplay) {
        DDJFLX10.debug('jog', 'track_marker: deck=' + deckNum + ' position=' + position + ' group=' + group);
    }
    const markerMode = DDJFLX10.USER_CONFIG.digitalMarker || "off";
    if (deckNum === null || isNaN(position) || markerMode === "off") {
        return;
    }
    let degrees = position * 359;
    if (markerMode === "platter") {
        const elapsed = Math.max(0, position) * engine.getValue(group, 'duration');
        degrees = ((elapsed / 1.8) % 1) * 359;
    }
    DDJFLX10._sendDegreesCC(deckNum, DDJFLX10.JOG_DISPLAY.MARKER_MSB, DDJFLX10.JOG_DISPLAY.MARKER_LSB, degrees);
};

// Update jog BPM display (0.0 to 999.9 BPM)
DDJFLX10.track_bpm = function (value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    var index = deckNum - 1;
    var bpm = engine.getValue(group, 'bpm');
    if (isNaN(bpm)) return;
    var bpm10 = Math.round(bpm * 10); // BPM * 10 for precision (0-9999)
    var msb = Math.floor(bpm10 / 128);
    var lsb = bpm10 % 128;
    if (DDJFLX10.USER_CONFIG.debugJogDisplay) {
        DDJFLX10.debug('jog', 'BPM: deck=' + deckNum + ' bpm=' + bpm + ' msb=' + msb + ' lsb=' + lsb);
    }
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.BPM_MSB[index], msb);
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.BPM_LSB[index], lsb);
};

// Update jog playing speed display (-100.0% to +100.0%)
DDJFLX10.track_playing_speed = function (value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    var index = deckNum - 1;
    var rate = engine.getValue(group, 'rate');
    if (isNaN(rate)) return;
    var percent = rate * 100;
    var percent10 = Math.round((percent + 100) * 10);
    var msb = Math.floor(percent10 / 128);
    var lsb = percent10 % 128;
    if (DDJFLX10.USER_CONFIG.debugJogDisplay) {
        DDJFLX10.debug('jog', 'Playing speed: deck=' + deckNum + ' rate=' + rate + ' percent=' + percent + ' msb=' + msb + ' lsb=' + lsb);
    }
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.SPEED_MSB[index], msb);
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.SPEED_LSB[index], lsb);
};

// Update jog time display
DDJFLX10.updateJogTime = function (value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    var index = deckNum - 1;
    var duration = engine.getValue(group, 'duration');
    var position = engine.getValue(group, 'playposition');
    
    if (isNaN(duration) || isNaN(position)) {
        return;
    }
    
    var time;
    if (DDJFLX10.timeModeState[index] === 0x7F) {
        time = (1 - position) * duration;  // Remaining time
    } else {
        time = position * duration;       // Elapsed time
    }
    
    var min = Math.floor(time / 60);
    var sec = Math.floor(time % 60);
    
    // Send time to jog display (Channel 16 CC)
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.TIME_MIN[index], min);
    DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.TIME_SEC[index], sec);
};

// Update jog duration display
DDJFLX10.updateJogDuration = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    var index = deckNum - 1;
    var duration = engine.getValue(group, 'duration');
    
    if (isNaN(duration)) {
        return;
    }
    
    // Duration is always shown as total time
    var min = Math.floor(duration / 60);
    var sec = Math.floor(duration % 60);
};

DDJFLX10._sendJogNote = function(deckNum, data1List, on) {
    var index = deckNum - 1;
    if (index < 0 || index >= DDJFLX10.DECKS.COUNT) {
        return;
    }
    DDJFLX10._outShort(
        DDJFLX10.MIDI.JOG_DISPLAY_NOTE,
        data1List[index],
        on ? DDJFLX10.MIDI.LED_ON : DDJFLX10.MIDI.LED_OFF
    );
};

// Sheet 6: MASTER (Beat Sync) — Mixxx sync_leader
DDJFLX10.track_sync_leader = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    if (deckNum === null) {
        return;
    }
    DDJFLX10._sendJogNote(deckNum, DDJFLX10.JOG_DISPLAY.MASTER, !!value);
};

// Sheet 6: SYNC (Beat Sync) — Mixxx sync_enabled
DDJFLX10.track_sync_enabled = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    if (deckNum === null) {
        return;
    }
    DDJFLX10._sendJogNote(deckNum, DDJFLX10.JOG_DISPLAY.SYNC, !!value);
};

// Sheet 6: Master tempo — Mixxx keylock
DDJFLX10.track_keylock = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    if (deckNum === null) {
        return;
    }
    DDJFLX10._sendJogNote(deckNum, DDJFLX10.JOG_DISPLAY.KEYLOCK, !!value);
};

// Sheet 6: Key — deck CC Bn / 0x49, Data2 0x00-0x18
DDJFLX10.track_key = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    if (deckNum === null) {
        return;
    }
    var mixxxKey = Math.round(engine.getValue(group, 'key'));
    var pioneerKey = DDJFLX10.PIONEER_KEY_FROM_MIXXX[mixxxKey] || 0x00;
    DDJFLX10._outShort(DDJFLX10.MIDI.CC + (deckNum - 1), DDJFLX10.JOG_DISPLAY.KEY, pioneerKey);
};

// Sheet 6: Cue point needle, or hide 7F/7F
DDJFLX10.track_cue_point = function(value, group, control) {
    var deckNum = DDJFLX10.deckFromGroup(group);
    if (deckNum === null) {
        return;
    }
    var cue = engine.getValue(group, 'cue_point');
    var samples = engine.getValue(group, 'track_samples');
    if (cue < 0 || !samples) {
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.CUE_MSB[deckNum - 1], 0x7F);
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.CUE_LSB[deckNum - 1], 0x7F);
        return;
    }
    DDJFLX10._sendDegreesCC(
        deckNum,
        DDJFLX10.JOG_DISPLAY.CUE_MSB,
        DDJFLX10.JOG_DISPLAY.CUE_LSB,
        (cue / samples) * 359
    );
};

// =============================================================================
// ===== BROWSER NAVIGATION (B2: route both Browse rotaries + four-deck loads) =====
// =============================================================================
// Grounded exclusively in evidence/flx10-browser-capture.json (D1 live
// hardware capture) and read-only inspection of the pinned Mixxx
// 2.5.0+dfsg source (src/library/librarycontrol.cpp) on the Pi, 2026-10-01.
//
// [Library],focused_widget's FocusWidget enum order (library_decl.h) is
// None=0, Searchbar=1, Sidebar=2, TracksTable=3, ContextMenu=4, Dialog=5,
// Unknown=6. `focused_widget`'s ControlObject is read/write: a script can
// *set* it and LibraryControl::setLibraryFocus() moves real Qt keyboard
// focus accordingly (librarycontrol.cpp line ~202, connectValueChangeRequest).
// This is what the Back/View handlers below use -- not Mixxx's generic
// MoveFocusForward/MoveFocusBackward (Qt::Key_Tab / Key_Backtab sent to
// whatever currently has focus), because the execution plan explicitly
// warns that a "focus backward" control alone does not implement
// hierarchical Back, and confirmed by reading slotMoveFocusBackward's body:
// it is unconditional Qt widget-focus-chain cycling, not library-tree
// parent navigation.
// 2026-12-08 (standalone UI, phase 5): rpi-dj-core owns browsing. It reads these same Browse/Load/Back/View
// MIDI events from the ALSA sequencer (core/rpidj_core/flxinput.py) and drives OUR browser; Mixxx's library
// selection belongs to core's patch-free loader, so the knob must not move it. false = old Mixxx-library behaviour.
DDJFLX10.EXTERNAL_BROWSER = true;

DDJFLX10.browseRotate = function(channel, control, value, status, group) {
    if (DDJFLX10.EXTERNAL_BROWSER) {
        return;
    }
    engine.setValue('[Library]', 'MoveVertical', value < 64 ? value : value - 128);
};

DDJFLX10.FOCUS = {
    NONE: 0,
    SEARCHBAR: 1,
    SIDEBAR: 2,
    TRACKS_TABLE: 3,
    CONTEXT_MENU: 4,
    DIALOG: 5,
    UNKNOWN: 6
};

// Both physical Browse rotaries are D1-confirmed to send byte-identical
// MIDI (0xB6/0x40, relative 1=CW/127=CCW) -- this is the plan's explicitly
// "acceptable" shared-identity case. The existing direct XML binding of
// this CC to [Library],MoveVertical with <selectknob/> is unchanged by B2
// (already correct, already evidence-backed): both knobs already drive
// Mixxx's one real library selection, with no second/hidden cursor.

// VIEW (0x96/0x7A, D1-confirmed): enter the active tree node's tracks.
// Mixxx's track table already shows whichever source is selected in the
// sidebar regardless of focus, so "entering" a node just means moving
// keyboard focus there -- an absolute focused_widget set, not a relative
// Tab, so it is correct regardless of where focus currently is (including
// nowhere, i.e. the user is on the performance view and has never clicked
// the library or pressed View before).
DDJFLX10.browserView = function(channel, control, value, status, group) {
    if (value === 0 || DDJFLX10.EXTERNAL_BROWSER) {
        return; // note-off; act on press only
    }
    engine.setValue('[Library]', 'focused_widget', DDJFLX10.FOCUS.TRACKS_TABLE);
};

// BACK (0x96/0x65, D1-confirmed): hierarchical state machine implemented at
// the real Mixxx focus-model boundary, per the plan's explicit requirement
// ("implement/test the state machine at the model boundary", not a single
// generic focus-move control).
//   - From the tracks table: return to the SAME node in the tree (we only
//     move focus, never touch sidebar selection) -- "Back from tracks
//     returns focus to the same playlist in the tree."
//   - From the tree (sidebar already focused): send [Library],MoveLeft,
//     which forwards a native Qt Key_Left to the sidebar's QTreeView. Qt's
//     own default tree-view behavior for Key_Left is "collapse this node if
//     expanded, else select its parent" -- which is exactly "Back again
//     moves to parent folder; repeated Back reaches Internal/USB root and
//     then no-ops" with zero custom tree-walking logic of our own, and zero
//     guessing about Mixxx's internal source-tree model.
//   - From anywhere else (Searchbar/ContextMenu/Dialog/Unknown/None -- e.g.
//     the user is on the performance view and this is the very first FLX-10
//     browser event): bring focus into the tree as the safe baseline. This
//     is what makes the Browser interactive from the first valid event
//     without requiring a mouse click or View press first, per the plan's
//     control contract, without ever stealing focus FROM the performance
//     view on its own (it only ever reacts to an explicit Back press).
DDJFLX10.browserBack = function(channel, control, value, status, group) {
    if (value === 0 || DDJFLX10.EXTERNAL_BROWSER) {
        return;
    }
    var focus = engine.getValue('[Library]', 'focused_widget');
    if (focus === DDJFLX10.FOCUS.TRACKS_TABLE) {
        engine.setValue('[Library]', 'focused_widget', DDJFLX10.FOCUS.SIDEBAR);
    } else if (focus === DDJFLX10.FOCUS.SIDEBAR) {
        engine.setValue('[Library]', 'MoveLeft', 1);
    } else {
        engine.setValue('[Library]', 'focused_widget', DDJFLX10.FOCUS.SIDEBAR);
    }
};

// setDeckLayer: validated setter for which physical deck each side's Browse
// knob currently targets for Load. Used by the two toggle handlers below.
DDJFLX10.setDeckLayer = function(side, deck) {
    if (side !== 'left' && side !== 'right') {
        throw new Error('DDJFLX10.setDeckLayer: invalid side ' + side);
    }
    var validDecks = side === 'left' ? [1, 3] : [2, 4];
    if (validDecks.indexOf(deck) === -1) {
        throw new Error('DDJFLX10.setDeckLayer: invalid deck ' + deck + ' for side ' + side);
    }
    DDJFLX10.browserLayer[side] = deck;
};

// DECK-LAYER-SELECTOR buttons, confirmed by a 2026-10-01 isolated live
// capture on the actual hardware (orchestrator-led, FLX-10 awake): each
// side's button is a simple toggle that always emits the SAME note
// identity regardless of direction -- left = channel 2 / note 114 (0x92),
// right = channel 3 / note 114 (0x93), press = Note On vel 127, release =
// Note Off. (The previously-captured "channels 0-3, note 60" activity is a
// separate, unrelated signal: the controller's own LED-state echo of which
// deck is currently active, 0=deck1..3=deck4 -- not a control to bind.)
// These act on press only (the shared value===0 release guard) and flip
// the side's target deck via the already-validated/tested setDeckLayer.
DDJFLX10.leftDeckLayerToggle = function(channel, control, value, status, group) {
    if (value === 0) {
        return;
    }
    DDJFLX10.setDeckLayer('left', DDJFLX10.browserLayer.left === 1 ? 3 : 1);
};

DDJFLX10.rightDeckLayerToggle = function(channel, control, value, status, group) {
    if (value === 0) {
        return;
    }
    DDJFLX10.setDeckLayer('right', DDJFLX10.browserLayer.right === 2 ? 4 : 2);
};

// LOAD (knob press). D1-confirmed: left press = 0x96/0x46, right press =
// 0x96/0x47, at the only layer ever captured (1/2). Routes to the side's
// CURRENT target deck (DDJFLX10.browserLayer), never a layer baked into the
// MIDI binding itself -- this is what lets layer-select buttons (once their
// identity is known) retarget Load without any XML/binding change, and
// matches the plan's "deck selection changes the target, not the
// highlighted track."
DDJFLX10.loadLeft = function(channel, control, value, status, group) {
    if (value === 0 || DDJFLX10.EXTERNAL_BROWSER) {
        return;
    }
    var target = '[Channel' + DDJFLX10.browserLayer.left + ']';
    engine.setValue(target, 'LoadSelectedTrack', 1);
};

DDJFLX10.loadRight = function(channel, control, value, status, group) {
    if (value === 0 || DDJFLX10.EXTERNAL_BROWSER) {
        return;
    }
    var target = '[Channel' + DDJFLX10.browserLayer.right + ']';
    engine.setValue(target, 'LoadSelectedTrack', 1);
};

// =============================================================================
// ===== INITIALIZATION FUNCTIONS =====
// =============================================================================
// Initialize state
DDJFLX10.initState = function() {
    DDJFLX10.padModes = {};
    DDJFLX10.vuMeters = {};
    DDJFLX10.shiftButtonDown = new Array(DDJFLX10.DECKS.COUNT).fill(false);
    DDJFLX10.loopAdjustIn = new Array(DDJFLX10.DECKS.COUNT).fill(false);
    DDJFLX10.loopAdjustOut = new Array(DDJFLX10.DECKS.COUNT).fill(false);

    // B2: which physical deck each Browse-knob side currently loads to.
    // Defaults match the only layer D1 ever confirmed by hardware capture
    // (left=1, right=2). See DDJFLX10.setDeckLayer below for why nothing
    // currently calls this to change it.
    DDJFLX10.browserLayer = {left: 1, right: 2};

    // Initialize pad modes for each channel
    for (let i = 1; i <= DDJFLX10.DECKS.COUNT; i++) {
        const group = `[Channel${i}]`;
        DDJFLX10.padModes[group] = DDJFLX10.PAD_MODES.HOTCUE;
    }
};

// Initialize pad LED outputs and connections
DDJFLX10._initPadOutputs = function() {
    for (let ch = 0; ch < DDJFLX10.DECKS.COUNT; ch++) {
        let group = '[Channel' + (ch + 1) + ']';
        for (let num = 1; num <= DDJFLX10.PAD_CONFIG.COUNT; num++) {
            engine.makeConnection(group, 'hotcue_' + num + '_status', DDJFLX10.updatePadLed);
            engine.makeConnection(group, 'hotcue_' + num + '_color', DDJFLX10.updatePadLed);
        }
    }
};

// Initialize jog display outputs and connections
DDJFLX10._initJogDisplayOutputs = function() {
    if (!DDJFLX10.USER_CONFIG.enableJogDisplay || DDJFLX10.USER_CONFIG.jogWaveformMode) {
        return;
    }

    for (let ch = 0; ch < DDJFLX10.DECKS.COUNT; ch++) {
        let group = '[Channel' + (ch + 1) + ']';
        const deckNum = ch + 1;

        // Ensure jog info is visible (Sheet 6: 9F 5D-60, 0x00 = display)
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_NOTE, DDJFLX10.JOG_DISPLAY.VISIBILITY[ch], 0x00);

        engine.makeConnection(group, 'playposition', DDJFLX10.track_marker);
        engine.makeConnection(group, 'bpm', DDJFLX10.track_bpm);
        engine.makeConnection(group, 'rate', DDJFLX10.track_playing_speed);
        engine.makeConnection(group, 'playposition', DDJFLX10.updateJogTime);
        engine.makeConnection(group, 'duration', DDJFLX10.updateJogDuration);
        engine.makeConnection(group, 'sync_leader', DDJFLX10.track_sync_leader);
        engine.makeConnection(group, 'sync_enabled', DDJFLX10.track_sync_enabled);
        engine.makeConnection(group, 'keylock', DDJFLX10.track_keylock);
        engine.makeConnection(group, 'key', DDJFLX10.track_key);
        engine.makeConnection(group, 'cue_point', DDJFLX10.track_cue_point);

        DDJFLX10.track_marker(null, group, 'playposition');
        DDJFLX10.track_bpm(null, group, 'bpm');
        DDJFLX10.track_playing_speed(null, group, 'rate');
        DDJFLX10.updateJogTime(null, group, 'playposition');
        DDJFLX10.updateJogDuration(null, group, 'duration');
        DDJFLX10.track_sync_leader(engine.getValue(group, 'sync_leader'), group, 'sync_leader');
        DDJFLX10.track_sync_enabled(engine.getValue(group, 'sync_enabled'), group, 'sync_enabled');
        DDJFLX10.track_keylock(engine.getValue(group, 'keylock'), group, 'keylock');
        DDJFLX10.track_key(engine.getValue(group, 'key'), group, 'key');
        DDJFLX10.track_cue_point(engine.getValue(group, 'cue_point'), group, 'cue_point');
    }
    DDJFLX10.jogRefreshTimer = engine.beginTimer(DDJFLX10.USER_CONFIG.jogRefreshMs, DDJFLX10._jogRefreshAll, false);
};

// Full re-send of every jog readout (bypasses the change-only cache). ~60 short messages per call.
DDJFLX10._jogRefreshAll = function() {
    DDJFLX10._jogOutCache = {};
    for (let ch = 0; ch < DDJFLX10.DECKS.COUNT; ch++) {
        const group = '[Channel' + (ch + 1) + ']';
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_NOTE, DDJFLX10.JOG_DISPLAY.VISIBILITY[ch], 0x00);
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_NOTE, 0x14 + ch, DDJFLX10.timeModeState[ch]);
        DDJFLX10.track_marker(null, group, 'playposition');
        DDJFLX10.track_bpm(null, group, 'bpm');
        DDJFLX10.track_playing_speed(null, group, 'rate');
        DDJFLX10.updateJogTime(null, group, 'playposition');
        DDJFLX10.track_sync_leader(engine.getValue(group, 'sync_leader'), group, 'sync_leader');
        DDJFLX10.track_sync_enabled(engine.getValue(group, 'sync_enabled'), group, 'sync_enabled');
        DDJFLX10.track_keylock(engine.getValue(group, 'keylock'), group, 'keylock');
        DDJFLX10.track_key(engine.getValue(group, 'key'), group, 'key');
        DDJFLX10.track_cue_point(engine.getValue(group, 'cue_point'), group, 'cue_point');
    }
};

// Initialize VU meter outputs and connections
DDJFLX10._initVuMeterOutputs = function() {
    if (!DDJFLX10.USER_CONFIG.enableVuMeters) {
        return;
    }
    
    for (let ch = 1; ch <= DDJFLX10.DECKS.COUNT; ch++) {
        let vuOptions = { 
            group: '[Channel' + ch + ']',
            outKey: 'vu_meter',
            output: function(value) {
                let level = Math.round(value * 127);  
                let status = DDJFLX10.MIDI.CC + (this.channelIndex || ch - 1);  
                DDJFLX10._outShort(status, 0x02, level); 
            }
        };
        
        // Fix closure issue by storing channel index
        vuOptions.channelIndex = ch - 1;
        
        // Direct engine connection (no Components JS)
        const channelIndex = vuOptions.channelIndex;
        DDJFLX10.vuMeters[ch] = engine.makeConnection(
            vuOptions.group,
            vuOptions.outKey,
            function(value) {
                DDJFLX10._outShort(DDJFLX10.MIDI.CC + channelIndex, 0x02, Math.round(value * 127));
            }
        );
    }
};

// HID daemon IPC — emits deck state as private SysEx (F0 7D ...) to the relay
// daemon. No log tailing: the daemon reads it off the MIDI wire. (see _ipc* below)
DDJFLX10._initHidDaemonIpc = function() {
    if (!DDJFLX10.USER_CONFIG.enableHidDaemonIpc) {
        return;
    }
    DDJFLX10._lastLoggedDuration = {1: 0, 2: 0, 3: 0, 4: 0};
    DDJFLX10._lastLoggedPos = {1: -1, 2: -1, 3: -1, 4: -1};
    DDJFLX10._lastLoggedBpm = {1: 0, 2: 0, 3: 0, 4: 0};

    DDJFLX10._logTrackLoadDeferred = function(deck) {
        var group = '[Channel' + deck + ']';
        var dur = engine.getValue(group, 'duration');
        var samples = engine.getValue(group, 'track_samples');
        var fbpm = engine.getValue(group, 'file_bpm');
        if (dur > 0 && samples > 0) {
            DDJFLX10._ipcTrackLoad(deck, samples, fbpm, dur);
            var rateRatio = engine.getValue(group, 'rate_ratio');
            var liveBpm = fbpm * rateRatio;
            var rounded = Math.round(liveBpm * 10) / 10;
            DDJFLX10._lastLoggedBpm[deck] = rounded;
            DDJFLX10._ipcBpm(deck, rounded);
        }
    };

    for (var d = 1; d <= DDJFLX10.DECKS.COUNT; d++) {
        (function(deck) {
            engine.makeConnection('[Channel' + deck + ']', 'duration', function(value) {
                if (value > 0 && value !== DDJFLX10._lastLoggedDuration[deck]) {
                    DDJFLX10._lastLoggedDuration[deck] = value;
                    engine.beginTimer(300, function() {
                        DDJFLX10._logTrackLoadDeferred(deck);
                    }, true);
                }
            });
        })(d);
    }

    DDJFLX10.hidIpcTimer = engine.beginTimer(100, function() {
        for (var dd = 1; dd <= DDJFLX10.DECKS.COUNT; dd++) {
            var grp = '[Channel' + dd + ']';
            var dur = engine.getValue(grp, 'duration');
            if (dur <= 0) {
                continue;
            }
            var pos = engine.getValue(grp, 'playposition');
            var posRounded = Math.round(pos * 10000) / 10000;
            if (posRounded !== DDJFLX10._lastLoggedPos[dd]) {
                DDJFLX10._lastLoggedPos[dd] = posRounded;
                DDJFLX10._ipcPos(dd, pos);
            }
            var fbpm = engine.getValue(grp, 'file_bpm');
            var rateRatio = engine.getValue(grp, 'rate_ratio');
            var liveBpm = fbpm * rateRatio;
            var rounded = Math.round(liveBpm * 10) / 10;
            if (rounded !== DDJFLX10._lastLoggedBpm[dd]) {
                DDJFLX10._lastLoggedBpm[dd] = rounded;
                DDJFLX10._ipcBpm(dd, rounded);
            }
        }
    }, false);
};

// Rekordbox-mode SysEx (Veezuhz capture). Puts jog firmware in waveform mode.
// Serato handshake does not.
DDJFLX10._SYSEX_RKBOX_KEEPALIVE = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01, 0x00, 0x50, 0x00, 0xF7
];
DDJFLX10._SYSEX_ENTER_HID = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01, 0x00, 0x03, 0x01, 0xF7
];
DDJFLX10._SYSEX_SERATO_KEEPALIVE = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01, 0x00, 0x50, 0x31, 0xF7
];
DDJFLX10._SYSEX_RKBOX_DECK_INIT = {
    1: [0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
        0x00, 0x11, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0xF7],
    2: [0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
        0x00, 0x12, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0xF7],
    3: [0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
        0x00, 0x13, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0xF7],
    4: [0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
        0x00, 0x14, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0xF7]
};
DDJFLX10._SYSEX_GLOBAL_B = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
    0x00, 0x0B, 0x31, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF7
];
DDJFLX10._SYSEX_RKBOX_GLOBAL_C = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
    0x00, 0x00, 0x0C, 0x00, 0x00, 0x02, 0x0E, 0x0E, 0x00, 0x00, 0x00, 0xF7
];
DDJFLX10._SYSEX_RKBOX_MODE_CONFIG = [
    0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01,
    0x00, 0x00, 0x0A, 0x00, 0x28, 0x00, 0x26, 0x00,
    0x18, 0x3D, 0x3A, 0x05, 0x64, 0x50, 0x2A, 0x54,
    0x40, 0x14, 0x1A, 0x04, 0x69, 0x13,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF7
];

DDJFLX10._sendSysex = function(bytes) {
    midi.sendSysexMsg(bytes, bytes.length);
};

// ---- Private IPC SysEx -> flx10_relay_daemon (replaces log-tailing) --------
// The daemon owns the FLX10 via libusb and sits in the MIDI relay path, so it
// reads these off the wire. 0x7D = the reserved "private/educational" SysEx ID,
// so it never collides with real Pioneer commands or the mapping spreadsheet.
// The daemon CONSUMES F0 7D ... (does not forward it to the controller).
// Values are 7-bit packed (MIDI data bytes are 0..127), big-endian groups.
//   type 0x01 track load : deck, samples(4x7), file_bpm*100(3x7), dur_ms(3x7)
//   type 0x02 position   : deck, pos*1e6(3x7)
//   type 0x03 bpm        : deck, live_bpm*100(3x7)
DDJFLX10._IPC_ID = 0x7D;
DDJFLX10._pack7 = function(value, nbytes) {
    var out = [];
    value = Math.round(value);
    if (value < 0) { value = 0; }
    for (var i = nbytes - 1; i >= 0; i--) {
        out.push((Math.floor(value / Math.pow(128, i))) & 0x7F);
    }
    return out;
};
DDJFLX10._ipcTrackLoad = function(deck, samples, fileBpm, durationSec) {
    var msg = [0xF0, DDJFLX10._IPC_ID, 0x01, deck & 0x7F]
        .concat(DDJFLX10._pack7(samples, 4))
        .concat(DDJFLX10._pack7(fileBpm * 100, 3))
        .concat(DDJFLX10._pack7(durationSec * 1000, 3));
    msg.push(0xF7);
    DDJFLX10._sendSysex(msg);
};
DDJFLX10._ipcPos = function(deck, pos) {
    var msg = [0xF0, DDJFLX10._IPC_ID, 0x02, deck & 0x7F]
        .concat(DDJFLX10._pack7(pos * 1000000, 3));
    msg.push(0xF7);
    DDJFLX10._sendSysex(msg);
};
DDJFLX10._ipcBpm = function(deck, bpm) {
    var msg = [0xF0, DDJFLX10._IPC_ID, 0x03, deck & 0x7F]
        .concat(DDJFLX10._pack7(bpm * 100, 3));
    msg.push(0xF7);
    DDJFLX10._sendSysex(msg);
};

DDJFLX10._initRekordboxSysex = function() {
    if (DDJFLX10.USER_CONFIG.jogWaveformMode) {
        // Serato-flavour screen handshake for rpi-dj-jogd. Keep-alive at Serato's measured ~340 ms.
        try {
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_ENTER_HID);
            DDJFLX10.sysexKeepaliveTimer = engine.beginTimer(340, function() {
                DDJFLX10._sendSysex(DDJFLX10._SYSEX_SERATO_KEEPALIVE);
            }, false);
            console.log('FLX10: jog waveform mode (HID screens owned by rpi-dj-jogd)');
        } catch (e) {
            console.log('FLX10: waveform-mode SysEx failed: ' + e);
        }
        return;
    }
    if (!DDJFLX10.USER_CONFIG.enableRekordboxSysex) {
        return;
    }
    try {
        DDJFLX10._sendSysex(DDJFLX10._SYSEX_RKBOX_KEEPALIVE);
        for (var d = 1; d <= 4; d++) {
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_RKBOX_DECK_INIT[d]);
        }
        console.log('FLX10: rekordbox EARLY SysEx sent; LATE in 5s');
        DDJFLX10.sysexKeepaliveTimer = engine.beginTimer(200, function() {
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_RKBOX_KEEPALIVE);
        }, false);
        if (!DDJFLX10.USER_CONFIG.enableHidScreenMode) {
            // leave HID screen mode if an earlier run put the jogs there (inverse of ENTER_HID: last data byte 0)
            DDJFLX10._sendSysex([0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01, 0x00, 0x03, 0x00, 0xF7]);
            return;
        }
        engine.beginTimer(5000, function() {
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_GLOBAL_B);
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_RKBOX_GLOBAL_C);
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_RKBOX_MODE_CONFIG);
            DDJFLX10._sendSysex(DDJFLX10._SYSEX_ENTER_HID);
            console.log('FLX10: rekordbox LATE SysEx sent (mode-enable)');
        }, true);
    } catch (e) {
        console.log('FLX10: rekordbox SysEx failed: ' + e);
    }
};

// =============================================================================
// ===== MAIN INITIALIZATION & SHUTDOWN =====
// =============================================================================
DDJFLX10.init = function(id, debugging) {
    // Initialize state
    DDJFLX10.initState();
    
    // Initialize Component Containers
    DDJFLX10.channelContainers = [];
    DDJFLX10.padContainers = [];  
    for (let ch = 1; ch <= DDJFLX10.DECKS.COUNT; ch++) {
        let group = '[Channel' + ch + ']';
        DDJFLX10.channelContainers[ch] = {group: group};
        DDJFLX10.padContainers[ch] = {group: group};
        DDJFLX10.padModes[group] = DDJFLX10.PAD_MODES.HOTCUE;
    }
    
    // Register Pad MIDI Input Handlers
    for (let i = 0; i < DDJFLX10.DECKS.COUNT; i++) {
        const status = DDJFLX10.MIDI.PAD_STATUS[i * 2];
        const shiftedStatus = DDJFLX10.MIDI.PAD_STATUS[i * 2 + 1];
        // midino 0 (pad 1) is rejected by makeInputHandler ("strictly positive"),
        // and the exception aborted the whole script: it is bound in the XML instead.
        for (let midino = 1; midino < 128; midino++) {       // all 8 pad modes (was 1..31: HOT CUE + PAD FX1 only)
            midi.makeInputHandler(status, midino, DDJFLX10.padInputHandler);
            midi.makeInputHandler(shiftedStatus, midino, DDJFLX10.padInputHandler);
        }
    }
    
    // Register Time Mode Input Handlers (Channel 16 Note)
    // Data1: 0x14=Deck1, 0x15=Deck2, 0x16=Deck3, 0x17=Deck4
    for (let i = 0; i < DDJFLX10.DECKS.COUNT; i++) {
        const control = 0x14 + i; // 0x14, 0x15, 0x16, 0x17
        midi.makeInputHandler(DDJFLX10.MIDI.JOG_DISPLAY_NOTE, control, DDJFLX10.timeModeHandler);
    }
    
    // Initialize All Outputs
    DDJFLX10._initPadOutputs();
    DDJFLX10._padOutputsExtra();
    DDJFLX10._initJogDisplayOutputs();
    DDJFLX10._initVuMeterOutputs();
    DDJFLX10._initHidDaemonIpc();
    DDJFLX10._initRekordboxSysex();
    
    // Initial LED Update
    for (let ch = 1; ch <= DDJFLX10.DECKS.COUNT; ch++) {
        DDJFLX10.updateAllPadLeds('[Channel' + ch + ']');
    }
};

// Stop jog ring flash timer
DDJFLX10._stopJogRingFlash = function(deckNum) {
    const timerKey = String(deckNum);
    const timerId = DDJFLX10.jogRingFlashTimers[timerKey];
    if (timerId) {
        engine.stopTimer(timerId);
        delete DDJFLX10.jogRingFlashTimers[timerKey];
    }
};

// Set jog ring mode
DDJFLX10.setJogRing = function(deckNum, mode) {
    const index = deckNum - 1;
    if (index < 0 || index >= DDJFLX10.DECKS.COUNT) {
        return;
    }

    if (mode !== 'flash') {
        DDJFLX10._stopJogRingFlash(deckNum);
    }

    if (mode === 'on') {
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.RING[index], 0x01);
        return;
    }
    if (mode === 'off') {
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.RING[index], 0x00);
        return;
    }

    if (!DDJFLX10.USER_CONFIG.enableJogRingFlash) {
        return;
    }

    // flash mode
    const timerKey = String(deckNum);
    let on = false;
    DDJFLX10._stopJogRingFlash(deckNum);
    DDJFLX10.jogRingFlashTimers[timerKey] = engine.beginTimer(
        DDJFLX10.USER_CONFIG.jogRingFlashIntervalMs,
        function() {
            on = !on;
            DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.RING[index], on ? 0x01 : 0x00);
        },
        false
    );
};

// Shutdown: Turn off all pad LEDs, jog rings, and displays
DDJFLX10.shutdown = function() {
    if (DDJFLX10.hidIpcTimer) {
        engine.stopTimer(DDJFLX10.hidIpcTimer);
        DDJFLX10.hidIpcTimer = null;
    }
    if (DDJFLX10.sysexKeepaliveTimer) {
        engine.stopTimer(DDJFLX10.sysexKeepaliveTimer);
        DDJFLX10.sysexKeepaliveTimer = null;
    }
    if (DDJFLX10.jogRefreshTimer) {
        engine.stopTimer(DDJFLX10.jogRefreshTimer);
        DDJFLX10.jogRefreshTimer = null;
    }
    // Stop any jog ring flash timers
    for (let ch = 1; ch <= DDJFLX10.DECKS.COUNT; ch++) {
        DDJFLX10._stopJogRingFlash(ch);
    }

    // Turn off all pad LEDs
    for (let ch = 0; ch < DDJFLX10.DECKS.COUNT; ch++) {
        for (let ctrl = 0x00; ctrl <= 0x7F; ctrl++) {
            DDJFLX10._outShort(DDJFLX10.MIDI.NOTE_ON + ch, ctrl, DDJFLX10.MIDI.LED_OFF);
        }
    }
    
    // Jog rings/displays off
    for (let ch = 1; ch <= DDJFLX10.DECKS.COUNT; ch++) {
        // Turn off Ring
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_CC, DDJFLX10.JOG_DISPLAY.RING[ch - 1], DDJFLX10.MIDI.LED_OFF);
        // Hide/Clear Display
        DDJFLX10._outShort(DDJFLX10.MIDI.JOG_DISPLAY_NOTE, DDJFLX10.JOG_DISPLAY.VISIBILITY[ch - 1], 0x7F);  
    }
};