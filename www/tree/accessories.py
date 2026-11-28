"""Accessories drawn by code, anchored to the tree's own branches (ECO-06..08)."""
from __future__ import annotations

import math
import random

from .lsystem import BASE_X, GROUND_Y

SKY = ["butterflies", "fireflies"]
BRANCH_BEHIND = ["swing"]
BRANCH_FRONT = ["fairy_lights", "lanterns", "birdhouse", "owl", "robin", "hat"]
GROUND = ["mushrooms", "squirrel", "hedgehog"]


def acorn(p, x, y, s):
    p.oval(x, y + s * 0.25, s * 0.75, s, "#a0642d", "#6b4220", 1)
    p.oval(x, y - s * 0.55, s * 0.95, s * 0.45, "#6b4a2b")
    p.line(x, y - s * 0.95, x + s * 0.2, y - s * 1.4, max(1.0, s * 0.18), "#4a3020")


def _limbs(geom, side=None):
    limbs = sorted(geom.limbs, key=lambda s: s.path)
    if side == "left":
        limbs = [l for l in limbs if l.angle < -0.15] or limbs
    elif side == "right":
        limbs = [l for l in limbs if l.angle > 0.15] or limbs
    return limbs


def _pt(seg, t):
    return seg.x1 + (seg.x2 - seg.x1) * t, seg.y1 + (seg.y2 - seg.y1) * t


def _trunk(geom):
    return next((s for s in geom.segments if s.depth == 0), None)


def draw(item, p, geom, scene, t=0.0):
    fn = globals().get(f"_draw_{item}")
    if fn:
        fn(p, geom, scene, t)


def _draw_birdhouse(p, geom, scene, t):
    tr = _trunk(geom)
    s = max(0.6, geom.scale)
    if tr is None or geom.age < 1.5:
        x, y = BASE_X + 70, GROUND_Y - 10
        p.line(x, GROUND_Y, x, y - 30, 5, "#6b4a2b")
        cx, cy = x, y - 44
    else:
        cx, cy = _pt(tr, 0.62)
        cx += tr.width * 0.5 + 16 * s
    w, h = 22 * s, 24 * s
    p.rect(cx - w, cy - h, cx + w, cy + h, "#c98b4e", "#7a4a22")
    p.polygon([(cx - w - 6 * s, cy - h), (cx, cy - h - 20 * s), (cx + w + 6 * s, cy - h)], "#a33b2b", "#6e2318")
    p.oval(cx, cy - 2 * s, 7 * s, 7 * s, "#3b2414")
    p.line(cx, cy + 10 * s, cx, cy + 16 * s, 2, "#7a4a22")


def _draw_swing(p, geom, scene, t):
    limbs = [l for l in _limbs(geom, "right") if l.depth == 1] or _limbs(geom)
    if not limbs:
        return
    l = limbs[0]
    ax, ay = _pt(l, 0.6)
    bx, by = _pt(l, 0.85)
    seat_y = min(GROUND_Y - 40, max(ay, by) + 160 * geom.scale)
    sway = math.sin(t * 2) * 6
    p.line(ax, ay, ax + sway, seat_y, 2, "#d9c7a0")
    p.line(bx, by, bx + sway, seat_y, 2, "#d9c7a0")
    p.rect(ax - 6 + sway, seat_y - 3, bx + 6 + sway, seat_y + 5, "#8b5a2b", "#5b3a24")


def _draw_lanterns(p, geom, scene, t):
    tips = sorted(geom.tips, key=lambda s: s.path)
    rng = random.Random(f"{scene.seed}:lanterns")
    pts = [s for s in tips if s.depth >= 2] or tips
    for s in rng.sample(pts, min(5, len(pts))):
        x, y = _pt(s, 0.7)
        p.line(x, y, x, y + 16, 1.5, "#3b2a1a")
        p.oval(x, y + 28, 15, 15, "#fff1b8")
        p.oval(x, y + 28, 9, 12, "#f2a93b", "#b5651d", 1)


def _draw_fairy_lights(p, geom, scene, t):
    colours = ["#ffd166", "#ef476f", "#06d6a0", "#118ab2", "#ffffff"]
    limbs = _limbs(geom)[:8] or geom.segments[:3]
    k = 0
    for l in limbs:
        n = max(3, int(math.hypot(l.x2 - l.x1, l.y2 - l.y1) / 14))
        for i in range(n):
            x, y = _pt(l, (i + 0.5) / n)
            y += math.sin(i / n * math.pi) * 4
            on = (k + int(t * 3)) % 4 != 0
            c = colours[k % len(colours)] if on else "#7d7d7d"
            p.oval(x, y + 3, 3.2, 3.2, c)
            k += 1


def _bird_spot(geom, index, side):
    limbs = _limbs(geom, side)
    if not limbs:
        tr = _trunk(geom)
        return (tr.x2, tr.y2) if tr else (BASE_X, GROUND_Y - 30)
    l = limbs[min(index, len(limbs) - 1)]
    return _pt(l, 0.7)


def _draw_owl(p, geom, scene, t):
    x, y = _bird_spot(geom, 1, "left")
    s = 1.0
    y -= 22 * s
    p.oval(x, y, 15 * s, 21 * s, "#8b6b4a", "#5b4330", 1)
    p.oval(x, y + 6, 9 * s, 12 * s, "#d9c3a1")
    blink = int(t * 1.3) % 6 == 0
    for dx in (-6, 6):
        p.oval(x + dx, y - 8, 5.5, 5.5, "#ffffff", "#3b2a1a", 1)
        if blink:
            p.line(x + dx - 4, y - 8, x + dx + 4, y - 8, 2, "#3b2a1a")
        else:
            p.oval(x + dx, y - 8, 2.5, 2.5, "#1b1b1b")
    p.polygon([(x - 2.5, y - 3), (x + 2.5, y - 3), (x, y + 2)], "#e0a030")
    p.polygon([(x - 13, y - 17), (x - 7, y - 24), (x - 5, y - 15)], "#8b6b4a")
    p.polygon([(x + 13, y - 17), (x + 7, y - 24), (x + 5, y - 15)], "#8b6b4a")


def _draw_robin(p, geom, scene, t):
    x, y = _bird_spot(geom, 0, "right")
    y -= 10
    p.oval(x, y, 11, 8, "#7a5a3a")
    p.oval(x + 4, y + 2, 6, 5, "#e2552d")
    p.oval(x + 9, y - 6, 5, 5, "#7a5a3a")
    p.oval(x + 10, y - 7, 1.3, 1.3, "#111111")
    p.polygon([(x + 13, y - 6), (x + 18, y - 5), (x + 13, y - 4)], "#e0a030")
    p.line(x - 10, y, x - 17, y - 4, 3, "#7a5a3a")


def _draw_hat(p, geom, scene, t):
    x, y = geom.top
    s = max(0.6, geom.scale) * 1.1
    y -= 4
    p.rect(x - 22 * s, y - 5 * s, x + 22 * s, y + 1 * s, "#1f1f1f")
    p.rect(x - 14 * s, y - 34 * s, x + 14 * s, y - 4 * s, "#262626")
    p.rect(x - 14 * s, y - 12 * s, x + 14 * s, y - 6 * s, "#b03a2e")


def _draw_mushrooms(p, geom, scene, t):
    for dx, s in ((-120, 1.0), (-95, 0.7), (130, 0.85), (150, 0.6)):
        x, y = BASE_X + dx, GROUND_Y + 10
        p.rect(x - 4 * s, y - 16 * s, x + 4 * s, y, "#f3e9d2", "#bba98a")
        p.oval(x, y - 18 * s, 15 * s, 9 * s, "#c0392b", "#8e2a1f", 1)
        for ox, oy in ((-6, -20), (4, -22), (8, -16)):
            p.oval(x + ox * s, y + oy * s, 2 * s, 2 * s, "#ffffff")


def _draw_squirrel(p, geom, scene, t):
    x, y = BASE_X + 200, GROUND_Y + 2
    p.oval(x + 16, y - 26, 12, 22, "#b5651d")
    p.oval(x, y - 14, 12, 14, "#c97a35")
    p.oval(x - 8, y - 30, 8, 8, "#c97a35")
    p.oval(x - 11, y - 32, 1.6, 1.6, "#111111")
    p.polygon([(x - 6, y - 38), (x - 3, y - 46), (x, y - 37)], "#c97a35")
    acorn(p, x - 16, y - 12, 5)


def _draw_hedgehog(p, geom, scene, t):
    x, y = BASE_X - 210, GROUND_Y + 4
    for i in range(9):
        a = math.pi * (0.15 + 0.7 * i / 8)
        p.line(x, y - 8, x - math.cos(a) * 26, y - 8 - math.sin(a) * 20, 3, "#5b4636")
    p.oval(x, y - 6, 22, 13, "#6e5644")
    p.oval(x + 20, y - 4, 9, 7, "#d8b48a")
    p.oval(x + 28, y - 4, 2, 2, "#111111")
    p.oval(x + 22, y - 7, 1.4, 1.4, "#111111")


def _draw_butterflies(p, geom, scene, t):
    rng = random.Random(f"{scene.seed}:bfly")
    x0, y0, x1, y1 = geom.crown
    for i in range(4):
        x = rng.uniform(x0 - 80, x1 + 80) + math.sin(t + i) * 8
        y = rng.uniform(max(40, y0 - 60), max(80, y0 + 60)) + math.cos(t * 1.3 + i) * 6
        c = rng.choice(["#f39c12", "#9b59b6", "#3498db", "#e84393"])
        flap = 0.5 + 0.5 * abs(math.sin(t * 6 + i))
        p.oval(x - 6 * flap, y, 6 * flap, 8, c)
        p.oval(x + 6 * flap, y, 6 * flap, 8, c)
        p.line(x, y - 6, x, y + 6, 2, "#2d2d2d")


def _draw_fireflies(p, geom, scene, t):
    rng = random.Random(f"{scene.seed}:ffly")
    x0, y0, x1, y1 = geom.crown
    for i in range(14):
        x = rng.uniform(x0 - 40, x1 + 40) + math.sin(t * 0.7 + i) * 10
        y = rng.uniform(y0 - 20, min(GROUND_Y - 10, y1 + 40)) + math.cos(t * 0.9 + i) * 8
        if (i + int(t * 2)) % 3:
            p.oval(x, y, 6, 6, "#fff7b0")
            p.oval(x, y, 2.5, 2.5, "#f9e04b")
