#!/usr/bin/env python3
"""Photo -> printed aperiodic-monotile jigsaw puzzle with its own box. One command:

    .venv/bin/python make_puzzle.py photo.jpg --colour gray  --shape round  --pieces small
    .venv/bin/python make_puzzle.py photo.jpg --colour color --shape oval   --pieces large --shop

--colour  gray: black/grey/white layers (HueForge-style).  color: picks up to --max-colours of the
          filaments in filaments.json (what you own) for the best colour match; --shop lets it also
          choose from Bambu's PLA Basic/Matte range and says what to buy.
--shape   square | rectangle | round | oval | hexagon | heart   (--size = longest side, mm)
--pieces  small (30 mm tiles, as the fit test) | medium (42 mm) | large (58 mm)

Writes jobs/<name>/:
    README.md            what to load in the AMS, what to print, how it packs, checks
    overview.png         predicted picture, box layout, the key as it reads under the box
    pieces.*.gcode.3mf   all pieces on one plate (HueForge swaps at the planned heights)
    lid.*.gcode.3mf      the picture lid (same swaps, on a thicker base)
    box.*.gcode.3mf      the box; the key is inlaid in a second filament in its bottom face
    *.bambu.3mf          the same as editable Bambu Studio projects; puzzle.3mf, lid.3mf, box.3mf plain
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

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from shapely import affinity

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import box as bx  # noqa: E402
import colour_plan as cp  # noqa: E402
import cut_puzzle as cz  # noqa: E402
from shapes import SHAPES, outline, relief_mesh  # noqa: E402

PIECE_SIZES = {"small": 30.0, "medium": 42.0, "large": 58.0}
BED = (256.0, 256.0)
PITCH = 0.25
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


# ---------------------------------------------------------------- drawing helpers for overview.png
def draw_polys(d, polys, tf, hole="white", **kw):
    for g in polys:
        for p in sorted(getattr(g, "geoms", [g]), key=lambda q: -q.area):  # big first: holes never cover others
            if p.is_empty:
                continue
            d.polygon([tf(x, y) for x, y in p.exterior.coords], **kw)
            for r in p.interiors:
                d.polygon([tf(x, y) for x, y in r.coords], fill=hole)


def overview(path, pred_lid, lid_poly, L, layout_polys, outer, key2d, tiles, plan, title, info_lines):
    S = 3.0  # px per mm
    x0, y0, x1, y1 = outer.bounds
    pw, ph = int((x1 - x0) * S) + 40, int((y1 - y0) * S) + 70
    W = Image.new("RGB", (pw * 3, ph + 30 + 22 * len(info_lines)), "white")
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
    for w in L.wells:
        draw_polys(d, [w.poly], tf, fill="#9ec5e8" if w.kind == "tile" else "#f2c48d", outline="#333", hole="#efece6")
        c, _ = cz.inscribed(w.poly)
        d.text(tf(c.x, c.y), (f"x{w.count}" if w.kind == "tile" else f"#{w.n}"), fill="black", font=small, anchor="mm")
    nt = sum(w.kind == "tile" for w in L.wells)
    d.text((pw + 20, 12), f"box, lid off: {nt} tile wells (blue), {len(L.wells) - nt} sliver wells (orange)",
           fill="black", font=font)
    # 3. key, as read when the box is turned over (= the top view of the solved puzzle)
    tf = tf_at(2 * pw)
    draw_polys(d, [outer], tf, fill="white", outline="#777")
    draw_polys(d, [key2d], tf, fill="black", hole="white")
    d.text((2 * pw + 20, 12), "underside key (box turned over)", fill="black", font=font)
    yy = ph + 10
    d.text((20, yy), title, fill="black", font=font)
    for k, line in enumerate(info_lines):
        d.text((20, yy + 30 + 22 * k), line, fill="#222", font=small)
    W.save(path)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=Path)
    ap.add_argument("--colour", "--color", dest="colour", choices=("gray", "grey", "color", "colour"), default="gray")
    ap.add_argument("--shape", choices=SHAPES, default="square")
    ap.add_argument("--pieces", choices=tuple(PIECE_SIZES), default="small")
    ap.add_argument("--size", type=float, default=200.0, help="longest side of the puzzle, mm (default 200)")
    ap.add_argument("--aspect", type=float, help="width/height for rectangle and oval (default: the photo's, 1.2..1.6)")
    ap.add_argument("--focus", default="0.5,0.5", help="crop centre in the photo, fractions x,y (default middle)")
    ap.add_argument("--tile", choices=("spectre", "hat"), default="spectre")
    ap.add_argument("--edge", choices=("straight", "jagged"), default="straight",
                    help="straight: edge pieces cut to the shape (default); jagged: whole tiles only")
    ap.add_argument("--max-colours", type=int, default=4, help="AMS slots to use (default 4)")
    ap.add_argument("--shop", action="store_true", help="colour: also pick from Bambu PLA you do not own yet")
    ap.add_argument("--gap", type=float, default=0.4, help="total clearance between pieces (0.4 fitted well, 2026-12-21)")
    ap.add_argument("--rotate", type=float, default=0.0, help="rotate the tiling, degrees")
    ap.add_argument("--name", help="job name (default: photo-shape-pieces-colour)")
    ap.add_argument("--no-slice", action="store_true", help="skip Bambu Studio (geometry and previews only)")
    ap.add_argument("--test", type=int, metavar="N",
                    help="fit test: slice only the N interlocking pieces nearest the middle (no lid, no box)")
    a = ap.parse_args()
    colour = a.colour in ("color", "colour")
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
    log(f"== {name}: {a.shape} {w:.0f} x {h:.0f} mm, {a.tile} {a.pieces} ({tile_size:g} mm tiles), "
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
    plan = cp.solve(pic, cands, max_colours=a.max_colours)
    log(f"  {' -> '.join(f.name for f in plan.filaments)}; swaps {[(z, f.name) for z, f in plan.swaps()]}; "
        f"mean colour error {plan.error:.1f}")
    shop_plan = None
    if colour and not a.shop and catalogue:
        log("  comparing with Bambu's full PLA range (what to buy) ...")
        shop_plan = cp.solve(pic, owned + catalogue, max_colours=a.max_colours)
        log(f"  best overall: {' -> '.join(f.name for f in shop_plan.filaments)}, error {shop_plan.error:.1f}")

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
    P = bx.BoxParams()
    thickness = plan.top
    lid_t = plan.top + P.lid_base_extra
    L, proto = bx.plan_layout(S, pieces2d, res["edge"], res["frames"], thickness, lid_t, BED, P, log=log)
    lprobs, dmin = bx.check_layout(L, P)
    problems += lprobs
    key2d = bx.key_drawing(tiles, S, name, P)
    box_m, key_m, bi = bx.build_box(L, thickness, lid_t, P, key2d)
    lid_poly = L.recess.buffer(-P.lid_clear)
    lx0, ly0, lx1, ly1 = lid_poly.bounds
    # the lid shows the same framing as the puzzle, widened to the lid's size where the photo allows
    ppm = rect[2] / w
    lrect = (rect[0] + (lx0 - sx0) * ppm, rect[1] + (sy1 - ly1) * ppm, (lx1 - lx0) * ppm, (ly1 - ly0) * ppm)
    if lrect[0] < 0 or lrect[1] < 0 or lrect[0] + lrect[2] > img.width or lrect[1] + lrect[3] > img.height:
        lrect = rect
    lnx, lny = int(round((lx1 - lx0) / PITCH)) + 1, int(round((ly1 - ly0) / PITCH)) + 1
    Zl = cp.heights(sample(img, lrect, lnx, lny, gray=not colour), plan)
    lid_m = to_manifold(relief_mesh(Zl, lx0, ly0, PITCH, extra_base=P.lid_base_extra)) ^ cz.prism(lid_poly, -1, lid_t + 2)
    lid_m = lid_m.simplify(1e-3)
    for nm, m in (("box", box_m), ("key", key_m), ("lid", lid_m)):
        if not closed(m):
            problems.append(f"{nm} is not a closed manifold")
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
    log(f"box: {box_w:.1f} x {box_h:.1f} x {bi['top']:.1f} mm, lid {lx1 - lx0:.1f} x {ly1 - ly0:.1f} x {lid_t:.1f} mm, "
        f"{len(L.wells)} wells, deepest stack {L.per_well}, wells >= {dmin:.2f} mm apart")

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
    box_objs = [("box body", on_bed(box_m)), ("key", on_bed(key_m))]
    box_groups = {"box": ["box body", "key"]}
    cz.write_3mf(out / "box.3mf", box_objs, box_groups)
    for f in ("puzzle.3mf", "lid.3mf", "box.3mf"):
        sc = trimesh.load(out / f, force="scene")
        for nm, g in sc.geometry.items():
            if not (g.is_watertight and g.is_winding_consistent and g.volume > 0):
                problems.append(f"{f}: {nm} not closed after re-reading")
    hm = Z[::-1].astype(float)
    cz.write_preview(out / "preview.svg", hm, (sx0, sy0, PITCH), tiles, pieces2d, res["labels"],
                     res["mirrored_n"], S, f"{name}: {len(tiles)} {a.tile} pieces, {tile_size:g} mm tiles")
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
    elif not a.no_slice:
        import print_job as pj
        log("slicing pieces ...")
        jobs["pieces"] = pj.build_job(piece_objs, fl, out, "pieces", plan.layer, plan.first, changes=swaps, extra=FAST)
        log("slicing lid ...")
        jobs["lid"] = pj.build_job(lid_objs, fl, out, "lid", plan.layer, plan.first,
                                   changes=[(round(z + P.lid_base_extra, 2), k) for z, k in swaps], extra=FAST)
        log("slicing box ...")
        # Bambu names the parts after the object: "box" (body) and "box_2" (key)
        jobs["box"] = pj.build_job(box_objs, fl, out, "box", 0.20, 0.20, infill="8%", infill_pattern="gyroid",
                                   object_filament={"box": light, "box_2": dark}, groups=box_groups,
                                   extra={"wall_loops": "2", "top_shell_layers": "4", "bottom_shell_layers": "3"})
        # the swaps must land where planned; the box changes filament only in its key layers
        for nm, exp in (("pieces", swaps), ("lid", [(round(z + P.lid_base_extra, 2), k) for z, k in swaps])):
            got = [(round(z, 2), t) for z, t in jobs[nm]["tool_changes"]]
            want = [(round(z, 2), k - 1) for z, k in exp]
            jobs[nm]["swaps_ok"] = got == want
            if got != want:
                problems.append(f"{nm}: filament changes {got} (layer z, T#) != planned {want}")
        bt = jobs["box"]["tool_changes"]
        if any(z > P.key_depth + 0.21 for z, t in bt):
            problems.append(f"box: filament changes above the key layers: {bt}")

    # 6. README + overview
    tile_wells = [w for w in L.wells if w.kind == "tile"]
    sliver_wells = [w for w in L.wells if w.kind == "special"]
    info = [f"{len(pieces)} pieces ({n_edge} edge) in {len(L.wells)} stacks of up to {L.per_well}: "
            f"{len(tile_wells)} tile wells, {len(sliver_wells)} wells for edge pieces with slivers",
            "AMS: " + "  ".join(f"slot {k}: {f.name}" for k, f in enumerate(fil, 1)),
            "swaps (pieces): " + ", ".join(f"{z:.2f} mm -> {f.name}" for z, f in plan.swaps()),
            f"box {box_w:.0f} x {box_h:.0f} x {bi['top']:.1f} mm; lid {lx1 - lx0:.0f} x {ly1 - ly0:.0f} mm"]
    overview(out / "overview.png", pred_lid, lid_poly, L, None, bi["outer"], key2d, tiles, plan,
             f"{name}", info)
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
    md += ["", "## Print", "", "| Job | File | Layers | Time | Filament |", "|---|---|---|---|---|"]
    for nm, j in jobs.items():
        md.append(f"| {nm} | `{j['gcode'].name}` | {j['settings']['layer_height']} mm | {j['time']} | "
                  f"{sum(j['grams']):.0f} g |")
    if not jobs:
        md.append("| (not sliced: --no-slice) | | | | |")
    md += ["", "Filament changes (automatic, from the AMS):", "",
           "- pieces: start " + fil[0].name + "; " + ", ".join(f"{z:.2f} mm -> {f.name}" for z, f in plan.swaps()),
           "- lid: the same, " + f"{P.lid_base_extra:g} mm higher (" +
           ", ".join(f"{z + P.lid_base_extra:.2f} mm" for z, f in plan.swaps()) + ")",
           f"- box: body in slot {light} ({fil[light - 1].name}), key inlay in slot {dark} ({fil[dark - 1].name}), "
           f"bottom {P.key_depth:g} mm only", "",
           "Pieces and lid print face up. The box prints on its floor: the key is the first two layers, against the plate.",
           "", "## Box", "",
           f"- {len(tile_wells)} tile wells (blue), {'/'.join(sorted({str(t.count) for t in tile_wells}))} pieces each: every "
           "interior piece is the whole tile, and an edge piece is a tile cut by the outline, so it stacks in the same "
           "well with its remaining tile edges against the well wall"
           + (" (mirrored hats go in face down)" if res["mirrored_n"] else ""),
           *[f"- well {s_.n} (orange): pieces {', '.join(map(str, s_.members))} (edge pieces that took over a "
             "neighbour's sliver)" for s_ in sliver_wells],
           f"- {P.pocket_clear:g} mm clearance per side; each well is as deep as its stack "
           f"({thickness:g} mm a piece + {P.well_extra:g})",
           f"- lid drops into a {P.lid_clear:g} mm-per-side recess and rests on the deck; finger notch on the right",
           "- underside: piece outlines and numbers, mirrored so they read correctly with the box turned over; "
           "the numbers match the ones under each piece", "",
           "## Checks", ""]
    md += ([f"- {p}" for p in problems] or ["- all pieces, the box, the key and the lid are closed manifolds; "
                                            f"every piece lies inside its well; wells at least {dmin:.2f} mm apart and inside the box"])
    for nm, j in jobs.items():
        if "swaps_ok" in j:
            md.append(f"- {nm}: filament changes in the G-code at {j['tool_changes']} (layer z, tool): "
                      + ("as planned" if j["swaps_ok"] else "NOT as planned"))
    if "box" in jobs:
        md.append(f"- box: filament changes {jobs['box']['tool_changes']} (only in the key layers)")
    (out / "README.md").write_text("\n".join(md) + "\n")

    log(f"\n=== {name} ({time.time() - t_start:.0f} s) ===")
    log("\n".join(info))
    for nm, j in jobs.items():
        log(f"{nm:7s} {j['gcode'].name}: {j['time']}, {sum(j['grams']):.0f} g")
    log("PROBLEMS:\n  " + "\n  ".join(problems) if problems else "checks: all passed")
    log(f"files in {out}/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
