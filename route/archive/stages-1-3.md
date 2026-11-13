# Архив: этапы 1–3 (перенесено из ROUTE.md 2026-11-13)

## Факты приёма и ревизии

| Факт | Источник | Дата |
|---|---|---|
| Последний коммит автора — 2025-02-10 («add Gemini API key support»), 298 коммитов, ветка по умолчанию `stable` | `git log` | 2026-11-13 |
| Официальный запуск — Docker (Python 3.10, ffmpeg) или Colab; веб-интерфейс Gradio на порту 31415 | `README.md`, `installation-notes.md` | 2026-11-13 |
| Docker на Mac установлен, но не запущен — запуск через Docker не прошёл | проба | 2026-11-13 |
| Без Docker на Python 3.10 зависимости ставятся (`uv pip install -r requirements.txt`, torch и whisper в том числе) | проба | 2026-11-13 |
| **Запуск как есть падает** до открытия интерфейса: `runShortGPT.py` → проверка версий → `import pkg_resources` → `ModuleNotFoundError` (`shortGPT/utils/requirements.py:64`); устаревший способ, в свежем окружении его нет | проба | 2026-11-13 |
| Уязвимости в объявленных версиях: gradio 19, pillow 85, yt-dlp 11, protobuf 4, postcss (docs) 5; замечания у 26 из 34 зависимостей | `fresh.py --project` | 2026-11-13 |
| Живые копии: dikedigital (+4, ближе всех к запуску), imzodev (+3), ogungbadeshalom (+9) — подробности в ревизии | `gh api compare` | 2026-11-13 |

## Журнал

- 2026-11-13 — старт в режиме «Оживление». Копия ShortGPT в `~/Downloads/shortgpt`, ветка `revive`. Наследство зафиксировано в `route/baseline.json`. Запуск через Docker не прошёл: Docker не запущен. Без Docker зависимости встали, но запуск падает на `pkg_resources` — это точка отсчёта.
- 2026-11-13 — этап 2: ревизия разведчиком (`route/02-revision.md`), сверено 8 утверждений, одно исправлено. Итог — `docs/revive/01-revision.md`.

## Этапы

1. Приём — готово (коммит df3cbbf). 2. Ревизия — готово (b27aa87). 3. Решение — утверждено (ff184d9).
