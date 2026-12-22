#!/usr/bin/env python3
"""Data for the explainer pages (explainer/index.html, explainer/prompt.html).

    .venv/bin/python explainer/build.py photo/original.jpg

Writes explainer/geom.json (the 200 mm square, small Spectre pieces: piece outlines, box wells, each
piece's transform into its well, edge-piece demo, shape thumbnails), explainer/photo.jpg (the
predicted grey print; git-ignored, it is a personal photo) and explainer/prompt.html (the
copy-ready prompt from friend-prompt.md). Republish the artifacts afterwards (see
.claude/skills/explainer-page).
"""
import html
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import numpy as np, shapely
from shapely import affinity
from shapely.ops import unary_union
from PIL import Image, ImageOps
import cut_puzzle as cz, shapes, box as bx, colour_plan as cp, make_puzzle as mp

def path(g, tol=0.12):
    g = g.simplify(tol)
    out = []
    for p in getattr(g, "geoms", [g]):
        for ring in [p.exterior, *p.interiors]:
            c = np.asarray(ring.coords)[:-1]
            out.append("M" + "L".join(f"{x:.1f},{-y:.1f}" for x, y in c) + "Z")
    return "".join(out)

def build(shape, size, gap=0.4):
    S = shapes.outline(shape, 200)
    tiles, level, parents = cz.make_patch("spectre", S, size, 0.0, "straight")
    tiles = cz.number_order(tiles, size)
    ptree = shapely.STRtree([q for q, _ in parents])
    frames = [parents[max(ptree.query(p), key=lambda j: p.intersection(parents[j][0]).area)][1] for p, _ in tiles]
    outline = unary_union([p for p, _ in tiles])
    med = float(np.median([p.area for p, _ in tiles]))
    is_edge = [p.distance(outline.exterior) < 1e-3 or abs(p.area - med) > 1e-4 * med for p, _ in tiles]
    def shrink(p):
        q = p.buffer(-gap / 2, join_style="mitre", mitre_limit=10)
        q = q.buffer(-0.3, join_style="round").buffer(0.3, join_style="round").intersection(q)
        return max(getattr(q, "geoms", [q]), key=lambda g: g.area)
    return S, tiles, frames, is_edge, [shrink(p) for p, _ in tiles], parents

out = {}
S, tiles, frames, is_edge, p2, parents = build("square", 30)
P = bx.BoxParams()
L, proto = bx.plan_layout(S, p2, is_edge, frames, 2.4, 2.4 + P.lid_base_extra, (256, 256), P,
                          log=lambda *a, **k: None)
ref = L.ref
canon_tile = affinity.affine_transform(tiles[ref][0], [1,0,0,1,0,0])
out["pieces"] = [{"d": path(p), "e": int(e), "n": i + 1,
                  "c": [round(cz.inscribed(p)[0].x, 1), round(-cz.inscribed(p)[0].y, 1)],
                  "w": L.stored[i + 1], "k": next(w.kind for w in L.wells if w.n == L.stored[i + 1])}
                 for i, (p, e) in enumerate(zip(p2, is_edge))]
outer = L.recess.buffer(P.rim)
out["box"] = {"outer": path(outer), "recess": path(L.recess),
              "wells": [{"d": path(w.poly), "k": w.kind, "n": w.n, "c": w.count,
                         "m": [round(cz.inscribed(w.poly)[0].x, 1), round(-cz.inscribed(w.poly)[0].y, 1)]} for w in L.wells]}
# pieces drawn in their wells
inw = []
for i in range(len(p2)):
    w = next(w for w in L.wells if w.n == L.stored[i + 1])
    pass
out["inwell"] = inw
tf = []
for i in range(len(p2)):
    w = next(w for w in L.wells if w.n == L.stored[i + 1])
    a, b, d, e, xo, yo = bx.frame_to_well(frames, ref, i, w)
    tf.append([round(v, 4) for v in (a, -d, -b, e, xo, -yo)])
out["tf"] = tf
out["wellsize"] = [len(L.wells), sum(w.kind == "tile" for w in L.wells), L.per_well]
# a few edge pieces aligned over the reference tile well
well = p2[ref].buffer(P.pocket_clear, join_style="mitre", mitre_limit=4)
c = well.centroid
ex = []
for i in [i for i, e in enumerate(is_edge) if e]:
    q = affinity.affine_transform(p2[i], bx._affine(frames[ref] @ np.linalg.inv(frames[i])))
    if q.within(p2[ref].buffer(0.01)) and q.area < 0.8 * p2[ref].area:
        ex.append((i, q))
pick = [ex[0], ex[len(ex) // 3], ex[2 * len(ex) // 3], ex[-1]]
out["demo"] = {"well": path(affinity.translate(well, -c.x, -c.y)),
               "tile": path(affinity.translate(p2[ref], -c.x, -c.y)),
               "edge": [{"n": i + 1, "top": path(p2[i]), "al": path(affinity.translate(q, -c.x, -c.y))} for i, q in pick]}
# shape thumbnails
th = {}
for shape, size in [("round", 42), ("hexagon", 30), ("heart", 58), ("oval", 42)]:
    Sx, t, f, e, pp, _ = build(shape, size)
    th[shape] = {"pieces": [{"d": path(p, 0.3), "e": int(x)} for p, x in zip(pp, e)], "n": len(pp)}
out["thumbs"] = th
s = json.dumps(out, separators=(",", ":"))
(HERE / "geom.json").write_text(s)
print(f"geom.json: {len(s) // 1024} KB, {len(L.wells)} wells, demo pieces {[d['n'] for d in out['demo']['edge']]}")

# the predicted grey print of the same 200 mm square crop, as make_puzzle.py makes it
if len(sys.argv) > 1:
    img = ImageOps.exif_transpose(Image.open(sys.argv[1])).convert("RGB")
    rect = mp.crop_box(img.size, 1.0, (0.5, 0.5))
    owned, _ = cp.load_inventory()
    plan = cp.solve(mp.sample(img, rect, 400, 400, gray=True), [f for f in owned if f.neutral], max_colours=4)
    Z = cp.heights(mp.sample(img, rect, 800, 800, gray=True), plan)
    Image.fromarray(cp.predict(Z, plan)).save(HERE / "photo.jpg", quality=82)
    print("photo.jpg: predicted print", [f.name for f in plan.filaments])

# the prompt page: friend-prompt.md inside a page with a Copy button
page = (HERE / "prompt.html").read_text()
a, b = page.index('<pre id="t">') + len('<pre id="t">'), page.index("</pre>")
(HERE / "prompt.html").write_text(page[:a] + html.escape((HERE / "friend-prompt.md").read_text()) + page[b:])
print("prompt.html: prompt text refreshed from friend-prompt.md")
