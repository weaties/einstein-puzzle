"""Storage box for a monotile puzzle. Two kinds:

loose (the default): one open cavity, just big enough for the pieces laid flat in a few layers
    (plan_loose / build_loose_box). The lid with the picture rests on a ledge at the top of the
    cavity, and the solution key is inlaid in the floor, shrunk to fit as long as its numbers stay
    legible. The box size is chosen for the smallest volume.

wells: every piece stacks in a tile-shaped well, edge pieces aligned on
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
    # loose box (not printed yet: every number here is a first guess until a coupon says otherwise)
    loose_gap: float = 1.0       # between pieces in the packing that proves they fit (slop for hand packing)
    loose_angles: int = 12       # rotations tried per piece in that packing
    loose_headroom: float = 1.0  # above the top layer of pieces, under the lid
    ledge: float = 1.5           # the lid rests on this ledge around the top of the cavity
    corner_r: float = 4.0        # cavity corner radius
    key_min_digit: float = 3.0   # smallest number on a shrunken key, cap height mm (strokes ~0.5 mm)
    key_digit_width: float = 0.8 # key numbers are squeezed to this width: 3-digit numbers fit small pieces
    key_floor_digit: float = 2.0 # tiny edge pieces that cannot take key_min_digit even at full size: no smaller than this
    key_min_contrast: float = 3.0  # luminance contrast ratio, key filament : box filament (WCAG large text)
    # the message (--message): debossed in the box's front wall and under the lid, and inlaid in the
    # key's filament on the box's inside floor
    msg_wall_depth: float = 0.6  # deboss into the front wall (the thinnest wall there is the 2 mm rim)
    msg_lid_depth: float = 0.4   # deboss under the lid (its base is 1.2 mm; 0.8 mm of opaque base stays)
    msg_floor_depth: float = 0.4 # inlay in the box floor's top face (two 0.2 mm layers)
    msg_max_cap: float = 8.0     # letters no bigger than this (cap height, mm)
    msg_min_cap: float = 3.0     # nor smaller: below this the message is left off with a warning
    msg_margin: float = 2.0      # clear of the wall's edges and corners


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


def pack(container: Polygon, items, spacing, res=0.5, angles=24, log=None, partial=False):
    """Place every item (Polygon, centred on its own centroid) inside the container, at least
    `spacing` apart, bottom-left first. Returns [(angle, dx, dy, placed_poly)] or None.
    partial: place what fits and leave None for the rest (items that are the same object as one
    that did not fit are not tried again)."""
    x0, y0, x1, y1 = container.bounds
    nx, ny = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    # Every point of an item lies within res/sqrt2 of a cell centre that its (grown) raster marks, so
    # growing the items by that and obstacles by `spacing` keeps every pair `spacing` apart.
    g = 0.72 * res
    occ = ~_raster(container, x0, y0, nx, ny, res, -g)
    order = sorted(range(len(items)), key=lambda i: -items[i].area)
    out = [None] * len(items)
    FY, FX = 1 << (ny * 2 - 1).bit_length(), 1 << (nx * 2 - 1).bit_length()
    kern_cache, failed = {}, set()
    for done, i in enumerate(order):
        key = items[i].wkb
        if key in failed:
            continue
        F_occ = np.fft.rfft2(occ.astype(np.float32), (FY, FX))
        best = None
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
            if not partial:
                return None
            failed.add(key)
            continue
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


def _number_angles(p):
    """Turns to try for a piece's number: level first, then along the piece's long axis (never upside down)."""
    r = p.minimum_rotated_rectangle
    xy = list(r.exterior.coords)[:3]
    e1, e2 = np.subtract(xy[1], xy[0]), np.subtract(xy[2], xy[1])
    e = e1 if np.hypot(*e1) >= np.hypot(*e2) else e2
    a = math.degrees(math.atan2(e[1], e[0]))
    a = (a + 90) % 180 - 90
    out = [0.0]
    for b in (a, a + 30, a - 30):
        b = (b + 90) % 180 - 90
        if all(abs(b - o) > 8 for o in out):
            out.append(b)
    return out


def _fit_number(p, text, lo, P: BoxParams):
    """The number `text` inside piece p, as big as fits (up to 6 mm), level or turned along the piece.
    Returns (glyph, height, fits at >= lo)."""
    c, r = inscribed(p)
    room = p.buffer(-P.key_line)
    angles = _number_angles(p)
    h = min(6.0, max(lo + 0.2, r * 0.75))
    while True:
        base = affinity.scale(text_polys(text, h), P.key_digit_width, 1, origin=(0, 0))
        for a in angles:
            q = affinity.translate(affinity.rotate(base, a, origin=(0, 0)), c.x, c.y)
            if q.within(room):
                return q, h, True
        if h - 0.2 < lo - 1e-9:
            return affinity.translate(base, c.x, c.y), h, False
        h -= 0.2


def key_numbers(tiles, P: BoxParams, scale=1.0, min_h=2.4, need=None):
    """Each piece's number, as big as fits inside the piece (scaled about the origin).
    need: per piece, the smallest acceptable height (default min_h for all).
    Returns (glyphs, smallest height used, piece numbers whose number fits at no acceptable height)."""
    nums, smallest, misses = [], float("inf"), []
    for n, (p, _) in enumerate(tiles, 1):
        p = affinity.scale(p, scale, scale, origin=(0, 0)) if scale != 1 else p
        g, h, ok = _fit_number(p, str(n), need[n - 1] if need else min_h, P)
        if not ok:
            misses.append(n)
        smallest = min(smallest, h)
        nums.append(g)
    return nums, smallest, misses


def key_needs(tiles, P: BoxParams):
    """Per piece, the smallest number height a shrunken key must still give it: key_min_digit, or for
    a piece too small for that even at full size, the largest that fits there (at least key_floor_digit)."""
    need = []
    for n, (p, _) in enumerate(tiles, 1):
        _, h, ok = _fit_number(p, str(n), P.key_min_digit, P)
        if not ok:
            _, h, ok = _fit_number(p, str(n), P.key_floor_digit, P)
            h = round(h, 2) if ok else P.key_floor_digit
        need.append(P.key_min_digit if h >= P.key_min_digit else h)
    return need


def key_drawing(tiles, outline, title, P: BoxParams, scale=1.0, min_h=2.4, need=None):
    """Solution key in top-view coordinates (as the finished puzzle looks): piece outlines + numbers,
    the whole drawing shrunk by `scale` (line width kept). Returns the drawing; key_numbers says
    whether every number fits."""
    sc = (lambda g: affinity.scale(g, scale, scale, origin=(0, 0))) if scale != 1 else (lambda g: g)
    lines = [sc(p).exterior for p, _ in tiles] + [sc(outline).exterior]
    ink = MultiLineString([list(l.coords) for l in lines]).buffer(P.key_line / 2, cap_style="round", join_style="round")
    nums, _, _ = key_numbers(tiles, P, scale, min_h, need)
    return unary_union([ink, *nums])


def key_min_scale(tiles, P: BoxParams, need, lo=0.3):
    """Smallest scale (to 0.01) at which every number on the key still fits at its needed height."""
    fits = lambda sc: not key_numbers(tiles, P, sc, P.key_min_digit, need)[2]
    if not fits(1.0):
        return 1.0
    a, b = lo, 1.0
    if fits(a):
        return a
    while b - a > 0.01:
        m = (a + b) / 2
        a, b = (a, m) if fits(m) else (m, b)
    return round(b + 0.005, 2)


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


# ---------------------------------------------------------------- the loose box (default)
@dataclass
class Loose:
    cavity: Polygon        # inside of the box, where the pieces lie
    recess: Polygon        # the lid drops into this, resting on the ledge at `deck`
    outer: Polygon
    key_scale: float
    layers: list           # per layer: [(piece index, placed polygon)], the packing that proves they fit
    depth: float           # cavity depth, floor to ledge
    height: float          # whole box
    volume: float          # outer volume, mm^3
    key_need: list = None  # per piece, the smallest number height the key must give it

    @property
    def per_layer(self):
        return [len(l) for l in self.layers]


def rounded_rect(w, h, r):
    return Polygon([(-w / 2 + r, -h / 2 + r), (w / 2 - r, -h / 2 + r), (w / 2 - r, h / 2 - r), (-w / 2 + r, h / 2 - r)]
                   ).buffer(r, 16)


def canonical_items(pieces2d, is_edge, frames):
    """Each piece as a shape to pack, turned into the reference tile's frame and centred. Pieces that
    lie inside the whole tile (interior pieces, plain edge pieces) all use the whole tile: one shape,
    so the packer's kernels are shared, and a little conservative for the edge pieces."""
    ref, groups = stack_groups(pieces2d, is_edge, frames)
    canon = groups[0][1]
    c = canon.centroid
    tile = affinity.translate(canon, -c.x, -c.y)
    items = [None] * len(pieces2d)
    for i in groups[0][2]:
        items[i] = tile
    Aref = frames[ref]
    for _, _, members in groups[1:]:
        for i in members:
            q = affinity.affine_transform(pieces2d[i], _affine(Aref @ np.linalg.inv(frames[i])))
            items[i] = affinity.translate(q, -q.centroid.x, -q.centroid.y)
    return items


def pack_layers(container, items, P: BoxParams, max_layers=60):
    """Lay the items flat, layer by layer, each layer packed as full as it goes. Returns
    [[(item index, placed polygon)]] or None if some item fits in no layer."""
    remaining = list(range(len(items)))
    layers = []
    while remaining and len(layers) < max_layers:
        res = pack(container, [items[j] for j in remaining], P.loose_gap, P.res, P.loose_angles, partial=True)
        if res is None:
            return None
        layer = [(remaining[k], r[3]) for k, r in enumerate(res) if r is not None]
        if not layer:
            return None
        layers.append(layer)
        remaining = [remaining[k] for k, r in enumerate(res) if r is None]
    return None if remaining else layers


def plan_loose(outline: Polygon, tiles, pieces2d, is_edge, frames, thickness, lid_thickness, bed, P: BoxParams,
               log=print):
    """The smallest-volume box that holds the pieces flat in layers, with the key (shrunk as far as
    its numbers allow) under the floor and the picture lid on top."""
    need = key_needs(tiles, P)
    s_key = key_min_scale(tiles, P, need)
    x0, y0, x1, y1 = outline.bounds
    kw, kh = (x1 - x0) * s_key, (y1 - y0) * s_key
    kcx, kcy = (x0 + x1) / 2 * s_key, (y0 + y1) / 2 * s_key   # the box is centred on the key
    wall = P.ledge + P.rim
    # the key (with its outline's line width) must fit under the floor with 1 mm to spare, rounded
    # corners included
    cw0, ch0 = (max(k + P.key_line + 2 - 2 * wall, 10.0) for k in (kw, kh))
    key_area = affinity.scale(outline, s_key, s_key, origin=(0, 0)).buffer(P.key_line / 2 + 1.0)
    while not key_area.within(affinity.translate(rounded_rect(cw0, ch0, P.corner_r), kcx, kcy).buffer(wall)):
        cw0, ch0 = cw0 + 0.5, ch0 + 0.5
    items = canonical_items(pieces2d, is_edge, frames)
    biggest = max(math.dist(*[(b[0], b[1]), (b[2], b[3])]) for b in (q.bounds for q in items))
    small = sum(h < P.key_min_digit for h in need)
    log(f"  key: {s_key:.2f} x full size (numbers >= {P.key_min_digit:g} mm"
        + (f"; {small} tiny edge pieces as big as they take, >= {min(need):.1f} mm" if small else "")
        + f"), {kw:.0f} x {kh:.0f} mm; "
        f"{len(items)} pieces, {len({q.wkb for q in items})} distinct shapes to pack")

    def box_height(n_layers):
        depth = n_layers * thickness + P.loose_headroom
        return depth, P.floor + depth + lid_thickness + P.lid_headroom

    best, tried = None, 0
    for f in (1.0, 1.08, 1.16, 1.25, 1.35, 1.5, 1.7, 1.9, 2.2, 2.6, 3.0):
        cw, ch = cw0 * f, ch0 * f
        if min(cw, ch) < 0.5 * biggest:     # no piece would lie flat in it
            continue
        if cw + 2 * wall > bed[0] - 10 or ch + 2 * wall > bed[1] - 10:
            break
        cavity = affinity.translate(rounded_rect(cw, ch, P.corner_r), kcx, kcy)
        outer = cavity.buffer(wall, join_style="round")
        # a lower bound on the layers, from area: skip footprints that cannot beat the best so far
        min_layers = math.ceil(sum(q.area for q in items) / cavity.area)
        if best and outer.area * box_height(min_layers)[1] >= best.volume:
            continue
        tried += 1
        layers = pack_layers(cavity.buffer(-0.01), items, P)
        if layers is None:
            log(f"  try: cavity {cw:.0f} x {ch:.0f} mm: a piece does not fit")
            continue
        depth, height = box_height(len(layers))
        vol = outer.area * height
        log(f"  try: cavity {cw:.0f} x {ch:.0f} mm: {len(layers)} layers "
            f"({', '.join(str(len(l)) for l in layers)}), box {cw + 2 * wall:.0f} x {ch + 2 * wall:.0f} x {height:.1f} mm, "
            f"{vol / 1000:.0f} cm3")
        if best is None or vol < best.volume:
            best = Loose(cavity, cavity.buffer(P.ledge, join_style="round"), outer, s_key, layers, depth, height, vol, need)
    if best is None:
        raise SystemExit(f"box: no loose box for {len(items)} pieces fits the {bed[0]:g}x{bed[1]:g} bed "
                         f"({tried} sizes tried)")
    return best


def check_loose(Lz: Loose, n_pieces, thickness, P: BoxParams):
    probs = []
    seen = sorted(i for l in Lz.layers for i, _ in l)
    if seen != list(range(n_pieces)):
        probs.append(f"the packing holds {len(seen)} of {n_pieces} pieces")
    dmin = float("inf")
    for k, l in enumerate(Lz.layers, 1):
        polys = [q for _, q in l]
        for q in polys:
            if not q.within(Lz.cavity.buffer(1e-6)):
                probs.append(f"layer {k}: a piece leaves the cavity")
        tree = shapely.STRtree(polys)
        for i, q in enumerate(polys):
            for j in tree.query(q.buffer(P.loose_gap * 2)):
                if j > i:
                    d = q.distance(polys[j])
                    dmin = min(dmin, d)
                    if d < P.loose_gap - 0.05:
                        probs.append(f"layer {k}: two pieces only {d:.2f} mm apart")
    if Lz.depth < len(Lz.layers) * thickness:
        probs.append(f"cavity {Lz.depth:.1f} mm deep, {len(Lz.layers)} layers need {len(Lz.layers) * thickness:.1f}")
    return probs, dmin


def build_loose_box(Lz: Loose, lid_thickness, P: BoxParams, key2d):
    deck = P.floor + Lz.depth
    top = deck + lid_thickness + P.lid_headroom
    body = prism(Lz.outer, 0, top) - prism(Lz.cavity, P.floor, top + 1) - prism(Lz.recess, deck, top + 1)
    xmax = Lz.recess.bounds[2]
    notch = Point(xmax, Lz.cavity.centroid.y).buffer(min(P.notch_r, 0.12 * (Lz.recess.bounds[3] - Lz.recess.bounds[1])), 64)
    body = body - prism(notch, deck - 1.2, top + 1)
    key = None
    if key2d is not None and not key2d.is_empty:
        k = affinity.scale(key2d, -1, 1, origin=(0, 0)).intersection(Lz.outer.buffer(-1.0))
        key = prism(k, 0, P.key_depth)
        body = body - key
    body = body.simplify(1e-3)
    key = key.simplify(1e-3) if key is not None else None
    return body, key, dict(deck=deck, top=top, outer=Lz.outer, notch=notch)


# ---------------------------------------------------------------- the message (a gift inscription)
def text_block(lines, cap_h, line_gap=1.6):
    """Lines of bold text, each centred, cap height cap_h (mm), centred on the origin as a whole."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    prop = FontProperties(family="DejaVu Sans", weight="bold")
    # the font size whose capital H is cap_h tall
    hb = TextPath((0, 0), "H", size=10, prop=prop).get_extents()
    size = 10 * cap_h / hb.height
    out = []
    for k, line in enumerate(lines):
        if not line.strip():
            continue
        g = Polygon()
        for r in TextPath((0, 0), line, size=size, prop=prop).to_polygons():
            if len(r) >= 3:
                g = g.symmetric_difference(Polygon(r).buffer(0))   # even-odd fill
        x0, _, x1, _ = g.bounds
        out.append(affinity.translate(g, -(x0 + x1) / 2, -k * cap_h * line_gap))
    if not out:
        return Polygon()
    g = unary_union(out)
    x0, y0, x1, y1 = g.bounds
    return affinity.translate(g, -(x0 + x1) / 2, -(y0 + y1) / 2)


def fit_text(lines, width, height, max_cap, min_cap):
    """The text block as big as fits width x height, cap height <= max_cap. Returns (polygon or None
    if it would be smaller than min_cap, cap height)."""
    g1 = text_block(lines, 1.0)
    if g1.is_empty:
        return None, 0.0
    x0, y0, x1, y1 = g1.bounds
    cap = min(max_cap, width / (x1 - x0), height / (y1 - y0))
    if cap < min_cap:
        return None, cap
    return text_block(lines, cap), cap


def front_wall_text(outer: Polygon, top, lines, P: BoxParams):
    """The message debossed into the box's front (-y) wall, reading normally from the front.
    Returns (Manifold or None, cap height, why not)."""
    x0, y0, x1, y1 = outer.bounds
    flat = [x for x, y in outer.exterior.coords if y < y0 + 0.01]
    width = (max(flat) - min(flat) if len(flat) >= 2 else 0) - 2 * P.msg_margin
    g, cap = fit_text(lines, width, top - 2 * P.msg_margin, P.msg_max_cap, P.msg_min_cap)
    if g is None:
        return None, cap, (f"the front wall has room for {cap:.1f} mm letters, under {P.msg_min_cap:g} mm"
                           if width > 0 else "the box has no flat front wall")
    cx = (max(flat) + min(flat)) / 2
    m = prism(g, 0, P.msg_wall_depth + 0.2)            # text in the (u, v) plane, w = depth
    m = m.rotate((90, 0, 0))                            # (u, v, w) -> (u, -w, v): v up, depth toward -y
    m = m.translate((cx, y0 + P.msg_wall_depth, top / 2))
    return m, cap, ""


def lid_underside_text(lid_poly: Polygon, lines, P: BoxParams):
    """The message to deboss in the lid's bottom face, mirrored so it reads with the lid turned over.
    (Not a coloured inlay: Bambu Studio only honours per-layer filament changes, which the picture
    needs, on a plate where every object is in one filament.) Returns (Manifold or None, cap, why not)."""
    x0, y0, x1, y1 = lid_poly.bounds
    g, cap = fit_text(lines, 0.8 * (x1 - x0), 0.6 * (y1 - y0), P.msg_max_cap, P.msg_min_cap)
    if g is None:
        return None, cap, f"the lid has room for {cap:.1f} mm letters, under {P.msg_min_cap:g} mm"
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    g = affinity.translate(affinity.scale(g, -1, 1, origin=(0, 0)), cx, cy)
    if not g.within(lid_poly.buffer(-2.0)):
        return None, cap, "the message does not fit inside the lid"
    return prism(g, 0, P.msg_lid_depth), cap, ""


def floor_text(cavity: Polygon, floor, lines, P: BoxParams):
    """The message inlaid in the top of the box's floor, reading from above (seen when the box is
    empty). Returns (Manifold or None, cap height, why not)."""
    x0, y0, x1, y1 = cavity.bounds
    g, cap = fit_text(lines, 0.8 * (x1 - x0), 0.6 * (y1 - y0), P.msg_max_cap, P.msg_min_cap)
    if g is None:
        return None, cap, f"the floor has room for {cap:.1f} mm letters, under {P.msg_min_cap:g} mm"
    g = affinity.translate(g, (x0 + x1) / 2, (y0 + y1) / 2)
    if not g.within(cavity.buffer(-2.0)):
        return None, cap, "the message does not fit on the floor"
    return prism(g, floor - P.msg_floor_depth, floor), cap, ""
