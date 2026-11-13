# Ревизия ShortGPT — 2026-11-13

Источник: разведчик (задание и выжимка — `route/02-revision.md`), сверено главным агентом (ниже). Версии — PyPI и `fresh.py` на 2026-11-13. Заходы — оценка, не замер.

| Работа | Чем сделано сейчас | Чем делают сегодня | Вердикт | Заходов |
|---|---|---|---|---|
| Запуск | `shortGPT/utils/requirements.py:64` — `import pkg_resources`, падает | `importlib.metadata` из стандартной библиотеки; форк dikedigital закрепил `setuptools<81` | подогнать | 1 |
| Интерфейс | Gradio 5.12 (19 уязвимостей), `gui/`, 1 060 строк | для «одной командой» достаточно командной строки | заменить на CLI, `gui/` удалить | 2 |
| Сценарий | `shortGPT/gpt/gpt_utils.py`, openai 1.37 + Gemini 2.0 flash-lite preview | openai 3.50 / google-genai 3.3; правила сценария — `videogen/formats/darwin.yaml:32` | подогнать | 2 |
| Голос | edge-tts 7.3.1 (`audio/edge_voice_module.py`) | в порядке; форк ogungbadeshalom чинит тихий файл 0 байт при 403 | оставить + взять фикс | 1 |
| Слова по времени | whisper-timestamped + torch (`audio/audio_utils.py:72`) | mlx-whisper 0.4.3 на Apple Silicon (как в videogen) | заменить, torch убрать | 1–2 |
| Реальные кадры | нет: Pexels-сток (`api_utils/pexels_api.py`) и картинки | готового пакета нет; в videogen — yt-dlp ≤720p + ffmpeg + банк (`.claude/agents/footage*.md`) | писать своё по образцу videogen | 4–6 |
| Нарезка по смыслу | нет: кадр по таймингу (`engine/content_short_engine.py:78`) | scenedetect 0.7.3 + `planner_rules` (`darwin.yaml:197`) | подогнать (перенос) | 3 |
| Фон и музыка с YouTube | yt-dlp 2025.1.12 (11 уязвимостей), жалоба #166 | yt-dlp 2026.10.26 | поднять версию | 1 |
| Монтаж | moviepy 2.1.2 + JSON-шаги (`editing_framework/`, 511 строк) | moviepy 2.2.1 | подогнать | 2 |
| Хранилище | tinydb / tinymongo (`shortGPT/database/`) | в порядке, одному хватает | оставить | 0 |
| Прочие зависимости | pillow 10.4 (85 уязвимостей), protobuf 3.20.3 (4) | pillow 13.0, protobuf 7.36; совместимость не проверена | заменить | 1 |
| Метаданные YouTube (шаг 12) | `content_short_engine.py:156`, зависает (#154) | выкладки нет | удалить | 0 |
| Документация-сайт | `docs/`, docusaurus 2.4, заброшенные file-loader/url-loader | не нужна одному | удалить | 0 |

**Итого по вердиктам:** ≈19–23 захода на всё. Главная работа — реальные кадры и нарезка (7–9 заходов).

**Переписывание (отдельная развилка, не совет).** Разведчик предлагает альтернативу: не оживлять ShortGPT, а в videogen заменить цепочку агентов скриптом с вызовом модели по API — ≈8–12 заходов (оценка разведчика, не проверена). Это уже доработка videogen, а не оживление; videogen в этой работе только читается.

## Живые копии (сверено с `RayVentura:stable`, у всех 0 звёзд)

- **dikedigital** (+4, 2026-08-21) — OpenRouter вместо Gemini/openai, не падает без ключа ElevenLabs, `setuptools<81`, `pydantic<2.11`. Ближе всех к «запускается».
- **imzodev** (+3) — патч ошибки gradio `bool is not iterable`, cookies для YouTube.
- **ogungbadeshalom** (+9, 2026-10-10) — faster-whisper, починенный edge-tts. Источник заплат.
- Warrrrrr, CloudsDocker — по мелочи. Лицензия MIT у всех копий — берём с указанием автора.

## Что из videogen переносится (только чтение)

- правила сценария: `formats/darwin.yaml` `script_rules`, `.claude/agents/script.md` → промпт сценария;
- правила нарезки: `darwin.yaml` `planner_rules`, `.claude/agents/planner.md` → новый шаг нарезки;
- поиск и нарезка кадров: `.claude/agents/footage*.md` → скрипт вместо Pexels;
- слова по времени: `src/videogen/adapters/whisper_worker.py` → вместо whisper-timestamped.
- Открытый вопрос: в videogen кадр выбирает модель по описанию. В быстром скрипте это тоже вызов модели; цена не оценена.

## Сверка главным агентом (закон 5)

Совпало: `requirements.py:64`; `content_short_engine.py:78` и `:156`; `audio_utils.py:72` (whisper-timestamped); `editing_framework/` 511 строк; `pexels_api.py` 51 строка; форк dikedigital +4/−0 с `setuptools<81`, `pydantic<2.11`; версии mlx-whisper 0.4.3, faster-whisper 1.2.1, scenedetect 0.7.3 (PyPI). **Не совпало:** `gui/` — 1 060 строк, а не 1 783 (исправлено). Не проверено: работа на Python 3.10 до конца сценария, совместимость protobuf 7.
