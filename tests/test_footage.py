"""Offline checks of the YouTube footage step: phrases, the model's picks, crop and cut times, the frame sheet."""
import json
import subprocess

import pytest

from shortGPT.footage import youtube_footage as yf


def cap(t1, t2, text):
    return [[t1, t2], text]


def test_phrases_follow_sentences_and_cover_the_audio():
    captions = [cap(0.2, 1.0, "Пингвин приплыл"), cap(1.0, 2.4, "к рыбаку."), cap(2.6, 4.0, "Каждый год"),
                cap(4.0, 5.1, "он возвращался.")]
    phrases = yf.phrases_from_captions(captions, audio_end=5.6)
    assert [p[2] for p in phrases] == ["Пингвин приплыл к рыбаку.", "Каждый год он возвращался."]
    assert phrases[0][0] == 0.0 and phrases[0][1] == phrases[1][0] and phrases[-1][1] == 5.6  # no gap, no black


def test_long_sentence_is_split_and_short_one_joins_its_neighbour():
    long = [cap(i * 1.0, (i + 1) * 1.0, f"слово{i}" + ("." if i == 9 else "")) for i in range(10)]
    phrases = yf.phrases_from_captions(long + [cap(10.0, 10.6, "Да.")])
    assert all(p[1] - p[0] <= yf.PHRASE_MAX_S for p in phrases)
    assert len(phrases) == 2 and phrases[-1][2].endswith("Да.")  # 0.6 s «Да.» is not a phrase of its own


SOURCES = [{"letter": "A", "times": [1, 3, 5, 9]}, {"letter": "B", "times": [2, 4]}]


def test_picks_reject_unknown_reused_and_too_close_tiles():
    data = {"videos": {"A": {"top": 0.05, "bottom": 0.9}},
            "picks": [{"i": 1, "tile": "a1", "x": 1.7}, {"i": 2, "tile": "A1"}, {"i": 3, "tile": "A3"},
                      {"i": 4, "tile": "B9"}, {"i": 5, "tile": None}, {"i": 6, "tile": "A9"}, {"i": 7, "tile": "B2"}]}
    picks = yf.validate_picks(data, SOURCES, 8)
    assert picks[0] == {"letter": "A", "t": 1, "x": 1.0, "top": 0.05, "bottom": yf.BAND_MAX / 2}
    assert picks[1] is None and picks[2] is None  # the same tile again; 2 s from it in the same video
    assert picks[3] is None and picks[4] is None  # a second far from any tile on the sheet; no tile
    assert picks[5]["t"] == 9 and picks[6] == {"letter": "B", "t": 2, "x": 0.5, "top": 0, "bottom": 0}
    assert picks[7] is None  # the model skipped phrase 8


def test_a_second_between_two_tiles_snaps_to_the_nearest_one():
    picks = yf.validate_picks({"picks": [{"i": 1, "tile": "A8"}, {"i": 2, "tile": "B3"}]}, SOURCES, 2)
    assert picks[0]["t"] == 9 and picks[1]["t"] in (2, 4)


def test_crop_cuts_bands_and_keeps_the_subject_inside_the_frame():
    # 1280x720, bottom 10 % ticker: height 648, 9:16 width 364, centred at x=0.9 but pushed back inside the frame
    assert yf.crop_filter(1280, 720, 0.9, 0.0, 0.1) == "crop=364:648:916:0,scale=1080:1920,setsar=1,fps=30"
    assert yf.crop_filter(640, 480, 0.0, 0.1, 0.0).startswith("crop=242:432:0:48,")


@pytest.mark.parametrize("t,length,duration,start", [(10, 4, 60, 9.5), (0, 4, 60, 0.0), (58, 4, 60, 56.0), (3, 6, 5, 0.0)])
def test_clip_starts_before_the_frame_and_stays_inside_the_video(t, length, duration, start):
    assert yf.clip_start(t, length, duration) == start


def test_frame_times_are_spread_and_capped():
    assert yf.frame_times(10) == [1, 3, 5, 7, 9]
    long = yf.frame_times(300)
    assert len(long) == yf.FRAMES_MAX and long[-1] < 300 and long == sorted(set(long))


def test_sheet_and_cut_from_a_local_video(tmp_path):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                    "-t", "8", "-pix_fmt", "yuv420p", str(src)], check=True)
    times = yf.make_sheet(src, "C", yf.frame_times(8), tmp_path / "sheet.jpg")
    assert times == [1, 3, 5, 7] and (tmp_path / "sheet.jpg").exists()
    w, h, duration = yf.probe(src)
    source = {"path": str(src), "width": w, "height": h, "duration": duration}
    out = yf.cut_clip(source, {"t": 7, "x": 0.5, "top": 0, "bottom": 0.1}, 3.0, tmp_path / "clip.mp4")
    probe = json.loads(subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams",
                                       "-show_format", out], check=True, capture_output=True, text=True).stdout)
    assert [(s["codec_type"], s["width"], s["height"]) for s in probe["streams"]] == [("video", 1080, 1920)]
    assert abs(float(probe["format"]["duration"]) - 3.0) < 0.2  # moved back so 3 s fit before the end


def test_plan_asks_again_after_a_broken_answer(monkeypatch):
    answers = iter(["no json here", json.dumps({"queries": ["Dindim penguin"], "phrases": [{"i": 1, "see": "a penguin"}]})])
    monkeypatch.setattr(yf.gpt_utils, "llm_completion", lambda **_k: next(answers))
    plan = yf.plan_footage("story", [[0, 2, "Пингвин."], [2, 4, "Рыбак."]])
    assert plan["queries"] == ["Dindim penguin"]
    assert plan["phrases"] == [{"see": "a penguin", "stock": "nature"}, {"see": "Рыбак.", "stock": "nature"}]


def test_a_cut_answer_is_not_asked_again(monkeypatch):
    calls = []

    def cut(**_k):
        calls.append(1)
        raise yf.gpt_utils.CutAnswerError("cut")
    monkeypatch.setattr(yf.gpt_utils, "llm_completion", cut)
    with pytest.raises(yf.gpt_utils.CutAnswerError):
        yf.plan_footage("story", [[0, 2, "Пингвин."]])
    assert calls == [1]  # asking again would pay again for the same cut answer


def test_a_strange_answer_shape_counts_as_no_pick():
    with pytest.raises(AttributeError):
        yf.validate_picks({"videos": {"A": 0.1}, "picks": [{"i": 1, "tile": "A1"}]}, SOURCES, 1)
