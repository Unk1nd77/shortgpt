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
    assert cli.missing_keys({"OPENROUTER_API_KEY": "x", "PEXELS_API_KEY": "y"}) == []
    assert cli.missing_keys({"OPENROUTER_API_KEY": "x", "PEXELS_API_KEY": ""}) == ["PEXELS_API_KEY"]
    assert cli.missing_keys({"PEXELS_API_KEY": "y"}) == [" or ".join(cli.LLM_KEYS)]
