#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py — отдельное окно приложения (между GUI и CLI).

Возможности:
  • слева — лицо персонажа с живой мимикой (ui/face.py);
  • справа — чат: ваш рассказ, отзыв критика, дальнейшее обсуждение (как в соцсети);
  • панель настроек: прошлые чаты, персонаж, обращение к автору, модели, число прогонов судьи,
    приоритетные авторы. Тон персонажа — в persona.txt (D-251).

Запуск:  python ui/app.py     (нужен tkinter: python3 -t«tk»)

Работает, если заполнен ./secrets.toml. Без ключа доступен локальный анализ.
"""

import os
import random
import re
import sys
import queue
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog
import tkinter.font as tkfont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import face  # noqa: E402  (ui/face.py)
import sheets as sheets_mod  # noqa: E402  (ui/sheets.py)
import text_size  # noqa: E402  (ui/text_size.py)
from bubble import Bubble  # noqa: E402  (ui/bubble.py)
from past import PastChats  # noqa: E402  (ui/past.py)
from critic import address, config, guide, persona, petnames, pipeline, provider, reader, session, timing  # noqa: E402
from critic import motifs as motifs_mod  # noqa: E402
from critic import knowledge  # noqa: E402
from critic.config import MODELS, VOICE_FIRST  # noqa: E402
from critic.provider import ProviderError, check, make_provider  # noqa: E402

BG = "#12141c"
PANEL = "#1c1f2b"
FACE_BG = "#1c1f2b"        # фон лица/миниатюр — как в галерее эмоций (светлее BG)
CHAT = "#161922"
USER = "#2b3a55"
CRITIC = "#243447"
SYS = "#2a2114"
WHITE = "#eef2f8"
MUTED = "#9fb0c8"
ACCENT = "#3a7b8f"
STORY = "#3a3050"           # кнопки рассказа: открыть файл и разобрать (D-245)
LINK = "#7fcfe3"            # ссылка на методичку: светлее ACCENT, чтобы читалась на фоне сообщения

USER_MENU = "Как к [тебе|вам] обращаться"
INPUT_HINT = ("[Вставь|Вставьте] рассказ и [нажми|нажмите] «Разобрать рассказ» или [напиши|напишите] что угодно "
              "и [нажми|нажмите] «Поболтать» (Ctrl+Enter).")

GUTTER_W = 156          # ширина поля картинок (стартовое значение; дальше — по размеру шрифта)
FACE_LINES = 3          # высота картинки эмоции = 3 строки текста (D-179)
FACE_SCALE = 0.9        # ...чуть меньше (≈10%), чтобы точно не выше трёх строк (D-183)
COPY_SCALE = 3          # значок «копировать»: во сколько раз крупнее базового рисунка 18×16
COPY_DONE_MS = 1500     # мс: сколько после нажатия видна зелёная галочка
GREEN = "#2f7d4f"       # «Новый чат» и галочка «скопировано»
FACE_ASPECT = 152.0 / 168.0     # соотношение сторон лица (ширина / высота), если контент не найден
_EMO_TAG_RE = re.compile(r"\[\s*([а-яёА-ЯЁ]+)\s*\]")   # метка эмоции в отзыве: [восторг]

WAIT = (None, "проверяю…")       # модель спросили, ответа ещё нет


class TkAdapter:
    def __init__(self, c):
        self.c = c

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width=1):
        self.c.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                           fill=fill or "", outline=outline or "", width=width)

    def polygon(self, pts, fill=None, outline=None, width=1):
        self.c.create_polygon(*[v for p in pts for v in p],
                              fill=fill or "", outline=outline or "", width=width)

    def line(self, pts, fill, width=1):
        self.c.create_line(*[v for p in pts for v in p], fill=fill,
                           width=max(1, int(width)), capstyle="round")

    def text(self, cx, cy, s, fill, size=12, bold=False, anchor="center"):
        self.c.create_text(cx, cy, text=s, fill=fill,
                           font=("Sans", int(size), "bold" if bold else "normal"),
                           anchor="center")


SESSION_FILE = os.path.join(HERE, "session.json")     # открытый чат
CHATS_DIR = os.path.join(HERE, "chats")               # прошлые чаты (D-249)
TIMES_FILE = os.path.join(HERE, "times.json")         # сколько шли прошлые разборы (D-250)
IDLE_HOLD = 10000       # мс: сколько держим реакцию на ответ перед возвратом в idle
POS_MIN, POS_MAX = 20, 80     # с: удержание положительной эмоции
NP_MIN, NP_MAX = 2, 10        # с: удержание «рожицы»
NP_GAP_AFTER_SWITCH = 10      # с: пауза после смены положительной эмоции
NP_PER_MIN = 3                # максимум «рожиц» в минуту
POSITIVES = ["восторг", "умилена", "внимательна"]
NEGATIVES = ["скептична", "придирчива", "обижена", "задумчива", "озорство"]
MISCHIEF_MAX = 1.0             # с: «озорство» — не дольше 1 секунды
SEL_DARKEN = 0.8               # выделение: во сколько раз темнее фон сообщения
FREE_DOC = "Как выбирали бесплатную модель"
STORY_WORDS = 140              # слов в поле ввода: уже похоже на рассказ
WHEEL = ("<MouseWheel>", "<Button-4>", "<Button-5>")   # колесо: Tk 9 и Tk 8.6 на Linux
TYPING_MOODS = ["умилена", "внимательна", "скептична", "озорство"]  # разрешены при наборе текста
TYPING_CALM = ["умилена", "внимательна"]        # «спокойные» при наборе
TYPING_OUTBURST = ["скептична", "озорство"]     # «рожицы» при наборе


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


class ScrollFrame(tk.Frame):
    """Прокручиваемый контейнер: кладите содержимое в .inner."""

    def __init__(self, parent, bg):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.vs = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vs.set)
        self.vs.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self._win, width=e.width))

    def wheel(self, e):
        if self.inner.winfo_height() <= self.canvas.winfo_height():   # всё и так видно
            return
        step = {4: -1, 5: 1}.get(e.num) or int(-e.delta / 120)        # X11, Tk 8.6: кнопки 4 и 5
        self.canvas.yview_scroll(step, "units")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Writing Critic")
        self.configure(bg=BG)
        self._dark()
        self.geometry("1120x740")
        self.cfg = config.load_config()
        self.pc = config.provider_conf(self.cfg)
        self._busy = False
        self._models_win = None
        self._model_marks = {}               # (тип, адрес, ключ, модель) → (отвечает ли, причина), до выхода
        self._face_state = (0.97, 0.10, 0.35)   # текущее выражение (тон)
        self._face_orn = None                   # орнамент текущего пресета
        self._face_ovr = None                   # override текущего пресета
        self._face_name = None                  # имя текущей эмоции (для листов-картинок)
        self._sheet_cache = {}
        self._sheet = sheets_mod.load(self._read_sheet_pref())
        self._blink_on = False                  # моргание: глаза закрыты
        self._blink_job = None
        self._reply_at = self._reply_top = None  # начало ответа критика, пока он появляется
        self._hint_shown = False                 # плашка «Похоже на рассказ» уже показана
        self._case = None                         # последний разбор, каким его помнит чат (critic/case.py)
        self._old_brief = ""                      # конспект из чата, сохранённого до D-269
        self._chat_log = []                      # недавний диалог для контекста
        self._items = []                         # сообщения чата, чтобы вернуть их после закрытия (D-230)
        self._chat_id, self._chat_time = self._stamp()
        self._collapsed = {}                     # свёрнутые длинные сообщения пользователя
        self._typing = False                     # в поле ввода есть непробельный текст
        self._load_job = None                    # анимация «Разбираю рассказ…»
        self._uiq = queue.Queue()                # события из воркеров → главный поток
        self._load_tag = None
        self._load_dots = 0
        self._motifs = motifs_mod.pick()         # «образы»: 1 главный + 1 вспомогательный
        self._msg_seq = 0
        sizes = text_size.load()                # размеры прошлого запуска (D-219)
        self._ui_size = sizes["ui"]             # размер интерфейса и переписки (независимо)
        self._face_w, self._face_h = 152, 168   # размер картинки лица (обновится по шрифту)
        self._gutter_w = GUTTER_W               # ширина поля картинок слева от текста
        self._guide_size = sizes["guide"]       # размер текста методички (независимо)
        self._ui_widgets = []                   # (widget, base, bold, family, italic)
        self._hand_family = "Sans"              # «рукописный» шрифт (если есть в системе)

        root = tk.Frame(self, bg=BG)
        root.pack(fill="both", expand=True)

        # ---------------- левая колонка: лицо + настройки
        left = tk.Frame(root, bg=PANEL, width=400)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.left = left

        self.face_canvas = tk.Canvas(left, bg=FACE_BG, highlightthickness=0, height=300)
        self.face_canvas.pack(fill="x")
        self.face_ad = TkAdapter(self.face_canvas)
        self.face_canvas.bind("<Configure>", lambda e: self._draw_face())
        self.face_canvas.bind("<Button-1>", self._on_face_click)
        self.mood_lbl = self._reg(tk.Label(left, text="", bg=PANEL, fg=MUTED), 11)
        self.mood_lbl.pack(pady=(0, 2))
        self.motif_lbl = self._reg(tk.Label(left, text="", bg=PANEL, fg=MUTED,
                                            wraplength=330, justify="left"), 9)
        self.motif_lbl.pack(pady=(0, 6))

        # настройки — в ПРОКРУЧИВАЕМОЙ области
        self.settings = ScrollFrame(left, PANEL)
        self.settings.pack(fill="both", expand=True)
        self._build_settings(self.settings.inner)
        self.settings.canvas.bind("<Configure>", lambda e: self._wrap_settings(), add="+")
        self.after(50, self._wrap_settings)

        # ---------------- правая колонка: чат (со скроллом) + ввод (всегда внизу)
        right = tk.Frame(root, bg=CHAT)
        right.pack(side="left", fill="both", expand=True)

        headbar = tk.Frame(right, bg=CHAT)
        headbar.pack(side="top", fill="x", padx=14, pady=(10, 0))
        head = self._reg(tk.Label(headbar, text="Чат с критиком", bg=CHAT, fg=WHITE,
                                  anchor="w"), 13, True)
        head.pack(side="left")
        self.new_btn = self._reg(tk.Button(headbar, text="Новый чат", command=self._new_chat,
                                           bg=GREEN, fg=WHITE, relief="flat", padx=10, pady=2), 10)
        self.new_btn.pack(side="right")

        # ввод фиксируем ВНИЗУ (пакуем до чата), чтобы он всегда был виден
        inp = tk.Frame(right, bg=CHAT)
        inp.pack(side="bottom", fill="x", padx=14, pady=12)
        self.input = self._reg(tk.Text(inp, height=6, bg=PANEL, fg=WHITE, wrap="word",
                                       relief="flat", padx=8, pady=6), 12)
        self.input.pack(fill="x")
        self._how_long = self._reg(tk.Label(inp, bg=CHAT, fg="#e8c27a", anchor="w", justify="left"), 10)
        self._how_long.bind("<Configure>", lambda e: e.widget.config(wraplength=max(200, e.width - 4)))
        self._how_job = None
        self._input_hint = self._reg(tk.Label(self.input, text=self._you(INPUT_HINT), bg=PANEL, fg=MUTED, justify="left",
                                              cursor="xterm"), 12)
        self._input_hint.bind("<Button-1>", lambda e: self.input.focus_set())
        for seq in ("<<Modified>>", "<Configure>"):
            self.input.bind(seq, self._hint_fit)
        for seq in ("<Control-Return>", "<Control-KP_Enter>"):
            self.input.bind(seq, lambda e: (self.on_send(), "break")[1])
        self._hand_family = self._pick_hand_font()
        self._caption_photo = None

        bar = tk.Frame(inp, bg=CHAT)
        bar.pack(fill="x", pady=(6, 0))
        self._caption = tk.Label(bar, bg=CHAT, fg=ACCENT, justify="right")
        self._reg(tk.Button(bar, text="Выгрузить рассказ из файла", command=self.open_file, bg=STORY,
                  fg=WHITE, relief="flat", padx=10, pady=4), 10).pack(side="left")
        self._reg(tk.Button(bar, text="Методичка", command=self.open_guide, bg="#2a2f40",
                  fg=WHITE, relief="flat", padx=10, pady=4), 10).pack(side="left")
        act = tk.Frame(bar, bg=CHAT)
        act.pack(side="right")
        self.send_btn = self._reg(tk.Button(act, text="Поболтать", command=self.on_send,
                                            bg="#2f4a3a", fg=WHITE, relief="flat", padx=16, pady=4), 10)
        self.send_btn.pack(side="right", anchor="n")     # крайняя справа
        col = tk.Frame(act, bg=CHAT)                     # колонка «Разобрать рассказ» + приписка
        col.pack(side="right", padx=(0, 6))
        self.analyze_btn = self._reg(tk.Button(col, text="Разобрать рассказ", command=self.on_analyze,
                                               bg=STORY, fg=WHITE, relief="flat", padx=14, pady=4), 10)
        self.analyze_btn.pack(side="top", anchor="center")
        self._note = tk.Label(col, bg=CHAT)              # «(жрёт много токенов)» прямо под кнопкой
        self._note.pack(side="top", anchor="center", pady=(1, 0))
        self._note_photo = None
        self._caption.pack(side="right", padx=(0, 10))   # левее — со стрелкой на «Разобрать»
        self._copy_hint = tk.Label(bar, bg=CHAT)         # мелом: что делает значок у сообщений
        self._copy_hint_views = []
        self._caption_render()
        self._note_render()
        self._copy_hint_render()
        bar.bind("<Configure>", lambda e: self._copy_hint_fit())
        self.input.bind("<KeyRelease>", lambda e: (self._maybe_story_hint(), self._refresh_typing()))
        self.input.bind("<<Paste>>", lambda e: self.after(10, lambda: (self._maybe_story_hint(),
                                                                      self._refresh_typing())))
        self.input.bind("<FocusIn>", self._refresh_typing)

        # полотно чата — со СКРОЛЛОМ (занимает всё оставшееся место над вводом)
        chatwrap = tk.Frame(right, bg=CHAT)
        chatwrap.pack(side="top", fill="both", expand=True)
        self._gut = []                       # [{"idx", "mood", "cv"}] — поля лиц слева от текста
        self._pending_face = None
        self._pending_index = None
        self.chat = self._reg(tk.Text(chatwrap, bg=CHAT, fg=WHITE, wrap="word", state="normal",
                                      relief="flat", padx=8, pady=8,
                                      spacing1=3, spacing3=6), 12)
        cscroll = tk.Scrollbar(chatwrap, command=self._chat_yview)
        self._cscroll = cscroll
        self.chat.configure(yscrollcommand=self._chat_yscroll)
        # чат — «только для чтения», но с выделением и копированием
        self.chat.bind("<Key>", self._chat_key)
        self.chat.bind("<<Paste>>", lambda e: "break")
        self.chat.bind("<<Cut>>", lambda e: "break")
        self.chat.bind("<<Clear>>", lambda e: "break")
        self.chat.bind("<Button-2>", lambda e: "break")          # X11: средняя кнопка = вставка
        self.chat.bind("<Button-3>", self._chat_menu)
        self.chat.bind("<Control-c>", self._chat_copy)
        self.chat.bind("<Control-C>", self._chat_copy)
        self.chat.bind("<Control-a>", self._chat_select_all)
        self.chat.bind("<Control-A>", self._chat_select_all)
        # выделение: свой модификатор — фон выделенного становится ТЕМНЕЕ фона сообщения
        self.chat.tag_configure("sel", background="#3f6f9f", foreground="#ffffff")
        self.chat.tag_raise("sel")
        for seq in ("<ButtonRelease-1>", "<B1-Motion>", "<Double-Button-1>", "<Triple-Button-1>",
                    "<Button-1>", "<KeyRelease>", "<Shift-KeyRelease>"):
            self.chat.bind(seq, self._paint_selection, add="+")
        cscroll.pack(side="right", fill="y")
        self.chat.pack(side="left", fill="both", expand=True)
        self.chat.bind("<Configure>", lambda e: self._gutter_redraw(), add="+")
        for seq in WHEEL:                       # колесо/тачпад — переставить поля
            self.chat.bind(seq, lambda e: self.after_idle(self._gutter_redraw), add="+")
        # облачко Поли, пока идёт разбор: поверх чата + хвостик на лице (D-212, D-220)
        pane = tk.Canvas(root, bg=CHAT, highlightthickness=0)
        for seq in WHEEL:                       # над облачком чат тоже листается
            pane.bind(seq, lambda e, s=seq: self.chat.event_generate(
                s, **({"delta": e.delta} if s == "<MouseWheel>" else {})))
        self.bubble = Bubble(self, self.face_canvas, pane, right, self.chat, inp, CHAT)
        self.chat.tag_configure("user", background=USER, foreground=WHITE,
                                lmargin1=28, lmargin2=28, rmargin=40, justify="left")
        self.chat.tag_configure("critic", background=CRITIC, foreground=WHITE,
                                lmargin1=GUTTER_W, lmargin2=GUTTER_W, rmargin=140)
        self.chat.tag_configure("criticind", background=CRITIC, foreground=WHITE,
                                lmargin1=GUTTER_W, lmargin2=GUTTER_W, rmargin=140)
        self.chat.tag_configure("sys", background=SYS, foreground=MUTED,
                                lmargin1=8, lmargin2=8, rmargin=140)
        self.chat.tag_configure("who", foreground=ACCENT, font=("Sans", 10, "bold"))
        self.chat.tag_configure("uwho", foreground=ACCENT, font=("Sans", 10, "bold"),
                                lmargin1=28, lmargin2=28)

        self._apply_ui_font()           # сохранённый размер — и подписям, и картинке лица (D-177, D-219)
        self._sys(address.greeting(config.load_user(self.cfg)))
        self._no_key("judge", "voice")          # новичок без ключа: сразу сказать, где взять (D-221)
        self._idle_on = False
        self._idle_job = None
        self._idle_i = 0
        self._guide_text = None
        for seq in WHEEL:                       # колесо: прокрутка настроек
            self.bind_all(seq, self._on_wheel)
        self.bind_all("<Control-plus>", lambda e: self._change_ui_font(+1))
        self.bind_all("<Control-equal>", lambda e: self._change_ui_font(+1))
        self.bind_all("<Control-minus>", lambda e: self._change_ui_font(-1))
        self.bind_all("<Control-Key-0>", lambda e: self._change_ui_font(text_size.DEFAULT - self._ui_size))
        self.bind("<Configure>", self._on_root_resize)   # ширина левой панели по размеру окна
        self._update_motifs_label()
        self._start_idle()
        self._pump_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._open_wide()                      # окно сразу пошире (все кнопки влезают)
        self.update()                          # высоту блоков с лицами можно считать только в готовом окне
        self._restore_chat()

    def _dark(self):
        """Списки, счётчики и полосы прокрутки — в цветах окна, а не светлые системные (D-251)."""
        field, edge, hover = "#2a2f40", "#454c62", "#3a4058"
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=field, background=field, foreground=WHITE, arrowcolor=WHITE,
                     insertcolor=WHITE, bordercolor=edge, lightcolor=field, darkcolor=field, selectbackground=field,
                     selectforeground=WHITE, padding=3)
        st.map("TCombobox", fieldbackground=[("readonly", field)], background=[("active", hover)],
               bordercolor=[("focus", LINK)], selectbackground=[("!readonly", "focus", "#3f6f9f")])
        st.configure("Vertical.TScrollbar", background=hover, troughcolor=PANEL, bordercolor=PANEL, lightcolor=hover,
                     darkcolor=hover, arrowcolor=MUTED)
        st.map("Vertical.TScrollbar", background=[("active", edge)])
        for name, value in {
                "*TCombobox*Listbox.background": field, "*TCombobox*Listbox.foreground": WHITE,
                "*TCombobox*Listbox.selectBackground": "#3f6f9f", "*TCombobox*Listbox.selectForeground": WHITE,
                "*Spinbox.background": field, "*Spinbox.foreground": WHITE, "*Spinbox.buttonBackground": hover,
                "*Spinbox.insertBackground": WHITE, "*Spinbox.highlightBackground": edge, "*Spinbox.relief": "flat",
                "*Scrollbar.background": hover, "*Scrollbar.activeBackground": edge, "*Scrollbar.troughColor": PANEL,
                "*Scrollbar.highlightThickness": 0, "*Scrollbar.borderWidth": 0}.items():
            self.option_add(name, value)

    def _you(self, text):
        """Подсказка в том обращении, которое выбрал автор: [ты|вы] (critic/address.py)."""
        return address.you(text, config.load_user(self.cfg))

    def _readdress(self):
        """Сменились имя, пол или «ты» на «вы»: переписать подписи окна."""
        self._user_btn.config(text=self._you(USER_MENU))
        self._input_hint.config(text=self._you(INPUT_HINT))
        self._caption_render()

    def _hint_fit(self, _ev=None):
        """Подсказка внутри поля ввода видна, пока поле пустое."""
        self.input.edit_modified(False)
        if self.input.compare("end-1c", "==", "1.0"):
            self._input_hint.config(wraplength=max(200, self.input.winfo_width() - 30))
            self._input_hint.place(x=11, y=8)
        else:
            self._input_hint.place_forget()

    def _open_wide(self):
        """Открыть окно широко (по экрану), чтобы нижние кнопки не обрезались."""
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = int(sw * 0.98), int(sh * 0.96)
        try:
            self.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), 0))
        except Exception:
            pass
        self.minsize(min(1180, sw), 640)
        for fn in (lambda: self.state("zoomed"), lambda: self.attributes("-zoomed", True)):
            try: fn()
            except Exception: pass

    def _caption_render(self):
        """Подпись-стрелка: белый рукописный текст (Neucha, PIL); стрелка-примитив с загибом."""
        lines = [self._you("[прикрепил или напечатал рассказ?|прикрепила или напечатала рассказ?|рассказ уже в поле?|"
                           "прикрепили или напечатали рассказ?]"), self._you("[жми|жмите] сюда")]
        size = int(max(15, self._ui_size + 5) * 1.5)   # на четверть меньше прежнего ×2
        ttf = os.path.join(ROOT, "ui", "fonts", "Neucha.ttf")
        try:
            import math
            import random

            from PIL import Image, ImageDraw, ImageFont, ImageTk
            if not os.path.exists(ttf):
                raise FileNotFoundError(ttf)
            font = ImageFont.truetype(ttf, size)
            track = max(1, int(round(size * 0.09)))

            def lw(l, fnt=None, trk=None):
                fnt = fnt or font
                trk = track if trk is None else trk
                return sum(fnt.getlength(ch) for ch in l) + trk * max(0, len(l) - 1)

            pad = 6
            line_h = int(size * 1.2)
            arrow_w = int(size * 1.9)
            w = int(max(lw(l) for l in lines) + arrow_w + pad * 2)
            h = int(pad + line_h * len(lines) + pad)
            mask = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(mask)
            right = w - pad - arrow_w
            y = pad
            for l in lines:
                x = right - lw(l)
                for ch in l:
                    d.text((x, y), ch, font=font, fill=255)
                    x += font.getlength(ch) + track
                y += line_h
            lw_ = max(2, int(size * 0.10))
            ax1 = w - 1
            ax0 = ax1 - arrow_w
            ay = pad + line_h * (len(lines) - 1) + line_h * 0.30
            p0, p1, p2 = (ax0, ay), ((ax0 + ax1) / 2, ay + line_h * 0.42), (ax1, ay + line_h * 0.12)
            pts = []
            for i in range(25):
                t = i / 24
                mt = 1 - t
                pts.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
            d.line(pts, fill=255, width=lw_, joint="curve")
            ang = math.atan2(p2[1] - pts[-5][1], p2[0] - pts[-5][0])
            hs = max(4, int(size * 0.26))
            for da in (math.radians(26), math.radians(-26)):
                d.line([p2, (p2[0] + hs * math.cos(ang + math.pi + da),
                             p2[1] + hs * math.sin(ang + math.pi + da))], fill=255, width=lw_)
            px = mask.load()
            for yy in range(h):
                for xx in range(w):
                    if px[xx, yy] and random.random() < 0.02:
                        px[xx, yy] = 0
            base = Image.new("RGB", (w, h), CHAT)
            base = Image.composite(Image.new("RGB", (w, h), WHITE), base, mask)
            self._caption_photo = ImageTk.PhotoImage(base)
            self._caption.configure(image=self._caption_photo, text="")
            return
        except Exception:
            pass
        try:
            self._caption.configure(image="", text="\n".join(lines),
                                    font=(self._hand_family, size, "italic"))
        except Exception:
            pass

    def _chalk_photo(self, txt, size, icon=False):
        """Строка «мелом» (Neucha, PIL); icon — слева от неё значок «копировать» от руки."""
        import random

        from PIL import Image, ImageDraw, ImageFont, ImageTk
        f = ImageFont.truetype(os.path.join(ROOT, "ui", "fonts", "Neucha.ttf"), size)
        trk = max(1, int(round(size * 0.07)))
        side = int(size * 1.7) if icon else 0
        x = 4 + (side + int(size * 0.4) if icon else 0)
        w = int(x + sum(f.getlength(c) for c in txt) + trk * (len(txt) - 1)) + 4
        text_h = int(size * 1.3) + 4
        h = max(text_h, side + 4)
        mask = Image.new("L", (w, h), 0)
        if icon:
            k = 4                                        # рисуем крупно и уменьшаем: линии ровнее
            im = Image.new("L", (side * k, side * k), 0)
            d = ImageDraw.Draw(im)
            u = side * k / 100.0
            for pts in ([(7, 9), (61, 5), (63, 60), (5, 62), (8, 4)],
                        [(38, 39), (94, 36), (92, 93), (36, 95), (39, 34)]):
                d.line([(a * u, b * u) for a, b in pts], fill=255, joint="curve",
                       width=int(max(2, size * 0.10) * k))
            mask.paste(im.resize((side, side), Image.LANCZOS), (4, (h - side) // 2))
        d = ImageDraw.Draw(mask)
        for c in txt:
            d.text((x, 2 + (h - text_h) // 2), c, font=f, fill=255)
            x += f.getlength(c) + trk
        px = mask.load()
        for yy in range(h):
            for xx in range(w):
                if px[xx, yy] and random.random() < 0.02:
                    px[xx, yy] = 0
        base = Image.new("RGB", (w, h), CHAT)
        return ImageTk.PhotoImage(Image.composite(Image.new("RGB", (w, h), WHITE), base, mask))

    def _note_render(self):
        """Мелкая «меловая» приписка под кнопкой «Разобрать рассказ»: (жрёт много токенов)."""
        txt = "(жрёт много токенов)"
        size = max(9, int(round(max(15, self._ui_size + 5) * 1.5 * 0.8)))
        try:
            self._note_photo = self._chalk_photo(txt, size)
            self._note.configure(image=self._note_photo, text="")
        except Exception:
            self._note.configure(image="", text=txt, font=(self._hand_family, size, "italic"))

    def _copy_hint_render(self):
        """Подсказка мелом справа от «Методички»: значок у сообщений — это кнопка «копировать»."""
        size = int(max(15, self._ui_size + 5) * 1.5)
        texts = ("- кнопка копировать", "копировать")      # полная и короткая, если места мало
        try:
            self._copy_hint_views = [{"image": self._chalk_photo(t, size, icon=True), "text": ""}
                                     for t in texts]
        except Exception:
            self._copy_hint_views = [{"image": "", "text": "⧉ " + t,
                                      "font": (self._hand_family, size, "italic")} for t in texts]
        self._copy_hint_fit()

    def _copy_hint_fit(self):
        """Полная подсказка, если помещается в ряд; иначе короткая; не влезла и она — прячем."""
        hint, bar = self._copy_hint, self._copy_hint.master
        used = sum(w.winfo_reqwidth() for w in bar.winfo_children() if w is not hint)
        for view in self._copy_hint_views:
            hint.configure(**view)
            if bar.winfo_width() >= used + hint.winfo_reqwidth() + 40:
                if not hint.winfo_manager():
                    hint.pack(side="left", padx=(20, 0))
                return
        hint.pack_forget()

    def _pick_hand_font(self):
        """Первый доступный «рукописный» шрифт, иначе обычный."""
        try:
            fams = set(tkfont.families(self))
        except Exception:
            fams = set()
        for name in ("URW Chancery L", "Comic Neue", "Comic Sans MS", "Segoe Print",
                     "Bradley Hand", "Caveat", "Z003", "Chancery", "Cursive"):
            if name in fams:
                return name
        return "Sans"

    # -------------------------------------------- лист эмоций (рендеры/кастомные PNG)
    def _sheet_pref_path(self):
        return os.path.join(ROOT, "ui", "current_sheet.txt")

    def _read_sheet_pref(self):
        try:
            v = open(self._sheet_pref_path(), encoding="utf-8").read().strip()
            return v or sheets_mod.default_name()
        except Exception:
            return sheets_mod.default_name()

    def _save_sheet_pref(self, name):
        try:
            open(self._sheet_pref_path(), "w", encoding="utf-8").write(name + "\n")
        except Exception:
            pass

    def _on_sheet_change(self, _ev=None):
        name = self._sheet_var.get()
        self._sheet = sheets_mod.load(name)
        self._sheet_cache = {}
        self._save_sheet_pref(name)
        self._apply_face_metrics()      # пересобрать картинки лиц под новый лист
        self._draw_face()
        self._sys(f"Лица персонажа: {name}")

    def _content_bbox(self, images, thresh=18, pad=3):
        """Общий прямоугольник «содержимого» лиц (по всем эмоциям) — чтобы обрезать пустые поля.

        У листов фон поля совпадает с `FACE_BG`; рамка картинки лежит за пределами поля.
        """
        try:
            from PIL import Image, ImageChops
            box = None
            for im in images.values():
                bg = Image.new("RGB", im.size, FACE_BG)
                diff = ImageChops.difference(im.convert("RGB"), bg).convert("L")
                b = diff.point(lambda p: 255 if p > thresh else 0).getbbox()
                if not b:
                    continue
                box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]),
                                             max(box[2], b[2]), max(box[3], b[3]))
            if not box:
                return None
            w0, h0 = next(iter(images.values())).size
            l, t, r, b = box
            return (max(0, l - pad), max(0, t - pad), min(w0, r + pad), min(h0, b + pad))
        except Exception:
            return None

    def _build_thumbs(self, size=None):
        """Картинки лица по эмоциям для чата: обрезаем пустые поля и тянем на всю высоту поля."""
        w, h = size or (self._face_w, self._face_h)
        try:
            from PIL import Image, ImageDraw, ImageTk
            sh = self._sheet
            raw = {}
            if sh["kind"] == "procedural":
                mod = sh["module"]

                class _Pil:
                    def __init__(self, d): self.d = d
                    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width=1):
                        self.d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill,
                                       outline=outline, width=max(1, int(width)))
                    def polygon(self, pts, fill=None, outline=None, width=1):
                        if fill: self.d.polygon(pts, fill=fill)
                        if outline: self.d.line(list(pts) + [pts[0]], fill=outline,
                                                width=max(1, int(width)))
                    def line(self, pts, fill, width=1):
                        self.d.line(list(pts), fill=fill, width=max(1, int(width)))
                    def text(self, cx, cy, s, fill, size=12, bold=False, anchor="center"):
                        self.d.text((cx, cy), s, fill=fill, anchor="mm")

                for name, cfg in sh["moods"].items():
                    e, o, s = cfg[0], cfg[1], cfg[2]
                    orn = cfg[3] if len(cfg) > 3 else None
                    ov = cfg[4] if len(cfg) > 4 else None
                    im = Image.new("RGB", (152, 168), FACE_BG)
                    mod.draw(_Pil(ImageDraw.Draw(im)), e, o, s, cx=76, cy=92,
                             scale=0.34, ornament=orn, overrides=ov)
                    raw[name] = im
            else:
                rects = sh.get("rects") or {}
                field = sheets_mod.field_rect(sh.get("meta"))
                for name, path in sh["images"].items():
                    im = Image.open(path).convert("RGB")
                    rect = rects.get(name) or field
                    if rect:
                        x, y, rw, rh = rect
                        im = im.crop((x, y, x + rw, y + rh))
                    raw[name] = im
            bb = self._content_bbox(raw)            # обрезаем пустые поля у всех эмоций одинаково
            self._face_bbox = bb
            out = {}
            for name, im in raw.items():
                if bb:
                    im = im.crop(bb)
                im = im.resize((max(1, w), max(1, h)), Image.LANCZOS)
                out[name] = (im, ImageTk.PhotoImage(im))
            return out
        except Exception:
            return {}

    def _sheet_photo(self, name, w, h, blink=False):
        if self._sheet["kind"] == "procedural":
            return None
        key = (name, w, h, bool(blink))
        if key in self._sheet_cache:
            return self._sheet_cache[key]
        try:
            from PIL import Image, ImageTk
            src = sheets_mod.face_image(self._sheet, name, blink)
            if not src:
                return None
            path, rect = src
            im = sheets_mod.display_image(path, rect, (w, h))
            ph = ImageTk.PhotoImage(im)
            self._sheet_cache[key] = ph
            return ph
        except Exception:
            return None

    def _thumb_for(self, mood):
        t = self._thumb.get(mood) or self._thumb.get("скептична") or self._thumb.get("обижена")
        return t[1] if t else None

    def _line_pitch(self):
        """Полный шаг строки чата в пикселях (высота букв + отбивки сверху/снизу)."""
        try:
            import tkinter.font as tkfont
            ls = tkfont.Font(font=self.chat.cget("font")).metrics("linespace")
        except Exception:
            ls = 18
        try:
            s1 = int(float(self.chat.cget("spacing1")))
            s3 = int(float(self.chat.cget("spacing3")))
        except Exception:
            s1 = s3 = 0
        return max(8, ls + s1 + s3)

    def _face_px(self):
        """Картинка эмоции — высотой в FACE_LINES строк чата (с масштабом FACE_SCALE)."""
        h = max(20, int(round(self._line_pitch() * FACE_LINES * FACE_SCALE)))
        bb = getattr(self, "_face_bbox", None)
        if bb:
            bw = max(1, bb[2] - bb[0])
            bh = max(1, bb[3] - bb[1])
            aspect = bw / bh
        else:
            aspect = FACE_ASPECT
        w = max(20, int(round(h * aspect)))
        return w, h

    def _apply_face_metrics(self):
        """Пересчитать размер картинки лица под шрифт, обновить отступ и перерисовать поля (D-177).

        Два прохода: сначала по пропорции лица, затем — по фактическим границам контента
        (чтобы картинка занимала поле целиком, без пустых полос сверху/снизу).
        """
        self._face_bbox = None
        self._face_w, self._face_h = self._face_px()
        self._thumb = self._build_thumbs((self._face_w, self._face_h))
        self._face_w, self._face_h = self._face_px()
        self._gutter_w = self._face_w + 4
        self._thumb = self._build_thumbs((self._face_w, self._face_h))
        try:
            for tag in ("critic", "criticind"):
                self.chat.tag_configure(tag, lmargin1=self._gutter_w,
                                        lmargin2=self._gutter_w, rmargin=140)
        except Exception:
            pass
        self._rebuild_faces()

    def _rebuild_faces(self):
        """Перерисовать уже созданные поля лиц новым размером (после смены шрифта/листа)."""
        entries = [(g["idx"], g["mood"]) for g in self._gut]
        for g in self._gut:
            try: g["cv"].destroy()
            except Exception: pass
        self._gut = []
        for idx, mood in entries:
            img = self._thumb_for(mood)
            if img is None:
                continue
            cv = tk.Canvas(self.chat, width=self._gutter_w, height=self._face_h,
                           bg=CHAT, highlightthickness=0)
            cv.create_image(self._gutter_w - 2, 0, image=img, anchor="ne")
            self._gut.append({"idx": idx, "mood": mood, "cv": cv})
        self._gutter_redraw()

    def _put_face(self, mood, inline=False):
        if inline:
            # лицо рисуется в отдельном поле слева; привязываем к началу абзаца
            if self._thumb_for(mood):
                self._pending_face = mood            # имя эмоции; картинку возьмём при flush
                self._pending_index = self.chat.index("end-1c")
        else:
            img = self._thumb_for(mood)
            if img:
                self.chat.configure(state="normal")
                self.chat.image_create("end", image=img, padx=6, pady=4, align="top")

    def _on_root_resize(self, e):
        if e.widget is self:
            # левая панель: доля ширины, но в разумных пределах — иначе на широком окне
            # (окно открывается «во весь экран») настройки раздуваются на пол-экрана (D-184)
            self.left.config(width=max(320, min(440, int(self.winfo_width() * 0.32))))
            self._draw_face()
            self._wrap_settings()
            self._gutter_redraw()

    # -------------------------------------------------- настройки (перед запуском)
    def _build_settings(self, parent):
        box = tk.Frame(parent, bg=PANEL)
        box.pack(fill="both", expand=True, padx=14, pady=6)

        tk.Label(box, text="Чат: «Поболтать» — диалог, «Разобрать рассказ» — полный разбор",
                 bg=PANEL, fg=MUTED, font=("Sans", 8), wraplength=320,
                 justify="left").pack(anchor="w")

        self.past = PastChats(box, self, PANEL, WHITE, MUTED)
        self.past.pack(fill="x", pady=(6, 0))

        self._user_btn = self._reg(tk.Button(box, text=self._you(USER_MENU),
                                             command=self.open_user_dialog, bg="#2a2f40", fg=WHITE,
                                             relief="flat", padx=10, pady=4, anchor="w"), 10)
        self._user_btn.pack(anchor="w", pady=(6, 0))
        self._reg(tk.Button(box, text="Персонаж: внешность и характер",
                            command=self.open_persona_editor, bg="#2a2f40", fg=WHITE,
                            relief="flat", padx=10, pady=4, anchor="w"),
                  10).pack(anchor="w", pady=(6, 0))

        tk.Label(box, text="Лица персонажа", bg=PANEL, fg=WHITE,
                 font=("Sans", 10, "bold")).pack(anchor="w", pady=(8, 0))
        self._sheet_var = tk.StringVar(value=self._sheet["name"])
        sheet_cb = ttk.Combobox(box, textvariable=self._sheet_var,
                                values=sheets_mod.list_sheets(), width=24, state="readonly")
        sheet_cb.pack(anchor="w")
        sheet_cb.bind("<<ComboboxSelected>>", self._on_sheet_change)
        for seq in WHEEL:
            sheet_cb.bind(seq, self._wheel_over_combo)

        # ---- приоритетные авторы: ВЫПАДАЮЩЕЕ меню с галочками → concepts/preferred_authors.txt
        self._author_vars = {}
        self._authors_entries = []
        self._authors_popup = None
        try:
            from critic.knowledge import load_literature, preferred_folders
            lit = load_literature() or {}
            pref = preferred_folders()
            for a in lit.get("authors", []):
                if a.get("folder"):
                    self._authors_entries.append((a.get("name", a["folder"]), a["folder"]))
            # авторы с КУПЛЕННЫМИ (локальными) произведениями
            for w in (lit.get("local_works", {}) or {}).get("items", []):
                if w.get("folder"):
                    self._authors_entries.append(
                        (f"{w.get('author', w['folder'])} (локально)", w["folder"]))
            for label, f in self._authors_entries:
                self._author_vars[f] = tk.BooleanVar(value=f in pref)
        except Exception:
            pass
        self._authors_btn = tk.Button(box, text="Приоритетные авторы ▾",
                                      command=self._open_authors_popup, bg="#2a2f40",
                                      fg=WHITE, relief="flat", padx=10, pady=4, anchor="w")
        self._authors_btn.pack(anchor="w", pady=(8, 0))
        self._update_authors_label()

        sr = tk.Frame(box, bg=PANEL); sr.pack(anchor="w", pady=(8, 0))
        tk.Label(sr, text="Размер текста:", bg=PANEL, fg=WHITE).pack(side="left")
        for sign, step in (("A−", -1), ("A+", +1)):
            self._reg(tk.Button(sr, text=sign, command=lambda n=step: self._change_ui_font(n),
                                bg="#2a2f40", fg=WHITE, relief="flat", padx=10, pady=2),
                      10).pack(side="left", padx=(4, 0))

        self._reg(tk.Button(box, text="Модели и провайдеры",
                            command=self.open_models_dialog, bg="#2a2f40", fg=WHITE,
                            relief="flat", padx=10, pady=4, anchor="w"),
                  10).pack(anchor="w", pady=(8, 0))
        self.m_judge = tk.StringVar(value=self.pc["models"].get("judge") or MODELS[0])
        # одна модель и для голоса (отзыв), и для диалога («Поболтать») — D-186
        self.m_voice = tk.StringVar(value=self.pc["models"].get("voice")
                                    or self.pc["models"].get("chat") or MODELS[1])
        self._models_lbl = tk.Label(box, text="", bg=PANEL, fg=MUTED, font=("Sans", 8),
                                    wraplength=320, justify="left")
        self._models_lbl.pack(anchor="w")

        self._runs_row = rr = tk.Frame(box, bg=PANEL)     # видна, пока судья платный (D-242)
        tk.Label(rr, text="Прогонов судьи:", bg=PANEL, fg=WHITE).pack(side="left")
        self.rmin = tk.IntVar(value=self.pc["params"].get("n_runs_min", 2))
        self.rmax = tk.IntVar(value=self.pc["params"].get("n_runs_max", 5))
        tk.Spinbox(rr, from_=1, to=5, width=3, textvariable=self.rmin).pack(side="left", padx=4)
        tk.Label(rr, text="…", bg=PANEL, fg=WHITE).pack(side="left")
        tk.Spinbox(rr, from_=1, to=8, width=3, textvariable=self.rmax).pack(side="left", padx=4)
        for v in (self.rmin, self.rmax):
            v.trace_add("write", self._save_runs)
        self._update_models_label()
        self._seed_ui_fonts(box)            # масштабируем подписи/кнопки настроек

    def _save_runs(self, name, *_a):
        """Число прогонов судьи помним между запусками; «не меньше» не бывает больше, чем «не больше»."""
        try:
            lo, hi = min(5, max(1, self.rmin.get())), min(8, max(1, self.rmax.get()))
        except tk.TclError:                    # поле пустое: число ещё печатают
            return
        if lo > hi:
            lo, hi = (lo, lo) if name == str(self.rmin) else (hi, hi)
        for v, n in ((self.rmin, lo), (self.rmax, hi)):
            if v.get() != n:
                v.set(n)
        if (lo, hi) != (self.pc["params"].get("n_runs_min"), self.pc["params"].get("n_runs_max")):
            try:
                config.save_runs(self.cfg, lo, hi)
            except OSError as e:
                self._sys(f"Не удалось сохранить число прогонов: {e}")

    def _wrap_settings(self):
        """Перенос длинных подписей настроек по ширине панели (вместо обрезки)."""
        try:
            wid = self.settings.inner.winfo_width()
            if wid <= 1:
                wid = max(200, self.left.winfo_width() - 30)
            wrap = max(140, wid - 26)

            def walk(w):
                for ch in w.winfo_children():
                    if isinstance(ch, tk.Label):
                        try: ch.configure(wraplength=wrap)
                        except Exception: pass
                    walk(ch)
            walk(self.settings.inner)
        except Exception:
            pass

    def _seed_ui_fonts(self, w):
        """Зарегистрировать подписи/кнопки интерфейса, чтобы рос вместе с размером UI."""
        seen = {id(x[0]) for x in self._ui_widgets}
        for ch in w.winfo_children():
            if isinstance(ch, (tk.Label, tk.Button)) and id(ch) not in seen:
                try:
                    f = ch.cget("font")
                    parts = list(f) if isinstance(f, (tuple, list)) else str(f).split()
                    size, bold = 10, False
                    for part in parts[1:]:
                        sp = str(part)
                        if sp.lstrip("-").isdigit():
                            size = int(sp)
                        elif "bold" in sp:
                            bold = True
                    self._reg(ch, size, bold)
                except Exception:
                    pass
            if ch.winfo_children():
                self._seed_ui_fonts(ch)

    def _open_authors_popup(self):
        """Попап с галочками: открывается/закрывается по клику; можно отметить несколько."""
        p = self._authors_popup
        if p is not None and p.winfo_exists():        # повторный клик — закрыть
            p.destroy(); self._authors_popup = None; return
        top = tk.Toplevel(self)
        self._authors_popup = top
        top.title("Приоритетные авторы")
        top.configure(bg=PANEL)
        tk.Label(top, text=self._you("[Отметь|Отметьте] приоритетных авторов"), bg=PANEL, fg=WHITE,
                 font=("Sans", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 4))
        for label, f in self._authors_entries:
            tk.Checkbutton(top, text=label, variable=self._author_vars[f], command=self._save_prefs, bg=PANEL,
                           fg=WHITE, selectcolor=PANEL, activebackground=PANEL,
                           activeforeground=WHITE, anchor="w").pack(anchor="w", padx=10)
        tk.Button(top, text="Готово", command=top.destroy,
                  bg="#20503a", fg=WHITE, relief="flat", padx=12, pady=4).pack(pady=8)
        top.update_idletasks()
        btn, ht = self._authors_btn, top.winfo_reqheight() + 40              # 40 — заголовок окна
        y = btn.winfo_rooty() + btn.winfo_height()
        if y + ht > self.winfo_screenheight():                               # снизу не влезает — над кнопкой
            y = max(0, btn.winfo_rooty() - ht)
        top.geometry(f"+{btn.winfo_rootx()}+{y}")
        top.bind("<FocusOut>", lambda e: top.destroy() if top.winfo_exists() else None)

    def _update_authors_label(self):
        n = sum(1 for v in self._author_vars.values() if v.get())
        self._authors_btn.config(text=f"Приоритетные авторы ({n}) ▾")

    def _save_prefs(self):
        folders = [f for f, v in self._author_vars.items() if v.get()]
        try:
            knowledge.save_preferred(folders)
            self._update_authors_label()
        except Exception as e:
            self._sys(f"Не удалось сохранить приоритеты: {e}")

    # ------------------------------------------------------------------ лицо
    def set_face(self, ent, off, sas):
        """Отрисовка по тону (для анимации отзыва)."""
        self._face_state = (ent, off, sas)
        self._face_orn = None
        self._face_ovr = None
        self._face_name = None
        self.mood_lbl.config(text=self._mood(ent, off, sas))
        self._draw_face()

    def _mood_cfg(self, name):
        """Конфиг эмоции из текущего листа (если процедурный); откат на face.MOODS."""
        sh = self._sheet
        moods = sh.get("moods") if sh.get("kind") == "procedural" else None
        if moods:
            if name in moods:
                return moods[name]
            if "внимательна" in moods:
                return moods["внимательна"]
        return face.MOODS.get(name) or face.MOODS["внимательна"]

    def _set_face_named(self, name):
        """Отрисовка по ИМЕНИ эмоции (с орнаментом и overrides) — как в галерее."""
        cfg = self._mood_cfg(name)
        self._face_state = (cfg[0], cfg[1], cfg[2])
        self._face_orn = cfg[3] if len(cfg) > 3 else None
        self._face_ovr = cfg[4] if len(cfg) > 4 else None
        self._face_name = name
        self.mood_lbl.config(text=self._face_name or self._mood(cfg[0], cfg[1], cfg[2]))
        self._draw_face()

    def _draw_face(self):
        c = self.face_canvas
        w, h = max(1, c.winfo_width()), max(1, c.winfo_height())
        ent, off, sas = self._face_state
        c.delete("all")
        sh = self._sheet
        if sh["kind"] == "procedural":
            scale = max(0.30, min(1.4, min(w / 540.0, h / 450.0)))
            sh["module"].draw(self.face_ad, ent, off, sas, style="cartoon",
                              cx=w / 2.0, cy=h / 2.0, scale=scale,
                              ornament=self._face_orn, overrides=self._face_ovr,
                              blink=self._blink_on)
        else:
            name = self._face_name or self._mood(ent, off, sas)
            img = self._sheet_photo(name, w, h, blink=self._blink_on)
            if img:
                c.create_image(w / 2.0, h / 2.0, image=img)
        if getattr(self, "bubble", None):
            self.bubble.redraw_tail()

    # ---- облачко ожидания (ui/bubble.py)
    def bubble_font(self):
        """Кегль облачка в пикселях — от строки чата: растёт вместе с A+/A−."""
        return max(14, int(tkfont.Font(font=self.chat["font"]).metrics("linespace") * 1.1))

    def on_bubble(self, item):
        """Лицо на время реплики; облачка нет — снова задумчивое, как весь разбор."""
        if self._busy:
            self._set_face_named("задумчива" if item is None else
                                 "умилена" if item.get("quote") else "внимательна")

    # ---- «живое» лицо: планировщик эмоций с правилами (см. docs/EMOTIONS.md)
    def _start_idle(self):
        if self._idle_job:
            try: self.after_cancel(self._idle_job)
            except Exception: pass
        self._idle_on = True
        self._np_events = []           # метки времени «рожиц» (для лимита ≤3/мин)
        self._begin_positive()
        self._schedule_blink()

    def _stop_idle(self):
        self._idle_on = False
        if self._idle_job:
            try: self.after_cancel(self._idle_job)
            except Exception: pass
            self._idle_job = None
        if self._blink_job:
            try: self.after_cancel(self._blink_job)
            except Exception: pass
            self._blink_job = None
        if self._blink_on:             # прервали моргание — открыть глаза, иначе закрыты до следующего
            self._blink_on = False
            self._draw_face()
        job = getattr(self, "_mischief_job", None)
        if job:
            try: self.after_cancel(job)
            except Exception: pass
            self._mischief_job = None

    # ---- моргание: раз в 10–15 с на 200–400 мс (интервалы случайные), поверх эмоции
    def _schedule_blink(self):
        if self._blink_job:
            try: self.after_cancel(self._blink_job)
            except Exception: pass
        lo, hi = (5000, 8000) if self._busy else (10000, 15000)   # при разборе — чаще
        self._blink_job = self.after(random.randint(lo, hi), self._blink_start)

    def _blink_start(self):
        self._blink_on = True
        self._draw_face()
        self._blink_job = self.after(random.randint(200, 400), self._blink_end)

    def _blink_end(self):
        self._blink_on = False
        self._draw_face()
        self._schedule_blink()

    def _on_face_click(self, _ev=None):
        """Клик по лицу (слева сверху) → озорство на ≤1 с, затем вернуть эмоцию."""
        if self._busy:
            return
        self._set_face_named("озорство")
        job = getattr(self, "_mischief_job", None)
        if job:
            try: self.after_cancel(job)
            except Exception: pass
        self._mischief_job = self.after(int(MISCHIEF_MAX * 1000), self._end_mischief)

    def _end_mischief(self):
        self._mischief_job = None
        if self._idle_on and not self._busy and getattr(self, "_pos_name", None):
            self._set_face_named(self._pos_name)
        else:
            self._set_face_named("внимательна")     # в чате/разборе — к «вниманию»

    def _begin_positive(self):
        if not self._idle_on:
            return
        self._pos_name = random.choice(TYPING_CALM if self._typing else POSITIVES)
        self._set_face_named(self._pos_name)
        now = time.time()
        self._pos_until = now + random.uniform(POS_MIN, POS_MAX)     # 20–80 с
        # первая возможная «рожица» — не раньше NP_GAP_AFTER_SWITCH после смены
        self._np_due = now + random.uniform(NP_GAP_AFTER_SWITCH, 30)
        self._tick()

    def _tick(self):
        if not self._idle_on:
            return
        now = time.time()
        self._np_events = [t for t in self._np_events if now - t < 60]
        if now >= self._pos_until:                     # пора менять положительную
            self._begin_positive(); return
        if now >= self._np_due and self._np_due <= self._pos_until \
                and len(self._np_events) < NP_PER_MIN:  # можно «скорчить рожицу»
            self._do_outburst(); return
        wait = max(0.2, min(self._pos_until, self._np_due) - now)
        self._idle_job = self.after(int(wait * 1000), self._tick)

    def _do_outburst(self):
        self._np_events.append(time.time())
        if self._typing:                               # при наборе — скептичность или озорство
            f = random.choice(TYPING_OUTBURST)
            dur = random.uniform(NP_MIN, NP_MAX)
            if f == "озорство":
                dur = min(dur, MISCHIEF_MAX)
            seq = [(f, dur)]
        else:
            n = random.choice([1, 2])                  # «рожицы» идут по 1–2 подряд
            seq = [(random.choice(NEGATIVES), random.uniform(NP_MIN, NP_MAX)) for _ in range(n)]
        self._play_np(seq, 0)

    def _play_np(self, seq, i):
        if not self._idle_on:
            return
        if i >= len(seq):                              # вернуться к положительной
            self._set_face_named(self._pos_name)
            self._np_due = time.time() + random.uniform(8, 20)
            self._tick(); return
        f, dur = seq[i]
        if f == "озорство":
            dur = min(dur, MISCHIEF_MAX)           # озорство — не более 1 с
        self._set_face_named(f)
        self.after(int(dur * 1000), lambda: self._play_np(seq, i + 1))

    def _on_wheel(self, e):
        """Прокрутка настроек колесом, когда курсор над левой панелью."""
        try:
            anc = self.winfo_containing(e.x_root, e.y_root)
        except KeyError:                       # раскрытый список Combobox: листается сам
            return
        while anc is not None:
            if anc is self.past.box and self.past.wheel(e):
                return
            if anc is self.settings:
                self.settings.wheel(e)
                return
            anc = getattr(anc, "master", None)

    def _wheel_over_combo(self, e):
        """Над закрытым списком колесо листает настройки, а не меняет выбранное."""
        self._on_wheel(e)
        return "break"

    def _mood(self, e, o, s):
        if e > 0.85 and o < 0.3: return "восторг"
        if e > 0.65 and o < 0.3 and s < 0.5: return "умилена"
        if o > 0.75: return "обижена"
        if e < 0.4 and s > 0.65: return "скептична"
        if o > 0.55: return "придирчива"
        return "внимательна"

    # -------------------------------------------------------------- чат
    def _append(self, tag, who, text, copy=False):
        self.chat.configure(state="normal")
        if who:
            self.chat.insert("end", who + " ", "who")      # в строку (текст справа от лица)
        i0 = self.chat.index("end-1c")
        self.chat.insert("end", text.strip(), tag)
        self._tag_refs(i0, "end-1c")
        if tag.startswith("critic"):
            self._tag_links(i0, guide.links(text.strip()))
        if copy:
            self._copy_mark(text.strip(), tag)
        self.chat.insert("end", "\n\n", tag)
        self._follow()
        self._gutter_redraw()
        return i0

    def _follow(self):
        """Показать новое: ответ критика — с первой строки (`_reply_at`), остальное — конец чата."""
        if not self._reply_at:
            self.chat.see("end")
        elif self._reply_top in (None, self.chat.index("@0,0")):     # автор сам листает — не дёргать
            self.chat.yview(self._reply_at)
            self._reply_top = self.chat.index("@0,0")

    def _reply_from_here(self):
        self._reply_at, self._reply_top = self.chat.index("end-1c"), None

    # --- чат: только чтение, но с выделением/копированием
    def _chat_key(self, e):
        ks = e.keysym
        if ks in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
                  "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return None
        if (e.state & 0x4) and ks.lower() in ("c", "a"):          # Ctrl+C / Ctrl+A
            return None
        if ks == "Insert" and (e.state & 0x4):
            return None
        return "break"                                            # остальное — правку блокируем

    @staticmethod
    def _darken(color, k=SEL_DARKEN):
        """Затемнить цвет на долю k (для фона выделения)."""
        try:
            h = color.lstrip("#")
            r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
            return "#%02x%02x%02x" % (max(0, int(r * k)), max(0, int(g * k)), max(0, int(b * k)))
        except Exception:
            return "#2b3a55"

    def _paint_selection(self, _ev=None):
        """Подсветить выделение: фон темнее фона «плашки» (user/critic/sys)."""
        try:
            self.chat.tag_remove("selx", "1.0", "end")
        except Exception:
            pass
        try:
            a, b = self.chat.index("sel.first"), self.chat.index("sel.last")
        except Exception:
            return
        base = CHAT
        names = self.chat.tag_names(a)
        for t, col in (("user", USER), ("critic", CRITIC), ("sys", SYS)):
            if t in names:
                base = col
                break
        try:
            self.chat.tag_configure("selx", background=self._darken(base), foreground=WHITE)
            self.chat.tag_add("selx", a, b)
            self.chat.tag_raise("selx")
        except Exception:
            pass

    def _copy_text(self, text):
        """Положить текст в буфер обмена; True — получилось."""
        try:
            self.clipboard_clear()
            self.clipboard_append(text or "")
            return True
        except Exception:
            return False

    @staticmethod
    def _copy_draw(cv, bg, done=False):
        """Рисунок значка: два квадрата или, сразу после копирования, галочка на зелёном."""
        k = COPY_SCALE
        cv.delete("all")
        cv.configure(bg=GREEN if done else bg)
        if done:
            cv.create_line(4 * k, 8 * k, 8 * k, 12 * k, 14 * k, 4 * k, fill=WHITE, width=2 * k,
                           capstyle="round", joinstyle="round")
            return
        cv.create_rectangle(2 * k, 2 * k, 10 * k, 10 * k, outline=MUTED, width=k)
        cv.create_rectangle(7 * k, 6 * k, 15 * k, 14 * k, outline=ACCENT, width=k)

    def _copy_click(self, cv, text, bg):
        """Скопировать и показать галочку; повторный клик продлевает её."""
        if not self._copy_text(text):
            return
        if getattr(cv, "done_job", None):
            cv.after_cancel(cv.done_job)

        def restore():
            cv.done_job = None
            if cv.winfo_exists():                  # чат могли очистить раньше
                self._copy_draw(cv, bg)

        self._copy_draw(cv, bg, done=True)
        cv.done_job = self.after(COPY_DONE_MS, restore)

    def _copy_mark(self, text, tag):
        """Значок «копировать» (два квадрата) в конце сообщения: клик кладёт текст в буфер.

        `tag` — тег сообщения: без него значок встаёт у левого края, под картинку эмоции.
        """
        bg = USER if tag == "user" else CRITIC
        try:
            self.chat.configure(state="normal")
            cv = tk.Canvas(self.chat, width=18 * COPY_SCALE, height=16 * COPY_SCALE, bg=bg,
                           highlightthickness=0, cursor="hand2")
            self._copy_draw(cv, bg)
            cv.bind("<Button-1>", lambda _e: self._copy_click(cv, text, bg))
            for seq in WHEEL:                   # над значком чат тоже листается
                cv.bind(seq, lambda e, s=seq: self.chat.event_generate(
                    s, **({"delta": e.delta} if s == "<MouseWheel>" else {})))
            self.chat.insert("end", " ", tag)
            self.chat.window_create("end", window=cv)
            self.chat.tag_add(tag, "end-2c", "end-1c")
            return cv
        except Exception:
            return None

    def _chat_copy(self, _ev=None):
        try:
            sel = self.chat.get("sel.first", "sel.last")
        except Exception:
            return "break"
        self.clipboard_clear()
        self.clipboard_append(sel)
        return "break"

    def _chat_select_all(self, _ev=None):
        self.chat.tag_add("sel", "1.0", "end-1c")
        self._paint_selection()
        return "break"

    def _chat_menu(self, e):
        m = tk.Menu(self, tearoff=0, bg=PANEL, fg=WHITE,
                    activebackground="#2a2f40", activeforeground=WHITE)
        m.add_command(label="Копировать", command=self._chat_copy)
        m.add_command(label="Выделить всё", command=self._chat_select_all)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            try: m.grab_release()
            except Exception: pass
        return "break"

    def _user(self, t):
        """Сообщение пользователя: по левому краю с небольшим отступом; длинное — свёрнуто."""
        LIMIT = 500
        t = (t or "").strip()
        self.chat.configure(state="normal")
        self.chat.insert("end", "Я\n", ("who", "uwho"))
        if len(t) <= LIMIT and t.count("\n") < 10:   # короткое и без «полотна» строк
            self.chat.insert("end", t, "user")
            self._copy_mark(t, "user")
            self.chat.insert("end", "\n\n", "user")
            self.chat.see("end")
            return
        tag = f"um{self._msg_seq}"; self._msg_seq += 1
        short = t[:LIMIT].rstrip() + " …"
        self.chat.insert("end", short, ("user", tag))
        self._msg_toggle(tag, t, short)
        self._copy_mark(t, "user")
        self.chat.insert("end", "\n", "user")
        self.chat.insert("end", "\n")
        self.chat.see("end")

    def _msg_toggle(self, tag, full, short):
        """Кнопка «Развернуть/Свернуть» снизу-справа от сообщения."""
        fr = tk.Frame(self.chat, bg=USER)
        btn = self._reg(tk.Button(fr, text="Развернуть ▾", command=lambda: self._toggle_msg(tag),
                                  bg="#2a2f40", fg=WHITE, relief="flat", padx=8, pady=1), 10)
        btn.pack()
        self.chat.insert("end", "\n", "user")          # строка кнопки — у левого края
        self.chat.window_create("end", window=fr)
        self.chat.tag_add("user", "end-2c", "end-1c")
        self._collapsed[tag] = {"full": full, "short": short, "btn": btn, "expanded": False}

    def _toggle_msg(self, tag):
        st = self._collapsed.get(tag)
        if not st:
            return
        self.chat.configure(state="normal")
        rng = self.chat.tag_ranges(tag)
        pos = rng[0] if rng else "end"
        if rng:
            self.chat.delete(rng[0], rng[1])
        st["expanded"] = not st["expanded"]
        self.chat.insert(pos, st["full"] if st["expanded"] else st["short"], ("user", tag))
        try:
            st["btn"].configure(text="Свернуть ▴" if st["expanded"] else "Развернуть ▾")
        except Exception:
            pass
        self.chat.see("end")
        self._gutter_redraw()
    def _critic(self, t, indent=False):
        self._append("criticind" if indent else "critic", None, t, copy=True)
        self._flush_face()
    def _sys(self, t): return self._append("sys", "•", self._you(t))

    def _no_key(self, *roles):
        """Нет ключа для роли → сообщение со ссылкой на «Модели и провайдеры» (D-223)."""
        try:
            for role in roles:
                config.provider_for(self.cfg, role)
            return False
        except ProviderError:
            pass
        menu = "«Модели и провайдеры»"
        text = f"Чтобы критик ответил, нужен ключ API. [Впиши|Впишите] его в меню {menu}: "
        text += ("там есть бесплатные модели и подсказка, где взять ключ."
                 if config.free_services() else "без ключа модели недоступны.")
        text = self._you(text)
        start = self._sys(text)
        self._link(start, text.index(menu), text.index(menu) + len(menu), "open_models", self.open_models_dialog)
        return True

    # -------------------------------------------------------------- действия
    def open_file(self):
        kinds = [f"*{e}" for e in reader.EXT] + [f"*{e.upper()}" for e in reader.EXT]
        p = filedialog.askopenfilename(filetypes=[("Рассказы", kinds), ("Все файлы", "*")])
        if not p:
            return
        try:
            with open(p, "rb") as f:
                text = reader.read(f.read())
        except (OSError, reader.ReadError) as e:           # набранное в поле остаётся
            self._sys(f"Не удалось прочитать файл: {getattr(e, 'strerror', None) or e}")
            return
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self._refresh_typing()
        self._sys(f"Загружен файл: {os.path.basename(p)}")

    # --- чат между запусками (D-230)
    def _keep(self, *items):
        """Запомнить сообщения и записать открытый чат. False — записать не вышло."""
        if items:
            self._items += items
            self._chat_time = time.time()
        chat = self._chat_data(self.input.get("1.0", "end").strip())
        kept = session.save(SESSION_FILE, (chat["items"] or chat["draft"]) and chat)
        if items:
            self.past.draw()
        return kept

    @staticmethod
    def _stamp():
        now = time.time()
        return str(int(now * 1000)), now

    def _chat_data(self, draft=""):
        return {"id": self._chat_id, "time": self._chat_time, "items": self._items, "log": self._chat_log,
                "case": self._case, "brief": self._old_brief, "motifs": self._motifs, "draft": draft}

    def _close(self):
        self._keep()
        self.destroy()

    def _restore_chat(self):
        """Вернуть чат прошлого запуска. Текст, на который не успели ответить, — снова в поле ввода."""
        old = session.load(SESSION_FILE)
        if old:
            self._show_chat(old, "Это [твой|ваш] прошлый чат. Начать заново — «Новый чат».")
        self.past.draw()

    def _show_chat(self, old, note=""):
        self._items = items = old["items"]
        now = self._stamp()
        self._chat_id, self._chat_time = old.get("id") or now[0], old.get("time") or now[1]
        self._chat_log, self._case, self._old_brief = old.get("log") or [], old.get("case"), old.get("brief") or ""
        self._motifs = old.get("motifs") or self._motifs
        self._update_motifs_label()
        draft, cut = old.get("draft") or "", bool(items) and items[-1].get("who") == "user"
        if cut and not draft:
            draft = items.pop().get("text", "")
        for m in items:
            text = m.get("text", "")
            if m.get("who") == "user":
                self._user(text)
            elif m.get("who") == "review":
                self._draw_review(text)
                self._sys(m.get("runs", ""))
            else:
                self._put_face(m.get("mood", "внимательна"), inline=True)
                self._critic(text, indent=True)
        self.input.insert("1.0", draft)
        self._refresh_typing()
        if items or cut:
            self._hint_shown = True
            note = " ".join(filter(None, (note, cut and "Ответить на последнее сообщение критик не успел.")))
            if note:
                self._sys(note)

    # --- прошлые чаты (D-249): открытый лежит в SESSION_FILE, остальные — в CHATS_DIR по файлу на чат
    @staticmethod
    def _chat_file(cid):
        return os.path.join(CHATS_DIR, f"{cid}.json")

    def chats(self):
        """Все чаты для списка, свежие первыми."""
        rows = [{**c, "now": False} for c in session.past(CHATS_DIR) if c["id"] != self._chat_id]
        if self._items:
            rows.append({"id": self._chat_id, "title": session.title({"items": self._items}),
                         "time": self._chat_time, "now": True})
        return sorted(rows, key=lambda c: -c["time"])

    def _put_away(self, draft=""):
        """Убрать открытый чат в папку прошлых. False — не вышло, с экрана его убирать нельзя."""
        if not self._items and not draft or session.save(self._chat_file(self._chat_id), self._chat_data(draft)):
            return True
        self._sys("Не удалось сохранить этот чат: [проверь|проверьте] место на диске и права на папку ui/chats.")
        return False

    def _new_chat(self):
        """Новый чат; набранное, но не отправленное остаётся в поле ввода."""
        if self._busy or self._items and not self._put_away():
            return
        self._blank_chat()
        self._sys("Новый чат. [Вставь|Вставьте] текст: «Поболтать» — поговорить, "
                  "«Разобрать рассказ» — полный разбор.")
        self._sys("Образы на сегодня — " + motifs_mod.label(self._motifs) + ".")

    def open_chat(self, cid):
        if self._busy or cid == self._chat_id:
            return
        chat = session.load(self._chat_file(cid))
        if chat and not self._put_away(self.input.get("1.0", "end").strip()):
            return
        if chat:
            self._blank_chat()
            self.input.delete("1.0", "end")
            self._show_chat({**chat, "id": cid})
            if self._keep():
                session.save(self._chat_file(cid), None)
        self.past.draw()

    def drop_chat(self, cid):
        """Удалить чат и отдать его содержимое, чтобы можно было вернуть."""
        if self._busy:
            return None
        if cid == self._chat_id:
            chat = self._chat_data()
            self._blank_chat()
        else:
            chat = session.load(self._chat_file(cid))
        session.save(self._chat_file(cid), None)
        return {**chat, "id": cid} if chat else None

    def undrop_chat(self, chat):
        return session.save(self._chat_file(chat["id"]), chat)

    def _blank_chat(self):
        """Чистый лист: ни переписки, ни контекста (конспект разбора, история), новые темы шуток."""
        self._stop_loading()
        try:
            self.chat.configure(state="normal")
            self.chat.delete("1.0", "end")
        except Exception:
            pass
        self._chat_log = []
        self._case, self._old_brief = None, ""
        self._hint_shown = False
        self._collapsed = {}
        for g in self._gut:
            try: g["cv"].destroy()
            except Exception: pass
        self._gut = []
        self._pending_face = self._pending_index = None
        self._roll_motifs()
        self._items = []
        self._chat_id, self._chat_time = self._stamp()
        self._keep()
        self.past.draw()

    def _update_motifs_label(self):
        """Темы для шуток/метафор сессии — под лицом персонажа."""
        try:
            sel = self._motifs or {}
            main, others = sel.get("main"), (sel.get("others") or [])
            txt = ""
            if main:
                txt = "темы шуток: главная — " + main
                if others:
                    txt += "; вторая — " + ", ".join(others)
            self.motif_lbl.config(text=txt)
        except Exception:
            pass

    def _roll_motifs(self, announce=False):
        self._motifs = motifs_mod.pick()
        self._update_motifs_label()
        if announce and self._motifs.get("main"):
            self._sys("Образы на сегодня — " + motifs_mod.label(self._motifs) + ".")

    # --- анимация «Разбираю рассказ…» (точки исчезают → 1 → 2 → 3, шаг 1 с)
    def _sys_loading(self, base="Разбираю рассказ"):
        self.chat.configure(state="normal")
        self.chat.insert("end", "• ", "who")
        self._load_pos = self.chat.index("end-1c")
        self._load_title = self._load_base = base
        self._load_tag = f"load{self._msg_seq}"; self._msg_seq += 1
        self._load_dots = 0
        self.chat.insert("end", base, ("sys", self._load_tag))
        self.chat.insert("end", "\n\n", "sys")
        self.chat.see("end")
        self._load_step()

    def _set_loading_base(self, base):
        """Сменить текст индикатора («Разбираю рассказ (судья: прогон 3/5 · размышляет, 8400 зн.)») без сброса анимации."""
        if not getattr(self, "_load_tag", None):
            return
        self._load_base = f"{self._load_title} ({base})"
        try:
            self.chat.configure(state="normal")
            rng = self.chat.tag_ranges(self._load_tag)
            if rng:
                self.chat.delete(rng[0], rng[1])
                self.chat.insert(self._load_pos, self._load_base + "." * self._load_dots,
                                 ("sys", self._load_tag))
                self.chat.see("end")
        except Exception:
            pass

    def _load_step(self):
        try:
            self.chat.configure(state="normal")
            rng = self.chat.tag_ranges(self._load_tag)
            if rng:
                self.chat.delete(rng[0], rng[1])
            self.chat.insert(self._load_pos, self._load_base + "." * self._load_dots,
                             ("sys", self._load_tag))
            self.chat.see("end")
        except Exception:
            pass
        self._load_dots = (self._load_dots + 1) % 4      # 0 → 1 → 2 → 3 → 0
        self._load_job = self.after(1000, self._load_step)

    def _stop_loading(self):
        if getattr(self, "_load_job", None):
            try: self.after_cancel(self._load_job)
            except Exception: pass
            self._load_job = None
        if getattr(self, "_load_tag", None):
            try:
                self.chat.configure(state="normal")
                rng = self.chat.tag_ranges(self._load_tag)
                if rng:
                    self.chat.delete(rng[0], rng[1])
                    self.chat.insert(rng[0], self._load_base + "…", ("sys", self._load_tag))
            except Exception:
                pass

    def _persona_text(self, limit=4000):
        """Блок персонажа для промптов: имя/роль + лист + строка про автора (D-204/D-205)."""
        return persona.for_prompt(user=config.load_user(self.cfg), limit=limit)

    @staticmethod
    def _dialog_bar(w):
        """Ряд кнопок внизу окна. Пакуется первым: иначе при крупном масштабе экрана его обрезает."""
        row = tk.Frame(w, bg=PANEL)
        row.pack(side="bottom", fill="x", padx=14, pady=14, before=w.pack_slaves()[0])
        return row

    def open_user_dialog(self):
        """Как обращаться к автору: пол, имя, ласковые обращения (user.toml; D-204/D-207/D-209)."""
        w = tk.Toplevel(self)
        try: w.transient(self)
        except Exception: pass
        w.title(self._you(USER_MENU))
        w.configure(bg=PANEL)
        u = config.load_user(self.cfg)
        # ready — имя, для которого список готов; edited — имя, при котором его правил автор;
        # fresh — имя, для которого список придуман в этом окне; job — номер последнего запроса
        st = {"ready": u["pet_names_for"], "edited": None, "fresh": None, "job": 0,
              "pending": None, "saved": False, "auto": False}
        known = {}                       # имя → список, уже бывший в этом окне (вернуть, если передумали)

        def check(text, var, command=None, kind=tk.Checkbutton, **kw):
            return kind(w, text=text, variable=var, command=command, bg=PANEL, fg=WHITE,
                        selectcolor=PANEL, activebackground=PANEL, activeforeground=WHITE, **kw)

        def entry(var):
            e = tk.Entry(w, textvariable=var, bg="#2a2f40", fg=WHITE, insertbackground=WHITE,
                         disabledbackground=PANEL, disabledforeground=MUTED, relief="flat")
            e.pack(fill="x", padx=14, ipady=5)
            return e

        tk.Label(w, text="Пол", bg=PANEL, fg=WHITE, anchor="w").pack(fill="x", padx=14, pady=(14, 2))
        gvar = tk.StringVar(value=u["gender"] or "n")
        for val, lbl in (("m", "мужской"), ("f", "женский"), ("n", "не указывать")):
            check(lbl, gvar, lambda: on_gender(), tk.Radiobutton, value=val).pack(anchor="w", padx=14)

        fvar = tk.BooleanVar(value=u["formal"])
        tk.Label(w, text="Обращение", bg=PANEL, fg=WHITE, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        for val, lbl in ((False, "на «ты»"), (True, "на «вы»")):
            check(lbl, fvar, kind=tk.Radiobutton, value=val).pack(anchor="w", padx=14)

        tk.Label(w, text="Имя (необязательно)", bg=PANEL, fg=WHITE, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        name_var = tk.StringVar(value=u["name"])
        name_ent = entry(name_var)

        pet_on = tk.BooleanVar(value=u["pet_names_on"])
        check("Ласковые обращения", pet_on, lambda: on_toggle()).pack(anchor="w", padx=14, pady=(12, 2))
        pets_var = tk.StringVar(value=", ".join(u["pet_names"]))
        pets_ent = entry(pets_var)
        hint = tk.Label(w, text="", bg=PANEL, fg=MUTED, font=("Sans", 9), anchor="nw",
                        justify="left", wraplength=440, height=3)
        hint.pack(fill="x", padx=14, pady=(4, 0))
        only_name = self._you("Критик будет звать [тебя|вас] только по имени.")
        idle_hint = "Через запятую. Можно поправить или удалить лишние."

        def set_pets(text):
            st["auto"] = True
            pets_var.set(text)
            st["auto"] = False
            st["edited"] = None

        def on_edit(*_):
            if not st["auto"]:
                st["edited"] = name_var.get().strip()

        pets_var.trace_add("write", on_edit)

        def suggest(force=False):
            """Попросить модель голоса придумать обращения, если для этого имени их ещё нет."""
            name = name_var.get().strip()
            if not pet_on.get() or not name:
                return
            if not force and name in (st["ready"], st["edited"], st["pending"]):
                return
            owner = st["edited"] or st["ready"]
            if owner:
                known[owner] = pets_var.get()
            st["job"] += 1
            st["pending"] = st["ready"] = None
            if not force and name in known:
                set_pets(known[name])
                st["ready"] = name
                hint.config(text=idle_hint)
                return
            set_pets("")
            st["pending"] = name
            hint.config(text=f"Придумываю обращения для имени «{name}»…")
            threading.Thread(target=self._worker_petnames, daemon=True,
                             args=(name, gvar.get(), self.m_voice.get(), done, st["job"])).start()

        def done(job, name, forms, err):
            if job != st["job"]:
                return
            st["pending"] = None
            if st["saved"]:
                self._store_petnames(name, forms, err)
                return
            if not w.winfo_exists():
                return
            if err:
                hint.config(text=self._you(f"Не получилось придумать ({err[:120]}). [Впиши|Впишите] свои, через запятую."))
                return
            if st["edited"] == name:
                hint.config(text=idle_hint)
                return
            set_pets(", ".join(forms))
            st["ready"] = st["fresh"] = name
            hint.config(text=idle_hint)

        def on_name(_ev=None):
            # потеря фокуса самим окном (Alt+Tab) — ещё не конец ввода имени
            if _ev is None or w.focus_lastfor() is not name_ent:
                suggest()

        def on_gender():
            name = name_var.get().strip()
            auto = st["edited"] != name and name and name in (st["fresh"], st["pending"])
            suggest(force=bool(auto))

        def on_toggle():
            pets_ent.config(state="normal" if pet_on.get() else "disabled")
            hint.config(text=idle_hint if pet_on.get() else only_name)
            suggest(force=not pets_var.get().strip())

        name_ent.bind("<FocusOut>", lambda e: w.after_idle(lambda: w.winfo_exists() and on_name(e)))
        name_ent.bind("<Return>", lambda e: on_name())

        def save():
            name = name_var.get().strip()
            if name not in (st["ready"], st["edited"]):
                suggest()
            own = bool(name) and name in (st["ready"], st["edited"])
            pets = petnames.parse_list(pets_var.get()) if own else []
            try:
                config.save_user(self.cfg, name, gvar.get(), pet_names_on=bool(pet_on.get()),
                                 pet_names=pets, pet_names_for=name if own else "",
                                 formal=bool(fvar.get()))
            except Exception as e:
                self._sys(f"Не удалось сохранить: {e}")
                return
            st["saved"] = True
            self.cfg = config.load_config()
            self._readdress()
            self._sys("Обращение к автору сохранено."
                      + (" Ласковые обращения придумываю…" if st["pending"] and not own else ""))
            w.destroy()

        row = self._dialog_bar(w)
        tk.Button(row, text="Сохранить", command=save, bg="#20503a", fg=WHITE,
                  relief="flat", padx=14, pady=4).pack(side="left")
        tk.Button(row, text="Закрыть", command=w.destroy, bg="#2a2f40", fg=WHITE,
                  relief="flat", padx=10, pady=4).pack(side="right")

        if pet_on.get():
            hint.config(text=idle_hint)
            suggest()
        else:
            pets_ent.config(state="disabled")
            hint.config(text=only_name)
        w.update_idletasks()                 # размер — по содержимому: шрифты зависят от масштаба экрана
        wd, ht = max(480, w.winfo_reqwidth()), max(400, w.winfo_reqheight())
        w.geometry(f"{wd}x{ht}")
        w.minsize(wd, ht)

    def _worker_petnames(self, name, gender, model, done, job):
        try:
            forms, err = petnames.generate(config.provider_for(self.cfg, "voice"), model,
                                           name, gender), ""
        except Exception as e:
            forms, err = [], str(e) or "сбой"
        self._post(done, job, name, forms, err)

    def _store_petnames(self, name, forms, err):
        """Обращения пришли уже после «Сохранить»: дописать, если имя то же и список ещё не задан."""
        u = config.load_user(config.load_config())
        if u["name"] != name or not u["pet_names_on"] or u["pet_names_for"] == name:
            return
        if err:
            self._sys(f"Не получилось придумать ласковые обращения ({err[:200]}). "
                      "[Впиши|Впишите] свои: «" + USER_MENU + "».")
            return
        try:
            config.save_user(self.cfg, name, u["gender"], pet_names=forms, pet_names_for=name)
        except Exception as e:
            self._sys(f"Не удалось сохранить обращения: {e}")
            return
        self.cfg = config.load_config()
        self._sys("Буду звать [тебя|вас] ласково: " + ", ".join(forms)
                  + ". Поправить — «" + USER_MENU + "».")

    def open_persona_editor(self):
        """Редактор внешности и характера персонажа (persona.txt)."""
        path = str(persona.FILE)
        w = tk.Toplevel(self)
        try: w.transient(self)
        except Exception: pass
        w.title("Персонаж: внешность и характер")
        w.configure(bg=PANEL)
        w.geometry("760x620")
        tk.Label(w, text=f"Файл: {os.path.relpath(path, ROOT)}  (читают и голос, и чат)",
                 bg=PANEL, fg=MUTED, anchor="w").pack(fill="x", padx=14, pady=(10, 4))
        fr = tk.Frame(w, bg=PANEL); fr.pack(fill="both", expand=True, padx=14)
        sb = tk.Scrollbar(fr); sb.pack(side="right", fill="y")
        t = tk.Text(fr, wrap="word", bg="#2a2f40", fg=WHITE, insertbackground=WHITE,
                    relief="flat", padx=10, pady=8, font=("Sans", self._ui_size),
                    yscrollcommand=sb.set)
        t.pack(fill="both", expand=True)
        sb.config(command=t.yview)
        try:
            t.insert("1.0", open(path, encoding="utf-8").read())
        except Exception as e:
            self._sys(f"Не удалось прочитать файл персонажа: {e}")

        def save():
            try:
                persona.save(t.get("1.0", "end-1c"))
            except Exception as e:
                self._sys(f"Не удалось сохранить персонажа: {e}")
                return
            self._sys("Персонаж сохранён (persona.txt).")
            w.destroy()

        row = self._dialog_bar(w)
        tk.Button(row, text="Сохранить", command=save, bg="#20503a", fg=WHITE,
                  relief="flat", padx=14, pady=4).pack(side="left")
        tk.Button(row, text="Закрыть", command=w.destroy, bg="#2a2f40", fg=WHITE,
                  relief="flat", padx=10, pady=4).pack(side="right")

    def _update_models_label(self):
        """Короткая сводка «Судья/Голос — провайдер, тип» под кнопкой «Модели и провайдеры»; там же — нужен ли
        выбор прогонов судьи."""
        if config.free_judge(self.cfg):
            self._runs_row.pack_forget()
        else:
            self._runs_row.pack(anchor="w", pady=4)
        try:
            pv = config.providers(self.cfg)
            rl = config.roles(self.cfg)
            j = pv.get(rl.get("judge"), {})
            v = pv.get(rl.get("voice"), {})
            self._models_lbl.configure(text=(
                f"Судья: {self.m_judge.get()}  [{j.get('label','?')}, {j.get('kind','?')}]\n"
                f"Голос/диалог: {self.m_voice.get()}  [{v.get('label','?')}, {v.get('kind','?')}]"))
        except Exception:
            pass

    def _mark_draw(self, parent, mark):
        """Кружок у модели: зелёный с галочкой — отвечает, красный с крестом — нет, белый — не проверена."""
        d = tkfont.Font(font=("Sans", 9)).metrics("linespace")
        cv = tk.Canvas(parent, width=d, height=d, bg=PANEL, highlightthickness=0)
        ok, u = mark[0], d / 18.0
        cv.create_oval(1, 1, d - 2, d - 2, outline="", fill={True: "#2f9e5b", False: "#d0453a"}.get(ok, "#ffffff"))
        lines = {True: [(5, 9, 8, 12.5, 13, 5.5)], False: [(5.5, 5.5, 12, 12), (12, 5.5, 5.5, 12)]}
        for pts in lines.get(ok, []):
            cv.create_line(*[p * u for p in pts], fill="#ffffff", width=max(2, int(2.2 * u)), capstyle="round")
        if mark == WAIT:
            for x in (5, 9, 13):
                cv.create_oval((x - 1) * u, 8 * u, (x + 1) * u, 10 * u, outline="", fill="#5b6478")
        return cv

    def _chalk_note(self, lines, arrow=None, size=None):
        """Записка «мелом» (шрифт Neucha) на фоне PANEL; опц. стрелка (left/down).

        Возвращает PhotoImage (урони его на Label и сохрани ссылку) либо None."""
        size = int(size or max(13, int(round(max(15, self._ui_size + 5) * 1.4))))
        ttf = os.path.join(ROOT, "ui", "fonts", "Neucha.ttf")
        try:
            import random

            from PIL import Image, ImageDraw, ImageFont, ImageTk
            if not os.path.exists(ttf):
                raise FileNotFoundError(ttf)
            f = ImageFont.truetype(ttf, size)
            trk = max(1, int(round(size * 0.08)))

            def lw(s):
                return sum(f.getlength(c) for c in s) + trk * max(0, len(s) - 1)

            pad = 6
            aw = int(size * 1.7) if arrow == "left" else 0
            ah = int(size * 1.3) if arrow == "down" else 0
            line_h = int(size * 1.25)
            tw = int(max(lw(l) for l in lines))
            w = pad * 2 + aw + tw
            h = pad * 2 + line_h * len(lines) + ah
            mask = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(mask)
            x0, y = pad + aw, pad
            for l in lines:
                x = x0
                for c in l:
                    d.text((x, y), c, font=f, fill=255)
                    x += f.getlength(c) + trk
                y += line_h
            lwd = max(2, int(size * 0.10))
            hs = max(3, int(size * 0.22))
            if arrow == "left":
                ay = pad + line_h // 2
                d.line([(pad + aw - 2, ay), (pad + 2, ay)], fill=255, width=lwd)
                d.line([(pad + 2, ay), (pad + 2 + hs, ay - hs)], fill=255, width=lwd)
                d.line([(pad + 2, ay), (pad + 2 + hs, ay + hs)], fill=255, width=lwd)
            elif arrow == "down":
                ax = pad + aw + tw // 2
                y0 = pad + line_h * len(lines) + 1
                d.line([(ax, y0), (ax, y0 + ah - 4)], fill=255, width=lwd)
                d.line([(ax, y0 + ah - 4), (ax - hs, y0 + ah - 4 - hs)], fill=255, width=lwd)
                d.line([(ax, y0 + ah - 4), (ax + hs, y0 + ah - 4 - hs)], fill=255, width=lwd)
            px = mask.load()
            for yy in range(h):
                for xx in range(w):
                    if px[xx, yy] and random.random() < 0.02:
                        px[xx, yy] = 0
            base = Image.new("RGB", (w, h), PANEL)
            base = Image.composite(Image.new("RGB", (w, h), WHITE), base, mask)
            return ImageTk.PhotoImage(base)
        except Exception:
            return None

    def open_models_dialog(self):
        """«Модели и провайдеры»: роли, под ними провайдеры 0–2 с галочкой «использовать» (D-195, D-221)."""
        if self._models_win is not None and self._models_win.winfo_exists():
            self._models_win.lift()
            self._models_win.focus_set()
            return
        w = self._models_win = tk.Toplevel(self)
        w.withdraw()
        w.title("Модели и провайдеры")
        w.configure(bg=PANEL)
        sf = ScrollFrame(w, PANEL)
        sf.pack(side="top", fill="both", expand=True, padx=(14, 0))
        box = tk.Frame(sf.inner, bg=PANEL); box.pack(fill="x", padx=(0, 14), pady=(10, 4))
        wrap = tkfont.Font(font=("Sans", 9)).measure("0") * 84

        service, free = next(iter(config.free_services().items()), ("", None))
        pv = config.providers(self.cfg)
        roles = config.roles(self.cfg)
        slots = ([config.FREE] if free else []) + ["slot1", "slot2"]
        var, on, bodies, key_was = {}, {}, {}, {}
        chosen = {}                              # (роль, слот) → модель, выбранная в этом окне
        lists = {s: p.get("models") for s, p in pv.items()}      # свой список моделей; None — обычный (D-226)
        listing = {}                             # слот → перерисовать его открытый список
        model = {"judge": tk.StringVar(value=self.m_judge.get()),
                 "voice": tk.StringVar(value=self.m_voice.get())}
        role_cb, model_cb = {}, {}
        good = {r: (roles[r], model[r].get()) for r in ("judge", "voice")}    # на чём роли работают сейчас
        known = set(pv)
        st = {"job": None, "saved": False}
        for s, p in pv.items():
            for role in ("judge", "voice"):
                if p.get(role + "_model"):
                    chosen[role, s] = p[role + "_model"]

        def lab(parent, text, bold=False, **kw):
            la = tk.Label(parent, text=self._you(text), bg=PANEL, fg=WHITE if bold else MUTED, anchor="w",
                          justify="left", wraplength=wrap,
                          font=("Sans", 10, "bold") if bold else ("Sans", 9))
            la.pack(fill="x", **(kw or {"pady": (6, 0)}))
            return la

        def ent(parent, name, title, show=None):
            lab(parent, title)
            tk.Entry(parent, textvariable=var[name], bg="#2a2f40", fg=WHITE, insertbackground=WHITE,
                     relief="flat", show=show).pack(fill="x", pady=2)

        def combo(parent, values=(), width=20, state="readonly", **kw):
            cb = ttk.Combobox(parent, values=list(values), width=width, state=state, **kw)
            for seq in WHEEL:                    # колесо листает окно, а не меняет выбранное
                cb.bind(seq, lambda e: (sf.wheel(e), "break")[1])
            return cb

        # --- что сейчас выбрано
        def caption(slot):
            if slot == config.FREE:
                return f"0 · {free['label']} (бесплатно)"
            return f"{slot[-1]} · {var[slot + '.label'].get().strip() or 'без названия'}"

        def active():
            return [s for s in slots if on[s].get()]

        def usual(slot):
            """Список моделей, пока его не меняли."""
            if slot == config.FREE:
                return list(dict.fromkeys(free["judge"] + free["voice"]))
            return config.usual_models(var[slot + ".kind"].get(), var[slot + ".url"].get())

        def models_of(slot):
            return lists.get(slot) or usual(slot)

        def models_for(role):
            return models_of(roles[role])

        def set_role(role, slot):
            chosen[role, roles[role]] = model[role].get()
            roles[role] = slot
            pick_model(role)

        def suggested(role):
            known = models_for(role)
            first = [free[role][0]] if roles[role] == config.FREE else VOICE_FIRST if role == "voice" else ()
            return next((m for m in known if m in first), known[0] if known else "")

        def pick_model(role):
            model[role].set(chosen.get((role, roles[role])) or suggested(role))

        def rekind(slot):
            lists[slot] = None                       # у другого типа другие модели
            for role in ("judge", "voice"):
                known = models_for(role)
                if roles[role] == slot and known and model[role].get() not in known:
                    model[role].set(suggested(role))
            refresh()

        def refresh(*_a):
            for role in role_cb:
                role_cb[role].config(values=[caption(s) for s in active()])
                role_cb[role].set(caption(roles[role]))
                model_cb[role].config(values=models_for(role))

        def fit():
            """Окно — по содержимому; если оно выше экрана, появляется прокрутка."""
            w.update_idletasks()
            other = w.winfo_reqheight() - sf.winfo_reqheight()          # кнопки и строка ошибки
            need, room = sf.inner.winfo_reqheight(), w.winfo_screenheight() - 110 - other
            sf.vs.pack_forget()
            if need > room:
                sf.vs.pack(side="right", fill="y", before=sf.canvas)
            else:
                sf.canvas.yview_moveto(0)
            wd = sf.inner.winfo_reqwidth() + 14 + sf.vs.winfo_reqwidth()
            ht = other + min(need, room)
            shown = w.winfo_viewable()
            x = w.winfo_x() if shown else max(0, (w.winfo_screenwidth() - wd) // 2)
            y = w.winfo_y() if shown else max(0, (w.winfo_screenheight() - ht) // 3)
            wd = max(wd, w.winfo_width()) if shown else wd
            w.minsize(wd, min(ht, 360))
            size = f"{wd}x{ht}"
            if not shown or y + ht > w.winfo_screenheight() - 60:
                size += f"+{x}+{max(0, min(y, w.winfo_screenheight() - 60 - ht))}"
            w.geometry(size)

        def say(text):
            err.config(text=self._you(text))
            fit()

        def toggle(slot):
            text = ""
            if not active():
                on[slot].set(True)
                text = st["note"] = "Хотя бы один провайдер должен быть включён."
            moved = [r for r in ("judge", "voice") if not on[roles[r]].get()]
            for role in moved:
                set_role(role, active()[0])
            if moved:
                who = " и ".join({"judge": "судья", "voice": "голос"}[r] for r in moved)
                text = st["note"] = f"Теперь на провайдере «{caption(active()[0])}»: {who}."
            for s in slots:
                if on[s].get():
                    bodies[s].pack(fill="x", padx=(24, 0), pady=(0, 4))
                else:
                    bodies[s].pack_forget()
            refresh()
            say(text) if text else fit()

        # --- роли
        lab(box, "Кто на каком провайдере и модели", bold=True)
        for role, name in (("judge", "Судья"), ("voice", "Голос/диалог")):
            row = tk.Frame(box, bg=PANEL); row.pack(fill="x", pady=3)
            tk.Label(row, text=name, bg=PANEL, fg=WHITE, width=13, anchor="w").pack(side="left")
            role_cb[role] = combo(row, width=24)
            role_cb[role].pack(side="left", padx=4)
            role_cb[role].bind("<<ComboboxSelected>>", lambda _e, r=role: (
                set_role(r, active()[role_cb[r].current()]), refresh()))
            model_cb[role] = combo(row, width=36, state="normal", textvariable=model[role])
            model_cb[role].pack(side="left", fill="x", expand=True, padx=4)
        lab(box, "Какие модели здесь предлагать, настраивается у каждого провайдера ниже: «Модели».")
        if free:
            tk.Button(box, text=FREE_DOC, bg="#2a2f40", fg=WHITE, relief="flat", padx=10, pady=2,
                      command=lambda: self.open_guide(name="FREE_MODELS.md", title=FREE_DOC)).pack(anchor="w", pady=(6, 0))

        # --- провайдеры: выключенный свёрнут в строку, но всё введённое хранится
        def block(slot, title):
            fr = tk.Frame(box, bg=PANEL); fr.pack(fill="x", pady=(12, 0))
            on[slot] = tk.BooleanVar(value=slot in pv and pv[slot]["on"])
            cb = tk.Checkbutton(fr, text=title, variable=on[slot], command=lambda: toggle(slot),
                                bg=PANEL, fg=WHITE, selectcolor=PANEL, activebackground=PANEL,
                                activeforeground=WHITE, font=("Sans", 10, "bold"))
            cb.pack(anchor="w")
            bodies[slot] = tk.Frame(fr, bg=PANEL)
            return bodies[slot], cb

        # --- список моделей провайдера: раскрывается под ним, кружок — отвечает ли модель (D-226)
        def model_key(slot, m):
            """Проверка верна для этого адреса и ключа: сменились они — модель снова не проверена."""
            if slot == config.FREE:
                return "openai", free["base_url"], var[free_key].get().strip(), m
            return (var[slot + ".kind"].get(), var[slot + ".url"].get().strip(), var[slot + ".key"].get().strip(), m)

        def probe(slot, models, again=False):
            jobs = []
            for m in models:
                k = model_key(slot, m)
                if k[1] and k[2] and (again or k not in self._model_marks) and self._model_marks.get(k) != WAIT:
                    self._model_marks[k] = WAIT
                    jobs.append(k)

            def done(k, mark):
                self._model_marks[k] = mark
                if w.winfo_exists() and slot in listing:
                    listing[slot]()

            def work(k):
                try:
                    mark = check(make_provider(*k[:3]), k[3])
                except Exception as e:
                    mark = None, str(e)
                self._post(done, k, mark)

            for k in jobs:
                threading.Thread(target=work, args=(k,), daemon=True).start()

        def model_menu(parent, slot):
            new = tk.StringVar()
            btn = tk.Button(parent, bg="#2a2f40", fg=WHITE, relief="flat", padx=10, pady=2)
            btn.pack(anchor="w", pady=(8, 2))
            body = tk.Frame(parent, bg=PANEL)            # поле ввода постоянно: перерисовка не сбивает набор
            rows = tk.Frame(body, bg=PANEL); rows.pack(fill="x")
            row = tk.Frame(body, bg=PANEL); row.pack(fill="x", pady=(4, 2))
            entry = tk.Entry(row, textvariable=new, bg="#2a2f40", fg=WHITE, insertbackground=WHITE, relief="flat")
            entry.pack(side="left", fill="x", expand=True, ipady=2)
            entry.bind("<Return>", lambda _e: add())
            tk.Button(row, text="Добавить модель", command=lambda: add(), bg="#2a2f40", fg=WHITE, relief="flat",
                      padx=10, pady=2).pack(side="left", padx=(8, 0))
            tail = tk.Frame(body, bg=PANEL); tail.pack(fill="x", pady=2)

            def shown():
                """Список и модели, на которых роли работают сейчас, даже если их вписали вручную."""
                out = list(models_of(slot))
                return out + [m for s, m in dict.fromkeys(good.values()) if s == slot and m not in out]

            def title():
                btn.config(text=f"Модели: {len(shown())} {'▴' if slot in listing else '▾'}")

            def edit(models, text=""):
                lists[slot] = models
                refresh()
                draw()
                changed()
                if text:
                    st["note"] = text
                    say(text)

            def add():
                m = new.get().strip()
                if m and m not in shown():
                    edit(shown() + [m])
                new.set("")

            def remove(m):
                rest = [x for x in shown() if x != m]
                if not rest:
                    say("В списке должна остаться хотя бы одна модель.")
                    return
                lists[slot] = rest
                for key in [k for k, v in chosen.items() if k[1] == slot and v == m]:
                    del chosen[key]
                moved = [r for r in ("judge", "voice") if roles[r] == slot and model[r].get().strip() == m]
                for role in moved:
                    pick_model(role)
                    good[role] = (slot, model[role].get())
                edit(rest, "; ".join(f"{ {'judge': 'Судья', 'voice': 'Голос'}[r] } теперь на модели {model[r].get()}"
                                     for r in moved))

            def draw():
                title()
                for c in rows.winfo_children() + tail.winfo_children():
                    c.destroy()
                if slot not in listing:
                    body.pack_forget()
                    fit()
                    return
                body.pack(fill="x", padx=(8, 0), after=btn)
                probe(slot, shown())
                for m in shown():
                    k = model_key(slot, m)
                    mark = self._model_marks.get(k, (None, ""))
                    row = tk.Frame(rows, bg=PANEL); row.pack(fill="x", pady=1)
                    self._mark_draw(row, mark).pack(side="left", padx=(0, 8))
                    tk.Button(row, text="Убрать", command=lambda m=m: remove(m), bg="#2a2f40", fg=WHITE,
                              relief="flat", padx=8, pady=0, font=("Sans", 9)).pack(side="right")
                    tk.Label(row, text=m, bg=PANEL, fg=WHITE, font=("Sans", 9)).pack(side="left")
                    tk.Label(row, text=self._you(mark[1]), bg=PANEL, fg=MUTED, font=("Sans", 9)).pack(side="left", padx=8)
                btns = tk.Frame(tail, bg=PANEL); btns.pack(fill="x")
                tk.Button(btns, text="Проверить заново", bg="#2a2f40", fg=WHITE, relief="flat", padx=10, pady=2,
                          command=lambda: (probe(slot, shown(), again=True), draw())).pack(side="left")
                if lists.get(slot) and usual(slot) and lists[slot] != usual(slot):
                    tk.Button(btns, text="Вернуть обычный список", command=lambda: edit(None), bg="#2a2f40", fg=WHITE,
                              relief="flat", padx=10, pady=2).pack(side="left", padx=8)
                url, key = model_key(slot, "")[1:3]
                lab(tail, "Проверка — один короткий вопрос каждой модели." if url and key else
                    "Чтобы проверить модели, [впиши|впишите] ключ." if url else "Чтобы проверить модели, [впиши|впишите] base_url и ключ.")
                if slot == config.FREE:
                    lab(tail, f"Бесплатны не все модели {free['label']}: за остальные он спишет деньги.", pady=(2, 0))
                fit()

            def toggle_list():
                if listing.pop(slot, None) is None:
                    listing[slot] = draw
                draw()

            btn.config(command=toggle_list)
            title()
            titles.append(title)

        titles = []
        free_key = f"free_{service}"
        if free:
            key_was[free_key] = config.load_key(self.cfg, free_key)
            var[free_key] = tk.StringVar(value=key_was[free_key])
            b0, _cb = block(config.FREE, f"Использовать провайдера 0 — бесплатная модель на {free['label']}")
            lab(b0, free["about"], pady=(4, 0))
            lab(b0, free["steps"], pady=(4, 0))
            link = tk.Label(b0, text="Получить ключ", bg=PANEL, fg=LINK, cursor="hand2", font=("Sans", 9, "underline"))
            link.pack(anchor="w", pady=(2, 0))
            link.bind("<Button-1>", lambda _e: webbrowser.open(free["key_url"]))
            lab(b0, free["privacy"], pady=(4, 0))
            ent(b0, free_key, "api_key — ключ (хранится в secrets.toml)", show="*")
            model_menu(b0, config.FREE)

        for slot in ("slot1", "slot2"):
            p = pv.get(slot, {})
            title = f"Использовать провайдера {slot[-1]}"
            key_was[slot] = config.load_key(self.cfg, p.get("key_name") or slot)
            for k, v in (("label", p.get("label", "")), ("kind", p.get("kind") or "openai"),
                         ("url", p.get("base_url", "")), ("key", key_was[slot])):
                var[f"{slot}.{k}"] = tk.StringVar(value=v)
            b, cb = block(slot, title)

            def retitle(*_a, s=slot, c=cb, t=title):
                name = var[s + ".label"].get().strip()
                c.config(text=f"{t} — {name}" if name else t)

            retitle()
            ent(b, slot + ".label", "Название (label)")
            row = tk.Frame(b, bg=PANEL); row.pack(fill="x", pady=2)
            tk.Label(row, text="Тип (kind)", bg=PANEL, fg=MUTED, font=("Sans", 9),
                     width=12, anchor="w").pack(side="left")
            combo(row, ["openai", "anthropic"], width=14, textvariable=var[slot + ".kind"]).pack(side="left")
            ph = self._chalk_note([self._you("Для Claude [поставь|поставьте] kind=anthropic")], arrow="left") if slot == "slot1" else None
            if ph:
                hl = tk.Label(row, image=ph, bg=PANEL); hl.image = ph; hl.pack(side="left", padx=10)
            ent(b, slot + ".url", "base_url — адрес модели")
            ent(b, slot + ".key", "api_key — ключ (хранится в secrets.toml)", show="*")
            model_menu(b, slot)
            var[slot + ".label"].trace_add("write", lambda *_a, f=retitle: (f(), refresh()))
            var[slot + ".kind"].trace_add("write", lambda *_a, s=slot: rekind(s))
            var[slot + ".url"].trace_add("write", refresh)

        def save():
            """Записать всё введённое. Недописанное не ломает работу: роль остаётся на прежней модели."""
            st["job"] = None
            hint = ""
            for role, name in (("judge", "Судья"), ("voice", "Голос")):
                slot, mod = roles[role], model[role].get().strip()
                if slot != config.FREE and not var[slot + ".url"].get().strip():
                    hint = f"[Впиши|Впишите] base_url провайдера {slot[-1]}: пока его нет, модели работают по-прежнему."
                elif not mod:
                    hint = f"{name} пока на прежней модели: [впиши|впишите] новую."
                else:
                    chosen[role, slot] = mod
                    good[role] = (slot, mod)
            out, used = {}, {slot for slot, _m in good.values()}
            for slot in slots:
                if on[slot].get():
                    known.add(slot)
                if slot == config.FREE:
                    if slot in known:
                        out[slot] = {"service": service, "on": on[slot].get() or slot in used}
                    continue
                d = {k: var[f"{slot}.{k}"].get().strip() for k in ("label", "kind", "url")}
                if on[slot].get() and not d["url"]:
                    hint = hint or f"Провайдер {slot[-1]} включится, когда [впишешь|впишете] base_url."
                if slot in known or d["url"] or d["label"]:
                    out[slot] = {"label": d["label"] or f"провайдер {slot[-1]}", "kind": d["kind"],
                                 "base_url": d["url"], "on": bool(on[slot].get() and d["url"]) or slot in used,
                                 "key_name": pv.get(slot, {}).get("key_name") or slot}
            for slot, d in out.items():
                for role in good:
                    d[role + "_model"] = chosen.get((role, slot), "")
                d["models"] = lists.get(slot)
            judge, voice = good["judge"], good["voice"]
            try:
                config.save_providers(out, {"judge": judge[0], "voice": voice[0]})
                config.save_models(self.cfg, judge=judge[1], voice=voice[1])
                for k in key_was:
                    v = var[k if k in var else k + ".key"].get().strip()
                    if v != key_was[k]:
                        config.save_key(self.cfg, pv.get(k, {}).get("key_name") or k, v)
                        key_was[k] = v
            except Exception as e:
                say(f"Не удалось сохранить: {e}")
                return
            self.cfg = config.load_config()
            self.pc = config.provider_conf(self.cfg)
            self.m_judge.set(judge[1])
            self.m_voice.set(voice[1])
            self._update_models_label()
            st["saved"] = True
            for f in titles:
                f()
            for f in list(listing.values()):         # сменился ключ или адрес — проверить заново
                f()
            note = st.pop("note", "")
            say(hint or note)

        def changed(*_a):
            """Сохраняем сами, чуть подождав, пока допишут."""
            if st["job"]:
                w.after_cancel(st["job"])
            st["job"] = w.after(700, save)

        def close():
            if st["job"]:
                w.after_cancel(st["job"])
                save()
            if st["saved"]:
                self._sys(f"Судья — {caption(good['judge'][0])}, {good['judge'][1]}; "
                          f"голос/диалог — {caption(good['voice'][0])}, {good['voice'][1]}.")
            w.destroy()

        row = self._dialog_bar(w)
        tk.Button(row, text="Закрыть", command=close, bg="#2a2f40", fg=WHITE,
                  relief="flat", padx=10, pady=4).pack(side="right")
        w.protocol("WM_DELETE_WINDOW", close)
        err = tk.Label(row, text="", bg=PANEL, fg="#ffb86b", anchor="w",
                       justify="left", wraplength=wrap - 60)
        err.pack(side="left", fill="x")
        for seq in WHEEL:
            w.bind(seq, sf.wheel)
        toggle(roles["judge"])
        for v in list(var.values()) + list(model.values()) + list(on.values()):
            v.trace_add("write", changed)
        try: w.transient(self)
        except Exception: pass
        w.deiconify()

    def open_guide(self, anchor=None, name="WRITING_GUIDE.md", title="Методичка: как писать, чтобы работало"):
        """Показать методичку или другой документ из docs/. `anchor` — ID концепции (напр. STR-001):
        окно откроется на нужном месте и подсветит его."""
        path = os.path.join(ROOT, "docs", name)
        try:
            txt = open(path, encoding="utf-8").read()
        except Exception as e:
            self._sys(f"Не удалось открыть «{title}»: {e}")
            return
        # переиспользуем уже открытое окно методички
        gw = getattr(self, "_guide_win", None)
        if gw is not None:
            try:
                if gw.winfo_exists():
                    gw.destroy()
            except Exception:
                pass
        w = tk.Toplevel(self)
        self._guide_win = w
        try: w.transient(self)          # диалог главного окна — не «отдельное окно» для WM
        except Exception: pass
        w.title(title)
        w.geometry("820x760")
        w.minsize(520, 420)
        w.configure(bg=PANEL)
        btns = tk.Frame(w, bg=PANEL)                 # нижняя панель: размер текста + закрыть
        btns.pack(side="bottom", fill="x", pady=6)
        tk.Label(btns, text="Размер текста:", bg=PANEL, fg=MUTED).pack(side="left", padx=(10, 4))
        tk.Button(btns, text="A−", command=lambda: self._change_guide_font(-1), bg="#2a2f40",
                  fg=WHITE, relief="flat", padx=10, pady=4).pack(side="left")
        tk.Button(btns, text="A+", command=lambda: self._change_guide_font(+1), bg="#2a2f40",
                  fg=WHITE, relief="flat", padx=10, pady=4).pack(side="left", padx=4)
        tk.Button(btns, text="Закрыть", command=w.destroy, bg="#2a2f40",
                  fg=WHITE, relief="flat", padx=12, pady=4).pack(side="right", padx=10)
        contents = guide.contents(txt) if name == "WRITING_GUIDE.md" else None
        if contents:
            tk.Button(btns, text="Оглавление", command=lambda: t.yview("toc"), bg="#2a2f40",
                      fg=WHITE, relief="flat", padx=12, pady=4).pack(side="left", padx=(14, 0))
            tk.Button(btns, text="Быстрая помощь", command=lambda: self._guide_help(t, contents[guide.front(contents) - 1]["n"]), bg="#2a2f40",
                      fg=WHITE, relief="flat", padx=12, pady=4).pack(side="left", padx=(4, 0))
            self._guide_search(w, guide.index(txt), lambda n: self._guide_go(t, n))
        fr = tk.Frame(w, bg=PANEL); fr.pack(fill="both", expand=True)
        sb = tk.Scrollbar(fr); sb.pack(side="right", fill="y")
        t = tk.Text(fr, wrap="word", bg=PANEL, fg=WHITE, padx=14, pady=10,
                    font=("Sans", self._guide_size), yscrollcommand=sb.set)
        t.pack(fill="both", expand=True)
        sb.config(command=t.yview)
        self._render_md(t, self._reflow(txt), contents)
        self._guide_text = t
        self._apply_guide_font()
        t.tag_configure("hit", background="#3a3050")
        if anchor:
            try:
                idx = self._guide_anchor(t, anchor)
                if idx:
                    t.tag_add("hit", idx, f"{idx} lineend")
                    t.update_idletasks()          # без раскладки yview промахнётся
                    t.yview(idx)                  # статья — с верхней строки окна
            except Exception:
                pass
        t.configure(state="disabled")
        try:
            w.lift()                    # показать поверх главного окна и забрать фокус
            w.focus_force()
        except Exception:
            pass

    @staticmethod
    def _guide_go(t, n):
        """Показать n-й заголовок методички с верхней строки и подсветить его."""
        t.tag_remove("hit", "1.0", "end")
        t.tag_add("hit", f"head{n}", f"head{n} lineend")
        t.yview(f"head{n}")

    def _guide_search(self, w, index, go):
        """Строка поиска над методичкой: находки — ссылками под ней, пока в строке что-то написано (D-254)."""
        box = tk.Frame(w, bg=PANEL)
        box.pack(fill="x", padx=14, pady=(10, 0))
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill="x")
        tk.Label(row, text="Найти статью:", bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 8))
        query = tk.StringVar(master=w)
        entry = tk.Entry(row, textvariable=query, bg="#2a2f40", fg=WHITE, insertbackground=WHITE, relief="flat")
        entry.pack(side="left", fill="x", expand=True, ipady=4)
        found = tk.Frame(box, bg=PANEL)

        def pick(n):
            found.pack_forget()
            go(n)

        def show(*_):
            for c in found.winfo_children():
                c.destroy()
            hits = guide.search(index, query.get())
            for h in hits:
                b = tk.Label(found, text=h["title"], bg=PANEL, fg=LINK, cursor="hand2", anchor="w")
                b.pack(fill="x", pady=1)
                b.bind("<Button-1>", lambda _e, n=h["n"]: pick(n))
            if not hits and guide.stems(query.get()):
                tk.Label(found, text=self._you("Такой статьи нет. [Попробуй|Попробуйте] другое слово или «Быструю помощь» внизу."),
                         bg=PANEL, fg=MUTED, anchor="w").pack(fill="x")
            if found.winfo_children():
                found.pack(fill="x", pady=(6, 0))
            else:
                found.pack_forget()

        query.trace_add("write", show)
        entry.bind("<Return>", lambda _e: [pick(h["n"]) for h in guide.search(index, query.get(), 1)])
        entry.bind("<Escape>", lambda _e: query.set(""))

    @staticmethod
    def _guide_link(t, tag, command):
        t.tag_bind(tag, "<Button-1>", lambda _e: command())
        t.tag_bind(tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
        t.tag_bind(tag, "<Leave>", lambda _e: t.configure(cursor=""))

    def _guide_help(self, t, n):
        """Открыть раздел, который стоит до оглавления, даже если его свернули."""
        self._fold(t, n, False)
        self._guide_go(t, n)

    @staticmethod
    def _fold(t, n, shut=None):
        """Свернуть или развернуть раздел: строка со стрелкой — sec{n}, его содержимое — items{n}."""
        shut = not int(t.tag_cget(f"items{n}", "elide") or 0) if shut is None else shut
        t.tag_configure(f"items{n}", elide=shut)
        t.configure(state="normal")
        at = t.index(f"sec{n}.first")
        t.insert(f"{at}+1c", "▸" if shut else "▾", t.tag_names(at))
        t.delete(at)
        t.configure(state="disabled")
        return shut

    def _contents(self, t, contents):
        """Оглавление: разделы раскрываются, статья открывается по щелчку. n — который это заголовок (метка head{n})."""
        def go(n):
            self._guide_go(t, n)

        inner = {s["n"]: [i["n"] for i in s["items"] if i["parts"]] for s in contents}

        def fold(n, shut=None):
            shut = self._fold(t, n, shut)
            for i in inner.get(n, []) if shut else []:      # закрыли раздел — закрыть и подстатьи в нём
                fold(i, True)

        t.mark_set("toc", "end-1c")
        t.mark_gravity("toc", "left")
        t.tag_configure("toc", spacing1=3, spacing3=3)
        t.tag_configure("tocitem", foreground=LINK, lmargin1=36, lmargin2=36, spacing1=3, spacing3=3)
        t.tag_configure("tocpart", foreground=LINK, lmargin1=72, lmargin2=72, spacing1=2, spacing3=2)
        t.insert("end", "Оглавление\n", ("h2",))
        for s in contents:
            n = s["n"]
            t.insert("end", f"{'▸' if s['items'] else '  '} {s['title']}\n", ("toc", f"sec{n}"))
            self._guide_link(t, f"sec{n}", lambda n=n, fn=fold if s["items"] else go: fn(n))
            t.tag_configure(f"items{n}", elide=True)
            for i in [{"title": "Весь раздел", "n": n}] + s["items"] if s["items"] else []:
                if i.get("parts"):
                    t.insert("end", "▸", ("tocitem", f"items{n}", f"sec{i['n']}"), " ", ("tocitem", f"items{n}"))
                    self._guide_link(t, f"sec{i['n']}", lambda n=i["n"]: fold(n))
                t.insert("end", i["title"] + "\n", ("tocitem", f"items{n}", f"go{n}.{i['n']}"))
                self._guide_link(t, f"go{n}.{i['n']}", lambda n=i["n"]: go(n))
                for p in i.get("parts", []):
                    t.insert("end", p["title"] + "\n", ("tocpart", f"items{i['n']}", f"go{n}.{p['n']}"))
                    self._guide_link(t, f"go{n}.{p['n']}", lambda n=p["n"]: go(n))
                t.tag_configure(f"items{i['n']}", elide=True)
        t.insert("end", "\n")
        t.mark_set("toc_end", "end-1c")
        t.mark_gravity("toc_end", "left")

    @staticmethod
    def _guide_anchor(t, name):
        """Место в методичке по коду статьи или названию раздела: сначала — среди заголовков."""
        nm = (name or "").strip().lstrip("# ").strip()
        if not nm:
            return None
        cands = [nm] + [nm[:k].rstrip() for k in (24, 16, 10) if len(nm) > k]
        heads, start = [], "toc_end" if "toc_end" in t.mark_names() else "1.0"        # разделы до оглавления — не статьи
        for tag in ("h3", "h2", "h1"):
            r = t.tag_ranges(tag)
            heads += [(str(a), t.get(a, b).lower()) for a, b in zip(r[::2], r[1::2]) if t.compare(a, ">=", start)]
        for c in cands:
            for idx, title in heads:
                if c.lower() in title:
                    return idx
        for c in cands:                           # запасной путь — любое вхождение
            pos = t.search(c, start, stopindex="end", nocase=True)
            if pos:
                return pos
        return None

    # ---- размеры (независимо): интерфейс+переписка / текст методички
    def _style(self, bold, italic):
        return "bold" if bold else ("italic" if italic else "normal")

    def _reg(self, w, base, bold=False, family="Sans", italic=False):
        """Запомнить виджет интерфейса и применить текущий размер интерфейса."""
        self._ui_widgets.append((w, base, bold, family, italic))
        w.configure(font=(family, max(8, base + (self._ui_size - 12)), self._style(bold, italic)))
        return w

    def _change_ui_font(self, d):
        self._ui_size = text_size.clamp("ui", self._ui_size + d)
        text_size.save(self._ui_size, self._guide_size)
        self._apply_ui_font()

    def _apply_ui_font(self):
        """Масштаб интерфейса и переписки (чат, поле ввода, подписи, кнопки)."""
        for w, base, bold, family, italic in self._ui_widgets:
            try:
                w.configure(font=(family, max(8, base + (self._ui_size - 12)),
                                  self._style(bold, italic)))
            except Exception:
                pass
        try:
            self.chat.tag_configure("who", font=("Sans", max(8, self._ui_size - 2), "bold"))
        except Exception:
            pass
        try:
            self._caption_render()
            self._note_render()
            self._copy_hint_render()
        except Exception:
            pass
        try:
            self._apply_face_metrics()      # картинка лица = 4 строки → тянется за шрифтом (D-177)
        except Exception:
            pass
        self.past.draw()

    def _change_guide_font(self, d):
        self._guide_size = text_size.clamp("guide", self._guide_size + d)
        text_size.save(self._ui_size, self._guide_size)
        self._apply_guide_font()

    def _apply_guide_font(self):
        """Масштаб текста окна методички (не зависит от интерфейса)."""
        gt = self._guide_text
        if gt is None or not gt.winfo_exists():
            return
        s = self._guide_size
        gt.configure(font=("Sans", s))
        gt.tag_configure("h1", font=("Sans", s + 4, "bold"), spacing1=8, spacing3=4)
        gt.tag_configure("h2", font=("Sans", s + 2, "bold"), spacing1=8, spacing3=4)
        two = tkfont.Font(root=gt, font=("Sans", s + 2, "bold")).measure("00")
        gt.tag_configure("front", lmargin1=two, lmargin2=2 * two)                # названия разделов до оглавления: отступ в два знака
        gt.tag_configure("h3", font=("Sans", s + 1, "bold"), spacing1=6)
        gt.tag_configure("h4", font=("Sans", s, "bold"), spacing1=6)
        gt.tag_configure("bold", font=("Sans", s, "bold"))
        gt.tag_configure("italic", font=("Sans", s, "italic"))
        gt.tag_configure("code", font=("Mono", max(8, s - 2)), background="#101319")

    def _reflow(self, md):
        """Методичку пишем по принципу «одна мысль — одна строка», поэтому жёсткие
        переносы сохраняем (не склеиваем абзац). Возвращаем текст как есть,
        только убирая хвостовые пробелы у строк."""
        return "\n".join(ln.rstrip() for ln in md.split("\n"))

    def _render_md(self, t, md, contents=None):
        """Простейший рендер Markdown в текстовом виджете (без внешних зависимостей)."""
        t.tag_configure("h1", font=("Sans", 16, "bold"), spacing1=8, spacing3=4)
        t.tag_configure("h2", font=("Sans", 14, "bold"), spacing1=8, spacing3=4)
        t.tag_configure("h3", font=("Sans", 12, "bold"), spacing1=6)
        t.tag_configure("h4", font=("Sans", 11, "bold"), spacing1=6)
        t.tag_configure("bold", font=("Sans", 11, "bold"))
        t.tag_configure("italic", font=("Sans", 11, "italic"))
        t.tag_configure("code", font=("Mono", 10), background="#101319")
        t.tag_configure("quote", foreground=MUTED, lmargin1=18, lmargin2=18)
        in_code, heads = False, 0
        front = guide.front(contents) if contents else 0
        first = [s["n"] for s in (contents or [])[:front + 1]]               # разделы до оглавления и тот, что сразу после него
        names = {c: i for s in contents or [] for i in s["items"] for c in i["codes"]}
        owner = {k["n"]: i for s in contents or [] for i in s["items"] for k in [i, *i["parts"]]}      # заголовок → его статья
        steps = {}                                                          # «**Порог.**» в списке статьи — ссылка на подстатью
        for ln in md.split("\n"):
            s = ln.rstrip()
            if s.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                self._md_ins(t, s + "\n", ("code",))
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", s)
            if m:
                if heads in first[1:]:                               # предыдущий раздел кончился: всё под его названием сворачивается
                    n = first[first.index(heads) - 1]
                    t.tag_add(f"items{n}", f"head{n} +1l linestart", "end-1c")
                if contents and heads == contents[front]["n"]:       # первые разделы — до оглавления (D-257, D-282)
                    self._contents(t, contents[front:])
                t.mark_set(f"head{heads}", "end-1c")
                t.mark_gravity(f"head{heads}", "left")
                heads += 1
                tag = f"h{min(len(m.group(1)), 4)}"
                fold = heads - 1 in first[:front]
                self._md_ins(t, "▾ " * fold + m.group(2) + "\n", (tag, "front", f"sec{heads - 1}") if fold else (tag,))
                if fold:
                    self._guide_link(t, f"sec{heads - 1}", lambda n=heads - 1: self._fold(t, n))
                art = owner.get(heads - 1)
                steps = {f"**{p['title']}.**": p for p in art["parts"]} if art and tag == "h3" else {}
                if art and tag == "h4":
                    self._md_ins(t, f"↑ [{art['codes'][0]}]\n", names=names)
                continue
            if s == "---":
                continue
            if s.startswith("> "):
                self._md_ins(t, s[2:] + "\n", ("quote",))
                continue
            if s.startswith("- "):
                s = "• " + s[2:]
            self._md_ins(t, s + "\n", names={**names, **steps})

    def _md_ins(self, t, s, tags=(), names=None):
        for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[A-Z]{2,4}-[0-9]{3}\])", s):
            if not part:
                continue
            extra = ()
            to = (names or {}).get(part) or (names or {}).get(part[1:-1])
            if to:                                      # код статьи или шаг с подстатьёй — ссылка с её названием
                n = to["n"]
                part, extra = to["title"] + ("." if part.endswith(".**") else ""), ("guideref", f"ref{n}")
                t.tag_configure("guideref", foreground=LINK)
                self._guide_link(t, f"ref{n}", lambda n=n: self._guide_go(t, n))
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                part, extra = part[2:-2], ("bold",)
            elif part.startswith("*") and part.endswith("*") and len(part) > 2:
                part, extra = part[1:-1], ("italic",)
            elif part.startswith("`") and part.endswith("`") and len(part) > 2:
                part, extra = part[1:-1], ("code",)
            t.insert("end", part)
            end = t.index("end-1c")
            start = t.index(f"{end}-{len(part)}c")
            for tg in tuple(tags) + extra:
                t.tag_add(tg, start, end)

    def _begin(self):
        self._busy = True
        self.send_btn.config(state="disabled")
        self.analyze_btn.config(state="disabled")
        self.new_btn.config(state="disabled")
        self._stop_idle()
        self._set_face_named("задумчива")     # пока идёт обработка — задумчивое лицо
        self._schedule_blink()                # …и оно мигает (5–8 с)

    def on_send(self):                      # диалог (лёгкая модель)
        if self._busy:
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            self._sys("Пустой текст — [вставь|вставьте] реплику или [открой|откройте] файл.")
            return
        if self._no_key("voice"):               # написанное остаётся в поле ввода
            self.open_models_dialog()
            return
        self.input.delete("1.0", "end")
        self._refresh_typing()
        self._user(text)
        self._chat_log.append(session.line("Пользователь", text))
        self._chat_log = self._chat_log[-session.LOG_MAX:]
        self._keep({"who": "user", "text": text})
        self._begin()
        chat_model = self.m_voice.get() or self.pc["models"].get("chat")
        self._sys_loading("Диалог")
        ctx = {"role": "voice", "chat_model": chat_model,
               "temperature": 0.3,
               "case": self._case, "user": config.load_user(self.cfg), "brief": self._old_brief, "history": session.recent(self._chat_log),
               "persona": self._persona_text(), "motifs": self._motifs}
        threading.Thread(target=self._worker_chat, args=(text, ctx), daemon=True).start()

    def on_analyze(self):                   # разбор рассказа (тяжёлый судья + голос)
        if self._busy:
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            self._sys("Пустой текст — [вставь|вставьте] рассказ или [открой|откройте] файл.")
            return
        if self._no_key("judge", "voice"):
            self.open_models_dialog()
            return
        self.input.delete("1.0", "end")
        self._refresh_typing()
        self._user(text)
        self._keep({"who": "user", "text": text})
        self._begin()
        cfg = self._review_cfg()
        wait = timing.expect(text, cfg, self._times())
        self._sys_loading("Разбираю рассказ" + (wait["wait"] and f", {wait['wait']}"))
        ctx = {"cfg": cfg, "temperature": cfg["params"].get("temperature", 0.0),
               "motifs": self._motifs, "key": wait["key"]}
        self.bubble.start(text, cfg)
        threading.Thread(target=self._worker_analysis, args=(text, ctx), daemon=True).start()

    def _review_cfg(self):
        cfg = dict(self.cfg)
        cfg["models"] = dict(self.pc["models"])
        cfg["models"]["judge"] = self.m_judge.get()
        cfg["models"]["voice"] = self.m_voice.get()
        cfg["params"] = dict(self.pc["params"])
        return cfg

    # --- сколько ждать разбор (D-250)
    @staticmethod
    def _times():
        return session.load(TIMES_FILE).get("items") or []

    def _took(self, key, sec):
        session.save(TIMES_FILE, {"items": (self._times() + [{"key": key, "sec": round(sec)}])[-timing.KEEP:]})

    def _show_how_long(self):
        self._how_job = None
        text = self.input.get("1.0", "end").strip()
        line = timing.expect(text, self._review_cfg(), self._times())["line"] if len(text.split()) >= STORY_WORDS else ""
        if line:
            self._how_long.config(text=line)
            self._how_long.pack(fill="x", pady=(0, 4), before=self.input)
        else:
            self._how_long.pack_forget()

    def _refresh_typing(self, _ev=None):
        """«Набор» = в поле есть НЕпробельный текст (одни пробелы/переводы строк не считаются)."""
        try:
            nonempty = bool(self.input.get("1.0", "end").strip())
        except Exception:
            nonempty = False
        if self._how_job:
            self.after_cancel(self._how_job)
        self._how_job = self.after(400, self._show_how_long)
        was = self._typing
        self._typing = nonempty
        # при начале набора — вернуться к мягкой эмоции, если сейчас «серьёзная»
        if nonempty and not was and self._idle_on and not self._busy \
                and self._face_name not in TYPING_MOODS:
            self._set_face_named(random.choice(TYPING_CALM))

    def _maybe_story_hint(self):
        """Эвристика: если в поле уже похоже на рассказ — предложить разбор (разово)."""
        if self._hint_shown:
            return
        try:
            words = len(self.input.get("1.0", "end").split())
        except Exception:
            return
        if words >= STORY_WORDS:
            self._show_story_hint()

    def _show_story_hint(self):
        """Плашка в чате «Похоже на рассказ…» с кнопкой «Разобрать» (без автозапуска)."""
        if self._hint_shown:
            return
        self._hint_shown = True
        try:
            fr = tk.Frame(self.chat, bg=SYS)
            self._reg(tk.Label(fr, text="Похоже на рассказ. Запустить разбор?",
                               bg=SYS, fg=WHITE), 10).pack(side="left", padx=(8, 10), pady=5)
            self._reg(tk.Button(fr, text="Разобрать", command=self.on_analyze,
                                bg="#3a3050", fg=WHITE, relief="flat", padx=10, pady=2),
                      10).pack(side="left", padx=(0, 8), pady=5)
            self.chat.configure(state="normal")
            self.chat.insert("end", "\n")
            self.chat.window_create("end", window=fr)
            self.chat.insert("end", "\n")
            self.chat.see("end")
        except Exception:
            pass

    # ---- поле картинок (гаттер) слева от текста
    def _chat_yview(self, *args):
        self.chat.yview(*args)
        self._gutter_redraw()

    def _chat_yscroll(self, lo, hi):
        try:
            self._cscroll.set(lo, hi)
        except Exception:
            pass
        self._gutter_redraw()

    def _ypixels(self, i1, i2="end-1c"):
        """Высота в пикселях между индексами (Tk отдаёт то кортеж, то число)."""
        try:
            v = self.chat.count(i1, i2, "ypixels")
            return v[0] if isinstance(v, (tuple, list)) else int(v)
        except Exception:
            return 0

    def _gutter_redraw(self):
        """Переставить «поля картинок» вслед за прокруткой текста (только у сообщений персонажа).

        Позицию строки берём у самого виджета: `Text.dlineinfo(idx)` уже учитывает и прокрутку,
        и переносы строк, поэтому не нужно вычитать «верх» вручную (D-176).
        """
        if not self._gut:
            return
        vis_h = max(1, self.chat.winfo_height())
        ch = self._face_h
        # `dlineinfo` даёт y в системе координат текстового поля (со сдвигом на внутренний
        # `pady`), а `place` — от края виджета; вычитаем `pady` и ещё половину от него (D-181/D-183).
        try:
            pad_y = int(float(self.chat.cget("pady")))
        except Exception:
            pad_y = 0
        dy = pad_y + int(round(pad_y * 0.5))
        for g in self._gut:
            cv = g["cv"]
            try:
                info = self.chat.dlineinfo(g["idx"])   # (x, y, w, h, baseline) или None
            except Exception:
                info = None
            if not info:                               # строка не показана (выше/ниже окна)
                cv.place_forget()
                continue
            y = info[1] - dy
            if y + ch < 0 or y > vis_h:                # вне видимой области — спрятать
                cv.place_forget()
                continue
            try:
                cv.place(x=0, y=y, width=self._gutter_w, height=ch)
                cv.lift()
            except Exception:
                pass

    def _flush_face(self):
        """Поле с лицом у сообщения персонажа.

        Блок занимает столько строк, сколько нужно картинке (по её высоте, D-179/D-183): если текста
        меньше — добиваем пустыми строками, тогда следующая картинка встаёт впритык; если текста
        больше — блок растёт по тексту. Лишних пустых строк не добавляем.
        """
        mood, idx = self._pending_face, self._pending_index
        self._pending_face = self._pending_index = None
        if mood is None or idx is None:
            return
        img = self._thumb_for(mood)
        if img is None:
            return
        try:
            lines = 0
            try:
                v = self.chat.count(idx, "end-1c", "displaylines")
                lines = int(v[0] if isinstance(v, (tuple, list)) else v)
            except Exception:
                lines = 0
            if lines <= 0:                             # запасной путь: считаем по пикселям
                cur = self._ypixels(idx, "end-1c")
                lines = max(1, int(round(cur / max(1, self._line_pitch()))) + 1)
            pitch = max(1, self._line_pitch())
            need = max(1, (self._face_h + pitch - 1) // pitch)   # строк под высоту картинки
            pad = max(0, need - lines)                 # добить блок до высоты картинки
            if pad:
                self.chat.configure(state="normal")
                self.chat.insert("end", "\n" * pad, "criticind")
        except Exception:
            pass
        cv = tk.Canvas(self.chat, width=self._gutter_w, height=self._face_h,
                       bg=CHAT, highlightthickness=0)
        cv.create_image(self._gutter_w - 2, 0, image=img, anchor="ne")
        self._gut.append({"idx": idx, "mood": mood, "cv": cv})
        self._gutter_redraw()

    def _pump_ui(self):
        """Выполнять колбэки из воркеров В ГЛАВНОМ потоке (Tkinter не потокобезопасен)."""
        try:
            while True:
                fn, args = self._uiq.get_nowait()
                try:
                    fn(*args)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    try:
                        self._err(f"Сбой интерфейса: {e}")
                    except Exception:
                        pass
        except queue.Empty:
            pass
        self.after(120, self._pump_ui)

    def _post(self, fn, *args):
        """Из воркера: поставить вызов в очередь главного потока."""
        self._uiq.put((fn, args))

    def _watch(self):
        """Из воркера: шаг разбора и ход ответа модели — в строку ожидания, как на странице (D-231)."""
        now = {"step": "", "model": ""}

        def show(**new):
            now.update(new)
            self._post(self._set_loading_base, " · ".join(filter(None, now.values())))
        provider.follow(lambda s: show(model=s))
        return lambda m: show(step=m, model="")

    def _worker_chat(self, text, ctx):
        try:
            from critic import advisor
            self._watch()
            p = config.provider_for(self.cfg, ctx.get("role", "voice"))
            res = advisor.chat(p, ctx["chat_model"], self._load_concepts(), text,
                               temperature=ctx["temperature"],
                               brief=ctx["brief"], case=ctx["case"], user=ctx["user"], history=ctx["history"],
                               persona_text=ctx["persona"], motifs=ctx["motifs"])
            self._post(self._done_chat, res)
        except ProviderError as e:
            self._post(self._err, f"Ошибка провайдера: {e}")
        except Exception as e:
            self._post(self._err, f"Сбой: {e}")

    def _worker_analysis(self, text, ctx):
        try:
            start = time.monotonic()
            res = pipeline.review(text, cfg=ctx["cfg"],
                                  temperature=ctx["temperature"],
                                  motifs=ctx["motifs"],
                                  progress=self._watch())
            if res["review"] != pipeline._fallback_review(res["script"]):
                self._took(ctx["key"], time.monotonic() - start)
            self._post(self._done_analysis, res)
        except ProviderError as e:
            self._post(self._err, f"Ошибка провайдера: {e}")
        except Exception as e:
            self._post(self._err, f"Сбой: {e}")

    def _load_concepts(self):
        from critic.knowledge import load_concepts
        return load_concepts()

    def _set_face_emotion(self, name, intensity=2):
        cfg = self._mood_cfg(name)
        e, o, s = cfg[0], cfg[1], cfg[2]
        k = {1: 0.8, 2: 1.0, 3: 1.15}.get(intensity, 1.0)   # интенсивность → сильнее эмоция
        self._face_state = (clamp(0.5 + (e - 0.5) * k), clamp(0.5 + (o - 0.5) * k), s)
        self._face_orn = cfg[3] if len(cfg) > 3 else None
        self._face_ovr = cfg[4] if len(cfg) > 4 else None
        self._face_name = name
        self.mood_lbl.config(text=name)
        self._draw_face()

    def _done_chat(self, res):
        self._stop_loading()
        emo = res.get("emotion", "внимательна")
        self._put_face(emo, inline=True)
        self._set_face_emotion(emo, res.get("intensity", 2))
        if emo == "озорство":                       # шутка/безумная идея — держим 1 с
            job = getattr(self, "_mischief_job", None)
            if job:
                try: self.after_cancel(job)
                except Exception: pass
            self._mischief_job = self.after(int(MISCHIEF_MAX * 1000), self._end_mischief)
        txt = res.get("reply", "")
        txt += guide.named(res.get("ids") or [])
        self._reply_from_here()
        self._critic(txt, indent=True)
        self._reply_at = None
        self._chat_log.append(session.line("Критик", res.get("reply")))
        self._case = res.get("case") or self._case
        self._chat_log = self._chat_log[-session.LOG_MAX:]
        self._keep({"who": "critic", "text": txt, "mood": emo})
        if res.get("suggest"):
            self._show_story_hint()
        self._finish()

    def _done_analysis(self, res):
        self.bubble.stop()
        self._stop_loading()
        meta = session.meta_line(res)                     # только для диалога: в чате её нет (D-251)
        self._case, self._old_brief = res["case"], ""
        self._chat_log.append("Разбор рассказа: " + meta)
        self._chat_log = self._chat_log[-session.LOG_MAX:]
        vote = res.get("vote") or {}
        runs = f"прогонов судьи: {vote.get('runs', '?')}" + ("  ⚠ достигнут максимум" if vote.get("maxed") else "")
        self._keep({"who": "review", "text": res["review"], "runs": runs})
        self._animate_critic(res["review"], res.get("script"), runs)       # закончит сам, дописав отзыв

    def _ref_tag(self, start, a, b, cid):
        """Пометить фрагмент [a,b) кликабельной ссылкой на `cid`."""
        self._link(start, a, b, "ref_" + re.sub(r"\W+", "_", cid)[:48], lambda: self.open_guide(cid))

    def _link(self, start, a, b, tag, command):
        try:
            i0 = self.chat.index(f"{start}+{a}c")
            i1 = self.chat.index(f"{start}+{b}c")
        except Exception:
            return
        self.chat.tag_add(tag, i0, i1)
        self.chat.tag_configure(tag, foreground=LINK, underline=True)
        self.chat.tag_bind(tag, "<Button-1>", lambda _e: command())
        self.chat.tag_bind(tag, "<Enter>", lambda _e: self.chat.configure(cursor="hand2"))
        self.chat.tag_bind(tag, "<Leave>", lambda _e: self.chat.configure(cursor=""))

    def _tag_refs(self, start, end):
        """Кликабельные ссылки на методичку: «§ID»/«§Раздел» и голые коды (PRS-007, [концепции: …])."""
        try:
            chunk = self.chat.get(start, end)
        except Exception:
            return
        self._tag_links(start, guide.refs(chunk))

    def _tag_links(self, start, links):
        """Места в тексте → ссылки на статьи методички (D-214)."""
        for a, b, cid in links:
            self._ref_tag(start, a, b, cid)

    def _insert(self, text, tag, links=()):
        self.chat.configure(state="normal")
        i0 = self.chat.index("end-1c")
        self.chat.insert("end", text, tag)
        self._tag_refs(i0, "end-1c")
        self._tag_links(i0, links)
        self._follow()
        self._gutter_redraw()

    def _review_piece(self, i, emo, sent, start, links):
        if start:
            if i > 0:
                self._insert("\n", "criticind")   # разрыв строки между блоками
                self._flush_face()                # закрыть предыдущий блок (паддинг + лицо)
            self._put_face(emo, inline=True)       # новое поле с лицом этой мысли
        self._insert(sent + " ", "criticind", links)

    def _review_end(self, text):
        self._copy_mark(text.strip(), "criticind")   # копировать весь отзыв
        self._insert("\n", "criticind")
        self._flush_face()                         # последнее поле
        self._follow()

    def _draw_review(self, text):
        for i, piece in enumerate(session.pieces(text, allowed=set(face.MOODS))):
            self._review_piece(i, *piece)
        self._review_end(text)

    def _animate_critic(self, text, script, runs):
        """Отзыв по мыслям: у каждой мысли своя эмоция (метки [эмоция]); одинаковые подряд —
        одна картинка и одна «плашка» без нового абзаца."""
        seq = session.pieces(text, allowed=set(face.MOODS))
        self._reply_from_here()

        def step(i):
            if i >= len(seq):
                self._review_end(text)
                self._sys(runs)
                self._reply_at = None
                self._face_from_script(script, None)
                self._finish()
                return
            self._review_piece(i, *seq[i])
            if seq[i][2]:
                self._set_face_named(seq[i][0])    # и лицо слева сверху
            self.after(150, step, i + 1)

        step(0)

    def _face_from_script(self, script, res):
        ent, off, sas = persona.tone().values()
        if not script:
            self.set_face(ent, off, sas)
            return
        pr = len(script.get("praise_significant", [])) + 0.5 * len(script.get("praise_minor", []))
        cr = len(script.get("critique_significant", [])) + 0.5 * len(script.get("critique_minor", []))
        self.set_face(clamp(ent + 0.15 * pr), clamp(off + 0.15 * cr), sas)

    def _err(self, msg):
        self.bubble.stop()
        self._stop_loading()
        self._sys(msg)
        self.set_face(0.3, 0.8, 0.5)
        self._finish()

    def _finish(self):
        self._stop_loading()
        self._busy = False
        self.send_btn.config(state="normal")
        self.analyze_btn.config(state="normal")
        self.new_btn.config(state="normal")
        # держим реакцию на слова пользователя 10 сек, затем возвращаемся к смене эмоций
        self._stop_idle()
        self._idle_job = self.after(IDLE_HOLD, self._start_idle)


if __name__ == "__main__":
    try:
        App().mainloop()
    except tk.TclError as e:
        print("Нужен дисплей и tkinter (python3-tk):", e)
