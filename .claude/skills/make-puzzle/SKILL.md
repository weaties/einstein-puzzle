---
name: make-puzzle
description: Use when the user gives a photo and wants a puzzle made, asks which filaments to load, what to print, or what a job's output means. Runs make_puzzle.py end to end and reports the result.
---

# Make a puzzle

1. **Ask only what is missing.** Defaults: grey, square, small pieces, 200 mm, Spectre, straight edges,
   loose box (`--box wells` for the puzzle-sized box with stacking wells).
   - **Grey or colour?** Colour only picks filaments marked `owned` in `filaments.json`. `--shop`
     lets it choose from Bambu's PLA Basic and Matte range and lists what to buy.
   - **Shape:** square, rectangle, round, oval, hexagon or heart. `--size` sets the longest side in
     mm; `--aspect` sets width/height for rectangle and oval.
   - **Pieces:** small has 30 mm tiles (128 pieces at 200 mm square), medium 42 mm (about 70),
     large 58 mm (about 35).
   - **One print?** `--one-plate` puts the pieces, lid and box on one plate. It needs a smaller
     puzzle. Leave out `--size` and it finds the largest that fits (153 mm for a medium square;
     about 3 minutes of 2D tries before the cutting). `plate.png` shows the layout; 150 mm
     doesn't. The box then has colour bands and a cut key (light lines on a dark bottom).
   - **Gift?** `--message "To …|from …|Christmas 2026"`: lines split by `|`. It becomes a caption
     along the bottom of the lid's picture (white, outlined in the darkest filament, 3.5–7 mm
     letters); nothing on the box or the pieces. Check it in `predicted_lid.png`.
   - **More filaments than the solver picks:** each extra filament must save 0.6 ΔE, so it often
     stops at 3. To use a set anyway: `--require "name,name,…"`, after comparing the predictions.
   - **Crop:** if the subject isn't centred, set `--focus x,y` as fractions of the photo.
     Look at the photo first.
2. **Put the photo in `photo/`** (git-ignored). Never in `jobs/` or `explainer/` under a tracked name.
3. **Preview first. It's fast, so run it in the foreground:**
   ```
   .venv/bin/python make_puzzle.py photo/<file> --colour gray --shape round --pieces medium --name <job> --no-slice
   ```
   Read `jobs/<job>/overview.png`: the lid prediction, the box layout and the key. Show the user.
   - **Colour jobs:** compare against `predicted_with_shopping.png` and mention it if it's clearly
     better.
   - **Crop:** if the crop or framing is wrong, fix `--focus`/`--aspect` and rerun.
4. **Slice. Run it in the background (about 5 min):** the same command without `--no-slice`.
   Then read the `checks:` line and `jobs/<job>/README.md`.
5. **Report:**
   - The AMS slot to filament table and whether anything must be bought.
   - The three plates of the one project, with time and grams.
   - The box size and volume; for the loose box, the key scale and the smallest number.
   - Any `PROBLEMS`.
   - That the box and lid fit is untested, until `fit-test` says otherwise.
   - The print order: a fit test first for any new gap or printer, then pieces, lid, box.
6. **Fit test:** for a different printer, filament or gap, add `--test 4` (the 4 middle pieces,
   about 40 min) and use the `fit-test` skill.

## Output, per job (`jobs/<job>/`)

| File | What |
|---|---|
| `README.md` | AMS loading, print table, filament change heights, box description, checks |
| `overview.png` | lid as predicted; box from above (loose: the first layer of the packing; wells: blue tile wells, orange sliver wells); key as it reads from below |
| `<job>.bambu.3mf` | one Bambu Studio project: plate 1 pieces, 2 lid, 3 box |
| `<job>.*.gcode.3mf` | the same, sliced: send a plate from Bambu Studio |
| `puzzle.3mf`, `lid.3mf`, `box.3mf` | plain geometry |
| `pieces.json` | per piece: number, edge, area, volume, centroid, `stored` (tile well or well N) |
| `colour.json`, `*_describe.txt` | the filament plan (HueForge describe format) |

## When it fails

- **`box: no loose box … fits the bed`** or **`… do not stack into a box that fits the bed`:** the pieces are too big for the bed at that
  size. Try a smaller `--size` or larger pieces.
- **`Bambu Studio failed`:** see the `slicing` skill. Never kill `bambu-studio` processes by pattern;
  that killed a running job once.
- **A check fails:** don't print. Find the cause (`evolve-box` for box checks, `slicing` for swap checks).
