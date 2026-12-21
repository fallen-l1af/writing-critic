#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Шаблон листа эмоций (ui/sheets_template.png) — в ТОМ ЖЕ оформлении, что листы-рендеры.

Раскладка общая (`ui/sheet_layout.py`), поэтому готовый шаблон можно наполнить своими
картинками и сразу положить в `ui/sheets/rendered/`:

  1. Откройте `ui/sheets_template.png` в редакторе.
  2. Вставьте свою картинку в каждое **пунктирное поле** (7 эмоций × 2 ряда: рядов 0 —
     открытые глаза, ряд 1 — моргание). Рамку/подписи не трогайте — это оформление.
  3. Сохраните PNG и положите в `ui/sheets/rendered/`; рядом положите копию
     `ui/sheets_template.txt` под именем `<имя_листа>.txt` (в файл листа = имя PNG).
     Тогда лист появится в списке «Лист эмоций» под своим именем.

Запуск:  python ui/make_sheet_template.py
Вывод:   ui/sheets_template.png (+ ui/sheets_template.txt)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render_png  # noqa: E402
import sheet_layout as L  # noqa: E402
from sheets import EMOTIONS  # noqa: E402


def build(png_path, txt_path):
    img = L.new_image()
    d = L.draw_chrome(img, "Шаблон листа эмоций (оформление как в ui/sheets/rendered)")
    d.text((L.GAP, 54),
           "Вставьте картинку в каждое пунктирное поле и положите PNG в ui/sheets/rendered/ "
           "(рядом — копия .txt под именем листа).",
           fill=render_png.HINT, font=render_png.load_font(16))
    for row in range(L.ROWS):
        for col, emo in enumerate(EMOTIONS):
            fx0, fy0, fx1, fy1 = L.field_box(col, row)
            cx, cy = (fx0 + fx1) / 2, (fy0 + fy1) / 2
            d.text((cx, cy - 26), "вставьте картинку", fill=render_png.HINT,
                   font=render_png.load_font(30, True), anchor="mm")
            d.text((cx, cy + 22), emo + (" · моргание" if row else ""),
                   fill=render_png.HINT, font=render_png.load_font(22), anchor="mm")
    img.save(png_path)
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write(L.layout_text())
    return png_path


if __name__ == "__main__":
    print(build(os.path.join(HERE, "sheets_template.png"),
                os.path.join(HERE, "sheets_template.txt")))
    print("Раскладка:", L.canvas_size(), "поле:", (L.FIELD_W, L.FIELD_H))
