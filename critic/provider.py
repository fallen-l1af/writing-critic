# -*- coding: utf-8 -*-
"""Клиенты LLM: OpenAI-совместимый (requesty и аналоги) и Anthropic (Claude).

Слой адаптеров (D-195): `make_provider(kind, ...)` выбирает реализацию по полю `kind`
из конфига, а не по строке base_url. Интерфейс общий:
    chat(model, messages, temperature=0.0, json_mode=False, max_tokens=None, timeout=None) -> str
`messages` = [{"role": "system"|"user"|"assistant", "content": str}].
"""

import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


class ProviderError(Exception):
    pass


class EmptyAnswer(ProviderError):
    """Модель ответила, но без текста."""


BUSY_WAITS = (10, 20, 30, 30)       # с: паузы, когда сервис просит подождать (429, D-230)


def _post(url, headers, body, timeout, retries):
    """POST JSON с повторами на 429/5xx. Возвращает распарсенный JSON."""
    waits = list(BUSY_WAITS) if int(retries) else []
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers)
    last = None
    attempt = 0
    while attempt <= int(retries):
        try:
            with urllib.request.urlopen(req, timeout=int(timeout)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:400]
            last = ProviderError(f"HTTP {e.code}: {detail}")
            if e.code == 429 and waits and "insufficient_quota" not in detail:
                time.sleep(waits.pop(0))
                continue
            if e.code in (500, 502, 503, 504) and attempt < int(retries):
                attempt += 1
                time.sleep(1.5 * attempt)
                continue
            raise last
        except Exception as e:
            last = ProviderError(f"Сбой запроса: {e}")
            if attempt < int(retries):
                attempt += 1
                time.sleep(1.5 * attempt)
                continue
            raise last
    raise last or ProviderError("Сбой запроса")


def parallel(fn, n):
    """Вызвать fn() n раз одновременно. В браузере потоков нет: там своя замена (web/bridge.py)."""
    with ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(lambda _i: fn(), range(n)))


class OpenAIProvider:
    """OpenAI-совместимый endpoint: /chat/completions + Authorization: Bearer."""

    kind = "openai"

    def __init__(self, base_url, api_key, timeout=90, retries=1):
        if not base_url:
            raise ProviderError("Не задан base_url в config.toml")
        if not api_key:
            raise ProviderError(
                "Нет API-ключа. Заполните ./secrets.toml "
                "(или env WC_SECRETS / REQUESTY_API_KEY).")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key = api_key
        self.timeout = max(10, int(timeout))
        self.retries = max(0, int(retries))

    def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None,
             timeout=None):
        if not model:
            raise ProviderError("Не задан id модели в config.toml [models]")
        body = {"model": model, "messages": messages, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if max_tokens:
            body["max_tokens"] = int(max_tokens)
        headers = {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"}
        tmo = int(timeout) if timeout else self.timeout
        try:
            data = _post(self.url, headers, body, tmo, self.retries)
        except ProviderError as e:
            # некоторые шлюзы не принимают response_format → повторяем без него
            if json_mode and "HTTP 400" in str(e):
                body.pop("response_format", None)
                data = _post(self.url, headers, body, tmo, self.retries)
            else:
                raise
        try:
            choice = data["choices"][0]
            txt = choice["message"].get("content")      # лимит ушёл на раздумья — поля может не быть
        except Exception:
            raise ProviderError(f"Неожиданный ответ: {str(data)[:300]}")
        if not (txt or "").strip():             # думающая модель истратила весь лимит, не начав ответ
            why = " (не хватило длины ответа)" if choice.get("finish_reason") == "length" else ""
            raise EmptyAnswer(f"Модель {model} вернула пустой ответ{why}. Попробуйте ещё раз или выберите другую.")
        return txt


class AnthropicProvider:
    """Нативный Anthropic Messages API: /messages + x-api-key + anthropic-version."""

    kind = "anthropic"

    def __init__(self, base_url, api_key, timeout=90, retries=1):
        if not base_url:
            raise ProviderError("Не задан base_url в config.toml")
        if not api_key:
            raise ProviderError(
                "Нет API-ключа Claude. Заполните ./secrets.toml (секция [keys]).")
        self.url = base_url.rstrip("/") + "/messages"
        self.key = api_key
        self.timeout = max(10, int(timeout))
        self.retries = max(0, int(retries))

    def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None,
             timeout=None):
        if not model:
            raise ProviderError("Не задан id модели Claude")
        system = "\n\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "system")
        msgs = [{"role": "assistant" if m.get("role") == "assistant" else "user",
                 "content": str(m.get("content") or "")}
                for m in messages if m.get("role") != "system"]
        # max_tokens обязателен и включает раздумья; JSON просим в промпте; temperature нынешние
        # модели Claude не принимают (HTTP 400), поэтому её не отправляем (D-228)
        body = {"model": model, "max_tokens": int(max_tokens or 16000), "messages": msgs}
        if system:
            body["system"] = system
        headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01",
                   "Content-Type": "application/json"}
        tmo = int(timeout) if timeout else self.timeout
        data = _post(self.url, headers, body, tmo, self.retries)
        try:
            txt = "".join(b.get("text", "") for b in data["content"] if isinstance(b, dict))
            stop = data.get("stop_reason")
        except Exception:
            raise ProviderError(f"Неожиданный ответ: {str(data)[:300]}")
        if stop == "refusal":
            raise ProviderError(f"Модель {model} отказалась отвечать на этот текст. Попробуйте другую модель.")
        if not txt.strip():
            why = " (не хватило длины ответа)" if stop == "max_tokens" else ""
            raise EmptyAnswer(f"Модель {model} вернула пустой ответ{why}. Попробуйте ещё раз или выберите другую.")
        return txt


Provider = OpenAIProvider        # обратная совместимость
KINDS = {"openai": OpenAIProvider, "anthropic": AnthropicProvider}


def make_provider(kind, base_url, api_key, timeout=90, retries=1):
    """Выбрать адаптер по `kind` (неизвестный/пустой → openai-совместимый)."""
    cls = KINDS.get(str(kind or "openai").strip().lower(), OpenAIProvider)
    return cls(base_url, api_key, timeout=timeout, retries=retries)


CHECK_TIMEOUT = 60
_REFUSED = {"400": "сервис не принял запрос", "401": "ключ не подходит", "402": "не хватает средств на счёте",
            "403": "нет доступа с этим ключом", "404": "такой модели нет"}


def check(client, model, timeout=CHECK_TIMEOUT):
    """Доступна ли модель: (True | False | None, причина); None — проверить не вышло (D-226).

    Спрашиваем саму модель, одним словом: в каталоге сервиса она может быть, а ключу не отвечать."""
    client.retries = 0
    ask = [{"role": "user", "content": "Ответь одним словом: да"}]
    code = ""
    for limit in (16, None):                     # часть моделей не принимает короткий лимит
        try:
            client.chat(model, ask, max_tokens=limit, timeout=timeout)
            return True, ""
        except EmptyAnswer:                      # лимит ушёл на раздумья, но модель работает
            return True, ""
        except ProviderError as e:
            code = (re.match(r"HTTP (\d+)", str(e)) or [""])[0][5:]
            if code != "400":
                break
    if code in _REFUSED:
        return False, _REFUSED[code]
    return None, f"ошибка {code}, попробуйте позже" if code else "нет ответа, попробуйте позже"
