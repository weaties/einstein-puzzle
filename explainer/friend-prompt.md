# Build me a photo → "einstein tile" jigsaw puzzle maker, with its own box

I want a tool that turns a photo into a 3D-printed jigsaw puzzle where every piece is the same
aperiodic monotile (the Spectre, or the hat), plus a box to store it: the picture on the lid, the
answer key on the bottom, and wells inside that the pieces stack in. A friend built one and it works.
Below is their design and what they learned. Treat it as a reference, not a spec: fit the
tool to my printer, my materials and the way I like to work.

## Step 1: interview me before you build anything

Ask me a few questions at a time and wait for my answers. Don't assume. Cover:

1. **Printer and slicer.** Make and model, bed size, nozzle, how it changes colour (automatic
   filament changer, manual swaps at a pause, a multi-tool head, or single colour only). Which
   slicer I use, and whether it has a command line you can drive.
2. **Filament.** What I have on the shelf (brand, colour), and whether I'm happy to buy more if
   it makes the picture better.
3. **How the picture is made.** Layered relief (light shines through thin layers of filament,
   with colour swaps at set heights, like HueForge), flat colour regions, or something else,
   like a printed photo glued on. Grey or colour.
4. **The puzzle.** Overall size and shape (square, rectangle, round, oval, hexagon, heart,
   other), piece size and difficulty, Spectre or hat tiles, and whether edge pieces are cut
   straight to the outline or stay whole tiles with a jagged edge.
5. **The box.** Do I want one? Lid style, key on the bottom, how the pieces are stored, any
   size limit.
6. **How I like to work.**
   - Language and tools I prefer, and whether I want one command, a step-by-step script, or a
     small app or web page.
   - How much you should explain and how often to check in.
   - Whether you may install things system-wide or must keep them in a project environment.
   - Where the files live, and whether to use git (and whether the repo is public).
7. **Privacy.** My photos are personal. Keep them and anything made from them out of any public
   repo or upload unless I say otherwise.

Then give me back a short plan (stages, what I'll be able to run, what I'll get out of it) and
wait for my OK.

## Step 2: build it in stages, and check each one with numbers

- **Start with a fit test.** Before any full puzzle, print a 4-piece test (four neighbouring
  pieces) to tune the gap between pieces on my printer. Ask me how the fit felt, record it, and
  use it.
- **Check results by measuring.** After each stage, check something you can measure: meshes
  are closed, piece areas add up, the filament swap heights in the sliced file match the plan,
  every piece fits its well, and the box fits the bed. "It ran" is not a check.
- **Show me pictures.** For every job, show a preview of the predicted print, the box layout
  and the key before anything prints.

## Reference design (what worked for my friend)

**Pipeline:** photo → colour plan → height map (relief) → tile and cut pieces → box, lid and
key → slice → README with what to load and print.

**Tiling**
- Spectre from its substitution system (Smith, Myers, Kaplan and Goodman-Strauss, 2023).
  - The curved-edge Spectre tiles without mirror images, and its curves make natural
    jigsaw interlocks.
  - The hat needs mirrored tiles. Those pieces go into storage face down.
- Grow the patch until it covers the outline. Try a few offsets and keep the best.
- Piece size is the tile's diameter: small 30 mm, medium 42 mm, large 58 mm.
- **Straight edges:** clip tiles to the outline, and merge any fragment smaller than 0.35 of a
  tile into the neighbour it shares the longest edge with. Drop slivers thinner than 0.6 mm.
- **Gap:** 0.4 mm total (0.2 mm per side) fitted well (PLA, 0.08 mm layers, Bambu X2D). Retest
  on my printer.
- **Numbers:** emboss a number on the back of each piece (0.4 mm deep, mirrored so it reads
  from below). It matches the key.

**Colour (layered relief)**
- Model each filament by its transmission distance (TD, from HueForge's library or measured).
  A layer of thickness t lets through 1 − exp(−3·t/TD) of its own colour over what's below.
  Composite in linear RGB.
- Search the filament sets, their order and the swap heights for the lowest colour error
  (Lab, with lightness weighted 2×).
  - Darkest filament at the bottom.
  - At least 3 layers per colour band.
  - A small penalty for each extra filament.
- **Grey:** black base, white from about 0.88 mm. Base 0.8 mm, top 2.4 mm, 0.08 mm layers.
- **Colour:** pick from what I own, and also say what to buy to do better.
- **Heights:** map each pixel to the nearest colour on the layer curve, smooth with a 3×3 median,
  and build a 0.25 mm grid mesh.
- **Libraries (Python):** manifold3d (3D booleans), shapely (2D), trimesh (files), Pillow,
  and matplotlib's TextPath for the numbers.

**Box**
- The footprint follows the puzzle outline plus a small margin.
  - The lid is the same relief on a 0.4 mm thicker base.
  - It drops into a recess with 0.35 mm per side of clearance and rests on the deck, with a
    finger notch to lift it.
- **Key idea, stacking edge pieces:** carry each tile's transform (prototype → placed) through
  the tiling. Moved back into its own tile's frame, an edge piece is the whole tile with the
  border cut off. It lies inside the whole tile, so it stacks in the same tile-shaped well as the
  interior pieces, aligned on the tile's remaining edges.
- About 1 in 5 edge pieces absorbed a neighbour's fragment and sticks out. Group those into a
  few wells shaped as the union of their outlines, capped at 1.2× a piece's area.
- **Wells:**
  - 0.7 mm clearance per side, 0.8 mm walls between wells.
  - Each well is as deep as its stack (pieces × thickness + 0.6 mm).
- **Packing:**
  - FFT raster correlation on a 0.5 mm grid, 24 rotations, bottom-left placement.
  - Grow only the item's raster, by 0.72 of a cell; growing both sides wastes space.
  - Then verify the gaps exactly with polygon distances.
- **Search:** smallest footprint first, then the shallowest stacks that pack.
  - 200 mm square, 128 pieces: stacks of 3, box 12.8 mm tall. A pocket per edge piece
    made it 20.8 mm.
  - Stacks of 2 need about 71% of the floor and don't pack, because the curvy wells waste
    space.
- **Key:** piece outlines (0.7 mm lines) and numbers, mirrored in X, inlaid 0.4 mm into the
  box bottom in a second filament (the first two layers).

**Slicing (they used Bambu Studio's command line; adapt to mine)**
- Put the filament changes in as per-layer custom G-code.
- Make the box body and the key **two parts of one object**. As separate objects, the slicer
  hung for over 25 minutes analysing the key's holes.
- Pieces and lid: 100% infill.
- Box: 0.2 mm layers, 8% gyroid infill, 2 walls.
- Speed up the inner walls and infill, but keep the outer-wall speed the fit test used.
- Clean up booleans: merge vertices closer than 1 µm, so meshes stay closed after saving
  and reloading the 3MF.
- **Expect long prints:** every height step in the relief becomes a wall. For 128 small
  pieces, that was about 12 h for the pieces, 9 h for the lid and 7 h for the box.

**Output per job:** a folder with the print files, a README (what to load in which slot, what
to print, the checks), and an overview image (lid preview, box layout, key).
