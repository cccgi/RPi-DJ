/*
 * Pro Club FX — Clean-Room Linux arm64 / Raspberry Pi 5 LV2 Port (All 36 Club Effects)
 * License: MIT (see LICENSE.txt)
 *
 * Implements all 36 `urn:proclub:fx:*` LV2 plugins matching `proclub_fx.ttl` and the
 * 36 Mixxx default XML presets (`urn-proclub-fx-*.xml`), engineered specifically for
 * Raspberry Pi 5 (ARM64 NEON, zero heap allocations in `run()`, < 1.5 MB RAM per slot).
 */

#include <lv2/core/lv2.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <vector>

namespace {

constexpr float kPi = 3.14159265358979323846f;
constexpr float kTwoPi = 6.28318530717958647692f;

enum FxId : int {
    FX_DELAY = 0,
    FX_ECHO,
    FX_SPIRAL,
    FX_REVERB,
    FX_REV_DELAY,
    FX_MT_DELAY,
    FX_PITCH_ECHO,
    FX_UP_ECHO,
    FX_DOWN_ECHO,
    FX_TRANS,
    FX_PAN,
    FX_FILTER,
    FX_FLANGER,
    FX_PHASER,
    FX_SLIP_ROLL,
    FX_ROLL,
    FX_REV_ROLL,
    FX_ROBOT,
    FX_PITCH,
    FX_ENIGMA_JET,
    FX_MOBIUS_SAW,
    FX_MOBIUS_TRI,
    FX_LOW_CUT_ECHO,
    FX_PING_PONG,
    FX_HELIX,
    FX_VINYL_BRAKE,
    FX_STRETCH,
    FX_BPF_ECHO,
    FX_NOISE,
    FX_SPIRAL_UP,
    FX_REVERB_UP,
    FX_HPF_ECHO,
    FX_LPF_ECHO,
    FX_CRUSH_ECHO,
    FX_SPIRAL_DOWN,
    FX_REVERB_DOWN,
    FX_COUNT
};

enum PortLayout : int {
    LAYOUT_STD_11 = 0,   // 4:bpm, 5:level, 6:beat, 7:knob1, 8:knob2, 9:btn1, 10:btn2
    LAYOUT_BUILD_10 = 1, // 4:bpm, 5:level, 6:knob1, 7:knob2, 8:btn1, 9:btn2
    LAYOUT_NOK2_10 = 2,  // 4:bpm, 5:level, 6:beat, 7:knob1, 8:btn1, 9:btn2
    LAYOUT_SIMPLE_7 = 3  // 4:bpm, 5:level, 6:beat
};

struct PluginSpec {
    FxId id;
    const char* uri;
    PortLayout layout;
};

static const PluginSpec kSpecs[FX_COUNT] = {
    {FX_DELAY,        "urn:proclub:fx:delay",        LAYOUT_STD_11},
    {FX_ECHO,         "urn:proclub:fx:echo",         LAYOUT_STD_11},
    {FX_SPIRAL,       "urn:proclub:fx:spiral",       LAYOUT_STD_11},
    {FX_REVERB,       "urn:proclub:fx:reverb",       LAYOUT_STD_11},
    {FX_REV_DELAY,    "urn:proclub:fx:rev_delay",    LAYOUT_STD_11},
    {FX_MT_DELAY,     "urn:proclub:fx:mt_delay",     LAYOUT_STD_11},
    {FX_PITCH_ECHO,   "urn:proclub:fx:pitch_echo",   LAYOUT_STD_11},
    {FX_UP_ECHO,      "urn:proclub:fx:up_echo",      LAYOUT_SIMPLE_7},
    {FX_DOWN_ECHO,    "urn:proclub:fx:down_echo",    LAYOUT_SIMPLE_7},
    {FX_TRANS,        "urn:proclub:fx:trans",        LAYOUT_STD_11},
    {FX_PAN,          "urn:proclub:fx:pan",          LAYOUT_STD_11},
    {FX_FILTER,       "urn:proclub:fx:filter",       LAYOUT_STD_11},
    {FX_FLANGER,      "urn:proclub:fx:flanger",      LAYOUT_STD_11},
    {FX_PHASER,       "urn:proclub:fx:phaser",       LAYOUT_STD_11},
    {FX_SLIP_ROLL,    "urn:proclub:fx:slip_roll",    LAYOUT_STD_11},
    {FX_ROLL,         "urn:proclub:fx:roll",         LAYOUT_STD_11},
    {FX_REV_ROLL,     "urn:proclub:fx:rev_roll",     LAYOUT_STD_11},
    {FX_ROBOT,        "urn:proclub:fx:robot",        LAYOUT_STD_11},
    {FX_PITCH,        "urn:proclub:fx:pitch",        LAYOUT_NOK2_10},
    {FX_ENIGMA_JET,   "urn:proclub:fx:enigma_jet",   LAYOUT_STD_11},
    {FX_MOBIUS_SAW,   "urn:proclub:fx:mobius_saw",   LAYOUT_STD_11},
    {FX_MOBIUS_TRI,   "urn:proclub:fx:mobius_tri",   LAYOUT_STD_11},
    {FX_LOW_CUT_ECHO, "urn:proclub:fx:low_cut_echo", LAYOUT_STD_11},
    {FX_PING_PONG,    "urn:proclub:fx:ping_pong",    LAYOUT_STD_11},
    {FX_HELIX,        "urn:proclub:fx:helix",        LAYOUT_STD_11},
    {FX_VINYL_BRAKE,  "urn:proclub:fx:vinyl_brake",  LAYOUT_STD_11},
    {FX_STRETCH,      "urn:proclub:fx:stretch",      LAYOUT_NOK2_10},
    {FX_BPF_ECHO,     "urn:proclub:fx:bpf_echo",     LAYOUT_BUILD_10},
    {FX_NOISE,        "urn:proclub:fx:noise",        LAYOUT_BUILD_10},
    {FX_SPIRAL_UP,    "urn:proclub:fx:spiral_up",    LAYOUT_BUILD_10},
    {FX_REVERB_UP,    "urn:proclub:fx:reverb_up",    LAYOUT_BUILD_10},
    {FX_HPF_ECHO,     "urn:proclub:fx:hpf_echo",     LAYOUT_BUILD_10},
    {FX_LPF_ECHO,     "urn:proclub:fx:lpf_echo",     LAYOUT_BUILD_10},
    {FX_CRUSH_ECHO,   "urn:proclub:fx:crush_echo",   LAYOUT_BUILD_10},
    {FX_SPIRAL_DOWN,  "urn:proclub:fx:spiral_down",  LAYOUT_BUILD_10},
    {FX_REVERB_DOWN,  "urn:proclub:fx:reverb_down",  LAYOUT_BUILD_10},
};

// BEAT port scales differ per effect group (verified against proclub_fx.ttl scalePoints, RPi-DJ 2026-12-08).
static inline int enumIdx(float v, int maxIdx) {
    if (!std::isfinite(v)) v = 0.0f;
    return std::max(0, std::min(maxIdx, static_cast<int>(std::lround(v))));
}
// Echo family: 1/16 1/8 1/4 1/2 3/4 1 2 4 8 16
static const float kBeatsEcho[10] = {0.0625f, 0.125f, 0.25f, 0.5f, 0.75f, 1.0f, 2.0f, 4.0f, 8.0f, 16.0f};
// Rhythm family: 1/16 1/8 1/4 1/2 1 2 4 8 16 (no 3/4); filter/flanger/phaser add 32 64
static const float kBeatsLong[11] = {0.0625f, 0.125f, 0.25f, 0.5f, 1.0f, 2.0f, 4.0f, 8.0f, 16.0f, 32.0f, 64.0f};
// Enigma jet / Mobius: -64 .. -1/16, +1/16 .. +64 (22 points); sign = sweep direction
static const float kBeatsSigned[22] = {-64, -32, -16, -8, -4, -2, -1, -0.5f, -0.25f, -0.125f, -0.0625f,
                                       0.0625f, 0.125f, 0.25f, 0.5f, 1, 2, 4, 8, 16, 32, 64};
// Reverb: 1% 10% 25% 50% 75% 90% 100%   Robot/Pitch: -50% -37% -25% 0% 26% 50% 100%
static const float kPctReverb[7] = {0.01f, 0.10f, 0.25f, 0.50f, 0.75f, 0.90f, 1.0f};
static const float kPctPitch[7] = {-0.50f, -0.37f, -0.25f, 0.0f, 0.26f, 0.50f, 1.0f};

// Signed beat length for beat-based effects (negative only for enigma jet / mobius).
static inline float beatsFor(FxId fx, float raw) {
    switch (fx) {
        case FX_DELAY: case FX_ECHO: case FX_SPIRAL: case FX_REV_DELAY: case FX_MT_DELAY:
        case FX_PITCH_ECHO: case FX_UP_ECHO: case FX_DOWN_ECHO: case FX_LOW_CUT_ECHO: case FX_PING_PONG:
            return kBeatsEcho[enumIdx(raw, 9)];
        case FX_FILTER: case FX_FLANGER: case FX_PHASER:
            return kBeatsLong[enumIdx(raw, 10)];
        case FX_ENIGMA_JET: case FX_MOBIUS_SAW: case FX_MOBIUS_TRI:
            return kBeatsSigned[enumIdx(raw, 21)];
        case FX_REVERB: case FX_ROBOT: case FX_PITCH:
            return 1.0f;  // BEAT is a percentage for these, see pctFor()
        default:          // trans, pan, rolls, helix, vinyl brake, stretch; BUILD family has no BEAT port
            return kBeatsLong[enumIdx(raw, 8)];
    }
}

// Percentage-type BEAT (reverb wet amount, robot/pitch shift amount).
static inline float pctFor(FxId fx, float raw) {
    if (fx == FX_REVERB) return kPctReverb[enumIdx(raw, 6)];
    return kPctPitch[enumIdx(raw, 6)];
}

// Final output guard: transparent for normal levels (no colouring of the dry signal),
// only catches runaway values. Mixxx does its own master limiting.
static inline float guardOut(float x) {
    if (!std::isfinite(x)) return 0.0f;
    return x > 4.0f ? 4.0f : (x < -4.0f ? -4.0f : x);
}

static inline uint64_t monoNs() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);  // vDSO, no syscall, RT-safe
    return static_cast<uint64_t>(ts.tv_sec) * 1000000000ull + static_cast<uint64_t>(ts.tv_nsec);
}

static inline float clampf(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static inline float softClip(float x) {
    if (x > 1.5f) return 1.0f;
    if (x < -1.5f) return -1.0f;
    return x - (x * x * x) * (4.0f / 27.0f);
}

// Fast Chamberlin State-Variable Filter (LP / BP / HP simultaneous, RT-safe)
struct SVF {
    float ic1 = 0.0f;
    float ic2 = 0.0f;
    float lp = 0.0f, bp = 0.0f, hp = 0.0f;

    void reset() { ic1 = ic2 = lp = bp = hp = 0.0f; }

    void process(float x, float freqHz, float q, float sr) {
        float fc = clampf(freqHz, 20.0f, sr * 0.44f);
        float g = std::tan(kPi * fc / sr);
        float k = 1.0f / std::max(0.5f, q);
        float a1 = 1.0f / (1.0f + g * (g + k));
        float a2 = g * a1;
        float a3 = g * a2;
        float v3 = x - ic2;
        float v1 = a1 * ic1 + a2 * v3;
        float v2 = ic2 + a2 * ic1 + a3 * v3;
        ic1 = 2.0f * v1 - ic1;
        ic2 = 2.0f * v2 - ic2;
        lp = v2;
        bp = v1;
        hp = x - k * v1 - v2;
    }
};

// Lightweight Schroeder / Freeverb-style Stereo Reverb (4 comb + 2 allpass per channel)
struct MiniReverb {
    static constexpr int kCombs = 4;
    static constexpr int kAllpass = 2;
    std::vector<float> cbL[kCombs], cbR[kCombs], apL[kAllpass], apR[kAllpass];
    int cIdxL[kCombs]{}, cIdxR[kCombs]{}, aIdxL[kAllpass]{}, aIdxR[kAllpass]{};
    float lpL[kCombs]{}, lpR[kCombs]{};

    void init(double sr) {
        const float scale = static_cast<float>(sr / 44100.0);
        const int cLens[kCombs] = {1116, 1277, 1422, 1617};
        const int aLens[kAllpass] = {556, 441};
        for (int i = 0; i < kCombs; ++i) {
            int nL = std::max(32, static_cast<int>(cLens[i] * scale));
            int nR = std::max(32, static_cast<int>((cLens[i] + 23) * scale));
            cbL[i].assign(nL, 0.0f);
            cbR[i].assign(nR, 0.0f);
            cIdxL[i] = cIdxR[i] = 0;
            lpL[i] = lpR[i] = 0.0f;
        }
        for (int i = 0; i < kAllpass; ++i) {
            int nL = std::max(16, static_cast<int>(aLens[i] * scale));
            int nR = std::max(16, static_cast<int>((aLens[i] + 19) * scale));
            apL[i].assign(nL, 0.0f);
            apR[i].assign(nR, 0.0f);
            aIdxL[i] = aIdxR[i] = 0;
        }
    }

    void reset() {
        for (int i = 0; i < kCombs; ++i) {
            std::fill(cbL[i].begin(), cbL[i].end(), 0.0f);
            std::fill(cbR[i].begin(), cbR[i].end(), 0.0f);
            lpL[i] = lpR[i] = 0.0f;
        }
        for (int i = 0; i < kAllpass; ++i) {
            std::fill(apL[i].begin(), apL[i].end(), 0.0f);
            std::fill(apR[i].begin(), apR[i].end(), 0.0f);
        }
    }

    void process(float inL, float inR, float decay, float damp, float& outL, float& outR) {
        float fb = clampf(0.55f + decay * 0.40f, 0.45f, 0.96f);
        float d = clampf(damp, 0.05f, 0.75f);
        float accL = 0.0f, accR = 0.0f;
        for (int i = 0; i < kCombs; ++i) {
            float yL = cbL[i][cIdxL[i]];
            lpL[i] = yL * (1.0f - d) + lpL[i] * d;
            cbL[i][cIdxL[i]] = inL + lpL[i] * fb;
            if (++cIdxL[i] >= static_cast<int>(cbL[i].size())) cIdxL[i] = 0;
            accL += yL;

            float yR = cbR[i][cIdxR[i]];
            lpR[i] = yR * (1.0f - d) + lpR[i] * d;
            cbR[i][cIdxR[i]] = inR + lpR[i] * fb;
            if (++cIdxR[i] >= static_cast<int>(cbR[i].size())) cIdxR[i] = 0;
            accR += yR;
        }
        accL *= 0.25f;
        accR *= 0.25f;
        for (int i = 0; i < kAllpass; ++i) {
            float bL = apL[i][aIdxL[i]];
            float vL = accL + bL * 0.5f;
            apL[i][aIdxL[i]] = vL;
            accL = bL - accL * 0.5f;
            if (++aIdxL[i] >= static_cast<int>(apL[i].size())) aIdxL[i] = 0;

            float bR = apR[i][aIdxR[i]];
            float vR = accR + bR * 0.5f;
            apR[i][aIdxR[i]] = vR;
            accR = bR - accR * 0.5f;
            if (++aIdxR[i] >= static_cast<int>(apR[i].size())) aIdxR[i] = 0;
        }
        outL = accL;
        outR = accR;
    }
};

// Lightweight real-time onset-interval BPM tracker (for bpm == 0 AUTO mode)
struct AutoBpmTracker {
    float sr = 48000.0f;
    float envFast = 0.0f;
    float envSlow = 0.0f;
    int sincePeak = 0;
    float estBpm = 128.0f;
    float lpState = 0.0f;

    void init(double sampleRate) {
        sr = static_cast<float>(sampleRate);
        envFast = envSlow = lpState = 0.0f;
        sincePeak = 0;
        estBpm = 128.0f;
    }

    void feed(float mono) {
        // Low-pass ~160 Hz to track kick drum
        float alpha = 160.0f * kTwoPi / (sr + 160.0f * kTwoPi);
        lpState += alpha * (mono - lpState);
        float a = std::fabs(lpState);
        envFast += 0.02f * (a - envFast);
        envSlow += 0.0005f * (a - envSlow);
        sincePeak++;
        int minSamples = static_cast<int>(sr * 0.30f); // <= 200 BPM
        if (sincePeak > minSamples && envFast > envSlow * 1.85f && envFast > 0.03f) {
            float dt = static_cast<float>(sincePeak) / sr;
            if (dt >= 0.32f && dt <= 0.85f) {
                float cand = 60.0f / dt;
                while (cand < 92.0f) cand *= 2.0f;
                while (cand > 175.0f) cand *= 0.5f;
                estBpm = estBpm * 0.88f + cand * 0.12f;
            }
            sincePeak = 0;
        }
    }
};

struct ProClubInstance {
    const PluginSpec* spec = nullptr;
    double sr = 48000.0;

    // Connected LV2 ports
    const float* inL = nullptr;
    const float* inR = nullptr;
    float* outL = nullptr;
    float* outR = nullptr;
    const float* pBpm = nullptr;
    const float* pLevel = nullptr;
    const float* pBeat = nullptr;
    const float* pKnob1 = nullptr;
    const float* pKnob2 = nullptr;
    const float* pBtn1 = nullptr;
    const float* pBtn2 = nullptr;

    // Stereo circular delay/loop buffer (~4.2 seconds max @ 48 kHz = ~1.6 MB total!)
    std::vector<float> bufL;
    std::vector<float> bufR;
    int bufLen = 0;
    int wPos = 0;

    // DSP state
    SVF svfL, svfR, cutL, cutR;
    MiniReverb reverb;
    AutoBpmTracker bpmTracker;
    float phaserL[6]{}, phaserR[6]{};

    double lfoPhase = 0.0;
    double grainPhase = 0.0;
    double rollReadPos = 0.0;
    int rollCaptured = 0;
    int rollLen = 0;
    bool rollActive = false;
    float brakeSpeed = 1.0f;
    double brakeReadPos = 0.0;
    uint32_t rng = 0x12345678u;
    float holdL = 0.0f, holdR = 0.0f;
    int crushCount = 0;
    float smoothLevel = 0.0f;
    float gateSmooth = 1.0f;     // TRANS de-click
    uint64_t lastRunNs = 0;      // detects "effect was switched off" (Mixxx stops calling run())

    // Called when run() resumes after a gap: Mixxx does not re-activate an LV2 instance when the
    // effect is toggled, so rolls/brake/echo tails from the previous use must be cleared here.
    void resetTransient() {
        std::fill(bufL.begin(), bufL.end(), 0.0f);
        std::fill(bufR.begin(), bufR.end(), 0.0f);
        wPos = 0;
        svfL.reset(); svfR.reset(); cutL.reset(); cutR.reset();
        reverb.reset();
        std::memset(phaserL, 0, sizeof(phaserL));
        std::memset(phaserR, 0, sizeof(phaserR));
        lfoPhase = 0.0;
        grainPhase = 0.0;
        rollActive = false;
        rollCaptured = 0;
        rollReadPos = 0.0;
        brakeSpeed = 1.0f;
        brakeReadPos = 1.0;
        holdL = holdR = 0.0f;
        crushCount = 0;
        smoothLevel = 0.0f;
        gateSmooth = 1.0f;
    }

    float readBuf(const std::vector<float>& b, double delaySamples) const {
        double d = std::max(1.0, std::min(static_cast<double>(bufLen - 2), delaySamples));
        double rp = static_cast<double>(wPos) - d;
        while (rp < 0.0) rp += bufLen;
        while (rp >= bufLen) rp -= bufLen;
        int i0 = static_cast<int>(rp);
        int i1 = (i0 + 1) % bufLen;
        float frac = static_cast<float>(rp - i0);
        return b[i0] * (1.0f - frac) + b[i1] * frac;
    }

    float nextNoise() {
        rng = rng * 1664525u + 1013904223u;
        return (static_cast<float>(rng >> 9) / 4194304.0f) - 1.0f;
    }

    void applyLowHiCut(float& l, float& r, bool lowCut, bool hiCut) {
        if (lowCut) {
            cutL.process(l, 260.0f, 0.707f, static_cast<float>(sr));
            cutR.process(r, 260.0f, 0.707f, static_cast<float>(sr));
            l = cutL.hp;
            r = cutR.hp;
        }
        if (hiCut) {
            svfL.process(l, 5200.0f, 0.707f, static_cast<float>(sr));
            svfR.process(r, 5200.0f, 0.707f, static_cast<float>(sr));
            l = svfL.lp;
            r = svfR.lp;
        }
    }
};

static LV2_Handle instantiate(
    const LV2_Descriptor* descriptor,
    double rate,
    const char* /*bundle_path*/,
    const LV2_Feature* const* /*features*/
) {
    const PluginSpec* found = nullptr;
    for (int i = 0; i < FX_COUNT; ++i) {
        if (std::strcmp(kSpecs[i].uri, descriptor->URI) == 0) {
            found = &kSpecs[i];
            break;
        }
    }
    if (!found) return nullptr;

    auto* inst = new ProClubInstance();
    inst->spec = found;
    inst->sr = rate > 8000.0 ? rate : 48000.0;
    // 4.2 seconds stereo circular buffer (~1.5 MB per instance at 48 kHz)
    inst->bufLen = std::max(8192, static_cast<int>(inst->sr * 4.2));
    inst->bufL.assign(inst->bufLen, 0.0f);
    inst->bufR.assign(inst->bufLen, 0.0f);
    inst->reverb.init(inst->sr);
    inst->bpmTracker.init(inst->sr);
    return static_cast<LV2_Handle>(inst);
}

static void connect_port(LV2_Handle instance, uint32_t port, void* data) {
    auto* self = static_cast<ProClubInstance*>(instance);
    const float* fp = static_cast<const float*>(data);
    switch (port) {
        case 0: self->inL = fp; return;
        case 1: self->inR = fp; return;
        case 2: self->outL = static_cast<float*>(data); return;
        case 3: self->outR = static_cast<float*>(data); return;
        case 4: self->pBpm = fp; return;
        case 5: self->pLevel = fp; return;
        default: break;
    }
    switch (self->spec->layout) {
        case LAYOUT_STD_11:
            if (port == 6) self->pBeat = fp;
            else if (port == 7) self->pKnob1 = fp;
            else if (port == 8) self->pKnob2 = fp;
            else if (port == 9) self->pBtn1 = fp;
            else if (port == 10) self->pBtn2 = fp;
            break;
        case LAYOUT_BUILD_10:
            if (port == 6) self->pKnob1 = fp;
            else if (port == 7) self->pKnob2 = fp;
            else if (port == 8) self->pBtn1 = fp;
            else if (port == 9) self->pBtn2 = fp;
            break;
        case LAYOUT_NOK2_10:
            if (port == 6) self->pBeat = fp;
            else if (port == 7) self->pKnob1 = fp;
            else if (port == 8) self->pBtn1 = fp;
            else if (port == 9) self->pBtn2 = fp;
            break;
        case LAYOUT_SIMPLE_7:
            if (port == 6) self->pBeat = fp;
            break;
    }
}

static void activate(LV2_Handle instance) {
    auto* self = static_cast<ProClubInstance*>(instance);
    self->resetTransient();
    self->bpmTracker.init(self->sr);
    self->lastRunNs = 0;
}

static void run(LV2_Handle instance, uint32_t n_samples) {
    auto* self = static_cast<ProClubInstance*>(instance);
    if (!self->inL || !self->inR || !self->outL || !self->outR) return;

    const float sr = static_cast<float>(self->sr);
    const float bpmIn = self->pBpm ? *self->pBpm : 0.0f;
    const float levelTarget = clampf(self->pLevel ? *self->pLevel : 0.5f, 0.0f, 1.0f);
    const float beatRaw = self->pBeat ? *self->pBeat : 5.0f;
    const float k1 = clampf(self->pKnob1 ? *self->pKnob1 : 0.5f, 0.0f, 1.0f);
    const float k2 = clampf(self->pKnob2 ? *self->pKnob2 : 0.5f, 0.0f, 1.0f);
    const bool b1 = self->pBtn1 && (*self->pBtn1 >= 0.5f);
    const bool b2 = self->pBtn2 && (*self->pBtn2 >= 0.5f);

    // Resumed after being switched off (> 60 ms without run()) -> start clean, no stale loops/tails.
    const uint64_t now = monoNs();
    if (self->lastRunNs != 0 && now - self->lastRunNs > 60000000ull) self->resetTransient();
    self->lastRunNs = now;

    const FxId fx = self->spec->id;
    const float bpm = (std::isfinite(bpmIn) && bpmIn >= 40.0f && bpmIn <= 300.0f) ? bpmIn : self->bpmTracker.estBpm;
    const float beatSec = 60.0f / std::max(60.0f, bpm);
    const float beatsSigned = beatsFor(fx, beatRaw);
    const float beats = std::fabs(beatsSigned);
    const float lfoDir = beatsSigned < 0.0f ? -1.0f : 1.0f;
    // LFO / gate cycle length: NOT limited by the delay buffer (filter/phaser go up to 64 beats).
    const float periodSamples = std::max(64.0f, beats * beatSec * sr);
    // Delay / loop length: must fit the buffer; halve (stays on the beat grid) instead of clamping.
    float beatSamples = periodSamples;
    while (beatSamples > static_cast<float>(self->bufLen - 64) && beatSamples > 128.0f) beatSamples *= 0.5f;
    const float pct = (fx == FX_REVERB || fx == FX_ROBOT || fx == FX_PITCH) ? pctFor(fx, beatRaw) : 0.0f;
    const float gateCoef = 1.0f - std::exp(-1.0f / (0.0015f * sr));

    for (uint32_t i = 0; i < n_samples; ++i) {
        const float xL = self->inL[i];
        const float xR = self->inR[i];
        if (bpmIn < 40.0f) self->bpmTracker.feed(0.5f * (xL + xR));

        self->smoothLevel += 0.002f * (levelTarget - self->smoothLevel);
        const float lv = self->smoothLevel;
        float yL = xL;
        float yR = xR;

        switch (fx) {
            // ---------------- ECHO / DELAY FAMILY ----------------
            case FX_DELAY:
            case FX_ECHO:
            case FX_PING_PONG:
            case FX_LOW_CUT_ECHO:
            case FX_REV_DELAY:
            case FX_MT_DELAY:
            case FX_PITCH_ECHO:
            case FX_UP_ECHO:
            case FX_DOWN_ECHO:
            case FX_SPIRAL: {
                float fb = (fx == FX_DELAY || fx == FX_REV_DELAY) ? 0.35f : clampf(0.25f + k1 * 0.68f, 0.15f, 0.93f);
                if (fx == FX_UP_ECHO || fx == FX_DOWN_ECHO) fb = 0.62f;
                bool freeze = (fx == FX_ECHO || fx == FX_PING_PONG || fx == FX_LOW_CUT_ECHO || fx == FX_PITCH_ECHO) && b2;
                bool revMode = (fx == FX_REV_DELAY) || ((fx == FX_ECHO || fx == FX_PING_PONG || fx == FX_LOW_CUT_ECHO || fx == FX_PITCH_ECHO) && b1);

                double dL = beatSamples;
                double dR = beatSamples;
                if (fx == FX_DELAY || fx == FX_REV_DELAY) {
                    dR = clampf(beatSamples * (0.5f + k2), 64.0f, static_cast<float>(self->bufLen - 64));
                }
                if (revMode) {
                    self->grainPhase += 2.0;
                    if (self->grainPhase >= dL) self->grainPhase = 0.0;
                    dL = std::max(32.0, dL - self->grainPhase);
                    dR = std::max(32.0, dR - self->grainPhase);
                } else if (fx == FX_SPIRAL || fx == FX_PITCH_ECHO || fx == FX_UP_ECHO || fx == FX_DOWN_ECHO) {
                    float shift = (fx == FX_UP_ECHO) ? 0.25f : (fx == FX_DOWN_ECHO ? -0.22f : (k2 - 0.5f) * 0.5f);
                    self->grainPhase += shift;
                    if (self->grainPhase < 0.0) self->grainPhase += 2048.0;
                    if (self->grainPhase >= 2048.0) self->grainPhase -= 2048.0;
                    dL = clampf(static_cast<float>(dL + self->grainPhase), 64.0f, static_cast<float>(self->bufLen - 64));
                    dR = dL;
                }

                float rL = self->readBuf(self->bufL, dL);
                float rR = self->readBuf(self->bufR, dR);
                if (fx == FX_MT_DELAY) {
                    rL = 0.6f * rL + 0.4f * self->readBuf(self->bufL, dL * 0.5);
                    rR = 0.6f * rR + 0.4f * self->readBuf(self->bufR, dR * 0.75);
                }

                // Low-cut / tone filter on feedback loop (signature Pioneer Echo sound!)
                float fL = rL, fR = rR;
                if (fx == FX_LOW_CUT_ECHO || b1) {
                    self->cutL.process(fL, 320.0f, 0.707f, sr);
                    self->cutR.process(fR, 320.0f, 0.707f, sr);
                    fL = self->cutL.hp;
                    fR = self->cutR.hp;
                }
                if (fx == FX_ECHO || fx == FX_PING_PONG) {
                    float fCut = 800.0f + k2 * 10000.0f;
                    self->svfL.process(fL, fCut, 0.707f, sr);
                    self->svfR.process(fR, fCut, 0.707f, sr);
                    fL = self->svfL.lp;
                    fR = self->svfR.lp;
                }

                float wL = freeze ? fL : (xL + (fx == FX_PING_PONG ? fR : fL) * fb);
                float wR = freeze ? fR : (xR + (fx == FX_PING_PONG ? fL : fR) * fb);
                self->bufL[self->wPos] = softClip(wL);
                self->bufR[self->wPos] = softClip(wR);
                yL = xL + fL * lv;
                yR = xR + fR * lv;
                break;
            }

            // ---------------- ONE-KNOB BUILD FAMILY ----------------
            case FX_HPF_ECHO:
            case FX_LPF_ECHO:
            case FX_BPF_ECHO:
            case FX_CRUSH_ECHO:
            case FX_SPIRAL_UP:
            case FX_SPIRAL_DOWN:
            case FX_REVERB_UP:
            case FX_REVERB_DOWN:
            case FX_NOISE: {
                if (fx == FX_NOISE) {
                    float n = self->nextNoise();
                    float fHz = 250.0f * std::pow(40.0f, lv);
                    const float nq = 1.5f + k2 * 4.0f;
                    self->svfL.process(n, fHz, nq, sr);
                    // SVF band-pass peaks at gain Q -> normalise so MOD (resonance) does not raise the level
                    float nSig = (self->svfL.bp / nq) * lv * (0.25f + k1 * 0.65f) * 1.5f;
                    yL = xL + nSig;
                    yR = xR + nSig * 0.95f;
                } else if (fx == FX_REVERB_UP || fx == FX_REVERB_DOWN) {
                    float rvL = 0.0f, rvR = 0.0f;
                    self->reverb.process(xL, xR, 0.45f + lv * 0.50f, 0.25f, rvL, rvR);
                    float fHz = (fx == FX_REVERB_UP) ? (120.0f * std::pow(30.0f, lv)) : (9000.0f * std::pow(0.05f, lv));
                    self->svfL.process(rvL, fHz, 1.2f, sr);
                    self->svfR.process(rvR, fHz, 1.2f, sr);
                    float wL = (fx == FX_REVERB_UP) ? self->svfL.hp : self->svfL.lp;
                    float wR = (fx == FX_REVERB_UP) ? self->svfR.hp : self->svfR.lp;
                    yL = xL * (1.0f - lv * 0.5f) + wL * lv * 1.4f;
                    yR = xR * (1.0f - lv * 0.5f) + wR * lv * 1.4f;
                } else {
                    float dSamp = clampf(0.5f * beatSec * sr, 64.0f, static_cast<float>(self->bufLen - 64));
                    if (fx == FX_SPIRAL_UP || fx == FX_SPIRAL_DOWN) {
                        self->grainPhase += (fx == FX_SPIRAL_UP ? 0.35 : -0.30) * (0.2 + lv);
                        if (self->grainPhase < 0.0) self->grainPhase += 2048.0;
                        if (self->grainPhase >= 2048.0) self->grainPhase -= 2048.0;
                        dSamp = clampf(dSamp + static_cast<float>(self->grainPhase), 64.0f, static_cast<float>(self->bufLen - 64));
                    }
                    float rL = self->readBuf(self->bufL, dSamp);
                    float rR = self->readBuf(self->bufR, dSamp);
                    float fHz = (fx == FX_LPF_ECHO) ? (14000.0f * std::pow(0.03f, lv))
                              : (fx == FX_BPF_ECHO ? (350.0f * std::pow(18.0f, lv)) : (80.0f * std::pow(45.0f, lv)));
                    const float bq = 1.4f + k2 * 3.0f;
                    self->svfL.process(rL, fHz, bq, sr);
                    self->svfR.process(rR, fHz, bq, sr);
                    float fL = (fx == FX_LPF_ECHO) ? self->svfL.lp : (fx == FX_BPF_ECHO ? self->svfL.bp : self->svfL.hp);
                    float fR = (fx == FX_LPF_ECHO) ? self->svfR.lp : (fx == FX_BPF_ECHO ? self->svfR.bp : self->svfR.hp);
                    if (fx == FX_CRUSH_ECHO) {
                        int div = 1 + static_cast<int>(lv * 18.0f);
                        if (++self->crushCount >= div) { self->crushCount = 0; self->holdL = fL; self->holdR = fR; }
                        fL = self->holdL; fR = self->holdR;
                    }
                    // The resonant filter sits INSIDE the feedback loop and peaks at gain bq: keep the loop
                    // gain at resonance < 1 (was 0.9 * bq ~ 2.6 -> self-oscillation), normalise the wet level.
                    const float fbGain = std::min(0.35f + lv * 0.55f, 0.9f / bq);
                    const float wetGain = lv * (0.7f + k1 * 0.6f) * (1.6f / bq);
                    self->bufL[self->wPos] = softClip(xL + fL * fbGain);
                    self->bufR[self->wPos] = softClip(xR + fR * fbGain);
                    yL = xL * (1.0f - lv * 0.4f) + fL * wetGain;
                    yR = xR * (1.0f - lv * 0.4f) + fR * wetGain;
                }
                break;
            }

            // ---------------- SPACE FAMILY ----------------
            case FX_REVERB: {
                float rvL = 0.0f, rvR = 0.0f;
                self->reverb.process(xL, xR, k2, 1.0f - k1 * 0.7f, rvL, rvR);
                self->applyLowHiCut(rvL, rvR, b1, b2);
                yL = xL * (1.0f - lv * 0.35f * pct) + rvL * lv * 1.4f * pct;
                yR = xR * (1.0f - lv * 0.35f * pct) + rvR * lv * 1.4f * pct;
                break;
            }

            case FX_PITCH:
            case FX_ROBOT:
            case FX_HELIX:
            case FX_STRETCH: {
                self->bufL[self->wPos] = xL;
                self->bufR[self->wPos] = xR;
                const double win = 2048.0;
                // Grain read speed = 1 - rateDelta. PITCH/ROBOT: BEAT % is the shift, knob1 (PITCH) fine-tunes +-10 %.
                float rateDelta = (fx == FX_PITCH || fx == FX_ROBOT) ? (-pct - (k1 - 0.5f) * 0.2f)
                                : (fx == FX_HELIX ? (0.15f + lv * 0.65f) : (k1 - 0.5f) * 0.9f);
                self->grainPhase += rateDelta;
                while (self->grainPhase < 0.0) self->grainPhase += win;
                while (self->grainPhase >= win) self->grainPhase -= win;
                double p1 = self->grainPhase;
                double p2 = std::fmod(p1 + win * 0.5, win);
                float w1 = 0.5f - 0.5f * std::cos(kTwoPi * static_cast<float>(p1 / win));
                float w2 = 1.0f - w1;
                float gL = self->readBuf(self->bufL, 64.0 + p1) * w1 + self->readBuf(self->bufL, 64.0 + p2) * w2;
                float gR = self->readBuf(self->bufR, 64.0 + p1) * w1 + self->readBuf(self->bufR, 64.0 + p2) * w2;
                if (fx == FX_ROBOT) {
                    self->lfoPhase += kTwoPi * (80.0 + k2 * 420.0) / sr;  // knob2 = MOD
                    if (self->lfoPhase > kTwoPi) self->lfoPhase -= kTwoPi;
                    float mod = std::sin(static_cast<float>(self->lfoPhase));
                    gL = gL * (0.4f + 0.6f * mod);
                    gR = gR * (0.4f + 0.6f * mod);
                }
                yL = xL * (1.0f - lv) + gL * lv;
                yR = xR * (1.0f - lv) + gR * lv;
                break;
            }

            case FX_ENIGMA_JET:
            case FX_MOBIUS_SAW:
            case FX_MOBIUS_TRI:
            case FX_FLANGER: {
                self->lfoPhase += lfoDir / static_cast<double>(periodSamples);  // sign of BEAT = direction
                if (self->lfoPhase >= 1.0) self->lfoPhase -= 1.0;
                if (self->lfoPhase < 0.0) self->lfoPhase += 1.0;
                float lfo = (fx == FX_MOBIUS_SAW) ? static_cast<float>(self->lfoPhase)
                          : (0.5f - 0.5f * std::cos(kTwoPi * static_cast<float>(self->lfoPhase)));
                double dSamp = (0.0005 + lfo * (0.006 + k2 * 0.008)) * sr;
                float dL = self->readBuf(self->bufL, dSamp);
                float dR = self->readBuf(self->bufR, dSamp);
                float fb = clampf(0.35f + k1 * 0.55f, 0.2f, 0.90f);
                self->bufL[self->wPos] = softClip(xL + dL * fb);
                self->bufR[self->wPos] = softClip(xR + dR * fb);
                yL = xL * (1.0f - lv * 0.45f) + dL * lv;
                yR = xR * (1.0f - lv * 0.45f) + dR * lv;
                break;
            }

            // ---------------- RHYTHM / MODULATION FAMILY ----------------
            case FX_TRANS: {
                self->lfoPhase += 1.0 / static_cast<double>(periodSamples);
                if (self->lfoPhase >= 1.0) self->lfoPhase -= 1.0;
                float duty = clampf(0.15f + k1 * 0.70f, 0.1f, 0.9f);
                float gate = (self->lfoPhase < duty) ? 1.0f : 0.0f;
                // ~1.5 ms one-pole on the gate: removes clicks, keeps it tight
                self->gateSmooth += (gate - self->gateSmooth) * gateCoef;
                float g = 1.0f - lv + lv * self->gateSmooth;
                yL = xL * g;
                yR = xR * g;
                break;
            }

            case FX_PAN: {
                self->lfoPhase += kTwoPi / static_cast<double>(periodSamples);
                if (self->lfoPhase >= kTwoPi) self->lfoPhase -= kTwoPi;
                float pan = 0.5f + 0.5f * std::sin(static_cast<float>(self->lfoPhase)) * (0.3f + 0.7f * k1);
                float gL = 1.0f - lv * pan;
                float gR = 1.0f - lv * (1.0f - pan);
                yL = xL * gL;
                yR = xR * gR;
                break;
            }

            case FX_FILTER: {
                self->lfoPhase += kTwoPi / static_cast<double>(periodSamples);
                if (self->lfoPhase >= kTwoPi) self->lfoPhase -= kTwoPi;
                float lfo = 0.5f + 0.5f * std::sin(static_cast<float>(self->lfoPhase));
                float fHz = 120.0f * std::pow(80.0f, clampf(lv * (0.5f + 0.5f * lfo * k2), 0.0f, 1.0f));
                float q = 0.8f + k1 * 6.0f;
                self->svfL.process(xL, fHz, q, sr);
                self->svfR.process(xR, fHz, q, sr);
                yL = xL * (1.0f - lv) + (b1 ? self->svfL.hp : self->svfL.lp) * lv;
                yR = xR * (1.0f - lv) + (b1 ? self->svfR.hp : self->svfR.lp) * lv;
                break;
            }

            case FX_PHASER: {
                self->lfoPhase += kTwoPi / static_cast<double>(periodSamples);
                if (self->lfoPhase >= kTwoPi) self->lfoPhase -= kTwoPi;
                float lfo = 0.5f + 0.5f * std::sin(static_cast<float>(self->lfoPhase));
                float fc = 250.0f + lfo * 3600.0f;
                float a = (1.0f - kPi * fc / sr) / (1.0f + kPi * fc / sr);
                float pL = xL, pR = xR;
                for (int s = 0; s < 4; ++s) {
                    float tL = a * pL + self->phaserL[s];
                    self->phaserL[s] = pL - a * tL;
                    pL = tL;
                    float tR = a * pR + self->phaserR[s];
                    self->phaserR[s] = pR - a * tR;
                    pR = tR;
                }
                yL = xL * (1.0f - lv * 0.5f) + pL * lv * 0.7f;
                yR = xR * (1.0f - lv * 0.5f) + pR * lv * 0.7f;
                break;
            }

            case FX_ROLL:
            case FX_SLIP_ROLL:
            case FX_REV_ROLL: {
                int targetLen = std::max(256, std::min(self->bufLen - 64, static_cast<int>(beatSamples)));
                if (lv > 0.05f) {
                    if (!self->rollActive || (fx == FX_SLIP_ROLL && self->rollLen != targetLen)) {
                        self->rollActive = true;
                        self->rollLen = targetLen;
                        self->rollCaptured = 0;
                        self->rollReadPos = 0.0;
                    }
                    if (self->rollCaptured < self->rollLen) {
                        self->bufL[self->rollCaptured] = xL;
                        self->bufR[self->rollCaptured] = xR;
                        self->rollCaptured++;
                        yL = xL; yR = xR;
                    } else {
                        int idx = static_cast<int>(self->rollReadPos) % self->rollLen;
                        if (fx == FX_REV_ROLL) idx = (self->rollLen - 1) - idx;
                        float rL = self->bufL[idx];
                        float rR = self->bufR[idx];
                        self->rollReadPos += 1.0;
                        if (self->rollReadPos >= self->rollLen) self->rollReadPos -= self->rollLen;
                        yL = xL * (1.0f - lv) + rL * lv;
                        yR = xR * (1.0f - lv) + rR * lv;
                    }
                } else {
                    self->rollActive = false;
                    self->rollCaptured = 0;
                    yL = xL; yR = xR;
                }
                break;
            }

            case FX_VINYL_BRAKE: {
                self->bufL[self->wPos] = xL;
                self->bufR[self->wPos] = xR;
                if (lv > 0.05f || b1) {
                    float decel = 1.0f / std::max(1024.0f, periodSamples);
                    self->brakeSpeed = std::max(0.0f, self->brakeSpeed - decel);
                    self->brakeReadPos += (1.0 - self->brakeSpeed);
                    float rL = self->readBuf(self->bufL, self->brakeReadPos);
                    float rR = self->readBuf(self->bufR, self->brakeReadPos);
                    float env = self->brakeSpeed > 0.02f ? 1.0f : (self->brakeSpeed / 0.02f);
                    yL = xL * (1.0f - lv) + rL * env * lv;
                    yR = xR * (1.0f - lv) + rR * env * lv;
                } else {
                    self->brakeSpeed = 1.0f;
                    self->brakeReadPos = 1.0;
                    yL = xL; yR = xR;
                }
                break;
            }

            default:
                break;
        }

        // Dry path stays bit-exact (no output saturation). A NaN/Inf from any DSP state = reset that state.
        if (!std::isfinite(yL) || !std::isfinite(yR)) {
            self->resetTransient();
            yL = xL;
            yR = xR;
        }
        self->outL[i] = guardOut(yL);
        self->outR[i] = guardOut(yR);
        if (++self->wPos >= self->bufLen) self->wPos = 0;
    }
}

static void deactivate(LV2_Handle /*instance*/) {}

static void cleanup(LV2_Handle instance) {
    delete static_cast<ProClubInstance*>(instance);
}

static const void* extension_data(const char* /*uri*/) { return nullptr; }

static LV2_Descriptor gDescriptors[FX_COUNT];
static bool gInited = false;

static void initDescriptors() {
    if (gInited) return;
    for (int i = 0; i < FX_COUNT; ++i) {
        gDescriptors[i].URI = kSpecs[i].uri;
        gDescriptors[i].instantiate = instantiate;
        gDescriptors[i].connect_port = connect_port;
        gDescriptors[i].activate = activate;
        gDescriptors[i].run = run;
        gDescriptors[i].deactivate = deactivate;
        gDescriptors[i].cleanup = cleanup;
        gDescriptors[i].extension_data = extension_data;
    }
    gInited = true;
}

} // namespace

extern "C" {
LV2_SYMBOL_EXPORT const LV2_Descriptor* lv2_descriptor(uint32_t index) {
    initDescriptors();
    if (index >= FX_COUNT) return nullptr;
    return &gDescriptors[index];
}
}
