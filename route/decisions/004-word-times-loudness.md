# Решение 004: слова озвучки по времени без torch и громкость голоса

Работа: знать начало и конец каждого слова русской озвучки (для субтитров) локально на Mac Apple Silicon, без PyTorch; выровнять громкость озвучки до громкости готовых роликов.
Вердикт: взять и подогнать
Выбрано: mlx-whisper 0.4.3 + модель `mlx-community/whisper-large-v3-turbo` (≈1,6 ГБ, один раз), `word_timestamps=True`, `language="ru"`, без подсказки текстом (иначе сверка на слух ничего не доказывает); текст субтитров берётся из сценария, распознавание даёт только время слов; torch выключен из установки `[tool.uv] exclude-dependencies = ["torch"]`. Громкость — ffmpeg `loudnorm` в два прохода (замер, затем `linear=true`), цель −14 LUFS, пик −1,5 dBTP
Покрывает: pypi:mlx-whisper, pypi:mlx, shortGPT/audio/audio_utils.py, shortGPT/editing_utils/captions.py, pyproject.toml
Проверено: 2026-11-13
Убираем: whisper-timestamped, torch, torchaudio (и всё, что тянули только они); шаг «ускорить звук» в движке ролика, который ничего не делал, становится шагом громкости
Цена: 0 денег; ≈1 заход. Первое скачивание модели ≈1,6 ГБ

## Что смотрел

| Вариант | Версия и дата выпуска | Берём? Почему | Источник |
|---|---|---|---|
| whisper-timestamped (сейчас) | тянет torch + torchaudio | нет: тяжёлая установка (жалоба #149), torch не нужен на Mac | `docs/revive/01-revision.md` |
| mlx-whisper | 0.4.3, 2025-08-29 | да: распознаёт на Metal, слова через DTW (`timing.py`) без torch. torch объявлен в зависимостях безусловно, нужен только конвертеру `torch_whisper.py` — исключаем. Проба 2026-11-13: без torch ставится и импортируется, озвучка 20 с распознана за 8,8 с, 48 слов с временем, текст совпал | https://pypi.org/pypi/mlx-whisper/json, проба в отдельной папке |
| mlx (ядро) | 0.32.4, 2026-10-14, колёса cp313 arm64 | да | https://pypi.org/pypi/mlx/json |
| время слов из ответа ElevenLabs (`/with-timestamps`) | — | нет пока: не работает для edge-tts, а распознавание нужно и для проверки ролика на слух | videogen `tools/voice.py` |
| ctc-forced-aligner | 1.0.2, 2025-02-09 | запас, если mlx-whisper ошибается на словах | https://pypi.org/pypi/ctc-forced-aligner/json |
| whisper.cpp | 1.9.5, 2026-10-06 | нет: внешняя программа, свой формат | https://github.com/ggml-org/whisper.cpp/releases |

## Чужие грабли

| На чём обожглись другие | Что делаем мы | Источник |
|---|---|---|
| Whisper с временем слов галлюцинирует и путает слова | текст известен: сверяем распознанное со сценарием, совпадение ниже 90 % — предупреждение в выводе | https://github.com/openai/whisper/pull/869 |
| `uv add mlx-whisper` возвращает torch | `exclude-dependencies`, тест на отсутствие torch | проба 2026-11-13 |
| однопроходный loudnorm меняет громкость по ходу фразы; внутри поднимает частоту до 192 кГц | два прохода с `linear=true`, частоту возвращаем `-ar` | https://ffmpeg.org/ffmpeg-filters.html#loudnorm |

## Как это устроено у других

videogen (только чтение): время слов берёт из ответа ElevenLabs, mlx-whisper — только для проверки готового звука; громкость голоса — `loudnorm=I=-21.5:TP=-2:LRA=7` (`tools/voice.py:105`). Готовые ролики videogen меряются −13,4 и −18,3 LUFS, наш ролик вехи 1 — −25,3 LUFS (ffmpeg ebur128, 2026-11-13). Цель −14 LUFS — громкость, к которой YouTube приводит ролики; так голос не тише, чем у videogen.
