#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка веб-версии (D-225): `python web/build.py [папка]` → готовый сайт (по умолчанию web/dist).

Публикуется только перечисленное ниже. Ключи, user.toml, локальные цитаты и сами рассказы корпуса
в списки не входят, поэтому попасть на страницу не могут, даже если лежат рядом.
"""

import base64
import hashlib
import io
import json
import shutil
import struct
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ui")]

import face2  # noqa: E402  (ui/face2.py)
import sheets  # noqa: E402  (ui/sheets.py)

PAGE = ["index.html", "style.css", "dom.js", "store.js", "sheets.js", "app.js", "settings.js", "worker.js"]
SHEETS = {"poli.png": ROOT / "ui/sheets/rendered/cartoonish_2_render.png", "template.png": ROOT / "ui/sheets_template.png"}
KNOWLEDGE = ["checks", "concepts", "examples", "guide_terms", "intent", "labels", "literature", "preferred_authors",
             "quotes", "rubric", "voice", "waiting"]
CODE = (["config.toml", "free_models.toml", "persona.txt", "docs/WRITING_GUIDE.md", "docs/FREE_MODELS.md",
         "concepts/fixtures/manifest.txt"] + [f"concepts/{n}.txt" for n in KNOWLEDGE])

PYODIDE = "314.0.8"
PYODIDE_URL = f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz"
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip",
                 "pyodide-lock.json"]
# из PyYAML берём только модули на Python: они одинаковы для всех систем
YAML_URL = ("https://files.pythonhosted.org/packages/88/f9/16491d7ed2a919954993e48aa941b200f38040928474c9e85ea9e64222c3/"
            "pyyaml-6.0.3-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl")
YAML_SHA256 = "c458b6d084f9b935061bc36216e8a69a7e293a2f1e68bf956dcd9e6cbcd143f5"

FIELD = (540, 450)       # поле лица, как в ui/sheet_layout.py


class SvgAdapter:
    """Адаптер рисования для ui/face.py и ui/face2.py: то же лицо, что в окне, но вектором."""

    def __init__(self):
        self.out = []

    @staticmethod
    def _style(fill, outline, width):
        line = f' stroke="{outline}" stroke-width="{width}" stroke-linejoin="round"' if outline else ""
        return f'fill="{fill or "none"}"{line}'

    @staticmethod
    def _pts(pts):
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width=1):
        self.out.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                        f'{self._style(fill, outline, width)}/>')

    def polygon(self, pts, fill=None, outline=None, width=1):
        self.out.append(f'<polygon points="{self._pts(pts)}" {self._style(fill, outline, width)}/>')

    def line(self, pts, fill, width=1):
        self.out.append(f'<polyline points="{self._pts(pts)}" fill="none" stroke="{fill}" '
                        f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')

    def text(self, cx, cy, s, fill, size=12, bold=False, anchor="center"):
        self.out.append(f'<text x="{cx:.1f}" y="{cy:.1f}" fill="{fill}" font-size="{size}" '
                        f'font-family="sans-serif" font-weight="{"bold" if bold else "normal"}" '
                        f'text-anchor="middle" dominant-baseline="central">{escape(s)}</text>')


def face_svg(mood, blink=False):
    ad = SvgAdapter()
    e, o, s, orn, ov = face2.MOODS[mood]
    face2.draw(ad, e, o, s, cx=FIELD[0] / 2, cy=FIELD[1] / 2, ornament=orn, overrides=ov, blink=blink)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {FIELD[0]} {FIELD[1]}">'
            + "".join(ad.out) + "</svg>")


def sheet_layout():
    """Раскладка листа персонажа для web/sheets.js: размер картинки и поля каждой эмоции."""
    meta = sheets._read_meta(SHEETS["template.png"].with_suffix(".txt"))
    rows = [sheets._grid_rects(meta, row) for row in (0, 1)]
    size = struct.unpack(">II", SHEETS["template.png"].read_bytes()[16:24])          # заголовок PNG
    return {"size": size, "fields": {e: [r[e] for r in rows] for e in sheets.EMOTIONS}}


def fetch(url, digest, algo):
    """Скачать и сверить с записанной здесь суммой: подменённый файл на страницу не попадёт."""
    data = urllib.request.urlopen(url, timeout=120).read()
    h = hashlib.new(algo, data)
    if digest not in (h.hexdigest(), base64.b64encode(h.digest()).decode()):
        raise SystemExit(f"Контрольная сумма не сошлась: {url}")
    return data


def code_files():
    """{имя в архиве: файл} — код разбора и данные, которые уходят на страницу."""
    out = {f: ROOT / f for f in CODE}
    out.update({f"critic/{p.name}": p for p in sorted((ROOT / "critic").glob("*.py"))})
    out.update({p.relative_to(ROOT).as_posix(): p for p in sorted((ROOT / "lang/ru").iterdir()) if p.is_file()})
    out["bridge.py"] = WEB / "bridge.py"
    return out


def code_zip(yaml_wheel):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, data):                     # дата постоянная: одинаковый код — одинаковый архив
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
        for name, path in code_files().items():
            put(name, path.read_bytes())
        with zipfile.ZipFile(io.BytesIO(yaml_wheel)) as w:
            for name in w.namelist():
                if name.startswith("yaml/") and name.endswith(".py"):
                    put(name, w.read(name))
    return buf.getvalue()


def build(out):
    if out.exists():
        shutil.rmtree(out)
    (out / "faces").mkdir(parents=True)
    code = code_zip(fetch(YAML_URL, YAML_SHA256, "sha256"))
    (out / "code.zip").write_bytes(code)

    py = out / f"pyodide-{PYODIDE}"
    py.mkdir()
    with tarfile.open(fileobj=io.BytesIO(fetch(PYODIDE_URL, PYODIDE_SHA512, "sha512"))) as t:
        for name in PYODIDE_FILES:
            (py / name).write_bytes(t.extractfile(f"package/{name}").read())

    moods = {}
    for i, mood in enumerate(face2.MOODS):
        moods[mood] = i
        for blink in (False, True):
            (out / "faces" / f"{i}{'b' if blink else ''}.svg").write_text(face_svg(mood, blink), encoding="utf-8")
    (out / "sheets").mkdir()
    for name, src in SHEETS.items():
        shutil.copy(src, out / "sheets" / name)
    layout = sheet_layout()
    shutil.copy(ROOT / "ui/fonts/Neucha.ttf", out)
    shutil.copy(ROOT / "ui/fonts/OFL-Neucha.txt", out)

    # метка версии в адресах: после обновления браузер не смешает новые файлы со старыми
    page = {n: (WEB / n).read_text(encoding="utf-8") for n in PAGE}
    faces = "".join(p.read_text(encoding="utf-8") for p in sorted((out / "faces").iterdir()))
    pictures = b"".join(p.read_bytes() for p in SHEETS.values())
    ver = hashlib.sha256(code + "".join(page.values()).encode() + faces.encode() + pictures).hexdigest()[:10]
    heavy = len(code) + sum((py / n).stat().st_size for n in ("pyodide.asm.wasm", "python_stdlib.zip"))
    for name, text in page.items():
        text = (text.replace("__VERSION__", ver).replace("__PYODIDE__", py.name)
                .replace("__FACES__", json.dumps(moods, ensure_ascii=False)).replace("__BYTES__", str(heavy))
                .replace("__SHEET__", json.dumps(layout, ensure_ascii=False))
                .replace("__SHEET_RATIO__", "{} / {}".format(*layout["size"])))
        (out / name).write_text(text, encoding="utf-8")
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out}: {size / 1e6:.1f} МБ, версия {ver}")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else WEB / "dist")
