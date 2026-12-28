---
name: fit-test
description: Use when tuning or checking how pieces fit each other or the box - a new printer, filament, nozzle or gap, a box coupon, or when the user reports how a test print fitted. Covers making the test, what to ask afterwards, and where to record it.
---

# Fit tests

Fit-critical numbers are measured, not remembered. Today only one is confirmed:

| Number | Value | Status |
|---|---|---|
| Gap between pieces (`--gap`, total) | 0.4 mm | **confirmed** 2026-12-21: four Spectre pieces, X2D, Bambu PLA Basic, 0.08 mm layers, "fit together pretty well" |
| Piece to well clearance (`BoxParams.pocket_clear`) | 0.7 mm/side | borrowed from the hub's tool-pocket test, not tried with pieces |
| Wall between wells (`BoxParams.spacing`) | 0.8 mm | not printed |
| Lid to recess (`BoxParams.lid_clear`) | 0.35 mm/side | not printed |
| Lid ledge, loose box (`BoxParams.ledge`) | 1.5 mm | not printed |
| Lid snap (`snap_interference`, `snap_slack`, `snap_len`) | 0.25 mm into the lid's path, groove 0.15 mm bigger, 12 mm | not printed: does it click, hold upside down, and come out with the finger notch? |
| Key numbers, loose box (`key_min_digit`, `key_digit_width`) | 3 mm tall, 80% wide, 2 layers | not printed: is a 3 mm squeezed number readable on the bottom face? |
| Key inlay (`key_depth`, `key_line`) | 0.4 deep, 0.7 lines | not printed |

## Piece fit

```
.venv/bin/python make_puzzle.py photo/<file> --pieces small --gap 0.4 --name fit-<what> --test 4
```

This slices the 4 pieces nearest the middle (an interlocking cluster) with the real filament swaps:
about 40 min and 2 g. It also writes the full geometry, so the box layout comes for free.

- **Several gaps:** run one job per gap (`--gap 0.3`, `0.4`, `0.5`) with distinct `--name`s.
- **Mark each set:** say which set is which, since the pieces aren't labelled with the gap.

## Box fit (not built yet)

The box, lid and wells are untested, and a full box is 7 h and about 165 g. Before printing one,
build a coupon:
- one tile well and one sliver well, a strip of deck, and a 40 mm square of lid recess;
- the key inlay on its underside;
- for a puzzle job whose pieces have been printed.

The way in is `box.py`'s `build_box`, called with a `Layout` holding two wells and a small recess.
Add it as `make_puzzle.py --box-test` and record it here when it exists.

## After the print: ask, then record

Ask:
- Do the pieces push together by hand and come apart without tools? Is the fit too tight, too
  loose, or right?
- Do they sit flush (no rocking)?
- Any elephant's foot on the bottom edge?
- For wells: does a stack of three drop in and lift out? Does the edge piece line up against
  the wall?

Record:
1. **`README.md` → *Fit*:** a dated line with the setup (printer, filament, layer height,
   gap/clearance) and the verdict in the user's words.
2. **The default:** if it changes, set `--gap` in `make_puzzle.py` or the field in `box.py` /
   `BoxParams`, with a comment carrying the date and the test name.
3. **General lessons:** clearances that hold beyond this puzzle go into the hub's
   `~/src/solidcraft/library/fits-and-fasteners.md`, one dated, calibrated line.
   - Never mention the photo there; the hub is public.
   - Committing the hub only when asked, and in its own repo.
4. **The table above:** update its status column.
