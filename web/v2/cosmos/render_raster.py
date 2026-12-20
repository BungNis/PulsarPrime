"""Raster renders (server side, PIL + numpy) of the new generator - the look of docs/misc/design/mapgen_samples_2026-12-12/
2_ระบบดาว.png and 3_ผิวดาว.png. "Think in hexes, draw smooth": the hex truth (surface.Surface) is upsampled -> corners rounded ->
fine detail + hill-shade added. The era of the characters picks the style (Q12): satellite / hologram = colour imagery,
parchment / survey / scratch / faded = ink on paper, drawn from the KNOWN map (fog, drift) not from the truth.

    img = render_surface(surface, tech="modern")                       # satellite, 940x510
    img = render_surface(surface, tech="medieval", known=km)            # ink on parchment
    img = render_system(system, day=214, pack=pack)                     # star system, orbits at that game day
Cached per seed + era (+ window/size) under `cache_dir` (a plain PNG per key - delete the folder any time).
Text: per-character font fallback (Noto Sans Thai / Noto Looped Thai for Thai codepoints, Noto Sans / Noto Serif for the rest) - no tofu.
"""
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import knownmap, names, stellar
from . import surface as S
from .hexnoise import clip01, fbm, up
from .seedrng import rng

VERSION = 3
FD = "/usr/share/fonts/truetype/noto/"
_FC = {}


class Fnt:
    """a font that falls back per character: Thai block -> a Thai face, anything else -> a Latin face"""
    FAM = {"sans": ("NotoSansThai-Regular.ttf", "NotoSansThai-Bold.ttf", "NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-Italic.ttf"),
           "serif": ("NotoLoopedThai-Regular.ttf", "NotoLoopedThai-Bold.ttf", "NotoSerif-Regular.ttf", "NotoSerif-Bold.ttf", "NotoSerif-Italic.ttf")}

    def __init__(self, size, bold=False, family="sans", italic=False):
        sz = max(int(size), 1)
        f = self.FAM[family]
        self.th = _FC.setdefault((family, "th", sz, bold), ImageFont.truetype(FD + (f[1] if bold else f[0]), sz))
        self.la = _FC.setdefault((family, "la", sz, bold, italic), ImageFont.truetype(FD + (f[4] if italic else f[3] if bold else f[2]), sz))

    @staticmethod
    def runs(s):
        out = []
        for ch in s:
            th = "฀" <= ch <= "๿"
            if out and out[-1][0] == th:
                out[-1][1] += ch
            else:
                out.append([th, ch])
        return out

    def length(self, s):
        return sum((self.th if th else self.la).getlength(t) for th, t in self.runs(s))

    def draw(self, d, xy, s, fill, halo=None, anchor="l"):
        x, y = xy
        L = self.length(s)
        if anchor == "m":
            x -= L / 2
        elif anchor == "r":
            x -= L
        for th, t in self.runs(s):
            f = self.th if th else self.la
            if halo:
                d.text((x, y), t, font=f, fill=halo[0], stroke_width=halo[1], stroke_fill=halo[0])
            d.text((x, y), t, font=f, fill=fill)
            x += f.getlength(t)


def hexc(h, a=None):
    h = h.lstrip("#")
    c = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return c if a is None else c + (a,)


def _palette(pid):
    return next(p for p in S._kinds()["palettes"] if p["id"] == pid)


# ================================================================================================ surface
def _window(s, window, center=None, size=(940, 510), ncols=None):
    if window:
        return window
    ncols = min(s.cols, ncols or max(190, int(s.cols * 0.6)))
    nrows = min(s.rows, max(20, int(round(ncols * size[1] / size[0]))))
    if center is None:
        center = (s.settlements[0]["c"], s.settlements[0]["r"]) if s.settlements else (s.cols // 2, s.rows // 2)
    lo, hi = int(s.rows * 0.12), int(s.rows * 0.88)
    r0 = int(min(max(center[1] - nrows // 2, lo), max(hi - nrows, lo)))
    r0 = int(min(r0, s.rows - nrows))
    return (int(center[0] - ncols // 2) % s.cols, r0, ncols, nrows)


def _take(a, win, s):
    c0, r0, nc, nr = win
    cols = (np.arange(nc) + c0) % s.cols
    return a[r0:r0 + nr][:, cols]


def _cache_path(cache_dir, s, mode, tech, win, size, extra=""):
    k = hashlib.sha1(json.dumps([VERSION, s.key, mode, tech, list(win), list(size), extra], default=str).encode()).hexdigest()[:16]
    return Path(cache_dir) / f"r_{k}.png"


def render_surface(s, tech=None, size=(940, 510), window=None, known=None, labels=True, cache_dir=None, style=None, center=None, title=True) -> Image.Image:
    tech = tech or s.tech
    tdef = S.tech_era(tech)
    look = style or tdef["map_look"]
    km = None
    ncols = None
    if look not in ("satellite", "hologram"):
        km = known or knownmap.known_map(s, tech)
        if not km["whole_planet"]:
            ncols = int(max(56, 2.6 * km["radius_km"] / s.cell_km))
        center = center or km["origin"]
    win = _window(s, window, center, size, ncols)
    cp = None
    if cache_dir:
        cp = _cache_path(cache_dir, s, look, tech, win, size, str(bool(labels)) + str(known["origin"] if known else ""))
        if cp.exists():
            try:
                return Image.open(cp).convert("RGB")
            except OSError:
                pass
    if look in ("satellite", "hologram"):
        img = _sat(s, win, size, look, labels)
    else:
        img = _ink(s, win, size, look, km, labels, tech, title)
    if cp:
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            img.save(cp)
        except OSError:
            pass
    return img


def _base_fields(s, win, size):
    W, H = size
    nc = win[2]
    E = _take(s.elev, win, s)
    Eup = up(E, W, H)
    key = (s.seed, "render", s.pid, tuple(win))
    base = max(12, int(nc * 0.25))
    detail = fbm(W, H, base, 4, key, "d") - 0.5
    fine = fbm(W, H, base * 2 + 20, 3, key, "f") - 0.5
    Ed = Eup + 0.07 * detail + 0.03 * fine
    T = up(_take(s.temp, win, s), W, H) - np.maximum(0, Ed - Eup) * 1.2
    M = up(_take(s.moist, win, s), W, H)
    return E, Eup, Ed, T, M, key


def _colours(Ed, T, M, shade, grain, hol=False):
    LUT = np.array([[(175, 172, 155), (120, 130, 105), (70, 95, 78)],
                    [(190, 180, 128), (140, 170, 95), (72, 120, 66)],
                    [(222, 200, 145), (178, 166, 98), (40, 100, 54)]], np.float32)
    t = clip01(T) * 2
    m = clip01(M) * 2
    ti = np.minimum(t.astype(int), 1)
    mi = np.minimum(m.astype(int), 1)
    ft = (t - ti)[..., None]
    fm = (m - mi)[..., None]
    c00, c01, c10, c11 = LUT[ti, mi], LUT[ti, mi + 1], LUT[ti + 1, mi], LUT[ti + 1, mi + 1]
    land = (c00 * (1 - ft) + c10 * ft) * (1 - fm) + (c01 * (1 - ft) + c11 * ft) * fm
    rock = clip01((Ed - 0.66) / 0.10)[..., None]
    land = land * (1 - rock) + np.array((128, 116, 100), np.float32) * rock
    snow = clip01(np.maximum((Ed - 0.80) / 0.06, (0.06 - T) / 0.08))[..., None]
    land = land * (1 - snow) + np.array((240, 243, 247), np.float32) * snow
    depth = clip01((S.SEA - Ed) / 0.22)[..., None]
    sea = np.array((58, 118, 158), np.float32) * (1 - depth) + np.array((14, 36, 66), np.float32) * depth
    seaice = clip01((-0.02 - T) / 0.1)[..., None]
    sea = sea * (1 - seaice) + np.array((226, 234, 240), np.float32) * seaice
    isl = (Ed > S.SEA)[..., None]
    img = np.where(isl, land, sea)
    img = np.where(isl, img * (0.62 + 0.76 * shade[..., None]), img * (0.92 + 0.16 * shade[..., None]))
    img = img * (1 + 0.05 * (grain[..., None] - 0.5))
    return np.clip(img, 0, 255)


def _px(s, win, size):
    c0, r0, nc, nr = win
    W, H = size

    def f(c, r):
        dc = ((c - c0 + s.cols / 2) % s.cols) - s.cols / 2
        return (dc + 0.5) / nc * W, (r - r0 + 0.5) / nr * H
    return f


class Placer:
    """greedy label placement: remembers boxes (markers + placed labels); `put` tries up to 8 offsets around the anchor and returns
    the first free (x, y, anchor) or None (caller skips the label or draws a leader line)"""
    OFFS = ((1, 0), (-1, 0), (0, -1), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1))

    def __init__(self):
        self.boxes = []

    def add(self, x0, y0, x1, y1):
        self.boxes.append((x0, y0, x1, y1))

    def marker(self, x, y, r):
        self.add(x - r, y - r, x + r, y + r)

    def free(self, b, pad=1.5):
        return all(b[2] + pad <= o[0] or b[0] - pad >= o[2] or b[3] + pad <= o[1] or b[1] - pad >= o[3] for o in self.boxes)

    def put(self, fnt, text, x, y, gap=6, ss=2, size=12, bounds=None, offs=None):
        w, h = fnt.length(text) / ss, size * 1.3
        for dx, dy in (offs or self.OFFS):
            lx = x + dx * gap if dx >= 0 else x + dx * gap
            ax = "l" if dx > 0 else "r" if dx < 0 else "m"
            x0 = lx if ax == "l" else lx - w if ax == "r" else lx - w / 2
            y0 = y + dy * (gap + h / 2) - h / 2 + (0 if dy else 0)
            b = (x0, y0, x0 + w, y0 + h)
            if bounds and (b[0] < bounds[0] or b[1] < bounds[1] or b[2] > bounds[2] or b[3] > bounds[3]):
                continue
            if self.free(b):
                self.boxes.append(b)
                return lx, y0, ax
        return None


def dilate(mask, k):
    """square max-filter of a bool mask (separable shifts; far faster than PIL MaxFilter for big k)"""
    r = k // 2
    h, w = mask.shape
    a = np.pad(mask, ((0, 0), (r, r)))
    out = a[:, :w].copy()
    for i in range(1, 2 * r + 1):
        out |= a[:, i:i + w]
    a = np.pad(out, ((r, r), (0, 0)))
    o2 = a[:h].copy()
    for i in range(1, 2 * r + 1):
        o2 |= a[i:i + h]
    return o2


def _chaikin(pts, n=3):
    for _ in range(n):
        q = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            q += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]), (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]
        q.append(pts[-1])
        pts = q
    return pts


def _river_pts(s, win, size, path, jit_seed, pxf=None):
    pxf = pxf or _px(s, win, size)
    jr = rng(jit_seed, "rj")
    out = []
    px_prev = None
    for i, (c, r) in enumerate(path):
        x, y = pxf(c, r)
        if px_prev is not None:                                   # unwrap a river that crosses the seam
            while x - px_prev > size[0] * s.cols / win[2] / 2:
                x -= size[0] * s.cols / win[2]
            while px_prev - x > size[0] * s.cols / win[2] / 2:
                x += size[0] * s.cols / win[2]
        px_prev = x
        if 0 < i < len(path) - 1:
            jj = max(3.5, 0.3 * size[0] / win[2])
            x += jr.uniform(-jj, jj)
            y += jr.uniform(-jj, jj)
        out.append((x, y))
    return out


def _sat(s, win, size, look, labels):
    W, H = size
    E, Eup, Ed, T, M, key = _base_fields(s, win, size)
    gy_, gx_ = np.gradient(np.where(Ed > S.SEA, Ed, S.SEA) * 140)
    shade = clip01(0.5 - (gx_ + gy_) * 0.18)
    grain = fbm(W, H, 120, 2, key, "g")
    img = _colours(Ed, T, M, shade, grain)
    lake = up(_take(s.lake.astype(np.float32), win, s), W, H) > 0.5
    img = np.where(lake[..., None] & (Ed > S.SEA)[..., None], np.array((58, 118, 158), np.float32) * (0.92 + 0.16 * shade[..., None]), img)
    if look == "hologram":                                            # same data, blue duotone
        lum = (img @ np.array((0.3, 0.59, 0.11), np.float32))[..., None] / 255.0
        img = np.clip(np.array((6, 18, 31), np.float32) + lum * np.array((60, 190, 255), np.float32) * 1.05, 0, 255)
    base = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    SS = 2
    ov = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    pxf = _px(s, win, size)
    col = (63, 136, 197, 255) if look == "satellite" else (120, 220, 255, 255)
    for i, path in enumerate(s.rivers):
        pts = _chaikin(_river_pts(s, win, size, path, (s.seed, s.pid, i)))
        n = len(pts)
        for k in range(n - 1):
            w = (0.7 + 2.2 * k / n) * SS
            d.line([(pts[k][0] * SS, pts[k][1] * SS), (pts[k + 1][0] * SS, pts[k + 1][1] * SS)], fill=col, width=max(1, int(round(w))))
    base = Image.alpha_composite(base, ov.resize((W, H), Image.LANCZOS))
    if labels:
        base = _labels_sat(s, win, size, base, look)
    return base.convert("RGB")


def _labels_sat(s, win, size, base, look):
    W, H = size
    SS = 2
    ov = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    pxf = _px(s, win, size)
    halo = ((10, 20, 30, 220), 3 * SS)
    inside = lambda x, y: 6 < x < W - 6 and 6 < y < H - 6
    placed = []
    for k in s.continents():
        x, y = pxf(k["c"], k["r"])
        if inside(x, y):
            Fnt(17 * SS, True).draw(d, (x * SS, (y - 10) * SS), "ทวีป" + k["name"], (255, 255, 255, 150), halo, "m")
            placed.append((x, y))
    towns = [t for t in s.settlements if inside(*pxf(t["c"], t["r"]))]
    pl = Placer()
    bnd = (2, 2, W - 2, H - 2)
    for t in towns:
        x, y = pxf(t["c"], t["r"])
        pl.marker(x, y, 9 if t["capital"] else 4)
    for k in s.continents():
        x, y = pxf(k["c"], k["r"])
        if inside(x, y):
            f = Fnt(17 * SS, True)
            got = pl.put(f, "ทวีป" + k["name"], x, y, 0, SS, 17, bnd, ((0, 0), (0, -1), (0, 1)))
            if got:
                f.draw(d, (got[0] * SS, got[1] * SS), "ทวีป" + k["name"], (255, 255, 255, 150), halo, got[2])
    for t in towns:                                     # markers first (so labels never cover them), then labels, capital first
        x, y = pxf(t["c"], t["r"])
        cap = t["capital"]
        rr = (4.5 if cap else 3) * SS
        d.ellipse((x * SS - rr, y * SS - rr, x * SS + rr, y * SS + rr), fill=(255, 255, 255, 255), outline=(16, 32, 46, 255), width=int(1.5 * SS))
        if cap:
            R2 = 8 * SS
            d.ellipse((x * SS - R2, y * SS - R2, x * SS + R2, y * SS + R2), outline=(255, 255, 255, 255), width=int(1.2 * SS))
    for t in sorted(towns, key=lambda t: not t["capital"]):
        if t["kind"] == "city" or t["capital"]:
            x, y = pxf(t["c"], t["r"])
            sz = 12 if t["capital"] else 10.5
            f = Fnt(sz * SS, t["capital"])
            got = pl.put(f, t["name"], x, y, 11 if t["capital"] else 6, SS, sz, bnd)
            if got:
                f.draw(d, (got[0] * SS, got[1] * SS), t["name"], (255, 255, 255, 255), halo, got[2])
    for rn in s.ruins[:6]:
        x, y = pxf(rn["c"], rn["r"])
        if inside(x, y):
            d.line([(x * SS - 3 * SS, y * SS - 3 * SS), (x * SS + 3 * SS, y * SS + 3 * SS)], fill=(255, 225, 160, 230), width=SS)
            d.line([(x * SS - 3 * SS, y * SS + 3 * SS), (x * SS + 3 * SS, y * SS - 3 * SS)], fill=(255, 225, 160, 230), width=SS)
    # an ocean name in open sea
    sea = s.is_sea
    best = None
    c0, r0, nc, nr = win
    for rr in range(r0 + nr // 5, r0 + nr - nr // 5, 3):
        for cc in range(c0 + nc // 8, c0 + nc - nc // 8, 3):
            if sea[rr, cc % s.cols]:
                dmin = min([abs(((cc - kk["c"] + s.cols / 2) % s.cols) - s.cols / 2) + abs(rr - kk["r"]) for kk in s.continents()] + [999])
                if best is None or dmin > best[0]:
                    best = (dmin, cc, rr)
    if best and best[0] > 12:
        x, y = pxf(best[1], best[2])
        Fnt(15 * SS, False, "sans", True).draw(d, (x * SS, y * SS), "มหาสมุทร" + names.make(s.seed, f"ocean:{s.pid}", "walled_medieval"), (190, 220, 255, 170), halo, "m")
    return Image.alpha_composite(base, ov.resize((W, H), Image.LANCZOS))


# ------------------------------------------------------------------------------------------------ ink on paper
def _ink(s, win, size, look, km, labels, tech, title):
    W, H = size
    pal = _palette(look if look in ("parchment", "survey", "faded_old_map") else "parchment")
    paper = np.array(hexc(pal["paper"]), np.float32)
    inkc = hexc(pal["ink"])
    E, Eup, Ed, T, M, key = _base_fields(s, win, size)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    fog = up(_take(km["fog"], win, s), W, H)
    known = clip01((fog - 0.15) / 0.7)
    if look == "none":
        known = known * 0.0
    # drift: cartographer error in pixels (cells -> px)
    pxc = W / win[2]
    dxn = up(_take(km["dx"], win, s), W, H) * pxc
    dyn = up(_take(km["dy"], win, s), W, H) * pxc
    sx = np.clip((xx + dxn).astype(int), 0, W - 1)
    sy = np.clip((yy + dyn).astype(int), 0, H - 1)
    L = (Ed[sy, sx] > S.SEA)
    dil = lambda k: dilate(L, k)
    coast = dil(3) & ~L
    rings = np.zeros((H, W), np.float32)
    prev = dil(3)
    for k, a in ((9, 0.55), (15, 0.38), (23, 0.24), (33, 0.14)):
        cur = dil(k)
        edge = cur & ~dilate(prev, 3)
        rings = np.maximum(rings, edge * a)
        prev = cur
    stain = fbm(W, H, 5, 4, key, "stain")
    parch = paper[None, None, :] * (0.9 + 0.16 * stain[..., None])
    vig = clip01(1 - ((xx / W - 0.5) ** 2 + (yy / H - 0.5) ** 2) * 1.6)[..., None]
    parch = parch * (0.78 + 0.22 * vig)
    INK = np.array(inkc, np.float32)
    water = np.array(hexc(pal["water"]), np.float32) / np.array(hexc(pal["paper"]), np.float32)
    landc = parch * np.array((1.03, 1.02, 0.97))
    seac = parch * np.clip(water, 0.8, 1.0)[None, None, :]
    img = np.where(L[..., None], landc, seac)
    kk = known[..., None]
    img = img * (1 - rings[..., None] * kk) + INK * rings[..., None] * kk
    img = np.where(coast[..., None], INK * 0.9 + img * 0.1, img)
    img = img * kk + parch * (1 - kk)
    if look == "survey":                                                       # survey charts tint the land a little by biome
        bt = np.array(hexc(_palette("survey")["biome_colors"]["grassland"]), np.float32)
        img = np.where(L[..., None] & (kk > 0.5), img * 0.82 + bt * 0.18 * (img / 255.0), img)
    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    SS = 2
    ov = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    pxf = _px(s, win, size)
    ink = inkc + (255,)
    sym = pal.get("symbols", True)
    c0, r0, nc, nr = win
    # rivers the era knows (drawn at their drifted position)
    for rv in km["rivers"]:
        pts = []
        for c, r in rv["shown"]:
            x, y = pxf(c, r)
            if -20 < x < W + 20 and -20 < y < H + 20:
                pts.append((x, y))
        if len(pts) > 2:
            pts = _chaikin(pts)
            d.line([(x * SS, y * SS) for x, y in pts], fill=ink, width=int(1.3 * SS), joint="curve")
    # relief + woods as hand-drawn signs on known land
    ys_, xs_ = np.mgrid[r0:r0 + nr, 0:nc]
    if sym:
        for r in range(r0, r0 + nr):
            for cc in range(nc):
                c = (c0 + cc) % s.cols
                if s.is_sea[r, c]:
                    continue
                x, y = pxf(c, r)
                x += float(km["dx"][r, c]) * pxc
                y += float(km["dy"][r, c]) * pxc
                if not (0 <= x < W and 0 <= y < H) or known[int(y), int(x)] < 0.6 or not L[int(y), int(x)]:
                    continue
                e = float(s.elev[r, c])
                jr2 = rng(s.seed, "sym", s.pid, c, r)
                x += jr2.uniform(-4, 4)
                y += jr2.uniform(-3, 3)
                if e > 0.66 and (c + 2 * r) % 4 == 0:
                    sz = (5 + (e - 0.66) * 45 + jr2.uniform(-1.5, 2)) * SS
                    X, Y = x * SS, y * SS
                    d.polygon([(X - sz, Y + sz * 0.6), (X, Y - sz), (X + sz, Y + sz * 0.6)], fill=(239, 227, 196, 255), outline=ink)
                    d.polygon([(X, Y - sz), (X + sz * 0.35, Y + sz * 0.6), (X + sz, Y + sz * 0.6)], fill=inkc + (90,))
                elif s.biome[r, c] in (S.BI["temperate_forest"], S.BI["rainforest"]) and e < 0.66 and (c * 2 + r) % 3 == 0:
                    for dx_, dy_ in ((-4, 1), (3, -1), (0, 4)):
                        X, Y = (x + dx_) * SS, (y + dy_ - 2) * SS
                        d.ellipse((X - 2.6 * SS, Y - 2.6 * SS, X + 2.6 * SS, Y + 2.6 * SS), fill=(201, 192, 143, 255), outline=ink)
                        d.line([(X, Y + 2.6 * SS), (X, Y + 5.2 * SS)], fill=ink, width=max(1, SS // 2 + 1))
    towns_xy = []
    F = lambda sz, b=False, it=False: Fnt(sz * SS, b, "serif", it)
    pl = Placer()
    shown = []
    for t in km["settlements"]:
        if not t["known"]:
            continue
        x, y = pxf(*t["shown"])
        if not (0 <= x < W and 0 <= y < H) or known[int(y), int(x)] < 0.6:
            continue
        towns_xy.append((x, y))
        shown.append((t, x, y))
        pl.marker(x, y - 2, 8 if t["capital"] else 6)
        cap = t["capital"]
        s_ = (6 if cap else 4.5) * SS
        X, Y = x * SS, y * SS
        d.polygon([(X - s_, Y + s_), (X - s_, Y - s_ * 0.4), (X - s_ * 0.5, Y - s_ * 0.4), (X - s_ * 0.5, Y - s_ * 0.9), (X, Y - s_ * 0.9), (X, Y - s_ * 0.4),
                   (X + s_ * 0.5, Y - s_ * 0.4), (X + s_ * 0.5, Y - s_ * 0.9), (X + s_, Y - s_ * 0.9), (X + s_, Y + s_)], fill=(155, 47, 34, 255), outline=ink)
    if labels:
        for t, x, y in sorted(shown, key=lambda q: not q[0]["capital"]):
            if t["kind"] == "city" or t["capital"]:
                sz = 13 if t["capital"] else 11.5
                f = F(sz, t["capital"])
                got = pl.put(f, t["name"], x, y, 10 if t["capital"] else 7, SS, sz, (2, 2, W - 2, H - 2))
                if got:
                    f.draw(d, (got[0] * SS, got[1] * SS), t["name"], ink, ((236, 224, 190, 220), 3 * SS), got[2])
    if labels:
        _ink_labels(s, win, size, km, d, known, L, towns_xy, F, ink, pxf, SS, tech, title, pal)
    return Image.alpha_composite(base, ov.resize((W, H), Image.LANCZOS)).convert("RGB")


def _ink_labels(s, win, size, km, d, known, L, towns_xy, F, ink, pxf, SS, tech, title, pal):
    W, H = size
    realm = names.make(s.seed, f"realm:{s.pid}", "walled_medieval")
    cx, cy = (pxf(*km["origin"]) if km["origin"] else (W / 2, H / 2))
    free = lambda x, y, m=48: all(math.dist((x, y), q) > m for q in towns_xy)
    grid = [(x, y) for y in range(60, H - 60, 12) for x in range(80, W - 140, 12)]
    land_g = [g for g in grid if known[g[1], g[0]] > 0.9 and L[g[1], g[0]] and free(*g, 60)]
    if land_g:
        rl = min(land_g, key=lambda g: math.dist(g, (cx, cy - 50)))
        F(20).draw(d, (rl[0] * SS, (rl[1] - 12) * SS), "แคว้น" + realm, ink[:3] + (215,), ((239, 227, 196, 230), 5 * SS), "m")
    sea_g = [g for g in grid if known[g[1], g[0]] > 0.9 and not L[g[1], g[0]] and free(*g)]
    if sea_g:
        far = ~dilate(L, 41)
        sl = max(sea_g, key=lambda g: float(far[g[1], g[0]]) * 1000 - math.dist(g, (cx, cy)) * 0.5)
        F(14, False, True).draw(d, (sl[0] * SS, (sl[1] - 8) * SS), "ทะเลไร้ฝั่ง?", ink[:3] + (180,), None, "m")
    unk = [g for g in grid if 130 < g[0] < W - 130]
    if unk and not km["whole_planet"]:
        ul = max(unk, key=lambda g: (1 - known[g[1], g[0]]) * 1000 - abs(g[1] - H / 2))
        if known[ul[1], ul[0]] < 0.3:
            F(14, False, True).draw(d, (ul[0] * SS, ul[1] * SS), "ดินแดนที่ยังไม่มีใครไปถึง", (122, 100, 70, 255), None, "m")
    # compass rose
    x0, y0 = 80 * SS, (H - 115) * SS
    d.ellipse((x0 - 36 * SS, y0 - 36 * SS, x0 + 36 * SS, y0 + 36 * SS), outline=ink, width=SS)
    d.ellipse((x0 - 32 * SS, y0 - 32 * SS, x0 + 32 * SS, y0 + 32 * SS), outline=ink, width=max(1, SS // 2))
    for k, a in enumerate([-math.pi / 2 + i * math.pi / 2 for i in range(4)]):
        tip = (x0 + 30 * SS * math.cos(a), y0 + 30 * SS * math.sin(a))
        l_ = (x0 + 6 * SS * math.cos(a + 1.57), y0 + 6 * SS * math.sin(a + 1.57))
        r_ = (x0 + 6 * SS * math.cos(a - 1.57), y0 + 6 * SS * math.sin(a - 1.57))
        d.polygon([(x0, y0), l_, tip], fill=ink if k % 2 == 0 else (239, 227, 196, 255), outline=ink)
        d.polygon([(x0, y0), r_, tip], fill=(239, 227, 196, 255) if k % 2 == 0 else ink, outline=ink)
    F(12).draw(d, (x0, y0 - 56 * SS), "เหนือ", ink, None, "m")
    # scale bar: 120 px = ? km -> days on foot
    km_px = s.cell_km * win[2] / W if False else s.cell_km / (W / win[2])
    seg = 120 * km_px
    speed = float(np.mean(S.tech_era(tech)["speed_km_per_day"]))
    days = max(1, round(seg / speed))
    bx, by = 24 * SS, (H - 34) * SS
    d.rectangle((bx, by, bx + 120 * SS, by + 6 * SS), outline=ink, width=SS)
    d.rectangle((bx, by, bx + 40 * SS, by + 6 * SS), fill=ink)
    d.rectangle((bx + 80 * SS, by, bx + 120 * SS, by + 6 * SS), fill=ink)
    F(11).draw(d, (bx, by + 10 * SS), f"เดินเท้าราว {days} วัน" if tech not in ("industrial", "modern", "space_local", "interstellar") else f"ราว {int(round(seg)):,} กม.", ink)
    if title:
        bw = 250 * SS
        d.rounded_rectangle((20 * SS, 18 * SS, 20 * SS + bw, 68 * SS), radius=4 * SS, fill=(239, 227, 196, 255), outline=ink, width=int(1.2 * SS))
        d.rounded_rectangle((24 * SS, 22 * SS, 20 * SS + bw - 4 * SS, 64 * SS), radius=3 * SS, outline=ink, width=max(1, SS // 2))
        F(14, True).draw(d, ((20 + 125) * SS, 24 * SS), "แผนที่แคว้น" + realm, ink, None, "m")
        sub = "วาดตามคำบอกเล่าของพ่อค้าและนักเดินเรือ" if tech in ("ancient", "medieval", "post_collapse", "neolithic") else "สำรวจและเขียนแผนที่ตามราชการ"
        F(10.5).draw(d, ((20 + 125) * SS, 43 * SS), sub, ink, None, "m")


# ================================================================================================ star system
KIND_COL = {"rocky": "#c98b5a", "super_earth": "#d9b87a", "ocean_world": "#4f8fd0", "desert": "#e0c07a", "ice": "#bcd8ea", "lava": "#e8643a",
            "gas_giant": "#d9a46b", "hot_jupiter": "#e8935a", "ice_giant": "#7fb8e0"}
BG = (10, 13, 20)


def _glow(size, xy, r, color, a=180, blur=6):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r), fill=hexc(color) + (a,))
    return im.filter(ImageFilter.GaussianBlur(blur))


def render_system(sysd, day=0, pack=None, size=(1040, 560), target=None, thumbs=None, cache_dir=None) -> Image.Image:
    """star system at game day `day`: orbits log-scaled so inner and outer fit; zones from sqrt(L); safe-jump edge + fly-in"""
    SS = 2
    W, H = size
    cp = None
    if cache_dir:
        k = hashlib.sha1(json.dumps([VERSION, sysd["seed"], sysd["id"], day, list(size), target, [b["id"] for b in sysd["bodies"]]], default=str).encode()).hexdigest()[:16]
        cp = Path(cache_dir) / f"sys_{k}.png"
        if cp.exists():
            return Image.open(cp).convert("RGB")
    mw = 740 if thumbs else W
    cx, cy = (mw * 0.47, 293)
    Rmax = min(205, cx - 30)
    star = sysd["star"]
    sq = math.sqrt(max(star["lum_form"], 1e-12))
    edge = sysd["edge_au"]
    u = lambda au: math.log2(1 + 2.2 * au / max(sq, 0.05))
    ue = u(edge)
    Rr = lambda au: 22 + (Rmax - 22) * u(au) / ue
    img = Image.new("RGB", (W * SS, H * SS), BG)
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle((16 * SS, 70 * SS, (mw - 8) * SS, (H - 44) * SS), radius=14 * SS, fill=(9, 12, 18, 255))
    # title
    Fnt(21 * SS, True).draw(d, (22 * SS, 14 * SS), f"ระบบดาว {sysd['name']} · โคจรจริงตามนาฬิกาเกม (วันที่ {int(day)})", (75, 196, 255, 255))
    Fnt(12.5 * SS).draw(d, (22 * SS, 44 * SS), f"{star['th']} · ขั้น {sysd['stage']} {sysd['stage_th']} · {sysd['arch']['th']} · L={star['lum_form']:.2f} · เขตต่าง ๆ คำนวณจากความสว่างดาว", (159, 192, 236, 255))
    hz0, hz1 = sysd["hab_zone_form_au"]
    if sysd["stage"] <= 3:
        d.ellipse(((cx - Rr(hz1)) * SS, (cy - Rr(hz1)) * SS, (cx + Rr(hz1)) * SS, (cy + Rr(hz1)) * SS), fill=(95, 208, 138, 26))
        d.ellipse(((cx - Rr(hz0)) * SS, (cy - Rr(hz0)) * SS, (cx + Rr(hz0)) * SS, (cy + Rr(hz0)) * SS), fill=(9, 12, 18, 255))
        d.ellipse(((cx - Rr(hz0)) * SS, (cy - Rr(hz0)) * SS, (cx + Rr(hz0)) * SS, (cy + Rr(hz0)) * SS), fill=(255, 138, 74, 18))
    def dashed(r, col, a, dash=(6, 6)):
        n = int(2 * math.pi * r / (dash[0] + dash[1]))
        for i in range(n):
            a0 = i / n * 360
            d.arc(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), a0, a0 + 360 / n * dash[0] / (dash[0] + dash[1]), fill=col + (a,), width=int(1.2 * SS))
    dashed(Rr(sysd["frost_line_au"]), (159, 212, 255), 140, (2, 5))
    dashed(Rr(edge), (255, 210, 122), 120, (8, 6))
    for b in sysd["bodies"]:
        if b.get("au") is not None and b["type"] == "planet":
            r = Rr(b["au"])
            d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), outline=(143, 182, 232, 56), width=SS)
    # star glow
    sr = {0: 9, 4: 18, 5: 4}.get(sysd["stage"], 9)
    img = Image.alpha_composite(img.convert("RGBA"), _glow(img.size, (cx * SS, cy * SS), sr * 1.6 * SS, star["color"], 190, 6 * SS)).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    if star["kind"] == "black_hole_stellar":
        d.ellipse(((cx - 11) * SS, (cy - 11) * SS, (cx + 11) * SS, (cy + 11) * SS), fill=(0, 0, 0, 255), outline=(255, 184, 107, 160), width=SS)
        d.ellipse(((cx - 46) * SS, (cy - 12) * SS, (cx + 46) * SS, (cy + 12) * SS), outline=(255, 184, 107, 190), width=3 * SS)
    else:
        d.ellipse(((cx - sr) * SS, (cy - sr) * SS, (cx + sr) * SS, (cy + sr) * SS), fill=hexc("#fff4d6") if star["class"] in ("G", "F", "A", None) else hexc(star["color"]))
    pos = stellar.positions(sysd, day)
    rg = rng(sysd["seed"], "sysdraw", sysd["id"])
    to_px = lambda p: (cx + Rr(math.hypot(*p)) * p[0] / max(math.hypot(*p), 1e-9), cy + Rr(math.hypot(*p)) * p[1] / max(math.hypot(*p), 1e-9))
    f_lab = Fnt(11 * SS)
    kinds = (pack or {}).get("catalog_kinds", {})
    pl = Placer()
    focus = None
    reqs = []
    for b in sysd["bodies"]:
        if b["id"] not in pos:
            continue
        x, y = to_px(pos[b["id"]])
        rad = (4 + min(9, 2.6 * math.log2(1 + float(b.get("radius_earth", 1))))) if b["type"] == "planet" else 4
        col = KIND_COL.get(b.get("kind"), "#c9d4e4")
        mr = rad + (5 if b.get("habitable") else 0) + (2 if b.get("moons") else 0)
        if b.get("habitable"):
            d.ellipse(((x - rad - 4) * SS, (y - rad - 4) * SS, (x + rad + 4) * SS, (y + rad + 4) * SS), outline=(95, 208, 138, 200), width=SS)
            col = "#5fd08a"
            focus = focus or b
        d.ellipse(((x - rad) * SS, (y - rad) * SS, (x + rad) * SS, (y + rad) * SS), fill=hexc(col))
        if b.get("rings"):
            d.ellipse(((x - rad * 1.9) * SS, (y - rad * 0.55) * SS, (x + rad * 1.9) * SS, (y + rad * 0.55) * SS), outline=(230, 210, 170, 200), width=SS)
            mr = rad * 1.9
        for j, m in enumerate(b.get("moons", [])[:5]):
            a = j * 1.6 + 0.4
            d.ellipse(((x + (rad + 7 + j * 3) * math.cos(a) - 1.8) * SS, (y + (rad + 7 + j * 3) * math.sin(a) - 1.8) * SS, (x + (rad + 7 + j * 3) * math.cos(a) + 1.8) * SS, (y + (rad + 7 + j * 3) * math.sin(a) + 1.8) * SS), fill=(223, 230, 240, 255))
        pl.marker(x, y, mr + (12 if b.get("moons") else 0))
        th = kinds.get(b.get("kind"), {}).get("th", b.get("kind", ""))
        lab = f"{b['name']} · {th}" + (" · อยู่ได้" if b.get("habitable") else "") + (f" · ดวงจันทร์ {len(b['moons'])}" if len(b.get("moons", [])) >= 3 else "")
        reqs.append((x, y, mr, lab, b))
    for x, y, mr, lab, b in sorted(reqs, key=lambda q: not q[4].get("habitable")):
        got = pl.put(f_lab, lab, x, y, mr + 3, SS, 11, (20, 74, mw - 10, H - 46))
        if got:
            f_lab.draw(d, (got[0] * SS, got[1] * SS), lab, (223, 234, 255, 255), ((9, 12, 18, 220), 2 * SS), got[2])
        else:                                               # nowhere free: leader line to the margin of the star's far side
            lx, ly = (x + 60 * (1 if x > cx else -1), y + 40 * (1 if y > cy else -1))
            lx = min(max(lx, 30), mw - 150)
            got = pl.put(f_lab, lab, lx, ly, 0, SS, 11, (20, 74, mw - 10, H - 46), ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)))
            if got:
                d.line([(x * SS, y * SS), (lx * SS, ly * SS)], fill=(143, 182, 232, 120), width=SS)
                f_lab.draw(d, (got[0] * SS, got[1] * SS), lab, (223, 234, 255, 255), ((9, 12, 18, 220), 2 * SS), got[2])
    zone_pl = pl
    # belts / comets / dust
    for o in sysd["objects"]:
        if o["id"] in ("asteroid_belt", "dust_disc"):
            rr0 = Rr(o["au"])
            n = 170 if o["id"] == "asteroid_belt" else 330
            wd = 8 if o["id"] == "asteroid_belt" else Rr(o.get("au_to", o["au"] * 2)) * 0.5
            for _ in range(n):
                a = rg.uniform(0, 6.283)
                rr_ = rr0 + rg.uniform(-wd, wd) * (1 if o["id"] == "asteroid_belt" else 0.9)
                if o["id"] == "dust_disc":
                    X, Y = cx + rr_ * math.cos(a), cy + rr_ * math.sin(a) * 0.42
                else:
                    X, Y = cx + rr_ * math.cos(a), cy + rr_ * math.sin(a)
                col = (215, 185, 138, 170) if o["id"] == "dust_disc" else (184, 168, 143, 180)
                d.ellipse(((X - 0.9) * SS, (Y - 0.9) * SS, (X + 0.9) * SS, (Y + 0.9) * SS), fill=col)
            if o["id"] == "asteroid_belt":
                f_lab.draw(d, ((cx + rr0 * 0.7) * SS, (cy - rr0 * 0.72) * SS), o["th"], (159, 192, 236, 220), ((9, 12, 18, 220), 2 * SS))
    for k, p in pos.items():
        if k.startswith("comet"):
            x, y = to_px(p)
            d.ellipse(((x - 1.6) * SS, (y - 1.6) * SS, (x + 1.6) * SS, (y + 1.6) * SS), fill=(223, 234, 245, 255))
        elif k.startswith("trojans") or k.startswith("lagrange"):
            x, y = to_px(p)
            d.line([((x - 2.5) * SS, y * SS), ((x + 2.5) * SS, y * SS)], fill=(159, 212, 255, 230), width=SS)
            d.line([(x * SS, (y - 2.5) * SS), (x * SS, (y + 2.5) * SS)], fill=(159, 212, 255, 230), width=SS)
        elif k == "derelict_station":
            x, y = to_px(p)
            d.rectangle(((x - 2.5) * SS, (y - 2.5) * SS, (x + 2.5) * SS, (y + 2.5) * SS), outline=(154, 164, 180, 255), width=SS)
    # emergence + fly-in
    tgt = target or (focus["id"] if focus else (sysd["bodies"][0]["id"] if sysd["bodies"] else None))
    em = stellar.emergence(sysd, day, tgt)
    ex = cx + Rr(edge) * math.cos(math.radians(sysd["emergence"]["angle_deg"]))
    ey = cy + Rr(edge) * math.sin(math.radians(sysd["emergence"]["angle_deg"]))
    if tgt and tgt in pos:
        tx, ty = to_px(em["target_at_arrival_au"])
        mx, my = (ex + tx) / 2 + (cy - ey) * 0.45, (ey + ty) / 2 - (cx - ex) * 0.45
        pts = [((1 - t) ** 2 * ex + 2 * (1 - t) * t * mx + t * t * tx, (1 - t) ** 2 * ey + 2 * (1 - t) * t * my + t * t * ty) for t in [i / 40 for i in range(41)]]
        for i in range(0, 40, 2):
            d.line([(pts[i][0] * SS, pts[i][1] * SS), (pts[i + 1][0] * SS, pts[i + 1][1] * SS)], fill=(75, 196, 255, 255), width=int(1.6 * SS))
    d.ellipse(((ex - 6) * SS, (ey - 6) * SS, (ex + 6) * SS, (ey + 6) * SS), fill=(75, 196, 255, 255), outline=BG + (255,), width=2 * SS)
    f_t = Fnt(11.5 * SS)

    def tag(x, y, t):
        w = f_t.length(t) / SS + 20
        d.rounded_rectangle((x * SS, y * SS, (x + w) * SS, (y + 20) * SS), radius=10 * SS, fill=(13, 17, 25, 240), outline=(150, 195, 255, 90), width=SS)
        f_t.draw(d, ((x + 10) * SS, (y + 3) * SS), t, (223, 234, 255, 255))
    tag(30, 84, "โผล่จากการกระโดด (ขอบระบบ)")
    d.line([(34 * SS, 104 * SS), (34 * SS, 109 * SS)], fill=(75, 196, 255, 160), width=SS)
    if tgt and "days" in em:
        dd = int(em["days"])
        hh = int(round((em["days"] - dd) * 24))
        name = next(b["name"] for b in sysd["bodies"] if b["id"] == tgt)
        tag(30, 110, f"บินเข้า{name} ราว {dd} วัน {hh} ชม.")
    d.line([(ex * SS, ey * SS), (200 * SS, 94 * SS)], fill=(75, 196, 255, 70), width=SS)
    fz = Fnt(11 * SS)
    for text, rad_, col in (("เขตอยู่ได้", Rr(hz1), (127, 224, 165, 255)), ("เส้นน้ำแข็ง", Rr(sysd["frost_line_au"]), (159, 212, 255, 255)), ("ขอบกระโดดปลอดภัย", Rr(edge), (255, 210, 122, 255))):
        w_ = fz.length(text) / SS
        for ang in (-90, 90, -60, -120, 60, 120, 0, 180, -30, -150, 30, 150):
            zx, zy = cx + rad_ * math.cos(math.radians(ang)), cy + rad_ * math.sin(math.radians(ang))
            inner = ang < 0 if abs(ang) in (90, 60, 120) else True
            bx = (zx - w_ / 2, zy - 7, zx + w_ / 2, zy + 7)
            if bx[0] < 20 or bx[2] > mw - 10 or bx[1] < 74 or bx[3] > H - 46:
                continue
            if zone_pl.free(bx):
                zone_pl.add(*bx)
                fz.draw(d, (zx * SS, (zy - 7) * SS), text, col, ((9, 12, 18, 220), 2 * SS), "m")
                break
    # legend
    ly = H - 32
    d.rectangle((22 * SS, (ly + 4) * SS, 32 * SS, (ly + 14) * SS), fill=(255, 138, 74, 255))
    Fnt(12 * SS).draw(d, (38 * SS, ly * SS), "ร้อนเกินไป", (223, 234, 255, 255))
    d.rectangle((120 * SS, (ly + 4) * SS, 130 * SS, (ly + 14) * SS), fill=(95, 208, 138, 255))
    Fnt(12 * SS).draw(d, (136 * SS, ly * SS), "เขตอยู่ได้", (223, 234, 255, 255))
    Fnt(12 * SS).draw(d, (230 * SS, ly * SS), "เส้นประฟ้า = เส้นน้ำแข็ง · เส้นประเหลือง = ขอบกระโดด", (159, 192, 236, 255))
    if thumbs:
        ty = 70
        for th in thumbs[:3]:
            _thumb(d, img, SS, mw + 10, ty, W - mw - 26, 152, th)
            ty += 164
    out = img.resize((W, H), Image.LANCZOS).convert("RGB")
    if cp:
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            out.save(cp)
        except OSError:
            pass
    return out


def _thumb(d, img, SS, x, y, w, h, th):
    """small panel of another system type: th = {"title": str, "system": <stellar system>}"""
    d.rounded_rectangle((x * SS, y * SS, (x + w) * SS, (y + h) * SS), radius=10 * SS, fill=(13, 17, 25, 255), outline=(150, 195, 255, 80), width=SS)
    s = th["system"]
    cx, cy = x + w / 2, y + h / 2 - 8
    st = s["star"]
    rg = rng(s["seed"], "thumb", s["id"])
    if s["stage"] <= 1 and s["objects"]:
        for _ in range(240):
            a = rg.uniform(0, 6.283)
            dd = rg.uniform(10, w * 0.38)
            d.ellipse(((cx + dd * math.cos(a) - 0.9) * SS, (cy + dd * 0.42 * math.sin(a) - 0.9) * SS, (cx + dd * math.cos(a) + 0.9) * SS, (cy + dd * 0.42 * math.sin(a) + 0.9) * SS), fill=(215, 185, 138, 180))
        d.ellipse(((cx - 6) * SS, (cy - 6) * SS, (cx + 6) * SS, (cy + 6) * SS), fill=(255, 217, 160, 255))
    elif s["multiplicity"]["kind"] in ("chaotic_triple", "hierarchical_triple"):
        d.ellipse(((cx - 5) * SS, (cy - 5) * SS, (cx + 5) * SS, (cy + 5) * SS), fill=(255, 227, 163, 255))
        d.ellipse(((cx + 8) * SS, (cy + 1) * SS, (cx + 15) * SS, (cy + 8) * SS), fill=(255, 201, 138, 255))
        d.ellipse(((cx - 32) * SS, (cy - 22) * SS, (cx + 40) * SS, (cy + 22) * SS), outline=(143, 182, 232, 80), width=SS)
        d.ellipse(((cx + 52) * SS, (cy - 30) * SS, (cx + 58) * SS, (cy - 24) * SS), fill=(255, 155, 122, 255))
        d.ellipse(((cx + 45) * SS, (cy + 26) * SS, (cx + 51) * SS, (cy + 32) * SS), fill=(143, 201, 160, 255))
    elif st["kind"] == "black_hole_stellar":
        d.ellipse(((cx - 46) * SS, (cy - 12) * SS, (cx + 46) * SS, (cy + 12) * SS), outline=(255, 184, 107, 190), width=3 * SS)
        d.ellipse(((cx - 11) * SS, (cy - 11) * SS, (cx + 11) * SS, (cy + 11) * SS), fill=(0, 0, 0, 255), outline=(255, 184, 107, 130), width=SS)
        d.ellipse(((cx - 66) * SS, (cy - 66) * SS, (cx + 66) * SS, (cy + 66) * SS), outline=(255, 107, 107, 110), width=SS)
    else:
        d.ellipse(((cx - 5) * SS, (cy - 5) * SS, (cx + 5) * SS, (cy + 5) * SS), fill=hexc(st["color"]))
        for b in s["bodies"][:6]:
            r = 14 + 11 * math.log2(1 + b["au"] * 3)
            a = math.radians(b.get("angle0_deg", 0))
            d.ellipse(((cx - r) * SS, (cy - r * 0.6) * SS, (cx + r) * SS, (cy + r * 0.6) * SS), outline=(143, 182, 232, 60), width=SS)
            d.ellipse(((cx + r * math.cos(a) - 2.5) * SS, (cy + r * 0.6 * math.sin(a) - 2.5) * SS, (cx + r * math.cos(a) + 2.5) * SS, (cy + r * 0.6 * math.sin(a) + 2.5) * SS), fill=hexc(KIND_COL.get(b["kind"], "#c9d4e4")))
    Fnt(11 * SS).draw(d, ((x + w / 2) * SS, (y + h - 20) * SS), th["title"], (223, 234, 255, 255), None, "m")


# ================================================================================================ the 3-step strip
def render_steps(s, center=None, crop=(34, 22)):
    """hex -> rounded -> detail around `center` (default the capital): the 'think in hexes, draw smooth' strip of the approved sample"""
    ncw, nch = crop
    if center is None:
        center = (s.settlements[0]["c"], s.settlements[0]["r"]) if s.settlements else (s.cols // 2, s.rows // 2)
    c0 = (center[0] - ncw // 2) % s.cols
    r0 = int(min(max(center[1] - nch // 2, 0), s.rows - nch))
    win = (c0, r0, ncw, nch)
    PW, PH = 340, 220
    E = _take(s.elev, win, s)
    T = _take(s.temp, win, s)
    M = _take(s.moist, win, s)
    shade0 = np.full(E.shape, 0.5, np.float32)
    grain0 = np.full(E.shape, 0.5, np.float32)
    flat = _colours(E, T, M, np.full(E.shape, 0.5, np.float32), grain0)
    # 1 · hexes
    himg = Image.new("RGB", (PW, PH), (10, 16, 24))
    dr = ImageDraw.Draw(himg)
    cw = PW / ncw
    rh = PH / nch
    rad = cw / math.sqrt(3) * 1.02 * math.sqrt(3) / 1.0 * 0.58
    for r in range(nch):
        for c in range(ncw):
            x = (c + 0.5) * cw + (0.5 * cw if (r0 + r) & 1 else 0) - 0.25 * cw
            y = (r + 0.5) * rh
            dr.polygon([(x + rad * math.cos(math.radians(60 * k - 30)), y + rad * 1.15 * math.sin(math.radians(60 * k - 30))) for k in range(6)],
                       fill=tuple(int(v) for v in flat[r, c]), outline=(10, 16, 24))
    # 2 · rounded (bicubic, no detail)  3 · detail + hillshade
    Eu, Tu, Mu = up(E, PW, PH), up(T, PW, PH), up(M, PW, PH)
    step2 = Image.fromarray(_colours(Eu, Tu, Mu, np.full((PH, PW), 0.5, np.float32), np.full((PH, PW), 0.5, np.float32)).astype(np.uint8))
    key = (s.seed, "steps", s.pid)
    det = fbm(PW, PH, max(12, ncw), 4, key, "d") - 0.5
    Ed = Eu + 0.07 * det + 0.03 * (fbm(PW, PH, ncw * 2 + 20, 3, key, "f") - 0.5)
    Tu2 = Tu - np.maximum(0, Ed - Eu) * 1.2
    gy_, gx_ = np.gradient(np.where(Ed > S.SEA, Ed, S.SEA) * 140)
    step3 = Image.fromarray(_colours(Ed, Tu2, Mu, clip01(0.5 - (gx_ + gy_) * 0.18), fbm(PW, PH, 120, 2, key, "g")).astype(np.uint8))
    out = Image.new("RGB", (3 * PW + 4 * 16, PH + 90), (10, 13, 20))
    d = ImageDraw.Draw(out)
    Fnt(18, True).draw(d, (16, 12), "ขั้นการวาด: ช่องหกเหลี่ยม > ลบมุม > รายละเอียด", (75, 196, 255))
    Fnt(12).draw(d, (16, 40), "ความจริงในเครื่องยังเป็นช่อง (คำนวณ/บันทึก/ซูมได้) · แต่จอวาดให้เรียบเหมือนแผนที่จริง · ตัวอย่างเป็นพื้นที่รอบเมืองหลวง", (159, 192, 236))
    for i, (im, cap) in enumerate(((himg, "1) เครื่องคิดเป็นช่องหกเหลี่ยม ~100 กม. (ความจริงที่เก็บ)"), (step2, "2) ลบมุม เกลี่ยขอบ (ช่องยังอยู่ข้างใน)"), (step3, "3) เติมรายละเอียดชายฝั่ง + แสงเงาภูเขา"))):
        x = 16 + i * (PW + 16)
        out.paste(im, (x, 66))
        Fnt(11.5).draw(d, (x, 66 + PH + 8), cap, (200, 218, 245))
    return out
