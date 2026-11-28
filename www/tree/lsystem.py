"""Tree geometry from rules (TREE-01).

The tree is a stochastic bracketed L-system interpreted by a turtle. Each apex symbol X is
rewritten by one of the productions below, e.g.  X -> F[+X][-X]  or  X -> F[+X]F[-X]X.
Every rewrite decision uses a random generator seeded by (tree seed, path to the node), so:

* the same seed and growth points always draw the same tree (TREE-07), and
* growing the tree only *adds* branches; existing ones never reshuffle (TREE-03).

How far the grammar is expanded, and how long each branch is, come from growth points (TREE-02).
Health bends the branches downward (HLT-05).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

# Productions: list of (turn sign/fraction, length factor, relative width) children.
# "+"/"-" turn right/left by the node's spread angle; 0 continues straight on.
PRODUCTIONS = [
    ("F[+X][-X]", [(+1.0, 0.78, 0.70), (-1.0, 0.76, 0.70)], 0.30),
    ("F[+X]F[-X]X", [(+1.1, 0.72, 0.62), (-0.9, 0.74, 0.62), (0.12, 0.84, 0.78)], 0.46),
    ("F[-X]X", [(-1.0, 0.74, 0.62), (0.35, 0.82, 0.78)], 0.12),
    ("F[+X]X", [(+1.0, 0.74, 0.62), (-0.35, 0.82, 0.78)], 0.12),
]

W, H = 1000, 760  # virtual canvas
GROUND_Y = 640
BASE_X = 500

# growth points -> "age" (how many generations of the grammar are expanded).
_AGE_KEYS = [(0, 0.35), (10, 1.15), (50, 2.4), (120, 3.9), (250, 5.3), (500, 6.6), (1000, 7.4), (2500, 8.0)]
MAX_DEPTH = 8

DROOP = {"Healthy": 0.0, "Thirsty": 0.10, "Wilting": 0.38, "Dormant": 0.5}


def growth_age(points: float) -> float:
    for (p0, a0), (p1, a1) in zip(_AGE_KEYS, _AGE_KEYS[1:]):
        if points <= p1:
            t = (points - p0) / (p1 - p0) if p1 > p0 else 1
            return a0 + (a1 - a0) * max(0.0, t)
    return _AGE_KEYS[-1][1]


@dataclass
class Segment:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    depth: int
    angle: float  # radians from straight up, positive = right
    limb: int  # which main limb this belongs to (for subject colours, TREE-09)
    terminal: bool = False
    path: str = ""


@dataclass
class Leaf:
    x: float
    y: float
    size: float
    angle: float
    limb: int
    kind: str = "leaf"  # leaf | blossom | fruit
    rnd: float = 0.0


@dataclass
class TreeGeometry:
    seed: int
    points: float
    age: float
    segments: list[Segment] = field(default_factory=list)
    leaves: list[Leaf] = field(default_factory=list)
    crown: tuple[float, float, float, float] = (BASE_X, GROUND_Y, BASE_X, GROUND_Y)
    top: tuple[float, float] = (BASE_X, GROUND_Y)
    limbs: list[Segment] = field(default_factory=list)  # sturdy branches for accessories
    tips: list[Segment] = field(default_factory=list)
    scale: float = 1.0


def _rng(seed: int, path: str) -> random.Random:
    return random.Random(f"{seed}:{path}")


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 2


def build(seed: int, points: float, health: str = "Healthy", stage: int = 0) -> TreeGeometry:
    age = growth_age(points)
    g = TreeGeometry(seed=seed, points=points, age=age)
    size = 0.40 + 0.60 * min(1.0, age / 6.6)
    g.scale = size
    droop = DROOP.get(health, 0.0)
    trunk_len = 138 * size
    trunk_w = 4 + 22 * size * min(1.0, age / 3)
    root = _rng(seed, "root")
    lean = root.uniform(-0.08, 0.08)
    stack = [("r", 0, BASE_X, GROUND_Y, lean, trunk_len, trunk_w, -1)]
    while stack:
        path, depth, x, y, ang, length, width, limb = stack.pop()
        m = _ease(age - depth)
        if m <= 0.02:
            continue
        rng = _rng(seed, path)
        # gravity: wilting trees droop, more at the outer branches (HLT-05)
        if droop and depth > 0:
            bend = droop * (0.35 + depth / MAX_DEPTH) * 1.4
            sign = 1 if ang >= 0 else -1
            ang = ang + sign * bend
        ang += rng.uniform(-0.06, 0.06)
        seg_len = length * (0.25 + 0.75 * m)
        x2 = x + math.sin(ang) * seg_len
        y2 = y - math.cos(ang) * seg_len
        w = max(1.0, width * (0.35 + 0.65 * m))
        seg = Segment(x, y, x2, y2, w, depth, ang, limb, path=path)
        g.segments.append(seg)
        grows_children = depth + 1 < MAX_DEPTH and age - (depth + 1) > 0.02
        if not grows_children:
            seg.terminal = True
            g.tips.append(seg)
            continue
        # choose a production (the stochastic L-system rewrite)
        r = rng.random()
        acc = 0.0
        prod = PRODUCTIONS[0]
        for p in PRODUCTIONS:
            acc += p[2]
            if r <= acc:
                prod = p
                break
        if depth == 0:
            prod = PRODUCTIONS[1] if rng.random() < 0.6 else PRODUCTIONS[0]
        spread = math.radians(rng.uniform(20, 36) + (6 if depth == 0 else 0))
        children = prod[1]
        for ci, (turn, lf, wf) in enumerate(children):
            child_limb = limb if depth > 0 else ci
            ca = ang + turn * spread * rng.uniform(0.8, 1.2)
            # keep the crown upright-ish
            ca = max(-1.9, min(1.9, ca))
            # 'F[+X]F[-X]X' places a child half-way along the segment
            t = 0.55 if (prod[0] == "F[+X]F[-X]X" and ci == 0) else 1.0
            sx, sy = x + (x2 - x) * t, y + (y2 - y) * t
            stack.append((f"{path}{ci}", depth + 1, sx, sy, ca, length * lf * rng.uniform(0.92, 1.05),
                          width * wf, child_limb))
        if depth in (1, 2) and w > 3:
            g.limbs.append(seg)
    _leaves(g, stage)
    _fit(g)
    _bounds(g)
    return g


def _fit(g: TreeGeometry, top_margin: float = 70) -> None:
    """Shrink very old trees about their base so the crown (and a hat) stays on screen."""
    top = min([s.y2 for s in g.segments] + [l.y - l.size for l in g.leaves] + [GROUND_Y])
    if top >= top_margin:
        return
    k = (GROUND_Y - top_margin) / (GROUND_Y - top)
    fx = lambda x: BASE_X + (x - BASE_X) * k  # noqa: E731
    fy = lambda y: GROUND_Y + (y - GROUND_Y) * k  # noqa: E731
    for s in g.segments:
        s.x1, s.y1, s.x2, s.y2, s.width = fx(s.x1), fy(s.y1), fx(s.x2), fy(s.y2), s.width * k
    for l in g.leaves:
        l.x, l.y, l.size = fx(l.x), fy(l.y), l.size * k
    g.scale *= k


def _leaves(g: TreeGeometry, stage: int) -> None:
    if g.age < 0.6:
        return
    for seg in g.segments:
        near_tip = seg.terminal or seg.depth >= g.age - 2.2
        if not near_tip or seg.depth == 0 and g.age > 1.2:
            continue
        rng = _rng(g.seed, "leaf" + seg.path)
        n = 6 if seg.terminal else 2
        if g.age < 1.3:
            n = 2
        for i in range(n):
            t = 1.0 if i == 0 else rng.uniform(0.35, 1.1)
            x = seg.x1 + (seg.x2 - seg.x1) * t + rng.uniform(-14, 14) * g.scale
            y = seg.y1 + (seg.y2 - seg.y1) * t + rng.uniform(-14, 14) * g.scale
            size = (8 + 9 * g.scale) * rng.uniform(0.75, 1.15) * (0.6 if g.age < 1.3 else 1)
            kind = "leaf"
            if seg.terminal and i == 0:
                if stage >= 4 and rng.random() < 0.22:
                    kind = "blossom"
                elif stage >= 5 and rng.random() < 0.12:
                    kind = "fruit"
            g.leaves.append(Leaf(x, y, size, seg.angle + rng.uniform(-1.2, 1.2), seg.limb, kind, rng.random()))


def _bounds(g: TreeGeometry) -> None:
    xs = [s.x2 for s in g.segments] + [l.x for l in g.leaves] + [BASE_X]
    ys = [s.y2 for s in g.segments] + [l.y for l in g.leaves] + [GROUND_Y]
    g.crown = (min(xs), min(ys), max(xs), max(ys))
    # the highest point near the middle of the tree, for the hat
    best = min(g.segments, key=lambda s: s.y2 + abs(s.x2 - BASE_X) * 0.6) if g.segments else None
    g.top = (best.x2, best.y2) if best else (BASE_X, GROUND_Y)
