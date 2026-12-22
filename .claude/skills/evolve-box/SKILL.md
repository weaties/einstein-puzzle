---
name: evolve-box
description: Use when changing the box, wells, stacking, packing, lid recess, finger notch or the key (box.py, and the frames in cut_puzzle.py), or when a box check fails. Explains how it works, what must stay true, and how to check a change against the baseline.
---

# Evolving the box

## How it works

1. **Tile frames** (`cut_puzzle.make_patch`, then `cut_pieces` → `res["frames"]`).
   - Each placed tile gets a 3×3 matrix taking the prototype tile to where it was placed.
   - Each piece takes the frame of the whole tile it overlaps most.
   - Checked to about 7 µm against the placed polygons.
2. **Stack groups** (`box.stack_groups`). Every piece is moved into the reference tile's frame
   (`Fref · inv(F_i)`).
   - **Interior pieces** fit inside the reference piece; so do edge pieces that are just a
     clipped tile. All of these share the tile well.
   - **Sliver pieces** (about 1 in 5 edge pieces) stick out, because they absorbed a neighbour's
     fragment: `clip_tiles` merges any clip under 0.35 of a tile area. They are grouped
     greedily into wells shaped as the union of their outlines, at most `tol=1.2` × the largest
     member's area.
3. **Layout** (`box.plan_layout`).
   - Margins are tried 3, 5, 8 … mm around the outline, then around its convex hull.
   - For each margin, stacks are tried 1, 2, 3 … high, and the first that packs wins. The order
     is footprint first, then height: the lid is the longest print, so a wider box is worse
     than a taller one.
   - The pieces of each group are spread evenly over its wells.
4. **Packing** (`box.pack`).
   - FFT raster correlation on a 0.5 mm grid, 24 rotations (then 12 if that fails),
     bottom-left placement.
   - Only the item raster is grown, by 0.72 of a cell; obstacles are grown by `spacing`.
     Growing both sides wasted 0.4 mm per gap.
5. **Body** (`box.build_box`).
   - The deck is at `floor + per_well·t + well_extra`, and the lid recess runs from the deck to
     the top.
   - Each well is `count·t + well_extra` deep.
   - The finger notch is on the +x side.
   - The key is mirrored in x and cut `key_depth` into the bottom. Body and key are simplified at
     1 µm so the 3MF round trip stays closed.
6. **Placing a piece in its well:** `box.frame_to_well(frames, L.ref, i, well)` gives the affine
   transform. `make_puzzle.py` uses it to check that every piece lies inside its well, and the
   explainer animation uses it too.

## Invariants (the checks in `make_puzzle.py` enforce these)

- Every piece has exactly one well.
- Each piece, moved by `frame_to_well`, lies inside its well's outline minus the clearance.
- Wells are at least `spacing` apart and inside the container.
- The box fits the 256 × 256 bed minus 10 mm.
- Box, key and lid are closed manifolds, also after re-reading the 3MF.
- The box G-code changes filament only in the key layers (z ≤ `key_depth` + one layer).

## Baseline: check a change against it

Run these without slicing (about 90 s each; they can run in parallel), then compare:

```
for s in "square small spectre" "round medium spectre" "heart large spectre" "hexagon small spectre" \
         "oval large spectre" "square small hat"; do set -- ${=s}
  .venv/bin/python make_puzzle.py photo/original.jpg --shape $1 --pieces $2 --tile $3 --name s-$1-$3 --no-slice \
    2>&1 | tr '\r' '\n' | grep -E "stacks:|  packs|^box:|checks:|PROBLEMS"; done
```

| Job | Pieces | Wells | Stack | Box |
|---|---|---|---|---|
| square small spectre | 128 | 44 | 3 | 210 × 210 × 12.8 |
| round medium | 52 | 19 | 3 | 210 × 210 × 12.8 |
| heart large | 17 | 7 | 3 | 210 × 191 × 12.8 |
| hexagon small | 82 | 30 | 3 | 210 × 183 × 12.8 |
| oval large | 19 | 10 | 2 | 210 × 160 × 10.4 |
| square small hat | 119 | 61 | 2 | 210 × 210 × 10.4 |

Sliced, square small: box 7 h 18 m, 165 g. The earlier box, with a pocket per edge piece, was
20.8 mm tall, 8 h 6 m and 204 g.

A change that makes any row worse needs a reason. For the box, slice one full job and read the
`box:` line.

## Tried, and why it didn't help

- **Wells laid out as a spread tiling:** neighbouring Spectres interlock, so keeping 0.8 mm walls
  needs ×1.4 spacing. No better than greedy.
- **Interlocked pairs of wells:** a single well already fills 82% of its convex hull, and a pair
  doesn't improve on that.
- **"Most contact" placement instead of bottom-left:** packed worse (57 vs 60 of 66).
- **Stacks of 2 for the 128-piece square:** need about 71% of the floor; it gets to 60 of 66
  wells. A 226 mm box does fit stacks of 2, but the lid grows with it.

## Ideas not tried

- Randomised orderings with restarts.
- A 0.35 mm raster.
- Smaller `pocket_clear` once the coupon confirms it.
- Thinner floor (2.0 → 1.6 mm).
- Hollowing the solid deck.
- A label on each sliver well.
