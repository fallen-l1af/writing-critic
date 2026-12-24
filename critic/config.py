# -*- coding: utf-8 -*-
"""Загрузка конфигурации и секретов (DECISIONS D-18/D-34)."""

import os
import re
import tomllib
from pathlib import Path

from . import provider as prov

ROOT = Path(__file__).resolve().parent.parent
USER_FILE = ROOT / "user.toml"          # имя автора и обращения — личное, в .gitignore
FREE_FILE = ROOT / "free_models.toml"   # «Провайдер 0»: сервисы с бесплатными моделями (D-221)
FREE = "slot0"
# обычные списки моделей: пока у провайдера нет своего (D-226)
MODELS = ["google/gemini-3.1-pro-preview", "openai/gpt-5.5",
          "moonshot/kimi-k3.1-pro", "deepseek/deepseek-v4-pro-0813",
          "google/gemini-3.1-flash-lite", "deepseek/deepseek-v4.1-flash"]
CLAUDE_MODELS = ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]
VOICE_FIRST = ("deepseek/deepseek-v4.1-flash", "claude-sonnet-5-6")     # что предлагать голосу


def load_config(path=None, user_path=None):
    """config.toml + личная секция [user] из user.toml (вне git, D-209)."""
    p = Path(path) if path else ROOT / "config.toml"
    with open(p, "rb") as f:
        cfg = tomllib.load(f)
    own = _read_toml(Path(user_path) if user_path else USER_FILE).get("user")
    if isinstance(own, dict):
        cfg["user"] = {**(cfg.get("user") or {}), **own}
    return _with_free(cfg)


def _read_toml(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def free_services():
    """Сервисы «Провайдера 0» из free_models.toml; берётся первый."""
    return _read_toml(FREE_FILE).get("services") or {}


def usual_models(kind, base_url):
    """Что предложить на своём провайдере: id моделей у каждого сервиса свои, поэтому чужим — пусто."""
    if kind == "anthropic":
        return CLAUDE_MODELS
    return MODELS if "requesty" in (base_url or "") else []


def _with_free(cfg):
    """Нет ни одного своего ключа и «Провайдер 0» не настроен → роли берут бесплатные модели (D-221)."""
    pv, free = providers(cfg), free_services()
    if FREE not in pv and free and not any(load_key(cfg, p["key_name"]) for p in pv.values()):
        name, svc = next(iter(free.items()))
        own = {f"{r}_model": m for r, m in (cfg.get("models") or {}).items() if r in ("judge", "voice")}
        cfg["providers"] = {FREE: {"service": name},
                            **{k: {**own, **p, "key": p["key_name"], "on": False} for k, p in pv.items()}}
        cfg["roles"] = {"judge": FREE, "voice": FREE}
        cfg["models"] = {**(cfg.get("models") or {}), "judge": svc["judge"][0], "voice": svc["voice"][0]}
    old = pv.get(FREE) and cfg["providers"][FREE].get("service") not in free
    if old:                                     # выбранный раньше сервис убрали → модели нынешнего
        svc = free[pv[FREE]["service"]]
        cfg["models"] = {**(cfg.get("models") or {}),
                         **{r: svc[r][0] for r, slot in roles(cfg).items() if slot == FREE}}
    if roles(cfg)["voice"] == FREE:             # жанр определяет models.chat на провайдере голоса
        cfg["models"] = {**(cfg.get("models") or {}), "chat": cfg["models"]["voice"]}
    return cfg


def load_key(cfg, name="slot1"):
    """Ключ слота: secrets [keys].<name> → (slot1) legacy api_key → env."""
    cfg = cfg or {}
    d = {}
    rel = (cfg.get("secrets", {}) or {}).get("path")
    if rel:
        p = Path(rel)
        d = _read_toml(p if p.is_absolute() else ROOT / p)
    if not d:
        env_path = os.environ.get("WC_SECRETS")
        if env_path:
            d = _read_toml(env_path)
    keys = d.get("keys") or {}
    k = str(keys.get(name) or "").strip()
    if k:
        return k
    if name == "slot1":
        legacy = str(d.get("api_key") or "").strip()
        if legacy:
            return legacy
        return os.environ.get("REQUESTY_API_KEY", "").strip()
    return ""


def load_api_key(cfg):
    """Обратная совместимость: ключ слота 1."""
    return load_key(cfg, "slot1")


def _used(d):
    return {k: d[k] for k in ("judge_model", "voice_model", "models") if d.get(k)}


def providers(cfg):
    """Провайдеры-слоты: {name: {label, kind, base_url, key_name, on, judge_model, voice_model, models}}.

    `*_model` — чем роль пользовалась на этом слоте: вернуть, когда её переключат обратно.
    `models` — свой список моделей слота; нет — действует обычный (D-226).

    Если [providers] нет — создаём слот 1 из legacy [provider].base_url.
    У слота 0 в конфиге только `service`: адрес и модели — из free_models.toml (D-221).
    """
    pv = (cfg or {}).get("providers") or {}
    out = {}
    for name, d in pv.items():
        if name == FREE and isinstance(d, dict):
            free = free_services()
            if not free:
                continue
            svc = d.get("service") if d.get("service") in free else next(iter(free))
            used = _used(d) if d.get("service") == svc else {}     # сервис убрали — его модели не годятся
            out[name] = {**free[svc], "service": svc, "kind": "openai",
                         "key_name": f"free_{svc}", "on": bool(d.get("on", True)), **used}
        elif isinstance(d, dict):
            out[name] = {"label": d.get("label") or name,
                         "kind": str(d.get("kind") or "openai").strip().lower(),
                         "base_url": d.get("base_url") or "",
                         "key_name": d.get("key") or name,
                         "on": bool(d.get("on", True)), **_used(d)}
    if not out:
        legacy = (cfg or {}).get("provider") or {}
        out["slot1"] = {"label": legacy.get("name") or "slot1", "kind": "openai",
                        "base_url": legacy.get("base_url") or "", "key_name": "slot1", "on": True}
    return out


def roles(cfg):
    """Роль → слот провайдера (judge — критик, voice — голос и диалог).

    Слот выключен или его нет → первый включённый."""
    r = (cfg or {}).get("roles") or {}
    on = [name for name, p in providers(cfg).items() if p["on"]]
    out = {}
    for role in ("judge", "voice"):
        slot = r.get(role) or "slot1"
        out[role] = slot if slot in on or not on else on[0]
    return out


def free_judge(cfg):
    """Судит ли бесплатная модель «Провайдера 0», на любом слоте: её прогоны совпадают дословно, хватает одного (D-242)."""
    return bool(free_service(cfg, "judge"))


def free_service(cfg, role):
    """Сервис бесплатных моделей, если роль отдана его модели, на любом слоте; иначе {}."""
    p = providers(cfg).get(roles(cfg)[role]) or {}
    model, url = (cfg.get("models") or {}).get(role), (p.get("base_url") or "").rstrip("/")
    return next((s for s in free_services().values() if model in s[role] and url == s["base_url"].rstrip("/")), {})


def provider_for(cfg, role="judge"):
    """Готовый клиент LLM для роли: слот роли → адаптер по kind."""
    pv = providers(cfg)
    slot = roles(cfg).get(role) or "slot1"
    if slot not in pv:
        slot = next(iter(pv), "slot1")
    p = pv.get(slot) or {}
    prm = (cfg or {}).get("params", {}) or {}
    url, key = p.get("base_url"), load_key(cfg, p.get("key_name") or slot)
    if slot == FREE:
        if not key:
            raise prov.ProviderError(f"Нужен бесплатный ключ {p['label']}: [открой|откройте] настройки → "
                                     "«Модели и провайдеры» → «Провайдер 0».")
    client = prov.make_provider(p.get("kind"), url, key,
                                timeout=max(prm.get("llm_timeout", 90), p.get("timeout", 0)),
                                retries=prm.get("llm_retries", 1))
    client.request_max = free_service(cfg, role if role == "judge" else "voice").get("request_max")
    return client


DEFAULT_USER = {"name": "Даша", "gender": "f", "pet_names_on": True,
                "pet_names": ["Даш", "Дашенька", "Дашуля"], "pet_names_for": "Даша"}


def load_user(cfg):
    """Обращение к автору: {name, gender (m|f|n), formal (на «вы»), pet_names_on, pet_names, pet_names_for}.

    Нет секции [user] → DEFAULT_USER; пустое имя в файле — осознанное «без имени».
    `pet_names_for` — имя, для которого составлен список (сменилось имя — нужен новый).
    """
    u = (cfg or {}).get("user") or DEFAULT_USER
    pets = u.get("pet_names")
    return {"name": str(u.get("name", DEFAULT_USER["name"]) or "").strip(),
            "gender": str(u.get("gender", DEFAULT_USER["gender"]) or "").strip().lower(),
            "formal": bool(u.get("formal", False)),
            "pet_names_on": bool(u.get("pet_names_on", True)),
            "pet_names": [str(x).strip() for x in pets if str(x).strip()]
                         if isinstance(pets, list) else [],
            "pet_names_for": str(u.get("pet_names_for") or "").strip()}


def _toml(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    return f'"{_esc(v)}"'


def _set_in_section(txt, section, values):
    """Заменить/добавить ключи ТОЛЬКО внутри [section]; остальной текст и комментарии целы."""
    m = re.search(rf"(?m)^\[{re.escape(section)}\][^\n]*$", txt)
    if not m:
        body = "".join(f"{k} = {_toml(v)}\n" for k, v in values.items())
        return txt.rstrip("\n") + f"\n\n[{section}]\n{body}"
    nxt = re.search(r"(?m)^(?:\[|# ===)", txt[m.end():])
    end = m.end() + nxt.start() if nxt else len(txt)
    head, sec, tail = txt[:m.end()], txt[m.end():end], txt[end:]
    val = r'(?:"(?:[^"\\\n]|\\.)*"|\[(?:"(?:[^"\\]|\\.)*"|[^\]"])*\]|[^\s#]+)'
    for k, v in values.items():
        line = _toml(v)
        sec, n = re.subn(rf"(?m)^([ \t]*{re.escape(k)}[ \t]*=[ \t]*){val}",
                         lambda g, r=line: g.group(1) + r, sec, count=1)
        if not n:
            body = sec.rstrip("\n")
            sec = body + f"\n{k} = {line}" + (sec[len(body):] or "\n")
    return head + sec + tail


def save_user(cfg, name="", gender="", pet_names_on=None, pet_names=None,
              pet_names_for=None, formal=None, path=None):
    """Записать [user] в user.toml (создать при отсутствии). Поля обращений со значением None не трогаем."""
    p = Path(path) if path else USER_FILE
    values = {"name": str(name or ""), "gender": str(gender or "")}
    for k, v in (("pet_names_on", pet_names_on), ("pet_names", pet_names),
                 ("pet_names_for", pet_names_for), ("formal", formal)):
        if v is not None:
            values[k] = v
    txt = p.read_text(encoding="utf-8") if p.exists() else \
        "# Как критик обращается к автору (в .gitignore). Правка: «Как к тебе обращаться».\n"
    p.write_text(_set_in_section(txt, "user", values),
                 encoding="utf-8")
    return p


def provider_conf(cfg):
    p = cfg.get("provider", {})
    return {
        "name": p.get("name", ""),
        "base_url": p.get("base_url", ""),
        "models": cfg.get("models", {}),
        "params": cfg.get("params", {}),
        "output": cfg.get("output", {}),
        "language": cfg.get("app", {}).get("language", "ru"),
    }


def secrets_path(cfg=None):
    """Путь к файлу секретов: [secrets].path (относительно корня) или ./secrets.toml."""
    cfg = cfg if cfg is not None else load_config()
    rel = (cfg.get("secrets", {}) or {}).get("path") or "secrets.toml"
    p = Path(rel)
    return p if p.is_absolute() else ROOT / p


def save_base_url(url, path=None):
    """Записать base_url в config.toml (аккуратно, без перезаписи остального текста)."""
    p = Path(path) if path else ROOT / "config.toml"
    txt = p.read_text(encoding="utf-8")
    new, n = re.subn(r'(?m)^(\s*base_url\s*=\s*")[^"]*(")',
                     lambda m: m.group(1) + str(url).replace('"', '\\"') + m.group(2), txt, count=1)
    if n == 0:
        raise ValueError("base_url не найден в config.toml")
    p.write_text(new, encoding="utf-8")
    return p


def save_api_key(key, cfg=None):
    """Записать api_key в файл секретов (создать при отсутствии). Возвращает путь."""
    p = secrets_path(cfg)
    val = str(key).replace("\\", "\\\\").replace('"', '\\"')
    if p.exists():
        txt = p.read_text(encoding="utf-8")
        new, n = re.subn(r'(?m)^(\s*api_key\s*=\s*")[^"]*(")',
                         lambda m: m.group(1) + val + m.group(2), txt, count=1)
        if n == 0:
            new = txt.rstrip("\n") + f'\napi_key = "{val}"\n'
        p.write_text(new, encoding="utf-8")
    else:
        p.write_text('# Секреты Writing Critic (в .gitignore)\napi_key = "%s"\n' % val, encoding="utf-8")
    return p


def _esc(v):
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


def save_key(cfg, name, key, path=None):
    """Записать ключ слота в secrets.toml в секцию [keys] (создать при отсутствии)."""
    p = Path(path) if path else secrets_path(cfg)
    val = _esc(key)
    name_re = re.escape(str(name))
    txt = p.read_text(encoding="utf-8") if p.exists() else \
        "# Секреты Writing Critic (в .gitignore)\n"
    if re.search(rf"(?m)^\s*{name_re}\s*=", txt):
        new = re.sub(rf'(?m)^(\s*{name_re}\s*=\s*")[^"]*(")',
                     lambda m: m.group(1) + val + m.group(2), txt, count=1)
    elif re.search(r"(?m)^\[keys\]\s*$", txt):
        new = re.sub(r"(?m)^(\[keys\]\s*)$",
                     lambda m: m.group(1) + f'\n{name} = "{val}"', txt, count=1)
    else:
        new = txt.rstrip("\n") + f'\n\n[keys]\n{name} = "{val}"\n'
    p.write_text(new, encoding="utf-8")
    return p


def _render_providers_block(providers, roles):
    lines = ["# === providers (правятся в окне «Модели и провайдеры»; D-195) ==="]
    for name, d in providers.items():
        lines.append(f"[providers.{name}]")
        if not d.get("on", True):
            lines.append("on = false")
        if name == FREE:
            lines.append(f'service = "{_esc(d.get("service", ""))}"')
        else:
            lines.append(f'label = "{_esc(d.get("label", ""))}"')
            lines.append(f'kind = "{_esc(d.get("kind", "openai"))}"')
            lines.append(f'base_url = "{_esc(d.get("base_url", ""))}"')
            if d.get("key_name"):
                lines.append(f'key = "{_esc(d["key_name"])}"')
        lines += [f"{k} = {_toml(v)}" for k, v in _used(d).items()]
        lines.append("")
    lines.append("[roles]")
    lines.append(f'judge = "{_esc(roles.get("judge", "slot1"))}"')
    lines.append(f'voice = "{_esc(roles.get("voice", "slot1"))}"')
    lines.append("# === /providers ===")
    return "\n".join(lines)


def save_providers(providers, roles, path=None):
    """Перезаписать блок провайдеров и ролей в config.toml (между маркерами)."""
    p = Path(path) if path else ROOT / "config.toml"
    txt = p.read_text(encoding="utf-8")
    block = _render_providers_block(providers, roles)
    if "# === providers" in txt and "# === /providers ===" in txt:
        new = re.sub(r"(?s)# === providers.*?# === /providers ===",
                     lambda m: block, txt)
    else:
        new = txt.rstrip("\n") + "\n\n" + block + "\n"
    p.write_text(new, encoding="utf-8")
    return p


def save_runs(cfg, lo, hi, path=None):
    """Запомнить, сколько прогонов судьи выбрано в окне (D-251)."""
    p = Path(path) if path else ROOT / "config.toml"
    p.write_text(_set_in_section(p.read_text(encoding="utf-8"), "params", {"n_runs_min": lo, "n_runs_max": hi}),
                 encoding="utf-8")
    cfg["params"].update(n_runs_min=lo, n_runs_max=hi)


def save_models(cfg, judge=None, voice=None, path=None):
    """Записать id моделей ролей в [models] config.toml (аккуратным regex, без перезаписи)."""
    p = Path(path) if path else ROOT / "config.toml"
    txt = p.read_text(encoding="utf-8")
    for key, val in (("judge", judge), ("voice", voice)):
        if not val:
            continue
        new, n = re.subn(rf'(?m)^(\s*{key}\s*=\s*")[^"]*(")',
                         lambda m, v=val: m.group(1) + _esc(v) + m.group(2), txt, count=1)
        txt = new if n else txt.rstrip("\n") + f'\n{key} = "{_esc(val)}"\n'
    p.write_text(txt, encoding="utf-8")
    return p
