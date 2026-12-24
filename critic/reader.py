# -*- coding: utf-8 -*-
"""Рассказ из файла текстового редактора (D-245): Word, LibreOffice, RTF, FB2, обычный текст.

Работает и в окне, и на странице, поэтому только стандартная библиотека. Формат узнаём по содержимому:
расширение бывает чужим. Берём один текст: без оформления, сносок, примечаний и удалённого в правках.
Абзацы редактора разделяем пустой строкой, как их ждёт разбор (`normalize.paragraphs`).
"""

import io
import re
import struct
import zipfile
from xml.etree import ElementTree

EXT = (".txt", ".md", ".docx", ".doc", ".odt", ".rtf", ".fb2")
XML_MAX = 50_000_000         # больше (и после распаковки) — не рассказ
SAVE_AS = "[открой|откройте] его в редакторе и [сохрани|сохраните] как .docx или .txt"


class ReadError(ValueError):
    """Прочитать не вышло; текст ошибки — для пользователя."""


def read(data):
    """Байты файла → текст рассказа."""
    if len(data) > XML_MAX:
        raise ReadError("файл слишком большой")
    try:
        text = _reader(data)(data)
    except ReadError:
        raise
    except Exception as e:                       # файл чужой: сломан он может быть как угодно
        raise ReadError(f"файл повреждён; {SAVE_AS}") from e
    text = _tidy(text)
    if not text:
        raise ReadError("в файле нет текста")
    return text


def _reader(data):
    head = data[:2000].lstrip(b"\xef\xbb\xbf \t\r\n")
    if data.startswith(b"PK\x03\x04"):
        return _zipped
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        return _doc
    if head.startswith(b"{\\rtf"):
        return _rtf
    if head.startswith(b"%PDF"):
        raise ReadError("PDF не поддерживается; [скопируй|скопируйте] текст и [вставь|вставьте] его в поле")
    if b"<FictionBook" in head:
        return _fb2
    if b"<office:document" in head:
        return _flat_odt
    if re.match(rb"<(!doctype )?html", head, re.I):
        raise ReadError(f"это веб-страница; {SAVE_AS}")
    return _plain


def _tidy(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "").replace("\ufeff", "")
    return re.sub(r"\n[ \t\n]*\n", "\n\n", text).strip()


def _plain(data):
    wide = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    if not wide and b"\0" in data:
        raise ReadError(f"это не текстовый файл; {SAVE_AS}")
    try:
        return data.decode("utf-16" if wide else "utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", "replace")  # старые файлы «Блокнота»


# ------------------------------------------------------------ XML: docx, odt, fb2
def _name(node):
    return node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""


def _attr(node, name):
    return next((v for k, v in node.attrib.items() if k.rpartition("}")[2] == name), None)


def _find(node, *path):
    for name in path:
        node = next((c for c in node if _name(c) == name), None) if node is not None else None
    return node


_DASHES = ("-", "–", "—", "―", "−", "\uf02d", "\uf0be")       # последние два — тире шрифта Symbol


def _dash(mark):
    """Реплики, которые редактор сам превратил в список с тире: тире вернуть, прочие значки не нужны."""
    return "— " if (mark or "").strip() in _DASHES else ""


def _zipped(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()

    def xml(name):
        if z.getinfo(name).file_size > XML_MAX:
            raise ReadError("файл слишком большой")
        return ElementTree.fromstring(z.read(name))

    word = next((n for n in names if re.fullmatch(r"word/document\d*\.xml", n)), None)
    if word:
        side = [xml(n) if n in names else None for n in ("word/numbering.xml", "word/styles.xml")]
        return _docx(xml(word), *side)
    if "content.xml" in names and "META-INF/manifest.xml" in names:
        if b"encryption-data" in z.read("META-INF/manifest.xml"):
            raise ReadError(f"файл защищён паролем; {SAVE_AS} без пароля")
        return _odt([xml(n) for n in ("content.xml", "styles.xml") if n in names])
    raise ReadError(f"этот формат не поддерживается; {SAVE_AS}")


def _docx(doc, numbering, styles):
    marks, lists, styled = {}, {}, {}            # значки списков: {номер списка: {уровень: значок}}
    for n in numbering if numbering is not None else ():
        if _name(n) == "abstractNum":
            marks[_attr(n, "abstractNumId")] = {
                _attr(v, "ilvl"): _dash(_attr(t, "val")) for v in n if _name(v) == "lvl"
                for t in v if _name(t) == "lvlText"}
        elif _name(n) == "num":
            lists[_attr(n, "numId")] = marks.get(_attr(_find(n, "abstractNumId"), "val"), {})

    def mark(props):
        num = _find(props, "numPr")
        if num is None:
            return None
        got = {_name(c): _attr(c, "val") for c in num}
        return lists.get(got.get("numId"), {}).get(got.get("ilvl") or "0", "")

    for s in styles if styles is not None else ():
        if _name(s) == "style":
            styled[_attr(s, "styleId")] = mark(_find(s, "pPr"))

    out = []

    def walk(node, buf):
        for c in node:
            name = _name(c)
            if name == "p":
                props = _find(c, "pPr")
                own, style = mark(props), _find(props, "pStyle")
                if own is None and style is not None:
                    own = styled.get(_attr(style, "val"))
                line = [own or ""]
                walk(c, line)                    # надпись внутри абзаца встанет перед ним
                out.append("".join(line) if "".join(line[1:]).strip() else "")
            elif name == "t":
                buf.append(c.text or "")
            elif name in ("br", "cr"):
                buf.append("\n")
            elif name in ("tab", "noBreakHyphen"):
                buf.append(" " if name == "tab" else "-")
            elif name not in ("pPr", "rPr", "Fallback", "del", "moveFrom"):
                walk(c, buf)

    walk(doc, [])
    return "\n\n".join(out)


def _odt(parts):
    marks = {}
    for part in parts:
        for s in part.iter():
            if _name(s) == "list-style":
                marks[_attr(s, "name")] = [_dash(_attr(v, "bullet-char")) for v in s]
    out = []

    def inline(node, buf):
        buf.append(node.text or "")
        for c in node:
            name = _name(c)
            if name == "s":
                buf.append(" " * int(_attr(c, "c") or 1))
            elif name in ("tab", "line-break"):
                buf.append("\n" if name == "line-break" else " ")
            elif name in ("frame", "custom-shape"):
                block(c, "", 0)
            elif name not in ("note", "annotation", "tracked-changes"):
                inline(c, buf)
            buf.append(c.tail or "")

    def block(node, style, level):
        for i, c in enumerate(node):
            name = _name(c)
            if name in ("p", "h"):
                line = []
                inline(c, line)
                line = re.sub(r"[ \t\r\n]*\n[ \t\r\n]*", "\n", "".join(line)).strip()
                known = marks.get(style, [])
                mark = known[level - 1] if i == 0 and 0 < level <= len(known) else ""
                out.append(mark + line if line else "")
            elif name == "list":
                block(c, _attr(c, "style-name") or style, level + 1)
            elif name not in ("tracked-changes", "annotation", "table-of-content", "forms"):
                block(c, style, level)

    block(_find(parts[0], "body"), "", 0)
    return "\n\n".join(out)


def _flat_odt(data):
    return _odt([ElementTree.fromstring(data)])


def _fb2(data):
    out = []

    def walk(node):
        for c in node:
            name = _name(c)
            if name in ("p", "subtitle", "text-author"):
                out.append("".join(_shown(c)))
            elif name == "stanza":
                out.append("\n".join("".join(_shown(v)) for v in c if _name(v) == "v"))
            else:
                walk(c)

    for body in ElementTree.fromstring(data):
        if _name(body) == "body" and _attr(body, "name") is None:       # именованные — сноски
            walk(body)
    return "\n\n".join(re.sub(r"[ \t\r]+", " ", p).strip() for p in out)


def _shown(node):
    """Текст абзаца без номеров сносок."""
    yield node.text or ""
    for c in node:
        if not (_name(c) == "a" and _attr(c, "type") == "note"):
            yield from _shown(c)
        yield c.tail or ""


# ------------------------------------------------------------ RTF
_TOKEN = re.compile(rb"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_CHARSET = {0: 1252, 128: 932, 129: 949, 134: 936, 136: 950, 161: 1253, 162: 1254, 177: 1255, 178: 1256,
            186: 1257, 204: 1251, 238: 1250}
_RTF_SKIP = {"colortbl", "stylesheet", "info", "pict", "object", "header", "headerl", "headerr", "headerf",
             "footer", "footerl", "footerr", "footerf", "footnote", "annotation", "fldinst", "nonshppict",
             "listtable", "listoverridetable", "themedata", "datastore", "xmlnstbl", "rsidtbl", "generator",
             "revtbl", "pntxta", "pntxtb", "filetbl", "tc", "xe", "bkmkstart", "bkmkend", "falt", "panose"}
_RTF_CHAR = {"par": "\n\n", "sect": "\n\n", "page": "\n\n", "row": "\n\n", "line": "\n", "tab": " ", "cell": " ",
             "emdash": "—", "endash": "–", "lquote": "‘", "rquote": "’", "ldblquote": "“", "rdblquote": "”",
             "bullet": "•", "emspace": " ", "enspace": " "}
_RTF_SIGN = {b"~": " ", b"_": "-", b"\n": "\n\n", b"\r": "\n\n", b"\\": "\\", b"{": "{", b"}": "}"}


def _rtf(data):
    out, stack = [], []
    st = {"skip": False, "font": 0, "uc": 1, "gone": False, "fonts": False, "mark": None}
    page, fonts, default, eat, pos = 1252, {}, 0, 0, 0
    raw = bytearray()

    def flush():
        if raw:
            out.append(raw.decode(f"cp{fonts.get(st['font']) or page}", "replace"))
            raw.clear()

    def put(s):
        if not (st["skip"] or st["gone"] or st["fonts"]):
            flush()
            out.append(s)

    while pos < len(data):
        m = _TOKEN.match(data, pos)
        if not m:
            pos += 1
            continue
        pos = m.end()
        word, num, code, sign, brace, plain = m.groups()
        if brace == b"{":
            flush()
            stack.append(dict(st, mark=None))
            stack[-1], st = st, stack[-1]
            eat = 0
        elif brace == b"}":
            flush()
            if st["mark"] is not None:           # значок пункта списка: оставляем только тире реплики
                out[st["mark"]:] = [_dash("".join(out[st["mark"]:]))]
            st, eat = stack.pop() if stack else st, 0
            if not stack:
                break
        elif code or plain:
            piece = bytes([int(code, 16)]) if code else plain
            cut = min(eat, len(piece))
            eat -= cut
            if not (st["skip"] or st["gone"] or st["fonts"]):
                raw.extend(piece[cut:])
        elif sign:
            if eat:
                eat -= 1
            elif sign == b"*":                   # служебная группа
                st["skip"] = True
            elif sign in _RTF_SIGN:
                put(_RTF_SIGN[sign])
        elif word:
            word, n = word.decode(), int(num) if num else None
            if word == "bin":
                pos += max(n or 0, 0)
            elif word in _RTF_SKIP:
                st["skip"] = True
            elif word == "fonttbl":
                st["fonts"] = True
            elif word == "ansicpg" and n:
                page = n
            elif word == "deff":
                st["font"] = default = n or 0
            elif word == "f" and n is not None:
                flush()
                st["font"] = n
            elif word == "fcharset" and st["fonts"]:
                fonts[st["font"]] = _CHARSET.get(n) if n else None
            elif word == "plain":
                flush()
                st.update(font=default, gone=False)
            elif word in ("deleted", "v"):
                flush()
                st["gone"] = n != 0
            elif word in ("listtext", "pntext"):
                flush()
                st["mark"] = len(out)
            elif word == "uc":
                st["uc"] = n or 0
            elif word == "u" and n is not None:
                put(chr(n & 0xFFFF))
                eat = st["uc"]
            elif eat:
                eat -= 1
            elif word in _RTF_CHAR:
                put(_RTF_CHAR[word])
    flush()
    return "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


# ------------------------------------------------------------ старый .doc (Word 97–2003)
def _num(kind, data, at):
    return struct.unpack_from(kind, data, at)[0]


def _ole(data):
    """Потоки составного файла: {имя: байты}."""
    size, mini = 1 << _num("<H", data, 30), 1 << _num("<H", data, 32)

    def sector(n):
        return data[(n + 1) * size:(n + 2) * size]

    def table(numbers):
        out = []
        for n in numbers:
            s = sector(n)
            out += struct.unpack(f"<{len(s) // 4}I", s[:len(s) // 4 * 4])
        return out

    def chain(start, fat):
        seen = set()
        while start < len(fat) and start not in seen:
            seen.add(start)
            yield start
            start = fat[start]

    difat, more, seen = list(struct.unpack_from("<109I", data, 76)), _num("<I", data, 68), set()
    while more < 0xFFFFFFFA and more not in seen:
        seen.add(more)
        *part, more = table([more])
        difat += part
    fat = table(n for n in difat if n < 0xFFFFFFFA)

    def whole(start):
        return b"".join(sector(n) for n in chain(start, fat))

    folder = whole(_num("<I", data, 48))
    minifat, cutoff = table(chain(_num("<I", data, 60), fat)), _num("<I", data, 56)
    entries = [folder[i:i + 128] for i in range(0, len(folder) - 127, 128)]
    small = whole(_num("<I", entries[0], 116))
    out = {}
    for e in entries:
        if e[66] == 2:
            start, length = _num("<I", e, 116), _num("<I", e, 120)
            name = e[:max(_num("<H", e, 64) - 2, 0)].decode("utf-16-le", "replace")
            body = (b"".join(small[n * mini:(n + 1) * mini] for n in chain(start, minifat))
                    if length < cutoff else whole(start))
            out[name] = body[:length]
    return out


def _doc(data):
    parts = _ole(data)
    if "EncryptedPackage" in parts:
        raise ReadError(f"файл защищён паролем; {SAVE_AS} без пароля")
    doc = parts.get("WordDocument")
    if not doc:
        raise ReadError(f"этот формат не поддерживается; {SAVE_AS}")
    magic, version = struct.unpack_from("<HH", doc)
    flags = _num("<H", doc, 10)
    if flags & 0x0100:
        raise ReadError(f"файл защищён паролем; {SAVE_AS} без пароля")
    if magic != 0xA5EC or version < 193:
        raise ReadError(f"слишком старая версия Word; {SAVE_AS}")
    left = _num("<I", doc, 0x4C)                 # знаков в самом тексте, дальше сноски
    at, length = struct.unpack_from("<II", doc, 0x01A2)
    clx = parts["1Table" if flags & 0x0200 else "0Table"][at:at + length]
    i = 0
    while clx[i] == 1:
        i += 3 + _num("<H", clx, i + 1)
    n = (_num("<I", clx, i + 1) - 4) // 12
    ends = struct.unpack_from(f"<{n + 1}I", clx, i + 5)
    out = []
    for k in range(n):
        size = min(ends[k + 1] - ends[k], left)
        left -= size
        pos = _num("<I", clx, i + 5 + 4 * (n + 1) + 8 * k + 2)
        if pos & 0x40000000:
            pos = (pos & 0x3FFFFFFF) // 2
            out.append(doc[pos:pos + size].decode("cp1252", "replace"))
        else:
            out.append(doc[pos:pos + 2 * size].decode("utf-16-le", "replace"))
    text, codes = "".join(out), re.compile("\x13[^\x13\x14\x15]*(?:\x14([^\x13\x14\x15]*))?\x15")
    while codes.search(text):                                     # поля: команду убрать, результат оставить
        text = codes.sub(lambda m: m[1] or "", text)
    text = re.sub("[\r\x0c\x07]", "\n\n", text).replace("\x0b", "\n").replace("\x1e", "-").replace("\t", " ")
    return re.sub("[\x00-\x08\x0e-\x1f]", "", text)
