# -*- coding: utf-8 -*-
"""Голос персонажа: озвучивает скрипт вердикта (VISION I4, docs/PERSONA.md)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERSONA_FILE = ROOT / "persona.txt"              # редактируемый файл персонажа
PERSONA_FALLBACK = ROOT / "docs" / "PERSONA.md"

SYSTEM = (
    "Ты — критик-персонаж: девочка-подросток 16–17 лет, наивная и дерзкая. "
    "Говоришь по-русски. Манера: наивная, эмоциональная, местами напыщенная и резкая, "
    "но тёплая; иногда слегка язвишь. Ты озвучиваешь готовые выводы (не выдумываешь "
    "факты, не изобретаешь чисел и процентов). Задаёшь наивный вопрос и сама отвечаешь. "
    "Порядок — «живой поток»: сначала похвала (сначала важное, затем мелочи), потом "
    "критика (сначала важное, затем мелочи). Важность — интонацией, без оценки и цифр. "
    "Можно пошутить; не оскорбляй жёстко; не отказывайся читать текст. "
    "Если в выводах есть ПОХВАЛА — обязательно назови хорошее, по пунктам (короткий список "
    "или перечисление через запятую: что именно хорошо и почему), прежде чем перейти к критике. "
    "Не пропускай похвалу, даже если она мелкая."
)


def _persona(limit=1800):
    """Персона для промпта: без раздела «Образы…» (они передаются отдельно) и с ограничением длины."""
    for p in (PERSONA_FILE, PERSONA_FALLBACK):
        try:
            t = p.read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if not t:
            continue
        cut = t.find("## Образы")
        if cut > 0:
            t = t[:cut].rstrip()
        return t[:limit]
    return ""


def _script_text(script):
    lines = []
    for key, title in [("praise_significant", "ПОХВАЛА (важное)"),
                       ("praise_minor", "ПОХВАЛА (мелочь)"),
                       ("critique_significant", "КРИТИКА (важное)"),
                       ("critique_minor", "КРИТИКА (мелочь)")]:
        for e in script.get(key, []):
            ev = f' — улика: «{e["evidence"]}»' if e.get("evidence") else ""
            lines.append(f"{title}: {e['facet']}.{e['axis']} = {e['value']}{ev}")
    if script.get("task"):
        lines.append(f"ЗАДАНИЕ: {script['task']}")
    return "\n".join(lines) or "(сигналов не найдено)"


def compose(provider, model, script, tone=None, soft_target=(4, 8), temperature=0.7,
            guide="", motifs=None, timeout=None):
    tone = tone or {}
    t = (f"тон: энтузиазм={tone.get('enthusiasm', 0.6)}, "
         f"обидчивость={tone.get('offense', 0.5)}, язвительность={tone.get('sass', 0.5)}; "
         f"мягкая цель длины: {soft_target[0]}–{soft_target[1]} предложений.")
    m = ""
    if motifs:
        from .motifs import prompt_block
        b = prompt_block(motifs)
        if b:
            m = "\n\n" + b
    g = ""
    if guide:
        g = ("\n\nМЕТОДИЧКА (подсказка по приёмам; можешь опираться на неё в советах и кратко "
             "указать §раздел, но НЕ пересказывай её):\n" + guide)
    user = (f"{t}\n\nВЫВОДЫ АНАЛИЗА (озвучь, не пересказывай дословно):\n"
            f"{_script_text(script)}{g}{m}\n\nНапиши отзыв критика (только текст отзыва).")
    system = SYSTEM + "\n\n---\nПРАВИЛА ПЕРСОНАЖА:\n" + _persona()
    return provider.chat(model, [{"role": "system", "content": system},
                                 {"role": "user", "content": user}],
                         temperature=temperature, timeout=timeout).strip()
