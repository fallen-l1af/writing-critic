# -*- coding: utf-8 -*-
"""Раскрывающийся список прошлых чатов в настройках окна (D-249). Сами чаты хранит critic/session.py."""

import time
import tkinter as tk
import tkinter.font as tkfont

ROWS = 5                 # строк видно сразу, дальше — прокрутка
UNDO_MS = 15000          # мс: сколько можно вернуть удалённый чат
BUTTON, RED = "#2a2f40", "#7a2f35"
HEAD = "#24507a"         # синий — цвет прошлых чатов (D-259)
EDGE = "#d9d9d9"         # рамка — как у соседних кнопок
MONTHS = "янв. фев. мар. апр. мая июн. июл. авг. сен. окт. ноя. дек.".split()


def when(t):
    d = time.localtime(t)
    year = "" if d.tm_year == time.localtime().tm_year else f" {d.tm_year}"
    return f"{d.tm_mday} {MONTHS[d.tm_mon - 1]}{year}, {d.tm_hour:02}:{d.tm_min:02}"


def cut(text, font, width):
    """Начало текста, которое влезает в строку."""
    if font.measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if font.measure(text[:mid].rstrip() + "…") <= width else (lo, mid - 1)
    return text[:lo].rstrip() + "…"


class PastChats(tk.Frame):
    """app даёт chats() — [{id, title, time, now}], open_chat(id), drop_chat(id) → удалённый чат, undrop_chat(чат).
    Нарисованы только видимые строки: чатов может быть сколько угодно, а высота виджета в X11 ограничена."""

    def __init__(self, parent, app, bg, fg, muted):
        super().__init__(parent, bg=bg, highlightthickness=0, highlightbackground=EDGE)
        self.app, self.bg, self.fg, self.muted = app, bg, fg, muted
        self.gone = None
        self.opened = False
        self.top, self._rows, self._width = 0, [], 0
        self.head = app._reg(tk.Button(self, command=self.toggle, bg=HEAD, fg=fg, relief="flat",
                                       padx=10, pady=4, anchor="w", highlightthickness=1, highlightbackground=EDGE), 10)
        self.head.pack(anchor="w")
        self.box = tk.Frame(self, bg=bg)
        self.bar = tk.Scrollbar(self.box, command=self._scroll)
        self.list = tk.Frame(self.box, bg=bg)
        self.list.pack(side="left", fill="both", expand=True)
        self.list.bind("<Configure>", self._resized)

    def toggle(self):
        """Раскрытый список и его кнопка — в одной рамке (D-258); закрытый — обычная кнопка."""
        self.opened = not self.opened
        self.config(highlightthickness=int(self.opened))
        self.head.config(highlightthickness=int(not self.opened))
        if self.opened:
            self.head.pack(fill="x")
            self.box.pack(fill="x", padx=4, pady=4)
        else:
            self.head.pack(fill="none")
            self.box.pack_forget()
        self.draw()

    def wheel(self, e):
        """Колесо над списком; False — листать нечего, пусть листаются настройки."""
        if len(self._rows) <= ROWS:
            return False
        self._go(self.top + ({4: -1, 5: 1}.get(e.num) or int(-e.delta / 120)))
        return True

    def _scroll(self, what, n, unit=""):
        if what == "moveto":
            self._go(round(float(n) * len(self._rows)))
        else:
            self._go(self.top + int(n) * (ROWS if unit == "pages" else 1))

    def _go(self, top):
        top = max(0, min(top, len(self._rows) - ROWS))
        if top != self.top:
            self.top = top
            self._show()

    def _resized(self, e):
        if abs(e.width - self._width) > 2:
            self._width = e.width
            self.after_idle(self._show)

    def draw(self):
        chats = self.app.chats()
        self.head.config(text=f"Прошлые чаты ({len(chats)}) {'▴' if self.opened else '▾'}")
        self._rows = [(c["time"], self._row, c) for c in chats]
        if self.gone:
            self._rows.append((self.gone["time"], self._gone_row, self.gone))
            self._rows.sort(key=lambda r: -r[0])
        self.top = max(0, min(self.top, len(self._rows) - ROWS))
        self._show()

    def _show(self):
        for w in self.list.winfo_children():
            w.destroy()
        if not self.opened:
            return
        size = self.app._ui_size - 12
        fonts = tkfont.Font(font=("Sans", max(8, 10 + size))), tkfont.Font(font=("Sans", max(7, 8 + size)))
        for _, make, c in self._rows[self.top:self.top + ROWS]:
            make(self.list, c, fonts).pack(fill="x", pady=1)
        if not self._rows:
            tk.Label(self.list, text=self.app._you("Здесь появятся [твои|ваши] разборы и разговоры."), bg=self.bg, fg=self.muted, font=fonts[1],
                     justify="left", wraplength=max(140, self._width - 10)).pack(anchor="w")
        if len(self._rows) > ROWS:
            self.bar.pack(side="right", fill="y", before=self.list)
            self.bar.set(self.top / len(self._rows), (self.top + ROWS) / len(self._rows))
        else:
            self.bar.pack_forget()

    def _row(self, parent, c, fonts):
        bg = BUTTON if c["now"] else self.bg
        row = tk.Frame(parent, bg=bg)
        bin_ = self._trash(row, bg, fonts[0].metrics("linespace"))
        bin_.pack(side="right", padx=(4, 6))
        bin_.bind("<Button-1>", lambda e: self._drop(c))
        room = self._width - int(bin_["width"]) - 26
        for text, font, fg, pad in ((cut(c["title"], fonts[0], room), fonts[0], self.fg, (3, 0)),
                                    (when(c["time"]), fonts[1], self.muted, (0, 3))):
            lbl = tk.Label(row, text=text, font=font, bg=bg, fg=fg, anchor="w", padx=6, pady=0, cursor="hand2")
            lbl.pack(fill="x", pady=pad)
            lbl.bind("<Button-1>", lambda e: self.app.open_chat(c["id"]))
        return row

    def _gone_row(self, parent, c, fonts):
        row = tk.Frame(parent, bg=self.bg, height=sum(f.metrics("linespace") for f in fonts) + 6)      # как у обычной строки
        row.pack_propagate(False)
        tk.Label(row, text="Чат удалён", font=fonts[0], bg=self.bg, fg=self.muted, padx=6).pack(side="left")
        tk.Button(row, text="Вернуть", font=fonts[0], command=self._undrop, bg=BUTTON, fg=self.fg, relief="flat",
                  padx=8, pady=1).pack(side="right", padx=(4, 6))
        return row

    def _trash(self, parent, bg, line):
        """Белая мусорка; рисунок 20×22, как на странице."""
        u = line * 1.15 / 22
        cv = tk.Canvas(parent, width=int(20 * u) + 8, height=int(22 * u) + 8, bg=bg, highlightthickness=0, cursor="hand2")
        for pts in ((2, 5, 18, 5), (7, 5, 7, 2, 13, 2, 13, 5), (4, 5, 5, 20, 15, 20, 16, 5), (8, 9, 8, 16), (12, 9, 12, 16)):
            cv.create_line(*[p * u + 4 for p in pts], fill="#ffffff", width=max(1, round(1.6 * u)), capstyle="round",
                           joinstyle="round")
        cv.bind("<Enter>", lambda e: cv.config(bg=RED))
        cv.bind("<Leave>", lambda e: cv.config(bg=bg))
        return cv

    def _drop(self, c):
        gone = self.app.drop_chat(c["id"])
        if not gone:
            return
        self.gone = {**gone, "time": c["time"]}
        self.after(UNDO_MS, self._forget, self.gone)
        self.draw()

    def _forget(self, gone):
        if self.gone is gone:
            self.gone = None
            self.draw()

    def _undrop(self):
        if self.app.undrop_chat(self.gone):
            self.gone = None
        self.draw()
