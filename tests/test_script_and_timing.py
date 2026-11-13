"""Veha 2: the narrator script rules, word times from mlx-whisper, the speech check and the voice level (offline)."""
import importlib.util
import json
import subprocess

import pytest

from shortGPT import cli
from shortGPT.audio import audio_utils
from shortGPT.gpt import story_script

GOOD = (
    "В девяностом году шторм в Тихом океане смыл с корабля пять контейнеров с кроссовками. "
    "Представьте себе восемьдесят тысяч пар обуви, которые просто поплыли куда глаза глядят. "
    "Хозяева махнули рукой, ведь страховка всё равно покрыла убытки до копейки. "
    "Но через год эти кроссовки начали выносить волны на пляжи Канады. "
    "Люди находили один левый ботинок и потом неделями искали к нему правый. "
    "Кстати, по всему побережью устроили настоящие обменники, как на школьной перемене. "
    "А океанологи вдруг поняли, что им бесплатно подарили огромный эксперимент. "
    "Каждая находка с датой и местом показывала, куда на самом деле течёт вода. "
    "Честно, я бы сам не придумал лучше способа нарисовать карту течений. "
    "Так что самый дорогой груз того рейса оказался вовсе не в контейнерах."
)


def test_good_script_passes_the_counted_rules():
    stats = story_script.script_stats(GOOD)
    assert 100 <= stats["words"] <= 130, stats
    assert story_script.check_script(GOOD) == []


@pytest.mark.parametrize("bad, expected", [
    (GOOD.replace("рукой, ведь", "рукой — ведь"), "тире"),
    (GOOD.replace("пять контейнеров", "5 контейнеров"), "цифр"),
    (GOOD.replace("Честно, я бы сам", "Никто бы"), "первого лица"),
    (" ".join(GOOD.split()[:60]) + ".", "слов"),
    (GOOD.replace("Кстати, по", "По"), "вставок"),
    (GOOD + " Вот так. Да. Конец. Всё.", "обрывков"),
])
def test_counted_rule_breaks_are_named(bad, expected):
    assert any(expected in p for p in story_script.check_script(bad))


def test_number_runs_count_once():
    assert story_script.count_numbers("восемьдесят тысяч пар и пять контейнеров в 1990 году") == 3
    assert story_script.count_numbers("стол стоял одна скорая") == 0


def test_write_script_rewrites_until_the_rules_pass(monkeypatch):
    answers = [json.dumps({"retelling": ["a"], "stance": "s", "script": GOOD.replace("рукой, ведь", "рукой — ведь")}),
               json.dumps({"retelling": ["a"], "stance": "Я восхищаюсь.", "script": GOOD}, ensure_ascii=False)]
    prompts = []

    def fake_llm(chat_prompt, **_kw):
        prompts.append(chat_prompt)
        return answers.pop(0)
    monkeypatch.setattr(story_script.gpt_utils, "llm_completion", fake_llm)
    result = story_script.write_script("Факты истории.", log=lambda _m: None)
    assert result["script"] == GOOD and result["problems"] == [] and result["attempts"] == 2
    assert "тире" in prompts[1]  # the rewrite request names the broken rule


def test_mlx_whisper_words_become_caption_words():
    raw = {"text": " Привет мир.", "language": "ru", "segments": [
        {"start": 0.0, "end": 1.0, "text": " Привет мир.", "words": [
            {"word": " Привет", "start": 0.0, "end": 0.4, "probability": 0.9},
            {"word": " мир.", "start": 0.4, "end": 1.0, "probability": 0.9}]}]}
    out = audio_utils.to_timed_words(raw)
    assert out["text"] == "Привет мир."
    assert out["segments"][0]["words"] == [{"text": "Привет", "start": 0.0, "end": 0.4},
                                           {"text": "мир.", "start": 0.4, "end": 1.0}]


def test_speech_match_ignores_how_numbers_are_written():
    script = "В девяностом году восемьдесят тысяч пар кроссовок уплыли в океан."
    assert audio_utils.speech_match(script, "В 90-м году 80 тысяч пар кроссовок уплыли в океан.") == 1.0
    assert audio_utils.speech_match(script, "В 90-м году пар уплыли.") < 0.9


def test_voice_is_levelled_to_the_target(tmp_path):
    quiet, out = tmp_path / "quiet.wav", tmp_path / "level.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=5",
                    "-af", "volume=-30dB", "-ar", "44100", str(quiet)], check=True)
    audio_utils.normalize_loudness(quiet, out)
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    integrated = float(log.split("Integrated loudness:")[1].split("I:")[1].split("LUFS")[0])
    assert abs(integrated - audio_utils.VOICE_LUFS) < 1.0
    rate = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(out)],
                          capture_output=True, text=True).stdout.strip()
    assert rate == "44100"  # loudnorm works at 192 kHz inside; the file keeps its rate


def test_torch_is_not_installed():
    assert importlib.util.find_spec("mlx_whisper") is not None
    assert importlib.util.find_spec("torch") is None and importlib.util.find_spec("whisper_timestamped") is None


def test_as_is_flag():
    assert cli.parse_args(["--as-is", "текст"]).as_is is True
    assert cli.parse_args(["текст"]).as_is is False


def _heard(*words):
    timed = [{"text": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(words)]
    return {"text": " ".join(words), "segments": [{"start": 0, "end": len(words) * 0.5, "text": "", "words": timed}]}


def test_captions_take_the_script_words_and_only_the_times_from_the_recogniser():
    from shortGPT.editing_utils import captions
    script = "Жуан с острова под Рио нашёл пингвина. Он даёт брать себя на руки."
    heard = _heard("Жуан", "с", "острова", "Падрио", "нашел", "пингвина.", "Он", "дает", "брать.", "брать", "себя", "на", "руки.")
    words = captions.align_to_script(heard, script)
    assert [w["text"] for w in words] == script.split()
    assert all(a["start"] <= a["end"] <= b["start"] + 1e-6 for a, b in zip(words, words[1:]))  # in order, no overlap
    caps = captions.captions_from_words(words, max_chars=15)
    texts = [t for _times, t in caps]
    assert " ".join(texts) == script  # nothing lost, nothing doubled, no «Падрио»
    assert all(len(t) <= 15 or " " not in t for t in texts)
    assert not any(t[:-1].count(".") for t in texts)  # a caption never runs over a sentence end


def test_unheard_script_words_get_the_gap_between_neighbours():
    from shortGPT.editing_utils import captions
    words = captions.align_to_script(_heard("один", "три"), "один два три")
    assert words[1]["text"] == "два" and words[0]["end"] <= words[1]["start"] <= words[1]["end"] <= words[2]["start"]


def test_word_times_stay_in_order_and_inside_the_voice():
    from shortGPT.editing_utils import captions
    heard = {"text": "", "segments": [{"start": 0, "end": 2, "text": "", "words": [
        {"text": "раз", "start": 1.0, "end": 2.0}, {"text": "два", "start": 0.5, "end": 0.9}]}]}
    words = captions.align_to_script(heard, "раз ыы два три четыре — пять.", audio_end=2.5)
    assert [w["text"] for w in words] == ["раз", "ыы", "два", "три", "четыре", "пять."]  # the lone dash is dropped
    assert all(w["start"] <= w["end"] for w in words)
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(words, words[1:]))
    assert words[-1]["end"] <= 2.5


def test_caption_breaks_after_a_closing_quote():
    from shortGPT.editing_utils import captions
    words = [{"text": t, "start": i, "end": i + 0.5} for i, t in enumerate(["Он", "сказал:", "«нет.»", "Потом", "ушёл."])]
    assert [t for _x, t in captions.captions_from_words(words, max_chars=30)] == ["Он сказал: «нет.»", "Потом ушёл."]


def test_cut_answer_is_not_paid_for_again(monkeypatch):
    from shortGPT.gpt import gpt_utils
    calls = []

    class Choice:
        finish_reason, message = "length", type("M", (), {"content": ""})()

    class Client:
        def __init__(self, **_kw):
            self.chat = type("C", (), {"completions": type("X", (), {"create": staticmethod(
                lambda **kw: calls.append(kw) or type("R", (), {"choices": [Choice()]})())})()})()
    monkeypatch.setattr(gpt_utils, "OpenAI", Client)
    monkeypatch.setattr(gpt_utils.ApiKeyManager, "get_api_key", staticmethod(lambda k: "x" if k == "OPENROUTER_API_KEY" else ""))
    with pytest.raises(gpt_utils.CutAnswerError):
        gpt_utils.llm_completion("hi")
    assert len(calls) == 1 and calls[0]["extra_body"] == {"reasoning": {"enabled": False}}
