#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Скачать текст со страницы Викитеки и сохранить как простой .txt фикстуры.

Использование:
  python tools/fetch_wikisource.py "Там, где расходятся дороги (Лондон; Львовский)" \
      concepts/fixtures/sources/pd/london/ru-PD_london-tam-gde-rashhodyatsya-dorogi.txt

Делает: GET ...?action=raw (wikitext) → чистка (шаблоны, ссылки, разметка) → .txt
Только PD-источники; источник указываем в concepts/fixtures/manifest.txt.
"""

import re
import sys
import urllib.parse
import urllib.request

API = "https://ru.wikisource.org/w/index.php"


def fetch_raw(title):
    q = urllib.parse.urlencode({"title": title, "action": "raw"})
    req = urllib.request.Request(API + "?" + q, headers={"User-Agent": "WritingCritic/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def _strip_templates(s):
    prev = None
    while prev != s:                      # снимаем вложенные {{...}} изнутри
        prev = s
        s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    return s


def clean(wikitext):
    s = wikitext
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S | re.I)
    s = re.sub(r"<ref[^>]*/>", "", s, flags=re.I)
    s = _strip_templates(s)
    s = re.sub(r"\[\[(?:Категория|Файл|Image):[^\]]*\]\]", "", s, flags=re.I)
    s = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", s)   # [[A|B]] → B
    s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)             # [[A]] → A
    s = re.sub(r"<[^>]+>", "", s)                          # html-теги
    s = s.replace("'''", "").replace("''", "")
    s = re.sub(r"(?m)^\s*=+.*?=+\s*$", "", s)              # заголовки
    s = re.sub(r"__[A-Z]+__", "", s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip() + "\n"


def main():
    title, out = sys.argv[1], sys.argv[2]
    text = clean(fetch_raw(title))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(out, "chars:", len(text))


if __name__ == "__main__":
    main()
