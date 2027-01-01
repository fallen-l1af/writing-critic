# -*- coding: utf-8 -*-
"""Клиенты LLM: OpenAI-совместимый (requesty и аналоги) и Anthropic (Claude).

Слой адаптеров (D-195): `make_provider(kind, ...)` выбирает реализацию по полю `kind`
из конфига, а не по строке base_url. Интерфейс общий:
    chat(model, messages, temperature=0.0, json_mode=False, max_tokens=None, timeout=None) -> str
`messages` = [{"role": "system"|"user"|"assistant", "content": str}].
"""

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar


class ProviderError(Exception):
    pass


class EmptyAnswer(ProviderError):
    """Модель ответила, но без текста."""


BUSY_WAITS = (10, 20, 30, 30, 60, 60, 60)       # с: паузы, когда сервис просит подождать (429, D-230)
FINISH_WAITS = (20, 40)  # с: то же для просьбы ответить по раздумьям. Не прошла за минуту — запрос велик, а не сервис занят (D-250)

# Ответ просим потоком: видно, что модель жива, и можно заметить круг (D-231). Поэтому таймаут — предел молчания, а не
# всего ответа. Модель, которая уже присылала раздумья, долго молчать не должна; остальным даём больше.
# Те же числа и те же слова — в web/worker.js: в браузере запросы делает он.
QUIET, QUIET_THINKER = 300, 120
# Раздумья пошли по кругу, если их конец уже встречался в них слово в слово несколько раз (D-230). К этому времени
# модель обычно всё решила, поэтому сначала просим её ответить по раздумьям до круга, не думая заново (D-237). Не вышло —
# спрашиваем с начала, грея понемногу: чем ближе к нулю, тем меньше прогоны расходятся (D-234).
# Удавшийся запрос помним: следующие прогоны на том же вопросе начинают с него.
CIRCLE_TAIL, CIRCLE_TIMES, CIRCLE_STEP, CIRCLE_TRIES = 200, 4, 0.1, 5
FINISH = ("Обдумывание закончено, твои заметки — выше. Больше ничего не обдумывай и не проверяй: сразу напиши по ним "
          "окончательный ответ, полностью и в том виде, о котором тебя просили. Если нужны цитаты, приведи их дословно "
          "из исходного текста, даже когда в заметках их нет.")
FINISH_SPARE = ("Обдумывание закончено, твои заметки — выше. Больше ничего не обдумывай и не проверяй: сразу напиши по ним "
                "окончательный ответ, полностью и в том виде, о котором тебя просили. Цитаты бери дословно из заметок.")
_STORY = re.compile(r'ТЕКСТ:\n"""\n.*\n"""|<<<\n.*\n>>>', re.S)      # так рассказ стоит в вопросе критику и в запросах голоса
_thinkers, _cured = set(), {}
_limits = {}             # (адрес, модель) → сколько знаков примет сервис: просьбу длиннее он всё равно отвергнет
# Разбор сорвался, а часть ответов судьи пришла: повтор возьмёт их готовыми и спросит только сорвавшееся (D-264).
# На странице это делает web/bridge.py: он помнит все ответы задачи.
_fresh, _ready = {}, {}
LONGER = 32000           # предел ответа Claude, если обычного судье не хватило
_tell = ContextVar("tell", default=None)


def follow(tell):
    """Сообщать tell(строка), что с запросами этого потока: «размышляет, 8400 зн.». Потоки облачка сюда не попадают."""
    _tell.set(tell)


class Circle(Exception):
    """Раздумья пошли по кругу; `thoughts` — раздумья до него (пусто — ответить по ним нельзя)."""

    def __init__(self, thoughts=""):
        super().__init__("модель ходит по кругу в раздумьях")
        self.thoughts = thoughts


class Broken(ProviderError):
    """Связь оборвалась посреди ответа; `thoughts` — раздумья, которые успели прийти."""

    def __init__(self, thoughts=""):
        super().__init__("связь оборвалась посреди ответа")
        self.thoughts = thoughts


class Cut(ProviderError):
    """Ответ упёрся в предел длины; `thoughts` — раздумья до обрыва, `data` — то, что успело прийти."""

    def __init__(self, thoughts, data):
        super().__init__("ответ модели оборвался: не хватило длины")
        self.thoughts, self.data = thoughts, data


def must_name(body):
    """Что судья обязан назвать, оси меню или пункты второго запроса: пока в раздумьях названо не всё, отвечать по ним
    рано. У прочих запросов пусто."""
    text = "\n".join(str(m.get("content")) for m in body.get("messages") or [])
    menu = text.split("\nТЕКСТ:\n")[0]
    if "\nЧАСТИ ЗАМЫСЛА:\n" in menu:
        return re.findall(r"^  ([A-Z]{2,4}-\d{3}|[a-z_]+)\b[^\n:]*: ", menu, re.M)
    return re.findall(r"^  ([\w-]+)(?: \[[\w-]+\])? \([^()]*цитат[^()]*\): ", text, re.M)


def settle(ok):
    """Разбор закончен: удался — готовые ответы судьи больше не нужны, сорвался — оставить их повтору."""
    if ok:
        _ready.clear()
    else:
        for key, answers in _fresh.items():
            _ready.setdefault(key, []).extend(answers)
    _fresh.clear()


def decided(question, thoughts):
    """Все ли оси названы в раздумьях; «Inciting Incident» — тоже имя оси inciting_incident."""
    letters = lambda s: re.sub(r"[\W_]+", "", s.lower())      # noqa: E731
    seen = letters(thoughts)
    return all(letters(a) in seen for a in must_name(question))


def limit_of(url, body):
    return _limits.get((url, body.get("model")))


def without_story(messages):
    """Запрос без текста рассказа: цитаты уже выписаны в раздумьях (D-277)."""
    return [{**m, "content": _STORY.sub("ТЕКСТ убран, нужные места — в заметках.", str(m.get("content") or ""))} for m in messages]


def finishing(url, body, thoughts):
    """Запрос «ответь по своим раздумьям». Длиннее предела сервиса — без рассказа и без повторов в конце раздумий; всё равно не влез или
    решённое потерялось — None: спрашиваем заново."""
    ask = lambda messages, notes, words: {**body, "reasoning_effort": "none", "messages": [      # noqa: E731
        *messages, {"role": "assistant", "content": notes}, {"role": "user", "content": words}]}
    full, most = ask(body["messages"], thoughts, FINISH), limit_of(url, body)
    if not most or size(full["messages"]) <= most:
        return full
    spare = without_story(body["messages"])
    notes = thoughts[:max(0, most - size(spare) - len(FINISH_SPARE))]
    return ask(spare, notes, FINISH_SPARE) if decided(body, notes) else None


def _complete(data):
    choice = data["choices"][0]
    return bool((choice["message"].get("content") or "").strip()) and choice.get("finish_reason") != "length"


def _post(url, headers, body, timeout, retries):
    """POST JSON с повторами на 429/5xx, молчание и круг в раздумьях. Возвращает распарсенный JSON."""
    tell = _tell.get() or (lambda _s: None)
    waits, finish_waits = (list(BUSY_WAITS), list(FINISH_WAITS)) if int(retries) else ([], [])
    same = url + json.dumps(body, sort_keys=True)
    judged = bool(must_name(body))
    if _ready.get(same):
        data = _ready[same].pop()
        _fresh.setdefault(same, []).append(data)
        tell("готово")
        return data
    question, body = body, _cured.get(same, body)
    heat = body.get("temperature")
    attempt = circles = 0
    finish = None
    lucky = False                                 # ответ по раздумьям после обрыва — случай, а не лекарство от круга
    while True:
        tell("жду ответа")
        again, circled, note = True, False, "сбой у сервиса, спрашиваю ещё раз"
        try:
            data = _stream(url, headers, body, timeout, tell)
            if body is finish and not _complete(data):
                raise Circle
            if body is not question and not lucky:
                _cured[same] = body
            if judged:
                _fresh.setdefault(same, []).append(data)
            tell("готово")
            return data
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:400]
            last = ProviderError(f"HTTP {e.code}: {detail}")
            pauses = finish_waits if body is finish and heat is not None else waits
            if e.code == 429 and pauses and "insufficient_quota" not in detail:
                tell(f"сервис просит подождать, повторю через {pauses[0]} с")
                time.sleep(pauses.pop(0))
                continue
            again = e.code in (500, 502, 503, 504)
            circled = body is finish and e.code in (400, 429)     # не умеет отвечать без раздумий или не принял их
            note = "модель пошла по кругу" if circled else note
        except Circle as e:
            last, circled, note = ProviderError(str(e)), True, "модель пошла по кругу"
            if finish is None and e.thoughts and decided(question, e.thoughts) and (more := finishing(url, question, e.thoughts)):
                tell("модель пошла по кругу, прошу ответить по её раздумьям")
                body = finish = more
                time.sleep(1.5)
                continue
        except Cut as e:
            if not judged:                                        # голосу и облачку хватит и того, что есть
                tell("готово")
                return e.data
            last, circled, note = ProviderError(str(e)), True, "ответ оборвался"
            if finish is None and decided(question, e.thoughts) and (more := finishing(url, question, e.thoughts)):
                tell("ответ оборвался, прошу дописать его по готовым раздумьям")
                body = finish = more
                lucky = True
                time.sleep(1.5)
                continue
            if question.get("max_tokens", LONGER) < LONGER:       # у Claude предел длины задаём мы
                tell("ответ оборвался, спрашиваю ещё раз с запасом")
                body = question = {**question, "max_tokens": LONGER}
                time.sleep(1.5)
                continue
        except Broken as e:
            last = ProviderError(f"Сбой запроса: {e}")
            if finish is None and judged and decided(question, e.thoughts) and (more := finishing(url, question, e.thoughts)):
                tell("связь оборвалась, прошу ответить по готовым раздумьям")
                body = finish = more
                lucky = True
                time.sleep(1.5)
                continue
        except TimeoutError:
            last = ProviderError("Сбой запроса: модель не отвечает")
            note = "сервис замолчал, спрашиваю ещё раз"
        except Exception as e:
            last = ProviderError(f"Сбой запроса: {e}")
        if circled and heat is not None and circles < CIRCLE_TRIES:       # с той же температурой круг повторится
            circles += 1
            tell(f"{note}, спрашиваю ещё раз" + (f" ({circles})" if circles > 1 else ""))
            heat = round(heat + CIRCLE_STEP, 2)
            body = {**question, "temperature": heat}
            time.sleep(1.5)
            continue
        if not again or attempt >= int(retries):
            tell("нет ответа")
            raise last
        attempt += 1
        tell(note)
        time.sleep(1.5 * attempt)


def _lines(r):
    """Строки потока. Обрыв связи — просто конец: ответ без завершения и так считается оборванным."""
    try:
        yield from r
    except TimeoutError:
        raise
    except (OSError, http.client.HTTPException):
        return


def _stream(url, headers, body, timeout, tell):
    """Один запрос. Собирает поток в тот же JSON, что приходит без потока: у OpenAI-совместимых сервисов кусок
    текста лежит в choices, у Anthropic — в событиях с полем type."""
    who = (url, body.get("model"))
    quiet = lambda: min(int(timeout), QUIET_THINKER if who in _thinkers else QUIET)      # noqa: E731
    req = urllib.request.Request(url, data=json.dumps({**body, "stream": True}).encode("utf-8"), headers=headers)
    alive = time.monotonic()
    with urllib.request.urlopen(req, timeout=quiet()) as r:
        if "event-stream" not in (r.headers.get("Content-Type") or ""):
            return json.load(r)
        content = thoughts = note = shown = ""
        checked = told = 0
        finish, ended, claude = None, False, False
        for raw in _lines(r):
            line = raw.decode("utf-8", "replace").strip()
            try:
                d = json.loads(line[5:]) if line.startswith("data:") else None
            except ValueError:                              # [DONE]
                ended = ended or line.endswith("[DONE]")
                continue
            if not isinstance(d, dict):                     # пустые «я ещё тут» молчание не прерывают
                if time.monotonic() - alive > quiet():
                    raise TimeoutError
                continue
            alive = time.monotonic()
            if d.get("error"):
                err = d["error"]
                raise ProviderError(str((err.get("message") if isinstance(err, dict) else "") or err)[:400])
            choice = (d.get("choices") or [{}])[0]
            delta = (d.get("delta") if d.get("type") else choice.get("delta")) or {}
            thought = delta.get("thinking") or delta.get("reasoning_content") or delta.get("reasoning") or ""
            thinks = bool(thought) or (d.get("content_block") or {}).get("type") == "thinking"
            if thinks:
                _thinkers.add(who)
            thoughts += thought
            if d.get("type"):
                claude = True
                content += delta.get("text") or ""
                finish = delta.get("stop_reason") or finish
                ended = ended or d["type"] == "message_stop"
            else:
                content += delta.get("content") or ""
                finish = choice.get("finish_reason") or finish
            if not content and len(thoughts) - checked > 1000:
                checked = len(thoughts)
                tail = thoughts[-CIRCLE_TAIL:]
                if thoughts.count(tail) >= CIRCLE_TIMES:
                    raise Circle("" if claude else thoughts[:thoughts.find(tail) + CIRCLE_TAIL])
            kind = "ответ" if content else "раздумья" if thoughts or thinks else "связь"
            if kind != shown or alive - told > 0.5:
                note = (f"пишет ответ, {len(content)} зн." if content
                        else f"размышляет, {len(thoughts)} зн." if thoughts
                        else "размышляет" if thinks else note or "сервис на связи")
                shown, told = kind, alive
                tell(note)
    if not ended and not finish:
        raise Broken("" if claude else thoughts)
    data = ({"content": [{"type": "text", "text": content}], "stop_reason": finish} if claude else
            {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}]})
    if finish in ("length", "max_tokens"):
        raise Cut("" if claude else thoughts, data)
    return data


def parallel(jobs):
    """Выполнить функции одновременно. В браузере потоков нет: там своя замена (web/bridge.py)."""
    tell, state = _tell.get(), ["жду ответа"] * len(jobs)

    def run(i):
        def mine(s):
            state[i] = s
            tell(", ".join(f"запрос {k}: {v}" for k, v in enumerate(state, 1)))
        if tell:
            _tell.set(mine)
        return jobs[i]()
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        return list(ex.map(run, range(len(jobs))))


def size(messages):
    return sum(len(str(m.get("content") or "")) for m in messages)


class OpenAIProvider:
    """OpenAI-совместимый endpoint: /chat/completions + Authorization: Bearer."""

    kind = "openai"
    request_max = None               # знаков в запросе, больше бесплатный сервис не примет (D-250)

    def __init__(self, base_url, api_key, timeout=90, retries=1):
        if not base_url:
            raise ProviderError("Не задан base_url в config.toml")
        if not api_key:
            raise ProviderError(
                "Нет API-ключа. [Заполни|Заполните] ./secrets.toml "
                "(или env WC_SECRETS / REQUESTY_API_KEY).")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key = api_key
        self.timeout = max(10, int(timeout))
        self.retries = max(0, int(retries))

    def chat(self, model, messages, temperature=0.0, json_mode=False, max_tokens=None,
             timeout=None):
        if not model:
            raise ProviderError("Не задан id модели в config.toml [models]")
        if self.request_max and size(messages) > self.request_max:
            raise ProviderError("Текст слишком длинный для бесплатной модели: ей по силам рассказы примерно до 20 000 знаков. "
                                "[Сократи|Сократите] его или [выбери|выберите] другую модель в «Модели и провайдеры».")
        _limits[(self.url, model)] = self.request_max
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
            raise EmptyAnswer(f"Модель {model} вернула пустой ответ{why}. [Попробуй|Попробуйте] ещё раз или [выбери|выберите] другую.")
        return txt


class AnthropicProvider:
    """Нативный Anthropic Messages API: /messages + x-api-key + anthropic-version."""

    kind = "anthropic"

    def __init__(self, base_url, api_key, timeout=90, retries=1):
        if not base_url:
            raise ProviderError("Не задан base_url в config.toml")
        if not api_key:
            raise ProviderError(
                "Нет API-ключа Claude. [Заполни|Заполните] ./secrets.toml (секция [keys]).")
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
            raise ProviderError(f"Модель {model} отказалась отвечать на этот текст. [Попробуй|Попробуйте] другую модель.")
        if not txt.strip():
            why = " (не хватило длины ответа)" if stop == "max_tokens" else ""
            raise EmptyAnswer(f"Модель {model} вернула пустой ответ{why}. [Попробуй|Попробуйте] ещё раз или [выбери|выберите] другую.")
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
    return None, f"ошибка {code}, [попробуй|попробуйте] позже" if code else "нет ответа, [попробуй|попробуйте] позже"
