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
    assert cli.missing_keys({"OPENROUTER_API_KEY": "x", "PIXABAY_API_KEY": "y"}) == []
    assert cli.missing_keys({"OPENROUTER_API_KEY": "x", "PIXABAY_API_KEY": ""}) == ["PIXABAY_API_KEY"]
    assert cli.missing_keys({"PIXABAY_API_KEY": "y"}) == [" or ".join(cli.LLM_KEYS)]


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
