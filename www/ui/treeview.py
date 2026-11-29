"""A Canvas that draws a tree scene, animates growth and drops acorns (TREE-03, TREE-12)."""
from __future__ import annotations

import dataclasses
import math
import random
import tkinter as tk
from typing import Optional

import customtkinter as ctk

from ..tree.render import Scene, render_to_canvas
from . import theme as T


class TreeView(ctk.CTkFrame):
    def __init__(self, master, height: int = 400, **kw):
        super().__init__(master, fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, height=height, bg="#e6f4fb")
        self.canvas.pack(fill="both", expand=True, padx=3, pady=3)
        self.scene: Optional[Scene] = None
        self._resize_job = None
        self._anim_job = None
        self._fx_jobs: list = []
        self.last_ms = 0.0
        self.geom = None
        self.busy = False  # True while the lumberjack easter egg owns the canvas
        self.canvas.bind("<Configure>", self._on_resize)

    def _on_resize(self, _e=None):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self.redraw)

    def set_scene(self, scene: Scene) -> None:
        self.scene = scene
        self.redraw()

    def redraw(self, t: float = 0.0) -> None:
        self._resize_job = None
        if self.scene is None or self.busy:
            return
        w, h = max(50, self.canvas.winfo_width()), max(50, self.canvas.winfo_height())
        self.geom, self.last_ms = render_to_canvas(self.canvas, self.scene, w, h, t=t)
        self.canvas.tag_raise("fx")

    # ------------------------------------------------------------ animation
    def grow(self, scene: Scene, from_points: float, frames: int = 8, ms: int = 55) -> None:
        """Animate a small growth step from from_points to scene.growth_points (TREE-03)."""
        if self._anim_job:
            self.after_cancel(self._anim_job)
        target = scene.growth_points
        if target <= from_points:
            self.set_scene(scene)
            return
        steps = [from_points + (target - from_points) * ((i + 1) / frames) for i in range(frames)]

        def step(i=0):
            if i >= len(steps):
                self._anim_job = None
                self.set_scene(scene)
                return
            self.scene = dataclasses.replace(scene, growth_points=steps[i])
            self.redraw(t=i * 0.3)
            self._anim_job = self.after(ms, lambda: step(i + 1))

        step()

    def chop_down(self, before: Scene, after: Scene, done=lambda: None) -> None:
        """Easter egg: Siobhan North chops the tree in `before` down, leaving `after`."""
        from .lumberjack import ChopDown
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        self.update_idletasks()
        ChopDown(self, before, after, done)

    def _scene_scale(self) -> tuple[float, float, float]:
        """(scale, x offset, y offset) from the 1000x760 scene to the canvas, as the tree is drawn."""
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        s = min(w / 1000, h / 760)
        return s, (w - 1000 * s) / 2, (h - 760 * s) / 2

    def drop_acorns(self, n: int = 1) -> None:
        """Acorns fall from the crown to the ground."""
        if self.geom is None or self.busy:
            return
        s, ox, oy = self._scene_scale()
        x0, y0, x1, y1 = self.geom.crown
        rng = random.Random()
        for k in range(min(n, 12)):
            x = ox + rng.uniform(x0 + 20, max(x0 + 21, x1 - 20)) * s
            y = oy + rng.uniform(y0, (y0 + y1) / 2) * s
            ground = oy + 650 * s + rng.uniform(-4, 6)
            self._fall(x, y, ground, max(4, 9 * s), delay=k * 120)

    def _fall(self, x, y, ground, r, delay=0):
        tag = f"fx_{id(self)}_{random.random()}"

        def make():
            c = self.canvas
            c.create_oval(x - r * 0.75, y - r * 0.2, x + r * 0.75, y + r * 1.2, fill="#a0642d", outline="#6b4220",
                          tags=("fx", tag))
            c.create_oval(x - r * 0.95, y - r * 0.75, x + r * 0.95, y - r * 0.05, fill="#6b4a2b", outline="",
                          tags=("fx", tag))
            move(0, 0.0)

        def move(i, vy):
            if not self.winfo_exists():
                return
            vy = vy + 1.4
            coords = self.canvas.coords(tag)
            if not coords:
                return
            if coords[3] + vy >= ground or i > 60:
                self.canvas.move(tag, 0, max(0, ground - coords[3]))
                self.after(900, lambda: self.canvas.delete(tag))
                return
            self.canvas.move(tag, math.sin(i / 3) * 0.8, vy)
            self.after(16, lambda: move(i + 1, vy))

        self.after(delay, make)

    def falling_leaves(self, n: int = 6) -> None:
        """A few brown leaves drift down from a wilting tree (HLT-05)."""
        if self.geom is None or self.busy:
            return
        s, ox, oy = self._scene_scale()
        x0, y0, x1, y1 = self.geom.crown
        rng = random.Random()
        for k in range(n):
            x = ox + rng.uniform(x0, x1) * s
            y = oy + rng.uniform(y0, y1 - 40) * s
            tag = f"leaf_{rng.random()}"
            self.canvas.create_oval(x - 5, y - 3, x + 5, y + 3, fill=rng.choice(["#8a5a2b", "#a0522d", "#b8860b"]),
                                    outline="", tags=("fx", tag))
            ground = oy + 655 * s

            def drift(tag=tag, i=0, phase=rng.random() * 6):
                if not self.winfo_exists():
                    return
                c = self.canvas.coords(tag)
                if not c or c[3] >= ground or i > 200:
                    self.after(600, lambda: self.canvas.delete(tag))
                    return
                self.canvas.move(tag, math.sin(i / 6 + phase) * 1.6, 1.6)
                self.after(30, lambda: drift(tag, i + 1, phase))

            self.after(k * 250, drift)
