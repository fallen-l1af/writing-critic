#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Рендер встроенных листов эмоций в ui/sheets/rendered/ (оформление как в шаблоне).

Каждый лист — один PNG: 7 кадров-эмоций × 2 ряда (открытые глаза / моргание). Раскладку
задаёт `ui/sheet_layout.py` — она ЖЕ используется шаблоном `ui/sheets_template.png`,
поэтому наполненный шаблон можно сразу положить в `ui/sheets/rendered/`. Рядом кладётся
сайдкар `<имя>.txt` с раскладкой. Имя листа = имя файла.

Запуск:  python ui/render_sheets.py
Вывод:   ui/sheets/rendered/cartoonish_1_render.png, cartoonish_2_render.png (+ .txt)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import face  # noqa: E402
import face2  # noqa: E402
import sheet_layout as L  # noqa: E402
from sheets import EMOTIONS, RENDERED_DIR  # noqa: E402

SHEETS = {"cartoonish_1": face, "cartoonish_2": face2}


def render_sheet(name, mod, png_path, txt_path):
    img = L.new_image()
    for row in range(L.ROWS):
        for col, emo in enumerate(EMOTIONS):
            cfg = mod.MOODS.get(emo)
            if cfg:
                L.paste_face(img, col, row, mod, cfg)
    L.draw_chrome(img, f"{name} — лист эмоций (рендер)")
    img.save(png_path)
    txt_path.write_text(L.layout_text(), encoding="utf-8")
    return png_path


def main():
    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    for name, mod in SHEETS.items():
        base = RENDERED_DIR / f"{name}_render"
        print(render_sheet(name, mod, base.with_suffix(".png"), base.with_suffix(".txt")))


if __name__ == "__main__":
    main()
