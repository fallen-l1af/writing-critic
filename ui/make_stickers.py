#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Стикерпак для Telegram из листов эмоций (по умолчанию — cartoonish_2).

Делает PNG 512×512 с прозрачным фоном (требование Telegram для статичных стикеров),
обрезая по содержимому и вписывая в квадрат с полями. Плюс лист-превью и WEBP-вариант.

Запуск:  python ui/make_stickers.py [cartoonish_1|cartoonish_2] [out_dir]
Вывод:   ui/stickers/<лист>/<эмоция>.png (512×512), .webp, и _preview.png

Как загрузить: см. docs/STICKERS.md (через @Stickers в Telegram).
"""

import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import face  # noqa: E402
import face2  # noqa: E402
import render_png  # noqa: E402

MODS = {"cartoonish_1": face, "cartoonish_2": face2}
SIZE = 512          # размер стикера (Telegram: 512×512)
MARGIN = 28         # поля внутри квадрата
SCALE = 0.62        # масштаб лица при рендере «с запасом» (потом обрежем по bbox)
CANVAS = 1400       # рабочий холст


def render_one(mod, name, blink=False):
    """RGBA-картинка эмоции с прозрачным фоном (обрезана по содержимому)."""
    cfg = mod.MOODS[name]
    im = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    mod.draw(render_png.PillowAdapter(d), cfg[0], cfg[1], cfg[2],
             cx=CANVAS / 2, cy=CANVAS / 2, scale=SCALE,
             ornament=cfg[3], overrides=cfg[4] if len(cfg) > 4 else None,
             blink=blink)
    bb = im.getbbox()
    if bb:
        im = im.crop(bb)
    return im


def fit_square(im, size=SIZE, margin=MARGIN):
    """Вписать картинку в квадрат size×size с полями, сохранив пропорции."""
    box = size - 2 * margin
    w, h = im.size
    k = min(box / w, box / h)
    nw, nh = max(1, int(round(w * k))), max(1, int(round(h * k)))
    im = im.resize((nw, nh), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(im, ((size - nw) // 2, (size - nh) // 2))
    return out


def build(sheet="cartoonish_2", out_dir=None):
    mod = MODS.get(sheet, face2)
    out_dir = out_dir or os.path.join(HERE, "stickers", sheet)
    os.makedirs(out_dir, exist_ok=True)
    made = []
    for name in mod.MOODS:
        st = fit_square(render_one(mod, name))
        png = os.path.join(out_dir, f"{name}.png")
        st.save(png)
        st.save(os.path.join(out_dir, f"{name}.webp"), "WEBP", lossless=True, quality=95)
        made.append((name, st))
    # лист-превью на тёмном фоне (для просмотра)
    cols = 4
    rows = (len(made) + cols - 1) // cols
    prev = Image.new("RGB", (cols * SIZE, rows * SIZE), render_png.BG)
    for i, (name, st) in enumerate(made):
        x, y = (i % cols) * SIZE, (i // cols) * SIZE
        prev.paste(st, (x, y), st)
        ImageDraw.Draw(prev).text((x + 12, y + 10), name, fill=render_png.WHITE,
                                  font=render_png.load_font(26, bold=True))
    prev.save(os.path.join(out_dir, "_preview.png"))
    return out_dir, [n for n, _ in made]


if __name__ == "__main__":
    sheet = sys.argv[1] if len(sys.argv) > 1 else "cartoonish_2"
    out = sys.argv[2] if len(sys.argv) > 2 else None
    d, names = build(sheet, out)
    print(d)
    print("stickers:", ", ".join(names))
