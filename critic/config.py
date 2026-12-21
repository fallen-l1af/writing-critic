# -*- coding: utf-8 -*-
"""Загрузка конфигурации и секретов (DECISIONS D-18/D-34)."""

import os
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_config(path=None):
    p = Path(path) if path else ROOT / "config.toml"
    with open(p, "rb") as f:
        return tomllib.load(f)


def _read_key(path):
    try:
        with open(path, "rb") as f:
            return (tomllib.load(f).get("api_key") or "").strip()
    except Exception:
        return ""


def load_api_key(cfg):
    """Порядок: config [secrets].path → env WC_SECRETS → env REQUESTY_API_KEY."""
    rel = (cfg.get("secrets", {}) or {}).get("path")
    if rel:
        p = Path(rel)
        if not p.is_absolute():
            p = ROOT / p
        key = _read_key(p)
        if key:
            return key
    env_path = os.environ.get("WC_SECRETS")
    if env_path:
        key = _read_key(env_path)
        if key:
            return key
    return os.environ.get("REQUESTY_API_KEY", "").strip()


def provider_conf(cfg):
    p = cfg.get("provider", {})
    return {
        "name": p.get("name", ""),
        "base_url": p.get("base_url", ""),
        "models": cfg.get("models", {}),
        "params": cfg.get("params", {}),
        "persona": cfg.get("persona", {}),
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
