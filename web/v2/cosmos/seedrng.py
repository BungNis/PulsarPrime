"""Stable sub-rng: hash(seed, layer, coords, slot) -> the same stream forever (same idea as population.py `crowd`).

No global random state is read or written. Only `random()` of numpy's PCG64 is used downstream (uniform doubles), other
distributions are built from it by hand (gauss2 below), so a numpy upgrade cannot change a seed's universe."""
import hashlib
import random


def h64(seed, layer, *coords, slot=0) -> int:
    key = "\x1f".join([str(seed), str(layer)] + [str(c) for c in coords] + [str(slot)])
    return int.from_bytes(hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest(), "big")


def rng(seed, layer, *coords, slot=0) -> random.Random:
    return random.Random(h64(seed, layer, *coords, slot=slot))


def unit(seed, layer, *coords, slot=0) -> float:
    """one number in [0,1) for (seed, layer, coords, slot)"""
    return h64(seed, layer, *coords, slot=slot) / 2.0 ** 64


def nprng(seed, layer, *coords, slot=0):
    import numpy as np
    return np.random.Generator(np.random.PCG64(h64(seed, layer, *coords, slot=slot)))


def gauss2(g, n):
    """two independent standard-normal arrays of length n from uniform draws only (Box-Muller)"""
    import numpy as np
    u1 = np.maximum(g.random(n), 1e-12)
    u2 = g.random(n)
    r = np.sqrt(-2.0 * np.log(u1))
    return r * np.cos(2 * np.pi * u2), r * np.sin(2 * np.pi * u2)
