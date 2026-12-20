"""Smooth value-noise helpers for the surface layer (numpy + PIL resize). Only seedrng PCG64 .random() is used, so a numpy
upgrade cannot change a planet. Same idea as the `vnoise / fbm` of docs/misc/design/mapgen_samples_2026-12-12/gen_planet_v2.py."""
import numpy as np
from PIL import Image

from .seedrng import nprng


def up(a, w, h):
    """bicubic upsample of a float grid to (h, w)"""
    return np.asarray(Image.fromarray(np.ascontiguousarray(a, dtype=np.float32), "F").resize((w, h), Image.BICUBIC))


def vnoise(w, h, g, seed, key, k, periodic=False):
    r = nprng(seed, "noise", key, k)
    if periodic:                                   # g lattice columns round the planet: tile 3x, upsample, keep the middle copy (exact wrap)
        a = r.random((max(3, round(g * h / w * 2)) + 1, g))
        return up(np.tile(a, (1, 3)), 3 * w, h)[:, w:2 * w]
    return up(r.random((max(3, round(g * h / w * 2)) + 1, g + 1)), w, h)


def fbm(w, h, base, octaves, seed, key, periodic=False):
    t = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for k in range(octaves):
        t += amp * vnoise(w, h, base * 2 ** k, seed, key, k, periodic)
        tot += amp
        amp *= 0.5
    return t / tot


def blur(a, it=2, wrap_x=True):
    for _ in range(it):
        up_ = np.roll(a, 1, 0)
        dn = np.roll(a, -1, 0)
        up_[0], dn[-1] = a[0], a[-1]
        lf, rt = np.roll(a, 1, 1), np.roll(a, -1, 1)
        if not wrap_x:
            lf[:, 0], rt[:, -1] = a[:, 0], a[:, -1]
        a = (a + up_ + dn + lf + rt) / 5
    return a


def clip01(a):
    return np.clip(a, 0, 1)


def hash2(seed_int, gx, gy):
    """integer lattice hash -> [0,1) (vectorised, for zoom detail that must match between neighbouring cells)"""
    x = (gx.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)) ^ (gy.astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)) ^ np.uint64(seed_int & 0xFFFFFFFFFFFFFFFF)
    x ^= x >> np.uint64(33)
    x *= np.uint64(0xFF51AFD7ED558CCD)
    x ^= x >> np.uint64(33)
    x *= np.uint64(0xC4CEB9FE1A85EC53)
    x ^= x >> np.uint64(33)
    return (x >> np.uint64(11)).astype(np.float64) / float(1 << 53)
