#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Стикерпак для Telegram из листов эмоций (по умолчанию — cartoonish_2).

Формат стикера — как у листа-рендера: лицо в «поле» + пунктир вокруг поля + золотая
рамка кадра + подпись; фон — тёмный (BG, как в предпросмотрах). Для каждой эмоции — две версии:
с открытыми глазами и с закрытыми (мигание). Выход — PNG 512×512 (RGBA) и лист-превью.

Запуск:  python ui/make_stickers.py [cartoonish_1|cartoonish_2] [out_dir]
Вывод:   ui/stickers/<лист>/<эмоция>.png, <эмоция>_blink.png, _preview.png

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
import sheet_layout as L  # noqa: E402

MODS = {"cartoonish_1": face, "cartoonish_2": face2}
SIZE = 512          # размер стикера (Telegram: 512×512)
COVER = 100         # обложка набора (Telegram: 100×100 PNG)
COVER_SS = 4        # супер-сэмплинг обложки (рисуем крупнее, потом уменьшаем)
BG = render_png.BG  # фон стикера (тёмный, как в предпросмотрах)
MARGIN = 20         # поля внутри квадрата
LABEL_H = 58        # полоса под подписью под кадром


def render_one(mod, name, blink=False):
    """Кадр стикера: прозрачный фон, поле с лицом, пунктир, рамка, подпись."""
    cfg = mod.MOODS[name]
    canvas = Image.new("RGBA", (L.CELL_W, L.CELL_H + LABEL_H), (0, 0, 0, 0))
    sub = Image.new("RGBA", (L.FIELD_W, L.FIELD_H), (0, 0, 0, 0))
    mod.draw(render_png.PillowAdapter(ImageDraw.Draw(sub)),
             cfg[0], cfg[1], cfg[2], cx=L.FIELD_W / 2, cy=L.FIELD_H / 2,
             scale=L.FACE_SCALE, ornament=cfg[3],
             overrides=cfg[4] if len(cfg) > 4 else None, blink=blink)
    canvas.alpha_composite(sub, (L.M, L.M))
    d = ImageDraw.Draw(canvas)
    # пунктир вокруг поля (как в листе) и золотая рамка кадра
    L._dashed(d, [L.M - 8, L.M - 8, L.M + L.FIELD_W + 8, L.M + L.FIELD_H + 8],
              L.DASH, width=6, dash=18, gap=12)
    d.rectangle([0, 0, L.CELL_W - 1, L.CELL_H - 1], outline=L.FRAME, width=6)
    d.text((L.CELL_W / 2, L.CELL_H + LABEL_H / 2 - 4),
           name + (" · мигание" if blink else ""),
           fill=render_png.WHITE, font=render_png.load_font(34, True), anchor="mm")
    return canvas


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


def build_cover(out_dir):
    """Обложка набора 100×100: фон, рамка, пунктир и орнаменты по спирали из центра."""
    import math as _m
    big = COVER * COVER_SS
    canvas = Image.new("RGB", (big, big), BG)
    d = ImageDraw.Draw(canvas)
    pt = face._Painter(render_png.PillowAdapter(d), big / 2, big / 2, COVER_SS * 0.95)
    inset_f, inset_d = int(big * 0.035), int(big * 0.16)
    # поле внутри пунктира в координатах «лица» (pt.s = COVER_SS*0.95)
    lim = (big / 2 - inset_d) / pt.s * 0.86          # радиус, куда помещаем орнаменты
    kinds = ["star", "spiral", "heart", "star", "spiral", "heart", "star", "spiral"]
    n = len(kinds)
    for i, kind in enumerate(kinds):
        t = i / (n - 1)
        ang = -_m.pi / 2 + i * 2.35                  # закрутка по спирали
        rad = lim * (0.24 + 0.76 * t)
        x, y = rad * _m.cos(ang), rad * _m.sin(ang)
        r = 6.5 + 3.0 * (1 - t)                      # к центру крупнее
        if kind == "star":
            face._star(pt, x, y, r, face.SPARK)
        elif kind == "heart":
            face._heart(pt, x, y, r * 0.9, face.HEART)
        else:
            face._spiral(pt, x, y, r * 0.95, face.SPARK, width=1.6)
    L._dashed(d, [inset_d, inset_d, big - inset_d, big - inset_d], L.DASH,
              width=int(big * 0.012), dash=int(big * 0.05), gap=int(big * 0.035))
    d.rectangle([inset_f, inset_f, big - 1 - inset_f, big - 1 - inset_f],
                outline=L.FRAME, width=int(big * 0.016))
    canvas = canvas.resize((COVER, COVER), Image.LANCZOS)
    path = os.path.join(out_dir, "_cover.png")
    canvas.save(path)
    return path


def build(sheet="cartoonish_2", out_dir=None):
    mod = MODS.get(sheet, face2)
    out_dir = out_dir or os.path.join(HERE, "stickers", sheet)
    os.makedirs(out_dir, exist_ok=True)
    made = []
    for name in mod.MOODS:
        for blink in (False, True):
            st = fit_square(render_one(mod, name, blink=blink))
            bg = Image.new("RGB", st.size, BG)          # непрозрачный фон
            bg.paste(st, (0, 0), st)
            suffix = "_blink" if blink else ""
            bg.save(os.path.join(out_dir, f"{name}{suffix}.png"))
            made.append((name + (" · мигание" if blink else ""), bg))
    cols = 4
    rows = (len(made) + cols - 1) // cols
    prev = Image.new("RGB", (cols * SIZE, rows * SIZE), render_png.BG)
    for i, (name, st) in enumerate(made):
        x, y = (i % cols) * SIZE, (i // cols) * SIZE
        prev.paste(st, (x, y))
    prev.save(os.path.join(out_dir, "_preview.png"))
    build_cover(out_dir)
    return out_dir, [n for n, _ in made]


if __name__ == "__main__":
    sheet = sys.argv[1] if len(sys.argv) > 1 else "cartoonish_2"
    out = sys.argv[2] if len(sys.argv) > 2 else None
    d, names = build(sheet, out)
    print(d)
    print("stickers:", len(names), "|", ", ".join(names))
