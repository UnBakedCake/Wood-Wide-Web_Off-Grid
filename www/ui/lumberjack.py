"""Easter egg: finish a whole quiz with every answer wrong and Siobhan North walks in with an axe
and chops your tree down, with the meme in assets/easter/meme.png in a speech bubble.

The scene is drawn once with Pillow as three layers: the backdrop with no tree, the stump below
the cut, and the tree above it. Each frame just rotates the top layer about the cut's hinge, so the
tree really topples. Siobhan herself is two canvas images (body, and an axe arm that swings about
the shoulder) built by assets/easter/build_sprites.py."""
from __future__ import annotations

import dataclasses
import math
import random
from typing import Callable, Iterator

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageTk

from .. import config
from ..tree import accessories
from ..tree.lsystem import BASE_X, GROUND_Y, build
from ..tree.render import PILPainter, Scene, draw_scene, edge_colours, fit

SPRITES = config.ASSETS_DIR / "easter"
TAG = "lumberjack"
SPRITE_H = 560  # lumberjack.png's height
SHOULDER = (196, 232)  # where the arm's centre sits on lumberjack.png
FEET = 530  # where the boots touch the ground on lumberjack.png
BLADE = (-70, -212)  # the blade's leading edge on axe_arm.png, from the shoulder, arm pointing up
REST, BACK, HIT = -25, -45, 115  # arm angles, degrees anticlockwise from straight up
FALL = 86  # how far the tree tips over
MEME = SPRITES / "meme.png"  # what she says while chopping, in a speech bubble
MOUTH = (118, 150)  # where the speech bubble's tail points, on lumberjack.png
INK, WORDS = "#2b1d14", "#7b1f17"  # bubble outline, bubble text
# bold, friendly fonts to try for the speech bubble (macOS, Windows, Linux), else Pillow's own
BUBBLE_FONTS = ["/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]


def _font(px: int):
    for name in BUBBLE_FONTS:
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


def speech_bubble(content: str | Image.Image, px: float) -> Image.Image:
    """A comic speech bubble holding text or a picture, its tail pointing at the image's bottom-right
    corner. px is the text size, or the picture's width. Drawn at 2x, scaled down for smooth edges."""
    ss = 2
    if isinstance(content, str):
        font = _font(max(8, round(px * ss)))
        left, top, right, bottom = font.getbbox(content)
        cw, ch = right - left, bottom - top
        pad = px * ss * 0.5
        padx, pady = pad * 1.5, pad
        line = max(2, round(px * ss * 0.12))
    else:
        cw = round(px * ss)
        ch = round(content.height * cw / content.width)
        pad = cw * 0.04
        padx = pady = pad
        line = max(2, round(cw * 0.012))
    w, h = cw + 2 * padx, ch + 2 * pady
    radius = h / 2 if isinstance(content, str) else pad * 2.5  # a pill for words, a rounded card for a picture
    tip_len = min(w, h) * 0.45 if isinstance(content, str) else h * 0.28
    m = line + 1  # room for the outline round the edge
    size = (round(m + w + tip_len * 0.6 + m), round(m + h + tip_len + m))
    # the bubble's shape (body and tail together), then the outline as that shape grown by `line`
    shape = Image.new("L", size, 0)
    sd = ImageDraw.Draw(shape)
    sd.rounded_rectangle([m, m, m + w, m + h], radius=radius, fill=255)
    tip = (size[0] - m, size[1] - m)
    sd.polygon([(m + w * 0.62, m + h * 0.6), (m + w * 0.84, m + h * 0.6), tip], fill=255)
    ink = shape.filter(ImageFilter.MaxFilter(2 * line + 1))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    img.paste(Image.new("RGBA", size, (0, 0, 0, 60)), (round(line * 1.5), round(line * 1.5)), ink)  # shadow
    img.paste(Image.new("RGBA", size, INK), (0, 0), ink)
    img.paste(Image.new("RGBA", size, "white"), (0, 0), shape)
    if isinstance(content, str):
        ImageDraw.Draw(img).text((m + w / 2, m + h / 2), content, font=font, fill=WORDS, anchor="mm")
    else:
        pic = content.convert("RGBA").resize((cw, ch), Image.LANCZOS)
        corners = Image.new("L", pic.size, 0)
        ImageDraw.Draw(corners).rounded_rectangle([0, 0, cw - 1, ch - 1], radius=pad * 1.5, fill=255)
        img.paste(pic, (round(m + padx), round(m + pady)), corners)
    return img.resize((max(1, img.width // ss), max(1, img.height // ss)), Image.LANCZOS)


def _rotate(x: float, y: float, deg: float) -> tuple[float, float]:
    """Rotate an offset anticlockwise on screen (y grows downwards)."""
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


class ChopDown:
    """Plays the whole animation on a TreeView's canvas, then shows scene `after` and calls done()."""

    def __init__(self, view, before: Scene, after: Scene, done: Callable[[], None] = lambda: None):
        self.view, self.after_scene, self.done = view, after, done
        c = self.c = view.canvas
        self.w, self.h = max(200, c.winfo_width()), max(200, c.winfo_height())
        self._layers(before)
        self._sprites()
        self.scene_item = c.create_image(0, 0, anchor="nw", tags=TAG)
        self.body_item = c.create_image(0, 0, anchor="nw", tags=TAG)
        self.arm_item = c.create_image(0, 0, anchor="center", tags=TAG)
        self.bubble_item = None
        self._keep: dict = {}  # PhotoImages must stay referenced while shown
        view.busy = True
        c.delete("tree")
        c.delete("fx")
        self.script = self._script()
        self._tick()

    # ------------------------------------------------------------ drawing
    def _layers(self, scene: Scene) -> None:
        """Backdrop, stump and falling top, drawn at 2x and scaled down for smooth edges."""
        ss, w, h = 2, self.w, self.h
        geom = build(scene.seed, scene.growth_points, scene.health, scene.stage)
        s, px, py = fit(geom, w, h)
        self.ground_y = py + GROUND_Y * s
        self.trunk_x = px + BASE_X * s
        trunk = [g for g in geom.segments if g.depth == 0]
        self.trunk_w = max(6.0, max((g.width for g in trunk), default=4) * s)
        self.trunk_h = max(8.0, (GROUND_Y - min((g.y2 for g in trunk), default=GROUND_Y - 8)) * s)

        sky, ground = edge_colours(scene)
        back = Image.new("RGBA", (w * ss, h * ss), sky)
        ImageDraw.Draw(back).rectangle([0, self.ground_y * ss, w * ss, h * ss], fill=ground)
        paint = lambda img: PILPainter(img, s * ss, px * ss, py * ss)  # noqa: E731
        draw_scene(paint(back), dataclasses.replace(scene, show_tree=False), geom)
        tree = Image.new("RGBA", back.size, (0, 0, 0, 0))
        hanging = [e for e in scene.equipped if e not in accessories.GROUND + accessories.SKY]
        draw_scene(paint(tree), dataclasses.replace(scene, show_background=False, show_ground=False,
                                                    equipped=hanging), geom)
        self.backdrop = back.resize((w, h), Image.LANCZOS)
        self.tree = tree.resize((w, h), Image.LANCZOS)

    def _sprites(self) -> None:
        self.k = k = max(140, min(340, self.h * 0.42)) / SPRITE_H
        body = Image.open(SPRITES / "lumberjack.png").convert("RGBA")
        self.body_img = body.resize((round(body.width * k), round(body.height * k)), Image.LANCZOS)
        arm = Image.open(SPRITES / "axe_arm.png").convert("RGBA")
        self.arm_img = arm.resize((round(arm.width * k), round(arm.height * k)), Image.LANCZOS)
        self.arm_cache: dict = {}
        # stand where the blade, at the bottom of the swing, bites into the right of the trunk
        bx, by = _rotate(BLADE[0] * k, BLADE[1] * k, HIT)
        self.top_y = self.ground_y + 3 - FEET * k
        self.stand_x = self.trunk_x + self.trunk_w * 0.35 - (SHOULDER[0] * k + bx)
        blade_y = self.top_y + SHOULDER[1] * k + by
        # cut where the axe lands, kept low enough on the trunk to leave something to fall
        self.cut_y = min(self.ground_y - 6, max(blade_y, self.ground_y - self.trunk_h * 0.55))
        cut = round(self.cut_y)
        self.stump = self.tree.copy()
        self.stump.paste((0, 0, 0, 0), (0, 0, self.w, cut))
        self.top = self.tree.copy()
        self.top.paste((0, 0, 0, 0), (0, cut, self.w, self.h))

    def _photo(self, key: str, img: Image.Image):
        self._keep[key] = ImageTk.PhotoImage(img, master=self.c)
        return self._keep[key]

    def _draw_tree(self, angle: float = 0.0, cut_face: bool = False) -> None:
        img = self.backdrop.copy()
        img.alpha_composite(self.stump)
        if cut_face:  # the pale wood of the freshly cut stump
            r, y = self.trunk_w / 2, self.cut_y
            ImageDraw.Draw(img).ellipse([self.trunk_x - r, y - r * 0.35, self.trunk_x + r, y + r * 0.35],
                                        fill="#e8c79a", outline="#8a5a2b", width=2)
        hinge = (self.trunk_x - self.trunk_w / 2, self.cut_y)  # it tips over the side away from the axe
        img.alpha_composite(self.top.rotate(angle, Image.BICUBIC, center=hinge) if angle else self.top)
        self.c.itemconfigure(self.scene_item, image=self._photo("scene", img))

    def _place(self, x: float, angle: float, facing_left: bool = True, bob: float = 0.0) -> None:
        """Put Siobhan with her body's left edge at x, axe arm at angle."""
        key = (round(angle), facing_left)
        if key not in self.arm_cache:
            arm = self.arm_img.rotate(angle, Image.BICUBIC)
            self.arm_cache[key] = ImageTk.PhotoImage(arm if facing_left else ImageOps.mirror(arm), master=self.c)
        body = self._keep.get(("body", facing_left))
        if body is None:
            img = self.body_img if facing_left else ImageOps.mirror(self.body_img)
            body = self._keep[("body", facing_left)] = ImageTk.PhotoImage(img, master=self.c)
        y = self.top_y - bob
        sx = SHOULDER[0] * self.k if facing_left else self.body_img.width - SHOULDER[0] * self.k
        self.c.itemconfigure(self.body_item, image=body)
        self.c.coords(self.body_item, x, y)
        self.c.itemconfigure(self.arm_item, image=self.arm_cache[key])
        self.c.coords(self.arm_item, x + sx, y + SHOULDER[1] * self.k)

    def _say(self, text: str | None = None, scale: float = 1.0) -> None:
        """Show a speech bubble from Siobhan's mouth (or change what it says): the words given,
        or with no words, the meme picture."""
        x, y = self.stand_x + MOUTH[0] * self.k, self.top_y + MOUTH[1] * self.k
        key = ("bubble", text, scale)
        if key not in self._keep:
            if text is None:  # as wide as fits left of her mouth and below the top of the canvas
                meme = Image.open(MEME)
                width = min(self.w * 0.7, (x - 8) / 1.25, (y - 8) / (meme.height / meme.width * 1.45))
                bubble = speech_bubble(meme, width * scale)
            else:
                bubble = speech_bubble(text, max(14.0, 24 * self.k / 0.6) * scale)
            self._keep[key] = ImageTk.PhotoImage(bubble, master=self.c)
        if self.bubble_item is None:
            self.bubble_item = self.c.create_image(x, y, anchor="se", tags=TAG)
        self.c.itemconfigure(self.bubble_item, image=self._keep[key])
        self.c.coords(self.bubble_item, x, y)

    def _hush(self) -> None:
        if self.bubble_item is not None:
            self.c.delete(self.bubble_item)
            self.bubble_item = None

    def _chips(self, x: float, y: float, n: int = 9) -> None:
        """Wood chips fly off the trunk, away from the axe, and land on the grass."""
        rng = random.Random()
        for _ in range(n):
            r = rng.uniform(2, 4.5)
            item = self.c.create_rectangle(x - r, y - r / 2, x + r, y + r / 2, fill=rng.choice(["#e8c79a", "#c99a5b"]),
                                           outline="#8a5a2b", tags=TAG)
            self._fly(item, -rng.uniform(1.5, 5), rng.uniform(-7, -2))

    def _fly(self, item, vx: float, vy: float, i: int = 0) -> None:
        if not self.c.winfo_exists() or not self.c.coords(item):
            return
        if i > 40 or self.c.coords(item)[3] >= self.ground_y + 4:
            self.c.after(400, lambda: self.c.delete(item))
            return
        self.c.move(item, vx, vy)
        self.c.after(30, lambda: self._fly(item, vx * 0.97, vy + 0.6, i + 1))

    def _shake(self, dx: float) -> None:
        self.c.move(TAG, dx, 0)

    # ------------------------------------------------------------- script
    def _script(self) -> Iterator[int]:
        """Each yield is how many milliseconds to wait before the next frame."""
        self._draw_tree()
        enter = self.w + 10
        for i in range(26):  # walk in from the right
            t = i / 25
            self._place(enter + (self.stand_x - enter) * t, REST, bob=abs(math.sin(i * 0.9)) * 5 * self.k / 0.6)
            yield 33
        yield 250
        for n in range(3):  # three chops
            for a in range(6):
                self._place(self.stand_x, REST + (BACK - REST) * (a + 1) / 6)
                yield 30
            for a in range(4):
                self._place(self.stand_x, BACK + (HIT - BACK) * (a + 1) / 4)
                yield 22
            self._chips(self.trunk_x - self.trunk_w / 2, self.cut_y)
            # the meme pops up in a speech bubble on the first chop, then bounces on each one after
            pops = (0.6, 0.9, 1.05, 1.0) if n == 0 else (1.04, 1.02, 1.0, 1.0)
            for wobble, pop in zip((1.5, -1.0, 0.5, 0), pops):
                self._draw_tree(wobble)
                self._say(scale=pop)
                yield 40
            yield 160
            if n < 2:
                for a in range(5):
                    self._place(self.stand_x, HIT + (REST - HIT) * (a + 1) / 5)
                    yield 30
        steps = 30
        for i in range(steps + 1):  # the tree topples, slowly at first
            self._draw_tree(FALL * (i / steps) ** 2.2, cut_face=True)
            if i < 4:
                self._say("Timber!", (0.7, 1.15, 1.3, 1.2)[i])
            yield 28
        for dx in (6, -10, 8, -6, 2):  # thud
            self._shake(dx)
            yield 35
        for angle in (FALL - 5, FALL - 2, FALL):
            self._draw_tree(angle, cut_face=True)
            yield 60
        yield 1000
        self._hush()
        for i in range(24):  # and off she goes
            t = (i + 1) / 24
            self._place(self.stand_x + (self.w + 10 - self.stand_x) * t, REST, facing_left=False,
                        bob=abs(math.sin(i * 0.9)) * 5 * self.k / 0.6)
            yield 33
        yield 500

    def _tick(self) -> None:
        if not self.c.winfo_exists():
            return
        try:
            delay = next(self.script)
        except StopIteration:
            self.finish()
            return
        self.c.after(delay, self._tick)

    def finish(self) -> None:
        self.c.delete(TAG)
        self._keep.clear()
        self.arm_cache.clear()
        self.view.busy = False
        self.view.set_scene(self.after_scene)
        self.done()
