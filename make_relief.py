"""Photo -> HueForge-style greyscale relief STL + _describe.txt (a stand-in for a HueForge export).

Brightness becomes height: the darkest pixels sit at the top of a black base, the brightest at
full height, printed Black -> Grey -> White with filament swaps on 0.08 mm layer boundaries.

    .venv/bin/python make_relief.py photo.jpg out.stl --size 200 --crop-x 110
"""
import argparse
from pathlib import Path

import use_venv  # noqa: F401  (restarts under .venv/bin/python if needed)

import numpy as np
import trimesh
from PIL import Image, ImageFilter, ImageOps

LAYER, FIRST = 0.08, 0.16


def layer_no(top_z):  # HueForge numbering: layer 1 tops out at FIRST
    return int(round((top_z - FIRST) / LAYER)) + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("stl", type=Path)
    ap.add_argument("--size", type=float, default=200.0, help="square print size, mm")
    ap.add_argument("--crop-x", type=int, default=None, help="left edge of the square crop, px (default centred)")
    ap.add_argument("--pitch", type=float, default=0.25, help="mesh grid, mm")
    ap.add_argument("--base", type=float, default=0.80, help="black base thickness, mm (darkest pixels)")
    ap.add_argument("--top", type=float, default=2.40, help="full height, mm (brightest pixels)")
    ap.add_argument("--grey-from", type=float, default=0.88, help="first layer top printed in grey, mm")
    ap.add_argument("--white-from", type=float, default=1.44, help="first layer top printed in white, mm")
    a = ap.parse_args()

    im = ImageOps.exif_transpose(Image.open(a.photo)).convert("L")
    w, h = im.size
    side = min(w, h)
    cx = (w - side) // 2 if a.crop_x is None else a.crop_x
    cy = (h - side) // 2
    im = im.crop((cx, cy, cx + side, cy + side))
    im = ImageOps.autocontrast(im, cutoff=0.5)
    n = int(round(a.size / a.pitch)) + 1
    im = im.resize((n, n), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    lum = np.asarray(im, float)[::-1] / 255.0  # row 0 = bottom (y = 0)
    Z = a.base + (a.top - a.base) * lum

    xs = np.linspace(0, a.size, n)
    X, Y = np.meshgrid(xs, xs, indexing="xy")
    top = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    bot = top.copy()
    bot[:, 2] = 0.0
    idx = np.arange(n * n).reshape(n, n)
    a_, b_, c_, d_ = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    tq = np.vstack([np.column_stack([a_.ravel(), b_.ravel(), d_.ravel()]),
                    np.column_stack([a_.ravel(), d_.ravel(), c_.ravel()])])
    ring = np.concatenate([idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]])
    p, q = ring, np.roll(ring, -1)
    # flat bottom: a fan-free coarse bottom would need retriangulation; a full grid is simplest
    F = np.vstack([tq, tq[:, ::-1] + n * n,
                   np.column_stack([p, p + n * n, q]), np.column_stack([q, p + n * n, q + n * n])])
    m = trimesh.Trimesh(np.vstack([top, bot]), F, process=True)
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0
    m.export(a.stl)
    print(f"{a.stl}: {a.size:g} x {a.size:g} mm, z {Z.min():.2f}..{Z.max():.2f}, {len(m.faces)} triangles, "
          f"crop x {cx}..{cx + side} of {w} px, {side / a.size:.2f} px/mm")

    a.stl.with_name(a.stl.stem + "_describe.txt").write_text(
        f"Project: {a.stl.stem} (made by make_relief.py from {a.photo.name}, not HueForge)\n\n"
        f"Print at 100% infill with a layer height of {LAYER:g}mm with a base layer of {FIRST:g}mm\n\n"
        f" The Model is {a.size:g}x{a.size:g}mm in size\n\n"
        f" You may print at higher layer heights below the Base Thickness of {a.base:.2f}mm\n"
        f" The Max allowed Thickness is {a.top:.2f}mm and the Actual Thickness is {Z.max():.2f}mm\n\n"
        "Swap Instructions:\n\tStart with Black\n"
        f"\tAt layer #{layer_no(a.grey_from)} ({a.grey_from:.2f}mm) swap to Grey\n"
        f"\tAt layer #{layer_no(a.white_from)} ({a.white_from:.2f}mm) swap to White for the rest.\n")


if __name__ == "__main__":
    main()
