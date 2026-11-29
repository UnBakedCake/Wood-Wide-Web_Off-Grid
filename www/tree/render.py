"""Draw a tree scene onto a Tk Canvas or a Pillow image (TREE-01, TREE-06, TREE-08..12).

The same drawing code feeds both painters, so the PNG export (TREE-11, NET-13) looks exactly
like the on-screen tree."""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Optional

from . import accessories
from .lsystem import GROUND_Y, H, W, TreeGeometry, build

# ------------------------------------------------------------------ colours
PALETTES = {
    "pal_forest": ["#2f7d32", "#3f9142", "#5aa94f", "#2b6a2f", "#77b255"],
    "pal_blossom": ["#f4a7c0", "#f7c6d6", "#e98bab", "#fbd9e4", "#d96d95"],
    "pal_autumn": ["#d35400", "#e67e22", "#c0392b", "#f1c40f", "#a84300"],
    "pal_silver": ["#a9c4a0", "#c6d8bf", "#8fb08a", "#dbe7d6", "#b4cdb0"],
}
SEASON_SHIFT = {"spring": "#9ccc65", "summer": None, "autumn": "#e0782b", "winter": "#b0a58a"}
SUBJECT_COLOURS = ["#e5a50a", "#3584e4", "#c061cb", "#e66100", "#26a269", "#c01c28", "#1c71d8", "#865e3c"]
SNOW, SNOW_SHADE = "#f1f5f9", "#d5e1ec"  # winter ground: clearly snow, not dry grey earth
GRASS, DRY_GROUND = "#6b8f3a", "#8b8a4a"
BARK = "#5b3a24"
BARK_DORMANT = "#6e6259"
BLOSSOM = "#f8c8dc"
FRUIT = "#8b5a2b"

BACKGROUNDS = {
    "bg_day": ("#9fd3f0", "#e6f4fb"),
    "bg_sunset": ("#f78c6b", "#ffd59e"),
    "bg_night": ("#0f1d3a", "#2b3d66"),
    "bg_snow": ("#c9d6e3", "#f2f6fa"),
}


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = _hex(a)
    rb, gb, bb = _hex(b)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


def subject_colour(i: int) -> str:
    return SUBJECT_COLOURS[i % len(SUBJECT_COLOURS)]


# ------------------------------------------------------------------ painters
class Painter:
    def line(self, x1, y1, x2, y2, width, color): ...
    def oval(self, cx, cy, rx, ry, fill, outline=None, width=1): ...
    def polygon(self, pts, fill, outline=None, width=1): ...
    def rect(self, x1, y1, x2, y2, fill, outline=None): ...
    def text(self, x, y, text, color, size=12, anchor="c"): ...
    def polyline(self, pts, width, color): ...


class TkPainter(Painter):
    def __init__(self, canvas, sx: float, sy: float, ox: float = 0, oy: float = 0, tag: str = "tree"):
        self.c, self.sx, self.sy, self.ox, self.oy, self.tag = canvas, sx, sy, ox, oy, tag

    def _p(self, x, y):
        return self.ox + x * self.sx, self.oy + y * self.sy

    def line(self, x1, y1, x2, y2, width, color):
        a, b = self._p(x1, y1)
        c, d = self._p(x2, y2)
        self.c.create_line(a, b, c, d, width=max(1, width * self.sx), fill=color, capstyle="round", tags=self.tag)

    def polyline(self, pts, width, color):
        flat = []
        for x, y in pts:
            flat += self._p(x, y)
        self.c.create_line(*flat, width=max(1, width * self.sx), fill=color, smooth=True, tags=self.tag)

    def oval(self, cx, cy, rx, ry, fill, outline=None, width=1):
        a, b = self._p(cx - rx, cy - ry)
        c, d = self._p(cx + rx, cy + ry)
        self.c.create_oval(a, b, c, d, fill=fill, outline=outline or "", width=width, tags=self.tag)

    def polygon(self, pts, fill, outline=None, width=1):
        flat = []
        for x, y in pts:
            flat += self._p(x, y)
        self.c.create_polygon(*flat, fill=fill, outline=outline or "", width=width, tags=self.tag)

    def rect(self, x1, y1, x2, y2, fill, outline=None):
        a, b = self._p(x1, y1)
        c, d = self._p(x2, y2)
        self.c.create_rectangle(a, b, c, d, fill=fill, outline=outline or "", tags=self.tag)

    def text(self, x, y, text, color, size=12, anchor="c"):
        a, b = self._p(x, y)
        anchors = {"c": "center", "w": "w", "e": "e", "n": "n", "s": "s"}
        self.c.create_text(a, b, text=text, fill=color, font=("Helvetica", max(7, int(size * self.sx))),
                           anchor=anchors.get(anchor, "center"), tags=self.tag)


class PILPainter(Painter):
    def __init__(self, image, scale: float, ox: float = 0, oy: float = 0):
        from PIL import ImageDraw
        self.img = image
        self.d = ImageDraw.Draw(image)
        self.s, self.ox, self.oy = scale, ox, oy

    def _p(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s

    def line(self, x1, y1, x2, y2, width, color):
        w = max(1, round(width * self.s))
        a, c = self._p(x1, y1), self._p(x2, y2)
        self.d.line([a, c], fill=color, width=w)
        if w > 2:
            r = w / 2
            for (x, y) in (a, c):
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=color)

    def polyline(self, pts, width, color):
        self.d.line([self._p(x, y) for x, y in pts], fill=color, width=max(1, round(width * self.s)), joint="curve")

    def oval(self, cx, cy, rx, ry, fill, outline=None, width=1):
        a, b = self._p(cx - rx, cy - ry)
        c, d = self._p(cx + rx, cy + ry)
        self.d.ellipse([a, b, c, d], fill=fill, outline=outline, width=max(1, round(width * self.s)))

    def polygon(self, pts, fill, outline=None, width=1):
        self.d.polygon([self._p(x, y) for x, y in pts], fill=fill, outline=outline)

    def rect(self, x1, y1, x2, y2, fill, outline=None):
        self.d.rectangle([*self._p(x1, y1), *self._p(x2, y2)], fill=fill, outline=outline)

    def text(self, x, y, text, color, size=12, anchor="c"):
        from PIL import ImageFont
        try:
            font = ImageFont.load_default(size=max(8, int(size * self.s)))
        except TypeError:
            font = ImageFont.load_default()
        anchors = {"c": "mm", "w": "lm", "e": "rm", "n": "mt", "s": "mb"}
        self.d.text(self._p(x, y), text, fill=color, font=font, anchor=anchors.get(anchor, "mm"))


# ------------------------------------------------------------------- scene
@dataclass
class Scene:
    seed: int
    growth_points: float
    health: str = "Healthy"
    stage: int = 0
    equipped: list[str] = field(default_factory=list)
    subject_growth: dict[str, int] = field(default_factory=dict)
    season: Optional[str] = None  # None disables seasonal colours
    show_subjects: bool = True
    name: str = ""
    show_ground: bool = True
    show_background: bool = True
    show_tree: bool = True  # False draws only the sky, ground and ground decorations around it


def _palette(scene: Scene) -> list[str]:
    pal_id = next((e for e in scene.equipped if e in PALETTES), "pal_forest")
    pal = PALETTES[pal_id]
    if scene.season and pal_id == "pal_forest" and SEASON_SHIFT.get(scene.season):
        amt = {"spring": 0.25, "autumn": 0.7, "winter": 0.45}.get(scene.season, 0)
        pal = [mix(c, SEASON_SHIFT[scene.season], amt) for c in pal]
    if scene.health == "Thirsty":
        pal = [mix(c, "#b5a642", 0.35) for c in pal]
    elif scene.health == "Wilting":
        pal = [mix(c, "#8a5a2b", 0.7) for c in pal]
    return pal


def _limb_subjects(scene: Scene, geom: TreeGeometry) -> dict[int, int]:
    """Give each main limb a subject, in proportion to that subject's growth (TREE-09)."""
    subs = sorted(scene.subject_growth.items(), key=lambda kv: (-kv[1], kv[0]))
    subs = [s for s in subs if s[1] > 0]
    if len(subs) < 2 or not scene.show_subjects:
        return {}
    limbs = sorted({s.limb for s in geom.segments if s.limb >= 0})
    total = sum(v for _, v in subs)
    out, i = {}, 0
    acc = 0.0
    names = [s for s, _ in subs]
    for li, limb in enumerate(limbs):
        frac = (li + 0.5) / max(1, len(limbs))
        while i < len(subs) - 1 and frac > (acc + subs[i][1]) / total:
            acc += subs[i][1]
            i += 1
        out[limb] = i
    scene._subject_names = names  # type: ignore[attr-defined]
    return out


def draw_scene(p: Painter, scene: Scene, geom: Optional[TreeGeometry] = None, t: float = 0.0) -> TreeGeometry:
    geom = geom or build(scene.seed, scene.growth_points, scene.health, scene.stage)
    eq = set(scene.equipped)
    bg = next((e for e in scene.equipped if e in BACKGROUNDS), "bg_day")
    if scene.show_background:
        _background(p, bg, scene)
        for item in accessories.SKY:
            if item in eq:
                accessories.draw(item, p, geom, scene, t)
    if scene.show_ground:
        _ground(p, eq, scene)
    if scene.show_tree:
        _tree(p, scene, geom, eq, t)
    for item in accessories.GROUND:
        if item in eq:
            accessories.draw(item, p, geom, scene, t)
    if scene.show_tree and scene.health in ("Wilting", "Dormant") and geom.age > 1:
        _fallen_leaves(p, scene, geom)
    return geom


def _tree(p: Painter, scene: Scene, geom: TreeGeometry, eq: set, t: float) -> None:
    """The tree itself, with the decorations that hang on its branches."""
    # roots peek out for older trees
    if geom.age > 2.5 and not ("pot_terracotta" in eq and scene.show_ground):  # roots stay inside a pot
        rr = random.Random(f"{scene.seed}:roots")
        for i in range(4):
            dx = rr.uniform(14, 34) * geom.scale * (1 if i % 2 else -1)
            p.line(500, GROUND_Y - 2, 500 + dx, GROUND_Y + rr.uniform(4, 10), 5 * geom.scale, BARK)
    if geom.age < 0.6:  # a seed with a tiny shoot (Seed stage)
        p.oval(500, GROUND_Y - 4, 11, 8, "#8b5a2b", "#5b3a24", 2)
    bark = BARK_DORMANT if scene.health == "Dormant" else BARK
    for s in sorted(geom.segments, key=lambda s: s.depth):
        c = bark if s.depth < 3 else mix(bark, "#7a5236", min(1, (s.depth - 2) / 5))
        if geom.age < 1.6 and s.depth >= 0 and scene.health != "Dormant":
            c = mix("#6aa84f", bark, min(1.0, geom.age / 1.6))  # green shoot
        p.line(s.x1, s.y1, s.x2, s.y2, s.width, c)
    for item in accessories.BRANCH_BEHIND:
        if item in eq:
            accessories.draw(item, p, geom, scene, t)
    _foliage(p, scene, geom)
    if scene.season == "winter" and scene.health != "Dormant":
        for s in geom.segments:
            if s.depth <= 3 and abs(s.angle) > 0.5:
                p.line(s.x1, s.y1 - s.width / 2, s.x2, s.y2 - s.width / 2, max(1.5, s.width * 0.3), "#ffffff")
    for item in accessories.BRANCH_FRONT:
        if item in eq:
            accessories.draw(item, p, geom, scene, t)


def _background(p: Painter, bg: str, scene: Scene) -> None:
    top, bottom = BACKGROUNDS[bg]
    steps = 16
    for i in range(steps):
        y1 = i * GROUND_Y / steps
        p.rect(-3000, y1, W + 3000, y1 + GROUND_Y / steps + 1, mix(top, bottom, i / (steps - 1)))
    rng = random.Random(f"{scene.seed}:sky")
    if bg == "bg_day":
        p.oval(860, 110, 42, 42, "#ffe27a")
        for cx, cy in ((180, 120), (640, 80)):
            for dx, r in ((-30, 26), (0, 34), (32, 24)):
                p.oval(cx + dx, cy, r * 1.3, r, "#ffffff")
    elif bg == "bg_sunset":
        p.oval(820, 520, 90, 90, "#ffb347")
        for i in range(3):
            p.rect(0, 380 + i * 50, W, 386 + i * 50, mix("#f78c6b", "#ffd59e", 0.5))
    elif bg == "bg_night":
        for _ in range(70):
            x, y = rng.uniform(0, W), rng.uniform(0, GROUND_Y - 120)
            r = rng.uniform(0.8, 2.2)
            p.oval(x, y, r, r, "#fdfbe3")
        p.oval(840, 110, 40, 40, "#f5f3ce")
        p.oval(858, 98, 36, 36, top)
    elif bg == "bg_snow":
        for _ in range(90):
            x, y = rng.uniform(0, W), rng.uniform(0, GROUND_Y)
            r = rng.uniform(1.5, 3.5)
            p.oval(x, y, r, r, "#ffffff")


def _ground(p: Painter, eq: set, scene: Scene) -> None:
    snowy = is_snowy(scene)
    base = ground_colour(scene)
    p.rect(-3000, GROUND_Y, W + 3000, H + 3000, base)
    ridge = SNOW_SHADE if snowy else mix(base, "#ffffff", 0.12)
    p.polygon([(-3000, GROUND_Y + 6), (250, GROUND_Y - 10), (520, GROUND_Y + 2), (780, GROUND_Y - 12),
               (W + 3000, GROUND_Y + 4), (W + 3000, GROUND_Y + 20), (-3000, GROUND_Y + 20)], ridge)
    if snowy:  # soft drifts, so it reads as snow
        rng = random.Random(f"{scene.seed}:drifts")
        for _ in range(7):
            x, y = rng.uniform(40, 960), GROUND_Y + rng.uniform(28, 110)
            p.oval(x, y + 3, rng.uniform(40, 90), rng.uniform(7, 12), SNOW_SHADE)
            p.oval(x, y, rng.uniform(36, 80), rng.uniform(6, 10), "#ffffff")
    if "pot_terracotta" in eq:
        _terracotta_pot(p, scene, base)
    elif "ground_moss" in eq:
        for i, dx in enumerate((-90, -60, -30, 30, 60, 90)):
            p.oval(500 + dx, GROUND_Y + 6 + (i % 2) * 4, 20, 13, "#8c8c84", "#6f6f68", 1)
            p.oval(500 + dx - 2, GROUND_Y + 1 + (i % 2) * 4, 14, 6, "#5f8f3a")
    elif "ground_flowers" in eq:
        rng = random.Random(f"{scene.seed}:flowers")
        for _ in range(28):
            x = rng.uniform(320, 680)
            y = GROUND_Y + rng.uniform(4, 40)
            p.line(x, y, x, y - 12, 1.5, "#3d7a2a")
            p.oval(x, y - 14, 4, 4, rng.choice(["#5b7fe0", "#f3f3f3", "#f0c419", "#b06ad9"]))
    else:  # grassy meadow; in snow, only a few frosted tips poke through
        rng = random.Random(f"{scene.seed}:grass")
        for _ in range(14 if snowy else 40):
            x = rng.uniform(380, 620)
            tip_x, tip_y = x + rng.uniform(-5, 5), GROUND_Y - rng.uniform(5, 10 if snowy else 14)
            p.line(x, GROUND_Y + 4, tip_x, tip_y, 2, "#7f9c84" if snowy else "#4f7d2a")
            if snowy:
                p.oval(tip_x, tip_y, 1.6, 1.6, "#ffffff")


def _terracotta_pot(p: Painter, scene: Scene, ground: str) -> None:
    """A clay pot in the foreground. Its soil is level with the tree's base (GROUND_Y), so the seed
    sits on the soil and the trunk grows out of it; the pot body hangs below, in front of the meadow."""
    cx, top = 500, GROUND_Y
    clay, dark, light, line = "#c8693f", "#9c4a28", "#e08a5c", "#7a3a1e"
    if scene.health in ("Wilting", "Dormant"):  # dry clay looks paler
        clay, light = mix(clay, "#d9c2a8", 0.3), mix(light, "#e8d5bf", 0.3)
    rim_w, foot_w, rim_h, body_bottom = 84, 58, 18, top + 96
    # shadow on the grass
    p.oval(cx + 6, body_bottom + 2, foot_w + 26, 9, mix(ground, "#000000", 0.28))
    # body, tapering to the foot, with shade on the right and a highlight on the left
    body = [(cx - rim_w + 8, top + rim_h - 2), (cx + rim_w - 8, top + rim_h - 2),
            (cx + foot_w, body_bottom), (cx - foot_w, body_bottom)]
    p.polygon(body, clay, line, 2)
    p.polygon([(cx + rim_w * 0.42, top + rim_h - 2), (cx + rim_w - 9, top + rim_h - 2),
               (cx + foot_w - 1, body_bottom - 1), (cx + foot_w * 0.48, body_bottom - 1)], dark)
    p.polygon([(cx - rim_w + 16, top + rim_h), (cx - rim_w + 30, top + rim_h),
               (cx - foot_w + 18, body_bottom - 4), (cx - foot_w + 8, body_bottom - 4)], mix(clay, light, 0.7))
    # a raised band around the middle
    band_y = top + rim_h + 30
    w1 = rim_w - 8 - (rim_w - 8 - foot_w) * (30 / (body_bottom - top - rim_h))
    p.polygon([(cx - w1, band_y), (cx + w1, band_y), (cx + w1 - 1.5, band_y + 8), (cx - w1 + 1.5, band_y + 8)],
              mix(clay, dark, 0.45), line, 1)
    # the lip: a rim with softly rounded corners, shaded to match the body, sitting just below the soil
    r0, r1 = top + 2, top + rim_h
    lip = [(cx - rim_w + 4, r0), (cx + rim_w - 4, r0), (cx + rim_w, r0 + 4), (cx + rim_w, r1 - 3),
           (cx + rim_w - 3, r1), (cx - rim_w + 3, r1), (cx - rim_w, r1 - 3), (cx - rim_w, r0 + 4)]
    p.polygon(lip, mix(clay, light, 0.35), line, 2)
    p.polygon([(cx + rim_w * 0.42, r0 + 1), (cx + rim_w - 4, r0 + 1), (cx + rim_w - 1, r0 + 4),
               (cx + rim_w - 1, r1 - 3), (cx + rim_w - 4, r1 - 1), (cx + rim_w * 0.42, r1 - 1)], mix(clay, dark, 0.55))
    p.rect(cx - rim_w + 8, r0 + 3, cx - rim_w + 74, r0 + 6, light)  # light catching the lip
    # soil, slightly domed, with a few crumbs; the trunk's base (GROUND_Y) lands on it
    soil = "#4a2f1d" if scene.health not in ("Wilting", "Dormant") else "#6e5038"
    p.oval(cx, top + 2, rim_w - 6, 8, soil, mix(soil, "#000000", 0.3), 1)
    rng = random.Random(f"{scene.seed}:soil")
    for _ in range(10):
        p.oval(cx + rng.uniform(-60, 60), top + 2 + rng.uniform(-3, 3), 1.6, 1.2, mix(soil, "#ffffff", 0.25))


def _foliage(p: Painter, scene: Scene, geom: TreeGeometry) -> None:
    if scene.health == "Dormant":
        return  # a dormant tree is bare, but keeps all its growth (HLT-06)
    pal = _palette(scene)
    limb_sub = _limb_subjects(scene, geom)
    winter = scene.season == "winter"
    for leaf in geom.leaves:
        if scene.health == "Wilting" and leaf.rnd < 0.45:
            continue  # wilting trees have dropped many leaves
        if winter and leaf.kind == "leaf" and leaf.rnd < 0.55 and "pal_forest" in (scene.equipped or ["pal_forest"]):
            continue
        if leaf.kind == "blossom" and scene.health == "Healthy":
            p.oval(leaf.x, leaf.y, leaf.size * 0.7, leaf.size * 0.7, BLOSSOM, "#e79bb8")
            p.oval(leaf.x, leaf.y, leaf.size * 0.22, leaf.size * 0.22, "#f6d55c")
            continue
        if leaf.kind == "fruit" and scene.health == "Healthy":
            accessories.acorn(p, leaf.x, leaf.y + 6, leaf.size * 0.55)
            continue
        c = pal[int(leaf.rnd * 997) % len(pal)]
        if leaf.limb in limb_sub:
            c = mix(c, subject_colour(limb_sub[leaf.limb]), 0.3)
        if scene.season == "spring" and leaf.rnd > 0.9 and scene.health == "Healthy":
            c = BLOSSOM
        s = leaf.size
        ang = leaf.angle + (0.9 if scene.health == "Wilting" else 0)
        dx, dy = math.sin(ang) * s, -math.cos(ang) * s
        nx, ny = -dy * 0.45, dx * 0.45
        p.polygon([(leaf.x - dx * 0.6, leaf.y - dy * 0.6), (leaf.x + nx, leaf.y + ny),
                   (leaf.x + dx, leaf.y + dy), (leaf.x - nx, leaf.y - ny)], c)


def _fallen_leaves(p: Painter, scene: Scene, geom: TreeGeometry) -> None:
    rng = random.Random(f"{scene.seed}:fallen")
    n = 26 if scene.health == "Wilting" else 40
    for _ in range(n):
        x = 500 + rng.gauss(0, 110 * geom.scale + 20)
        y = GROUND_Y + rng.uniform(2, 30)
        s = rng.uniform(4, 8)
        p.oval(x, y, s, s * 0.5, rng.choice(["#8a5a2b", "#a0522d", "#b8860b", "#6e4b2a"]))


# --------------------------------------------------------------- Tk helpers
def render_to_canvas(canvas, scene: Scene, width: int, height: int, tag: str = "tree",
                     ox: float = 0, oy: float = 0, clear: bool = True, t: float = 0.0) -> tuple[TreeGeometry, float]:
    """Draw the scene scaled to fit width x height. Returns (geometry, milliseconds)."""
    t0 = time.perf_counter()
    if clear:
        canvas.delete(tag)
    geom = build(scene.seed, scene.growth_points, scene.health, scene.stage)
    s, px, py = fit(geom, width, height)
    px, py = px + ox, py + oy
    if scene.show_background:  # extend sky and ground so the scene fills the canvas
        sky, ground = edge_colours(scene)
        gy = py + GROUND_Y * s
        canvas.create_rectangle(ox, oy, ox + width, gy, fill=sky, outline="", tags=tag)
        canvas.create_rectangle(ox, gy, ox + width, oy + height, fill=ground, outline="", tags=tag)
    geom = draw_scene(TkPainter(canvas, s, s, px, py, tag), scene, geom, t=t)
    return geom, (time.perf_counter() - t0) * 1000


def fit(geom: TreeGeometry, width: int, height: int) -> tuple[float, float, float]:
    """(scale, x offset, y offset) that fits a W x H scene into width x height. Narrow canvases zoom
    in on the tree (plus room for ground creatures) rather than showing the whole scene."""
    x0, _, x1, _ = geom.crown
    span = max(560.0, x1 - x0 + 200, 2 * max(500 - x0, x1 - 500) + 120)
    s = min(height / H, width / min(W, span))
    return s, width / 2 - 500 * s, (height - H * s) / 2


def is_snowy(scene: Scene) -> bool:
    return "bg_snow" in scene.equipped or scene.season == "winter"


def ground_colour(scene: Scene) -> str:
    """Snow in winter; otherwise green grass, or dry olive earth when the tree is wilting or dormant."""
    if is_snowy(scene):
        return SNOW
    return GRASS if scene.health in ("Healthy", "Thirsty") else DRY_GROUND


def edge_colours(scene: Scene) -> tuple[str, str]:
    """(sky, ground) colours used to extend the scene out to the canvas edges."""
    bg = next((e for e in scene.equipped if e in BACKGROUNDS), "bg_day")
    return BACKGROUNDS[bg][0], ground_colour(scene)


def tree_title(person: str) -> str:
    """The caption on a saved tree picture, e.g. "Sam's Wood Wild Web Tree"."""
    person = (person or "").strip()
    return f"{person}'s Wood Wild Web Tree" if person else "My Wood Wild Web Tree"


def tree_filename(person: str) -> str:
    """The same title as a file name, without characters Windows or macOS refuse."""
    import re
    return re.sub(r'[\\/:*?"<>|]+', "", tree_title(person)).strip() + ".png"


def render_png(scene: Scene, width: int = 1000, caption: Optional[str] = None):
    """A Pillow image of the scene (TREE-11). Drawn at 2x and scaled down for smooth edges."""
    from PIL import Image
    ss = 2
    scale = width / W * ss
    h = int(H * scale)
    img = Image.new("RGB", (int(W * scale), h), "#f6f1e7")
    draw_scene(PILPainter(img, scale), scene)
    if caption:
        PILPainter(img, scale).text(W / 2, H - 28, caption, "#ffffff", 26)
    return img.resize((width, int(h / ss)), Image.LANCZOS)
