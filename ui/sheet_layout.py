# -*- coding: utf-8 -*-
"""Общая раскладка листов эмоций: ОДИНАКОВАЯ для шаблона и для рендеров.

Лист — один PNG: 7 кадров-эмоций в ряд; рядко́в два (ряд 0 — открытые глаза,
ряд 1 — моргание). У кадра золотая рамка, пунктирное «поле вывода» (то, что показывает
UI) и подпись. Геометрию и текст сайдкара задаёт этот модуль, поэтому пользователь
может наполнить шаблон своими картинками и сразу положить его в ui/sheets/rendered/.

Кадр «поля» = `540×450` при `FACE_SCALE=1.0` — номинальный бокс процедурного лица,
поэтому лицо в UI того же размера, что у `cartoonish_1/2`.
"""

import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render_png  # noqa: E402
from sheets import EMOTIONS  # noqa: E402

# --- геометрия (в пикселях PNG)
FIELD_W, FIELD_H = 540, 450        # «поле вывода» (берёт UI)
M = 40                             # отступ рамки ОТ поля
CELL_W, CELL_H = FIELD_W + 2 * M, FIELD_H + 2 * M
GAP = 28                           # зазор между кадрами
TITLE_H, LABEL_H = 78, 70
ROWS = 2                           # 0 — открытые глаза, 1 — моргание
COLS = len(EMOTIONS)
FACE_SCALE = 1.0

FRAME = "#e8c34a"
DASH = "#7f8aa6"


def canvas_size():
    W = COLS * CELL_W + (COLS - 1) * GAP
    H = TITLE_H + ROWS * (CELL_H + LABEL_H + GAP)
    return W, H


def frame_box(col, row):
    x0 = col * (CELL_W + GAP)
    y0 = TITLE_H + row * (CELL_H + LABEL_H + GAP)
    return (x0, y0, x0 + CELL_W, y0 + CELL_H)


def field_box(col, row):
    x0, y0, _, _ = frame_box(col, row)
    return (x0 + M, y0 + M, x0 + M + FIELD_W, y0 + M + FIELD_H)


def field_rect(col, row):
    """«Поле вывода» как (x, y, w, h) — формат, который ждёт ui/sheets.py."""
    x0, y0, _, _ = frame_box(col, row)
    return (x0 + M, y0 + M, FIELD_W, FIELD_H)


def new_image():
    return Image.new("RGB", canvas_size(), render_png.BG)


def _dashed(d, box, color, width=6, dash=18, gap=12):
    x0, y0, x1, y1 = box
    for x in range(x0, x1, dash + gap):
        d.line([x, y0, min(x + dash, x1), y0], fill=color, width=width)
        d.line([x, y1, min(x + dash, x1), y1], fill=color, width=width)
    for y in range(y0, y1, dash + gap):
        d.line([x0, y, x0, min(y + dash, y1)], fill=color, width=width)
        d.line([x1, y, x1, min(y + dash, y1)], fill=color, width=width)


def paste_face(img, col, row, mod, cfg):
    """Нарисовать лицо эмоции `cfg` в кадр (col, row) — в размер «поля»."""
    fx0, fy0, fx1, fy1 = field_box(col, row)
    sub = Image.new("RGB", (FIELD_W, FIELD_H), render_png.BG)
    mod.draw(render_png.PillowAdapter(ImageDraw.Draw(sub)),
             cfg[0], cfg[1], cfg[2], cx=FIELD_W / 2, cy=FIELD_H / 2,
             scale=FACE_SCALE, ornament=cfg[3],
             overrides=cfg[4] if len(cfg) > 4 else None,
             blink=(row == 1))
    img.paste(sub, (fx0, fy0))


def draw_chrome(img, title):
    """Рамка, пунктирное поле и подписи — ОДИНАКОВО у шаблона и рендеров."""
    d = ImageDraw.Draw(img)
    d.text((GAP, 26), title, fill=render_png.WHITE,
           font=render_png.load_font(34, True))
    for row in range(ROWS):
        for col, emo in enumerate(EMOTIONS):
            fx0, fy0, fx1, fy1 = field_box(col, row)
            bx0, by0, bx1, by1 = frame_box(col, row)
            _dashed(d, [fx0 - 8, fy0 - 8, fx1 + 8, fy1 + 8], DASH)
            d.rectangle([bx0, by0, bx1, by1], outline=FRAME, width=6)
            d.text(((bx0 + bx1) / 2, by1 + LABEL_H / 2 - 6),
                   emo + (" · моргание" if row == 1 else ""), fill=render_png.WHITE,
                   font=render_png.load_font(28, True), anchor="mm")
    return d


def layout_text():
    """Содержимое сайдкара `<имя>.txt` (читает ui/sheets.py)."""
    return (
        "# Раскладка листа-рендера (читает ui/sheets.py). "
        "Ряд 0 — открытые глаза, ряд 1 — моргание.\n"
        "cols: %d\nrows: %d\norigin: 0,%d\ncell: %dx%d\npitch: %dx%d\nfield: %d,%d,%d,%d\n"
        % (COLS, ROWS, TITLE_H, CELL_W, CELL_H, CELL_W + GAP, CELL_H + LABEL_H + GAP,
           M, M, FIELD_W, FIELD_H))
