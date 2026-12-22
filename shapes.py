"""Puzzle outlines (centred on the origin, `size` = the longest side in mm) and the relief mesh."""
from __future__ import annotations

import math

import numpy as np
import trimesh
from shapely import affinity
from shapely.geometry import Point, Polygon, box

SHAPES = ("square", "rectangle", "round", "oval", "hexagon", "heart")


def outline(shape: str, size: float, aspect: float = 4 / 3) -> Polygon:
    """aspect = width / height for rectangle and oval (>= 1 is landscape)."""
    if shape == "square":
        return box(-size / 2, -size / 2, size / 2, size / 2)
    if shape == "rectangle":
        w, h = (size, size / aspect) if aspect >= 1 else (size * aspect, size)
        return box(-w / 2, -h / 2, w / 2, h / 2)
    if shape == "round":
        return Point(0, 0).buffer(size / 2, 128)
    if shape == "oval":
        w, h = (size, size / aspect) if aspect >= 1 else (size * aspect, size)
        return affinity.scale(Point(0, 0).buffer(1, 128), w / 2, h / 2)
    if shape == "hexagon":  # flat top: corner to corner = size
        return Polygon([(size / 2 * math.cos(math.radians(60 * k)), size / 2 * math.sin(math.radians(60 * k)))
                        for k in range(6)])
    if shape == "heart":
        t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
        x = 16 * np.sin(t) ** 3
        y = 13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)
        p = Polygon(np.column_stack([x, y])).buffer(0)
        x0, y0, x1, y1 = p.bounds
        s = size / max(x1 - x0, y1 - y0)
        p = affinity.scale(p, s, s, origin=(0, 0))
        c = p.envelope.centroid
        return affinity.translate(p, -c.x, -c.y)
    raise ValueError(f"unknown shape {shape!r}; one of {SHAPES}")


def relief_mesh(Z: np.ndarray, x0: float, y0: float, pitch: float, extra_base: float = 0.0) -> trimesh.Trimesh:
    """Closed relief: Z (rows top-down, as an image) = top heights on a grid of `pitch` mm whose
    lower-left sample sits at (x0, y0); flat bottom at z = 0; everything lifted by extra_base."""
    ny, nx = Z.shape
    zz = Z[::-1].astype(float) + extra_base          # row 0 = lowest y
    xs = x0 + np.arange(nx) * pitch
    ys = y0 + np.arange(ny) * pitch
    X, Y = np.meshgrid(xs, ys, indexing="xy")
    top = np.column_stack([X.ravel(), Y.ravel(), zz.ravel()])
    bot = top.copy()
    bot[:, 2] = 0.0
    idx = np.arange(nx * ny).reshape(ny, nx)
    a_, b_, c_, d_ = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    tq = np.vstack([np.column_stack([a_.ravel(), b_.ravel(), d_.ravel()]),
                    np.column_stack([a_.ravel(), d_.ravel(), c_.ravel()])])
    ring = np.concatenate([idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]])
    p, q = ring, np.roll(ring, -1)
    n = nx * ny
    F = np.vstack([tq, tq[:, ::-1] + n, np.column_stack([p, p + n, q]), np.column_stack([q, p + n, q + n])])
    m = trimesh.Trimesh(np.vstack([top, bot]), F, process=True)
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0, "relief mesh not closed"
    return m
