#!/usr/bin/env sh
# Запуск окна Writing Critic.
# Запускайте НЕ из терминала VS Code (он в Flatpak-песочнице без tkinter),
# а из обычного терминала хоста (Konsole):
#
#     sh "/home/deck/Documents/Python_scripts/Wrighting critic/run.sh"

cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Нет .venv. Создайте окружение:" >&2
    echo "  python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt" >&2
    exit 1
fi

exec ./.venv/bin/python ui/app.py "$@"
