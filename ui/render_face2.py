#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Рендер галереи АНАТОМИЧНОГО персонажа (ui/face2.py) в ui/preview_face2.png.

Рендерится в ВЫСОКОМ разрешении (SCALE×): картинка крупная и гладкая. UI встроенно
уменьшает её под нужный размер (`sheets.downscale`), так что лист эмоций годится
и для окна, и для чата.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PIL import Image, ImageDraw  # noqa: E402

import face2  # noqa: E402
import render_png  # noqa: E402

SCALE = 4                       # множитель разрешения галереи
CW, CH = 300, 400               # логический размер ячейки (до умножения)


def gallery(path, cols=3, scale=SCALE):
    rows = (len(face2.MOODS) + cols - 1) // cols
    cw, ch = CW * scale, CH * scale
    img = Image.new("RGB", (cols * cw, rows * ch), render_png.BG)
    d = ImageDraw.Draw(img)
    ad = render_png.PillowAdapter(d)
    font = render_png.load_font(20 * scale, bold=True)
    for i, (name, cfg) in enumerate(face2.MOODS.items()):
        e, o, s = cfg[0], cfg[1], cfg[2]
        orn = cfg[3] if len(cfg) > 3 else None
        ov = cfg[4] if len(cfg) > 4 else None
        cx = (i % cols) * cw + cw // 2
        cy = (i // cols) * ch + int(175 * scale)
        face2.draw(ad, e, o, s, cx=cx, cy=cy, scale=0.60 * scale,
                   ornament=orn, overrides=ov)
        d.text((cx, (i // cols) * ch + int(362 * scale)), name,
               fill=render_png.WHITE, font=font, anchor="mm")
    img.save(path)
    return path


if __name__ == "__main__":
    print(gallery(os.path.join(HERE, "preview_face2.png")))
