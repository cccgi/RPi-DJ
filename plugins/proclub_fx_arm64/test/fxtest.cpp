// RPi-DJ test harness for proclub_fx.so — loads the plugin exactly like an LV2 host (lv2_descriptor).
// Build: g++ -O2 -std=c++17 test/fxtest.cpp -o build/fxtest -ldl   Run: build/fxtest build/proclub_fx.lv2/proclub_fx.so
#include <lv2/core/lv2.h>
#include <dlfcn.h>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

static const double SR = 44100.0;
static const int BLK = 512;
static int fails = 0;
#define CHECK(c, ...) do { if (!(c)) { ++fails; std::printf("  FAIL " __VA_ARGS__); std::printf("\n"); } } while (0)

static long rssKb() {
    FILE* f = std::fopen("/proc/self/status", "r"); char l[256]; long kb = 0;
    while (f && std::fgets(l, sizeof l, f)) if (!std::strncmp(l, "VmRSS:", 6)) kb = std::atol(l + 6);
    if (f) std::fclose(f);
    return kb;
}

struct Inst {
    const LV2_Descriptor* d; LV2_Handle h; float ctl[11];
    std::vector<float> inL, inR, outL, outR;
    Inst(const LV2_Descriptor* desc) : d(desc), inL(BLK), inR(BLK), outL(BLK), outR(BLK) {
        h = d->instantiate(d, SR, "", nullptr);
        for (float& c : ctl) c = 0.5f;
        ctl[4] = 120.0f;          // bpm
        d->connect_port(h, 0, inL.data()); d->connect_port(h, 1, inR.data());
        d->connect_port(h, 2, outL.data()); d->connect_port(h, 3, outR.data());
        for (int p = 4; p < 11; ++p) d->connect_port(h, p, &ctl[p]);
        d->activate(h);
    }
    ~Inst() { d->deactivate(h); d->cleanup(h); }
};

// Test signal: kick-ish bursts at 120 BPM + tones + noise, peak ~0.9
static void fill(Inst& in, long& t, bool dc = false) {
    static unsigned r = 1;
    for (int i = 0; i < BLK; ++i, ++t) {
        if (dc) { in.inL[i] = in.inR[i] = 0.5f; continue; }
        double ph = std::fmod(t, SR * 0.5) / SR;
        double kick = std::exp(-ph * 30.0) * std::sin(2 * M_PI * 55.0 * ph);
        r = r * 1664525u + 1013904223u;
        double nz = ((r >> 9) / 4194304.0 - 1.0) * 0.05;
        in.inL[i] = float(0.55 * kick + 0.3 * std::sin(2 * M_PI * 440.0 * t / SR) + nz);
        in.inR[i] = float(0.55 * kick + 0.3 * std::sin(2 * M_PI * 330.0 * t / SR) - nz);
    }
}

int main(int argc, char** argv) {
    if (argc < 2) { std::printf("usage: fxtest path/to/proclub_fx.so\n"); return 2; }
    void* so = dlopen(argv[1], RTLD_NOW);
    if (!so) { std::printf("dlopen: %s\n", dlerror()); return 2; }
    auto get = (LV2_Descriptor_Function)dlsym(so, "lv2_descriptor");
    std::vector<const LV2_Descriptor*> ds;
    for (uint32_t i = 0; const LV2_Descriptor* d = get(i); ++i) ds.push_back(d);
    std::printf("descriptors: %zu\n", ds.size());
    CHECK(ds.size() == 36, "expected 36 plugins");

    double worstPct = 0; std::string worstFx;
    for (auto* d : ds) {
        std::string name = std::string(d->URI).substr(15);
        // T1: level 0 -> bit-exact dry
        { Inst x(d); x.ctl[5] = 0.0f; long t = 0; bool exact = true;
          for (int b = 0; b < 200; ++b) { fill(x, t); x.d->run(x.h, BLK);
            for (int i = 0; i < BLK; ++i) if (x.outL[i] != x.inL[i] || x.outR[i] != x.inR[i]) exact = false; }
          CHECK(exact, "%s: level 0 is not bit-exact dry", name.c_str()); }
        // T2: level 1, every BEAT value 0..21, 3 s each: finite, bounded; CPU time
        double peak = 0, busy = 0, audio = 0;
        for (int combo = 0; combo < 6; ++combo)    // knobs 0 / 0.5 / 1 x buttons off / on
        for (int beat = 0; beat <= 21; ++beat) {
            Inst x(d); x.ctl[5] = 1.0f; x.ctl[6] = float(beat); long t = 0;
            const float kv = (combo % 3) * 0.5f, bv = combo >= 3 ? 1.0f : 0.0f;
            // port 6 = BEAT (BUILD family: knob1, which clamps 0..21 to 0..1), 7-8 = knobs, 9-10 = buttons
            x.ctl[7] = kv; x.ctl[8] = kv; x.ctl[9] = bv; x.ctl[10] = bv;
            for (int b = 0; b < int(2 * SR / BLK); ++b) {
                fill(x, t);
                auto a = std::chrono::steady_clock::now(); x.d->run(x.h, BLK);
                busy += std::chrono::duration<double>(std::chrono::steady_clock::now() - a).count();
                audio += BLK / SR;
                for (int i = 0; i < BLK; ++i) {
                    CHECK(std::isfinite(x.outL[i]) && std::isfinite(x.outR[i]), "%s beat %d: non-finite", name.c_str(), beat);
                    peak = std::max(peak, double(std::fabs(x.outL[i])));
                    peak = std::max(peak, double(std::fabs(x.outR[i])));
                }
            }
        }
        double pct = 100.0 * busy / audio;
        if (pct > worstPct) { worstPct = pct; worstFx = name; }
        std::printf("%-13s peak %.2f  cpu %.2f %% of one core\n", name.c_str(), peak, pct);
        CHECK(peak < 3.0, "%s: peak %.2f too hot", name.c_str(), peak);
    }

    // T3: re-enable after a gap -> ROLL records afresh (first block dry again), brake not stuck silent
    for (const char* nm : {"urn:proclub:fx:roll", "urn:proclub:fx:vinyl_brake"}) {
        const LV2_Descriptor* d = nullptr; for (auto* x : ds) if (!std::strcmp(x->URI, nm)) d = x;
        Inst x(d); x.ctl[5] = 1.0f; x.ctl[6] = 4; x.ctl[9] = 1.0f; long t = 0;
        for (int b = 0; b < 400; ++b) { fill(x, t); x.d->run(x.h, BLK); }
        std::this_thread::sleep_for(std::chrono::milliseconds(150));    // effect "switched off" in Mixxx
        fill(x, t); x.d->run(x.h, BLK);
        double eIn = 0, eOut = 0, diff = 0;
        for (int i = 0; i < BLK; ++i) { eIn += x.inL[i] * x.inL[i]; eOut += x.outL[i] * x.outL[i]; diff += std::fabs(x.outL[i] - x.inL[i]); }
        if (!std::strcmp(nm, "urn:proclub:fx:roll")) CHECK(diff == 0.0, "roll: after re-enable first block not dry (stale loop)");
        else CHECK(eOut > 0.25 * eIn, "vinyl_brake: silent after re-enable (stale brake)");
        std::printf("re-enable %s: out/in energy %.2f\n", nm + 15, eIn > 0 ? eOut / eIn : 0.0);
    }

    // T4: TRANS "1" beat at 120 BPM = 22050-sample gate cycle (BEAT index 4 on the rhythm scale)
    { const LV2_Descriptor* d = nullptr; for (auto* x : ds) if (!std::strcmp(x->URI, "urn:proclub:fx:trans")) d = x;
      Inst x(d); x.ctl[5] = 1.0f; x.ctl[6] = 4; long t = 0; std::vector<long> rises; float prev = 0; long n = 0;
      for (int b = 0; b < int(6 * SR / BLK); ++b) { fill(x, t, true); x.d->run(x.h, BLK);
        for (int i = 0; i < BLK; ++i, ++n) { float v = x.outL[i]; if (prev < 0.25f && v >= 0.25f) rises.push_back(n); prev = v; } }
      double per = rises.size() > 2 ? double(rises.back() - rises[1]) / double(rises.size() - 2) : 0;
      std::printf("trans 1 beat @120: period %.0f samples (want 22050)\n", per);
      CHECK(std::fabs(per - 22050) < 30, "trans period %.0f != 22050", per); }

    // T5: memory per instance
    { long a = rssKb(); std::vector<Inst*> v; for (auto* d : ds) v.push_back(new Inst(d));
      long b = rssKb(); std::printf("memory: %.2f MB per instance (36 instances = %.1f MB)\n", (b - a) / 1024.0 / 36, (b - a) / 1024.0);
      for (auto* p : v) delete p; }

    std::printf("worst cpu: %s %.2f %% of one core\nRESULT: %s (%d failures)\n", worstFx.c_str(), worstPct, fails ? "FAIL" : "PASS", fails);
    return fails ? 1 : 0;
}
