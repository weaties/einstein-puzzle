#!/usr/bin/env python3
"""Photo -> printed aperiodic-monotile jigsaw puzzle with its own box. One command:

    .venv/bin/python make_puzzle.py photo.jpg --colour gray  --shape round  --pieces small
    .venv/bin/python make_puzzle.py photo.jpg --colour color --shape oval   --pieces large --shop

--colour  gray: black/grey/white layers (HueForge-style).  color: picks up to --max-colours of the
          filaments in filaments.json (what you own) for the best colour match; --shop lets it also
          choose from Bambu's PLA Basic/Matte range and says what to buy.
--shape   square | rectangle | round | oval | hexagon | heart   (--size = longest side, mm)
--pieces  small (30 mm tiles, as the fit test) | medium (42 mm) | large (58 mm)
--message "Happy birthday, Sam|June 2027"      a gift inscription ("|" or "\\n" between lines):
          a caption in the lid's picture, along the bottom (white letters, dark outline)
--one-plate  pieces, lid and box together on one plate (one print). Without --size it finds the largest
          puzzle that fits (a few minutes; about 150 mm for a square with medium pieces). The
          box is printed in the picture's filaments, so its key is cut up into the dark base
          until the lightest filament shows: light lines on a dark bottom.
--box     loose (default): the smallest box that holds the pieces flat in a few layers, the picture
          on its lid and the solution key, shrunk as far as its numbers stay legible, inlaid in its
          bottom.  wells: a box as big as the puzzle with a tile-shaped well per stack of pieces.

Writes jobs/<name>/:
    README.md            what to load in the AMS, what to print, how it packs, checks
    overview.png         predicted picture, box layout, the key as it reads under the box
    <name>.bambu.3mf     one Bambu Studio project, a plate per print: 1 pieces (HueForge swaps at the
                         planned heights), 2 the picture lid (same swaps, on a thicker base), 3 the box
                         (the key inlaid in a second filament in its bottom face; 0.2 mm layers)
    <name>.*.gcode.3mf   the same project sliced, all three plates
    puzzle.3mf, lid.3mf, box.3mf   plain geometry
    pieces.json, preview.svg, colour.json, relief_describe.txt
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

import use_venv  # noqa: F401  (restarts under .venv/bin/python if needed)

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
import shapely
from shapely import affinity
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import box as bx  # noqa: E402
import colour_plan as cp  # noqa: E402
import cut_puzzle as cz  # noqa: E402
from shapes import SHAPES, outline, relief_mesh  # noqa: E402

PIECE_SIZES = {"small": 30.0, "medium": 42.0, "large": 58.0}
BED = (256.0, 256.0)
PITCH = 0.25
PLATE_MARGIN, PLATE_SPACING = 3.0, 3.0   # --one-plate: keep off the bed's edge, and this far apart
PLATE_PIECE_SPACING = 1.0                # --one-plate, pieces placed one by one: this far apart
BOX_LAYER = 0.20   # the box plate's layer height (pieces and lid use the colour plan's 0.08)
# Bambu's only 0.08 mm preset for the X2D is "High Quality" (slow everything). Outer walls stay as they
# were for the fit test; the hidden inner walls and solid infill go faster (15 h -> 12 h for 128 pieces).
FAST = {"inner_wall_speed": "200", "sparse_infill_speed": "250", "internal_solid_infill_speed": "250",
        "top_surface_speed": "150", "default_acceleration": "8000"}


def log(*a, **k):
    print(*a, **k, flush=True)


def to_manifold(tm: trimesh.Trimesh) -> Manifold:
    mesh = Mesh(vert_properties=np.asarray(tm.vertices, np.float32), tri_verts=np.asarray(tm.faces, np.uint32))
    m = Manifold(mesh)
    if m.status().name != "NoError":
        mesh.merge()
        m = Manifold(mesh)
    assert m.status().name == "NoError", m.status()
    return m


def closed(m: Manifold) -> bool:
    t = cz.to_trimesh(m)
    return m.status().name == "NoError" and t.is_watertight and t.is_winding_consistent and t.volume > 0


def crop_box(img_size, aspect, focus):
    """Largest crop of the photo with this width/height, centred on focus (fractions)."""
    W, H = img_size
    cw, ch = (W, W / aspect) if W / H < aspect else (H * aspect, H)
    cx = min(max(focus[0] * W - cw / 2, 0), W - cw)
    cy = min(max(focus[1] * H - ch / 2, 0), H - ch)
    return cx, cy, cw, ch


def sample(img, rect, nx, ny, gray):
    x, y, w, h = rect
    im = img.resize((nx, ny), Image.LANCZOS, box=(x, y, x + w, y + h))
    if gray:
        im = ImageOps.autocontrast(ImageOps.grayscale(im), cutoff=0.5).convert("RGB")
    return im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


CAPTION_FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def caption(im, lines, P):
    """Draw the message into the lid's sampled picture (PITCH mm a pixel), centred along the bottom
    inside the frame: white letters outlined in black, so the height map makes them the lightest
    filament on the darkest whatever the photo is there. Returns the cap height (mm), or None."""
    ppm = 1 / PITCH
    d = ImageDraw.Draw(im)
    margin = (P.lid_frame + 2.0) * ppm
    stroke = max(2, round(0.75 * ppm))
    for cap in np.arange(P.msg_max_cap, P.msg_min_cap - 1e-6, -0.25):
        try:
            font = ImageFont.truetype(CAPTION_FONT, int(round(cap / 0.716 * ppm)))   # Arial: caps 0.716 em
        except OSError:
            return None
        if max(d.textlength(l, font=font) for l in lines) + 2 * stroke <= im.width - 2 * margin:
            break
    else:
        return None
    line_h = cap * 1.55 * ppm
    base = im.height - margin - 0.3 * cap * ppm - stroke         # room for descenders
    for k, l in enumerate(reversed(lines)):
        d.text((im.width / 2, base - k * line_h), l, font=font, anchor="ms", fill=(255, 255, 255),
               stroke_width=stroke, stroke_fill=(0, 0, 0))
    return float(cap)


# ---------------------------------------------------------------- drawing helpers for overview.png
def draw_polys(d, polys, tf, hole="white", **kw):
    for g in polys:
        for p in sorted(getattr(g, "geoms", [g]), key=lambda q: -q.area):  # big first: holes never cover others
            if p.is_empty:
                continue
            d.polygon([tf(x, y) for x, y in p.exterior.coords], **kw)
            for r in p.interiors:
                d.polygon([tf(x, y) for x, y in r.coords], fill=hole)


def overview(path, pred_lid, lid_poly, L, layout_polys, outer, key2d, tiles, plan, title, info_lines,
             key_colours=("black", "white")):
    import textwrap
    info_lines = [w_ for line in info_lines for w_ in (textwrap.wrap(line, 160, subsequent_indent="    ") or [""])]
    x0, y0, x1, y1 = outer.bounds
    S = max(3.0, 560 / (x1 - x0))  # px per mm; small boxes drawn bigger so the panel titles fit
    pw, ph = int((x1 - x0) * S) + 40, int((y1 - y0) * S) + 70
    W = Image.new("RGB", (pw * 3, ph + 50 + 22 * len(info_lines)), "white")
    d = ImageDraw.Draw(W)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
        small = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 15)
    except OSError:
        font = small = ImageFont.load_default()

    def tf_at(ox, mirror=False):
        return lambda x, y: (ox + 20 + ((-x if mirror else x) - x0) * S, 50 + (y1 - y) * S)

    # 1. the lid as it should print
    lx0, ly0, lx1, ly1 = lid_poly.bounds
    im = Image.fromarray(pred_lid).resize((int((lx1 - lx0) * S), int((ly1 - ly0) * S)), Image.LANCZOS)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).polygon([((x - lx0) * S, (ly1 - y) * S) for x, y in lid_poly.exterior.coords], fill=255)
    tf = tf_at(0)
    draw_polys(d, [outer], tf, fill="#d9d4ca", outline="#777")
    W.paste(im, (int(tf(lx0, ly1)[0]), int(tf(lx0, ly1)[1])), mask)
    d.text((20, 12), "lid (predicted colours)", fill="black", font=font)
    # 2. box from above, lid off
    tf = tf_at(pw)
    draw_polys(d, [outer], tf, fill="#efece6", outline="#777")
    if isinstance(L, bx.Loose):
        draw_polys(d, [L.recess], tf, fill="#e2ddd3", outline="#999")
        draw_polys(d, [L.cavity], tf, fill="#ffffff", outline="#333")
        for _, q in L.layers[0]:
            draw_polys(d, [q], tf, fill="#9ec5e8", outline="#333")
        d.text((pw + 20, 12), f"box, lid off: {sum(L.per_layer)} pieces in {len(L.layers)} layers (layer 1 shown)",
               fill="black", font=font)
    else:
        for w in L.wells:
            draw_polys(d, [w.poly], tf, fill="#9ec5e8" if w.kind == "tile" else "#f2c48d", outline="#333", hole="#efece6")
            c, _ = cz.inscribed(w.poly)
            d.text(tf(c.x, c.y), (f"x{w.count}" if w.kind == "tile" else f"#{w.n}"), fill="black", font=small, anchor="mm")
        nt = sum(w.kind == "tile" for w in L.wells)
        d.text((pw + 20, 12), f"box, lid off: {nt} tile wells (blue), {len(L.wells) - nt} sliver wells (orange)",
               fill="black", font=font)
    # 3. key, as read when the box is turned over (= the top view of the solved puzzle)
    tf = tf_at(2 * pw)
    draw_polys(d, [outer], tf, fill=key_colours[1], outline="#777")
    draw_polys(d, [key2d], tf, fill=key_colours[0], hole=key_colours[1])
    d.text((2 * pw + 20, 12), "underside key (box turned over)", fill="black", font=font)
    yy = ph + 10
    d.text((20, yy), title, fill="black", font=font)
    for k, line in enumerate(info_lines):
        d.text((20, yy + 30 + 22 * k), line, fill="#222", font=small)
    W.save(path)


# ---------------------------------------------------------------- main
def pack_plate(pieces2d, lid_poly, outer, bed_area):
    """Lay the puzzle, its lid and its box out on one plate: the assembled puzzle beside the lid and
    box if it fits, else the lid and box first and each piece on its own in the space left. Returns
    moves (piece index -> (angle, dx, dy, placed)), the centroid each move is about, the lid's and
    box's (move, centroid), the placed footprints, and how; or None."""
    foot = [unary_union(pieces2d).convex_hull.buffer(1.0), lid_poly, outer]
    cents = [(g.centroid.x, g.centroid.y) for g in foot]
    centred = lambda gs, cs: [affinity.translate(g, -cx, -cy) for g, (cx, cy) in zip(gs, cs)]
    n = len(pieces2d)
    placed = bx.pack(bed_area, centred(foot, cents), PLATE_SPACING, 1.0, 24)
    if placed is not None:
        return dict(moves={i: placed[0] for i in range(n)}, pcent={i: cents[0] for i in range(n)},
                    lid=(placed[1], cents[1]), box=(placed[2], cents[2]), layout=[q for *_, q in placed],
                    how="the puzzle assembled, beside the lid and the box")
    two = bx.pack(bed_area, centred(foot[1:], cents[1:]), PLATE_SPACING, 1.0, 24)
    if two is None:
        return None
    rest = bed_area.difference(unary_union([q.buffer(PLATE_SPACING) for *_, q in two]))
    pc = [(g.centroid.x, g.centroid.y) for g in pieces2d]
    each = bx.pack(rest, centred(pieces2d, pc), PLATE_PIECE_SPACING, 0.5, 24, partial=True)
    if not each or any(e is None for e in each):
        return None
    return dict(moves={i: each[i] for i in range(n)}, pcent={i: pc[i] for i in range(n)},
                lid=(two[0], cents[1]), box=(two[1], cents[2]),
                layout=[q for *_, q in each] + [q for *_, q in two],
                how=f"lid and box placed, then the {n} pieces one by one, >= {PLATE_PIECE_SPACING:g} mm apart")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=Path)
    ap.add_argument("--colour", "--color", dest="colour", choices=("gray", "grey", "color", "colour"), default="gray")
    ap.add_argument("--shape", choices=SHAPES, default="square")
    ap.add_argument("--pieces", choices=tuple(PIECE_SIZES), default="small")
    ap.add_argument("--size", type=float,
                    help="longest side of the puzzle, mm (default 200; with --one-plate, the largest that fits)")
    ap.add_argument("--aspect", type=float, help="width/height for rectangle and oval (default: the photo's, 1.2..1.6)")
    ap.add_argument("--focus", default="0.5,0.5", help="crop centre in the photo, fractions x,y (default middle)")
    ap.add_argument("--tile", choices=("spectre", "hat"), default="spectre")
    ap.add_argument("--box", choices=("loose", "wells"), default="loose",
                    help="loose: smallest box, pieces lie loose in it (default); wells: puzzle-sized box with stacking wells")
    ap.add_argument("--edge", choices=("straight", "jagged"), default="straight",
                    help="straight: edge pieces cut to the shape (default); jagged: whole tiles only")
    ap.add_argument("--max-colours", type=int, default=4, help="AMS slots to use (default 4)")
    ap.add_argument("--shop", action="store_true", help="colour: also pick from Bambu PLA you do not own yet")
    ap.add_argument("--require", default="",
                    help="comma-separated filament names the plan must use (overrides the per-filament penalty)")
    ap.add_argument("--gap", type=float, default=0.4, help="total clearance between pieces (0.4 fitted well, 2026-12-21)")
    ap.add_argument("--rotate", type=float, default=0.0, help="rotate the tiling, degrees")
    ap.add_argument("--name", help="job name (default: photo-shape-pieces-colour)")
    ap.add_argument("--one-plate", action="store_true",
                    help="put the pieces, the lid and the box on one plate; without --size, the largest puzzle that fits")
    ap.add_argument("--message", default="",
                    help='a gift inscription, lines split by "|": a caption in the lid\'s picture')
    ap.add_argument("--no-slice", action="store_true", help="skip Bambu Studio (geometry and previews only)")
    ap.add_argument("--test", type=int, metavar="N",
                    help="fit test: slice only the N interlocking pieces nearest the middle (no lid, no box)")
    a = ap.parse_args()
    colour = a.colour in ("color", "colour")
    if a.one_plate and a.box != "loose":
        sys.exit("--one-plate needs the loose box (a wells box is as big as the puzzle)")
    find_size = a.one_plate and a.size is None
    if a.size is None:
        a.size = 200.0 if not a.one_plate else 100.0   # one plate: provisional, for the shape's proportions
    t_start = time.time()

    img = ImageOps.exif_transpose(Image.open(a.photo)).convert("RGB")
    if a.shape in ("rectangle", "oval") and not a.aspect:
        r = img.width / img.height
        a.aspect = min(max(r, 1.2), 1.6) if r >= 1 else 1 / min(max(1 / r, 1.2), 1.6)
    S = outline(a.shape, a.size, a.aspect or 4 / 3)
    sx0, sy0, sx1, sy1 = S.bounds
    w, h = sx1 - sx0, sy1 - sy0
    tile_size = PIECE_SIZES[a.pieces]
    name = a.name or f"{a.photo.stem}-{a.shape}-{a.pieces}-{'color' if colour else 'gray'}"
    out = HERE / "jobs" / name
    out.mkdir(parents=True, exist_ok=True)
    log(f"== {name}: {a.shape} " + ("(largest size that fits one plate)" if find_size else f"{w:.0f} x {h:.0f} mm")
        + f", {a.tile} {a.pieces} ({tile_size:g} mm tiles), "
        f"{'colour' if colour else 'grey'}")

    # 1. colours
    focus = tuple(float(v) for v in a.focus.split(","))
    rect = crop_box(img.size, w / h, focus)
    pic = sample(img, rect, 400, max(1, int(400 * h / w)), gray=not colour)
    owned, catalogue = cp.load_inventory()
    if colour:
        cands = owned + (catalogue if a.shop else [])
    else:
        cands = [f for f in owned if f.neutral]
        if len(cands) < 2:
            sys.exit("grey needs at least two neutral filaments (black/grey/white) in filaments.json")
    log(f"colour plan: {len(cands)} candidate filaments ...")
    require = tuple(n.strip() for n in a.require.split(",") if n.strip())
    known = {f.name for f in cands}
    if any(n not in known for n in require):
        sys.exit(f"--require: not among the candidates: {[n for n in require if n not in known]} (add --shop?)")
    if len(require) > a.max_colours:
        sys.exit(f"--require names {len(require)} filaments, more than --max-colours {a.max_colours}")
    plan = cp.solve(pic, cands, max_colours=a.max_colours, require=require)
    log(f"  {' -> '.join(f.name for f in plan.filaments)}; swaps {[(z, f.name) for z, f in plan.swaps()]}; "
        f"mean colour error {plan.error:.1f}")
    shop_plan = None
    if colour and not a.shop and catalogue:
        log("  comparing with Bambu's full PLA range (what to buy) ...")
        shop_plan = cp.solve(pic, owned + catalogue, max_colours=a.max_colours)
        log(f"  best overall: {' -> '.join(f.name for f in shop_plan.filaments)}, error {shop_plan.error:.1f}")

    P = bx.BoxParams()
    one = a.one_plate
    if one:
        # Everything on one plate shares its per-layer filament changes (Bambu only applies them when
        # every object is in one filament), so: the lid on the pieces' base, and no second filament
        # in the box. Its key is cut up into its bottom, through the dark base, until the first box
        # layer printed in the lightest filament: that layer is the key's ceiling, light on dark.
        P.lid_base_extra = 0.0
        lum_ = [cp.luminance(f.hex) for f in plan.filaments]
        light_i = int(np.argmax(lum_))
        changes_ = [(z, k) for k, (z, f) in enumerate(plan.swaps(), 1)]
        fil_at = lambda pz: max([k for z, k in changes_ if pz >= z - 1e-6], default=0)
        pz = plan.first
        while fil_at(pz) != light_i:
            pz = round(pz + BOX_LAYER, 4)
            if pz > plan.top + 1:
                sys.exit("--one-plate: the lightest filament never starts low enough for the box's key")
        P.key_depth = round(pz - BOX_LAYER, 4)
        P.floor = max(P.floor, P.key_depth + 1.2)
        log(f"one plate: the key is cut {P.key_depth:.2f} mm up into the box's bottom (the box layer at "
            f"{pz:.2f} mm is the first in {plan.filaments[light_i].name}); floor {P.floor:.2f} mm")
    thickness = plan.top
    lid_t = plan.top + P.lid_base_extra
    if one:
        import print_job as pj
        bx0, by0, bx1, by1 = pj.printable_box(bed=BED)     # where every nozzle reaches
        bed_area = shapely.geometry.box(bx0 + PLATE_MARGIN, by0 + PLATE_MARGIN, bx1 - PLATE_MARGIN, by1 - PLATE_MARGIN)
        log(f"one plate: printable area x {bx0:g}..{bx1:g}, y {by0:g}..{by1:g} mm")

        def plate_fit(size, quiet=True):
            """Tile, plan the box and pack the plate for a puzzle of this size, in 2D only."""
            q = (lambda *_, **__: None) if quiet else log
            S_ = outline(a.shape, size, a.aspect or 4 / 3)
            t2 = cz.tile_2d(S_, a.tile, tile_size, a.gap, a.edge, a.rotate, log=q)
            try:
                L_ = bx.plan_loose(S_, t2["tiles"], t2["pieces2d"], t2["edge"], t2["frames"], thickness, lid_t,
                                   BED, P, log=q)
            except SystemExit:
                return None, len(t2["tiles"])
            return pack_plate(t2["pieces2d"], L_.recess.buffer(-P.lid_clear), L_.outer, bed_area), len(t2["tiles"])

    if find_size:
        # the largest puzzle (whole mm) that fits beside its lid and box: a bisection, then a look a
        # few mm above it (the tiling changes with size, so fitting is not strictly monotonic)
        lo, hi = int(2 * tile_size), int(min(bx1 - bx0, by1 - by0) - 2 * PLATE_MARGIN)
        log(f"one plate: finding the largest {a.shape} puzzle that fits ({lo}..{hi} mm) ...")
        t0 = time.time()
        tried = {}

        def ok(size):
            if size not in tried:
                lay, n = plate_fit(size)
                tried[size] = lay is not None
                log(f"  {size} mm, {n} pieces: " + (("fits, " + lay["how"]) if lay else "does not fit"))
            return tried[size]
        # (a very small puzzle can fail too, its few pieces having no box: step up to the first fit)
        while not ok(lo):
            lo += 20
            if lo >= hi:
                sys.exit("--one-plate: no puzzle size fits on one plate with its lid and box")
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        best = lo
        for size in range(best + 1, best + 4):
            if ok(size):
                best = size
        a.size = float(best)
        S = outline(a.shape, a.size, a.aspect or 4 / 3)
        sx0, sy0, sx1, sy1 = S.bounds
        w, h = sx1 - sx0, sy1 - sy0
        rect = crop_box(img.size, w / h, focus)
        log(f"one plate: {best} mm is the largest that fits ({w:.0f} x {h:.0f} mm; {len(tried)} sizes tried, "
            f"{time.time() - t0:.0f} s)")

    # 2. relief and pieces
    nx, ny = int(round(w / PITCH)) + 1, int(round(h / PITCH)) + 1
    Z = cp.heights(sample(img, rect, nx, ny, gray=not colour), plan)
    tm = relief_mesh(Z, sx0, sy0, PITCH)
    src = to_manifold(tm)
    log(f"relief: {w:.0f} x {h:.0f} mm, z {Z.min():.2f}..{Z.max():.2f}, {len(tm.faces)} triangles")
    res = cz.cut_pieces(src, 0.0, float(Z.max()), S, a.tile, tile_size, a.gap, a.edge, a.rotate,
                        emboss_depth=0.4, base_top=plan.base, log=log)
    tiles, pieces2d, pieces, rows = res["tiles"], res["pieces2d"], res["pieces"], res["rows"]
    problems = list(res["problems"])
    n_edge = sum(res["edge"])
    log(f"pieces: {len(pieces)} ({n_edge} edge, {len(pieces) - n_edge} interior)")

    # 3. box layout, box, key, lid
    loose = a.box == "loose"
    if loose:
        L = bx.plan_loose(S, tiles, pieces2d, res["edge"], res["frames"], thickness, lid_t, BED, P, log=log)
        lprobs, dmin = bx.check_loose(L, len(pieces), thickness, P)
        _, key_h, key_miss = bx.key_numbers(tiles, P, L.key_scale, P.key_min_digit, L.key_need)
        if key_miss:
            lprobs.append(f"key: numbers {key_miss[:8]} do not fit their pieces at the needed size")
        key_tiny = [n for n, h in enumerate(L.key_need, 1) if h < P.key_min_digit]
        key2d = bx.key_drawing(tiles, S, name, P, L.key_scale, P.key_min_digit, L.key_need)
        box_m, key_m, bi = bx.build_loose_box(L, lid_t, P, key2d)
        ob_ = bi["outer"].buffer(-1.0)
        if not affinity.scale(key2d, -1, 1, origin=(0, 0)).within(ob_.buffer(1e-6)):
            lprobs.append("key: the drawing is larger than the box's bottom")
    else:
        L, proto = bx.plan_layout(S, pieces2d, res["edge"], res["frames"], thickness, lid_t, BED, P, log=log)
        lprobs, dmin = bx.check_layout(L, P)
        key2d = bx.key_drawing(tiles, S, name, P)
        box_m, key_m, bi = bx.build_box(L, thickness, lid_t, P, key2d)
    problems += lprobs
    lid_poly = L.recess.buffer(-P.lid_clear)
    lx0, ly0, lx1, ly1 = lid_poly.bounds
    if loose:
        # the lid is smaller than the puzzle: the photo, cropped to the lid's shape around the same focus
        lrect = crop_box(img.size, (lx1 - lx0) / (ly1 - ly0), focus)
    else:
        # the lid shows the same framing as the puzzle, widened to the lid's size where the photo allows
        ppm = rect[2] / w
        lrect = (rect[0] + (lx0 - sx0) * ppm, rect[1] + (sy1 - ly1) * ppm, (lx1 - lx0) * ppm, (ly1 - ly0) * ppm)
        if lrect[0] < 0 or lrect[1] < 0 or lrect[0] + lrect[2] > img.width or lrect[1] + lrect[3] > img.height:
            lrect = rect
    lnx, lny = int(round((lx1 - lx0) / PITCH)) + 1, int(round((ly1 - ly0) / PITCH)) + 1
    lid_img = sample(img, lrect, lnx, lny, gray=not colour)
    # the message: a caption in the lid's picture, along its bottom edge (nowhere else)
    msg_lines = [l.strip() for l in re.split(r"\||\\n|\n", a.message)] if a.message.strip() else []
    msg_where = []
    if msg_lines:
        cap = caption(lid_img, msg_lines, P)
        if cap:
            msg_where.append(f"a caption along the bottom of the lid's picture: white letters {cap:.1f} mm tall, "
                             "outlined in the darkest filament")
        else:
            problems.append(f"message: no room for it in the lid's picture with letters >= {P.msg_min_cap:g} mm")
        log(f"  message {msg_lines}: " + ("; ".join(msg_where) or "left off"))
    Zl = cp.heights(lid_img, plan).astype(float)
    # a full-height frame round the picture, so the lid has a solid edge (for the snap's groove)
    gx = lx0 + np.arange(lnx) * PITCH
    gy = ly0 + (lny - 1 - np.arange(lny)) * PITCH                  # rows top-down
    GX, GY = np.meshgrid(gx, gy)
    near_edge = shapely.distance(lid_poly.exterior, shapely.points(GX.ravel(), GY.ravel())).reshape(GX.shape)
    Zl[(near_edge < P.lid_frame) | ~shapely.contains_xy(lid_poly, GX, GY)] = plan.top
    lid_m = to_manifold(relief_mesh(Zl, lx0, ly0, PITCH, extra_base=P.lid_base_extra)) ^ cz.prism(lid_poly, -1, lid_t + 2)
    lid_m = lid_m.simplify(1e-3)
    snap_note = ""
    if loose:
        box_m, lid_m, snap_note = bx.add_snaps(box_m, lid_m, L.recess, lid_poly, bi["deck"], lid_t, P)
        log(f"  {snap_note}")
    msg_m = None
    if one:
        key_m = None   # the key is the cut in the box's bottom, not a part
    for nm, m in (("box", box_m), ("key", key_m), ("lid", lid_m)):
        if m is None:
            continue
        if not closed(m):
            problems.append(f"{nm} is not a closed manifold")
    if not loose:
        if sorted(L.stored) != list(range(1, len(pieces) + 1)):
            problems.append("not every piece has a well")
        # every piece, turned into its well's frame, must lie inside the well
        for wl in L.wells:
            for n in [k for k, v in L.stored.items() if v == wl.n]:
                A = bx.frame_to_well(res["frames"], L.ref, n - 1, wl)
                q = affinity.affine_transform(pieces2d[n - 1], A)
                if not q.within(wl.poly.buffer(-P.pocket_clear + 0.02)):
                    problems.append(f"piece {n} does not lie inside well {wl.n}")
    ob = bi["outer"].bounds
    box_w, box_h = ob[2] - ob[0], ob[3] - ob[1]
    if box_w > BED[0] or box_h > BED[1]:
        problems.append(f"box {box_w:.0f} x {box_h:.0f} mm is larger than the bed")
    box_vol = bi["outer"].area * bi["top"] / 1000
    if loose:
        log(f"box: {box_w:.1f} x {box_h:.1f} x {bi['top']:.1f} mm ({box_vol:.0f} cm3), lid {lx1 - lx0:.1f} x "
            f"{ly1 - ly0:.1f} x {lid_t:.1f} mm, cavity {L.depth:.1f} mm deep for {len(L.layers)} layers "
            f"({', '.join(map(str, L.per_layer))}), key {L.key_scale:.2f} x full size, smallest number {key_h:.1f} mm")
    else:
        log(f"box: {box_w:.1f} x {box_h:.1f} x {bi['top']:.1f} mm ({box_vol:.0f} cm3), lid {lx1 - lx0:.1f} x "
            f"{ly1 - ly0:.1f} x {lid_t:.1f} mm, {len(L.wells)} wells, deepest stack {L.per_well}, wells >= {dmin:.2f} mm apart")

    # 4. files
    def on_bed(m):
        t = cz.to_trimesh(m) if isinstance(m, Manifold) else m
        return t.copy().apply_translation((BED[0] / 2, BED[1] / 2, 0))
    piece_objs = [(f"piece {n}", on_bed(p)) for n, p in enumerate(pieces, 1)]
    cz.write_3mf(out / "puzzle.3mf", piece_objs)
    lid_objs = [("lid", on_bed(lid_m))]
    cz.write_3mf(out / "lid.3mf", lid_objs)
    # box and key are two parts of one object, so the slicer sees a solid floor (as separate objects
    # it analyses the key's lattice of holes as overhangs and takes hours)
    if one:
        box_objs, box_groups = [("box", on_bed(box_m))], {}
    else:
        box_objs = [("box body", on_bed(box_m)), ("key", on_bed(key_m))]
        box_groups = {"box": [nm for nm, _ in box_objs]}
    cz.write_3mf(out / "box.3mf", box_objs, box_groups)
    plate_objs = None
    if one:
        # the assembled puzzle, the lid and the box, packed onto one bed; if that doesn't fit, the lid
        # and the box first, then each piece on its own in the space left
        lay = pack_plate(pieces2d, lid_poly, bi["outer"], bed_area)
        if lay is None:
            need = sum(g.area for g in pieces2d) + lid_poly.area + bi["outer"].area
            sys.exit(f"--one-plate: the {len(pieces)} pieces ({w:.0f} x {h:.0f} mm puzzle), the lid and the box "
                     f"({box_w:.0f} x {box_h:.0f} mm) do not fit on one {BED[0]:g} x {BED[1]:g} mm plate "
                     f"({need / bed_area.area:.0%} of it before spacing). Leave out --size to find the largest that fits.")
        moves, pcent, lid_mv, box_mv, plate_layout = (lay[k] for k in ("moves", "pcent", "lid", "box", "layout"))
        log(f"one plate: {lay['how']}")

        def put(m, mv, c):
            ang, dx, dy, _ = mv
            t = cz.to_trimesh(m) if isinstance(m, Manifold) else m.copy()
            t.apply_translation((-c[0], -c[1], 0))
            t.apply_transform(trimesh.transformations.rotation_matrix(math.radians(ang), (0, 0, 1)))
            t.apply_translation((dx, dy, 0))
            return t
        plate_objs = ([(f"piece {n}", put(pc_, moves[n - 1], pcent[n - 1])) for n, pc_ in enumerate(pieces, 1)]
                      + [("lid", put(lid_m, *lid_mv)), ("box", put(box_m, *box_mv))])
        for t_nm, t_ in plate_objs:
            lo, hi = t_.bounds
            if lo[0] < 0 or lo[1] < 0 or hi[0] > BED[0] or hi[1] > BED[1]:
                problems.append(f"one plate: {t_nm} leaves the bed")
        cz.write_3mf(out / "plate.3mf", plate_objs)
        S_ = 3.0
        im = Image.new("RGB", (int(BED[0] * S_), int(BED[1] * S_)), "white")
        dr = ImageDraw.Draw(im)
        tf_ = lambda x, y: (x * S_, (BED[1] - y) * S_)
        for k, q in enumerate(plate_layout):
            col = ("#d9d4ca", "#efece6")[k - len(plate_layout) + 2] if k >= len(plate_layout) - 2 else "#9ec5e8"
            draw_polys(dr, [q], tf_, fill=col, outline="#333")
        for (t_nm, t_) in plate_objs:
            if not t_nm.startswith("piece"):
                c_ = t_.bounds.mean(axis=0)
                dr.text(tf_(c_[0], c_[1]), t_nm, fill="black", anchor="mm")
        dr.text((10, 10), f"{name}: one plate, {BED[0]:g} x {BED[1]:g} mm", fill="black")
        im.save(out / "plate.png")
        log(f"one plate: puzzle, lid and box packed on the {BED[0]:g} x {BED[1]:g} mm bed, >= {PLATE_SPACING:g} mm apart")
    for f in ("puzzle.3mf", "lid.3mf", "box.3mf"):
        sc = trimesh.load(out / f, force="scene")
        for nm, g in sc.geometry.items():
            if not (g.is_watertight and g.is_winding_consistent and g.volume > 0):
                problems.append(f"{f}: {nm} not closed after re-reading")
    hm = Z[::-1].astype(float)
    cz.write_preview(out / "preview.svg", hm, (sx0, sy0, PITCH), tiles, pieces2d, res["labels"],
                     res["mirrored_n"], S, f"{name}: {len(tiles)} {a.tile} pieces, {tile_size:g} mm tiles")
    if loose:
        layer_of = {i + 1: k for k, l in enumerate(L.layers, 1) for i, _ in l}
        for r_ in rows:
            r_["stored"] = f"loose (layer {layer_of[r_['n']]} of the packing that proves they fit)"
    else:
        wells_by_n = {w.n: w for w in L.wells}
        for r_ in rows:
            wl = wells_by_n[L.stored[r_["n"]]]
            r_["stored"] = "tile well" if wl.kind == "tile" else f"well {wl.n}"
    (out / "pieces.json").write_text(json.dumps({"photo": str(a.photo), "tile": a.tile, "tile_size": tile_size,
                                                 "gap": a.gap, "shape": a.shape, "pieces": rows}, indent=1))
    (out / "relief_describe.txt").write_text(cp.describe(plan, name, f"{w:.0f}x{h:.0f}mm"))
    (out / "lid_describe.txt").write_text(cp.describe(plan, name + " lid", f"{lx1 - lx0:.0f}x{ly1 - ly0:.0f}mm",
                                                      extra_base=P.lid_base_extra))
    fil = plan.filaments
    colour_info = {"filaments": [{"slot": k, "name": f.name, "hex": f.hex, "td": f.td, "owned": f.owned}
                                 for k, f in enumerate(fil, 1)],
                   "swaps": [{"z": z, "to": f.name} for z, f in plan.swaps()], "error": round(plan.error, 2)}
    if shop_plan:
        colour_info["best_with_shopping"] = {"filaments": [f.name for f in shop_plan.filaments],
                                             "error": round(shop_plan.error, 2)}
    (out / "colour.json").write_text(json.dumps(colour_info, indent=1))
    pred_lid = cp.predict(Zl, plan)
    Image.fromarray(pred_lid).save(out / "predicted_lid.png")
    if shop_plan:
        Zs = cp.heights(sample(img, rect, 600, max(1, int(600 * h / w)), gray=False), shop_plan)
        Image.fromarray(cp.predict(Zs, shop_plan)).save(out / "predicted_with_shopping.png")

    # 5. print jobs: one AMS loading for all three
    lum = [cp.luminance(f.hex) for f in fil]
    light, dark = int(np.argmax(lum)) + 1, int(np.argmin(lum)) + 1
    # the box is printed in the lightest filament, the key in the darkest: they must contrast
    contrast = (max(lum) + 0.05) / (min(lum) + 0.05)
    if contrast < P.key_min_contrast:
        problems.append(f"key: {fil[dark - 1].name} on {fil[light - 1].name} is only {contrast:.1f}:1 contrast "
                        f"(want >= {P.key_min_contrast:g}); the key will be hard to read")
    fl = [(f.name, f.hex) for f in fil]
    swaps = [(z, k) for k, (z, f) in enumerate(plan.swaps(), 2)]
    jobs = {}
    if a.test and not a.no_slice:
        import print_job as pj
        c0 = np.mean([r_["centroid"] for r_ in rows], axis=0)
        keep = sorted(r_["n"] for r_ in sorted(rows, key=lambda r_: math.dist(r_["centroid"], c0))[:a.test])
        sel = [(nm, m) for nm, m in piece_objs if int(nm.split()[1]) in keep]
        lo = np.min([m.bounds[0] for _, m in sel], axis=0)
        hi = np.max([m.bounds[1] for _, m in sel], axis=0)
        sel = [(nm, m.copy().apply_translation((BED[0] / 2 - (lo[0] + hi[0]) / 2, BED[1] / 2 - (lo[1] + hi[1]) / 2, 0)))
               for nm, m in sel]
        log(f"slicing fit test: pieces {keep} ...")
        jobs["test"] = pj.build_job(sel, fl, out, "test", plan.layer, plan.first, changes=swaps)
        got = [(round(z, 2), t) for z, t in jobs["test"]["tool_changes"]]
        want = [(round(z, 2), k - 1) for z, k in swaps]
        jobs["test"]["swaps_ok"] = got == want
        if got != want:
            problems.append(f"test: filament changes {got} (layer z, T#) != planned {want}")
    elif not a.no_slice and one:
        import print_job as pj
        log("slicing pieces, lid and box on one plate ...")
        box_settings = {"layer_height": f"{BOX_LAYER:g}", "sparse_infill_density": "8%", "sparse_infill_pattern": "gyroid",
                        "wall_loops": "2", "top_shell_layers": "4", "bottom_shell_layers": "3"}
        proj = pj.build_project([{"name": "puzzle, lid and box", "objs": plate_objs, "changes": swaps,
                                  "object_settings": {"box": box_settings}}],
                                fl, out, name, plan.layer, plan.first, extra=FAST, bed=BED)
        pl = proj["plates"][0]
        jobs["everything"] = dict(pl, gcode=proj["gcode"], project=proj["project"],
                                  settings={"layer_height": f"{plan.layer:g} (box {BOX_LAYER:g})"})
        got = [(round(z, 2), t) for z, t in pl["tool_changes"]]
        want = [(round(z, 2), k - 1) for z, k in swaps]
        jobs["everything"]["swaps_ok"] = got == want
        if got != want:
            problems.append(f"one plate: filament changes {got} (layer z, T#) != planned {want}")
        if not {round(plan.layer, 2), round(BOX_LAYER, 2)} & set(pl["layer_heights"]):
            problems.append(f"one plate: layer heights {pl['layer_heights']} in the G-code")
    elif not a.no_slice:
        import print_job as pj
        log("slicing pieces, lid and box: one project, a plate each ...")
        lid_swaps = [(round(z + P.lid_base_extra, 2), k) for z, k in swaps]
        # the box: coarser layers, sparse infill (per-object settings, the plate's only object)
        box_settings = {"layer_height": f"{BOX_LAYER:g}", "sparse_infill_density": "8%", "sparse_infill_pattern": "gyroid",
                        "wall_loops": "2", "top_shell_layers": "4", "bottom_shell_layers": "3"}
        proj = pj.build_project([
            {"name": "pieces", "objs": piece_objs, "changes": swaps},
            {"name": "lid", "objs": lid_objs, "changes": lid_swaps},
            # Bambu names the parts after the object: "box" (body) and "box_2" (key)
            {"name": "box", "objs": box_objs, "groups": box_groups,
             "object_filament": {"box": light, "box_2": dark, "box_3": dark},
             "object_settings": {"box": box_settings}},
        ], fl, out, name, plan.layer, plan.first, extra=FAST, bed=BED)
        for nm, pl, lh in zip(("pieces", "lid", "box"), proj["plates"], (plan.layer, plan.layer, BOX_LAYER)):
            jobs[nm] = dict(pl, gcode=proj["gcode"], project=proj["project"], settings={"layer_height": f"{lh:g}"})
            if pl["layer_heights"] != [round(lh, 2)]:
                problems.append(f"{nm}: layer heights {pl['layer_heights']} in the G-code, not {lh:g}")
        # the swaps must land where planned; the box changes filament only in its key layers
        for nm, exp in (("pieces", swaps), ("lid", [(round(z + P.lid_base_extra, 2), k) for z, k in swaps])):
            got = [(round(z, 2), t) for z, t in jobs[nm]["tool_changes"]]
            want = [(round(z, 2), k - 1) for z, k in exp]
            jobs[nm]["swaps_ok"] = got == want
            if got != want:
                problems.append(f"{nm}: filament changes {got} (layer z, T#) != planned {want}")
        bt = jobs["box"]["tool_changes"]
        if any(z > P.key_depth + 0.21 for z, t in bt):
            problems.append(f"box: filament changes outside the key layers: {bt}")

    # 6. README + overview
    if loose:
        stored_line = (f"{len(pieces)} pieces ({n_edge} edge) loose in the box: they fit flat in {len(L.layers)} layers "
                       f"({', '.join(map(str, L.per_layer))})")
    else:
        tile_wells = [w for w in L.wells if w.kind == "tile"]
        sliver_wells = [w for w in L.wells if w.kind == "special"]
        stored_line = (f"{len(pieces)} pieces ({n_edge} edge) in {len(L.wells)} stacks of up to {L.per_well}: "
                       f"{len(tile_wells)} tile wells, {len(sliver_wells)} wells for edge pieces with slivers")
    info = [stored_line,
            "AMS: " + "  ".join(f"slot {k}: {f.name}" for k, f in enumerate(fil, 1)),
            "swaps (pieces): " + ", ".join(f"{z:.2f} mm -> {f.name}" for z, f in plan.swaps()),
            f"box {box_w:.0f} x {box_h:.0f} x {bi['top']:.1f} mm ({box_vol:.0f} cm3); lid {lx1 - lx0:.0f} x {ly1 - ly0:.0f} mm"
            + (f"; key {L.key_scale:.2f} x full size, numbers >= {key_h:.1f} mm" if loose else "")]
    if msg_lines:
        info.append(f"message \"{' / '.join(msg_lines)}\": " + ("; ".join(msg_where) or "left off (no room)"))
    overview(out / "overview.png", pred_lid, lid_poly, L, None, bi["outer"], key2d, tiles, plan,
             f"{name}", info,
             key_colours=("#f2f2f2", "#222") if one else ("black", "white"))
    md = [f"# {name}", "",
          f"{a.shape} {w:.0f} x {h:.0f} mm, {len(pieces)} {a.tile} pieces ({a.pieces}, {tile_size:g} mm tiles, "
          f"{a.gap:g} mm gap), {'colour' if colour else 'grey'}. Made {time.strftime('%Y-%m-%d %H:%M')} by make_puzzle.py.",
          "", "![overview](overview.png)", "", "## Load the AMS", "",
          "| Slot | Filament | Colour | TD | Owned |", "|---|---|---|---|---|"]
    md += [f"| {k} | {f.name} | `{f.hex}` | {f.td:g} | {'yes' if f.owned else '**buy**'} |" for k, f in enumerate(fil, 1)]
    md += ["", f"Same loading for all three prints. Predicted colour error {plan.error:.1f} (lower is better; "
           "grey photos ~2-4, colour 10-20)."]
    if shop_plan:
        md += ["", f"Best possible with Bambu PLA Basic/Matte: {', '.join(f.name for f in shop_plan.filaments)} "
               f"(error {shop_plan.error:.1f}; see predicted_with_shopping.png). Rerun with `--shop` to use it."]
    md += ["", "## Print", ""]
    if "pieces" in jobs and "project" in jobs["pieces"]:
        md += [f"Open `{jobs['pieces']['project'].name}` in Bambu Studio (one project, a plate per print), or send "
               f"plates from the sliced `{jobs['pieces']['gcode'].name}`.", ""]
    md += ["| Plate | Print | Layers | Time | Filament |", "|---|---|---|---|---|"]
    for k, (nm, j) in enumerate(jobs.items(), 1):
        md.append(f"| {k} | {nm} | {j['settings']['layer_height']} mm | {j['time']} | {sum(j['grams']):.0f} g |")
    if not jobs:
        md.append("| | (not sliced: --no-slice) | | | |")
    md += ["", "Filament changes (automatic, from the AMS):", "",
           "- pieces: start " + fil[0].name + "; " + ", ".join(f"{z:.2f} mm -> {f.name}" for z, f in plan.swaps()),
           *(["- lid and box: the same changes (one plate). The box comes out in bands of the same filaments; its "
              f"key is cut {P.key_depth:.2f} mm up into the bottom, so the lines and numbers show "
              f"{fil[light_i].name} on {fil[0].name}", "",
              "Everything prints on one plate: the pieces (assembled), the lid face up and the box on its floor. "
              "See plate.png."] if one else [
           "- lid: the same, " + f"{P.lid_base_extra:g} mm higher (" +
           ", ".join(f"{z + P.lid_base_extra:.2f} mm" for z, f in plan.swaps()) + ")",
           f"- box: body in slot {light} ({fil[light - 1].name}), key inlay in slot {dark} ({fil[dark - 1].name}), "
           f"bottom {P.key_depth:g} mm only", "",
           "Pieces and lid print face up. The box prints on its floor: the key is the first two layers, against the plate."]),
           "", "## Box", ""]
    if loose:
        md += [f"- {box_w:.0f} x {box_h:.0f} x {bi['top']:.1f} mm outside ({box_vol:.0f} cm3), the smallest of the sizes "
               "tried; the pieces go in loose",
               f"- the cavity is {L.cavity.bounds[2] - L.cavity.bounds[0]:.0f} x {L.cavity.bounds[3] - L.cavity.bounds[1]:.0f}"
               f" x {L.depth:.1f} mm: the pieces fit flat in {len(L.layers)} layers ({', '.join(map(str, L.per_layer))}) "
               f"with {P.loose_gap:g} mm between them, plus {P.loose_headroom:g} mm headroom",
               f"- the lid ({lx1 - lx0:.0f} x {ly1 - ly0:.0f} mm, the photo cropped to fit) rests on a {P.ledge:g} mm ledge "
               f"in a {P.lid_clear:g} mm-per-side recess; finger notch on the right",
               f"- underside: the solution key at {L.key_scale:.2f} x full size (as small as it goes with every number at "
               f"least {P.key_min_digit:g} mm tall; the smallest is {key_h:.1f} mm), mirrored so it reads correctly with "
               f"the box turned over, " + (f"cut up into the bottom: {fil[light_i].name} lines on {fil[0].name}"
                                            if one else f"in {fil[dark - 1].name} on {fil[light - 1].name}")
               + "; the numbers match the ones under "
               "each piece",
               "- not printed yet: the gaps, the ledge and the lid fit are first guesses", ""]
    else:
        md += [
           f"- {len(tile_wells)} tile wells (blue), {'/'.join(sorted({str(t.count) for t in tile_wells}))} pieces each: every "
           "interior piece is the whole tile, and an edge piece is a tile cut by the outline, so it stacks in the same "
           "well with its remaining tile edges against the well wall"
           + (" (mirrored hats go in face down)" if res["mirrored_n"] else ""),
           *[f"- well {s_.n} (orange): pieces {', '.join(map(str, s_.members))} (edge pieces that took over a "
             "neighbour's sliver)" for s_ in sliver_wells],
           f"- {P.pocket_clear:g} mm clearance per side; each well is as deep as its stack "
           f"({thickness:g} mm a piece + {P.well_extra:g})",
           f"- lid drops into a {P.lid_clear:g} mm-per-side recess and rests on the deck; finger notch on the right",
           *([f"- {snap_note}"] if snap_note else []),
           "- underside: piece outlines and numbers, mirrored so they read correctly with the box turned over; "
           "the numbers match the ones under each piece", ""]
    if msg_lines:
        md += ["## Message", "", *[f"> {l}" for l in msg_lines], ""]
        md += [f"- {w_}" for w_ in msg_where] or ["- left off: no room for legible letters"]
        md.append("")
    md += ["## Checks", ""]
    md += ([f"- {p}" for p in problems] or [
        "- all pieces, the box, the key and the lid are closed manifolds; " +
        (f"every piece is in the packing, inside the cavity, at least {dmin:.2f} mm from its neighbours; every key number "
         f"fits its piece at >= {P.key_min_digit:g} mm; key {contrast:.0f}:1 contrast" if loose else
         f"every piece lies inside its well; wells at least {dmin:.2f} mm apart and inside the box")])
    for nm, j in jobs.items():
        if "swaps_ok" in j:
            md.append(f"- {nm}: filament changes in the G-code at {j['tool_changes']} (layer z, tool): "
                      + ("as planned" if j["swaps_ok"] else "NOT as planned"))
    if "box" in jobs:
        md.append(f"- box: filament changes {jobs['box']['tool_changes']} (only in the key layers)")
    (out / "README.md").write_text("\n".join(md) + "\n")

    log(f"\n=== {name} ({time.time() - t_start:.0f} s) ===")
    log("\n".join(info))
    for k, (nm, j) in enumerate(jobs.items(), 1):
        log(f"plate {k} {nm:7s} {j['gcode'].name}: {j['time']}, {sum(j['grams']):.0f} g")
    log("PROBLEMS:\n  " + "\n  ".join(problems) if problems else "checks: all passed")
    log(f"files in {out}/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
