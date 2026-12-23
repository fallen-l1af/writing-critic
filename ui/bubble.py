# -*- coding: utf-8 -*-
"""Комиксное облачко Поли, пока идёт разбор (D-212): рисунок (Pillow) и показ в окне.

Облачко — одна картинка на двух соседних полотнах: хвостик лежит на лице, остальное — в полосе
над чатом. Полоса появляется вместе с облачком, поэтому оно не закрывает переписку, а таяние —
настоящая прозрачность (виджеты Tk поверх друг друга полупрозрачными не бывают).
Что говорить и когда — `critic/waiting.py`.
"""

import os
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from critic import config, quotes, waiting

FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "Neucha.ttf")
PAPER, INK = "#fdf5e2", "#2b2230"
MUTED, REMARK = "#75697a", "#a8451c"
SS = 3                                   # рисуем крупнее и уменьшаем — гладкие края
WIDTH_MAX = 780
GAP = 18                                 # от лица до облачка (через этот зазор идёт хвостик)
MOUTH = (60 / 540.0, 101 / 450.0)        # уголок рта от центра «поля вывода» (ui/sheet_layout.py)
FIELD = (540.0, 450.0)
STEP = 50                                # мс между кадрами
GROW = 0.18                              # с: полоса раскрывается/закрывается


def mouth(w, h):
    """Куда смотрит хвостик на полотне лица w×h."""
    k = min(w / FIELD[0], h / FIELD[1], 1.4)
    return w / 2.0 + MOUTH[0] * FIELD[0] * k, h / 2.0 + MOUTH[1] * FIELD[1] * k


def wrap(text, font, width):
    """Перенос по словам в наименьшую ширину при том же числе строк (без одиноких слов)."""
    def lay(w):
        lines, cur = [], ""
        for word in text.split():
            nxt = (cur + " " + word).strip()
            if cur and font.getlength(nxt) > w:
                lines.append(cur)
                cur = word
            else:
                cur = nxt
        return lines + [cur]

    n, lo, hi = len(lay(width)), width * 0.4, width
    while hi - lo > 4:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if len(lay(mid)) <= n else (mid, hi)
    return lay(hi)


def _layout(item, size, width):
    """Строки [(текст, шрифт, цвет, y)] и размер текстового блока."""
    big, small = ImageFont.truetype(FONT, size), ImageFont.truetype(FONT, int(size * 0.8))
    rows, y, q = [], 0, item.get("quote")

    def put(text, font, color, gap):
        nonlocal y
        y += gap if rows else 0
        for ln in wrap(text, font, width):
            rows.append((ln, font, color, y))
            y += int(font.size * 1.22)

    if q:
        put(quotes.quoted(q), big, INK, 0)
        put("— " + quotes.source(q), small, MUTED, int(size * 0.15))
    if item.get("remark"):
        put(item["remark"], big, REMARK if q else INK, int(size * 0.5))
    return rows, int(max(f.getlength(t) for t, f, _, _ in rows)) + 1, y


def render(item, size, face_w, strip_w, tip, top, max_h):
    """Облачко целиком (RGBA). Начало координат — левый верхний угол полосы, сдвинутый на ширину лица.

    `tip` — конец хвостика в координатах полотна лица, `top` — верх полосы там же.
    Возвращает {"image", "height" полосы, "body", "close": (x, y, r)} (x — от начала полосы).
    """
    pad = int(size * 0.8)
    cross = max(9, int(size * 0.42))                        # радиус крестика
    while True:
        room = min(WIDTH_MAX, strip_w - GAP - 24) - pad * 2 - cross * 2
        rows, tw, th = _layout(item, size, room)
        if th + pad * 2 + 16 <= max_h or size <= 12:
            break
        size -= 1
    x0, y0 = face_w + GAP, 8
    x1, y1 = x0 + tw + pad * 2 + cross * 2, y0 + th + pad * 2
    height = y1 + 8
    r = min(size, (y1 - y0) * 0.32)                         # радиус углов
    tx, ty = tip[0], tip[1] - top
    W, H = face_w + strip_w, int(max(height, ty + 6))
    line = max(2, size // 9)

    im = Image.new("RGBA", (W * SS, H * SS), PAPER + "00")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], radius=r * SS,
                        fill=PAPER, outline=INK, width=line * SS)
    half = min(size * 0.55, (y1 - y0) / 2 - r)
    by = max(y0 + r + half, min(y1 - r - half, ty))       # где хвостик выходит из бока
    inner = x0 + line

    def side(dy):
        a, c = (inner, by + dy), ((x0 + tx) / 2, by + dy * 0.5 + (ty - by) * 0.25)
        return [((1 - t) ** 2 * a[0] + 2 * t * (1 - t) * c[0] + t * t * tx,
                 (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * c[1] + t * t * ty)
                for t in (i / 24 for i in range(25))]

    up, down = side(-half), side(half)
    big = lambda pts: [(x * SS, y * SS) for x, y in pts]  # noqa: E731
    d.polygon(big(up + down[::-1]), fill=PAPER)
    d.line(big(up[1:] + down[::-1][:-1]), fill=INK, width=line * SS, joint="curve")

    cx, cy = x1 - pad * 0.45 - cross, y0 + pad * 0.45 + cross
    k = cross * 0.45
    for s in (1, -1):
        d.line(big([(cx - k, cy - k * s), (cx + k, cy + k * s)]), fill=MUTED,
               width=int(SS * max(2, line * 0.8)))
    im = im.resize((W, H), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    for text, font, color, y in rows:
        d.text((x0 + pad, y0 + pad + y), text, font=font, fill=color)
    return {"image": im, "height": height, "body": (x0 - face_w, y0, x1 - face_w, y1),
            "close": (cx - face_w, cy, max(14, cross * 1.5))}


class Bubble:
    """Показ облачка в окне. Все методы — из главного потока; к модели ходит фоновый."""

    def __init__(self, app, face_canvas, strip, below, floor, bg):
        self.app, self.face, self.strip, self.bg = app, face_canvas, strip, bg
        self.below, self.floor = below, floor          # чат под полосой и поле ввода под чатом
        self._run = 0                    # номер разбора: ответы от прошлых не показываем
        self._job = self._item = self._ready = self._photo = self._tail = None
        self._closing = None
        strip.bind("<Enter>", lambda e: self._hover(True))
        strip.bind("<Leave>", lambda e: self._hover(False))
        strip.bind("<Motion>", lambda e: strip.config(cursor="hand2" if self._on_close(e) else ""))
        strip.bind("<Button-1>", lambda e: self._on_close(e) and self.close())

    # --- один разбор
    def start(self, story, cfg):
        self.stop()
        self._story, self._cfg, self._talk = story, cfg, None
        self._sched = waiting.Schedule(time.monotonic())
        self._asked = self._empty = False
        self._tick()

    def stop(self):
        """Отзыв готов (или сбой): облачко исчезает сразу."""
        self._run += 1
        if self._job:
            self.app.after_cancel(self._job)
            self._job = None
        self._ready = None
        self._drop()

    def close(self):
        """Крестик: закрыть только это облачко; следующее появится в свой срок."""
        if self._item and self._closing is None:
            self._closing = time.monotonic()

    def _tick(self):
        now = time.monotonic()
        try:
            if not (self._ready or self._asked or self._empty) and self._sched.want(now):
                self._ask()
            if self._sched.show(now, self._ready, bool(self._item)):
                self._open(self._ready, now)
                self._ready = None
            if self._item:
                self._frame(now)
        except Exception:                # украшение не должно мешать разбору
            import traceback
            traceback.print_exc()
            self.stop()
            return
        self._job = self.app.after(STEP if self._item else 250, self._tick)

    # --- реплика
    def _ask(self):
        self._asked = True
        run, story, cfg, talk = self._run, self._story, self._cfg, self._talk

        def work():
            t, item = talk, None
            try:
                if t is None:
                    try:
                        p = config.provider_for(cfg, "voice")
                        p.retries = 0
                    except Exception:
                        p = None
                    t = waiting.Talk(story, p, (cfg.get("models") or {}).get("voice"),
                                     config.load_user(cfg))
                item = t.next()
            except Exception:
                import traceback
                traceback.print_exc()
            self.app._post(self._got, run, t, item)

        threading.Thread(target=work, daemon=True).start()

    def _got(self, run, talk, item):
        if run != self._run:
            return
        self._asked, self._talk, self._ready = False, talk, item
        self._empty = item is None

    # --- показ
    def _open(self, item, now):
        self._item, self._clock, self._closing = item, waiting.Clock(now), None
        self._key, self._since = None, now
        self.strip.config(height=1, cursor="")
        self.strip.pack(side="top", fill="x", before=self.below)
        self.app.update_idletasks()
        self.app.on_bubble(item)

    def _drop(self):
        was, self._item, self._closing = self._item, None, None
        if was:
            self.strip.delete("all")
            self.strip.pack_forget()
            self.face.delete("bubble")
            self._photo = self._tail = None
            self.app.on_bubble(None)

    def _hover(self, on):
        if self._item:
            self._clock.hover = on

    def _on_close(self, e):
        if not self._item or not self._key:
            return False
        x, y, r = self._pic["close"]
        return abs(e.x - x) <= r and abs(e.y - y) <= r

    def _frame(self, now):
        age = self._clock.tick(now)
        a, k = waiting.alpha(age), min(1.0, (now - self._since) / GROW)
        if self._closing is not None:
            k = max(0.0, 1.0 - (now - self._closing) / GROW)
        if a <= 0 or (self._closing is not None and k <= 0):
            self._drop()
            return
        fw, fh, sw = self.face.winfo_width(), self.face.winfo_height(), self.strip.winfo_width()
        top = self.strip.winfo_rooty() - self.face.winfo_rooty()
        size = self.app.bubble_font()
        room = self.floor.winfo_rooty() - self.strip.winfo_rooty()
        geo = (fw, fh, sw, top, size, room)
        if self._key is None or self._key[:-1] != geo:
            self._pic = render(self._item, size, fw, sw, mouth(fw, fh), top, int(room * 0.6))
        key = geo + (round(a * k, 3),)
        if key != self._key:
            self._key = key
            self._paint(key[-1], fw, top)
        self.strip.config(height=max(1, int(self._pic["height"] * k)))

    def _paint(self, a, fw, top):
        from PIL import ImageTk
        im = self._pic["image"]
        if a < 1:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
        right = im.crop((fw, 0, im.width, self._pic["height"]))
        paper = Image.new("RGBA", right.size, self.bg)
        self._photo = ImageTk.PhotoImage(Image.alpha_composite(paper, right).convert("RGB"))
        self.strip.delete("all")
        self.strip.create_image(0, 0, image=self._photo, anchor="nw")
        self._tail = ImageTk.PhotoImage(im.crop((0, 0, fw, im.height)))
        self._top = top
        self.redraw_tail()

    def redraw_tail(self):
        """Хвостик поверх лица; окно зовёт это после каждой перерисовки лица (моргание)."""
        if self._item and self._tail:
            self.face.delete("bubble")
            self.face.create_image(0, self._top, image=self._tail, anchor="nw", tags="bubble")
