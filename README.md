# Einstein puzzle

**Turn a photo into a 3D-printed jigsaw where every piece is the same shape and the pattern never repeats.**

Each piece is an *einstein*: a single aperiodic monotile (the curved **Spectre** by default, or the
**hat**). The picture is printed HueForge-style, as a relief whose thickness changes the colour you
see, so the pieces have no stickers and no paint. The puzzle comes with its own box, as small as it
can be: the picture on the lid, and the answer key (every piece's outline and number, in a
contrasting colour) inlaid in the bottom. One command does the whole job, from photo to one Bambu
Studio project with a plate per print, sliced for a Bambu Lab X2D with an AMS.

<p align="center">
  <img src="docs/tiling.svg" width="380" alt="A 200 mm square cut into 128 Spectre pieces; edge pieces in amber">
  &nbsp;
  <img src="docs/box.svg" width="380" alt="The box from above: 44 stacking wells">
</p>
<p align="center"><sub>Left: 200 mm square, 128 small Spectre pieces (amber = edge pieces). Right: the optional
<code>--box wells</code> box, 210 × 210 mm, with 35 tile wells (blue) and 9 wells for odd-shaped edge pieces (amber).
The default box is smaller and has no wells: see <a href="#the-box">The box</a>.</sub></p>

<p align="center"><img src="docs/shapes.svg" width="780" alt="Round, hexagon, heart and oval puzzles"></p>

> **Agents:** start with [`AGENTS.md`](AGENTS.md) (Claude Code loads it through `CLAUDE.md`) and the
> skills in [`.claude/skills/`](.claude/skills/).

---

## What you get

For each photo, `make_puzzle.py` writes a folder `jobs/<name>/` holding **one Bambu Studio project
with three plates** (`<name>.bambu.3mf`), the same project sliced (`<name>.x2d-0.4.gcode.3mf`), and a
guide:

| Plate | Print | What it is | Example (round, 200 mm, 52 medium pieces) |
|---|---|---|---|
| 1 | **Pieces** | All the pieces, a relief with filament swaps at the planned heights | 8 h 38 m, 54 g |
| 2 | **Lid** | The picture, cropped to the lid, on a thicker base | 3 h 14 m, 26 g (106 mm lid) |
| 3 | **Box** | A plain cavity for the pieces, a ledge for the lid, and the key: a numbered map of the pieces inlaid in the darkest filament in a box of the lightest | 1 h 54 m, 43 g (111 × 111 × 20 mm) |

The job folder also has:
- **`README.md`**: which filament goes in which AMS slot, the print order, where the filament swaps
  happen, the box layout, and a `checks:` line.
- **`overview.png`**: the predicted picture, the box from above, and the key as it reads under the box.
- Plain geometry (`puzzle.3mf`, `lid.3mf`, `box.3mf`).
- **`pieces.json`**: for each piece, its number, whether it's an edge piece, its area and volume,
  and where it's stored.

## Quick start

```sh
python3 -m venv .venv
.venv/bin/pip install manifold3d shapely trimesh numpy Pillow svgwrite matplotlib

# preview: geometry and pictures only, under a minute or two
.venv/bin/python make_puzzle.py photo/me.jpg --shape round --pieces medium --no-slice

# the real thing: also slices the three plates (a few minutes)
.venv/bin/python make_puzzle.py photo/me.jpg --shape round --pieces medium
```

Open `jobs/<name>/overview.png` first, then follow `jobs/<name>/README.md` to load the AMS. Open
`<name>.bambu.3mf` in Bambu Studio and print the plates one at a time.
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
| `--box` | `loose`: the smallest box, pieces lie loose inside. `wells`: puzzle-sized, a tile-shaped well per stack | `loose` |
| `--edge` | `straight` (edge pieces cut to the outline) or `jagged` (whole tiles only) | `straight` |
| `--focus` | crop centre as fractions of the photo, `x,y` | `0.5,0.5` |
| `--max-colours` | AMS slots to use | `4` |
| `--require` | filament names (comma-separated) the colour plan must use, overriding its per-filament penalty | off |
| `--one-plate` | pieces, lid and box on one plate, one print. Without `--size` it finds the largest puzzle that fits (about 3 minutes; 153 mm for a square with medium pieces). The box then prints in the picture's filaments, and its key is cut up into the dark base until the light filament shows | off |
| `--message` | a gift inscription, lines split by `\|`: a caption along the bottom of the lid's picture, white letters outlined in the darkest filament | off |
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
4. **Box** (`box.py`). See [The box](#the-box).
5. **Key**. The box's bottom face carries the solution: every piece's outline and number, mirrored so
   it reads correctly with the box turned over. It's inlaid in the darkest filament, the box is in the
   lightest, and a check requires at least 3:1 contrast. The key takes the first two layers only.
6. **Slicing** (`print_job.py`). One Bambu Studio project, a plate per print. The box plate gets its
   own 0.2 mm layers and sparse infill through per-object settings; the pieces and lid use 0.08 mm.
   Filament swaps go in per plate, and the Bambu Studio CLI slices all three plates into one
   `.gcode.3mf`.

### The box

**Default (`--box loose`): as small as it can be.** No wells: the pieces lie loose in a rounded
cavity, and the lid rests on a ledge at the top. Two things set the size:

- **The key.** It's the puzzle's map, shrunk as far as it goes while every number stays at least
  3 mm tall inside its piece. Numbers are squeezed to 80% width and may turn along a narrow piece.
  The few edge pieces too small for 3 mm even at full size get the largest number that fits, at least
  2 mm. The key usually sets the footprint: 128 small pieces carry three-digit numbers, so their key
  only shrinks to 0.87×; 52 medium pieces go to 0.47×.
- **The pieces.** For each candidate size, the packer lays the pieces flat, layer by layer, with
  1 mm between them, which proves they fit. The box is then as deep as those layers plus 1 mm. The
  size with the smallest outer volume wins, and the lid (and its picture) is cropped to match.

| Puzzle | Loose box | Volume | Wells box |
|---|---|---|---|
| Square, 128 small pieces | 195 × 195 × 10.8 mm | 408 cm³ | 210 × 210 × 12.8 mm, 564 cm³ |
| Round, 52 medium | 111 × 111 × 20.4 mm | 251 cm³ | 210 × 210 × 12.8 mm, 564 cm³ |
| Heart, 17 large | 91 × 82 × 25.2 mm | 186 cm³ | 210 × 191 × 12.8 mm, 513 cm³ |

**`--box wells`: every piece has a place.** The box is as big as the puzzle, with tile-shaped wells
the pieces stack in. The trick: an edge piece is its tile with the border cut off. Turned the way its
tile sits, it fits inside a whole-tile well, so edge pieces stack in the same wells as interior
pieces. Edge pieces that took over a neighbour's sliver share a few extra wells, each shaped as the
union of their outlines. Stacks are three high for most 200 mm puzzles.

### Checks

Every run ends with a `checks:` line:
- Every mesh is closed after a 3MF round trip.
- Loose box: every piece is in the packing, inside the cavity, at least 1 mm from its neighbours,
  and the cavity is deep enough. Wells box: every piece sits inside its well, with at least the
  minimum wall between wells.
- Every key number fits its piece at the size it needs, the key fits the bottom, and the key and
  box filaments contrast at least 3:1.
- The box fits the 256 × 256 mm bed.
- Each plate's G-code has the layer height it should, and the filament swaps match the colour plan.
- The box changes filament only in its key layers.

If any check fails, the job is marked `PROBLEMS`. Don't print it.

## Fit (what's actually been printed)

| Thing | Setting | Status |
|---|---|---|
| Piece to piece | 0.4 mm total gap | **Printed, fits well** (four-piece Spectre test, 2026-12-21) |
| Loose box | 1 mm between pieces in the packing, 1 mm headroom, 1.5 mm ledge for the lid | Not printed yet |
| Lid in box recess | 0.35 mm per side | Not printed yet |
| Lid snap (loose box) | 12 mm V ridge on front and back walls, 0.25 mm interference, groove 0.15 mm bigger | Not printed yet: too tight, the lid won't go in; too loose, no click |
| Key numbers | at least 3 mm tall, 80% width, inlaid 2 layers | Not printed yet |
| Piece in well (`--box wells`) | 0.7 mm per side, 0.8 mm walls between wells | Not printed yet |

The next useful print is a box-fit coupon (see `.claude/skills/fit-test`). Until that's done, treat
the box and lid clearances as best guesses.

**Wells box: why not stacks of two?** Two high would need the wells to cover about 71% of the floor. A single
Spectre well fills only 82% of its convex hull, and neighbouring wells interlock, so a spread-out
layout needs about 1.4× spacing. Three high is the practical minimum at this footprint.

## Requirements

- **Bambu Studio 2.07** in `/Applications`. Slicing goes through the CLI via a preset helper in the
  maker hub (`~/src/solidcraft/tools/bambu/slice.py`; see `HUB_SLICE` in `print_job.py`). If a slice
  hangs, see "Known traps" in `.claude/skills/slicing`.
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
| `box.py` | the loose box (key scale, layered packing, size search) and the wells box (stacking groups, packing), the key drawing |
| `print_job.py` | 3MF → Bambu Studio project (one plate per print) → sliced G-code |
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
