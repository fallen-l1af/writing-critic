# -*- coding: utf-8 -*-
"""OpenAI-совместимый клиент (requesty и аналоги). DECISIONS D-19/D-34."""

import json
import time
import urllib.error
import urllib.request


class ProviderError(Exception):
    pass


class Provider:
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
            body["max_tokens"] = max_tokens
        req = urllib.request.Request(
            self.url, data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.key,
                     "Content-Type": "application/json"})
        tmo = int(timeout) if timeout else self.timeout
        last = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=tmo) as r:
                    data = json.load(r)
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:400]
                last = ProviderError(f"HTTP {e.code}: {detail}")
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise last
            except Exception as e:
                last = ProviderError(f"Сбой запроса: {e}")
                if attempt < self.retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise last
        else:
            raise last or ProviderError("Сбой запроса")
        try:
            return data["choices"][0]["message"]["content"]
        except Exception:
            raise ProviderError(f"Неожиданный ответ: {str(data)[:300]}")
