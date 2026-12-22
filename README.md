# Einstein puzzle

**Turn a photo into a 3D-printed jigsaw where every piece is the same shape and the pattern never repeats.**

Each piece is an *einstein*: a single aperiodic monotile (the curved **Spectre** by default, or the
**hat**). The picture is printed HueForge-style, as a relief whose thickness changes the colour you
see, so the pieces have no stickers and no paint. The puzzle comes with its own box: the picture on
the lid, the answer key inlaid in the bottom, and tile-shaped wells inside that the pieces stack in.
One command does the whole job, from photo to sliced G-code for a Bambu Lab X2D with an AMS.

<p align="center">
  <img src="docs/tiling.svg" width="380" alt="A 200 mm square cut into 128 Spectre pieces; edge pieces in amber">
  &nbsp;
  <img src="docs/box.svg" width="380" alt="The box from above: 44 stacking wells">
</p>
<p align="center"><sub>Left: 200 mm square, 128 small Spectre pieces (amber = edge pieces). Right: its box, 210 × 210 mm,
with 35 tile wells (blue) and 9 wells for odd-shaped edge pieces (amber); pieces stack up to three deep.</sub></p>

<p align="center"><img src="docs/shapes.svg" width="780" alt="Round, hexagon, heart and oval puzzles"></p>

> **Agents:** start with [`AGENTS.md`](AGENTS.md) (Claude Code loads it through `CLAUDE.md`) and the
> skills in [`.claude/skills/`](.claude/skills/).

---

## What you get

For each photo, `make_puzzle.py` writes a folder `jobs/<name>/` containing three print jobs and a guide:

| Print | What it is | Example (200 mm square, 128 pieces) |
|---|---|---|
| **Pieces** | All the pieces on one plate, a relief with filament swaps at the planned heights | 12 h 16 m, 66 g |
| **Lid** | The whole picture on a thicker base, so you can see what you're building | 9 h 16 m, 97 g |
| **Box** | Stacking wells, a recess for the lid, and the key: a numbered map of the pieces inlaid in a second colour on the bottom face | 7 h 18 m, 165 g |

The job folder also has:
- **`README.md`**: which filament goes in which AMS slot, the print order, where the filament swaps
  happen, the box layout, and a `checks:` line.
- **`overview.png`**: the predicted picture, the box from above, and the key as it reads under the box.
- **Editable Bambu Studio projects** (`*.bambu.3mf`) and plain geometry (`puzzle.3mf`, `lid.3mf`,
  `box.3mf`).
- **`pieces.json`**: for each piece, its number, whether it's an edge piece, its area and volume,
  and which well it's stored in.

## Quick start

```sh
python3 -m venv .venv
.venv/bin/pip install manifold3d shapely trimesh numpy Pillow svgwrite matplotlib

# preview: geometry and pictures only, under a minute or two
.venv/bin/python make_puzzle.py photo/me.jpg --shape round --pieces medium --no-slice

# the real thing: also slices all three jobs (about 5 minutes)
.venv/bin/python make_puzzle.py photo/me.jpg --shape round --pieces medium
```

Open `jobs/<name>/overview.png` first, then follow `jobs/<name>/README.md` to load the AMS and print.
Keep your photos in `photo/`. It's git-ignored, and so are `jobs/` and `test/`.

### Options

| Option | Values | Default |
|---|---|---|
| `--colour` | `gray`: black, grey and white layers. `color`: the best match from filaments you own. Add `--shop` to also choose from Bambu PLA Basic and Matte and list what to buy | `gray` |
| `--shape` | `square` `rectangle` `round` `oval` `hexagon` `heart` | `square` |
| `--size` | longest side, mm | `200` |
| `--aspect` | width/height for `rectangle` and `oval` | the photo's, kept within 1.2 to 1.6 |
| `--pieces` | `small` (30 mm tiles, ~128 pieces at 200 mm), `medium` (42 mm, ~70), `large` (58 mm, ~35) | `small` |
| `--tile` | `spectre` or `hat` | `spectre` |
| `--edge` | `straight` (edge pieces cut to the outline) or `jagged` (whole tiles only) | `straight` |
| `--focus` | crop centre as fractions of the photo, `x,y` | `0.5,0.5` |
| `--max-colours` | AMS slots to use | `4` |
| `--gap` | total clearance between pieces, mm | `0.4` (printed and confirmed) |
| `--rotate` | rotate the tiling, degrees | `0` |
| `--test N` | fit test: slice only the N interlocking pieces nearest the middle (no lid, no box) | off |
| `--name`, `--no-slice` | job name; skip Bambu Studio | |

Your filaments are in **`filaments.json`**: name, printed colour, HueForge transmission distance (TD),
and whether you own it. Edit it to match your shelf.

## How it works

```
photo ─► colour plan ─► relief height map ─► outline + monotile tiling ─► cut pieces
                                                                               │
              slice (Bambu Studio CLI) ◄── box + wells + lid + key ◄── pack into stacks
```

1. **Colour plan** (`colour_plan.py`). Filaments are stacked thinnest-to-thickest by TD, the way
   HueForge does it. A solver picks the filaments (up to `--max-colours`) and the layer heights to swap
   at, so that the predicted print best matches the photo. Grey mode uses black, grey and white. Colour
   mode searches what you own, and with `--shop` it searches the shop as well.
2. **Relief** (`shapes.py`). The photo is cropped to the outline and turned into a height map at
   0.08 mm layers. Taller areas let less of the dark base show through, so they look lighter.
3. **Tiling and cutting** (`einstein_tiles.py`, `cut_puzzle.py`). A substitution tiling of Spectres
   or hats covers the outline. Each tile becomes a piece with a 0.4 mm gap. Edge tiles are clipped to
   the outline, and slivers under 0.35 of a tile are merged into a neighbour.
4. **Packing** (`box.py`). The trick: an edge piece is its tile with the border cut off. Turned the
   way its tile sits, it fits inside a whole-tile well. So edge pieces stack in the same wells as
   interior pieces instead of each needing a pocket of its own. Edge pieces that took over a
   neighbour's sliver share a few extra wells, each shaped as the union of their outlines. The box
   keeps the smallest footprint the lid allows and uses the shallowest stacks that fit: three high for
   most 200 mm puzzles, so the box is 12.8 mm tall. A pocket for every edge piece made it 20.8 mm.
5. **Key**. The box's bottom face carries a numbered map of the pieces, inlaid in a second filament
   in the first two layers only. That means three filament changes, at 0.2, 0.4 and 0.6 mm.
6. **Slicing** (`print_job.py`). Each 3MF becomes a Bambu Studio project with the filament swaps at
   the planned layers, and the Bambu Studio CLI slices it to `.gcode.3mf`.

### Checks

Every run ends with a `checks:` line:
- Every mesh is closed after a 3MF round trip.
- Every piece sits inside its well, with at least the minimum wall between wells.
- The box fits the 256 × 256 mm bed.
- The filament swaps in the G-code match the colour plan.
- The box changes filament only in its key layers.

If any check fails, the job is marked `PROBLEMS`. Don't print it.

## Fit (what's actually been printed)

| Thing | Setting | Status |
|---|---|---|
| Piece to piece | 0.4 mm total gap | **Printed, fits well** (four-piece Spectre test, 2026-12-21) |
| Piece in well | 0.7 mm per side, 0.8 mm walls between wells | Not printed yet |
| Lid in box recess | see `box.py` | Not printed yet |

The next useful print is a box-fit coupon (see `.claude/skills/fit-test`). Until that's done, treat
the box and lid clearances as best guesses.

**Why not stacks of two?** Two high would need the wells to cover about 71% of the floor. A single
Spectre well fills only 82% of its convex hull, and neighbouring wells interlock, so a spread-out
layout needs about 1.4× spacing. Three high is the practical minimum at this footprint.

## Requirements

- **Bambu Studio 2.07** in `/Applications`. Slicing goes through the CLI via a preset helper in the
  maker hub (`~/src/solidcraft/tools/bambu/slice.py`; see `HUB_SLICE` in `print_job.py`).
- **HueForge** filament libraries are read, never written, for TD values.
- **Python 3.14** with the packages above, in `.venv` only.
- **Printer:** Bambu Lab X2D with an AMS (256 × 256 mm bed). Other printers need different presets.

## Repository layout

| Path | What |
|---|---|
| `make_puzzle.py` | the pipeline: photo → colour plan → relief → pieces → box/lid/key → slice → README |
| `colour_plan.py` | filament inventory, HueForge TD catalogue, swap solver, height map, colour prediction |
| `shapes.py` | puzzle outlines and the relief mesh |
| `cut_puzzle.py` | tiling and cutting; still runs alone on a HueForge STL (older path) |
| `einstein_tiles.py` | hat and Spectre substitution tilings |
| `box.py` | stacking groups, packing, the box body, the key drawing |
| `print_job.py` | 3MF → Bambu Studio project → sliced G-code |
| `filaments.json` | what's on the shelf |
| `explainer/` | an animated phone page and a copy-ready "make one yourself" prompt (claude.ai artifacts), and `build.py`, which regenerates their data |
| `docs/` | README figures; regenerate with `.venv/bin/python docs/make_figures.py` |
| `.claude/skills/` | agent playbooks: make a puzzle, fit tests, evolving the box, colour plans, slicing, the explainer |
| `make_relief.py`, `make_print_job.py`, `make_test_stl.py` | the first workflow, which started from a HueForge STL; kept working |

## Ideas

- A generator for a box-fit coupon.
- Better portrait colours. The best shop set so far: Matte Charcoal, Basic Blue Gray, Matte Dark
  Brown, Matte Desert Tan.
- Faster relief prints. The height contours take most of the 12 hours.

## Credits

The hat and the Spectre are by David Smith, Joseph Samuel Myers, Craig S. Kaplan and Chaim
Goodman-Strauss: *An aperiodic monotile* (2023) and *A chiral aperiodic monotile* (2023).
