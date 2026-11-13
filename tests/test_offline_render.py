"""Offline check: the video engine builds a vertical mp4 from a Russian script with no keys and no network.

Voice, word timing, search queries and clip search are replaced by local fakes; editing and rendering
(moviepy, pillow, fonts, ffmpeg) run for real. Runs in a temp folder so the project's .database/ and videos/
stay untouched.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
SCRIPT = "Рыбак вытащил из моря пианино. Никто не знал, откуда оно там взялось."
WORDS = SCRIPT.split()


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def fake_whisper(duration):
    step = duration / len(WORDS)
    words = [{"text": w, "start": round(i * step, 2), "end": round((i + 1) * step, 2)} for i, w in enumerate(WORDS)]
    return {"text": SCRIPT, "segments": [{"start": 0.0, "end": duration, "text": SCRIPT, "words": words}]}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    (tmp_path / "fonts").symlink_to(PROJECT / "fonts")
    monkeypatch.chdir(tmp_path)
    # Set to empty, not deleted: shortGPT.config.config calls load_dotenv() on import, which finds the project's
    # real .env and would refill deleted variables; load_dotenv never overrides variables that are already set.
    for key in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "PIXABAY_API_KEY", "ELEVENLABS_API_KEY",
                "ELEVENLABS_VOICE_ID", "ELEVENLABS_MODEL"):
        monkeypatch.setenv(key, "")
    for name in [m for m in sys.modules if m.startswith("shortGPT")]:
        monkeypatch.delitem(sys.modules, name)  # module-level databases bind to the current folder on import
    return tmp_path


def test_video_engine_renders_vertical_russian_video_offline(workdir, monkeypatch):
    duration = 4.0
    clip = workdir / "clip.mp4"
    # A horizontal stock-like source with a timecode track (Pixabay files have one; it broke moviepy once).
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30", "-t", "3", "-pix_fmt", "yuv420p",
           "-timecode", "00:00:00:00", str(clip))

    from shortGPT.audio import audio_utils
    from shortGPT.audio.voice_module import VoiceModule
    from shortGPT.config.languages import Language
    from shortGPT.engine import content_video_engine as cve
    from shortGPT.gpt import gpt_utils

    def no_network(*_a, **_k):
        raise AssertionError("the offline test must not call the LLM")
    monkeypatch.setattr(gpt_utils, "llm_completion", no_network)

    caption_fonts = []
    real_add_step = cve.EditingEngine.addEditingStep

    def spy_add_step(self, step, args={}):
        if step == cve.EditingStep.ADD_CAPTION_SHORT:
            caption_fonts.append(args.get("font"))
        return real_add_step(self, step, args)
    monkeypatch.setattr(cve.EditingEngine, "addEditingStep", spy_add_step)

    class FakeVoice(VoiceModule):
        def update_usage(self):
            return None

        def get_remaining_characters(self):
            return 10**9

        def generate_voice(self, text, outputfile):
            assert text == SCRIPT  # a script already in Russian is not sent for translation
            ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", str(outputfile))
            return outputfile

    monkeypatch.setattr(audio_utils, "audioToText", lambda _path, **_kw: fake_whisper(duration))
    yf = cve.youtube_footage
    monkeypatch.setattr(yf, "plan_footage", lambda _story, phrases: {
        "queries": ["fisherman piano sea"], "phrases": [{"see": "piano", "stock": "piano"} for _p in phrases]})
    # Phrase 1 gets a "YouTube" moment from a local horizontal file, phrase 2 falls back to the stock clip.
    source = {"letter": "A", "id": "local", "title": "fake", "path": str(clip), "width": 1920, "height": 1080,
              "duration": 3.0, "times": [1], "sheet": ""}
    monkeypatch.setattr(yf, "find_sources", lambda *_a, **_k: [source])
    monkeypatch.setattr(yf, "pick_moments", lambda _s, phrases, _p, model=None:
                        [{"letter": "A", "t": 1, "x": 0.3, "top": 0.1, "bottom": 0.0, "frame": "full"}] + [None] * (len(phrases) - 1))
    monkeypatch.setattr(cve, "getBestVideo", lambda *_a, **_k: str(clip))

    engine = cve.ContentVideoEngine(voiceModule=FakeVoice(), script=SCRIPT, isVerticalFormat=True,
                                    language=Language.RUSSIAN, script_in_target_language=True)
    steps = [step for step, _message in engine.makeContent()]

    assert steps == list(range(1, engine.get_total_steps() + 1))
    out = Path(engine.get_video_output_path())
    assert out.parent.name == "videos" and out.exists()
    info = ffprobe(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    assert abs(float(info["format"]["duration"]) - duration) < 0.5
    assert caption_fonts and set(caption_fonts) == {cve.CYRILLIC_CAPTION_FONT}  # Russian captions use a Cyrillic font
    notes = out.with_suffix(".txt").read_text(encoding="utf-8")
    assert notes.startswith(SCRIPT) and "Распознано: 100%" in notes  # the script is saved next to the video
    assert "→ YouTube local с 1 с, весь экран" in notes and "→ сток Pixabay «piano»" in notes  # where every clip came from
    assert "Цена ролика: ≈ $0.000" in notes  # no paid call was made
