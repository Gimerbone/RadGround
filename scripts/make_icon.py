"""The app icon in every size Windows asks for, and the full logo for dark backgrounds.

    uv run python scripts/make_icon.py

Both start from the owner's logos: ``icons/logo.webp`` and ``docs/images/radground.png``.

From 40 pixels on the icon is the logo itself. Below that the ribs are only noise, so the title
bar and the taskbar get the same R with a plain X-ray blue, a spine and a thicker box.
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO = Path(__file__).parents[1]
ICONS = REPO / "app/src-tauri/icons"
FULL = REPO / "docs/images/radground.png"
WHOLE = (40, 48, 64, 96, 128, 256)
# In whole pixels, so that the edges stay sharp: spine, box, and how thick the box is drawn.
SMALL = {
    16: ((6, 3, 8, 10), (9, 4, 13, 8), 1),
    20: ((7, 3, 9, 12), (11, 5, 16, 10), 1),
    24: ((9, 4, 11, 15), (13, 6, 19, 12), 1),
    32: ((12, 5, 15, 20), (17, 8, 25, 16), 2),
}
BLUER = (0.35, 0.75, 0.95)
BONE, CYAN = (190, 228, 247), (125, 247, 246)


def simplified(logo: Image.Image, size: int) -> Image.Image:
    side = logo.width
    solid = np.asarray(logo.getchannel("A"), dtype=float)[..., None] / 255
    colour = np.asarray(logo.convert("RGB"), dtype=float) * solid
    # The colours without the white of the bones, dark enough for the box to stand out.
    blur = [
        np.asarray(Image.fromarray(np.uint8(x)).filter(ImageFilter.GaussianBlur(side / 14)), float)
        for x in (colour, solid.repeat(3, 2) * 255)
    ]
    smooth = np.clip(blur[0] / np.maximum(blur[1], 1) * 255 * BLUER, 0, 255)
    # The leg keeps its two sharp stripes.
    leg = np.zeros((side, side), bool)
    leg[int(side * 0.66) :, int(side * 0.3) :] = True
    smooth[leg] = np.asarray(logo.convert("RGB"), dtype=float)[leg]
    plain = Image.fromarray(np.uint8(smooth))
    pen = ImageDraw.Draw(plain)

    pixel = side / size
    spine, box, thick = SMALL[size]
    (x0, y0, x1, y1), (u0, v0, u1, v1) = ([n * pixel for n in r] for r in (spine, box))
    pen.rectangle((x0, y0, x1 - 1, y1 - 1), fill=BONE)
    pen.rectangle((u0, v0, u1 - 1, v1 - 1), outline=CYAN, width=round(thick * pixel))
    plain.putalpha(logo.getchannel("A"))
    return plain.resize((size, size), Image.BOX)


def draw(logo: Image.Image, size: int) -> Image.Image:
    if size in SMALL:
        return simplified(logo, size)
    return logo.resize((size, size), Image.LANCZOS)


def ico(pictures: list[Image.Image]) -> bytes:
    """Written here, because Pillow would make all sizes from one picture."""
    bodies = []
    for picture in pictures:
        body = io.BytesIO()
        picture.save(body, "PNG", optimize=True)
        bodies.append(body.getvalue())
    head, at = struct.pack("<HHH", 0, 1, len(pictures)), 6 + 16 * len(pictures)
    for picture, body in zip(pictures, bodies, strict=True):
        side = picture.width % 256  # 256 is written as 0
        head += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(body), at)
        at += len(body)
    return head + b"".join(bodies)


def for_dark(full: Image.Image) -> Image.Image:
    """Navy letters are lost on a dark page, so they get light colours. The mark stays."""
    pixels = np.asarray(full).copy()
    # Where the owner's picture has "Rad", "Ground" and the line below them.
    pixels[:230, 372:756, :3] = (236, 244, 250)
    pixels[:230, 756:, :3] = (88, 184, 226)
    pixels[230:, 372:, :3] = (178, 203, 219)
    return Image.fromarray(pixels)


if __name__ == "__main__":
    logo = Image.open(ICONS / "logo.webp").convert("RGBA")
    (ICONS / "icon.ico").write_bytes(ico([draw(logo, size) for size in (*SMALL, *WHOLE)]))
    dark = for_dark(Image.open(FULL).convert("RGBA"))
    dark.save(FULL.with_name("radground-dark.png"), optimize=True)
    # The home screen shows the mark and the name, without the line below. A sharper mark, too.
    name = dark.crop((372, 60, dark.width, 215))
    mark = logo.crop(logo.getbbox())
    mark = mark.resize((round(mark.width * 225 / mark.height), 225), Image.LANCZOS)
    brand = Image.new("RGBA", (mark.width + 28 + name.width, 225))
    brand.paste(mark, (0, 0))
    brand.paste(name, (mark.width + 28, (225 - name.height) // 2))
    brand.thumbnail((brand.width, 108), Image.LANCZOS)
    brand.save(REPO / "app/src/assets/radground.webp", quality=92, method=6)
