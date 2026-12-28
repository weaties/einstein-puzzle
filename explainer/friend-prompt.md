# Build me a photo → "einstein tile" jigsaw puzzle maker, with its own box

I want a tool that turns a photo into a 3D-printed jigsaw puzzle where every piece is the same
aperiodic monotile (the Spectre, or the hat), plus a box to store it: the picture on the lid, the
answer key on the bottom, the box as small as the pieces allow, and an optional message for a gift.
A friend built one and it works.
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
5. **The box.** Do I want one? Lid style, key on the bottom, how the pieces are stored (loose
   in the smallest box, or in shaped wells), any size limit. Is it a gift: should it carry a
   message, and where?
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
  every piece fits the box, every key number is legible, and the box fits the bed. "It ran" is
  not a check.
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
  - A layered relief can only show colours along one stack from dark to light. Skin, browns
    and greys come out well; blue skies and bright accents turn into muted greys and tans.
    Tell me that before I buy filament.
  - Extra filaments give diminishing returns. On a colour portrait the error went 11.5 → 11.3 →
    10.7 for 3, 4 and 5 filaments. Show me the predictions side by side, and let me force a set
    when I care more about the result than the extra swaps.
- **Heights:** map each pixel to the nearest colour on the layer curve, smooth with a 3×3 median,
  and build a 0.25 mm grid mesh.
- **Libraries (Python):** manifold3d (3D booleans), shapely (2D), trimesh (files), Pillow,
  and matplotlib's TextPath for the numbers.

**Box, default: as small as possible, pieces loose**
- No wells. A rounded cavity, a 1.5 mm ledge the lid rests on, and the key on the bottom. The
  lid is the photo cropped to the lid's size, so the picture shrinks with the box.
- **The key sets the footprint.** It's the puzzle's map, shrunk as far as it goes while every
  number stays at least 3 mm tall inside its piece. Squeezing the digits to 80% width and letting
  a number turn along a narrow piece both help; a smaller margin barely does.
  - Small pieces carry 3-digit numbers, so their key barely shrinks (0.87× for 128 pieces).
    Medium pieces went to about 0.45×.
  - A few tiny edge pieces can't take 3 mm even at full size: give them the largest number that
    fits (not under 2 mm) and say so.
  - The key needs room for its line width and a margin, and a square key's corners must clear
    the box's rounded corners.
- **Prove the pieces fit:** for each candidate size, pack them flat, layer by layer (the same
  raster packer as below, 1 mm between pieces). Pack every piece that fits inside the whole tile
  as the whole tile: a single shape, so the packer's kernels are shared. Then the box is as deep as
  those layers plus 1 mm.
- Try sizes from the key's minimum up to about 3×. Keep the smallest **outer volume**, and skip
  sizes whose area bound can't beat the best so far.
- Results, 200 mm puzzles:

  | Puzzle | Box | Volume |
  |---|---|---|
  | 128 small | 195 × 195 × 11 mm | 408 cm³ |
  | 52 medium | 111 × 111 × 20 mm | 251 cm³ |
  | 17 large | 91 × 82 × 25 mm | 186 cm³ |

  The wells box below is 513 to 564 cm³ for the same three. The lid, the slowest print, shrinks
  a lot: a 106 mm lid took about 3 h, against 9 h for a 200 mm one.
- Box in the lightest filament, key in the darkest, with a check that they contrast at least 3:1.

**Gift message (optional)**
- A caption along the bottom of the lid's picture: draw it into the image before the height map,
  white letters (3.5 to 7 mm) with a dark outline, so they print in the lightest filament on the
  darkest whatever the photo is there. Nothing on the box or the pieces.
- Don't make it a separate coloured part under the lid: see the slicing note on per-layer changes.

**Lid snap fit**
- A 2 mm full-height frame round the lid's picture gives it a solid edge.
- A short V ridge on the recess's front and back walls reaches about 0.25 mm into the lid's path
  and clicks into a matching groove in the lid's edge. Untested: print a coupon first.

**Box, alternative: a well for every stack**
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
- **One project, a plate per print** (pieces, lid, box), so it opens as one file.
  - Bambu lays plates out in a grid of ceil(√n) columns, 1.2 bed sizes apart.
  - The box plate gets its own 0.2 mm layers and sparse infill through per-object settings; the
    rest of the project is 0.08 mm and 100%.
  - Check each plate's real layer heights in the G-code, not the header.
- Put the filament changes in as per-layer custom G-code, one block per plate.
- **Per-layer filament changes only work on a plate where every object uses one filament.** Add
  a part or an object in a second filament to the lid's plate and the picture's colour changes
  silently vanish. Check the changes in the sliced G-code every time.
- Make the box body and the key **two parts of one object**. As separate objects, the slicer
  hung for over 25 minutes analysing the key's holes.
- Pieces and lid: 100% infill.
- Box: 0.2 mm layers, 8% gyroid infill, 2 walls.
- Speed up the inner walls and infill, but keep the outer-wall speed the fit test used.
- Clean up booleans: merge vertices closer than 1 µm, so meshes stay closed after saving
  and reloading the 3MF.
- **Expect long prints:** every height step in the relief becomes a wall. For 128 small
  pieces, that was about 12 h for the pieces. With the small box, 64 medium pieces were about
  8.5 h for the pieces, 2 h for the lid and 2 h for the box.
- **Headless traps:**
  - If the slicer ever crashes, macOS can leave a hidden "reopen windows?" prompt that makes
    every later command-line run hang. Diagnose it by sampling the stuck process; on a Mac,
    disable window restoration for the slicer app.
  - Use absolute paths: once the app's UI layer starts, its working directory can change.

**Output per job:** a folder with the project and sliced files, a README (what to load in which
slot, what to print on each plate, the message, the checks), and an overview image (lid preview,
box layout, key).
