---
name: slicing
description: Use when a Bambu Studio slice fails, hangs, is slow, puts filament changes in the wrong place, or when changing print settings, speeds, infill or printers in print_job.py.
---

# Slicing (print_job.py → Bambu Studio CLI)

`print_job.build_job(objs, filaments, out_dir, name, layer, first, infill, infill_pattern, changes,
object_filament, printer, extra, groups)` takes a list of `(name, trimesh)` objects and returns the
time, grams, layer count and the tool changes found in the G-code.

## How it works

1. **Presets:** printer, process and filament presets come from the hub's
   `~/src/solidcraft/tools/bambu/slice.py`.
   - The printer is the one selected in Bambu Studio.
   - The only 0.08 mm process on the X2D is "0.08mm High Quality @BBL X2D".
   - The filament is PLA Basic, one per AMS slot, with every filament mapped to nozzle 1.
   - The prime tower is off.
2. **Two passes:** slice the plain 3MF, then edit the project, then slice again.
   - Filament changes go into `Metadata/custom_gcode_per_layer.xml` (type 2,
     `MultiAsSingle`). `z` is the top of the first layer printed in the new filament.
   - Object and part filaments go in as `extruder` metadata in `model_settings.config`.
3. **Settings:** values that the process preset stores as lists must be set as `[v] * len`.

## Settings in use

| Job | Layers | Infill | Other |
|---|---|---|---|
| Pieces, lid | 0.08 mm (first 0.16) | 100% zig-zag | `FAST`: inner walls 200, sparse/internal solid 250, top 150 mm/s, accel 8000. Outer walls left at the preset's 60 mm/s, so the fit matches the test |
| Box | 0.20 mm | 8% gyroid | 2 walls, 4 top, 3 bottom shells; body in the lightest slot, key in the darkest |
| `--test N` | as pieces | 100% | preset speeds (as the original fit test) |

Times for 128 small pieces: pieces 12 h 16 m, lid 9 h 16 m, box 7 h 18 m. Most of the relief time
is outer walls along the height contours (about 2 M moves). Wider layers or fewer swaps won't fix
that; a coarser `PITCH` or more smoothing of the height map might.

## Known traps

- **The box and its key must be one object with two parts** (3MF `components`,
  `write_3mf(..., groups={"box": ["box body", "key"]})`). Bambu names the parts `box` and `box_2`.
  As separate objects the slice hung for over 25 minutes analysing the key's holes as overhangs;
  as one object it takes about 60 s.
- **Don't name a part the same as its group.** The body part is called "box body" for that reason.
- **The part regex must match the whole `<metadata … />` tag.** Inserting inside the tag breaks
  `model_settings.config` and the project won't load.
- **Never `pkill -f` a pattern.** It once killed a running job's slicer. Kill the PID you started.
- **Tool-change check:** on the box, the changes are at 0.2, 0.4 and 0.6 (key, body, key, body as
  layers alternate). That's correct; the check only requires z ≤ `key_depth` + one layer.

## Another printer

Pass `printer=` through, or select it in Bambu Studio. Check that it has a 0.08 mm process, a bed
big enough for the box (the layout uses `BED` in `make_puzzle.py`, 256 × 256), and enough AMS
slots for the plan. Rerun a `--test 4` job before trusting the gap on it (see `fit-test`).
