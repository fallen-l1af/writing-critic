# -*- coding: utf-8 -*-
"""OpenAI-совместимый клиент (requesty и аналоги). DECISIONS D-19/D-34."""

import json
import urllib.error
import urllib.request


class ProviderError(Exception):
    pass


class Provider:
    def __init__(self, base_url, api_key, timeout=180):
        if not base_url:
            raise ProviderError("Не задан base_url в config.toml")
        if not api_key:
            raise ProviderError(
                "Нет API-ключа. Заполните ./secrets.toml "
                "(или env WC_SECRETS / REQUESTY_API_KEY).")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key = api_key
        self.timeout = timeout

    def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None):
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
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:400]
            raise ProviderError(f"HTTP {e.code}: {detail}")
        except Exception as e:
            raise ProviderError(f"Сбой запроса: {e}")
        try:
            return data["choices"][0]["message"]["content"]
        except Exception:
            raise ProviderError(f"Неожиданный ответ: {str(data)[:300]}")
