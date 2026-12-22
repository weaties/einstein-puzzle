"""Pick filaments and swap heights for a HueForge-style relief, and turn a picture into heights.

A HueForge print is one filament per band of layers: the base filament, then a swap to the next at
a set height, and so on. A thin layer lets some of the colour below show through, so the colour
of a pixel depends on how many layers of each filament sit under its top. This models that with
each filament's transmission distance (TD, mm: the thickness at which it hides what is under it,
as HueForge's filament library gives it), tries the filaments you own, and picks the set and the
swap heights whose colours best match the picture (CIE Lab distance, weighted by pixel count).

    plan = solve(img_rgb, candidates, max_colours=4)
    Z = heights(img_rgb, plan)            # mm, per pixel
    rgb = predict(Z, plan)                # what the print should look like
"""
from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "filaments.json"
HF_LIB = Path.home() / "Library/Containers/com.thehueforge.hueforge/Data/Documents/HueForge/Filaments"


# ---------------------------------------------------------------- colour maths
def hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float) / 255.0


def to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


_M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WHITE = _M @ np.ones(3)


def lin_to_lab(lin):
    xyz = (np.asarray(lin) @ _M.T) / _WHITE
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def luminance(hexcol):
    return float(to_linear(hex_rgb(hexcol)) @ np.array([0.2126, 0.7152, 0.0722]))


# ---------------------------------------------------------------- filaments
@dataclass(frozen=True)
class Filament:
    name: str
    hex: str
    td: float
    owned: bool = True
    note: str = ""

    @property
    def neutral(self):
        r, g, b = hex_rgb(self.hex)
        return max(r, g, b) - min(r, g, b) < 0.12


def hueforge_catalogue():
    """Bambu PLA Basic and Matte from HueForge's vendor library (colour + TD)."""
    p = HF_LIB / "Vendor Libraries/BambuLab.json"
    if not p.exists():
        return []
    out, seen = [], set()
    for x in json.load(open(p))["Filaments"]:
        if x["Type"] != "PLA" or x["Brand"] not in ("BambuLab Basic", "BambuLab Matte"):
            continue
        name = f"Bambu PLA {x['Brand'].split()[-1]} {x['Name']}"
        if name in seen:
            continue
        seen.add(name)
        out.append(Filament(name, x["Color"].lower(), float(x["Transmissivity"]), owned=False))
    return out


def load_inventory():
    """(owned, catalogue). filaments.json lists what you own; it is created on first use from the
    filaments the grey test print used and HueForge's personal library. Edit it freely."""
    if not INVENTORY.exists():
        owned = [
            {"name": "Bambu PLA Basic Black", "hex": "#000000", "td": 0.6, "note": "used for the grey test print"},
            {"name": "Bambu PLA Basic Gray", "hex": "#8e9089", "td": 2.0, "note": "used for the grey test print"},
            {"name": "Bambu PLA Basic Jade White", "hex": "#ffffff", "td": 5.0, "note": "used for the grey test print"},
        ]
        pl = HF_LIB / "personal_library.json"
        if pl.exists():
            for x in json.load(open(pl))["Filaments"]:
                if x.get("Owned") and x["Name"].lower() != "white":
                    owned.append({"name": f"{x['Brand']} {x['Type']} {x['Name']}", "hex": x["Color"].lower(),
                                  "td": float(x["Transmissivity"]), "note": "from HueForge personal library"})
        INVENTORY.write_text(json.dumps({
            "_help": "Filaments you own: name, colour (hex as it looks printed), td = HueForge transmission "
                     "distance in mm. make_puzzle.py picks from these; --shop also searches Bambu's PLA Basic "
                     "and Matte range from HueForge's library and says what to buy.",
            "owned": owned}, indent=1))
    owned = [Filament(d["name"], d["hex"].lower(), float(d["td"]), True, d.get("note", ""))
             for d in json.load(open(INVENTORY))["owned"]]
    names = {f.name for f in owned}
    return owned, [f for f in hueforge_catalogue() if f.name not in names]


# ---------------------------------------------------------------- the layer model
@dataclass
class Plan:
    filaments: list            # bottom first
    starts: list               # layer index where each filament starts (starts[0] = 1)
    layer: float = 0.08
    first: float = 0.16
    top: float = 2.4
    base: float = 0.8          # every pixel at least this tall
    error: float = 0.0         # mean colour error over the picture (Delta E, L* weighted)
    curve_lin: np.ndarray = field(default=None, repr=False)

    @property
    def n_layers(self):
        return int(round((self.top - self.first) / self.layer)) + 1

    def z(self, n):            # top of layer n (1-based)
        return self.first + (np.asarray(n) - 1) * self.layer

    @property
    def n_base(self):
        return int(math.ceil((self.base - self.first) / self.layer - 1e-6)) + 1

    def swaps(self):
        """[(top z of the first layer in the new filament, filament)], as HueForge's
        'At layer #k (z mm) swap to' (z = top of layer k, the first layer printed in it)."""
        return [(round(float(self.z(s)), 2), f) for s, f in zip(self.starts[1:], self.filaments[1:])]


def layer_curve(filaments, starts, n_layers, layer, first):
    """Linear-RGB colour seen from above with n = 1..n_layers layers printed."""
    owner = np.zeros(n_layers + 1, int)
    for k, s in enumerate(starts):
        owner[s:] = k
    cols = [to_linear(hex_rgb(f.hex)) for f in filaments]
    alph = [1 - math.exp(-3.0 * layer / max(f.td, 0.05)) for f in filaments]
    a0 = 1 - math.exp(-3.0 * first / max(filaments[0].td, 0.05))
    C = cols[0] * a0 + np.ones(3) * 0.0 * (1 - a0)        # first layer over a dark table
    out = [C.copy()]
    for n in range(2, n_layers + 1):
        k = owner[n]
        C = C + (cols[k] - C) * alph[k]
        out.append(C.copy())
    return np.array(out)


L_WEIGHT = 2.0  # photos read by lightness: an error in L* counts this much more than one in hue


def _dist(a, b):
    d = a - b
    return np.sqrt((L_WEIGHT * d[..., 0]) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)


def _err(curve_lab, lo, px_lab, w):
    d = _dist(px_lab[:, None, :], curve_lab[None, lo:, :])
    return float((d.min(1) * w).sum() / w.sum())


MIN_BAND = 3  # layers: a filament change for fewer is not worth its purge


def _opt_starts(fils, px_lab, w, n_layers, n_base, layer, first, passes=3):
    k = len(fils)
    if k == 1:
        return [1], _err(lin_to_lab(layer_curve(fils, [1], n_layers, layer, first)), n_base - 1, px_lab, w)
    # spread evenly over the visible range to start
    span = n_layers - n_base
    starts = [1] + [n_base + 1 + round(span * i / k) for i in range(1, k)]
    best = _err(lin_to_lab(layer_curve(fils, starts, n_layers, layer, first)), n_base - 1, px_lab, w)
    for _ in range(passes):
        moved = False
        for i in range(1, k):
            lo = starts[i - 1] + MIN_BAND if i > 1 else n_base + 1
            hi = starts[i + 1] - MIN_BAND if i + 1 < k else n_layers - MIN_BAND + 1
            for s in range(lo, hi + 1):
                if s == starts[i]:
                    continue
                trial = starts[:i] + [s] + starts[i + 1:]
                e = _err(lin_to_lab(layer_curve(fils, trial, n_layers, layer, first)), n_base - 1, px_lab, w)
                if e < best - 1e-9:
                    best, starts, moved = e, trial, True
        if not moved:
            break
    return starts, best


def pixel_set(img: Image.Image, n=4000):
    """Weighted distinct colours of a downsampled picture, in Lab."""
    small = img.convert("RGB").copy()
    small.thumbnail((96, 96), Image.LANCZOS)
    a = np.asarray(small, float).reshape(-1, 3) / 255.0
    q = np.round(a * 31).astype(int)
    keys, inv, cnt = np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2], return_inverse=True, return_counts=True)
    mean = np.zeros((len(keys), 3))
    np.add.at(mean, inv, a)
    mean /= cnt[:, None]
    return lin_to_lab(to_linear(mean)), cnt.astype(float)


def solve(img: Image.Image, candidates, max_colours=4, layer=0.08, first=0.16, top=2.4, base=0.8,
          beam=10, require=()):
    """Best ordered filament set (bottom = darkest) and swap layers for this picture."""
    px, w = pixel_set(img)
    proto = Plan([], [], layer, first, top, base)
    N, nb = proto.n_layers, proto.n_base
    cands = sorted(set(candidates), key=lambda f: luminance(f.hex))
    cache = {}

    def score(fset):
        key = tuple(f.name for f in fset)
        if key not in cache:
            fils = sorted(fset, key=lambda f: luminance(f.hex))
            cache[key] = (*_opt_starts(fils, px, w, N, nb, layer, first, passes=2), fils)
        return cache[key]

    # start from every pair (the darkest of the two at the bottom), widen by one filament at a time
    level = [frozenset(p) for p in itertools.combinations(cands, 2)]
    pool = {}
    for size in range(2, max_colours + 1):
        scored = sorted(((score(s)[1], s) for s in level), key=lambda t: t[0])
        for e, s in scored[:beam]:
            pool[s] = e
        if size == max_colours:
            break
        level = list({s | {f} for _, s in scored[:beam] for f in cands if f not in s})
    if require:
        pool = {s: e for s, e in pool.items() if all(any(f.name == r for f in s) for r in require)} or pool
    # the best few sets: also try other stacking orders (darkest stays at the bottom), refined fully.
    # A filament has to earn its slot: one more must save > 0.6 Delta E.
    finals = []
    for s in sorted(pool, key=lambda s: pool[s] + 0.6 * len(s))[:4]:
        by_l = sorted(s, key=lambda f: luminance(f.hex))
        for rest in itertools.permutations(by_l[1:]):
            fl = [by_l[0], *rest]
            st, e = _opt_starts(fl, px, w, N, nb, layer, first, passes=6)
            finals.append((e + 0.6 * len(fl), e, fl, st))
    _, err, fils, starts = min(finals, key=lambda t: t[0])
    plan = Plan(fils, starts, layer, first, top, base, err)
    plan.curve_lin = layer_curve(fils, starts, N, layer, first)
    return plan


# ---------------------------------------------------------------- picture -> heights
def heights(img: Image.Image, plan: Plan, smooth=1):
    """Per-pixel height (mm, rows top-down like the image): the layer count whose colour is nearest."""
    a = to_linear(np.asarray(img.convert("RGB"), float) / 255.0)
    lab = lin_to_lab(a)
    curve = lin_to_lab(plan.curve_lin)[plan.n_base - 1:]
    H, W, _ = lab.shape
    n = np.empty((H, W), np.int16)
    for r0 in range(0, H, 128):  # rows in chunks to bound memory
        blk = lab[r0:r0 + 128].reshape(-1, 3)
        d = _dist(blk[:, None, :], curve[None, :, :])
        n[r0:r0 + 128] = (d.argmin(1) + plan.n_base).reshape(-1, W)
    if smooth:
        n = _median3(n)
    return plan.z(n).astype(np.float32)


def _median3(a):
    p = np.pad(a, 1, mode="edge")
    stack = np.stack([p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3)])
    return np.median(stack, axis=0).astype(a.dtype)


def predict(Z, plan: Plan) -> np.ndarray:
    """sRGB uint8 image of how the print should look from above."""
    n = np.clip(np.round((Z - plan.first) / plan.layer).astype(int) + 1, 1, plan.n_layers)
    return (to_srgb(plan.curve_lin[n - 1]) * 255).round().astype(np.uint8)


def describe(plan: Plan, project: str, size_txt: str, extra_base=0.0):
    """HueForge-format _describe.txt (cut_puzzle.read_swaps reads it back)."""
    lines = [f"Project: {project} (made by make_puzzle.py, HueForge-style, not HueForge)", "",
             f"Print at 100% infill with a layer height of {plan.layer:g}mm with a base layer of {plan.first:g}mm", "",
             f" The Model is {size_txt} in size", "",
             f" You may print at higher layer heights below the Base Thickness of {plan.base + extra_base:.2f}mm",
             f" The Max allowed Thickness is {plan.top + extra_base:.2f}mm and the Actual Thickness is "
             f"{plan.top + extra_base:.2f}mm", "", "Swap Instructions:", f"\tStart with {plan.filaments[0].name}"]
    sw = plan.swaps()
    for k, (z, f) in enumerate(sw):
        zz = z + extra_base
        L = int(round((zz - plan.first) / plan.layer)) + 1
        lines.append(f"\tAt layer #{L} ({zz:.2f}mm) swap to {f.name}" + (" for the rest." if k == len(sw) - 1 else "."))
    return "\n".join(lines) + "\n"
