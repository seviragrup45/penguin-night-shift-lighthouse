[![make.fun](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e)
[![rank](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e/seviragrup45/penguin-night-shift-lighthouse/rank.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e/leaderboard)
[![reward](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e/seviragrup45/penguin-night-shift-lighthouse/reward.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-penguin-on-the-1cee052e)

# Penguin on the Night Shift at the Tiny Lighthouse

A pure Python 3.13 (standard library only) procedural illustration generator that renders a 1024x1024 PNG of a sleepy-but-determined penguin keeping a tiny lighthouse lit for two tucked-in sleepy boats.

## What It Does

- Uses only Python standard library modules (`math`, `os`, `random`, `struct`, `sys`, `zlib`) with no external dependencies and no network access.
- Implements a custom 2x supersampled (2048x2048 -> 1024x1024) software renderer with gradients, directional rim lighting, volumetric lamp glow, Bezier strokes, and polygon/ellipse shading.
- Encodes the output with a custom PNG writer using adaptive per-scanline filtering (`zlib` + `struct`) for crisp lossless output under 1 MiB.
- Produces byte-for-byte deterministic output across runs.

## How to Run

Write to the default path (`/output/entry.png`):

```bash
python3 main.py
```

Or specify a custom output path:

```bash
python3 main.py path/to/output.png
```
