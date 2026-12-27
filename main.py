#!/usr/bin/env python3
"""Procedural 1024x1024 PNG illustration (Stage 2 complete rewrite):
A sleepy-but-determined penguin working the night shift alone at a tiny lighthouse,
hand-cranking the lantern while holding steaming cocoa to keep the warm beam lit
for two wooden boats tucked snugly under draped blanket-like sails.

Pure Python standard library only. Deterministic. 2x supersampled.
"""

import math
import os
import random
import struct
import sys
import zlib

OUT_W = 1024
OUT_H = 1024
SS = 2
W = OUT_W * SS
H = OUT_H * SS

HORIZON_Y = 532.0
LH_X = 556.0
LAMP_X = 558.0
LAMP_Y = 392.0


def clamp(v, lo=0.0, hi=1.0):
    if v < lo:
        return lo
    if v > hi:
        return hi
    return v


def clamp_byte(v):
    if v <= 0:
        return 0
    if v >= 255:
        return 255
    return int(v)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_rgb(c1, c2, t):
    return (
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    )


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def bezier_quad(p0, p1, p2, steps=24):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        pts.append((
            mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1],
        ))
    return pts


def bezier_cubic(p0, p1, p2, p3, steps=28):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        mt2 = mt * mt
        t2 = t * t
        pts.append((
            mt2 * mt * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + t2 * t * p3[0],
            mt2 * mt * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + t2 * t * p3[1],
        ))
    return pts


def polyline_lengths(pts):
    """Cumulative arc length normalized to [0..1]."""
    lens = [0.0]
    total = 0.0
    for i in range(1, len(pts)):
        total += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        lens.append(total)
    if total > 1e-6:
        lens = [v / total for v in lens]
    return lens, total


def ribbon_polygon(pts, w_start, w_end=None, width_fn=None, cap_start=True, cap_end=True):
    """Build a smooth closed ribbon polygon around a polyline with zero capsule seams."""
    n = len(pts)
    if n < 2:
        return pts
    if w_end is None:
        w_end = w_start
    ts, _ = polyline_lengths(pts)
    left = []
    right = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            nx, ny = 0.0, -1.0
        else:
            nx, ny = -dy / ln, dx / ln
        t = ts[i]
        hw = width_fn(t) if width_fn is not None else lerp(w_start, w_end, t)
        left.append((pts[i][0] + nx * hw, pts[i][1] + ny * hw))
        right.append((pts[i][0] - nx * hw, pts[i][1] - ny * hw))

    poly = []
    if cap_start:
        hw0 = width_fn(0.0) if width_fn is not None else w_start
        dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        ln = math.hypot(dx, dy) or 1.0
        tx, ty = -dx / ln, -dy / ln
        nx, ny = -dy / ln, dx / ln
        for k in range(1, 7):
            ang = math.pi * (k / 7.0)
            # from right (-n) around back (t) to left (+n)
            ca, sa = -math.cos(ang), math.sin(ang)
            poly.append((pts[0][0] + (nx * ca + tx * sa) * hw0, pts[0][1] + (ny * ca + ty * sa) * hw0))
    poly.extend(left)
    if cap_end:
        hw1 = width_fn(1.0) if width_fn is not None else w_end
        dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        ln = math.hypot(dx, dy) or 1.0
        tx, ty = dx / ln, dy / ln
        nx, ny = -dy / ln, dx / ln
        for k in range(1, 7):
            ang = math.pi * (k / 7.0)
            ca, sa = math.cos(ang), math.sin(ang)
            poly.append((pts[-1][0] + (nx * ca + tx * sa) * hw1, pts[-1][1] + (ny * ca + ty * sa) * hw1))
    poly.extend(reversed(right))
    return poly


def hash2d(x, y):
    n = (int(x) * 374761393 + int(y) * 668265263) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def value_noise(x, y):
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = hash2d(ix, iy)
    b = hash2d(ix + 1, iy)
    c = hash2d(ix, iy + 1)
    d = hash2d(ix + 1, iy + 1)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def fbm(x, y, octaves=3):
    val = 0.0
    amp = 0.5
    freq = 1.0
    for _ in range(octaves):
        val += amp * value_noise(x * freq, y * freq)
        freq *= 2.03
        amp *= 0.5
    return val


class Canvas:
    """Fast RGB canvas operating in logical 1024x1024 coords, rasterized at 2x."""

    def __init__(self, w, h, ss=SS):
        self.w = w
        self.h = h
        self.ss = ss
        self.buf = bytearray(w * h * 3)

    def fill_ellipse(self, cx, cy, rx, ry, color, alpha=1.0, angle=0.0, shader=None, mode="alpha"):
        ss = self.ss
        cos_a = math.cos(-angle)
        sin_a = math.sin(-angle)
        c_abs = abs(math.cos(angle))
        s_abs = abs(math.sin(angle))
        bx = math.hypot(rx * c_abs, ry * s_abs) + 1.0
        by = math.hypot(rx * s_abs, ry * c_abs) + 1.0
        px0 = max(0, int(math.floor((cx - bx) * ss)))
        py0 = max(0, int(math.floor((cy - by) * ss)))
        px1 = min(self.w, int(math.ceil((cx + bx) * ss)))
        py1 = min(self.h, int(math.ceil((cy + by) * ss)))
        inv_rx = 1.0 / max(rx, 1e-6)
        inv_ry = 1.0 / max(ry, 1e-6)
        inv_ss = 1.0 / ss
        buf = self.buf
        stride = self.w * 3
        aa_w = 0.7 / max(min(rx, ry), 1.0)
        is_add = (mode == "add")
        is_mul = (mode == "mul")
        for py in range(py0, py1):
            ly = (py + 0.5) * inv_ss
            dy = ly - cy
            row = py * stride
            for px in range(px0, px1):
                lx = (px + 0.5) * inv_ss
                dx = lx - cx
                ux = (dx * cos_a - dy * sin_a) * inv_rx
                uy = (dx * sin_a + dy * cos_a) * inv_ry
                d = math.sqrt(ux * ux + uy * uy)
                if d >= 1.0 + aa_w:
                    continue
                cov = 1.0 if d <= 1.0 - aa_w else (1.0 + aa_w - d) / (2.0 * aa_w)
                if shader is not None:
                    r, g, b, sa = shader(ux, uy, lx, ly)
                    a = sa * cov * alpha
                else:
                    r, g, b = color
                    a = cov * alpha
                if a <= 0.001:
                    continue
                idx = row + px * 3
                if is_add:
                    buf[idx] = clamp_byte(buf[idx] + r * a)
                    buf[idx + 1] = clamp_byte(buf[idx + 1] + g * a)
                    buf[idx + 2] = clamp_byte(buf[idx + 2] + b * a)
                elif is_mul:
                    buf[idx] = clamp_byte(buf[idx] * lerp(1.0, r / 255.0, a))
                    buf[idx + 1] = clamp_byte(buf[idx + 1] * lerp(1.0, g / 255.0, a))
                    buf[idx + 2] = clamp_byte(buf[idx + 2] * lerp(1.0, b / 255.0, a))
                elif a >= 0.999:
                    buf[idx] = clamp_byte(r)
                    buf[idx + 1] = clamp_byte(g)
                    buf[idx + 2] = clamp_byte(b)
                else:
                    inv = 1.0 - a
                    buf[idx] = clamp_byte(buf[idx] * inv + r * a)
                    buf[idx + 1] = clamp_byte(buf[idx + 1] * inv + g * a)
                    buf[idx + 2] = clamp_byte(buf[idx + 2] * inv + b * a)

    def fill_circle(self, cx, cy, r, color, alpha=1.0, shader=None, mode="alpha"):
        self.fill_ellipse(cx, cy, r, r, color, alpha=alpha, shader=shader, mode=mode)

    def add_radial_glow(self, cx, cy, radius, color, strength=0.6, power=2.0, rx_scale=1.0, ry_scale=1.0):
        ss = self.ss
        rx = radius * rx_scale
        ry = radius * ry_scale
        px0 = max(0, int(math.floor((cx - rx) * ss)))
        py0 = max(0, int(math.floor((cy - ry) * ss)))
        px1 = min(self.w, int(math.ceil((cx + rx) * ss)))
        py1 = min(self.h, int(math.ceil((cy + ry) * ss)))
        inv_rx = 1.0 / max(rx, 1e-6)
        inv_ry = 1.0 / max(ry, 1e-6)
        inv_ss = 1.0 / ss
        buf = self.buf
        stride = self.w * 3
        cr, cg, cb = color
        for py in range(py0, py1):
            ly = (py + 0.5) * inv_ss
            dy = (ly - cy) * inv_ry
            dy2 = dy * dy
            row = py * stride
            for px in range(px0, px1):
                lx = (px + 0.5) * inv_ss
                dx = (lx - cx) * inv_rx
                d2 = dx * dx + dy2
                if d2 >= 1.0:
                    continue
                d = math.sqrt(d2)
                t = ((1.0 - d) ** power) * strength
                idx = row + px * 3
                buf[idx] = clamp_byte(buf[idx] + cr * t)
                buf[idx + 1] = clamp_byte(buf[idx + 1] + cg * t)
                buf[idx + 2] = clamp_byte(buf[idx + 2] + cb * t)

    def fill_polygon(self, pts, color, alpha=1.0, shader=None, mode="alpha"):
        if len(pts) < 3:
            return
        ss = self.ss
        spts = [(x * ss, y * ss) for x, y in pts]
        ys = [p[1] for p in spts]
        py0 = max(0, int(math.floor(min(ys))))
        py1 = min(self.h, int(math.ceil(max(ys))))
        n = len(spts)
        edges = []
        for i in range(n):
            x1, y1 = spts[i]
            x2, y2 = spts[(i + 1) % n]
            if y1 == y2:
                continue
            if y1 > y2:
                x1, y1, x2, y2 = x2, y2, x1, y1
            edges.append((y1, y2, x1, (x2 - x1) / (y2 - y1)))
        if not edges:
            return
        buf = self.buf
        stride = self.w * 3
        inv_ss = 1.0 / ss
        w = self.w
        is_add = (mode == "add")
        is_screen = (mode == "screen")
        solid_r, solid_g, solid_b = color if color is not None else (0, 0, 0)
        for py in range(py0, py1):
            yf = py + 0.5
            xs = []
            for y1, y2, x1, inv_dy in edges:
                if y1 <= yf < y2:
                    xs.append(x1 + (yf - y1) * inv_dy)
            if not xs:
                continue
            xs.sort()
            row = py * stride
            ly = yf * inv_ss
            for i in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.floor(xs[i])))
                xb = min(w, int(math.ceil(xs[i + 1])))
                if shader is None and alpha >= 0.999 and not is_add and not is_screen:
                    span = bytes((clamp_byte(solid_r), clamp_byte(solid_g), clamp_byte(solid_b))) * (xb - xa)
                    start = row + xa * 3
                    buf[start:start + len(span)] = span
                elif shader is None:
                    inv = 1.0 - alpha
                    for px in range(xa, xb):
                        idx = row + px * 3
                        if is_add:
                            buf[idx] = clamp_byte(buf[idx] + solid_r * alpha)
                            buf[idx + 1] = clamp_byte(buf[idx + 1] + solid_g * alpha)
                            buf[idx + 2] = clamp_byte(buf[idx + 2] + solid_b * alpha)
                        elif is_screen:
                            br, bg, bb = buf[idx], buf[idx + 1], buf[idx + 2]
                            buf[idx] = clamp_byte(br + (255.0 - br) * (solid_r / 255.0) * alpha)
                            buf[idx + 1] = clamp_byte(bg + (255.0 - bg) * (solid_g / 255.0) * alpha)
                            buf[idx + 2] = clamp_byte(bb + (255.0 - bb) * (solid_b / 255.0) * alpha)
                        else:
                            buf[idx] = clamp_byte(buf[idx] * inv + solid_r * alpha)
                            buf[idx + 1] = clamp_byte(buf[idx + 1] * inv + solid_g * alpha)
                            buf[idx + 2] = clamp_byte(buf[idx + 2] * inv + solid_b * alpha)
                else:
                    for px in range(xa, xb):
                        lx = (px + 0.5) * inv_ss
                        r, g, b, sa = shader(lx, ly)
                        a = sa * alpha
                        if a <= 0.001:
                            continue
                        idx = row + px * 3
                        if is_add:
                            buf[idx] = clamp_byte(buf[idx] + r * a)
                            buf[idx + 1] = clamp_byte(buf[idx + 1] + g * a)
                            buf[idx + 2] = clamp_byte(buf[idx + 2] + b * a)
                        elif is_screen:
                            br, bg, bb = buf[idx], buf[idx + 1], buf[idx + 2]
                            buf[idx] = clamp_byte(br + (255.0 - br) * (clamp(r, 0, 255) / 255.0) * a)
                            buf[idx + 1] = clamp_byte(bg + (255.0 - bg) * (clamp(g, 0, 255) / 255.0) * a)
                            buf[idx + 2] = clamp_byte(bb + (255.0 - bb) * (clamp(b, 0, 255) / 255.0) * a)
                        elif a >= 0.999:
                            buf[idx] = clamp_byte(r)
                            buf[idx + 1] = clamp_byte(g)
                            buf[idx + 2] = clamp_byte(b)
                        else:
                            inv = 1.0 - a
                            buf[idx] = clamp_byte(buf[idx] * inv + r * a)
                            buf[idx + 1] = clamp_byte(buf[idx + 1] * inv + g * a)
                            buf[idx + 2] = clamp_byte(buf[idx + 2] * inv + b * a)

    def stroke_ribbon(self, pts, hw_start, color, hw_end=None, alpha=1.0, shader=None, width_fn=None, cap_start=True, cap_end=True, mode="alpha"):
        poly = ribbon_polygon(pts, hw_start, w_end=hw_end, width_fn=width_fn, cap_start=cap_start, cap_end=cap_end)
        self.fill_polygon(poly, color, alpha=alpha, shader=shader, mode=mode)

    def stroke_capsule(self, x0, y0, x1, y1, r0, r1, color, alpha=1.0):
        ss = self.ss
        rmax = max(r0, r1) + 1.0
        px0 = max(0, int(math.floor((min(x0, x1) - rmax) * ss)))
        py0 = max(0, int(math.floor((min(y0, y1) - rmax) * ss)))
        px1 = min(self.w, int(math.ceil((max(x0, x1) + rmax) * ss)))
        py1 = min(self.h, int(math.ceil((max(y0, y1) + rmax) * ss)))
        vx, vy = x1 - x0, y1 - y0
        len2 = vx * vx + vy * vy
        inv_len2 = 1.0 / len2 if len2 > 1e-9 else 0.0
        inv_ss = 1.0 / ss
        buf = self.buf
        stride = self.w * 3
        cr, cg, cb = color
        for py in range(py0, py1):
            ly = (py + 0.5) * inv_ss
            wy = ly - y0
            row = py * stride
            for px in range(px0, px1):
                lx = (px + 0.5) * inv_ss
                wx = lx - x0
                t = (wx * vx + wy * vy) * inv_len2
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
                d = math.hypot(lx - (x0 + vx * t), ly - (y0 + vy * t))
                r = r0 + (r1 - r0) * t
                if d > r + 0.6:
                    continue
                cov = 1.0 if d <= r - 0.5 else clamp((r + 0.6 - d) / 1.1)
                a = cov * alpha
                if a <= 0.001:
                    continue
                idx = row + px * 3
                if a >= 0.999:
                    buf[idx] = clamp_byte(cr)
                    buf[idx + 1] = clamp_byte(cg)
                    buf[idx + 2] = clamp_byte(cb)
                else:
                    inv = 1.0 - a
                    buf[idx] = clamp_byte(buf[idx] * inv + cr * a)
                    buf[idx + 1] = clamp_byte(buf[idx + 1] * inv + cg * a)
                    buf[idx + 2] = clamp_byte(buf[idx + 2] * inv + cb * a)

    def apply_vignette(self, strength=0.32):
        buf = self.buf
        w, h = self.w, self.h
        inv_w = 2.0 / w
        inv_h = 2.0 / h
        stride = w * 3
        for py in range(h):
            ny = py * inv_h - 1.0
            ny2 = ny * ny
            row = py * stride
            for px in range(w):
                nx = px * inv_w - 1.0
                d2 = nx * nx * 0.9 + ny2 * 0.95
                if d2 <= 0.48:
                    continue
                v = 1.0 - clamp((d2 - 0.48) / 1.35) * strength
                idx = row + px * 3
                buf[idx] = int(buf[idx] * v)
                buf[idx + 1] = int(buf[idx + 1] * v)
                buf[idx + 2] = int(buf[idx + 2] * v)

    def downsample(self, out_w=OUT_W, out_h=OUT_H):
        buf = self.buf
        stride = self.w * 3
        out = bytearray(out_w * out_h * 3)
        oidx = 0
        for y in range(out_h):
            r0 = (y * 2) * stride
            r1 = r0 + stride
            for x in range(out_w):
                i0 = r0 + x * 6
                i1 = r1 + x * 6
                out[oidx] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) >> 2
                out[oidx + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4] + 2) >> 2
                out[oidx + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5] + 2) >> 2
                oidx += 3
        return out


def paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def encode_png(rgb_bytes, width, height):
    """Pure stdlib PNG encoder with adaptive per-scanline filtering."""
    bpp = 3
    row_len = width * bpp
    raw = bytearray()
    prev = bytearray(row_len)
    for y in range(height):
        row = rgb_bytes[y * row_len:(y + 1) * row_len]
        sub = bytearray(row_len)
        up = bytearray(row_len)
        pae = bytearray(row_len)
        s0 = s1 = s2 = s4 = 0
        for i in range(row_len):
            x = row[i]
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            v1 = (x - a) & 0xFF
            v2 = (x - b) & 0xFF
            v4 = (x - paeth(a, b, c)) & 0xFF
            sub[i] = v1
            up[i] = v2
            pae[i] = v4
            s0 += x if x < 128 else 256 - x
            s1 += v1 if v1 < 128 else 256 - v1
            s2 += v2 if v2 < 128 else 256 - v2
            s4 += v4 if v4 < 128 else 256 - v4
        best_s, best_f, best_d = s0, 0, row
        if s1 < best_s:
            best_s, best_f, best_d = s1, 1, sub
        if s2 < best_s:
            best_s, best_f, best_d = s2, 2, up
        if s4 < best_s:
            best_s, best_f, best_d = s4, 4, pae
        raw.append(best_f)
        raw.extend(best_d)
        prev = row

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# Painterly scene layers
# ---------------------------------------------------------------------------

def draw_sky_and_sea(cv):
    buf = cv.buf
    ss = cv.ss
    w, h = cv.w, cv.h
    inv_ss = 1.0 / ss
    horizon_py = int(HORIZON_Y * ss)

    # Rich coastal midnight gradient with subtle warm twilight blush near horizon
    c_zenith = (7.0, 12.0, 34.0)
    c_mid = (16.0, 30.0, 68.0)
    c_low = (34.0, 56.0, 98.0)
    c_haze = (72.0, 74.0, 102.0)

    for py in range(horizon_py):
        ly = (py + 0.5) * inv_ss
        t = ly / HORIZON_Y
        if t < 0.48:
            r, g, b = lerp_rgb(c_zenith, c_mid, t / 0.48)
        elif t < 0.84:
            r, g, b = lerp_rgb(c_mid, c_low, (t - 0.48) / 0.36)
        else:
            r, g, b = lerp_rgb(c_low, c_haze, ((t - 0.84) / 0.16) ** 1.4)
        rb, gb, bb = clamp_byte(r), clamp_byte(g), clamp_byte(b)
        start = py * w * 3
        buf[start:start + w * 3] = bytes((rb, gb, bb)) * w

    # Soft billowing painterly night clouds
    clouds = [
        (195, 138, 175, 32, (26, 44, 84), (72, 86, 122), 0.48),
        (335, 118, 125, 24, (30, 50, 92), (82, 96, 132), 0.36),
        (735, 198, 220, 30, (32, 50, 92), (122, 134, 166), 0.44),
        (890, 232, 165, 26, (38, 56, 98), (138, 148, 176), 0.38),
        (140, 392, 195, 28, (40, 58, 98), (88, 96, 124), 0.44),
        (780, 412, 240, 30, (46, 62, 102), (138, 122, 118), 0.36),
        (935, 456, 175, 26, (54, 68, 104), (126, 116, 122), 0.34),
    ]
    for cx, cy, rx, ry, col_dark, col_rim, alp in clouds:
        def cloud_sh(ux, uy, lx, ly, cd=col_dark, cr=col_rim, al=alp):
            n = fbm(lx * 0.016, ly * 0.028, octaves=3)
            edge = 1.0 - (ux * ux + uy * uy)
            a = smoothstep(0.02, 0.58, edge + (n - 0.5) * 0.6) * al
            rim_t = smoothstep(-0.2, 0.9, uy) * 0.65
            c = lerp_rgb(cd, cr, rim_t)
            return (c[0], c[1], c[2], a)
        cv.fill_ellipse(cx, cy, rx, ry, col_dark, shader=cloud_sh)

    # Dreamy glowing crescent moon (upper-right sky)
    mx, my, mr = 824.0, 162.0, 58.0
    cv.add_radial_glow(mx, my, 240.0, (78, 112, 178), strength=0.38, power=2.2)
    cv.add_radial_glow(mx, my, 120.0, (192, 206, 224), strength=0.28, power=2.0)

    def moon_sh(ux, uy, lx, ly):
        d = math.sqrt(ux * ux + uy * uy)
        cut = math.hypot((lx - (mx - 23.0)) / 50.0, (ly - (my - 12.0)) / 50.0)
        cres = smoothstep(0.86, 1.03, cut)
        if cres <= 0.01:
            return (0, 0, 0, 0.0)
        tex = fbm(lx * 0.055, ly * 0.055, octaves=3)
        c = lerp_rgb((254, 246, 214), (222, 208, 174), tex * 0.72)
        return (c[0], c[1], c[2], cres * smoothstep(1.02, 0.92, d))

    cv.fill_circle(mx, my, mr, (252, 242, 208), shader=moon_sh)

    # Natural night-sky starfield: varied soft twinkling dots + just 6 delicate hero sparkles
    rng = random.Random(20261228)
    for _ in range(118):
        sx = rng.uniform(18, 1006)
        sy = rng.uniform(16, HORIZON_Y - 38)
        if math.hypot(sx - mx, sy - my) < mr + 20:
            continue
        fade = smoothstep(HORIZON_Y - 22, 160, sy)
        sr = rng.uniform(0.7, 2.0)
        bright = rng.uniform(0.32, 0.92) * fade
        tint = rng.choice([(255, 248, 222), (220, 236, 255), (255, 232, 194)])
        cv.add_radial_glow(sx, sy, sr * 4.2, tint, strength=0.30 * bright, power=2.4)
        cv.fill_circle(sx, sy, sr, tint, alpha=bright)

    hero_stars = [(108, 86, 2.5), (442, 74, 2.3), (656, 106, 2.1), (944, 98, 2.4), (58, 244, 2.0), (506, 186, 1.8)]
    for sx, sy, sr in hero_stars:
        cv.add_radial_glow(sx, sy, 18.0, (255, 246, 214), strength=0.45, power=2.2)
        cv.fill_circle(sx, sy, sr, (255, 252, 236), alpha=0.95)
        sp = sr * 4.8
        cv.stroke_ribbon([(sx - sp, sy), (sx, sy), (sx + sp, sy)], 0.15, (255, 248, 224), alpha=0.72,
                         width_fn=lambda t, s=sr: (1.0 - abs(t - 0.5) * 2.0) * (s * 0.48), cap_start=False, cap_end=False)
        cv.stroke_ribbon([(sx, sy - sp), (sx, sy), (sx, sy + sp)], 0.15, (255, 248, 224), alpha=0.72,
                         width_fn=lambda t, s=sr: (1.0 - abs(t - 0.5) * 2.0) * (s * 0.48), cap_start=False, cap_end=False)

    # Distant misty coastal headlands
    cv.fill_polygon([(0, HORIZON_Y + 4), (0, HORIZON_Y - 22), (76, HORIZON_Y - 34), (168, HORIZON_Y - 16), (252, HORIZON_Y - 5), (328, HORIZON_Y + 4)], (18, 30, 56), alpha=0.88)
    cv.fill_polygon([(888, HORIZON_Y + 4), (944, HORIZON_Y - 16), (996, HORIZON_Y - 26), (1024, HORIZON_Y - 18), (1024, HORIZON_Y + 4)], (20, 32, 58), alpha=0.82)

    # Deep velvet night sea with sweeping curved wave shading
    c_sea_top = (20.0, 44.0, 84.0)
    c_sea_mid = (12.0, 30.0, 64.0)
    c_sea_bot = (5.0, 13.0, 32.0)
    for py in range(horizon_py, h):
        ly = (py + 0.5) * inv_ss
        t = (ly - HORIZON_Y) / (OUT_H - HORIZON_Y)
        if t < 0.42:
            r, g, b = lerp_rgb(c_sea_top, c_sea_mid, t / 0.42)
        else:
            r, g, b = lerp_rgb(c_sea_mid, c_sea_bot, (t - 0.42) / 0.58)
        swell = math.sin(ly * 0.12 + t * t * 13.0) * 4.2 + math.cos(ly * 0.055) * 2.0
        rb = clamp_byte(r + swell * 0.6)
        gb = clamp_byte(g + swell * 0.9)
        bb = clamp_byte(b + swell * 1.45)
        start = py * w * 3
        buf[start:start + w * 3] = bytes((rb, gb, bb)) * w

    # Subtle curved ocean swells across the whole sea (painterly horizontal strokes)
    for i in range(62):
        t = (i / 61.0) ** 1.38
        wy = HORIZON_Y + 10 + t * 468.0
        wx = rng.uniform(-40, 1064)
        hw = lerp(22, 118, t) * rng.uniform(0.65, 1.35)
        arch = lerp(1.5, 5.5, t)
        pts = bezier_quad((wx - hw, wy), (wx, wy - arch), (wx + hw, wy), steps=10)
        col = lerp_rgb((42, 74, 122), (22, 46, 86), t)
        cv.stroke_ribbon(pts, lerp(0.5, 1.4, t), col, alpha=0.34,
                         width_fn=lambda u, t=t: (1.0 - abs(u - 0.5) * 1.9) * lerp(0.9, 2.5, t),
                         cap_start=False, cap_end=False)

    # Soft silvery moon shimmer far on the right horizon water
    for i in range(22):
        wy = HORIZON_Y + 8 + i * 7.8
        spread = 14 + i * 2.3
        wx = mx + math.sin(i * 1.9) * 10.0
        pts = bezier_quad((wx - spread, wy), (wx, wy - 1.4), (wx + spread, wy), steps=8)
        cv.stroke_ribbon(pts, 1.1, (186, 206, 228), alpha=lerp(0.28, 0.05, i / 22.0),
                         width_fn=lambda u: max(0.2, (1.0 - abs(u - 0.5) * 2.0) * 1.8))


def draw_lamp_beam_and_water_glow(cv):
    """Massive, lush, warm buttery-gold volumetric beam aimed SQUARELY down onto both sleepy boats!"""
    # Soft ambient warm haze radiating around the tiny lantern (left side wash)
    cv.add_radial_glow(LAMP_X, LAMP_Y, 260.0, (255, 206, 108), strength=0.22, power=2.2)

    # Wide atmospheric outer beam cone covering BOTH boats generously
    # Use full-side polygon so ONLY the smooth angular falloff defines edges (zero clip lines!)
    outer_poly = [
        (LAMP_X - 18, 120),
        (1024, 120),
        (1024, 1024),
        (LAMP_X - 18, 1024),
    ]
    def outer_sh(lx, ly):
        dx = lx - LAMP_X
        dy = ly - LAMP_Y
        if dx < -8:
            return (0, 0, 0, 0.0)
        dist = math.hypot(dx, dy)
        ang = math.atan2(dy, max(dx, 1.0))
        center_ang = 0.56
        spread = 0.56
        diff = abs(ang - center_ang)
        if diff >= spread:
            return (0, 0, 0, 0.0)
        edge = ((1.0 - diff / spread) ** 1.65)
        falloff = clamp(1.0 - dist / 860.0) ** 0.55
        shaft = 0.91 + 0.09 * math.sin((ang - center_ang) * 20.0)
        a = edge * falloff * shaft * 0.58
        c = lerp_rgb((255, 244, 188), (248, 178, 66), clamp(dist / 620.0))
        return (c[0], c[1], c[2], a)

    cv.fill_polygon(outer_poly, (255, 224, 128), shader=outer_sh, mode="screen")

    # Concentrated warm golden inner core sweeping right across both boats (unclipped bbox)
    inner_poly = [
        (LAMP_X - 6, 220),
        (1024, 220),
        (1024, 980),
        (LAMP_X - 6, 980),
    ]
    def inner_sh(lx, ly):
        dx = lx - LAMP_X
        dy = ly - LAMP_Y
        if dx < 0:
            return (0, 0, 0, 0.0)
        dist = math.hypot(dx, dy)
        ang = math.atan2(dy, max(dx, 1.0))
        center_ang = 0.62
        spread = 0.34
        diff = abs(ang - center_ang)
        if diff >= spread:
            return (0, 0, 0, 0.0)
        edge = (1.0 - diff / spread) ** 1.85
        falloff = clamp(1.0 - dist / 760.0) ** 0.72
        a = edge * falloff * 0.44
        return (255, 238, 162, a)

    cv.fill_polygon(inner_poly, (255, 238, 162), shader=inner_sh, mode="add")

    # Warm golden reflection pool bathing the sea directly under both sleepy boats
    def pool_sh(ux, uy, lx, ly):
        d = math.sqrt(ux * ux + uy * uy)
        wave = 0.55 + 0.45 * math.sin(ly * 0.34 + math.sin(lx * 0.045) * 1.8)
        fade = clamp(1.0 - d) ** 1.6
        return (255, 206, 94, fade * wave * 0.42)

    cv.fill_ellipse(836, 680, 245, 130, (255, 206, 94), shader=pool_sh, mode="add")

    # Painterly golden wave highlights shimmering toward the boats
    rng = random.Random(101)
    for i in range(48):
        t = i / 47.0
        wy = 552 + (t ** 1.2) * 280.0
        wx = lerp(700, 990, rng.random())
        dist_c = abs(wx - 838.0) / 215.0
        if dist_c > 1.0:
            continue
        hw = lerp(12, 46, t) * rng.uniform(0.65, 1.35)
        pts = bezier_quad((wx - hw, wy), (wx, wy - 2.2), (wx + hw, wy), steps=8)
        alp = (1.0 - dist_c) ** 1.2 * rng.uniform(0.28, 0.72)
        col = lerp_rgb((255, 236, 152), (248, 184, 72), rng.random() * 0.65)
        cv.stroke_ribbon(pts, 1.0, col, alpha=alp,
                         width_fn=lambda u, t=t: max(0.3, (1.0 - abs(u - 0.5) * 2.0) * lerp(1.4, 2.8, t)))


def draw_sleepy_boat(cv, cx, cy, scale=1.0, tilt=0.0, quilt_main=(246, 234, 206), quilt_stripe=(116, 156, 186), facing=1.0):
    """Draw a charming wooden boat tucked snugly under a horizontal draped canvas sail-blanket,
    with a visibly drooping mast, tiny brass finial, glowing cabin porthole, and warm golden rim light."""
    ct = math.cos(tilt)
    st = math.sin(tilt)

    def xf(x, y):
        sx = x * scale * facing
        sy = y * scale
        return (cx + sx * ct - sy * st, cy + sx * st + sy * ct)

    # Cozy soft dark contact shadow + warm golden water bounce right below hull
    cv.fill_ellipse(cx, cy + 32 * scale, 84 * scale, 15 * scale, (10, 18, 36), alpha=0.55)
    cv.add_radial_glow(cx - 12 * scale, cy + 40 * scale, 64 * scale, (255, 198, 86), strength=0.32, power=2.0, rx_scale=1.3, ry_scale=0.6)

    # Softly curved, SLEEPY drooping wooden mast nodding forward over the hull!
    mast = bezier_cubic(xf(18, -6), xf(14, -52), xf(28, -94), xf(64, -92), steps=24)
    cv.stroke_ribbon(mast, 4.6 * scale, (92, 58, 38), hw_end=2.6 * scale)
    # Warm rim along top edge of mast facing lantern
    mast_hl = bezier_cubic(xf(16, -8), xf(12, -53), xf(27, -95), xf(62, -93), steps=20)
    cv.stroke_ribbon(mast_hl, 1.3 * scale, (242, 198, 122), hw_end=0.8 * scale, alpha=0.72)
    # Brass ball finial + sleepy limp pennant hanging straight down
    tip = mast[-1]
    cv.fill_circle(tip[0], tip[1], 5.2 * scale, (238, 190, 86))
    cv.fill_circle(tip[0] - 1.5 * scale, tip[1] - 1.5 * scale, 2.0 * scale, (255, 242, 192))
    pennant = [
        (tip[0], tip[1] + 2 * scale),
        (tip[0] + 10 * scale * facing, tip[1] + 24 * scale),
        (tip[0] + 1 * scale * facing, tip[1] + 19 * scale),
        (tip[0] - 4 * scale * facing, tip[1] + 26 * scale),
    ]
    cv.fill_polygon(pennant, (224, 112, 88))

    # Slender wooden hull: long graceful nautical silhouette
    hull = (
        bezier_quad(xf(-86, -12), xf(-74, 24), xf(-32, 30), steps=14)
        + bezier_quad(xf(-32, 30), xf(24, 34), xf(64, 26), steps=14)
        + bezier_quad(xf(64, 26), xf(88, 16), xf(94, -14), steps=12)
        + bezier_quad(xf(94, -14), xf(8, -2), xf(-86, -12), steps=16)
    )
    def hull_sh(lx, ly):
        t = clamp((ly - (cy - 14 * scale)) / (46 * scale))
        c = lerp_rgb((176, 102, 54), (72, 38, 24), t)
        # Strong warm golden lamplight hitting the left/top facing the lighthouse!
        lamp = smoothstep(cx + 60 * scale, cx - 72 * scale, lx) * smoothstep(cy + 30 * scale, cy - 16 * scale, ly)
        return (c[0] + lamp * 46, c[1] + lamp * 34, c[2] + lamp * 6, 1.0)
    cv.fill_polygon(hull, (132, 72, 38), shader=hull_sh)

    # Plank seams & warm cream painted gunwale stripe
    seam = bezier_quad(xf(-74, 10), xf(6, 17), xf(82, 5), steps=18)
    cv.stroke_ribbon(seam, 1.4 * scale, (62, 32, 20), alpha=0.65)
    rail = bezier_quad(xf(-88, -12), xf(6, -1), xf(96, -14), steps=22)
    cv.stroke_ribbon(rail, 3.6 * scale, (246, 218, 164))

    # Tiny coiled warm rope "pillow" peeking at the prow head end of the bed!
    px_p, py_p = xf(-56, -10)
    cv.fill_ellipse(px_p, py_p, 16 * scale, 10 * scale, (248, 238, 216), angle=-0.22 * facing)
    cv.stroke_ribbon(bezier_quad(xf(-68, -12), xf(-56, -4), xf(-44, -10), steps=10), 1.4 * scale, (198, 178, 146), alpha=0.7)

    # COZY DRAPED BLANKET-LIKE SAIL tucked horizontally across the whole boat like a duvet!
    blanket = (
        bezier_cubic(xf(-52, -4), xf(-26, -34), xf(14, -22), xf(48, -32), steps=18)
        + bezier_cubic(xf(48, -32), xf(70, -34), xf(82, -10), xf(76, 8), steps=12)
        + bezier_quad(xf(76, 8), xf(16, 16), xf(-54, 10), steps=18)
        + bezier_quad(xf(-54, 10), xf(-60, 4), xf(-52, -4), steps=8)
    )
    def blanket_sh(lx, ly):
        nx = (lx - (cx - 60 * scale)) / (140 * scale)
        ny = (ly - (cy - 34 * scale)) / (52 * scale)
        # Soft horizontal quilt wave & subtle stitched plaid/stripes
        fold = math.sin(nx * 16.0 - ny * 5.0) * 9.0
        stripe = math.sin((nx * 5.5 + ny * 0.4) * math.pi)
        base = quilt_main if stripe > -0.22 else quilt_stripe
        lamp = smoothstep(1.0, 0.05, nx * 0.65 + ny * 0.45)
        r = base[0] + lamp * 38 + fold - (1.0 - lamp) * 28
        g = base[1] + lamp * 26 + fold - (1.0 - lamp) * 24
        b = base[2] + lamp * 6 + fold - (1.0 - lamp) * 16
        return (r, g, b, 1.0)
    cv.fill_polygon(blanket, quilt_main, shader=blanket_sh)

    # Cozy folded white sheet cuff turned back right at the pillow end (unmistakably "tucked into bed"!)
    cuff = (
        bezier_quad(xf(-54, -4), xf(-32, -26), xf(-10, -20), steps=12)
        + bezier_quad(xf(-10, -20), xf(-12, -2), xf(-26, 8), steps=8)
        + bezier_quad(xf(-26, 8), xf(-44, 10), xf(-54, -4), steps=8)
    )
    def cuff_sh(lx, ly):
        t = clamp((ly - (cy - 26 * scale)) / (36 * scale))
        c = lerp_rgb((255, 250, 236), (218, 210, 198), t)
        return (c[0], c[1], c[2], 1.0)
    cv.fill_polygon(cuff, (254, 248, 234), shader=cuff_sh)
    cv.stroke_ribbon(bezier_quad(xf(-26, 8), xf(-12, -2), xf(-10, -20), steps=10), 1.4 * scale, (194, 182, 162), alpha=0.7)

    # Tiny cozy warm glowing cabin porthole tucked cleanly inside the wooden hull!
    ph = xf(-22, 18)
    cv.add_radial_glow(ph[0], ph[1], 16 * scale, (255, 218, 118), strength=0.45, power=1.8)
    cv.fill_circle(ph[0], ph[1], 5.6 * scale, (176, 122, 52))
    cv.fill_circle(ph[0], ph[1], 3.9 * scale, (255, 240, 162))

    # Gentle water ripple hugging the hull waterline
    for off, hw in ((-58, 22), (-10, 26), (40, 24)):
        rp = xf(off, 29)
        pts = bezier_quad((rp[0] - hw * scale, rp[1]), (rp[0], rp[1] + 2.2 * scale), (rp[0] + hw * scale, rp[1]), steps=8)
        cv.stroke_ribbon(pts, 1.3 * scale, (252, 234, 186), alpha=0.62,
                         width_fn=lambda u, s=scale: max(0.3, (1.0 - abs(u - 0.5) * 2.0) * 2.2 * s))


def draw_tiny_lighthouse(cv):
    """Charming, hilariously tiny red-and-cream banded lighthouse barely reaching the penguin's hat."""
    bx = LH_X
    base_y = 774.0
    top_y = 456.0
    bot_hw = 82.0
    top_hw = 48.0

    # Stone foundation plinth + miniature front step
    plinth = [
        (bx - bot_hw - 16, base_y + 22),
        (bx - bot_hw - 10, base_y - 10),
        (bx + bot_hw + 10, base_y - 10),
        (bx + bot_hw + 16, base_y + 22),
    ]
    def plinth_sh(lx, ly):
        u = clamp((lx - (bx - bot_hw)) / (2 * bot_hw))
        c = lerp_rgb((46, 56, 78), (118, 112, 122), u)
        return (c[0], c[1], c[2], 1.0)
    cv.fill_polygon(plinth, (72, 78, 98), shader=plinth_sh)

    # Tapered masonry tower with cylindrical shading & curved red/cream stripes
    tower = [
        (bx - bot_hw, base_y - 8),
        (bx - top_hw, top_y),
        (bx + top_hw, top_y),
        (bx + bot_hw, base_y - 8),
    ]
    def tower_sh(lx, ly):
        v = clamp((ly - top_y) / (base_y - 8 - top_y))
        hw = lerp(top_hw, bot_hw, v)
        u = clamp((lx - (bx - hw)) / (2 * hw))
        band_pos = v * 4.5 + (1.0 - (u - 0.5) * (u - 0.5) * 4.0) * 0.09
        is_red = (int(band_pos) % 2 == 0)
        if is_red:
            lit = (228.0, 68.0, 56.0)
            mid = (182.0, 44.0, 44.0)
            dark = (88.0, 22.0, 32.0)
        else:
            lit = (254.0, 244, 218.0)
            mid = (212.0, 206.0, 198.0)
            dark = (114.0, 124, 152.0)
        if u < 0.42:
            c = lerp_rgb(dark, mid, u / 0.42)
        else:
            c = lerp_rgb(mid, lit, (u - 0.42) / 0.58)
        # Warm glow spilling downward right beneath the gallery
        under_glow = smoothstep(0.24, 0.0, v) * 38.0
        # Soft gouache stone texture
        tex = (fbm(lx * 0.075, ly * 0.075, octaves=2) - 0.5) * 14.0
        return (c[0] + under_glow + tex, c[1] + under_glow * 0.78 + tex, c[2] + under_glow * 0.30 + tex, 1.0)

    cv.fill_polygon(tower, (218, 64, 54), shader=tower_sh)

    # Cozy tiny arched wooden door + stone doorstep
    dx, dy = bx + 2, base_y - 44
    cv.fill_circle(dx, dy - 16, 22, (52, 32, 26))
    cv.fill_polygon([(dx - 22, dy - 16), (dx + 22, dy - 16), (dx + 22, dy + 36), (dx - 22, dy + 36)], (52, 32, 26))
    cv.fill_circle(dx, dy - 16, 17, (118, 68, 42))
    cv.fill_polygon([(dx - 17, dy - 16), (dx + 17, dy - 16), (dx + 17, dy + 36), (dx - 17, dy + 36)], (104, 58, 36))
    cv.fill_circle(dx, dy - 10, 6.8, (255, 228, 134))
    cv.add_radial_glow(dx, dy - 10, 26, (255, 198, 86), strength=0.40, power=1.9)
    cv.fill_circle(dx + 10, dy + 10, 2.8, (238, 194, 86))
    # Tiny stone step
    cv.fill_polygon([(dx - 28, base_y - 6), (dx + 28, base_y - 6), (dx + 32, base_y + 4), (dx - 32, base_y + 4)], (146, 138, 134))

    # Cozy warm glowing cottage window mid-tower spilling amber light
    wx, wy = bx + 10, 578.0
    cv.add_radial_glow(wx, wy, 56, (255, 198, 88), strength=0.50, power=2.0)
    cv.fill_polygon([(wx - 18, wy - 20), (wx + 18, wy - 20), (wx + 18, wy + 22), (wx - 18, wy + 22)], (44, 34, 42))
    cv.fill_polygon([(wx - 13, wy - 15), (wx + 13, wy - 15), (wx + 13, wy + 17), (wx - 13, wy + 17)], (255, 224, 118))
    cv.fill_ellipse(wx, wy - 6, 8, 9, (255, 248, 206), alpha=0.85)
    cv.stroke_capsule(wx - 13, wy + 1, wx + 13, wy + 1, 1.8, 1.8, (64, 44, 38))
    cv.stroke_capsule(wx, wy - 15, wx, wy + 17, 1.8, 1.8, (64, 44, 38))
    cv.stroke_capsule(wx - 22, wy + 22, wx + 22, wy + 22, 4.2, 4.2, (232, 218, 198))

    # Gallery deck overhanging top of tower
    gal_y = top_y - 4
    cv.fill_ellipse(bx, gal_y + 11, 66, 13, (30, 36, 54))
    cv.fill_ellipse(bx, gal_y + 2, 68, 11, (68, 76, 98))
    cv.stroke_capsule(bx - 66, gal_y - 2, bx + 66, gal_y - 2, 2.8, 2.8, (132, 140, 160))

    # Miniature iron railings around gallery
    rail_top = gal_y - 26
    for rx_off in (-58, -36, -14, 14, 36, 58):
        cv.stroke_capsule(bx + rx_off, gal_y - 2, bx + rx_off, rail_top, 2.2, 2.2, (34, 40, 58))
    cv.stroke_capsule(bx - 60, rail_top, bx + 60, rail_top, 2.8, 2.8, (56, 66, 88))

    # Glowing glass lantern room (Fresnel ribs!)
    lan_h = 72.0
    lan_y0 = gal_y - lan_h
    lan_pts = [(bx - 41, gal_y - 2), (bx - 41, lan_y0), (bx + 41, lan_y0), (bx + 41, gal_y - 2)]
    def lantern_sh(lx, ly):
        d = math.hypot((lx - LAMP_X) / 42.0, (ly - LAMP_Y) / 36.0)
        # Subtle Fresnel lens rings
        ring = 1.0 - 0.08 * math.sin((ly - LAMP_Y) * 0.55)
        c = lerp_rgb((255, 255, 236), (255, 198, 74), clamp(d))
        return (c[0] * ring, c[1] * ring, c[2] * ring, 1.0)
    cv.fill_polygon(lan_pts, (255, 242, 178), shader=lantern_sh)

    # Glass mullions
    for sx_off in (-41, -16, 16, 41):
        cv.stroke_capsule(bx + sx_off, gal_y - 2, bx + sx_off, lan_y0, 2.6, 2.6, (56, 42, 36))
    cv.stroke_capsule(bx - 41, (gal_y + lan_y0) * 0.5, bx + 41, (gal_y + lan_y0) * 0.5, 2.0, 2.0, (124, 92, 52), alpha=0.58)

    # Bright warm lens bloom
    cv.add_radial_glow(LAMP_X, LAMP_Y, 155, (255, 224, 122), strength=0.64, power=2.0)
    cv.add_radial_glow(LAMP_X, LAMP_Y, 64, (255, 252, 224), strength=0.62, power=1.7)

    # Rounded classic red dome cupola + brass ball finial & lightning spire
    dome_pts = bezier_cubic((bx - 52, lan_y0 + 3), (bx - 48, lan_y0 - 44), (bx + 48, lan_y0 - 44), (bx + 52, lan_y0 + 3), steps=28)
    dome_pts.append((bx - 52, lan_y0 + 3))
    def dome_sh(lx, ly):
        u = clamp((lx - (bx - 52)) / 104.0)
        v = clamp((ly - (lan_y0 - 38)) / 42.0)
        c = lerp_rgb((102, 26, 36), (228, 76, 58), u)
        hl = smoothstep(0.45, 0.0, math.hypot(u - 0.68, v - 0.35)) * 48.0
        return (c[0] + hl, c[1] + hl * 0.62, c[2] + hl * 0.35, 1.0)
    cv.fill_polygon(dome_pts, (192, 48, 44), shader=dome_sh)
    cv.fill_ellipse(bx, lan_y0 + 3, 54, 8.5, (42, 48, 66))
    # Ball & spire
    cv.fill_circle(bx, lan_y0 - 38, 10.5, (226, 178, 72))
    cv.fill_circle(bx + 3, lan_y0 - 41, 4.0, (255, 240, 176))
    cv.stroke_capsule(bx, lan_y0 - 48, bx, lan_y0 - 68, 2.8, 1.2, (238, 198, 96))


def draw_rocky_islet(cv):
    """Sculptural layered coastal boulders with warm lantern light spill and organic horizontal seafoam."""
    # Back rocky shelf
    back = [
        (0, 1024),
        (0, 774),
        (76, 738),
        (192, 726),
        (338, 732),
        (468, 726),
        (618, 742),
        (686, 782),
        (706, 826),
        (648, 868),
        (540, 916),
        (420, 1024),
    ]
    def rock_sh(lx, ly):
        n = fbm(lx * 0.024, ly * 0.032, octaves=3)
        t = clamp((ly - 725) / 220.0)
        base = lerp_rgb((46, 58, 88), (15, 22, 40), t)
        # Rich warm golden light spilling from the tiny lighthouse & window across the rock crest!
        warm_spill = smoothstep(795, 728, ly) * smoothstep(260, 620, lx) * 76.0
        cool_moon = smoothstep(785, 728, ly) * smoothstep(320, 40, lx) * 24.0
        tex = (n - 0.5) * 26.0
        return (
            base[0] + warm_spill + tex,
            base[1] + warm_spill * 0.74 + cool_moon * 0.8 + tex,
            base[2] + warm_spill * 0.28 + cool_moon + tex,
            1.0,
        )
    cv.fill_polygon(back, (32, 42, 66), shader=rock_sh)

    # Soft horizontal seafoam ripples hugging the dark rocky shoreline naturally
    for fx0, fx1, fy, alp in ((650, 728, 822, 0.32), (618, 704, 846, 0.28), (578, 672, 874, 0.24), (528, 622, 906, 0.20)):
        fpts = bezier_quad((fx0, fy), ((fx0 + fx1) * 0.5, fy + 2.5), (fx1, fy), steps=12)
        cv.stroke_ribbon(fpts, 1.8, (222, 232, 238), alpha=alp,
                         width_fn=lambda u: max(0.3, (1.0 - abs(u - 0.5) * 2.0) * 3.0))

    # Foreground dark boulder slab on bottom-left grounding the composition
    fg = [
        (0, 1024),
        (0, 864),
        (110, 846),
        (246, 876),
        (378, 892),
        (492, 926),
        (562, 1024),
    ]
    def fg_sh(lx, ly):
        n = fbm(lx * 0.032, ly * 0.034, octaves=2)
        t = clamp((ly - 846) / 178.0)
        base = lerp_rgb((32, 42, 68), (10, 15, 28), t)
        rim = smoothstep(906, 848, ly) * smoothstep(140, 460, lx) * 38.0
        tex = (n - 0.5) * 20.0
        return (base[0] + rim + tex, base[1] + rim * 0.72 + tex, base[2] + rim * 0.30 + tex, 1.0)
    cv.fill_polygon(fg, (22, 30, 50), shader=fg_sh)

    # Subtle windswept coastal grass tufts beside the lighthouse plinth
    for gx, gy, h_sc in ((448, 766, 1.0), (464, 770, 0.8), (642, 776, 0.9)):
        for ang, ln in ((-0.5, 26), (-0.15, 32), (0.2, 28), (0.55, 22)):
            tip = (gx + math.sin(ang) * ln * h_sc, gy - math.cos(ang) * ln * h_sc)
            pts = bezier_quad((gx, gy), (gx + math.sin(ang) * ln * 0.35 * h_sc, gy - ln * 0.6 * h_sc), tip, steps=8)
            cv.stroke_ribbon(pts, 2.6 * h_sc, (34, 58, 56), hw_end=0.3 * h_sc)


def draw_hero_penguin(cv):
    """Big, expressive, round penguin wearing an oversized slouchy navy keeper cap
    with a crisp curved golden anchor badge, seamless mustard/teal striped scarf,
    right flipper turning the lighthouse hand-crank, left flipper cradling steaming cocoa."""
    px = 304.0
    py = 568.0

    # Soft grounding shadow on the rock crest
    cv.fill_ellipse(px + 8, 842, 146, 26, (9, 13, 26), alpha=0.58)

    # Plump webbed tangerine-amber feet
    for fx, fy, ang in ((px - 66, 822, -0.14), (px + 62, 826, 0.14)):
        def foot_sh(ux, uy, lx, ly):
            t = clamp((uy + 1.0) * 0.5)
            c = lerp_rgb((248, 162, 62), (168, 76, 26), t)
            lit = smoothstep(0.0, 0.9, ux) * 28.0
            return (c[0] + lit, c[1] + lit * 0.65, c[2] + lit * 0.2, 1.0)
        cv.fill_ellipse(fx, fy, 48, 22, (226, 128, 42), angle=ang, shader=foot_sh)
        for tx in (-18, 3, 22):
            cv.fill_circle(fx + tx, fy + 11, 9.5, (238, 146, 54), alpha=0.95)

    # Cute little tail peek on lower-left
    cv.fill_polygon([(px - 106, 738), (px - 178, 774), (px - 124, 796), (px - 80, 756)], (16, 22, 38))

    # Plump velvety body silhouette with strong warm golden rim from the lighthouse
    def body_sh(ux, uy, lx, ly):
        base = lerp_rgb((38, 48, 76), (13, 18, 34), clamp((uy + 0.6) * 0.72))
        edge_r = smoothstep(0.64, 0.99, ux) * smoothstep(0.85, -0.7, uy)
        edge_l = smoothstep(-0.76, -0.99, ux) * smoothstep(0.35, -0.8, uy)
        return (
            base[0] + edge_r * 158 + edge_l * 26,
            base[1] + edge_r * 116 + edge_l * 36,
            base[2] + edge_r * 38 + edge_l * 56,
            1.0,
        )
    cv.fill_ellipse(px, py + 64, 158, 218, (22, 28, 46), shader=body_sh)

    # Soft creamy plump belly with warm amber bounce from lantern + cool shadow on left
    def belly_sh(ux, uy, lx, ly):
        warm = smoothstep(-0.72, 0.82, ux - uy * 0.22)
        c = lerp_rgb((180, 192, 214), (252, 244, 224), warm)
        gold = smoothstep(0.35, 1.0, ux) * smoothstep(0.65, -0.85, uy)
        return (c[0] + gold * 24, c[1] + gold * 8, c[2] - gold * 36, 1.0)
    cv.fill_ellipse(px + 22, py + 84, 118, 174, (244, 236, 218), shader=belly_sh)

    # Head (slightly bigger & rounder for peak appeal)
    hx, hy = px + 14, 366.0
    def head_sh(ux, uy, lx, ly):
        base = lerp_rgb((42, 54, 84), (15, 21, 38), clamp((uy + 0.5) * 0.7))
        edge_r = smoothstep(0.58, 0.99, ux) * smoothstep(0.8, -0.6, uy)
        edge_l = smoothstep(-0.75, -0.99, ux) * smoothstep(0.4, -0.6, uy)
        return (
            base[0] + edge_r * 162 + edge_l * 24,
            base[1] + edge_r * 120 + edge_l * 34,
            base[2] + edge_r * 38 + edge_l * 54,
            1.0,
        )
    cv.fill_ellipse(hx, hy, 120, 108, (22, 28, 46), shader=head_sh)

    # Smooth unified heart/cheek face mask (no pinch seam!)
    face_poly = (
        bezier_cubic((hx + 16, hy - 38), (hx - 24, hy - 64), (hx - 78, hy - 26), (hx - 72, hy + 24), steps=16)
        + bezier_cubic((hx - 72, hy + 24), (hx - 64, hy + 72), (hx - 8, hy + 86), (hx + 24, hy + 84), steps=14)
        + bezier_cubic((hx + 24, hy + 84), (hx + 84, hy + 82), (hx + 102, hy + 30), (hx + 94, hy - 14), steps=14)
        + bezier_cubic((hx + 94, hy - 14), (hx + 84, hy - 58), (hx + 44, hy - 62), (hx + 16, hy - 38), steps=12)
    )
    def face_sh(lx, ly):
        u = clamp((lx - (hx - 74)) / 172.0)
        c = lerp_rgb((208, 216, 232), (255, 246, 224), smoothstep(0.05, 0.88, u))
        return (c[0], c[1], c[2], 1.0)
    cv.fill_polygon(face_poly, (248, 240, 224), shader=face_sh)

    # Cozy rosy cheeks
    cv.fill_ellipse(hx - 34, hy + 30, 18, 10.5, (244, 146, 126), alpha=0.40)
    cv.fill_ellipse(hx + 66, hy + 28, 18, 10.5, (244, 146, 126), alpha=0.44)

    # Expressive HALF-ASLEEP BUT DETERMINED eyes gazing proudly right toward the lamp & boats!
    for ex, ey, tilt in ((hx - 14, hy + 4, 0.24), (hx + 48, hy + 2, -0.24)):
        cv.fill_ellipse(ex, ey, 23, 22, (252, 248, 238))
        cv.fill_ellipse(ex + 6, ey + 3, 11.5, 12.5, (18, 22, 34))
        cv.fill_circle(ex + 9.5, ey - 1, 4.2, (255, 252, 236))
        # Heavy drooping upper eyelid
        def lid_sh(ux, uy, lx, ly, tilt=tilt):
            if uy > 0.10 + ux * tilt * 0.45:
                return (0, 0, 0, 0.0)
            c = lerp_rgb((24, 32, 52), (48, 60, 88), clamp(-uy))
            return (c[0], c[1], c[2], 1.0)
        cv.fill_ellipse(ex, ey - 2, 25, 23, (28, 36, 58), shader=lid_sh)
        cv.stroke_capsule(ex - 22, ey - 1 - tilt * 10.5, ex + 22, ey - 1 + tilt * 10.5, 3.2, 3.2, (12, 16, 28))
        # Cute sleepy under-eye puff
        pts_bag = bezier_quad((ex - 15, ey + 20), (ex, ey + 24), (ex + 15, ey + 19), steps=10)
        cv.stroke_ribbon(pts_bag, 1.5, (152, 150, 172), alpha=0.58)

    # Warm tangerine beak facing slightly right
    beak = [(hx + 0, hy + 18), (hx + 58, hy + 30), (hx + 24, hy + 55), (hx - 6, hy + 38)]
    def beak_sh(lx, ly):
        t = clamp((ly - (hy + 18)) / 36.0)
        c = lerp_rgb((254, 176, 62), (206, 98, 32), t)
        return (c[0], c[1], c[2], 1.0)
    cv.fill_polygon(beak, (242, 144, 48), shader=beak_sh)
    cv.stroke_capsule(hx + 0, hy + 33, hx + 50, hy + 32, 1.8, 1.4, (138, 60, 22), alpha=0.82)

    # OVERSIZED slouchy navy-blue maritime KEEPER CAP (zero Christmas!)
    ccx, ccy = hx - 4, hy - 88
    ctilt = -0.10
    # Subtle soft visor shadow on forehead
    cv.fill_ellipse(ccx + 12, ccy + 58, 108, 18, (18, 24, 44), alpha=0.28, angle=ctilt)

    def crown_sh(ux, uy, lx, ly):
        lit = smoothstep(-0.78, 0.9, ux - uy * 0.35)
        c = lerp_rgb((16, 26, 50), (58, 82, 130), lit)
        gold_rim = smoothstep(0.52, 0.98, ux) * 62.0
        return (c[0] + gold_rim, c[1] + gold_rim * 0.74, c[2] + gold_rim * 0.22, 1.0)
    cv.fill_ellipse(ccx, ccy - 18, 138, 46, (28, 42, 74), angle=ctilt, shader=crown_sh)
    cv.fill_ellipse(ccx + 4, ccy + 16, 112, 31, (19, 31, 56), angle=ctilt)
    # Crisp brass band strap
    strap = bezier_quad((ccx - 98, ccy + 21), (ccx + 6, ccy + 4), (ccx + 108, ccy + 6), steps=20)
    cv.stroke_ribbon(strap, 5.4, (228, 184, 80))

    # Crisp brass maritime ANCHOR badge (curved U-flukes + ring, unmistakably nautical!)
    ax, ay = ccx + 18, ccy - 12
    cv.fill_circle(ax, ay + 2, 16.0, (216, 172, 68))
    cv.fill_circle(ax, ay + 2, 12.2, (24, 38, 68))
    # Anchor curved flukes (smile U-shape at bottom)
    fluke = bezier_quad((ax - 7.5, ay + 4.0), (ax, ay + 12.5), (ax + 7.5, ay + 4.0), steps=12)
    cv.stroke_ribbon(fluke, 1.6, (250, 218, 124))
    # Center vertical shank & tiny top ring (NO horizontal cross near middle!)
    cv.stroke_capsule(ax, ay - 4.5, ax, ay + 9.0, 1.6, 1.6, (250, 218, 124))
    cv.fill_circle(ax, ay - 6.8, 2.8, (250, 218, 124))
    cv.fill_circle(ax, ay - 6.8, 1.3, (24, 38, 68))

    # Glossy wide visor curving proudly down over the penguin's determined brow
    visor = (
        bezier_quad((ccx - 96, ccy + 34), (ccx + 14, ccy + 13), (ccx + 118, ccy + 12), steps=18)
        + bezier_quad((ccx + 118, ccy + 12), (ccx + 136, ccy + 28), (ccx + 28, ccy + 52), steps=14)
        + bezier_quad((ccx + 28, ccy + 52), (ccx - 76, ccy + 56), (ccx - 96, ccy + 34), steps=14)
    )
    def visor_sh(lx, ly):
        t = clamp((lx - (ccx - 96)) / 218.0)
        c = lerp_rgb((12, 16, 30), (38, 54, 86), t)
        gloss = smoothstep(0.55, 0.92, math.sin(t * math.pi)) * 32.0
        return (c[0] + gloss, c[1] + gloss, c[2] + gloss + 8, 1.0)
    cv.fill_polygon(visor, (18, 24, 42), shader=visor_sh)
    cv.stroke_ribbon(bezier_quad((ccx - 72, ccy + 49), (ccx + 28, ccy + 50), (ccx + 120, ccy + 24), steps=16), 1.4, (196, 174, 128), alpha=0.55)

    # SEAMLESS MUSTARD-GOLD & DEEP TEAL-BLUE STRIPED SCARF (ribbon polygon -> zero capsule seams!)
    # Fluttering tail blowing left in the night breeze
    tail_pts = bezier_cubic((px - 68, 476), (px - 150, 492), (px - 196, 544), (px - 246, 524), steps=28)
    def tail_sh(lx, ly):
        # Diagonal stripes using projection along tail direction
        proj = (px - 68 - lx) * 0.85 + (ly - 476) * 0.35
        band = int(proj / 24.0)
        c = (238, 180, 56) if (band % 2 == 0) else (26, 108, 124)
        # Soft shaded fabric fold highlight
        shade = 0.82 + 0.24 * math.sin((ly - 470) * 0.14)
        return (c[0] * shade, c[1] * shade, c[2] * shade, 1.0)
    cv.stroke_ribbon(tail_pts, 21.0, (238, 180, 56), hw_end=18.0, shader=tail_sh)
    # Cozy fringes on tail end
    tx, ty = tail_pts[-1]
    for fy_off in (-13, -6, 1, 8, 15):
        cv.stroke_capsule(tx - 2, ty + fy_off, tx - 21, ty + fy_off + 5, 2.4, 1.8, (238, 180, 56))

    # Scarf collar wrapped warmly around penguin neck with crisp bold diagonal stripes!
    collar_pts = bezier_quad((px - 104, 456), (px + 14, 502), (px + 122, 446), steps=30)
    def collar_sh(lx, ly):
        proj = (lx - (px - 104)) * 0.92 + (ly - 456) * 0.45
        band = int(proj / 26.0)
        c = (242, 182, 58) if (band % 2 == 0) else (26, 108, 124)
        # Warm right lighthouse highlight across scarf
        warm = smoothstep(px - 60, px + 115, lx) * 32.0
        vshade = 1.0 - smoothstep(450, 515, ly) * 0.22
        return (c[0] * vshade + warm, c[1] * vshade + warm * 0.72, c[2] * vshade + warm * 0.18, 1.0)
    cv.stroke_ribbon(collar_pts, 22.0, (242, 182, 58), hw_end=21.0, shader=collar_sh)

    # Clear mechanical BRASS HAND-CRANK mounted on the tiny lighthouse gallery!
    hub = (516.0, 424.0)
    grip = (488.0, 468.0)
    # Small brass collar gear on gallery rail
    cv.fill_circle(hub[0], hub[1], 12.0, (186, 142, 58))
    cv.fill_circle(hub[0], hub[1], 7.0, (242, 206, 104))
    cv.fill_circle(hub[0], hub[1], 3.2, (74, 52, 28))
    # Brass arm & warm wooden handle
    cv.stroke_capsule(hub[0], hub[1], grip[0], grip[1], 5.5, 4.8, (230, 186, 82))
    cv.stroke_capsule(grip[0], grip[1], grip[0] - 24, grip[1] - 4, 6.8, 6.8, (164, 94, 44))
    cv.fill_circle(grip[0] - 24, grip[1] - 4, 6.2, (206, 128, 66))

    # RIGHT FLIPPER (viewer's right) as a sleek seamless ribbon gripping the crank handle!
    rf_pts = bezier_cubic((px + 108, 536), (px + 158, 516), (px + 178, 488), (grip[0] - 12, grip[1] + 2), steps=24)
    def rflip_sh(lx, ly):
        t = clamp((lx - (px + 95)) / 100.0)
        base = lerp_rgb((22, 30, 50), (40, 52, 82), clamp(1.0 - (ly - 462) / 90.0))
        # Luminous warm golden top rim from the lighthouse lantern right above!
        warm = smoothstep(0.25, 0.98, t) * 92.0
        return (base[0] + warm, base[1] + warm * 0.72, base[2] + warm * 0.24, 1.0)
    cv.stroke_ribbon(rf_pts, 28.0, (26, 36, 58), hw_end=18.0, shader=rflip_sh)

    # LEFT FLIPPER (viewer's left) cradling the steaming cocoa mug!
    mug_x, mug_y = 158.0, 594.0
    lf_pts = bezier_cubic((px - 104, 538), (px - 150, 566), (px - 148, 616), (mug_x + 14, mug_y + 12), steps=24)
    def lflip_sh(lx, ly):
        base = lerp_rgb((18, 26, 44), (36, 48, 76), clamp((mug_x + 120 - lx) / 140.0))
        return (base[0], base[1], base[2], 1.0)
    cv.stroke_ribbon(lf_pts, 28.0, (22, 30, 48), hw_end=18.0, shader=lflip_sh)

    # Chunky cozy stoneware COCOA MUG with rounded C-handle & glowing steam!
    cv.add_radial_glow(mug_x, mug_y - 16, 58, (255, 224, 168), strength=0.22, power=2.0)
    # Rounded C-handle
    h_pts = bezier_cubic((mug_x - 28, mug_y - 13), (mug_x - 54, mug_y - 12), (mug_x - 54, mug_y + 20), (mug_x - 26, mug_y + 20), steps=18)
    cv.stroke_ribbon(h_pts, 5.2, (238, 226, 206))
    # Mug body (warm speckled cream & terracotta band)
    mug = [(mug_x - 31, mug_y - 22), (mug_x + 31, mug_y - 22), (mug_x + 26, mug_y + 32), (mug_x - 26, mug_y + 32)]
    def mug_sh(lx, ly):
        u = clamp((lx - (mug_x - 31)) / 62.0)
        v = clamp((ly - (mug_y - 22)) / 54.0)
        is_band = (0.32 < v < 0.72)
        cl = (162, 68, 48) if is_band else (182, 178, 176)
        cr = (234, 126, 82) if is_band else (254, 246, 228)
        c = lerp_rgb(cl, cr, u)
        return (c[0], c[1], c[2], 1.0)
    cv.fill_polygon(mug, (244, 234, 214), shader=mug_sh)
    # Dark hot cocoa + rim + two bobbing marshmallows
    cv.fill_ellipse(mug_x, mug_y - 22, 31, 9.8, (240, 228, 208))
    cv.fill_ellipse(mug_x, mug_y - 22, 24.5, 6.8, (88, 44, 26))
    cv.fill_circle(mug_x - 7, mug_y - 23, 4.8, (254, 248, 236))
    cv.fill_circle(mug_x + 8, mug_y - 21, 4.2, (250, 242, 228))
    # Penguin flipper thumb gently resting on mug front rim
    cv.fill_ellipse(mug_x + 24, mug_y + 10, 12, 18, (24, 34, 54), angle=0.35)

    # Curling luminous steam wisps lit warmly from the lantern
    for sx_off, phase, alp, h_len in ((-11, 0.2, 0.56, 78.0), (2, 1.9, 0.64, 92.0), (15, 3.6, 0.42, 66.0)):
        spts = []
        for i in range(20):
            t = i / 19.0
            sx = mug_x + sx_off + math.sin(t * 5.0 + phase) * (8.0 + t * 9.0) - t * 12.0
            sy = mug_y - 30 - t * h_len
            spts.append((sx, sy))
        cv.stroke_ribbon(spts, 3.6, (252, 244, 224), alpha=alp,
                         width_fn=lambda u: max(0.5, (1.0 - u * 0.85) * (2.5 + math.sin(u * 4.0) * 1.4)))


def render_scene():
    cv = Canvas(W, H, ss=SS)
    draw_sky_and_sea(cv)
    draw_lamp_beam_and_water_glow(cv)
    # Two adorable sleepy wooden boats bathed SQUARELY inside the golden beam!
    draw_sleepy_boat(cv, 766, 616, scale=0.90, tilt=-0.04, quilt_main=(248, 236, 208), quilt_stripe=(116, 158, 188), facing=1.0)
    draw_sleepy_boat(cv, 904, 712, scale=1.14, tilt=0.04, quilt_main=(244, 230, 198), quilt_stripe=(116, 162, 144), facing=1.0)
    draw_rocky_islet(cv)
    draw_tiny_lighthouse(cv)
    draw_hero_penguin(cv)
    # Delicate final golden lens bloom tying penguin cap, crank, and tiny lamp together
    cv.add_radial_glow(LAMP_X, LAMP_Y, 108, (255, 228, 144), strength=0.22, power=2.2)
    cv.apply_vignette(strength=0.28)
    return cv.downsample(OUT_W, OUT_H)


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    rgb = render_scene()
    png = encode_png(rgb, OUT_W, OUT_H)
    with open(out_path, "wb") as f:
        f.write(png)


if __name__ == "__main__":
    main()
