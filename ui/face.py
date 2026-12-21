# -*- coding: utf-8 -*-
"""
face.py — бэкенд-независимая отрисовка лица персонажа.

Персонаж: девочка-подросток ~16-17, два хвостика, веснушки (типаж Пеппи).

Модуль НЕ зависит от GUI-библиотеки: он вызывает методы «адаптера» (sh),
который умеет рисовать примитивы. Адаптеры:
  - ui/app.py       → окно-приложение (tkinter Canvas)
  - ui/render_png.py → Pillow (растровый предпросмотр)

Контракт адаптера `sh`:
    sh.ellipse(cx, cy, rx, ry, fill=None, outline=None, width=1)
    sh.polygon(points, fill=None, outline=None, width=1)   # points: [(x,y), ...]
    sh.line(points, fill, width=1)                          # points: [(x,y), ...]
    sh.text(cx, cy, s, fill, size=12, bold=False, anchor="center")
"""

import math

# ---------------------------------------------------------------- палитра
SKIN = "#f6d7c0"
SKIN_D = "#e3b79b"
SKIN_L = "#ffe9db"
SKIN_XL = "#fff3ea"
HAIR = "#e2743c"
HAIR_D = "#c15a28"
HAIR_L = "#f2915f"
LINE = "#5b3a2e"
BLUSH = "#f39a9a"
FRE = "#c98b6a"
WIRE = "#96614a"
WHITE = "#fbeff0"
IRIS = "#3a7b8f"
ANGER = "#e2453a"
SPARK = "#ffd35c"
SWEAT = "#7fd0ff"


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _L(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    t = clamp(t)
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(_L(a[i], b[i], t)) for i in range(3))


# Насколько опустить черты лица в овале (≈1/10 высоты овала = 0.2*RY).
FEATURE_DY = 34


def params(enthusiasm, offense, sass):
    """Числовые параметры лица из трёх «ползунков» тона (0..1)."""
    e, o, s = enthusiasm, offense, sass
    p = {}
    p["smile"] = clamp(e * 1.05 - o * 1.15, -1.0, 1.0)
    # Глаза: обида сужает, энтузиазм и язвительность — раскрывают (скептик смотрит
    # широко открытыми глазами). Минимум 0.55 — чтобы глаз вмещал зрачок.
    p["eye_open"] = clamp(1.0 - o * 0.50 + e * 0.10 + s * 0.05, 0.55, 1.20)
    p["blush"] = clamp(e * 0.9)
    p["sparkle"] = clamp((e - 0.55) / 0.45)
    p["anger"] = clamp((o - 0.55) / 0.45)
    p["sweat"] = clamp((o - 0.40) / 0.40) * (1 - p["anger"])
    p["brow_raise"] = e * 10 - o * 4
    p["brow_furrow"] = o * 16
    p["glance"] = clamp((s - 0.5) * 2) * 7
    p["smirk"] = clamp((s - 0.5) * 2)
    # асимметрия бровей: при скепсисе одна вверх, другая вниз
    p["brow_asym"] = clamp((s - 0.5) * 2)
    # скепсис (для «задумчивых» украшений рядом с лицом)
    p["skeptic"] = clamp((s - 0.5) * 2)
    # направление взгляда и раздельный прищур глаз (переопределяются пресетами)
    p["gaze_x"] = 0.0
    p["gaze_y"] = 0.0
    p["squint_l"] = 1.0
    p["squint_r"] = 1.0
    p["mouth_scale"] = 1.0     # ширина рта
    p["brow_inner_up"] = 0.0   # «домиком»: приподнять внутренние концы брови
    p["mouth_open"] = 0.0      # приоткрытый рот (0..1)
    p["mouth_open_width"] = 0.62   # доля ширины рта для открытой полости
    p["tongue"] = 0.0          # высунутый язык (озорство)
    p["brow_pinch"] = 0.0      # сведённые брови (внутренние концы ближе к центру/ниже)
    return p


def _quad(p0, p1, p2, n=16):
    out = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        out.append((x, y))
    return out


class _Painter:
    """Преобразование координат «лица» в экранные (center + scale)."""

    def __init__(self, sh, cx, cy, s):
        self.sh = sh
        self.cx, self.cy, self.s = cx, cy, s

    def X(self, dx):
        return self.cx + dx * self.s

    def Y(self, dy):
        return self.cy + dy * self.s

    def R(self, r):
        return r * self.s

    def ellipse(self, dx, dy, rx, ry, **kw):
        if kw.get("width"):
            kw["width"] = max(1, int(kw["width"] * self.s))
        self.sh.ellipse(self.X(dx), self.Y(dy), self.R(rx), self.R(ry), **kw)

    def polygon(self, pts, **kw):
        if kw.get("width"):
            kw["width"] = max(1, int(kw["width"] * self.s))
        self.sh.polygon([(self.X(x), self.Y(y)) for x, y in pts], **kw)

    def line(self, pts, width, **kw):
        self.sh.line([(self.X(x), self.Y(y)) for x, y in pts],
                     width=max(1, int(width * self.s)), **kw)


def draw(sh, enthusiasm, offense, sass, style="cartoon", cx=300, cy=340, scale=1.0,
         ornament=None, overrides=None, blink=False):
    p = params(enthusiasm, offense, sass)
    if overrides:
        p.update(overrides)
    pt = _Painter(sh, cx, cy, scale)
    if style == "lowpoly":
        _lowpoly(pt, p, ornament, blink)
    else:
        _cartoon(pt, p, ornament, blink)


def _closed_eye(pt, ex, ey, rx, col, width):
    """Закрытый глаз — дуга «веко» (для моргания), эмоция сохраняется."""
    pt.line(_quad((ex - rx * 0.92, ey - 3), (ex, ey + rx * 0.66), (ex + rx * 0.92, ey - 3),
                  n=14), width=width, fill=col)


# =============================== МУЛЬТИК ===============================
def _cartoon(pt, p, ornament=None, blink=False):
    RX, RY = 148, 172
    # хвостики (сначала — за головой)
    for sgn in (-1, 1):
        hx = sgn * (RX + 30)
        pt.ellipse(hx, -18, 52, 64, fill=HAIR, outline=HAIR_D, width=7)
        pt.ellipse(hx, 34, 24, 22, fill=HAIR_L, outline=HAIR_D, width=5)
        # резинка-«хомут» между головой и хвостом
        pt.ellipse(sgn * (RX + 4), -30, 9, 19, fill=HAIR_D)
    # голова
    pt.ellipse(0, 0, RX, RY, fill=SKIN, outline=LINE, width=7)
    # чёлка (плавная, с мягкими фестонами)
    pt.polygon(
        [(-RX, -RY * 0.55), (-RX * 0.6, -RY - 6), (0, -RY - 14),
         (RX * 0.6, -RY - 6), (RX, -RY * 0.55),
         (RX * 0.75, -RY * 0.18), (RX * 0.25, -RY * 0.44), (0, -RY * 0.5),
         (-RX * 0.25, -RY * 0.44), (-RX * 0.75, -RY * 0.18)],
        fill=HAIR, outline=HAIR_D, width=7)
    # веснушки
    for sgn in (-1, 1):
        for ox, oy in [(74, 26), (82, 36), (90, 24), (96, 40)]:
            pt.ellipse(sgn * ox, oy + FEATURE_DY, 3.1, 3.1, fill=FRE)
    # румянец
    if p["blush"] > 0.05:
        col = mix(SKIN, BLUSH, p["blush"])
        for sgn in (-1, 1):
            pt.ellipse(sgn * 96, 40 + FEATURE_DY, 34, 22, fill=col)
    _eyes_cartoon(pt, p, blink)
    _brows(pt, p, HAIR_D, dy=FEATURE_DY)
    _mouth(pt, p, LINE, width=6, dy=FEATURE_DY)
    _extras(pt, p, ornament)


def _eyes_cartoon(pt, p, blink=False):
    eo = p["eye_open"]
    for sgn in (-1, 1):
        sq = p["squint_l"] if sgn < 0 else p["squint_r"]   # раздельный прищур
        ex, ey = sgn * 60, -18 + FEATURE_DY
        rx = 27
        if blink:                                          # моргание: закрытое веко
            _closed_eye(pt, ex, ey, rx, LINE, 5)
            continue
        ry = max(13.0, 27 * eo * sq)   # белок не уже зрачка → зрачок внутри и по центру
        pt.ellipse(ex, ey, rx, ry, fill=WHITE, outline=LINE, width=5)
        gx = ex + p["glance"] + p["gaze_x"]   # смещение взгляда симметрично для обоих глаз
        gy = ey + p["gaze_y"]
        ir = 12   # зрачок/радужка постоянного размера на всех выражениях
        pt.ellipse(gx, gy, ir, ir, fill=IRIS)
        pt.ellipse(gx, gy, ir * 0.5, ir * 0.5, fill="#14202a")
        pt.ellipse(gx - ir * 0.4, gy - ir * 0.5, ir * 0.28, ir * 0.28, fill=WHITE)
        if p["sparkle"] > 0.2:
            _star(pt, ex + 18, ey - 20, 6 * p["sparkle"] + 2, SPARK)


def _brows(pt, p, col, dy=0):
    y0 = -76 + dy
    asym = p.get("brow_asym", 0.0)
    for sgn in (-1, 1):
        # при скепсисе левая бровь вверх, правая чуть вниз
        lift = asym * 13 if sgn < 0 else -asym * 9
        pinch = p.get("brow_pinch", 0.0)
        inner = (sgn * (24 - pinch),
                 y0 - p["brow_raise"] + p["brow_furrow"] + pinch * 0.5 - lift - p["brow_inner_up"])
        outer = (sgn * 92, y0 - p["brow_raise"] - lift)
        pt.line([inner, outer], width=7, fill=col)


def _mouth(pt, p, col, width=6, dy=0):
    m = p["smile"]
    ms = p.get("mouth_scale", 1.0)
    A = 52 * ms
    x0, x1, y = -A, A, 66 + dy
    smirk = p["smirk"] > 0.3 and m > -0.2
    depth = m * 0.7 if -0.6 < m < 0 else m
    d = depth * 40
    if smirk:
        top = [(x0, y), (0, y + 16), (x1, y - 14 * p["smirk"])]
    else:
        top = _quad((x0, y), (0, y + d), (x1, y), n=18)
    o = p.get("mouth_open", 0.0)
    if o > 0 and not smirk:
        half = A * p.get("mouth_open_width", 0.62)
        gap = 22 * o
        tp, bp = [], []
        n = 64
        for i in range(n + 1):
            x = -half + 2 * half * i / n
            t = (x / A + 1) / 2
            ty = y + 2 * t * (1 - t) * d
            u = abs(x) / half
            by = ty + gap * (1 - u ** 2)
            tp.append((x, ty)); bp.append((x, by))
        pt.polygon(tp + list(reversed(bp)), fill="#5b3a2e")
    if p.get("tongue", 0.0) > 0:                   # высунутый язык: из-под верхней губы, наклон
        import math as _m
        tw, tx, rr = 20, 7, 8
        ytop = y + d * 0.5 - 2
        ybot = ytop + 26
        pts2 = [(tx - tw, ytop), (tx + tw, ytop), (tx + tw * 0.7, ybot - rr)]
        for _a in range(0, 181, 18):               # острее к кончику
            _t = _m.radians(_a)
            pts2.append((tx + tw * 0.7 * _m.cos(_t), ybot - rr + rr * _m.sin(_t)))
        pts2.append((tx - tw * 0.7, ybot - rr))
        _ang = _m.radians(-12)

        def _rot(_x, _y):
            _dx, _dy = _x - tx, _y - ytop
            return (tx + _dx * _m.cos(_ang) - _dy * _m.sin(_ang),
                    ytop + _dx * _m.sin(_ang) + _dy * _m.cos(_ang))
        pts2 = [_rot(_x, _y) for _x, _y in pts2]
        pt.polygon(pts2, fill="#e06a7a")
        pt.line(pts2 + [pts2[0]], width=2, fill="#8f3c48")
        pt.line([_rot(tx, ytop + 3), _rot(tx, ybot - 6)], width=2, fill="#c05060")
    pt.line(top, width=width, fill=col)


# ============================ НИЗКОПОЛИГОНАЛ ============================
def _lowpoly(pt, p, ornament=None, blink=False):
    RX, RY = 148, 172
    n = 18
    per = []
    for i in range(n):
        a = 2 * math.pi * i / n - math.pi / 2
        j = 1.0 + 0.03 * math.sin(i * 2.3)
        per.append((math.cos(a) * RX * j, math.sin(a) * RY * j))
    # хвостики-треугольники
    for sgn in (-1, 1):
        hx = sgn * (RX + 20)
        for k in range(5):
            a0, a1 = 2 * math.pi * k / 5, 2 * math.pi * (k + 1) / 5
            tri = [(hx, -30),
                   (hx + math.cos(a0) * 58, -30 + math.sin(a0) * 64),
                   (hx + math.cos(a1) * 58, -30 + math.sin(a1) * 64)]
            pt.polygon(tri, fill=mix(HAIR_D, HAIR_L, (k % 3) / 2))
    # грани головы
    hubs = [(0, -90), (-70, -20), (70, -20), (0, 40), (0, 130)]
    pt.polygon(per, fill=SKIN)
    for hi, h in enumerate(hubs):
        for i in range(n):
            a, b = per[i], per[(i + 1) % n]
            if h[1] < 0 and a[1] > RY * 0.6:
                continue
            # грани БЕЗ обводки — «поверхность», а не «паутина»
            pt.polygon([h, a, b], fill=mix(SKIN_D, SKIN_XL, ((i + hi) % 3) / 2))
    pt.polygon(per, fill=None, outline=WIRE, width=5)
    # глаза-ромбы
    eo = p["eye_open"]
    for sgn in (-1, 1):
        ex, ey = sgn * 60, -18
        if blink:                                        # моргание: закрытое веко
            _closed_eye(pt, ex, ey, 26, WIRE, 5)
            continue
        w, h = 26, 26 * eo
        pt.polygon([(ex, ey - h), (ex + w, ey), (ex, ey + h), (ex - w, ey)],
                   fill=WHITE, outline=WIRE, width=5)
        gx = ex + p["glance"] * (1 if sgn > 0 else 0.4)
        ir = 11   # постоянный зрачок
        pt.polygon([(gx, ey - ir), (gx + ir, ey), (gx, ey + ir), (gx - ir, ey)],
                   fill=IRIS)
    _brows(pt, p, WIRE)
    _mouth(pt, p, WIRE, width=5)
    if p["blush"] > 0.08:
        for sgn in (-1, 1):
            pt.polygon([(sgn * 70, 30), (sgn * 120, 26), (sgn * 116, 60), (sgn * 72, 56)],
                       fill=mix(SKIN, BLUSH, p["blush"]))
    _extras(pt, p, ornament)


# ---- общие доп-эффекты
def _star(pt, x, y, r, col):
    pt.polygon([(x, y - r), (x + r * 0.3, y - r * 0.3), (x + r, y),
                (x + r * 0.3, y + r * 0.3), (x, y + r),
                (x - r * 0.3, y + r * 0.3), (x - r, y),
                (x - r * 0.3, y - r * 0.3)], fill=col)


def _spiral(pt, dx, dy, r, col, width=4):
    """Завитушка-спираль (озорство): раскручивающаяся спираль примитивами."""
    import math as _m
    pts = []
    turns, n = 1.6, 26
    for i in range(n + 1):
        t = (i / n) * turns * 2 * _m.pi
        rr = (0.18 + 0.82 * i / n) * r
        pts.append((dx + rr * _m.cos(t), dy + rr * _m.sin(t)))
    pt.line(pts, width=width, fill=col)


def _bookmark(pt, dx, dy, s, col=IRIS):
    """Закладка (внимательность): прямоугольник с вырезом-уголком снизу."""
    w, h, n = 0.62 * s, s, 0.42 * s
    pt.polygon([(dx - w, dy - h), (dx + w, dy - h), (dx + w, dy + h),
                (dx, dy + h - n), (dx - w, dy + h)], fill=col)


def _cloud(pt, dx, dy, s):
    """Тучка (3 круга) + молния. Простая отрисовка, легко читается."""
    col = mix("#7f8aa3", WHITE, 0.18)
    for ox, oy, r in [(-15, 4, 12), (0, -2, 17), (15, 4, 12), (0, 9, 13)]:
        pt.ellipse(dx + ox * s, dy + oy * s, r * s, r * s, fill=col)
    bolt = [(2, 8), (-5, 24), (2, 24), (-4, 40), (10, 18), (3, 18)]
    pt.polygon([(dx + bx * s, dy + by * s) for bx, by in bolt], fill=SPARK)


def _thought(pt, dx, dy, s):
    """Облачко мыслей с «?» и хвостиком из точек."""
    col = "#e9eefb"
    pt.ellipse(dx, dy, 26 * s, 20 * s, fill=col)
    pt.sh.text(pt.X(dx), pt.Y(dy + 1), "?", fill="#2a3550",
               size=max(6, int((20 * s + 6) * pt.s)), bold=True)
    pt.ellipse(dx - 20 * s, dy + 26 * s, 6 * s, 6 * s, fill=col)
    pt.ellipse(dx - 31 * s, dy + 40 * s, 4 * s, 4 * s, fill=col)


HEART = "#ff5d8f"


def _heart(pt, x, y, r, col=HEART):
    pt.ellipse(x - r * 0.5, y - r * 0.35, r * 0.55, r * 0.55, fill=col)
    pt.ellipse(x + r * 0.5, y - r * 0.35, r * 0.55, r * 0.55, fill=col)
    pt.polygon([(x - r * 1.02, y - r * 0.05), (x + r * 1.02, y - r * 0.05),
                (x, y + r * 1.15)], fill=col)


def _dots(pt, dx, dy, s):
    col = "#e9eefb"
    pt.ellipse(dx, dy, 30 * s, 22 * s, fill=col)
    pt.sh.text(pt.X(dx), pt.Y(dy), "…", fill="#2a3550",
               size=max(6, int((26 * s + 6) * pt.s)), bold=True)
    pt.ellipse(dx - 24 * s, dy + 28 * s, 6 * s, 6 * s, fill=col)
    pt.ellipse(dx - 34 * s, dy + 42 * s, 4 * s, 4 * s, fill=col)


def _magnifier(pt, dx, dy, s):
    ring = "#dfe7f2"
    pt.line([(dx + 14 * s, dy + 14 * s), (dx + 32 * s, dy + 32 * s)],
            width=int(7 * s) + 2, fill="#b7c2d6")
    pt.ellipse(dx, dy, 24 * s, 24 * s, fill="#2a3550", outline=ring, width=int(5 * s) + 2)
    pt.ellipse(dx - 8 * s, dy - 8 * s, 6 * s, 6 * s, fill="#8fb2c9")


def _extras(pt, p, ornament=None):
    if ornament is None:                       # обратная совместимость: вывод по тону
        if p["sparkle"] > 0.15:
            ornament = "stars"
        elif p["anger"] > 0.35:
            ornament = "clouds"
        elif p["skeptic"] > 0.15:
            ornament = "question"
        else:
            ornament = "none"
    K = 2.0     # орнаменты рисуем в 2 раза крупнее
    if ornament == "stars":
        for dx, dy, base in [(-150, -120, 10), (150, -110, 12),
                             (-120, 120, 8), (140, 130, 9), (0, -150, 11)]:
            _star(pt, dx * 1.1, dy * 1.1, (base * max(0.5, p["sparkle"]) + 2) * K, SPARK)
    elif ornament == "hearts":
        for dx, dy, base in [(-150, -118, 9), (150, -110, 10),
                             (-118, 122, 7), (142, 128, 8)]:
            _heart(pt, dx * 1.15, dy * 1.15, base * K)
    elif ornament == "clouds":
        a = max(0.6, p["anger"])
        for dx, dy, s in [(-150, -124, 0.85), (152, -118, 0.72)]:
            _cloud(pt, dx * 1.2, dy * 1.15, s * (0.75 + 0.25 * a) * K)
    elif ornament == "question":
        s = (0.72 + 0.28 * max(0.5, p["skeptic"])) * K
        _thought(pt, 122 * 1.2, -150 * 1.15, s)
    elif ornament == "dots":
        _dots(pt, 120 * 1.2, -146 * 1.15, 0.9 * K)
    elif ornament == "magnifier":
        _magnifier(pt, 150 * 1.15, 118 * 1.15, 0.95 * K)
    elif ornament == "reading":
        _bookmark(pt, 150 * 1.15, -116 * 1.12, 20 * K, IRIS)
    elif ornament == "mischief":
        # завитушки-спиральки по бокам + звёздочки-искорки
        _spiral(pt, -150 * 1.15, -112 * 1.15, 20 * K, SPARK, width=4 * K)
        _spiral(pt, 148 * 1.12, -104 * 1.15, 17 * K, SPARK, width=4 * K)
        for dx, dy, base in [(-160, -40, 7), (158, -36, 8), (95, -150, 9), (-40, -155, 7)]:
            _star(pt, dx * 1.1, dy * 1.15, (base + 2) * K, SPARK)
    # "none" — без украшений


# name -> (enthusiasm, offense, sass, ornament, overrides?)
MOODS = {
    "восторг": (0.97, 0.10, 0.35, "stars",
                {"mouth_open": 0.85, "mouth_open_width": 0.92, "smile": 0.61,
                 "brow_inner_up": 8, "brow_raise": 12}),
    "умилена": (0.80, 0.15, 0.30, "hearts", {"mouth_scale": 1.1, "brow_inner_up": 16}),
    "внимательна": (0.55, 0.40, 0.50, "reading",
                    {"smile": 0.35, "brow_inner_up": 10, "eye_open": 1.05}),
    "скептична": (0.50, 0.18, 0.86, "question", None),
    "придирчива": (0.40, 0.62, 0.65, "magnifier", {"squint_r": 0.78, "brow_asym": 0.7}),
    "обижена": (0.14, 0.92, 0.45, "clouds", None),
    "задумчива": (0.45, 0.35, 0.55, "dots", {"gaze_x": -7, "gaze_y": -6}),
    # озорство: улыбка как у «умиления», брови — как у «внимания», язык посередине
    "озорство": (0.80, 0.15, 0.30, "mischief",
                 {"mouth_scale": 1.1, "brow_inner_up": 10, "brow_raise": 4,
                  "eye_open": 1.05, "tongue": 1.0, "mouth_open": 0.6,
                  "mouth_open_width": 0.92}),
}
