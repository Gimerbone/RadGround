"""Draws a made-up "chest" for trying the app. Nothing in it comes from a real X-ray.

    uv run --no-project --with pillow python app/scripts/synthetic.py OUT.png

The white frame is where mock finding F1 (pleural effusion) must land. The dark "L" is the
patient's left, on the right of the picture.
"""

import sys

from PIL import Image, ImageDraw, ImageFilter

W, H = 1000, 1200
image = Image.new("L", (W, H), 70)
draw = ImageDraw.Draw(image)
draw.ellipse((90, 120, 910, 1350), fill=130)
draw.ellipse((170, 220, 470, 980), fill=35)
draw.ellipse((540, 220, 840, 980), fill=35)
draw.rectangle((480, 100, 530, 1100), fill=165)
draw.ellipse((400, 600, 760, 950), fill=175)
for y in range(240, 960, 80):
    draw.arc((150, y, 860, y + 200), 190, 350, fill=95, width=9)
image = image.filter(ImageFilter.GaussianBlur(7))
draw = ImageDraw.Draw(image)
draw.rectangle((140, 744, 400, 1008), outline=255, width=2)
draw.text((880, 40), "L", fill=255, font_size=70)
draw.text((330, 1130), "GAMBAR SINTETIS", fill=255, font_size=40)
image.save(sys.argv[1])
