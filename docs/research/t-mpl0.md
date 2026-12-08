# T-MPL0: offline test of the Mix Point Link director

Generated 2026-12-08 02:22 by `analysis/t_mpl0.py run`. Plan: `plans/MIX-POINT-LINK.md`.
Pairs: **200** (140 auto-chosen sections, 60 random 'any section' choices; ~15 % ignore tempo on purpose). Rendered OK: 200, failed: 0.
Analysis used: the Pi's own stem-free analyzer (T0 run 2), i.e. the on-the-go case, not the PC/3090 path.

## Results

| Check | Result | Target | |
|---|---|---|---|
| Beat phase error between decks (our grids vs beat_this reference beats, n=199; 5 fall back to kick detection) | median 15.7 ms, p95 125.9 ms, max 221.1 ms; ≤ 20 ms: 58.8 % | 100 % ≤ 20 ms | FAIL |
| Bassline overlap outside the swap beat | 4 of 200 transitions, 4 beats total | 0 | FAIL |
| Start on a bar line per PulseCrate's downbeats (A out / B in / both) | 31.0 % / 25.5 % / 7.5 % | (info; independent check of our downbeats) | |
| Key fit at the chosen sections | auto 86.4 %, any 20.0 % | (info) | |
| Your listening check of 10 renders (`analysis/renders/t_mpl0/index.md`) | pending | approve | |

- Styles chosen by AUTO: bass_swap 18, blend 1, cut 114, echo 49, vocal_cut 3, vocal_sustain 15.
- Vocal clashes flagged: 23.
- Render time per pair (22 kHz mono, PC): median 3.3 s.

Worst phase errors (pair n, style, error, A/B grid offsets):

- n=166 echo 221.1 ms (A -194.6 ms, B 26.6 ms), gap 0.0 %
- n=180 echo 213.1 ms (A -202.1 ms, B 11.0 ms), gap 1.43 %
- n=84 cut -195.8 ms (A -7.1 ms, B -202.9 ms), gap 2.17 %
- n=107 cut -192.4 ms (A -6.1 ms, B -198.5 ms), gap 0.0 %
- n=94 cut -190.7 ms (A -17.7 ms, B -208.4 ms), gap 1.43 %
- n=60 cut 190.2 ms (A -206.9 ms, B -16.7 ms), gap 0.0 %
- n=13 cut 187.5 ms (A -206.9 ms, B -19.3 ms), gap 0.0 %
- n=143 echo 165.4 ms (A -13.4 ms, B 152.0 ms), gap 15.62 %
