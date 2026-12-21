#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render_png.py — растровый предпросмотр лиц (Pillow), без GUI.

Нужен, чтобы увидеть результат там, где нет tkinter/дисплея (например, сервер),
и чтобы быстро сравнивать стили. Рисование берётся из ui/face.py.

Запуск:
    python ui/render_png.py
Вывод (в ui/):
    preview_cartoon.png   — галерея настроений, стиль «мультик»
    preview_lowpoly.png   — галерея настроений, стиль «низкополигональный»
    preview_chat.png      — раскладка «лицо слева, текст отзыва справа»
"""

import os
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import face  # noqa: E402

HERE = os.path.dirname(__file__)
BG = "#1c1f2b"
PANEL = "#232735"
WHITE = "#fbeff0"
HINT = "#9fb0c8"


def load_font(size, bold=False):
    names = [
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


class PillowAdapter:
    def __init__(self, draw):
        self.d = draw

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width=1):
        self.d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                       fill=fill, outline=outline, width=max(1, int(width)))

    def polygon(self, pts, fill=None, outline=None, width=1):
        if fill:
            self.d.polygon(pts, fill=fill)
        if outline:
            self.d.line(list(pts) + [pts[0]], fill=outline, width=max(1, int(width)),
                        joint="curve")

    def line(self, pts, fill, width=1):
        self.d.line(list(pts), fill=fill, width=max(1, int(width)), joint="curve")

    def text(self, cx, cy, s, fill, size=12, bold=False, anchor="center"):
        f = load_font(int(size), bold)
        self.d.text((cx, cy), s, fill=fill, font=f, anchor="mm")


def gallery(style, path):
    cols, rows = 3, 3
    cw, ch = 300, 396
    img = Image.new("RGB", (cols * cw, rows * ch), BG)
    d = ImageDraw.Draw(img)
    ad = PillowAdapter(d)
    font = load_font(18, bold=True)
    for i, (name, cfg) in enumerate(face.MOODS.items()):
        e, o, s = cfg[0], cfg[1], cfg[2]
        orn = cfg[3] if len(cfg) > 3 else None
        ov = cfg[4] if len(cfg) > 4 else None
        cx = (i % cols) * cw + cw // 2
        cy = (i // cols) * ch + 178
        face.draw(ad, e, o, s, style=style, cx=cx, cy=cy, scale=0.56,
                  ornament=orn, overrides=ov)
        d.text((cx, (i // cols) * ch + 356), name, fill=WHITE,
               font=load_font(20, bold=True), anchor="mm")
    img.save(path)
    return path


def wrap(text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getlength(t) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def chat_preview(path):
    W, H = 1000, 620
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([370, 0, W, H], fill=PANEL)
    ad = PillowAdapter(d)
    face.draw(ad, 0.72, 0.28, 0.5, style="cartoon", cx=188, cy=330, scale=0.80,
              ornament="none")
    d.text((188, 24), "критик «с хвостиками»", fill=WHITE,
           font=load_font(15, True), anchor="mm")

    d.text((398, 30), "Отзыв критика", fill=WHITE, font=load_font(18, True))
    body = ("Ой! Всю дорогу хихикала, а потом как ахнула! "
            "Закладка (чихнул) → расплата (умер). Идеально! "
            "Но зачем столько про «Корневильские колокола» в начале? "
            "…я не отстану, пока не разберёмся.")
    f = load_font(16)
    y = 70
    for line in wrap(body, f, W - 398 - 40):
        d.text((398, y), line, fill=WHITE, font=f)
        y += 26
    d.line([398, y + 12, W - 30, y + 12], fill="#333a4d")
    d.text((398, y + 40), "энтузиазм ●●●●○   обидчивость ●●○○○   язвительность ●●●○○",
           fill=HINT, font=load_font(14))
    img.save(path)
    return path


if __name__ == "__main__":
    print(gallery("cartoon", os.path.join(HERE, "preview_cartoon.png")))
    print(gallery("lowpoly", os.path.join(HERE, "preview_lowpoly.png")))
    print(chat_preview(os.path.join(HERE, "preview_chat.png")))
