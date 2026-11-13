# Решение 001: зависимости проекта — один список, свежие версии, установка одной командой

Работа: поставить всё, что нужно проекту, одной командой на Mac, без уязвимых версий и без лишнего.
Вердикт: взять и подогнать
Выбрано: `pyproject.toml` + `uv` (Python 3.13); унаследованные пакеты в свежих версиях: python-dotenv ≥1.2.4, openai ≥3.50, tiktoken, tinydb 3.x (tinymongo 1.3.1 требует <4), tinymongo, proglog, yt-dlp ≥2026.10.26, whisper-timestamped, pillow ≥13 (moviepy 2.2.1 объявляет pillow<12 — снято `override-dependencies`, работа проверена `tests/test_offline_render.py` и кадром), moviepy ≥2.2.1, edge-tts; явно записаны пакеты, которые код использует, но раньше получал через gradio: pandas, requests ≥2.34.2, pyyaml; для теста — pytest ≥9.2. Итог: 0 уязвимостей в 69 установленных пакетах (OSV querybatch, 2026-11-13)
Покрывает: pypi:python-dotenv, pypi:openai, pypi:tiktoken, pypi:tinydb, pypi:tinymongo, pypi:proglog, pypi:yt-dlp, pypi:whisper-timestamped, pypi:pillow, pypi:moviepy, pypi:edge-tts, pypi:pandas, pypi:requests, pypi:pyyaml, pypi:pytest, pyproject.toml
Проверено: 2026-11-13
Убираем: requirements.txt, setup.py; пакеты gradio, gradio-client, httpx (закреплён ради старого openai), protobuf, questionary, progress (в коде не используются); torch и torchaudio как явные (остаются через whisper-timestamped до вехи 2)
Цена: 0 денег; ≈0,5 захода внутри вехи 1

## Что смотрел

| Вариант | Версия и дата выпуска | Берём? Почему | Источник |
|---|---|---|---|
| `requirements.txt` + pip, Python 3.10 (как у автора) | Python 3.10 без поддержки с 2026-10-01 | нет: 3.10 без поддержки, закреплены уязвимые версии | https://endoflife.date/python, `fresh.py` 2026-11-13 |
| `pyproject.toml` + uv, Python 3.13 | uv стоит у пользователя, Python 3.13.7 | да: один список, lock-файл, одна команда `uv run` | проба на этом Mac |
| форк dikedigital: старый список + `setuptools<81` | коммит 2026-08-21 | нет как база: оставляет уязвимые gradio, pillow, protobuf | https://github.com/dikedigital/ShortGPT |

## Чужие грабли

| На чём обожглись другие | Что делаем мы | Источник |
|---|---|---|
| Pillow до 13.0 включительно 12.x — открытые уязвимости, а moviepy 2.2.1 держит pillow<12 | ставим pillow 13 поверх ограничения, проверяем тестом рендера | https://osv.dev/list?ecosystem=PyPI&q=pillow |
| `pkg_resources` убран из свежего setuptools — ShortGPT падает при старте | заменяем на `importlib.metadata` | ShortGPT `shortGPT/utils/requirements.py:64`; форк dikedigital |
| gradio 5.12 + gradio_client: `argument of type 'bool' is not iterable` | gradio удаляем вместе с интерфейсом | https://github.com/RayVentura/ShortGPT/issues/161 |
| на macOS установка висит больше 1000 с | uv вместо pip; torch уйдёт на вехе 2 | https://github.com/RayVentura/ShortGPT/issues/149 |

## Как это устроено у других

Ревизия (`docs/revive/01-revision.md`, разведчик, 2026-11-13) проверила каждую из этих зависимостей: живы, в порядке или требуют подъёма версии. Новых по смыслу пакетов нет: pandas, requests, pyyaml код уже импортирует (`shortGPT/config/asset_db.py`, `api_utils/*.py`, `gpt/gpt_utils.py`).
