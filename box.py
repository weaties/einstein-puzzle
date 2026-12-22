"""Storage box for a monotile puzzle: every piece stacks in a tile-shaped well, edge pieces aligned on
the edges of the tile they were cut from (a few that took over a neighbour's sliver share wells of
their own shape), a recess the picture lid drops into, and the solution key inlaid in a
second filament on the underside (mirrored, so it reads the right way round when the box is turned
over).

All geometry is centred on the puzzle outline's own origin. Heights:
    0 .. key_depth           key inlay (second filament) in the floor's bottom face
    0 .. floor               floor under the wells
    floor .. deck            insert: each well count x t + 0.6 deep (the deepest reaches the floor)
    deck .. rim              recess for the lid, which rests on the deck (flush with the rim)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from manifold3d import Manifold
from shapely import affinity
from shapely.geometry import MultiLineString, Point, Polygon
from shapely.ops import unary_union

from cut_puzzle import inscribed, prism, to_trimesh


@dataclass
class BoxParams:
    pocket_clear: float = 0.7    # per side, piece -> pocket/well (library: drop-in pocket, X2D PLA)
    spacing: float = 0.8         # min wall between wells (two 0.4 mm perimeters; walls are < 8 mm tall)
    pack_inset: float = 1.0      # pockets keep this far inside the lid recess outline
    lid_clear: float = 0.35      # per side, lid -> recess
    rim: float = 2.0             # wall outside the lid recess
    floor: float = 2.0
    key_depth: float = 0.4       # two 0.2 mm layers of the key filament
    well_extra: float = 0.6      # well depth = stack x piece thickness + this
    lid_base_extra: float = 0.4  # lid = relief on a base this much thicker than the pieces' (it rests on the deck)
    lid_headroom: float = 0.2    # rim stands this far above the lid's tallest point
    notch_r: float = 10.0        # finger notch in the rim to lift the lid
    key_line: float = 0.7        # width of the piece outlines in the key
    res: float = 0.5             # packing raster, mm
    angles: int = 24             # packing rotations per item


@dataclass
class Well:
    kind: str          # "tile": the whole-tile shape; "special": the union of a few edge pieces with slivers
    n: int             # well number (1..), as in the README and pieces.json
    count: int         # pieces stacked in it
    members: list      # piece numbers (special wells; tile wells take any tile-shaped piece)
    angle: float
    dx: float
    dy: float
    poly: Polygon      # the well outline in box coordinates (clearance included)
    c: tuple           # canonical-frame point that the packing centred on (well = canon - c, rotated, moved)


@dataclass
class Layout:
    margin: float
    per_well: int      # deepest stack
    wells: list = field(default_factory=list)
    stored: dict = field(default_factory=dict)   # piece number -> well number
    recess: Polygon = None
    container: Polygon = None
    base: str = ""
    volume: float = 0.0
    ref: int = 0       # index of the piece whose tile frame the wells are drawn in


# ---------------------------------------------------------------- raster packing
def _raster(poly, x0, y0, nx, ny, res, grow):
    """Cells whose centre lies within poly grown by `grow` (conservative for obstacles)."""
    g = poly.buffer(grow) if grow else poly
    xs = x0 + (np.arange(nx) + 0.5) * res
    ys = y0 + (np.arange(ny) + 0.5) * res
    X, Y = np.meshgrid(xs, ys)
    return shapely.contains_xy(g, X, Y)


def pack(container: Polygon, items, spacing, res=0.5, angles=24, log=None):
    """Place every item (Polygon, centred on its own centroid) inside the container, at least
    `spacing` apart, bottom-left first. Returns [(angle, dx, dy, placed_poly)] or None."""
    x0, y0, x1, y1 = container.bounds
    nx, ny = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    # Every point of an item lies within res/sqrt2 of a cell centre that its (grown) raster marks, so
    # growing the items by that and obstacles by `spacing` keeps every pair `spacing` apart.
    g = 0.72 * res
    occ = ~_raster(container, x0, y0, nx, ny, res, -g)
    order = sorted(range(len(items)), key=lambda i: -items[i].area)
    out = [None] * len(items)
    FY, FX = 1 << (ny * 2 - 1).bit_length(), 1 << (nx * 2 - 1).bit_length()
    kern_cache = {}
    for done, i in enumerate(order):
        F_occ = np.fft.rfft2(occ.astype(np.float32), (FY, FX))
        best = None
        key = items[i].wkb
        if key not in kern_cache:
            ks = []
            for k in range(angles):
                a = 360.0 * k / angles
                p = affinity.rotate(items[i], a, origin=(0, 0))
                bx0, by0, bx1, by1 = p.bounds
                kx, ky = int(math.ceil((bx1 - bx0) / res)) + 2, int(math.ceil((by1 - by0) / res)) + 2
                ox, oy = bx0 - res, by0 - res
                core = _raster(p, ox, oy, kx, ky, res, g)
                F_k = np.fft.rfft2(core[::-1, ::-1].astype(np.float32), (FY, FX))
                ks.append((a, p, ox, oy, kx, ky, F_k))
            kern_cache[key] = ks
        for a, p, ox, oy, kx, ky, F_k in kern_cache[key]:
            if kx > nx or ky > ny:
                continue
            hit = np.fft.irfft2(F_occ * F_k, (FY, FX))[ky - 1:ny, kx - 1:nx]   # valid offsets only
            free = np.argwhere(hit < 0.5)
            if not len(free):
                continue
            r, c = free[np.lexsort((free[:, 1], free[:, 0]))[0]]               # lowest row, then left
            score = (r, c)
            if best is None or score < best[0]:
                best = (score, a, p, ox, oy, r, c)
        if best is None:
            return None
        _, a, p, ox, oy, r, c = best
        dx, dy = x0 + c * res - ox, y0 + r * res - oy
        placed = affinity.translate(p, dx, dy)
        out[i] = (a, dx, dy, placed)
        occ |= _raster(placed, x0, y0, nx, ny, res, spacing + 0.02)
        if log:
            log(f"\r  packed {done + 1}/{len(items)}", end="")
    if log:
        log("")
    return out


def _affine(A):
    return [A[0, 0], A[0, 1], A[1, 0], A[1, 1], A[0, 2], A[1, 2]]


def stack_groups(pieces2d, is_edge, frames, tol=1.2):
    """Every piece in its own tile's frame, laid over one reference whole tile. Pieces that lie inside
    the whole tile (all interior pieces, and edge pieces that are just a tile cut by the outline)
    share the tile-shaped wells, aligned on the tile's remaining edges. Edge pieces that took over a
    neighbour's sliver stick out of it: they share wells shaped as the union of a few of them, as long
    as that union is at most `tol` x the largest piece's area (so they cannot rattle far).
    Returns ref index, [(kind, canonical shape, [piece indices])]."""
    inner = [i for i, e in enumerate(is_edge) if not e]
    areas = [p.area for p in pieces2d]
    ref = inner[0] if inner else int(np.argsort(areas)[len(areas) // 2])
    Aref = frames[ref]
    canon = pieces2d[ref]
    tile, over = [], []
    for i, p in enumerate(pieces2d):
        q = affinity.affine_transform(p, _affine(Aref @ np.linalg.inv(frames[i])))
        (tile if q.within(canon.buffer(0.01)) else over).append((i, q))
    groups = [["tile", canon, [i for i, _ in tile]]]
    special = []
    for i, q in sorted(over, key=lambda t: -t[1].area):
        best = None
        for g in special:
            u = unary_union([g[1], q])
            if u.area <= tol * max(q.area, max(areas[j] for j in g[2])) and (best is None or u.area < best[1].area):
                best = (g, u)
        if best:
            best[0][1] = best[1]
            best[0][2].append(i)
        else:
            special.append(["special", q, [i]])
    return ref, groups + special


def frame_to_well(frames, ref, i, w: Well):
    """Shapely affine params taking piece i (top-view coordinates) to its place in well w."""
    r = math.radians(w.angle)
    M = (np.array([[1, 0, w.dx], [0, 1, w.dy], [0, 0, 1.0]])
         @ np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1.0]])
         @ np.array([[1, 0, -w.c[0]], [0, 1, -w.c[1]], [0, 0, 1.0]])
         @ frames[ref] @ np.linalg.inv(frames[i]))
    return _affine(M)


def plan_layout(outline: Polygon, pieces2d, is_edge, frames, thickness, lid_thickness, bed, P: BoxParams,
                log=print):
    """The box with the smallest footprint (lid size), then the shallowest stacks, that holds every
    piece stacked in a well shaped like its tile (or like a few sliver-carrying edge pieces),
    aligned on the tile's edges."""
    ref, groups = stack_groups(pieces2d, is_edge, frames)
    shapes_ = []   # (kind, well outline in the reference frame, its centroid, members)
    for gk, g, members in groups:
        q = g.buffer(P.pocket_clear, join_style="mitre", mitre_limit=4)
        shapes_.append((gk, q, (q.centroid.x, q.centroid.y), members))
    centred = [affinity.translate(q, -c[0], -c[1]) for _, q, c, _ in shapes_]
    log(f"  stacks: {len(groups[0][2])} pieces fit the whole-tile well, "
        f"{sum(len(m) for _, _, m in groups[1:])} sliver pieces in {len(groups) - 1} shapes "
        f"({', '.join(str(len(m)) for _, _, m in groups[1:]) or '-'})")

    def height(per_well):
        return P.floor + per_well * thickness + P.well_extra + lid_thickness + P.lid_headroom

    bases = [("shape", outline)]
    if outline.convex_hull.area > outline.area * 1.02:
        bases.append(("convex hull", outline.convex_hull))
    tried, seen = 0, set()
    for base_name, base, margin in [(b, g, m) for b, g in bases for m in (3, 5, 8, 11, 14, 18, 22, 26, 30)]:
        recess = base.buffer(margin, join_style="round")
        outer = recess.buffer(P.rim)
        x0, y0, x1, y1 = outer.bounds
        if x1 - x0 > bed[0] - 10 or y1 - y0 > bed[1] - 10:
            continue
        container = recess.buffer(-P.pack_inset)
        for per_well in range(1, 41):
            counts = tuple(math.ceil(len(m) / per_well) for *_, m in shapes_)
            if (base_name, margin, counts) in seen:
                continue
            seen.add((base_name, margin, counts))
            items = [centred[j] for j, k in enumerate(counts) for _ in range(k)]
            if sum(p.buffer(P.spacing / 2).area for p in items) > 0.95 * container.area:
                continue
            tried += 1
            fill = sum(p.buffer(P.spacing / 2).area for p in items) / container.area
            log(f"  try: box follows the {base_name}, lid margin {margin} mm, stacks of {per_well}: {len(items)} wells "
                f"({fill:.0%} of the floor)")
            for angles in (P.angles, P.angles // 2):   # a coarser set of turns sometimes nests better
                res = pack(container, items, P.spacing, P.res, angles, log=lambda *a, **k: print(*a, **k, flush=True))
                if res is not None:
                    break
            if res is None:
                continue
            L = Layout(margin, 0, recess=recess, container=container, base=base_name, ref=ref)
            it = iter(res)
            for (gk, _, c, members), k in zip(shapes_, counts):
                for j in range(k):   # spread the pieces evenly over this shape's wells: shallowest stacks
                    ch = members[j::k]
                    a, dx, dy, poly = next(it)
                    w = Well(gk, len(L.wells) + 1, len(ch), [i + 1 for i in ch] if gk == "special" else [],
                             a, dx, dy, poly, c)
                    L.wells.append(w)
                    for i in ch:
                        L.stored[i + 1] = w.n
            L.per_well = max(w.count for w in L.wells)
            L.volume = outer.area * height(L.per_well)
            log(f"  packs: {len(L.wells)} wells, deepest stack {L.per_well}, box "
                f"{x1 - x0:.0f} x {y1 - y0:.0f} x {height(L.per_well):.1f} mm")
            return L, pieces2d[ref]
    raise SystemExit(f"box: the {len(pieces2d)} pieces do not stack into a box that fits the "
                     f"{bed[0]:g}x{bed[1]:g} bed ({tried} layouts tried)")


def check_layout(L: Layout, P: BoxParams):
    polys = [w.poly for w in L.wells]
    probs = []
    for i, p in enumerate(polys):
        if not p.within(L.container.buffer(1e-6)):
            probs.append(f"pocket {i} leaves the container by {p.difference(L.container).area:.2f} mm^2")
    tree = shapely.STRtree(polys)
    dmin = float("inf")
    for i, p in enumerate(polys):
        for j in tree.query(p.buffer(P.spacing * 2)):
            if j > i:
                d = p.distance(polys[j])
                dmin = min(dmin, d)
                if d < P.spacing - 0.05:
                    probs.append(f"pockets {i} and {j} only {d:.2f} mm apart")
    return probs, dmin


# ---------------------------------------------------------------- key drawing
def text_polys(text, height, bold=True):
    """Outline of text (height = cap height, mm), centred on the origin."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    tp = TextPath((0, 0), text, size=10, prop=FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal"))
    rings = [Polygon(r) for r in tp.to_polygons() if len(r) >= 3]
    g = Polygon()
    for r in rings:  # even-odd fill
        g = g.symmetric_difference(r.buffer(0))
    x0, y0, x1, y1 = g.bounds
    s = height / (y1 - y0) if y1 > y0 else 1
    g = affinity.scale(g, s, s, origin=(0, 0))
    c = g.envelope.centroid
    return affinity.translate(g, -c.x, -c.y)


def key_drawing(tiles, outline, title, P: BoxParams):
    """Solution key in top-view coordinates (as the finished puzzle looks): piece outlines + numbers."""
    lines = []
    for p, _ in tiles:
        lines.append(p.exterior)
    lines.append(outline.exterior)
    ink = MultiLineString([list(l.coords) for l in lines]).buffer(P.key_line / 2, cap_style="round", join_style="round")
    nums = []
    for n, (p, _) in enumerate(tiles, 1):
        c, r = inscribed(p)
        h = min(6.0, max(2.6, r * 0.75))
        while h >= 2.4:
            g = affinity.translate(text_polys(str(n), h), c.x, c.y)
            if g.within(p.buffer(-P.key_line)):
                break
            h -= 0.4
        nums.append(g)
    return unary_union([ink, *nums])


# ---------------------------------------------------------------- the box
def build_box(L: Layout, thickness, lid_thickness, P: BoxParams, key2d):
    deck = P.floor + L.per_well * thickness + P.well_extra
    top = deck + lid_thickness + P.lid_headroom
    outer = L.recess.buffer(P.rim)
    body = prism(outer, 0, top) - prism(L.recess, deck, top + 1)
    for w in L.wells:   # each well as deep as its own stack: less to print, easier to pick from
        body = body - prism(w.poly, deck - (w.count * thickness + P.well_extra), deck + 1)
    # finger notch on the +x side, through the rim and 1.2 mm into the deck
    xmax = L.recess.bounds[2]
    ys = [y for x, y in L.recess.exterior.coords if abs(x - xmax) < 1e-6] or [0.0]
    notch = Point(xmax, float(np.mean(ys))).buffer(P.notch_r, 64)
    body = body - prism(notch, deck - 1.2, top + 1)
    key = None
    if key2d is not None and not key2d.is_empty:
        k = affinity.scale(key2d, -1, 1, origin=(0, 0)).intersection(outer.buffer(-1.0))
        key = prism(k, 0, P.key_depth)
        body = body - key
    # merge near-coincident vertices (< 1 um) the booleans leave, so the 3MF round trip stays closed
    body = body.simplify(1e-3)
    key = key.simplify(1e-3) if key is not None else None
    return body, key, dict(deck=deck, top=top, outer=outer, notch=notch)
