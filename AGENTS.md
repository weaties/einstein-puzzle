# Einstein puzzle: agent guide

A photo becomes a 3D-printed jigsaw. Every piece is the same aperiodic monotile (curved Spectre by
default, or the hat). The puzzle comes with a box: the picture is on the lid, the answer key is
inlaid in the bottom in a contrasting colour, and by default the box is as small as the pieces
and a legible key allow (`--box wells` gives the older puzzle-sized box with stacking wells).
Everything goes into one Bambu Studio project, a plate per print, sliced for a Bambu Lab X2D with an AMS. One command does the whole job. This file says how to run it, how to
change it safely, and what has been learned. `README.md` is the short user-facing version.

## Skills (read the one that fits before starting)

| Task | Skill |
|---|---|
| Make a puzzle from a photo; explain a job's output | `.claude/skills/make-puzzle` |
| Test prints (piece fit, box fit) and recording the result | `.claude/skills/fit-test` |
| Changing the box, wells, packing or key (`box.py`) | `.claude/skills/evolve-box` |
| Filaments, colour plans, what to buy (`colour_plan.py`, `filaments.json`) | `.claude/skills/colour-plan` |
| Slicing and Bambu Studio CLI problems (`print_job.py`) | `.claude/skills/slicing` |
| The explainer page and the friend prompt (claude.ai artifacts) | `.claude/skills/explainer-page` |

## Layout

```
make_puzzle.py     the pipeline: photo -> colour plan -> relief -> pieces -> box/lid/key -> slice -> README
colour_plan.py     filament inventory, HueForge TD catalogue, swap solver, height map, colour prediction
shapes.py          puzzle outlines (square rectangle round oval hexagon heart), relief mesh
cut_puzzle.py      tiling + cutting (cut_pieces); still runs alone on a HueForge STL (older path)
einstein_tiles.py  hat and Spectre substitution tilings (do not edit without a reason)
box.py             loose box (key scale, layered packing, size search), wells box (stacking groups), key drawing
print_job.py       3MF -> Bambu Studio project (a plate per print) -> sliced G-code, via the hub's tools/bambu/slice.py
use_venv.py        imported first by the runnable scripts: restarts them under .venv/bin/python
filaments.json     what is on the shelf (name, printed colour, TD, owned)
explainer/         phone page + friend prompt (artifacts) and build.py, which regenerates their data
docs/              README figures (make_figures.py draws them from explainer/geom.json; no photo)
jobs/<name>/       one folder per run (git-ignored): print files, README, overview.png, pieces.json
photo/, test/      personal photos and old test material (git-ignored)
make_relief.py, make_print_job.py, make_test_stl.py   the first HueForge-STL workflow, kept working
```

## Rules

- **The photos are private.** `photo/`, `jobs/` and `explainer/photo.jpg` are git-ignored. Never commit
  them, never put them in the public maker hub (`~/src/solidcraft`), and never upload them anywhere
  unless asked. Artifacts start private to the owner; say so whenever one contains a photo.
- **Install nothing system-wide without asking.** Python packages go in `.venv` only; run everything as
  `.venv/bin/python …`.
- **Commit only when asked.** The remote is the private GitHub repo `weaties/einstein-puzzle`
  (branch `main`). Push only when asked, and check that nothing git-ignored or photo-derived is staged.
- **Verify with numbers, not "it ran".** Every `make_puzzle.py` run ends with checks (closed meshes after
  a 3MF round trip, every piece in the box's packing or its well, every key number legible, key
  contrast, box fits the bed, each plate's layer height, filament swaps in the G-code match the plan,
  the box changes filament only in its key layers). Read the `checks:` line, and
  on any change compare against the baseline in `evolve-box`. Look at `overview.png` before reporting.
- **Fit numbers are measured, not guessed.** Only the 0.4 mm piece gap is printed and confirmed. The
  box, lid and wells are not printed yet: say so whenever you quote them. Log each test print under
  *Fit* in `README.md`, and put general lessons (clearances that apply beyond this project) into the
  hub's `library/fits-and-fasteners.md`.
- **Keep the user informed.** A full slice takes about 5 minutes (geometry about 90 s, Bambu Studio the
  rest). Run long jobs in the background and say what is running.
- Units are mm. Geometry is centred on the puzzle outline's origin; x right, y up (top view).

## Outside dependencies

- **Bambu Studio 2.07** in /Applications. `print_job.py` and `make_print_job.py` load
  `~/src/solidcraft/tools/bambu/slice.py` (preset lookup, CLI path). If the hub moves, fix `HUB_SLICE`.
- **HueForge filament library** (read only), for TD values:
  `~/Library/Containers/com.thehueforge.hueforge/Data/Documents/HueForge/Filaments/` (`personal_library.json`,
  `Vendor Libraries/BambuLab.json`).
- **Python (in `.venv`):** manifold3d, shapely 2, trimesh, numpy, Pillow, svgwrite, matplotlib (key numbers).

## State (2026-12-22)

- **Done and verified on screen:**
  - Grey and colour plans, all six shapes, three piece sizes, Spectre and hat.
  - Edge pieces stack in the tile wells (`--box wells`).
  - The loose box (default): square, round and heart checked, round sliced as one three-plate project.
  - `--test N` fit-test slices.
  - The explainer page and the friend prompt.
- **Printed:** the four-piece Spectre fit test (0.4 mm gap, "fit together pretty well").
- **Not printed yet:** a box (loose or wells), a lid, a full puzzle. The next useful print is a box-fit coupon (see `fit-test`).
- **Machine state:** Bambu Studio has `ApplePersistenceIgnoreState` set, so a crash can't leave a
  hidden prompt that hangs headless slices (see `slicing`).
- **Open ideas:**
  - A smaller key for small pieces (the 3 mm numbers keep the 128-piece key at 0.87x).
  - A box coupon generator.
  - Stacks of 2 in the same footprint (needs about 71% floor coverage; see `evolve-box`).
  - Colour: the owned blue, red and silk green don't help portraits. The best shop set was Matte
    Charcoal, Basic Blue Gray, Matte Dark Brown and Matte Desert Tan.
  - Faster relief prints (the relief's height contours are most of the 12 h).
