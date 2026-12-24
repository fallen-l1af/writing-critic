# TAGS — справочник по тегам

> Генерируется `tools/gen_tags_doc.py` из `concepts/concepts.txt` (tag_dictionary).
> Смыслы осей и малых перечислений задаются в генераторе; значения — из словаря.
> Не редактировать вручную. Правила ведения — `docs/CONVENTIONS.md` §2.

## Оси тегов

| ось | назначение |
|---|---|
| `facet` | Что именно проверяем (грань анализа). Основная ось отбора. |
| `kind` | Природа концепции. |
| `family` | Родственная группа (против двойного счёта). |
| `scale` | Масштаб формы, к которой применима концепция. |
| `genre` | Жанр или `universal`. |
| `fit` | Пригодность концепции. |
| `detect` | Способ выявления. |
| `transfer` | Переносимость между масштабами/жанрами. |
| `evidence` | Обязательность улики-цитаты. |
| `origin` | Происхождение знания. |
| `example_need` | Нужда в примере-иллюстрации (few-shot судьи). |
| `counterexample_need` | Нужда в контрпримере (граница понятия). |
| `example_count` |  |

## `facet`

- `character-appeal` — Персонажи
- `immersion` — Погружение
- `tension-rhythm` — 
- `architecture` — Структура
- `arc` — Арка героя
- `theme` — Тема
- `dialogue` — Диалог
- `prose` — Стиль/проза
- `ending` — Финал
- `hook` — Завязка
- `genre-contract` — Жанр
- `repetition` — Повторы
- `continuity` — Консистентность
- `economy` — Экономика
- `branching` — Развилки
- `humor` — Юмор
- `narration` — Повествование
- `pacing` — Темп
- `worldbuilding` — Мир
- `tone` — Тон
- `imagery` — Образы
- `audience` — Аудитория

## `kind`

- `model` — blueprint хорошей структуры
- `technique` — конкретный приём
- `principle` — правило-эвристика
- `diagnostic` — детектор дефекта
- `taxonomy` — классификация/различение

## `family`

Значения: `freytag`, `three-act`, `five-act`, `save-the-cat`, `story-circle`, `hero-journey`, `truby-steps`, `kishotenketsu`, `mice`, `story-spine`, `story-promise`, `iceberg`, `in-medias-res`, `scene-sequel`, `mru`, `goal-conflict-disaster`, `yes-but`, `but-therefore`, `try-fail`, `promise-payoff`, `suspense-surprise`, `dramatic-irony`, `setup-payoff`, `ticking-clock`, `stakes`, `character-arc`, `lie-truth`, `want-need`, `gmc`, `wound-ghost`, `round-flat`, `archetypes`, `likeability`, `agency`, `competence`, `controlling-idea`, `moral-argument`, `four-corner`, `premise`, `theme-stated`, `thematic-question`, `subtext`, `dialogue-beats`, `talking-heads`, `exposition-dialogue`, `earned-ending`, `twist`, `final-image`, `opening-line`, `genre-promise`, `inciting-incident`, `romance-beats`, `detective-fairplay`, `horror-dread`, `sanderson-laws`, `slice-of-life`, `show-tell`, `psychic-distance`, `filter-words`, `sentence-rhythm`, `economy-of-style`, `abstraction-ladder`, `sensory-detail`, `cliche`, `purple-prose`, `in-late-out-early`, `repetition-echo`, `crutch-words`, `continuity`, `pov-consistency`, `tense-consistency`, `scene-economy`, `cut-ten-percent`, `read-aloud`, `branching-alternatives`, `verisimilitude`, `orientation`, `white-room`, `rule-of-three`, `setup-punchline`, `callback`, `straight-man`, `comic-escalation`, `incongruity`, `satirical-target`, `exaggeration`, `deadpan`, `hamartia`, `catharsis`, `anagnorisis`, `pathos`, `meet-cute`, `slow-burn`, `grand-gesture`, `hea-contract`, `romantic-obstacle`, `dread`, `terror-horror-revulsion`, `uncanny`, `threat-rules`, `clue-placement`, `red-herring`, `reveal-sequencing`, `locked-room`, `macguffin`, `bad-guys-close-in`, `novum`, `cognitive-estrangement`, `sense-of-wonder`, `idea-extrapolation`, `secondary-world`, `chosen-one`, `escalating-obstacles`, `unreliable-narrator`, `focalization`, `nonlinear`, `frame-story`, `threshold`, `pacing`, `density`, `drag`, `infodump`, `tone-consistency`, `mood-whiplash`, `imagery-system`, `motif`, `allegory`, `conflict-type`, `antihero`, `ensemble`, `foil`, `mentor`, `cliffhanger`, `circular-ending`, `bittersweet`, `sentimentality`, `polti-36`, `propp-functions`, `booker-7`, `frye-modes`, `person`, `tense-narration`, `stream-of-consciousness`, `epistolary`, `vignette`, `postapoc`, `space-opera`, `hard-sf`, `time-travel`, `alt-history`, `gothic`, `weird`, `spy`, `heist`, `war`, `survival`, `myth`, `parable`, `melodrama`, `romcom`, `procedural`, `cozy`, `hardboiled`, `middle-grade`, `new-adult`, `slipstream`, `surreal`, `opponent`, `unity-of-effect`, `crisis-choice`, `scene-summary`, `fabula-syuzhet`, `free-indirect`, `character-voice`, `open-ending`, `authorial-voice`, `defamiliarization`, `skaz`, `chronotope`, `epiphany`, `title`, `retardation`, `narrator-irony`, `figurative`, `polyphony`

## `scale`

- `micro-fiction` — <300 слов
- `flash` — <1000
- `short` — рассказ
- `novella` — повесть
- `novel` — роман
- `feature` — полный метр
- `tv` — сериал
- `play` — пьеса
- `any` — любая форма

## `genre`

Значения: `universal`, `literary`, `fantasy`, `sf`, `mystery`, `romance`, `thriller`, `horror`, `comedy`, `slice-of-life`, `drama`, `satire`, `adventure`, `tragedy`, `crime`, `noir`, `dystopia`, `magical-realism`, `historical`, `coming-of-age`, `fable`, `western`, `urban-fantasy`, `cyberpunk`, `children`, `young-adult`, `epic`, `post-apocalyptic`, `space-opera`, `hard-sf`, `time-travel`, `alternate-history`, `gothic`, `weird`, `spy`, `heist`, `war`, `survival`, `myth`, `folk-tale`, `parable`, `melodrama`, `romcom`, `procedural`, `cozy-mystery`, `hardboiled`, `middle-grade`, `new-adult`, `slipstream`, `surreal`

## `fit`

- `core` — ядро, применять по умолчанию
- `recommended` — рекомендуется
- `optional` — по желанию
- `contraindicated` — противопоказано этой форме/жанру

## `detect`

- `local` — считает код (детерминированно)
- `llm` — судит модель
- `hybrid` — и код, и модель

## `transfer`

- `high` — хорошо переносится
- `middle` — частично
- `low` — плохо

## `evidence`

- `required` — без цитаты вердикт недействителен
- `helpful` — цитата желательна
- `none` — цитата не нужна

## `origin`

- `classical` — античность/классика
- `screenwriting` — сценарное
- `literary` — литературная теория
- `genre` — жанровая практика
- `editorial` — редакторская практика

## `example_need`

- `high` — нужен пример (абстрактно/терминологично)
- `medium` — частые пограничные случаи
- `low` — хватает пояснения
- `none` — очевидно или считается кодом

## `counterexample_need`

- `high` — есть близнец/сосед — легко спутать
- `medium` — сосед есть, но путают редко
- `low` — редко
- `none` — понятие однозначно

## `example_count`

Значения: `many`, `three`, `two`, `one`, `none`

## Правила
- Значения тегов — **только** из словаря `concepts.txt`. Новое значение →
  сначала в `tag_dictionary`, затем использовать.
- Оси `scale`/`genre` допускают список значений через запятую.
- Проверка: `tools/lint_concepts.py`.
