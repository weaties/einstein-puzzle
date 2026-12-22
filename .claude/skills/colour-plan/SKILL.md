---
name: colour-plan
description: Use when the user asks which filaments to load or buy, adds or removes filament from the shelf, wants a colour version of a photo, or the colour of a print came out wrong. Covers filaments.json, TD values and the swap solver in colour_plan.py.
---

# Colours and filaments

## The model

- The picture is a relief: one filament per band of 0.08 mm layers, changed at set heights by the
  AMS.
- A layer of filament with transmission distance TD lets through `alpha = 1 - exp(-3·layer/TD)`
  of its own colour over what's below. Composite in linear RGB.
- Each height gives one colour (the *layer curve*). Each pixel gets the height whose colour is
  nearest (Lab distance, lightness weighted 2×), then a 3×3 median smooths the heights.
- **Defaults:** first layer 0.16 mm, base 0.8 mm (the darkest pixels), top 2.4 mm.
- **Grey:** black, then white from 0.88 mm. Mean error about 5.5.

## The solver (`colour_plan.solve`)

1. Beam search over filament sets, up to `--max-colours` (4 AMS slots).
2. For the top 4 sets, try each order with the darkest filament fixed at the bottom.
3. Coordinate descent on the swap layers, each band at least 3 layers (`MIN_BAND`).
4. A penalty of 0.6 per extra filament, so it uses fewer slots when that barely costs colour.

## The shelf: `filaments.json`

- Each entry has name, printed colour hex, TD and `owned`. It's created on first use from the
  grey test filaments plus the HueForge personal library.
- **Which filaments get used:**
  - Grey mode uses only owned neutral filaments, and needs at least two.
  - Colour mode uses owned filaments.
  - `--shop` adds the 53 Bambu PLA Basic and Matte filaments from HueForge's
    `Vendor Libraries/BambuLab.json` (the Brand field tells Basic from Matte).
- **To add a filament:**
  - TD from HueForge's library if it's there.
  - Otherwise ask the user to measure it (HueForge's TD card) or take the vendor's number.
  - Mark any guessed TD as unverified in its `note`.
- **The hex is the printed colour, not the spool label.** If a print shows a shift, ask the user
  for a photo of the print next to the predicted image and adjust hex or TD.

## Reading a colour job

- `colour.json`: the slots, the swaps, the error. Below about 4 is excellent; colour portraits
  land at 10–20.
- `predicted_lid.png`: what the plan should look like.
- `predicted_with_shopping.png`: the best possible with things to buy, when that's better.

For the test family photo, the owned blue, red and silk green didn't help, so the owned plan fell
back to black and white (error about 21). The best shop set was Matte Charcoal, Basic Blue Gray,
Matte Dark Brown and Matte Desert Tan (error about 15.5). Saturated colours rarely help skin.

## Changing the solver

Keep `describe()` output in HueForge's `_describe.txt` format: `cut_puzzle.read_swaps` parses it.

Check a change on the same photo in grey and colour: compare the mean error and the predicted
images, and confirm a sliced job's `swaps_ok`.
