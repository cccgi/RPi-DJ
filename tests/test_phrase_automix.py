import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from rpidj_analysis import automix, director, mpl, phrase  # noqa: E402


def sec(kind, s, e, voc=False, key="8A"):
    return {"kind": kind, "label": kind, "start_sec": s, "end_sec": e, "has_vocals": voc, "camelot_key": key}


BAR = 240 / 128.0
SECS = [sec("intro", 0, 16 * BAR), sec("drop", 16 * BAR, 48 * BAR, True), sec("outro", 48 * BAR, 64 * BAR)]
G = phrase.Grid(128.0, 0.0, 64 * BAR)


class PhraseTests(unittest.TestCase):
    def test_lines_on_bars(self):
        for ln in phrase.phrase_lines(SECS, G, 8):
            self.assertEqual(ln["beat"] % 4, 0)

    def test_meter(self):
        m = phrase.phrase_meter(4 * BAR + 0.1, SECS, G, 8)
        self.assertEqual((m["bar"], m["next"], m["bars_to_next"]), (5, "DROP", 12))

    def test_sync_whole_beats(self):
        r = phrase.phrase_sync(3 * BAR + 0.37, SECS, G, 1 * BAR + 0.12, SECS, G)
        self.assertIsInstance(r["delta_beats"], int)
        self.assertEqual(r["commands"][0][1], "beatsync")

    def test_loop_contains_position(self):
        t = 21.3 * BAR
        lp = phrase.phrase_loop(t, SECS, G, 4)
        self.assertTrue(lp["loop_in_sec"] <= t < lp["loop_out_sec"])

    def test_exit_on_jump(self):
        self.assertEqual(phrase.exit_loop_on_jump(50.0, 10.0, 20.0, True)[0][1], "loop_exit")
        self.assertEqual(phrase.exit_loop_on_jump(15.0, 10.0, 20.0, True), [])


class AutomixTests(unittest.TestCase):
    def setUp(self):
        self.A = mpl.TrackView("a", 128, np.arange(0, 600, 60 / 128), 0.0, 64 * BAR, SECS, 6.0)
        self.B = mpl.TrackView("b", 127, np.arange(0, 600, 60 / 127), 0.0, 64 * 240 / 127, SECS, 6.5)

    def test_smart_match_prefers_key_and_tempo(self):
        deck = {"id": "a", "bpm": 128, "energy": 6, "key_last": "8A"}
        r = automix.smart_match(deck, [{"id": "x", "bpm": 128, "energy": 6.5, "key_first": "8A"},
                                       {"id": "y", "bpm": 140, "energy": 9, "key_first": "3B"}])
        self.assertEqual(r[0]["id"], "x")

    def test_plan_next_and_director(self):
        for stems in (False, True):
            p = automix.plan_next(self.A, self.B, stems=stems)
            self.assertIsNotNone(p)
            d = director.Director(p, b_native_bpm=127.0)
            self.assertTrue(d.prepare(64 * 240 / 127))
            cmds = []
            for b in np.arange(-2, p["blend_beats"] + 40, 0.1):
                cmds += d.tick(float(b))
            keys = {(g, k) for g, k, _ in cmds}
            self.assertIn(("[Channel2]", "play"), keys)
            self.assertIn(("[Channel1]", "play"), keys)
            self.assertNotIn(("[Master]", "crossfader"), keys)

    def test_b_lands_on_full_levels(self):
        for style in ("bass_swap", "blend", "vocal_cut", "drum_cut", "cut", "echo"):
            for stems in (False, True):
                p = automix.plan_next(self.A, self.B, style=style, stems=stems)
                d = director.Director(p)
                last = {}
                for b in np.arange(-1, p["blend_beats"] + 20, 0.37):    # deliberately off-grid ticks
                    for g, k, v in d.tick(float(b)):
                        last[(g, k)] = v
                b_levels = {gk: v for gk, v in last.items() if "Channel2" in gk[0] and gk[1] in ("volume", "parameter1", "parameter2", "parameter3")}
                self.assertTrue(b_levels, style)
                self.assertTrue(all(v == 1.0 for v in b_levels.values()), (style, stems, b_levels))
                a_levels = {gk: v for gk, v in last.items() if "Channel1" in gk[0] and gk[1] in ("volume", "parameter1", "parameter2", "parameter3")}
                self.assertTrue(all(v == 1.0 for v in a_levels.values()), ("A not reset", style, stems, a_levels))
                self.assertEqual(last.get(("[Channel1]", "play")), 0.0, style)

    def test_b_bass_killed_before_b_is_audible(self):
        from rpidj_analysis import mpl as _mpl
        for style in ("bass_swap", "blend", "vocal_cut", "drum_cut"):
            p = automix.plan_next(self.A, self.B, style=style)
            au = p["automation"]
            g = np.arange(-4.0, 2.0, 0.01)
            bass_level = _mpl.curve(au["b_vol"], g) * _mpl.curve(au["b_low"], g)
            # B's bass only arrives at the swap; in the first 2 beats it must stay (near) silent
            self.assertLess(float(bass_level.max()), 0.02, style)

    def test_finishes_on_b_clock_after_a_stops(self):
        for style in ("bass_swap", "echo"):
            p = automix.plan_next(self.A, self.B, style=style)
            d = director.Director(p, b_native_bpm=130.0)
            n = p["blend_beats"]
            stopped_at = None
            b = -1.0
            while b < n + 200 and not d.done():
                a = b if stopped_at is None else stopped_at       # A's clock freezes once A is stopped
                cmds = d.tick(a, b)
                if any(g == "[Channel1]" and k == "play" and v == 0.0 for g, k, v in cmds):
                    stopped_at = a
                b += 0.25
            self.assertIsNotNone(stopped_at, style)
            self.assertTrue(d.done(), f"{style}: director never finished on B's clock")

    def test_soft_takeover(self):
        p = automix.plan_next(self.A, self.B)
        d = director.Director(p)
        d.release("[Channel2]", "volume")
        cmds = sum((d.tick(float(b)) for b in np.arange(0, 20, 0.5)), [])
        self.assertNotIn("volume", [k for g, k, _ in cmds if g == "[Channel2]"])


if __name__ == "__main__":
    unittest.main()
