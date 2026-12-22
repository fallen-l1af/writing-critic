# Writing Critic

![Окно «Чат с критиком»](screenshots/critic.png)

![Методичка](screenshots/guide.png)

![Лист эмоций cartoonish_2_render: 8 пресетов × 2 ряда (открытые глаза / моргание)](ui/sheets/rendered/cartoonish_2_render.png)

**Игра-критик:** вы даёте рассказ — получаете короткий отзыв от вымышленного персонажа
(девочка-подросток, наивная и весёлая, но по делу). Требование — **постоянство**: один и
тот же текст даёт очень похожую реакцию.

## Что это

- **Единое окно:** чат с критиком + лицо персонажа + настройки (кнопка **«Персонаж: внешность
  и характер»** открывает `persona.txt` для правки). Текст переписки можно выделять и копировать (`Ctrl+C`, `Ctrl+A`, правый клик → «Копировать»/«Выделить всё»).
  Длинные сообщения пользователя свёрнуты по умолчанию — кнопка «Развернуть ▾/Свернуть ▴» снизу-справа.
  Кнопки **«Поболтать»** (диалог лёгкой моделью), **«Разобрать рассказ»** (полный разбор:
  тяжёлый судья → вердикт → отзыв голосом персонажа), **«Новый чат»**, **«Методичка»**.
- **Разбор** опирается на базу знаний: концепции, меню ярлыков, рубрика и корпус
  PD-эталонов с размеченными примерами (few-shot).
- **Методичка** (`docs/WRITING_GUIDE.md`) — объясняющий справочник по драматургии и
  редактуре: «что это → зачем → как применять → пример → контрпример», с примерами и
  контрпримерами из корпуса.
- **Листы эмоций:** рендеры/кастомные PNG, 8 пресетов (в т.ч. «озорство»), моргание;
  два независимых размера текста (интерфейс и методичка).
- **Стикерпак Telegram** из листа `cartoonish_2` (16 PNG) — `ui/stickers/cartoonish_2/`;
  добавить: <https://t.me/addstickers/Writing_critic>.

## Быстрый старт

```sh
# окружение
python -m venv .venv && . .venv/bin/activate
pip install pillow

# локальный анализ (без LLM)
python -m critic <файл>

# полный отзыв через LLM (ключ в secrets.toml; см. secrets.toml.example)
python -m critic <файл> --llm

# окно-приложение (нужен tkinter: python3-tk)
python ui/app.py        # или: sh run.sh
```

## Документация

- [docs/README.md](docs/README.md) — карта проекта и состояние.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — компоненты и поток данных.
- [docs/WRITING_GUIDE.md](docs/WRITING_GUIDE.md) — методичка.
- [docs/EMOTIONS.md](docs/EMOTIONS.md), [docs/PERSONA.md](docs/PERSONA.md) — эмоции и персонаж.
- [docs/STICKERS.md](docs/STICKERS.md) — стикерпак для Telegram.
- [docs/DECISIONS.md](docs/DECISIONS.md), [docs/JOURNAL.md](docs/JOURNAL.md) — решения и хронология.

## Лицензии и данные

Секреты (`secrets.toml`) и не-PD материалы (`concepts/fixtures/sources/local/`,
`concepts/examples_local.txt`) в репозиторий не попадают (см. `.gitignore`).
Тексты корпуса — public domain (или PD-переводы); шрифт подписи — Neucha (OFL).
