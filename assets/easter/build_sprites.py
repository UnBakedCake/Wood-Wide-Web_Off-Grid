"""Builds the lumberjack easter-egg sprites from the photo in the repository root.
Run:  python assets/easter/build_sprites.py Siobhan-North.jpeg

lumberjack.png  the cut-out head on a cartoon lumberjack body, facing left (no right arm)
axe_arm.png     the right arm holding an axe, pointing straight up; rotate it about its centre
                (the shoulder) to swing. Its blade faces left, the way it swings."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
SS = 2  # drawn at 2x, then scaled down for smooth edges
W, H = 320, 560
SHOULDER = (196, 232)  # where axe_arm.png's centre goes, in lumberjack.png pixels
ARM_R = 250  # axe_arm.png is a (2*ARM_R) square with the shoulder at its centre

# the outline of the head in the 512 x 512 photo, traced by hand
HEAD = [(106, 120), (116, 72), (152, 30), (205, 8), (265, 2), (320, 12), (370, 40), (405, 80), (425, 125),
        (432, 175), (436, 225), (440, 265), (432, 300), (422, 335), (418, 370), (404, 410), (380, 450),
        (345, 480), (300, 500), (255, 505), (205, 495), (165, 470), (132, 430), (112, 385), (104, 330),
        (104, 270), (104, 200)]

SKIN, SKIN_DARK = "#f1c3a6", "#d9a184"
SHIRT, SHIRT_DARK, SHIRT_LINE = "#c0392b", "#7b1f17", "#e2574a"
JEANS, JEANS_DARK = "#3b5b92", "#2a4270"
BOOT, BELT, OUTLINE = "#4a2f1b", "#3a2a1a", "#2b1d14"


def cut_out_head(photo: Path) -> Image.Image:
    im = Image.open(photo).convert("RGB")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).polygon(HEAD, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(3))
    head = im.convert("RGBA")
    head.putalpha(mask)
    return head.crop(mask.getbbox())


def plaid(size: tuple[int, int], step: int) -> Image.Image:
    """A red-and-black lumberjack check."""
    img = Image.new("RGB", size, SHIRT)
    d = ImageDraw.Draw(img, "RGBA")  # blends the dark bands over the red
    for x in range(0, size[0], step):
        d.rectangle([x, 0, x + step // 2, size[1]], fill=(60, 10, 8, 120))
    for y in range(0, size[1], step):
        d.rectangle([0, y, size[0], y + step // 2], fill=(60, 10, 8, 120))
    for x in range(step // 4, size[0], step):
        d.line([x, 0, x, size[1]], fill=SHIRT_LINE, width=max(1, step // 10))
    return img.convert("RGBA")


def body() -> Image.Image:
    s = SS
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # legs and boots
    for x0 in (108, 168):
        d.rounded_rectangle([x0 * s, 372 * s, (x0 + 50) * s, 506 * s], 10 * s, fill=JEANS, outline=OUTLINE, width=3 * s)
        d.line([(x0 + 25) * s, 390 * s, (x0 + 25) * s, 500 * s], fill=JEANS_DARK, width=2 * s)
        d.rounded_rectangle([(x0 - 14) * s, 496 * s, (x0 + 52) * s, 532 * s], 12 * s, fill=BOOT, outline=OUTLINE,
                            width=3 * s)
    # torso, in check
    torso = [(104, 214), (220, 214), (232, 300), (226, 378), (100, 378), (94, 300)]
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon([(x * s, y * s) for x, y in torso], fill=255)
    img.paste(plaid(img.size, 28 * s), (0, 0), mask)
    d.line([(x * s, y * s) for x, y in torso + torso[:1]], fill=OUTLINE, width=3 * s, joint="curve")
    d.rectangle([100 * s, 360 * s, 226 * s, 380 * s], fill=BELT, outline=OUTLINE, width=2 * s)
    d.rectangle([150 * s, 362 * s, 172 * s, 378 * s], fill="#d4a017", outline=OUTLINE, width=2 * s)
    # neck and the left arm, hanging, with a hand
    d.rounded_rectangle([140 * s, 186 * s, 184 * s, 222 * s], 8 * s, fill=SKIN, outline=SKIN_DARK, width=2 * s)
    d.rounded_rectangle([82 * s, 222 * s, 118 * s, 340 * s], 16 * s, fill=SHIRT_DARK, outline=OUTLINE, width=3 * s)
    d.ellipse([80 * s, 326 * s, 120 * s, 366 * s], fill=SKIN, outline=SKIN_DARK, width=2 * s)
    img = img.resize((W, H), Image.LANCZOS)
    return img


def axe_arm() -> Image.Image:
    """The right arm and axe, pointing up from the shoulder at the image centre."""
    s, c = SS, ARM_R
    img = Image.new("RGBA", (2 * c * s, 2 * c * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    p = lambda x, y: ((c + x) * s, (c + y) * s)  # noqa: E731 — offsets from the shoulder
    # handle, held in the hand at the top of the arm
    d.rounded_rectangle([*p(-7, -228), *p(7, -60)], 6 * s, fill="#a0703c", outline=OUTLINE, width=3 * s)
    # axe head: a steel blade facing left
    d.polygon([p(-6, -230), p(-62, -250), p(-70, -212), p(-62, -176), p(-6, -196)], fill="#9aa5ad",
              outline=OUTLINE, width=3 * s)
    d.polygon([p(-58, -246), p(-70, -212), p(-58, -180), p(-52, -212)], fill="#dfe6ea")
    d.rectangle([*p(-6, -234), *p(14, -192)], fill="#5d6870", outline=OUTLINE, width=3 * s)
    # sleeve and hand
    d.rounded_rectangle([*p(-18, -110), *p(18, 14)], 17 * s, fill=SHIRT_DARK, outline=OUTLINE, width=3 * s)
    d.ellipse([*p(-20, -132), *p(20, -92)], fill=SKIN, outline=SKIN_DARK, width=2 * s)
    return img.resize((2 * c, 2 * c), Image.LANCZOS)


def main(photo: str) -> None:
    head = cut_out_head(Path(photo))
    head = head.resize((int(head.width * 196 / head.height), 196), Image.LANCZOS)
    img = body()
    img.alpha_composite(head, (162 - head.width // 2, 0))
    img.save(HERE / "lumberjack.png", optimize=True)
    axe_arm().save(HERE / "axe_arm.png", optimize=True)
    print("wrote", HERE / "lumberjack.png", "and", HERE / "axe_arm.png")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(HERE.parent.parent / "Siobhan-North.jpeg"))
