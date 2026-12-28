---
name: evolve-box
description: Use when changing the box, wells, stacking, packing, lid recess, finger notch or the key (box.py, and the frames in cut_puzzle.py), or when a box check fails. Explains how it works, what must stay true, and how to check a change against the baseline.
---

# Evolving the box

There are two boxes. `--box loose` (the default) is the smallest box that holds the pieces flat in
a few layers. `--box wells` is the puzzle-sized box with a tile-shaped well per stack. Both have
the picture lid on top and the solution key inlaid in the bottom.

## The loose box (default)

1. **Key scale** (`box.key_needs`, `key_min_scale`). The key is the puzzle's map, shrunk. Every
   number must fit inside its piece at `key_min_digit` (3 mm cap height), squeezed to
   `key_digit_width` (0.8) and turned along the piece if that fits better. A tiny edge piece that
   can't take 3 mm even at full size gets the largest number that fits there, at least
   `key_floor_digit` (2 mm). A binary search finds the smallest scale where every number still fits.
   For most puzzles **the key sets the footprint**: small pieces carry 3-digit numbers, so their
   key barely shrinks.
2. **Shapes to pack** (`canonical_items`). Each piece is turned into the reference tile's frame (as
   for the wells). Every piece that lies inside the whole tile is packed as the whole tile: a single
   shape, so the FFT kernels are shared and a failed placement isn't retried.
3. **Size** (`plan_loose`). The cavity is a rounded rectangle centred on the key. The smallest
   cavity is the one where the key (line width included, 1 mm margin, rounded corners) fits under
   the floor. It then tries ×1.0 … ×3.0 of that. For each size, `pack_layers` fills layer after
   layer (`loose_gap` 1 mm between pieces, 12 turns). The box is `floor + layers·t + headroom +
   lid + headroom` tall. The size with the smallest **outer volume** wins. A size whose area bound
   can't beat the best so far is skipped.
4. **Body** (`build_loose_box`):
   - The cavity runs from the floor to the deck.
   - The lid recess (cavity + `ledge`) runs from the deck to the top, so the lid rests on a 1.5 mm
     ledge.
   - The finger notch is on +x.
   - The key is mirrored, inlaid `key_depth`.
5. **Lid**: the photo cropped to the lid's aspect around `--focus` (`crop_box`), not the puzzle's
   framing.
6. **Lid frame, snap and message**:
   - The lid's picture has a full-height frame (`lid_frame` 2 mm, in the lightest filament), so
     its edge is solid all round (a dark picture edge would otherwise be 0.8 mm tall).
   - Snap (`add_snaps`, loose box only): a V ridge, 12 mm long, centred on the recess's front and
     back walls (the finger notch is on +x), reaching `snap_interference` 0.25 mm into the lid's
     path; a groove `snap_slack` 0.15 mm bigger in the lid's edge. Seated, box and lid don't
     overlap (checked: 0 mm³; an ungrooved lid would overlap the ridges by 1 mm³). **Not printed
     yet**: the interference is a guess. Print a coupon before trusting it.
   - Message (`--message`, `make_puzzle.caption`): drawn into the lid's sampled picture before
     the height map, white with a black outline, 3.5–7 mm caps, along the bottom inside the
     frame. It was on the box (front wall, floor) and under the lid before 2026-12-23; the user
     wants it only in the lid's picture. On one plate a box message could only be same-colour
     anyway (the box's one colour change belongs to the key).
7. **One plate** (`--one-plate`, in `make_puzzle.py`): `P.key_depth` becomes the height of the first
   light box layer's bottom, and the floor grows to at least `key_depth + 1.2`.
   Plate layout: the assembled puzzle beside the lid and box if it fits (3 mm apart),
   else the lid and box first and each piece packed one by one (1 mm apart, 0.5 mm grid)
   (`pack_plate`). Without `--size`, `plate_fit` tries sizes in 2D (`cut_puzzle.tile_2d`, `plan_loose`,
   `pack_plate`): it steps up from 2 tiles until one fits, bisects, then tries 3 mm above, since the
   tiling and box change with size and fitting is not monotonic (150 mm fails, 151 and 153 fit).
8. **Colours**: the body is in the lightest AMS filament and the key in the darkest. A check
   requires a luminance contrast ratio of at least `key_min_contrast` (3:1).

Checks:
- Every piece is in the packing, inside the cavity, at least `loose_gap` from its neighbours.
- The cavity is deep enough for the layers.
- Every key number fits at its needed height, and the key is inside the bottom.
- The key contrast is at least 3:1.
- The usual manifold, bed and swap checks.

**Not printed yet:** `loose_gap`, `loose_headroom`, `ledge` and the 3 mm digit size are first
guesses.

### Baseline (loose)

| Job | Pieces | Key scale | Layers | Box | Volume |
|---|---|---|---|---|---|
| square small spectre | 128 | 0.87 | 2 (63, 65) | 195 × 195 × 10.8 | 408 cm³ |
| round medium spectre | 52 | 0.47 | 6 | 111 × 111 × 20.4 | 251 cm³ |
| heart large spectre | 17 | 0.30 | 8 | 91 × 82 × 25.2 | 186 cm³ |

The wells box for the same three is 564, 564 and 513 cm³. The heart's key reached the search's
lower bound (0.30), so its footprint is set by the pieces themselves.

## The wells box (`--box wells`)

### How it works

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

## Baseline (wells): check a change against it

Run these without slicing (about 90 s each; they can run in parallel), then compare:

```
for s in "square small spectre" "round medium spectre" "heart large spectre" "hexagon small spectre" \
         "oval large spectre" "square small hat"; do set -- ${=s}
  .venv/bin/python make_puzzle.py photo/original.jpg --shape $1 --pieces $2 --tile $3 --box wells --name s-$1-$3 --no-slice \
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
