"""The shortgpt command: arguments and key checks (no network, no rendering)."""
import pytest

from shortGPT import cli


def test_text_from_argument_is_stripped():
    assert cli.parse_args(["  Текст истории.  "]).text == "Текст истории."


def test_text_from_file(tmp_path):
    story = tmp_path / "story.txt"
    story.write_text("История из файла.\n", encoding="utf-8")
    args = cli.parse_args(["-f", str(story), "--voice", "female"])
    assert (args.text, args.voice, args.language) == ("История из файла.", "female", "Russian")


def test_resume_id_is_passed_through():
    assert cli.parse_args(["--resume", "abc123"]).resume == "abc123"


def test_no_text_is_an_error():
    with pytest.raises(SystemExit):
        cli.parse_args([])


def test_missing_keys():
    full = {"OPENROUTER_API_KEY": "x", "PIXABAY_API_KEY": "y", "ELEVENLABS_API_KEY": "z"}
    assert cli.missing_keys(full) == []
    assert cli.missing_keys({**full, "PIXABAY_API_KEY": ""}) == ["PIXABAY_API_KEY"]
    assert cli.missing_keys({**full, "ELEVENLABS_API_KEY": ""}) == ["ELEVENLABS_API_KEY"]
    assert cli.missing_keys({**full, "ELEVENLABS_API_KEY": ""}, tts="edge") == []
    assert cli.missing_keys({"PIXABAY_API_KEY": "y", "ELEVENLABS_API_KEY": "z"}) == [" or ".join(cli.LLM_KEYS)]


def test_tts_defaults_to_elevenlabs():
    assert cli.parse_args(["текст"]).tts == "elevenlabs"
    assert cli.parse_args(["текст", "--tts", "edge"]).tts == "edge"


def test_elevenlabs_request_uses_voice_id_model_and_settings(tmp_path, monkeypatch):
    from shortGPT.api_utils import eleven_api

    calls = []

    class Response:
        status_code, content, text = 200, b"ID3fake-mp3", ""

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers, json))
        return Response()
    monkeypatch.setattr(eleven_api.requests, "post", fake_post)
    out = eleven_api.ElevenLabsAPI("key-123").generate_voice("Привет", "voice-abc", str(tmp_path / "v.mp3"))
    url, headers, body = calls[0]
    assert "text-to-speech/voice-abc" in url and headers["xi-api-key"] == "key-123"
    assert body == {"text": "Привет", "model_id": "eleven_multilingual_v2",
                    "voice_settings": {"stability": 0.4, "similarity_boost": 0.75, "speed": 1.15}}
    assert (tmp_path / "v.mp3").read_bytes() == b"ID3fake-mp3" and out.endswith("v.mp3")


def test_elevenlabs_does_not_retry_a_rejected_key(tmp_path, monkeypatch):
    from shortGPT.api_utils import eleven_api

    class Response:
        status_code, content, text = 401, b"", '{"detail": "invalid_api_key"}'
    calls = []
    monkeypatch.setattr(eleven_api.requests, "post", lambda *a, **k: calls.append(1) or Response())
    with pytest.raises(Exception, match="HTTP 401"):
        eleven_api.ElevenLabsAPI("bad").generate_voice("Привет", "v", str(tmp_path / "v.mp3"))
    assert len(calls) == 1


def test_pixabay_picks_vertical_full_size_then_4k_and_skips_used(monkeypatch):
    from shortGPT.api_utils import pixabay_api

    def hit(i, w, h, duration=15):
        return {"id": i, "duration": duration, "videos": {"large": {"url": f"u{i}", "width": w, "height": h},
                                                          "tiny": {"url": f"t{i}", "width": w // 4, "height": h // 4}}}
    hits = [hit(1, 1920, 1080), hit(2, 3840, 2160), hit(3, 1080, 1920), hit(4, 640, 360)]
    monkeypatch.setattr(pixabay_api, "search_videos", lambda _q: hits)
    used = []
    assert pixabay_api.getBestVideo("sea", orientation_landscape=False, used_vids=used) == "u3"  # vertical full size
    assert pixabay_api.getBestVideo("sea", orientation_landscape=False, used_vids=used) == "u2"  # then 4K to crop
    assert pixabay_api.getBestVideo("sea", orientation_landscape=False, used_vids=used) == "u1"
    assert pixabay_api.getBestVideo("sea", orientation_landscape=False, used_vids=used) is None  # 640x360 is too small


def test_segments_without_clips_reuse_a_neighbour_and_none_at_all_fails():
    from shortGPT.engine.content_video_engine import fill_missing_clips
    assert fill_missing_clips([[[0, 1], ""], [[1, 2], "a"], [[2, 3], None], [[3, 4], "b"]]) == \
        [[[0, 1], "a"], [[1, 2], "a"], [[2, 3], "a"], [[3, 4], "b"]]
    with pytest.raises(Exception, match="No clips found"):
        fill_missing_clips([[[0, 1], ""], [[1, 2], None]])


def test_pixabay_rejected_key_raises_without_the_url(tmp_path, monkeypatch):
    from shortGPT.api_utils import pixabay_api
    monkeypatch.setattr(pixabay_api, "CACHE_DIR", tmp_path)

    class Response:
        status_code, headers = 400, {}
    monkeypatch.setattr(pixabay_api.requests, "get", lambda *a, **k: Response())
    with pytest.raises(pixabay_api.PixabayKeyError) as err:
        pixabay_api.search_videos("sea")
    assert "key=" not in str(err.value) and "http" not in str(err.value)


def test_pixabay_prefers_clips_long_enough_for_the_segment(monkeypatch):
    from shortGPT.api_utils import pixabay_api
    hits = [{"id": 1, "duration": 3, "videos": {"large": {"url": "short", "width": 1080, "height": 1920}}},
            {"id": 2, "duration": 9, "videos": {"large": {"url": "long", "width": 1080, "height": 1920}}}]
    monkeypatch.setattr(pixabay_api, "search_videos", lambda _q: hits)
    assert pixabay_api.getBestVideo("sea", orientation_landscape=False, used_vids=[], min_duration_s=5) == "long"
