# -*- coding: utf-8 -*-
"""Листы эмоций: файловые PNG-наборы и отрендеренные листы.

Доступные листы (в UI): отрендеренные (`ui/sheets/rendered/*.png`, имя = имя файла)
и кастомные папки (`ui/sheets/<имя>/` с `sheet.txt` и PNG на каждую эмоцию, образец —
`ui/sheets/_template/`). Процедурные листы (`cartoonish_1`/`cartoonish_2`) больше НЕ
выбираются в UI: они остаются в коде (`ui/face.py`/`face2.py`) как источник для рендера
(`ui/render_sheets.py`). См. DECISIONS D-77.

Файловый лист: папка `ui/sheets/<имя>/` — PNG на каждую эмоцию (имя файла = имя эмоции,
напр. «восторг.png»); моргание — `<эмоция>_blink.png`.

Отрендеренный лист: один PNG в `ui/sheets/rendered/` (раскладка — `ui/sheet_layout.py`).
UI режет кадр по `rects` и уменьшает встроенно (`downscale`/`display_image`).
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
SHEETS_DIR = HERE / "sheets"
RENDERED_DIR = SHEETS_DIR / "rendered"
EMOTIONS = ["восторг", "умилена", "внимательна", "скептична",
            "придирчива", "обижена", "задумчива", "озорство"]


def _rendered_files():
    if not RENDERED_DIR.exists():
        return {}
    return {p.stem: p for p in sorted(RENDERED_DIR.glob("*.png"))}


def _custom_dirs():
    if not SHEETS_DIR.exists():
        return []
    return [d for d in sorted(SHEETS_DIR.iterdir())
            if d.is_dir() and d.name != "rendered" and not d.name.startswith("_")
            and (d / "sheet.txt").exists()]


def list_sheets():
    """Листы для выбора в UI: отрендеренные + кастомные папки (без процедурных)."""
    names = list(_rendered_files())
    for d in _custom_dirs():
        if d.name not in names:
            names.append(d.name)
    return names


def default_name():
    """Лист по умолчанию: предпочтительный рендер, иначе первый доступный."""
    names = list_sheets()
    for pref in ("cartoonish_2_render", "cartoonish_1_render"):
        if pref in names:
            return pref
    return names[0] if names else ""


def _read_meta(p):
    meta = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta


def load(name):
    rendered = _rendered_files()
    if name in rendered:
        return _load_rendered(name, rendered[name])
    d = SHEETS_DIR / name
    if not d.exists() or not (d / "sheet.txt").exists():
        name = default_name()                         # процедурные в UI не используются
        if not name:
            return {"name": "", "kind": "images", "meta": {}, "images": {},
                    "images_blink": {}, "rects": {}, "rects_blink": {}, "moods": {}}
        rendered = _rendered_files()
        if name in rendered:
            return _load_rendered(name, rendered[name])
        d = SHEETS_DIR / name
    meta = _read_meta(d / "sheet.txt") if (d / "sheet.txt").exists() else {}
    images = {p.stem: str(p) for p in sorted(d.glob("*.png")) if not p.stem.endswith("_blink")}
    blink = {p.stem[:-6]: str(p) for p in sorted(d.glob("*_blink.png"))}
    return {"name": name, "kind": "images", "meta": meta, "images": images,
            "images_blink": blink, "rects": {}, "rects_blink": {},
            "moods": {k: None for k in images}}


def _load_rendered(name, path):
    """Лист-полоса: 7 кадров-эмоций. Раскладку берём из сайдкара `<имя>.txt`
    (`cols/rows/origin/cell/pitch/field`); ряд 0 — открытые глаза, ряд 1 — моргание.
    Без сайдкара — 7 равных колонок (моргание недоступно)."""
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
    side = path.with_suffix(".txt")
    meta = _read_meta(side) if side.exists() else {}
    rects = _grid_rects(meta, row=0)
    rects_blink = _grid_rects(meta, row=1) if meta.get("rows") else None
    if not rects:                                  # нет сайдкара — пробуем стандартную раскладку
        std = _standard_rects(w, h)
        if std:
            rects, rects_blink = std
        else:                                      # иначе — 7 равных колонок (без моргания)
            cw = max(1, w // len(EMOTIONS))
            rects = {e: (i * cw, 0, cw, h) for i, e in enumerate(EMOTIONS)}
    images = {e: str(path) for e in EMOTIONS}
    return {"name": name, "kind": "images", "meta": {"rendered": True, **meta},
            "images": images, "rects": rects,
            "images_blink": images if rects_blink else {},
            "rects_blink": rects_blink or {},
            "moods": {e: None for e in EMOTIONS}}


def _standard_rects(w, h):
    """Раскладка по умолчанию (как у шаблона/рендеров), если картинка совпала по размеру."""
    try:
        import sheet_layout as L
    except Exception:
        return None
    if (w, h) != L.canvas_size():
        return None
    rects = {e: L.field_rect(c, 0) for c, e in enumerate(EMOTIONS)}
    rects_blink = {e: L.field_rect(c, 1) for c, e in enumerate(EMOTIONS)}
    return rects, rects_blink


def _pair(s):
    v = [int(float(t)) for t in s.replace("x", ",").split(",")]
    return v[0], v[1]


def _grid_rects(meta, row=0):
    """Прямоугольники «поля вывода» для ряда `row` по раскладке сайдкара или None."""
    try:
        cols = int(meta["cols"])
        ox, oy = _pair(meta.get("origin", "0,0"))
        fx, fy, fw, fh = (int(float(t)) for t in meta["field"].replace("x", ",").split(","))
        if "pitch" in meta:
            px, py = _pair(meta["pitch"])
        else:
            cw, ch = _pair(meta["cell"])
            px, py = cw + int(meta.get("gap", 0)), ch + int(meta.get("gap", 0))
    except Exception:
        return None
    rects = {}
    for i, e in enumerate(EMOTIONS):
        c = i % cols
        rects[e] = (ox + c * px + fx, oy + row * py + fy, fw, fh)
    return rects


def face_image(sh, name, blink=False):
    """(path, rect) картинки лица для `name` с учётом моргания (или None)."""
    if blink and sh.get("rects_blink"):
        path = sh.get("images_blink", {}).get(name) or sh.get("images", {}).get(name)
        rect = sh["rects_blink"].get(name) or sh.get("rects", {}).get(name)
    else:
        path = sh.get("images", {}).get(name)
        rect = sh.get("rects", {}).get(name)
    if rect is None:
        rect = field_rect(sh.get("meta"))
    return (path, rect) if path else None





def field_rect(meta):
    """Прямоугольник «поля вывода» из sheet.txt (`field: x,y,w,h`) или None.

    Рамка картинки лежит ЗА пределами поля: UI показывает только `field`.
    """
    v = (meta or {}).get("field")
    if not v:
        return None
    try:
        x, y, w, h = (int(float(t)) for t in v.replace(" ", "").split(","))
        return (x, y, w, h) if w > 0 and h > 0 else None
    except Exception:
        return None


def downscale(im, box):
    """Встроенный даунскейлер: уменьшить PIL-картинку под `box` (w, h), сохранив
    пропорции, качественным фильтром (LANCZOS). Вверх не растягивает."""
    from PIL import Image
    bw, bh = max(1, int(box[0])), max(1, int(box[1]))
    w, h = im.size
    if w <= 0 or h <= 0:
        return im
    k = min(bw / w, bh / h)
    if k >= 1.0:
        return im
    nw, nh = max(1, int(round(w * k))), max(1, int(round(h * k)))
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
    return im.resize((nw, nh), resample)


def display_image(path, rect, box):
    """Картинка листа для показа: вырезать `rect` (x,y,w,h) и уменьшить под `box`."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if rect:
        x, y, w, h = rect
        im = im.crop((x, y, x + w, y + h))
    return downscale(im, box)


