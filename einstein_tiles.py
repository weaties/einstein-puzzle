"""Aperiodic monotile patches: the hat and the (curved) Spectre.

Hat: the H/T/P/F metatile substitution of Smith, Myers, Kaplan & Goodman-Strauss,
"An aperiodic monotile" (2023), ported from Craig Kaplan's hatviz (BSD-3,
https://github.com/isohedral/hatviz).

Spectre: the Gamma..Psi supertile substitution from "A chiral aperiodic monotile"
(same authors, 2023), ported from Kaplan's spectre demo, with every edge replaced by
the same point-symmetric S-curve, so that mirror images can no longer tile.

Affine transforms are 6-tuples [a, b, c, d, e, f]:  x' = a x + b y + c,  y' = d x + e y + f.
Public API: hat_patch(level), spectre_patch(level) -> list of (transform, mirrored) and
tile_polygon(kind) -> the prototile outline (N x 2 array) in the same units.
"""
from __future__ import annotations

import math

import numpy as np

# ---------------------------------------------------------------- affine helpers
IDENT = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)


def mul(A, B):
    return (A[0] * B[0] + A[1] * B[3], A[0] * B[1] + A[1] * B[4], A[0] * B[2] + A[1] * B[5] + A[2],
            A[3] * B[0] + A[4] * B[3], A[3] * B[1] + A[4] * B[4], A[3] * B[2] + A[4] * B[5] + A[5])


def inv(T):
    det = T[0] * T[4] - T[1] * T[3]
    return (T[4] / det, -T[1] / det, (T[1] * T[5] - T[2] * T[4]) / det,
            -T[3] / det, T[0] / det, (T[2] * T[3] - T[0] * T[5]) / det)


def ttrans(tx, ty):
    return (1.0, 0.0, tx, 0.0, 1.0, ty)


def trot(ang):
    c, s = math.cos(ang), math.sin(ang)
    return (c, -s, 0.0, s, c, 0.0)


def rot_about(p, ang):
    return mul(ttrans(p[0], p[1]), mul(trot(ang), ttrans(-p[0], -p[1])))


def tpt(T, p):
    return (T[0] * p[0] + T[1] * p[1] + T[2], T[3] * p[0] + T[4] * p[1] + T[5])


def padd(p, q):
    return (p[0] + q[0], p[1] + q[1])


def psub(p, q):
    return (p[0] - q[0], p[1] - q[1])


def match_seg(p, q):
    return (q[0] - p[0], p[1] - q[1], p[0], q[1] - p[1], q[0] - p[0], p[1])


def match_two(p1, q1, p2, q2):
    """Similarity taking segment p1-q1 onto p2-q2."""
    return mul(match_seg(p2, q2), inv(match_seg(p1, q1)))


def intersect(p1, q1, p2, q2):
    d = (q2[1] - p2[1]) * (q1[0] - p1[0]) - (q2[0] - p2[0]) * (q1[1] - p1[1])
    ua = ((q2[0] - p2[0]) * (p1[1] - p2[1]) - (q2[1] - p2[1]) * (p1[0] - p2[0])) / d
    return (p1[0] + ua * (q1[0] - p1[0]), p1[1] + ua * (q1[1] - p1[1]))


def det(T):
    return T[0] * T[4] - T[1] * T[3]


# ---------------------------------------------------------------- the hat
HR3 = math.sqrt(3) / 2


def hex_pt(x, y):
    return (x + 0.5 * y, HR3 * y)


HAT_OUTLINE = [hex_pt(0, 0), hex_pt(-1, -1), hex_pt(0, -2), hex_pt(2, -2), hex_pt(2, -1),
               hex_pt(4, -2), hex_pt(5, -1), hex_pt(4, 0), hex_pt(3, 0), hex_pt(2, 2),
               hex_pt(0, 3), hex_pt(0, 2), hex_pt(-1, 2)]


class HatTile:
    def __init__(self, label):
        self.label = label


class MetaTile:
    def __init__(self, shape, width):
        self.shape = list(shape)
        self.width = width
        self.children = []  # (T, geom)

    def add(self, T, geom):
        self.children.append((T, geom))

    def eval_child(self, n, i):
        T, g = self.children[n]
        return tpt(T, g.shape[i])

    def recentre(self):
        cx = sum(p[0] for p in self.shape) / len(self.shape)
        cy = sum(p[1] for p in self.shape) / len(self.shape)
        self.shape = [psub(p, (cx, cy)) for p in self.shape]
        M = ttrans(-cx, -cy)
        self.children = [(mul(M, T), g) for T, g in self.children]


def _hat_init():
    H1, H, T, P, F = (HatTile(n) for n in ("H1", "H", "T", "P", "F"))
    ho = HAT_OUTLINE

    H_out = [(0, 0), (4, 0), (4.5, HR3), (2.5, 5 * HR3), (1.5, 5 * HR3), (-0.5, HR3)]
    Hm = MetaTile(H_out, 2)
    Hm.add(match_two(ho[5], ho[7], H_out[5], H_out[0]), H)
    Hm.add(match_two(ho[9], ho[11], H_out[1], H_out[2]), H)
    Hm.add(match_two(ho[5], ho[7], H_out[3], H_out[4]), H)
    Hm.add(mul(ttrans(2.5, HR3), mul((-0.5, -HR3, 0, HR3, -0.5, 0), (0.5, 0, 0, 0, -0.5, 0))), H1)

    T_out = [(0, 0), (3, 0), (1.5, 3 * HR3)]
    Tm = MetaTile(T_out, 2)
    Tm.add((0.5, 0, 0.5, 0, 0.5, HR3), T)

    P_out = [(0, 0), (4, 0), (3, 2 * HR3), (-1, 2 * HR3)]
    Pm = MetaTile(P_out, 2)
    Pm.add((0.5, 0, 1.5, 0, 0.5, HR3), P)
    Pm.add(mul(ttrans(0, 2 * HR3), mul((0.5, HR3, 0, -HR3, 0.5, 0), (0.5, 0, 0, 0, 0.5, 0))), P)

    F_out = [(0, 0), (3, 0), (3.5, HR3), (3, 2 * HR3), (-1, 2 * HR3)]
    Fm = MetaTile(F_out, 2)
    Fm.add((0.5, 0, 1.5, 0, 0.5, HR3), F)
    Fm.add(mul(ttrans(0, 2 * HR3), mul((0.5, HR3, 0, -HR3, 0.5, 0), (0.5, 0, 0, 0, 0.5, 0))), F)
    return Hm, Tm, Pm, Fm


_PATCH_RULES = [
    ['H'],
    [0, 0, 'P', 2], [1, 0, 'H', 2], [2, 0, 'P', 2], [3, 0, 'H', 2], [4, 4, 'P', 2],
    [0, 4, 'F', 3], [2, 4, 'F', 3], [4, 1, 3, 2, 'F', 0], [8, 3, 'H', 0], [9, 2, 'P', 0],
    [10, 2, 'H', 0], [11, 4, 'P', 2], [12, 0, 'H', 2], [13, 0, 'F', 3], [14, 2, 'F', 1],
    [15, 3, 'H', 4], [8, 2, 'F', 1], [17, 3, 'H', 0], [18, 2, 'P', 0], [19, 2, 'H', 2],
    [20, 4, 'F', 3], [20, 0, 'P', 2], [22, 0, 'H', 2], [23, 4, 'F', 3], [23, 0, 'F', 3],
    [16, 0, 'P', 2], [9, 4, 0, 2, 'T', 2], [4, 0, 'F', 3],
]


def _construct_patch(H, T, P, F):
    shapes = {'H': H, 'T': T, 'P': P, 'F': F}
    ret = MetaTile([], H.width)
    for r in _PATCH_RULES:
        if len(r) == 1:
            ret.add(IDENT, shapes[r[0]])
        elif len(r) == 4:
            Tc, g = ret.children[r[0]]
            poly = g.shape
            p = tpt(Tc, poly[(r[1] + 1) % len(poly)])
            q = tpt(Tc, poly[r[1]])
            ns = shapes[r[2]]
            npoly = ns.shape
            ret.add(match_two(npoly[r[3]], npoly[(r[3] + 1) % len(npoly)], p, q), ns)
        else:
            TP, gP = ret.children[r[0]]
            TQ, gQ = ret.children[r[2]]
            p = tpt(TQ, gQ.shape[r[3]])
            q = tpt(TP, gP.shape[r[1]])
            ns = shapes[r[4]]
            npoly = ns.shape
            ret.add(match_two(npoly[r[5]], npoly[(r[5] + 1) % len(npoly)], p, q), ns)
    return ret


def _construct_metatiles(patch):
    bps1 = patch.eval_child(8, 2)
    bps2 = patch.eval_child(21, 2)
    rbps = tpt(rot_about(bps1, -2.0 * math.pi / 3.0), bps2)

    p72 = patch.eval_child(7, 2)
    p252 = patch.eval_child(25, 2)

    llc = intersect(bps1, rbps, patch.eval_child(6, 2), p72)
    w = psub(patch.eval_child(6, 2), llc)

    nH_out = [llc, bps1]
    w = tpt(trot(-math.pi / 3), w)
    nH_out.append(padd(nH_out[1], w))
    nH_out.append(patch.eval_child(14, 2))
    w = tpt(trot(-math.pi / 3), w)
    nH_out.append(psub(nH_out[3], w))
    nH_out.append(patch.eval_child(6, 2))

    nH = MetaTile(nH_out, patch.width * 2)
    for ch in (0, 9, 16, 27, 26, 6, 1, 8, 10, 15):
        nH.add(*patch.children[ch])

    nP = MetaTile([p72, padd(p72, psub(bps1, llc)), bps1, llc], patch.width * 2)
    for ch in (7, 2, 3, 4, 28):
        nP.add(*patch.children[ch])

    nF = MetaTile([bps2, patch.eval_child(24, 2), patch.eval_child(25, 0), p252,
                   padd(p252, psub(llc, bps1))], patch.width * 2)
    for ch in (21, 20, 22, 23, 24, 25):
        nF.add(*patch.children[ch])

    AAA = nH_out[2]
    BBB = padd(nH_out[1], psub(nH_out[4], nH_out[5]))
    CCC = tpt(rot_about(BBB, -math.pi / 3), AAA)
    nT = MetaTile([BBB, CCC, AAA], patch.width * 2)
    nT.add(*patch.children[11])

    for m in (nH, nP, nF, nT):
        m.recentre()
    return nH, nT, nP, nF


def _collect(geom, T, out):
    if isinstance(geom, HatTile):
        out.append((T, geom.label))
        return
    for Tc, g in geom.children:
        _collect(g, mul(T, Tc), out)


def hat_patch(level: int):
    """Hats of an H supertile after `level` substitutions (level 0 = the 4-hat H metatile).
    Returns [(T, mirrored)]; T maps HAT_OUTLINE into the patch."""
    tiles = _hat_init()
    for _ in range(level):
        tiles = _construct_metatiles(_construct_patch(*tiles))
    out = []
    _collect(tiles[0], IDENT, out)
    return [(T, det(T) < 0) for T, _ in out]


# ---------------------------------------------------------------- the Spectre
SPECTRE = [(0.0, 0.0), (1.0, 0.0), (1.5, -HR3), (1.5 + HR3, -HR3 + 0.5), (1.5 + HR3, 1.5 - HR3),
           (2.5 + HR3, 1.5 - HR3), (3.0 + HR3, 1.5), (3.0, 2.0), (3.0 - HR3, 1.5),
           (2.5 - HR3, 1.5 + HR3), (1.5 - HR3, 1.5 + HR3), (0.5 - HR3, 1.5 + HR3),
           (-HR3, 1.5), (0.0, 1.0)]
SPECTRE_QUAD = [SPECTRE[3], SPECTRE[5], SPECTRE[7], SPECTRE[11]]


class SpecTile:
    def __init__(self, label):
        self.label = label
        self.quad = SPECTRE_QUAD


class SpecMeta:
    def __init__(self, tiles, transforms, quad):
        self.tiles, self.transforms, self.quad = tiles, transforms, quad


_SUPER_RULES = {
    "Gamma": ["Pi", "Delta", None, "Theta", "Sigma", "Xi", "Phi", "Gamma"],
    "Delta": ["Xi", "Delta", "Xi", "Phi", "Sigma", "Pi", "Phi", "Gamma"],
    "Theta": ["Psi", "Delta", "Pi", "Phi", "Sigma", "Pi", "Phi", "Gamma"],
    "Lambda": ["Psi", "Delta", "Xi", "Phi", "Sigma", "Pi", "Phi", "Gamma"],
    "Xi": ["Psi", "Delta", "Pi", "Phi", "Sigma", "Psi", "Phi", "Gamma"],
    "Pi": ["Psi", "Delta", "Xi", "Phi", "Sigma", "Psi", "Phi", "Gamma"],
    "Sigma": ["Xi", "Delta", "Xi", "Phi", "Sigma", "Pi", "Lambda", "Gamma"],
    "Phi": ["Psi", "Delta", "Psi", "Phi", "Sigma", "Pi", "Phi", "Gamma"],
    "Psi": ["Psi", "Delta", "Psi", "Phi", "Sigma", "Psi", "Phi", "Gamma"],
}


def _spectre_base():
    tiles = {k: SpecTile(k) for k in _SUPER_RULES if k != "Gamma"}
    tiles["Gamma"] = SpecMeta([SpecTile("Gamma1"), SpecTile("Gamma2")],
                              [IDENT, mul(ttrans(*SPECTRE[8]), trot(math.pi / 6))], SPECTRE_QUAD)
    return tiles


def _spectre_super(sys):
    quad = sys["Delta"].quad
    R = (-1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    transforms = [IDENT]
    total = 0.0
    rot = IDENT
    rquad = list(quad)
    for ang, frm, to in ((60, 3, 1), (0, 2, 0), (60, 3, 1), (60, 3, 1), (0, 2, 0), (60, 3, 1),
                         (-120, 3, 3)):
        if ang:
            total += ang
            rot = trot(math.radians(total))
            rquad = [tpt(rot, p) for p in quad]
        tgt = tpt(transforms[-1], quad[frm])
        ttt = ttrans(tgt[0] - rquad[to][0], tgt[1] - rquad[to][1])
        transforms.append(mul(ttt, rot))
    transforms = [mul(R, T) for T in transforms]
    squad = [tpt(transforms[6], quad[2]), tpt(transforms[5], quad[1]),
             tpt(transforms[3], quad[2]), tpt(transforms[0], quad[1])]
    return {lab: SpecMeta([sys[s] for s in subs if s], [T for T, s in zip(transforms, subs) if s],
                          squad)
            for lab, subs in _SUPER_RULES.items()}


def _spec_collect(geom, T, out):
    if isinstance(geom, SpecTile):
        out.append(T)
        return
    for g, Tc in zip(geom.tiles, geom.transforms):
        _spec_collect(g, mul(T, Tc), out)


def spectre_patch(level: int):
    """Spectres of a Delta supertile after `level` substitutions. Returns [(T, mirrored)].
    Every level of the substitution reflects, so odd levels come out all-mirrored; those are
    flipped back here, so the curved tile is always the same hand (mirrored is always False)."""
    sys = _spectre_base()
    for _ in range(level):
        sys = _spectre_super(sys)
    out = []
    _spec_collect(sys["Delta"], IDENT, out)
    if all(det(T) < 0 for T in out):
        out = [mul((-1.0, 0, 0, 0, 1.0, 0), T) for T in out]
    return [(T, det(T) < 0) for T in out]


def curved_spectre(samples_per_edge: int = 10, amplitude: float = 0.12):
    """Spectre outline with every unit edge replaced by the same S-curve
    h(t) = A sin(2 pi t) along the edge's left normal. h(1-t) = -h(t), so an edge mates with
    the reversed edge of an unreflected neighbour, but never with a mirrored tile."""
    pts = []
    n = len(SPECTRE)
    for i in range(n):
        p = np.array(SPECTRE[i])
        q = np.array(SPECTRE[(i + 1) % n])
        d = q - p
        nrm = np.array([-d[1], d[0]])  # left normal, |d| = 1
        for k in range(samples_per_edge):
            t = k / samples_per_edge
            pts.append(p + t * d + amplitude * math.sin(2 * math.pi * t) * nrm)
    return np.array(pts)


def tile_polygon(kind: str) -> np.ndarray:
    if kind == "hat":
        return np.array(HAT_OUTLINE)
    if kind == "spectre":
        return curved_spectre()
    raise ValueError(kind)


def patch(kind: str, level: int):
    return hat_patch(level) if kind == "hat" else spectre_patch(level)


def apply(T, pts: np.ndarray) -> np.ndarray:
    a, b, c, d, e, f = T
    return np.column_stack([a * pts[:, 0] + b * pts[:, 1] + c, d * pts[:, 0] + e * pts[:, 1] + f])
