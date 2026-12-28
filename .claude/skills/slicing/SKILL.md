---
name: slicing
description: Use when a Bambu Studio slice fails, hangs, is slow, puts filament changes in the wrong place, or when changing print settings, speeds, infill or printers in print_job.py.
---

# Slicing (print_job.py → Bambu Studio CLI)

Two entry points:
- **`print_job.build_project(plates, filaments, out_dir, name, layer, first, …, extra, bed)`**: what
  `make_puzzle.py` uses. One Bambu Studio project, a plate per print (1 pieces, 2 lid, 3 box), and the
  same project sliced. Each plate is `{"name", "objs", "groups", "changes", "object_filament",
  "object_settings"}`. Returns per plate the time, grams, layers, layer heights and tool changes.
- **`print_job.build_job(objs, …)`**: a single-plate job. Used by `--test N`.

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
4. **Plates** (`build_project`):
   - The plain 3MF carries `Metadata/model_settings.config` with a `<plate>` per print and each
     object's `model_instance`. Objects sit at Bambu's plate offsets: plates form a grid of
     `ceil(sqrt(n))` columns, 1.2 bed sizes apart, rows going toward −y (`plate_origin`).
   - Don't add `<metadata name="Application">BambuStudio…` to that plain 3MF: the CLI then treats it
     as its own project, expects files that aren't there, and segfaults.
   - Per-object settings (`layer_height`, `sparse_infill_density`, `wall_loops`, …) go on the object
     in `model_settings.config`. That's how the box plate gets 0.2 mm layers and 8% gyroid while
     the rest of the project is 0.08 mm and 100%. The G-code header still shows the global values;
     check the real layer heights (`read_plate(...)["layer_heights"]`).
   - The first layer height is project-wide (0.16 mm), so the box's layers are 0.16, 0.36, 0.56 …
     and its key ends at 0.36.
   - Filament changes: one `<plate>` block per plate in `custom_gcode_per_layer.xml`.

## Settings in use

| Job | Layers | Infill | Other |
|---|---|---|---|
| Pieces, lid | 0.08 mm (first 0.16) | 100% zig-zag | `FAST`: inner walls 200, sparse/internal solid 250, top 150 mm/s, accel 8000. Outer walls left at the preset's 60 mm/s, so the fit matches the test |
| Box | 0.20 mm (per-object), first layer 0.16 | 8% gyroid | 2 walls, 4 top, 3 bottom shells; body in the lightest slot, key in the darkest; `FAST` speeds too |
| `--test N` | as pieces | 100% | preset speeds (as the original fit test) |

Times for 128 small pieces: pieces 12 h 16 m, lid 9 h 16 m, box 7 h 18 m. Most of the relief time
is outer walls along the height contours (about 2 M moves). Wider layers or fewer swaps won't fix
that; a coarser `PITCH` or more smoothing of the height map might.

## Known traps

- **"Found G-code in unprintable area of multi-extruder printers"**: on the X2D the second nozzle
  can't reach x < 20.5 mm (`extruder_printable_area` in the machine preset), and an object there
  fails the slice. `print_job.printable_box()` reads the area that every nozzle reaches;
  `--one-plate` packs inside it.
- **`--one-plate`** follows from the trap below: every object on the plate gets the picture's
  filament changes, so the lid sits on the pieces' base (`lid_base_extra = 0`) and the box has no
  second filament. Its key is cut up into its bottom to just below the first box layer (0.16 +
  0.2·k mm) printed in the lightest filament, so that layer bridges over the key as its light
  ceiling. The box keeps 0.2 mm layers as a per-object setting on the 0.08 mm plate.
- **Per-layer filament changes vanish on a plate with a second filament.** Bambu Studio only
  applies them (`MultiAsSingle`) when every object on the plate uses one filament. A message
  inlaid under the lid, as a part or as a separate object, silently removed the picture's colour
  changes. So anything coloured on the lid must be part of its relief (the message is now a
  caption drawn into the picture). The swap check in `make_puzzle.py` catches this.

- **A headless slice hangs forever at "glfwInit Success".** After a Bambu Studio crash, macOS
  wants to ask "reopen windows?" at the next launch. Nobody sees that prompt in a CLI run, so the CLI
  waits on it (`sample <pid>` shows `promptToIgnorePersistentState` → `NSAlert runModal`). The fix
  (set 2026-12-22, with the user's OK): `defaults write com.bambulab.bambu-studio
  ApplePersistenceIgnoreState -bool YES`. Undo it with `defaults delete com.bambulab.bambu-studio
  ApplePersistenceIgnoreState`.
- **Give the CLI absolute paths.** Once AppKit starts (it does, to render the plate thumbnails),
  the CLI's working directory becomes `BambuStudio.app/Contents/Resources`, so `--outputdir .` writes
  into the app bundle.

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
