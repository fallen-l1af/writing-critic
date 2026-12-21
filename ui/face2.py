# -*- coding: utf-8 -*-
"""
face2.py — АНАТОМИЧНЫЙ мультяшный персонаж (отдельно от ui/face.py).

Геометрия:
 1. Голова: верх — половина круга; низ — половина овала, чуть заострённого вниз;
    нижний овал длиннее (челюсть ниже «дна» круга).
 2. Глаза одинаковой ширины; между глазами = ширина глаза; от глаза до края = полглаза.
 3. Зрачок постоянного размера.
 4. Брови чуть выше «дна» верхней полуокружности (и заметно выше глаз); рот — на 3/4
    от бровей до подбородка; нос не рисуем.
 5. Уши (части овалов) с серёжками; верх уха — на линии бровей, низ — на линии носа.
 6. Шапка вьющихся рыжих волос: объёмный верх, пряди за ушами до линии рта.

Орнаменты эмоций берутся из ui/face.py (общие). Контракт адаптера — как в face.py.
"""

import math

import face  # общие хелперы: params, _Painter, _quad, орнаменты, цвета

# --- геометрия (в «лицевых» единицах, до scale) ---
R = 120.0            # радиус верхней полуокружности и половина ширины головы
RY_LOW = 140.0       # вертикальный радиус нижнего овала
BROW_Y = -22.0       # линия бровей (выше «дна» полукруга; и заметно выше глаз)
EYE_Y = 12.0         # линия глаз (ниже бровей — без наложения)
CHIN_Y = RY_LOW
NOSE_Y = BROW_Y + 0.5 * (CHIN_Y - BROW_Y)
MOUTH_Y = BROW_Y + 0.75 * (CHIN_Y - BROW_Y)
FRINGE_Y = BROW_Y - 21.0     # кромка чёлки (выше бровей)

EW = 60.0            # ширина глаза (диаметр)
EYE_RX = EW / 2.0    # полуширина глаза
EYE_CX = EW          # центры глаз на ±EW (расстояние между глазами = EW)
IRIS_R = 13.0        # постоянный радиус зрачка/радужки

HAIR = face.HAIR
HAIR_D = face.HAIR_D
BROW = "#6e3418"     # брови — темнее волос
GOLD = "#e8c34a"


def _head_outline(n=48, jaw_extra=0.0):
    pts = []
    for i in range(n + 1):                       # верхняя полуокружность: π→2π
        a = math.pi + math.pi * i / n
        pts.append((R * math.cos(a), R * math.sin(a)))
    ry = RY_LOW + jaw_extra                       # при восторге челюсть чуть ниже
    for i in range(1, n + 1):                    # нижний овал: 0→π (чуть заострён)
        a = math.pi * i / n
        pts.append((R * math.cos(a), ry * (math.sin(a) ** 0.85)))
    return pts


# контур шапки: по бокам чуть уже, сверху выше (эллипс)
CAP_RX, CAP_RY = R * 1.15, R * 1.15   # округлая шапка — следует форме головы


def _hair_back(pt):
    """Задние пряди — продолжение шапки вниз (волнистая цепочка локонов), ДО лица."""
    n = 8
    top, bot = FRINGE_Y + 4, MOUTH_Y - 2
    for sgn in (-1, 1):
        for i in range(n):
            t = i / (n - 1)
            y = top + (bot - top) * t
            x = sgn * (R - 6 * t) + sgn * 5 * math.sin(t * math.pi * 2.0)   # волнистость
            r = 22 - 7 * t
            pt.ellipse(x, y, r, r, fill=HAIR)
    # больше волос ЗА ушами (окружаем ухо сверху, сбоку и снизу)
    ear_cy = (BROW_Y + NOSE_Y) / 2.0
    for sgn in (-1, 1):
        pt.ellipse(sgn * (R + 8), ear_cy, 20, 30, fill=HAIR)     # сбоку
        pt.ellipse(sgn * (R + 4), BROW_Y + 4, 16, 16, fill=HAIR)  # сверху
        pt.ellipse(sgn * (R + 4), NOSE_Y - 4, 16, 16, fill=HAIR)  # снизу


def _hair_cap(pt):
    """Объёмная шапка волос — рисуется ПОСЛЕ лица."""
    outer = []
    for i in range(0, 49):
        a = math.pi + math.pi * i / 48
        outer.append((CAP_RX * math.cos(a), CAP_RY * math.sin(a)))
    inner = []
    for i in range(0, 49):
        x = R - 2 * R * i / 48
        inner.append((x, FRINGE_Y + 9 * math.sin(x / 20.0)))
    pt.polygon(outer + inner, fill=HAIR, outline=HAIR_D, width=5)
    for i in range(0, 17):                       # локоны по контуру — объём
        a = math.pi + math.pi * i / 16
        cx_, cy_ = CAP_RX * math.cos(a), CAP_RY * math.sin(a)
        if cy_ > -22:                            # не опускаем локоны на уши — приподнимаем
            continue
        pt.ellipse(cx_, cy_, 21, 21, fill=HAIR)
    for i in range(0, 11):                       # локоны по чёлке
        x = -R + 2 * R * i / 10
        pt.ellipse(x, FRINGE_Y + 9 * math.sin(x / 20.0) + 2, 13, 13, fill=HAIR)
    # равномерная пышность сверху — доп. ряд локонов ПО ФОРМЕ шапки (без комков)
    for i in range(0, 13):
        a = math.pi + math.pi * i / 12
        pt.ellipse(CAP_RX * 1.05 * math.cos(a), CAP_RY * 1.05 * math.sin(a),
                   17, 17, fill=HAIR)
    # завитки на границе «шапка → задние пряди» (сглаживают переход у головы)
    for sgn in (-1, 1):
        for yy in (-32, -16, 0):
            pt.ellipse(sgn * (R * 0.99), yy, 14, 14, fill=HAIR)


def draw(sh, enthusiasm, offense, sass, style="cartoon", cx=300, cy=340, scale=1.0,
         ornament=None, overrides=None, blink=False):
    p = face.params(enthusiasm, offense, sass)
    if overrides:
        p.update(overrides)
    pt = face._Painter(sh, cx, cy, scale)

    # --- задние пряди (под лицом)
    _hair_back(pt)
    # --- уши ПОД лицом (внутренние края скрываются за лицом)
    ear_cy = (BROW_Y + NOSE_Y) / 2.0
    ear_ry = (NOSE_Y - BROW_Y) / 2.0
    for sgn in (-1, 1):
        pt.ellipse(sgn * (R + 4), ear_cy, 15, ear_ry, fill=face.SKIN_D,
                   outline=face.LINE, width=5)
    # --- серёжки
    for sgn in (-1, 1):
        pt.ellipse(sgn * (R + 8), NOSE_Y, 6, 6, fill=GOLD, outline=face.LINE, width=2)
    # --- лицо ПОВЕРХ ушей (восторг: челюсть чуть ниже)
    pt.polygon(_head_outline(jaw_extra=p.get("jaw_extra", 0.0)),
               fill=face.SKIN, outline=face.LINE, width=7)
    # --- шапка волос (поверх лица)
    _hair_cap(pt)
    # --- волосы на висках (на лице рядом с верхом ушей)
    for sgn in (-1, 1):
        pt.ellipse(sgn * (R - 14), BROW_Y + 2, 13, 17, fill=HAIR)
    # --- маленькие кружочки волос над ушами (приподняты, уши почти открыты)
    for sgn in (-1, 1):
        pt.ellipse(sgn * (R + 2), BROW_Y - 10, 11, 11, fill=HAIR)
    # --- глаза
    eo = p["eye_open"]
    for sgn in (-1, 1):
        ex = sgn * EYE_CX
        if blink:                                   # моргание: закрытое веко
            face._closed_eye(pt, ex, EYE_Y, EYE_RX, face.LINE, 5)
            continue
        ry = EYE_RX * eo
        pt.ellipse(ex, EYE_Y, EYE_RX, ry, fill=face.WHITE, outline=face.LINE, width=5)
        gx = ex + p["glance"] + p["gaze_x"]
        gy = EYE_Y + p["gaze_y"]
        pt.ellipse(gx, gy, IRIS_R, IRIS_R, fill=face.IRIS)
        pt.ellipse(gx, gy, IRIS_R * 0.5, IRIS_R * 0.5, fill="#14202a")
        pt.ellipse(gx - IRIS_R * 0.4, gy - IRIS_R * 0.5, IRIS_R * 0.28,
                   IRIS_R * 0.28, fill=face.WHITE)
    # --- брови (темнее, толще, поверх волос)
    asym = p.get("brow_asym", 0.0)
    for sgn in (-1, 1):
        lift = asym * 13 if sgn < 0 else -asym * 9
        pinch = p.get("brow_pinch", 0.0)
        inner = (sgn * (EYE_CX - 18 - pinch), BROW_Y - p["brow_raise"] + p["brow_furrow"]
                 + pinch * 0.5 - lift - p["brow_inner_up"])
        outer = (sgn * (EYE_CX + 22), BROW_Y - p["brow_raise"] - lift)
        pt.line([inner, outer], width=9, fill=BROW)
    # --- рот
    my = MOUTH_Y - p.get("mouth_lift", 0.0)
    ms = p.get("mouth_scale", 1.0)
    m = p["smile"]
    A = 42 * ms
    depth = m * 0.7 if -0.6 < m < 0 else m
    pts = face._quad((-A, my), (0, my + depth * 40), (A, my), n=18)
    if p.get("mouth_open", 0.0) > 0:
        half = A * p.get("mouth_open_width", 0.62)
        gap = 22 * p["mouth_open"]
        tp, bp = [], []
        for i in range(65):
            x = -half + 2 * half * i / 64
            t = (x / A + 1) / 2
            ty = my + 2 * t * (1 - t) * (depth * 40)
            u = abs(x) / half
            tp.append((x, ty)); bp.append((x, ty + gap * (1 - u ** 2)))
        pt.polygon(tp + list(reversed(bp)), fill="#5b3a2e")
    if p.get("tongue", 0.0) > 0:                   # высунутый язык: из-под верхней губы, наклон
        import math as _m
        tw, tx, rr = 18, 6, 8
        ytop = my + depth * 20 - 2
        ybot = ytop + 24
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
    pt.line(pts, width=6, fill=face.LINE)

    # --- орнаменты (общие с базовым персонажем)
    face._extras(pt, p, ornament)


# пресеты — те же эмоции, что и у базового, но с персональными правками геометрии
def _build_moods():
    out = {}
    for name, cfg in face.MOODS.items():
        cfg = list(cfg) + [None] * (5 - len(cfg))
        ov = dict(cfg[4] or {})
        if name in ("умилена", "внимательна", "восторг", "озорство"):
            ov["mouth_lift"] = 12       # рот чуть выше
        if name in ("умилена", "внимательна", "озорство"):
            ov["eye_open"] = 0.9        # глаза менее растянуты по высоте
        if name == "умилена":
            ov["mouth_scale"] = 1.1     # улыбка шире на 10%
            ov["brow_raise"] = 16       # брови выше
            ov["eye_open"] = 0.96       # глаза: вернуть половину прежней высоты
        if name == "восторг":
            ov["brow_raise"] = 16       # брови выше
            ov["jaw_extra"] = 3.5       # голова чуть длиннее вниз (приопущенная челюсть)
        out[name] = (cfg[0], cfg[1], cfg[2], cfg[3], ov)
    return out


MOODS = _build_moods()
