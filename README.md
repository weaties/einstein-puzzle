# Einstein puzzle

Agents: start with `AGENTS.md` (Claude Code loads it through `CLAUDE.md`) and the skills in `.claude/skills/`.

Photo -> HueForge-style relief -> aperiodic-monotile jigsaw (curved Spectre or hat) -> a box where
every piece stacks in a tile-shaped well (edge pieces aligned on the edges of the tile they were cut
from), a picture lid, and the solution key on the
underside. Sliced for the Bambu X2D.

```
.venv/bin/python make_puzzle.py photo.jpg --colour gray  --shape square --pieces small
.venv/bin/python make_puzzle.py photo.jpg --colour color --shape round  --pieces medium [--shop]
```

| Option | Values |
|---|---|
| `--colour` | `gray` (neutral filaments you own) or `color` (best of what you own; `--shop` also picks from Bambu PLA Basic/Matte) |
| `--shape` | `square rectangle round oval hexagon heart`; `--size` = longest side, mm (200) |
| `--pieces` | `small` 30 mm tiles (the fit test), `medium` 42, `large` 58 |
| others | `--tile hat`, `--focus 0.4,0.3` (crop centre), `--aspect`, `--max-colours`, `--no-slice`, `--test 4` (fit test: the 4 middle pieces only) |

Output: `jobs/<name>/README.md` (AMS loading, print files, times, checks) and `overview.png`.
Your filaments: `filaments.json` (name, printed colour, HueForge TD). Edit it to match the shelf.

Files: `make_puzzle.py` (pipeline), `colour_plan.py` (filament/swap solver), `shapes.py` (outlines,
relief mesh), `cut_puzzle.py` (tiling and cutting; still runs alone on a HueForge STL), `box.py`
(packing, box, key), `print_job.py` (Bambu Studio CLI), `einstein_tiles.py` (hat and Spectre substitution).

Fit: 0.4 mm total gap between pieces fitted well (four-piece Spectre test, 2026-12-21). Wells use
0.7 mm per side (hub library: drop-in pocket on the X2D) and 0.8 mm walls between them. Not yet
printed: the box and lid.

Box packing: an edge piece is its tile clipped by the outline, so in its tile's own frame it lies
inside the whole tile and stacks in the same well as the interior pieces. About a fifth of the edge
pieces also took over a neighbour's sliver (clipped bits under 0.35 of a tile are merged); those
share wells shaped as the union of a few of them (at most 1.2 x a piece's area). The box keeps the
smallest footprint the lid allows and takes the shallowest stacks that pack there: 3 high for most
200 mm puzzles (box 12.8 mm tall, was 20.8 with a pocket per edge piece). 2 high would need about
71% of the floor and does not pack at that footprint (a single Spectre well fills only 82% of its
convex hull; a spread-out tiling of wells needs x1.4 spacing because neighbours interlock).
Sliced (s-square-spectre, 128 small pieces): box 7 h 18 m, 165 g (was 8 h 6 m, 204 g); the key is
still only the first two layers (black key, white body: three filament changes, at 0.2, 0.4, 0.6).
