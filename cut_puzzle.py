#!/usr/bin/env python3
"""Cut a HueForge relief STL into an aperiodic-monotile jigsaw (hat or curved Spectre).

    .venv/bin/python cut_puzzle.py relief.stl --tile hat --tile-size 30 --gap 0.4 --bed 256x256 -o out/

Writes into the output folder:
    puzzle.3mf            every piece in place (only when the picture fits the bed), or
    plate_NN.3mf          pieces packed onto several plates (rotated in-plane only)
    frame.stl             tray whose pocket follows the jagged patch outline
    preview.svg           top view with piece outlines, numbers, mirrored tiles marked
    pieces.json           per-piece data (number, area, volume, mirrored, centroid)
Z is never changed, so HueForge's filament-swap heights still apply.
"""
from __future__ import annotations

import argparse
import use_venv  # noqa: F401  (restarts under .venv/bin/python if needed)

import base64
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import shapely
import svgwrite
import trimesh
from manifold3d import CrossSection, Manifold, Mesh
from PIL import Image
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import einstein_tiles as et  # noqa: E402

EPS = 1e-6


# ---------------------------------------------------------------- mesh i/o
def load_manifold(path: Path):
    tm = trimesh.load_mesh(path, process=True)
    if not isinstance(tm, trimesh.Trimesh):
        tm = tm.dump(concatenate=True)
    tm.merge_vertices()
    mesh = Mesh(vert_properties=np.asarray(tm.vertices, np.float32),
                tri_verts=np.asarray(tm.faces, np.uint32))
    man = Manifold(mesh)
    if man.status().name != "NoError":
        mesh.merge()
        man = Manifold(mesh)
    if man.status().name != "NoError":
        sys.exit(f"{path}: not a closed manifold mesh ({man.status().name}); repair it first")
    return tm, man


def to_trimesh(man: Manifold) -> trimesh.Trimesh:
    m = man.to_mesh()
    return trimesh.Trimesh(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), process=False)


def cross_section(poly: Polygon) -> CrossSection:
    polys = getattr(poly, "geoms", [poly])
    contours = []
    for p in polys:
        p = orient(p, 1.0)
        contours.append(np.asarray(p.exterior.coords)[:-1])
        contours += [np.asarray(r.coords)[:-1] for r in p.interiors]
    return CrossSection(contours)


def prism(poly, z0, z1) -> Manifold:
    return Manifold.extrude(cross_section(poly), z1 - z0).translate((0, 0, z0))


def write_3mf(path: Path, objects, groups=None):
    """objects: [(name, trimesh)] written as separate objects, positions as given.
    groups: {object name: [part names]}: those parts become one object (3MF components), which
    Bambu Studio loads as one object with several parts (each can take its own filament)."""
    groups = groups or {}
    grouped = {p for parts in groups.values() for p in parts}
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
           'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n<resources>\n']
    for i, (name, m) in enumerate(objects, 1):
        out.append(f'<object id="{i}" type="model" name="{name}"><mesh><vertices>\n')
        out.append("".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>\n' for x, y, z in m.vertices))
        out.append("</vertices><triangles>\n")
        out.append("".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in m.faces))
        out.append("</triangles></mesh></object>\n")
    ids = {name: i for i, (name, _) in enumerate(objects, 1)}
    for k, (gname, parts) in enumerate(groups.items(), len(objects) + 1):
        out.append(f'<object id="{k}" type="model" name="{gname}"><components>'
                   + "".join(f'<component objectid="{ids[p]}"/>' for p in parts) + "</components></object>\n")
        ids[gname] = k
    out.append("</resources>\n<build>\n")
    out += [f'<item objectid="{i}"/>\n' for name, i in ids.items() if name not in grouped]
    out.append("</build>\n</model>\n")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"><Default Extension="rels" ContentType="application/'
                   'vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" '
                   'ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.'
                   'org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", "".join(out))


# ---------------------------------------------------------------- heightmap (preview, base)
def heightmap(tm: trimesh.Trimesh, res: float):
    (x0, y0, _), (x1, y1, _) = tm.bounds
    nx, ny = int(math.ceil((x1 - x0) / res)) + 1, int(math.ceil((y1 - y0) / res)) + 1
    hm = np.full((ny, nx), -np.inf)
    v = tm.vertices
    ix = np.clip(((v[:, 0] - x0) / res).round().astype(int), 0, nx - 1)
    iy = np.clip(((v[:, 1] - y0) / res).round().astype(int), 0, ny - 1)
    np.maximum.at(hm, (iy, ix), v[:, 2])
    for _ in range(50):  # fill cells no vertex landed in
        empty = ~np.isfinite(hm)
        if not empty.any():
            break
        p = np.pad(hm, 1, constant_values=-np.inf)
        nb = np.max([p[1:-1, :-2], p[1:-1, 2:], p[:-2, 1:-1], p[2:, 1:-1]], axis=0)
        hm[empty] = nb[empty]
    hm[~np.isfinite(hm)] = 0
    return hm, (x0, y0, res)


# ---------------------------------------------------------------- swap heights
def read_swaps(stl: Path, given: str | None):
    cands = [Path(given)] if given else [stl.with_name(stl.stem + "_describe.txt"),
                                         stl.with_suffix(".txt")]
    for p in cands:
        if not p.exists():
            continue
        if p.suffix.lower() == ".3mf":
            with zipfile.ZipFile(p) as z:
                names = [n for n in z.namelist() if n.endswith("custom_gcode_per_layer.xml")]
                if not names:
                    continue
                xml = z.read(names[0]).decode()
            swaps = [(None, float(h), f"color change #{c}") for h, c in
                     re.findall(r'top_z="([\d.]+)"[^>]*?color="([^"]*)"', xml)]
            return p, swaps, {}
        text = p.read_text(errors="replace")
        swaps = [(int(L), float(h), who.strip()) for L, h, who in
                 re.findall(r"At layer #(\d+) \(([\d.]+)mm\) swap to (.+?)(?: for the rest)?\.?$", text, re.M)]
        info = {}
        if m := re.search(r"Start with (.+)", text):
            info["start"] = m.group(1).strip()
        if m := re.search(r"layer height of ([\d.]+)mm with a base layer of ([\d.]+)mm", text):
            info["layer"], info["first_layer"] = float(m.group(1)), float(m.group(2))
        if m := re.search(r"Base Thickness of ([\d.]+)mm", text):
            info["base"] = float(m.group(1))
        return p, swaps, info
    return None, [], {}


def inscribed(poly):
    """(centre Point, radius) of the largest inscribed circle."""
    ln = shapely.maximum_inscribed_circle(poly)
    from shapely.geometry import Point
    return Point(ln.coords[0]), ln.length


# ---------------------------------------------------------------- tiling
def tile_polys(kind, level, rotate_deg):
    proto = et.tile_polygon(kind)
    tiles = et.patch(kind, level)
    polys = [(Polygon(et.apply(T, proto)), mir) for T, mir in tiles]
    return polys


def diameter(poly: Polygon) -> float:
    pts = np.asarray(poly.exterior.coords)
    hull = np.asarray(Polygon(pts).convex_hull.exterior.coords)
    d = hull[:, None, :] - hull[None, :, :]
    return float(np.sqrt((d ** 2).sum(-1)).max())


def make_patch(kind, footprint: Polygon, size, rotate_deg, edge="jagged", sliver=0.35):
    """Scaled, placed tiles for the footprint, the best of a few placements.
    edge="jagged": keep only whole tiles fully inside (most picture kept).
    edge="straight": clip tiles to the footprint, merging clipped fragments smaller than
    `sliver` x a tile's area into their neighbour (fewest small bits)."""
    cx, cy = footprint.centroid.x, footprint.centroid.y
    for level in range(1, 8):
        raw = tile_polys(kind, level, rotate_deg)
        s = size / diameter(raw[0][0])
        U = unary_union([p for p, _ in raw])
        pole, _ = inscribed(U)
        def frame(T, dx, dy):
            """3x3 matrix taking the prototype tile to tile T as placed."""
            a, b, c, d, e, f = T
            r = math.radians(rotate_deg)
            R = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
            Tm = np.array([[a, b, c], [d, e, f], [0, 0, 1.0]])
            pre = np.array([[1, 0, -pole.x], [0, 1, -pole.y], [0, 0, 1.0]])
            post = np.array([[s, 0, cx + dx], [0, s, cy + dy], [0, 0, 1.0]])
            return post @ R @ pre @ Tm

        def place(p, dx=0.0, dy=0.0):
            p = affinity.translate(p, -pole.x, -pole.y)
            p = affinity.rotate(p, rotate_deg, origin=(0, 0))
            p = affinity.scale(p, s, s, origin=(0, 0))
            return shapely.set_precision(affinity.translate(p, cx + dx, cy + dy), 1e-5)
        if not footprint.buffer(size).within(place(U)):
            continue
        tile_area = raw[0][0].area * s * s
        best = None
        for dx in np.linspace(-size / 2, size / 2, 5):
            for dy in np.linspace(-size / 2, size / 2, 5):
                if not footprint.buffer(size * 0.5).within(place(U, dx, dy)):
                    continue
                placed = [(place(p, dx, dy), m) for p, m in raw]
                if edge == "jagged":
                    kept = [(q, m) for q, m in placed if q.within(footprint.buffer(EPS))]
                    score = sum(q.area for q, _ in kept)
                else:
                    kept, score = clip_tiles(placed, footprint, tile_area * sliver)
                if best is None or score > best[0]:
                    best = (score, kept, level, dx, dy)
        if best:
            Ts = et.patch(kind, level)
            parents = [(place(p, best[3], best[4]), frame(T, best[3], best[4])) for (p, _), (T, _) in zip(raw, Ts)]
            return (keep_connected(best[1]) if edge == "jagged" else best[1]), best[2], parents
    sys.exit("could not cover the image with a tiling patch")


def clip_tiles(placed, footprint, min_area):
    """Clip to the footprint; merge fragments under min_area into the neighbour they share
    the longest edge with. Score: smallest resulting piece (bigger is better), then fewer pieces."""
    big, small = [], []
    for q, m in placed:
        if not q.intersects(footprint):
            continue
        c = q.intersection(footprint)
        for g in getattr(c, "geoms", [c]):
            if g.geom_type != "Polygon" or g.area < 1e-6:
                continue
            (big if g.area >= min_area else small).append([g, m])
    if not big:
        return [], -1e9
    tree = shapely.STRtree([g for g, _ in big])
    for g, _ in sorted(small, key=lambda t: -t[0].area):
        cand = tree.query(g.buffer(1e-3))
        if len(cand) == 0:
            continue
        j = max(cand, key=lambda k: g.buffer(1e-3).intersection(big[k][0].boundary).length)
        big[j][0] = unary_union([big[j][0], g]).buffer(1e-4, join_style="mitre").buffer(-1e-4, join_style="mitre")
    out = [(g, m) for g, m in big if g.geom_type == "Polygon"]
    if len(out) != len(big):
        return [], -1e9
    return out, min(g.area for g, _ in out) - 1e-3 * len(out)


def keep_connected(tiles):
    U = unary_union([p for p, _ in tiles])
    if U.geom_type == "Polygon":
        return tiles
    big = max(U.geoms, key=lambda g: g.area)
    return [(p, m) for p, m in tiles if p.representative_point().within(big)]


def number_order(tiles, size):
    """Reading order: rows from the top, left to right."""
    keyed = [(-round(p.centroid.y / (size * 0.6)), p.centroid.x, i) for i, (p, _) in enumerate(tiles)]
    return [tiles[i] for *_, i in sorted(keyed)]


# ---------------------------------------------------------------- stroke font for numbers
_DIG = {  # unit box 1 wide, 1.6 tall
    "0": [[(0, 0), (1, 0), (1, 1.6), (0, 1.6), (0, 0)]],
    "1": [[(0.5, 0), (0.5, 1.6), (0.2, 1.3)]],
    "2": [[(0, 1.6), (1, 1.6), (1, 0.8), (0, 0.8), (0, 0), (1, 0)]],
    "3": [[(0, 1.6), (1, 1.6), (1, 0), (0, 0)], [(0.2, 0.8), (1, 0.8)]],
    "4": [[(0, 1.6), (0, 0.8), (1, 0.8)], [(1, 1.6), (1, 0)]],
    "5": [[(1, 1.6), (0, 1.6), (0, 0.8), (1, 0.8), (1, 0), (0, 0)]],
    "6": [[(1, 1.6), (0, 1.6), (0, 0), (1, 0), (1, 0.8), (0, 0.8)]],
    "7": [[(0, 1.6), (1, 1.6), (0.4, 0)]],
    "8": [[(0, 0), (1, 0), (1, 1.6), (0, 1.6), (0, 0)], [(0, 0.8), (1, 0.8)]],
    "9": [[(1, 0.8), (0, 0.8), (0, 1.6), (1, 1.6), (1, 0), (0, 0)]],
}


def label_shape(text: str, h: float, stroke: float):
    """Number outline centred on the origin, h tall, mirrored so it reads from below."""
    u = h / 1.6
    lines = []
    for k, ch in enumerate(text):
        for pl in _DIG[ch]:
            lines.append([(x * u + k * 1.6 * u, y * u) for x, y in pl])
    if set(text) & {"6", "9"}:  # underline so 6 and 9 survive rotation
        lines.append([(0, -0.45 * u), ((len(text) - 1) * 1.6 * u + u, -0.45 * u)])
    g = MultiLineString(lines).buffer(stroke / 2, cap_style="round", join_style="round")
    c = g.envelope.centroid
    g = affinity.translate(g, -c.x, -c.y)
    return affinity.scale(g, -1, 1, origin=(0, 0))


def fit_label(piece: Polygon, text: str, stroke: float, hmax: float, rot0: float):
    inner = piece.buffer(-1.0)
    if inner.is_empty:
        return None
    centre, _ = inscribed(piece)
    h = hmax
    while h >= 2.0:
        base = label_shape(text, h, stroke)
        for rot in [rot0 + a for a in (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180)]:
            g = affinity.translate(affinity.rotate(base, rot, origin=(0, 0)), centre.x, centre.y)
            if g.within(inner):
                return g
        h -= 0.5
    return None


# ---------------------------------------------------------------- packing
def pack(pieces, bed, margin, spacing):
    """Shelf-pack piece footprints (rotation chosen for the smallest box) onto plates.
    pieces: [(idx, poly)]; returns [[(idx, angle, dx, dy)]] per plate."""
    W, H = bed[0] - 2 * margin, bed[1] - 2 * margin
    items = []
    for idx, poly in pieces:
        best = None
        for a in range(0, 180, 5):
            r = affinity.rotate(poly, a, origin=(0, 0))
            x0, y0, x1, y1 = r.bounds
            if best is None or (x1 - x0) * (y1 - y0) < best[0]:
                best = ((x1 - x0) * (y1 - y0), a, r.bounds)
        _, a, (x0, y0, x1, y1) = best
        if (x1 - x0) > (y1 - y0):  # stand tall for tidier shelves
            a, r = a + 90, affinity.rotate(poly, a + 90, origin=(0, 0))
            x0, y0, x1, y1 = r.bounds
        items.append((idx, a, x0, y0, x1 - x0, y1 - y0))
    items.sort(key=lambda t: -t[5])
    plates, plate, x, y, row_h = [], [], 0.0, 0.0, 0.0
    for idx, a, x0, y0, w, h in items:
        if w > W or h > H:
            sys.exit(f"piece {idx} ({w:.0f}x{h:.0f} mm) does not fit the bed")
        if x + w > W:
            x, y, row_h = 0.0, y + row_h + spacing, 0.0
        if y + h > H:
            plates.append(plate)
            plate, x, y, row_h = [], 0.0, 0.0, 0.0
        plate.append((idx, a, margin + x - x0, margin + y - y0))
        x += w + spacing
        row_h = max(row_h, h)
    if plate:
        plates.append(plate)
    return plates


# ---------------------------------------------------------------- preview
def write_preview(path, hm, hm_origin, tiles, pieces, labels, mirrored_n, outline, title):
    x0, y0, res = hm_origin
    lo, hi = float(hm.min()), float(hm.max())
    img = ((hm - lo) / max(hi - lo, 1e-9) * 255).astype(np.uint8)[::-1]
    buf = io.BytesIO()
    Image.fromarray(img, "L").save(buf, "PNG")
    bx0, by0, bx1, by1 = outline.buffer(5).union(box(x0, y0, x0 + hm.shape[1] * res, y0 + hm.shape[0] * res)).bounds
    W, H = bx1 - bx0, by1 - by0
    top_band = 14
    dwg = svgwrite.Drawing(str(path), size=(f"{W * 2:.0f}px", f"{(H + top_band) * 2:.0f}px"),
                           viewBox=f"{bx0} {-by1 - top_band} {W} {H + top_band}")
    dwg.add(dwg.rect((bx0, -by1 - top_band), (W, H + top_band), fill="#f4f1ea"))
    dwg.add(dwg.text(title, insert=(bx0 + 3, -by1 - top_band + 6), font_size=min(4.2, W / (0.55 * len(title))),
                     font_family="Helvetica, Arial, sans-serif", fill="#222"))
    dwg.add(dwg.text(f"{mirrored_n} mirrored tiles (shaded orange)", insert=(bx0 + 3, -by1 - top_band + 11),
                     font_size=3.4, font_family="Helvetica, Arial, sans-serif", fill="#b5531c"))
    dwg.add(dwg.image("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                      insert=(x0 - res / 2, -(y0 + (hm.shape[0] - 0.5) * res)),
                      size=(hm.shape[1] * res, hm.shape[0] * res), opacity=0.55))

    def path_d(poly):
        d = []
        for g in getattr(poly, "geoms", [poly]):
            for ring in [g.exterior, *g.interiors]:
                c = np.asarray(ring.coords)
                d.append("M" + " L".join(f"{x:.3f},{-y:.3f}" for x, y in c) + " Z")
        return " ".join(d)

    dwg.add(dwg.path(d=path_d(outline), fill="none", stroke="#555", stroke_width=0.3, stroke_dasharray="1.5,1"))
    for n, ((tile, mir), piece) in enumerate(zip(tiles, pieces), 1):
        dwg.add(dwg.path(d=path_d(piece), fill="#e8813a" if mir else "#ffffff",
                         fill_opacity=0.45 if mir else 0.12, stroke="#1d3557", stroke_width=0.35))
        c, rad = inscribed(piece)
        r = min(4.0, max(1.6, rad * 0.6))
        dwg.add(dwg.text(str(n), insert=(c.x, -c.y + r * 0.35), font_size=r, text_anchor="middle",
                         font_family="Helvetica, Arial, sans-serif", font_weight="bold", fill="#1d3557"))
        if labels[n - 1] is None:
            dwg.add(dwg.circle((c.x, -c.y - r), 0.8, fill="#d62828"))
    dwg.save()


# ---------------------------------------------------------------- the cut, as a function
def tile_2d(footprint, tile, tile_size, gap, edge="jagged", rotate=0.0, log=print):
    """The 2D half of cut_pieces: tiles [(poly, mirrored)] in key order, each piece's outline (inset
    by gap/2), its tile frame, whether it is an edge piece, the tiling level and outline. Cheap: used
    to try puzzle sizes before cutting anything."""
    tiles, level, parents = make_patch(tile, footprint, tile_size, rotate, edge)
    tiles = number_order(tiles, tile_size)
    # each piece's tile frame (prototype -> placed), from the whole tile it was clipped from
    ptree = shapely.STRtree([q for q, _ in parents])
    frames = []
    for p, _ in tiles:
        k = max(ptree.query(p), key=lambda j: p.intersection(parents[j][0]).area)
        frames.append(parents[k][1])
    outline = unary_union([p for p, _ in tiles])
    mirrored_n = sum(m for _, m in tiles)
    log(f"tiling: {tile}, substitution level {level}, {len(tiles)} "
        + ("whole tiles inside the image" if edge == "jagged" else "tiles clipped to the outline"))
    proto_area = float(np.median([p.area for p, _ in tiles]))  # a whole tile (most pieces are)
    boundary = outline.exterior
    is_edge = [p.distance(boundary) < 1e-3 or abs(p.area - proto_area) > 1e-4 * proto_area for p, _ in tiles]

    def shrink(p):
        """Inset by gap/2, then drop anything thinner than 0.6 mm (unprintable slivers that
        clipping a wavy edge at the border can leave) and keep the main body."""
        q = p.buffer(-gap / 2, join_style="mitre", mitre_limit=10)
        q = q.buffer(-0.3, join_style="round").buffer(0.3, join_style="round").intersection(q)
        return max(getattr(q, "geoms", [q]), key=lambda g: g.area)
    pieces2d = [shrink(p) for p, _ in tiles]
    return dict(tiles=tiles, level=level, frames=frames, outline=outline, mirrored_n=mirrored_n,
                edge=is_edge, pieces2d=pieces2d)


def cut_pieces(src, zmin, zmax, footprint, tile, tile_size, gap, edge="jagged", rotate=0.0,
               emboss_depth=0.4, base_top=None, log=print):
    """Tile the footprint and cut the relief manifold into pieces.
    Returns dict: tiles [(poly, mirrored)], pieces2d, pieces (Manifold), labels, rows, level, outline,
    edge (bool per piece: touches the outline or is not a whole tile), problems."""
    base_top = zmin + 0.8 if base_top is None else base_top
    t2 = tile_2d(footprint, tile, tile_size, gap, edge, rotate, log)
    tiles, level, frames, outline = t2["tiles"], t2["level"], t2["frames"], t2["outline"]
    mirrored_n, is_edge, pieces2d = t2["mirrored_n"], t2["edge"], t2["pieces2d"]
    zlo, zhi = zmin - 1.0, zmax + 1.0
    if emboss_depth and base_top - zmin - emboss_depth < 0.24:
        log(f"WARNING: base is {base_top - zmin:.2f} mm; a {emboss_depth} mm number leaves "
            f"{base_top - zmin - emboss_depth:.2f} mm under the darkest pixels")
    pieces, labels, rows = [], [], []
    for n, ((tl, mir), p2) in enumerate(zip(tiles, pieces2d), 1):
        solid = src ^ prism(p2, zlo, zhi)
        lab = fit_label(p2, str(n), 0.8, 5.0, 0.0) if emboss_depth > 0 else None
        if lab is not None:
            solid = solid - prism(lab, zlo, zmin + emboss_depth)
        solid = solid.simplify(1e-3)  # merge near-coincident vertices (<1 um) left by the booleans
        pieces.append(solid)
        labels.append(lab)
        rows.append({"n": n, "mirrored": bool(mir), "edge": bool(is_edge[n - 1]), "area_mm2": round(p2.area, 2),
                     "volume_mm3": round(solid.volume(), 3), "centroid": [round(p2.centroid.x, 2), round(p2.centroid.y, 2)],
                     "label": lab is not None})
        print(f"\r  cut {n}/{len(tiles)}", end="", flush=True)
    print()

    # checks: closed manifolds, one shell each, no overlaps
    problems = []
    for n, s_ in enumerate(pieces, 1):
        t = to_trimesh(s_)
        if s_.status().name != "NoError" or not (t.is_watertight and t.is_winding_consistent and t.volume > 0):
            problems.append(f"piece {n} is not a closed manifold")
        if len(s_.decompose()) != 1:
            problems.append(f"piece {n} has {len(s_.decompose())} shells")
    tree = shapely.STRtree(pieces2d)
    pairs, dmin = 0, float("inf")
    for i, p in enumerate(pieces2d):
        for j in tree.query(p.buffer(gap * 1.5)):
            if j <= i:
                continue
            pairs += 1
            d = p.distance(pieces2d[j])
            dmin = min(dmin, d)
            ov = (pieces[i] ^ pieces[j]).volume()
            if d < gap - 1e-4 or ov > 1e-6:
                problems.append(f"pieces {i + 1} and {j + 1}: gap {d:.4f} mm, overlap {ov:.6f} mm^3")
    log(f"checks: {len(pieces)} pieces closed and single-shell; {pairs} neighbouring pairs, min gap {dmin:.3f} mm"
        if not problems else "CHECK FAILURES:\n  " + "\n  ".join(problems))
    return dict(tiles=tiles, pieces2d=pieces2d, pieces=pieces, labels=labels, rows=rows, level=level,
                outline=outline, edge=is_edge, frames=frames, mirrored_n=mirrored_n, problems=problems)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stl", type=Path, help="HueForge STL export")
    ap.add_argument("--tile", choices=("hat", "spectre"), default="hat")
    ap.add_argument("--tile-size", type=float, default=30.0, help="mm across one tile (its longest vertex-to-vertex span)")
    ap.add_argument("--gap", type=float, default=0.4, help="total clearance between neighbouring pieces, mm")
    ap.add_argument("--bed", default="256x256", help="build plate, mm (WxH)")
    ap.add_argument("--rotate", type=float, default=0.0, help="rotate the tiling, degrees")
    ap.add_argument("--edge", choices=("jagged", "straight"), default="jagged",
                    help="jagged: whole tiles only; straight: clip edge tiles to the image's square border")
    ap.add_argument("--emboss-depth", type=float, default=0.4, help="depth of the piece number on the bottom, mm")
    ap.add_argument("--frame-clearance", type=float, default=0.5)
    ap.add_argument("--frame-floor", type=float, default=3.0)
    ap.add_argument("--frame-wall-drop", type=float, default=2.0,
                    help="frame wall top sits this far below the top of the base layers")
    ap.add_argument("--frame-border", type=float, default=6.0, help="frame rim width beyond the pocket, mm")
    ap.add_argument("--swaps", help="HueForge _describe.txt or a Bambu .3mf with colour changes "
                                    "(default: <stl>_describe.txt next to the STL)")
    ap.add_argument("-o", "--out", type=Path, help="output folder (default: <stl stem>_puzzle/)")
    a = ap.parse_args()

    bed = tuple(float(v) for v in a.bed.lower().split("x"))
    out = a.out or a.stl.with_name(a.stl.stem + "_puzzle")
    out.mkdir(parents=True, exist_ok=True)

    tm, src = load_manifold(a.stl)
    (x0, y0, zmin), (x1, y1, zmax) = tm.bounds
    print(f"source: {a.stl.name}  {x1 - x0:.1f} x {y1 - y0:.1f} x {zmax - zmin:.2f} mm, {len(tm.faces)} triangles,"
          f" volume {src.volume():.1f} mm^3")
    footprint = box(x0, y0, x1, y1)
    res = max(0.25, max(x1 - x0, y1 - y0) / 1200)
    hm, hm_origin = heightmap(tm, res)
    inner = hm[2:-2, 2:-2] if min(hm.shape) > 8 else hm
    swap_file, swaps, info = read_swaps(a.stl, a.swaps)
    base_top = info.get("base", float(inner.min()))

    # 1-3. tiling, cut, numbers, checks
    res = cut_pieces(src, zmin, zmax, footprint, a.tile, a.tile_size, a.gap, a.edge, a.rotate,
                     a.emboss_depth, base_top)
    tiles, pieces2d, pieces, labels, rows = res["tiles"], res["pieces2d"], res["pieces"], res["labels"], res["rows"]
    level, outline, mirrored_n, problems = res["level"], res["outline"], res["mirrored_n"], res["problems"]

    # 4a/b. 3MF output
    margin, spacing = 5.0, 3.0
    meshes = [to_trimesh(s) for s in pieces]
    for f in list(out.glob("plate_*.3mf")) + list(out.glob("puzzle.3mf")):
        f.unlink()
    ox0, oy0, ox1, oy1 = unary_union(pieces2d).bounds
    if ox1 - ox0 <= bed[0] - 2 * margin and oy1 - oy0 <= bed[1] - 2 * margin:
        dx, dy = bed[0] / 2 - (ox0 + ox1) / 2, bed[1] / 2 - (oy0 + oy1) / 2
        objs = [(f"piece {n}", m.copy().apply_translation((dx, dy, 0))) for n, m in enumerate(meshes, 1)]
        write_3mf(out / "puzzle.3mf", objs)
        plates_desc = f"puzzle.3mf: all {len(objs)} pieces in place on one {bed[0]:g}x{bed[1]:g} plate"
    else:
        plates = pack(list(enumerate(pieces2d)), bed, margin, spacing)
        for k, plate in enumerate(plates, 1):
            objs = []
            for idx, ang, dx, dy in plate:
                m = meshes[idx].copy()
                m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(ang), (0, 0, 1)))
                m.apply_translation((dx, dy, 0))
                objs.append((f"piece {idx + 1}", m))
                rows[idx]["plate"] = k
            write_3mf(out / f"plate_{k:02d}.3mf", objs)
        plates_desc = f"{len(plates)} plates: " + ", ".join(f"plate_{k:02d}.3mf ({len(p)} pieces)"
                                                           for k, p in enumerate(plates, 1))

    # re-read what was written: every object must still be a closed manifold
    for f in sorted(out.glob("*.3mf")):
        sc = trimesh.load(f, force="scene")
        for name, g in sc.geometry.items():
            if not (g.is_watertight and g.is_winding_consistent and g.volume > 0):
                problems.append(f"{f.name}: {name} not closed after re-reading")
    print("3MF re-read: " + ("all objects closed" if not any("re-reading" in p for p in problems)
                             else "FAILURES: " + "; ".join(p for p in problems if "re-reading" in p)))

    # 4c. frame
    pocket = outline.buffer(a.frame_clearance, join_style="mitre", mitre_limit=10)
    wall_h = base_top - zmin - a.frame_wall_drop
    wall_note = ""
    if wall_h < 0.6:
        wall_note = (f" (base layers are only {base_top - zmin:.2f} mm, so 'base minus {a.frame_wall_drop:g} mm' "
                     f"would be {wall_h:.2f} mm; used the base thickness instead)")
        wall_h = base_top - zmin
    px0, py0, px1, py1 = pocket.bounds
    b = a.frame_border
    rim = box(px0 - b, py0 - b, px1 + b, py1 + b)
    frame = prism(rim, 0, a.frame_floor + wall_h) - prism(pocket, a.frame_floor, a.frame_floor + wall_h + 1)
    ft = to_trimesh(frame)
    ft.export(out / "frame.stl")
    frame_fits = (px1 - px0 + 2 * b) <= bed[0] and (py1 - py0 + 2 * b) <= bed[1]

    # 4d. preview
    write_preview(out / "preview.svg", hm, hm_origin, tiles, pieces2d, labels, mirrored_n, outline,
                  f"{a.stl.name}: {len(tiles)} {a.tile} pieces, {a.tile_size:g} mm tiles, gap {a.gap:g} mm")
    (out / "pieces.json").write_text(json.dumps({"source": str(a.stl), "tile": a.tile, "tile_size": a.tile_size,
                                                 "gap": a.gap, "pieces": rows}, indent=1))

    # 5. summary
    small = min(rows, key=lambda r: r["area_mm2"])
    unlabeled = [r["n"] for r in rows if not r["label"]]
    print("\n=== summary ===")
    print(f"pieces:          {len(rows)}  ({a.tile}, level-{level} patch, picture trimmed to "
          f"{ox1 - ox0:.1f} x {oy1 - oy0:.1f} mm, {outline.area / footprint.area * 100:.0f}% of the image kept)")
    print(f"mirrored tiles:  {mirrored_n}" + ("  (the curved Spectre has no mirror images)" if a.tile == "spectre" else ""))
    print(f"smallest piece:  #{small['n']}  {small['area_mm2']:.0f} mm^2, {small['volume_mm3']:.0f} mm^3")
    if unlabeled:
        print(f"no number fits:  pieces {unlabeled}")
    print(f"output:          {plates_desc}")
    print(f"frame.stl:       {ft.bounds[1][0] - ft.bounds[0][0]:.1f} x {ft.bounds[1][1] - ft.bounds[0][1]:.1f} x "
          f"{ft.bounds[1][2]:.2f} mm, {a.frame_floor:g} mm floor, walls {wall_h:.2f} mm above it{wall_note}"
          + ("" if frame_fits else "  WARNING: larger than the bed"))
    if zmin != 0:
        print(f"NOTE: the source's lowest point is z = {zmin:.3f}; Bambu Studio drops it to the bed, "
              f"so subtract {zmin:.3f} from the heights below")
    if swap_file:
        print(f"swap heights (from {swap_file.name}, unchanged by cutting):")
        if "start" in info:
            print(f"  start with {info['start']}")
        for L, h, who in swaps:
            print(f"  {h:.2f} mm" + (f"  (layer #{L})" if L else "") + f"  -> {who}")
        if "layer" in info:
            print(f"  print at {info['layer']:g} mm layers, {info['first_layer']:g} mm first layer, 100% infill")
        print("  In Bambu Studio: slice, then in the layer slider right-click each height above -> Add color change"
              " (or Add pause).")
    else:
        print("swap heights: no HueForge _describe.txt found next to the STL (pass --swaps FILE)")
    print(f"files in {out}/")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
