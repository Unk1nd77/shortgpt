"""Offline checks of the YouTube footage step: shots, the model's picks, framing, cut times, the frame sheet."""
import itertools
import json
import subprocess

import pytest

from shortGPT.footage import youtube_footage as yf


def cap(t1, t2, text):
    return [[t1, t2], text]


def test_a_new_shot_at_every_clause_and_no_shot_too_long():
    captions = [cap(0.2, 1.0, "Пингвин приплыл"), cap(1.0, 2.4, "к рыбаку."), cap(2.6, 3.4, "Каждый год,"),
                cap(3.4, 4.1, "много лет"), cap(4.1, 5.1, "он возвращался.")]
    shots = yf.shots_from_captions(captions, audio_end=5.6)
    assert [s[2] for s in shots] == ["Пингвин приплыл к рыбаку.", "Каждый год, много лет он возвращался."]
    assert shots[0][0] == 0.0 and shots[1][0] == 2.5  # the cut sits 0.1 s before «Каждый»
    assert shots[0][1] == shots[1][0] and shots[-1][1] == 5.6  # no gap, no black


def test_silence_before_the_first_word_counts_toward_the_first_shot():
    shots = yf.shots_from_captions([cap(0.9, 2.2, "Пингвин приплыл"), cap(2.2, 4.0, "к рыбаку."), cap(4.0, 5.0, "Да.")])
    assert all(b - a <= yf.SHOT_MAX_S for a, b, _t in shots)  # 0.9 s of silence + 3.1 s of words would be 4 s


def test_long_sentence_is_cut_evenly_at_a_clause_and_a_short_sentence_joins_the_next():
    words = [cap(i * 0.8, (i + 1) * 0.8, f"слово{i}" + ("," if i == 4 else "") + ("." if i == 9 else "")) for i in range(10)]
    shots = yf.shots_from_captions([cap(0.0, 0.6, "Да.")] + [cap(t1 + 0.6, t2 + 0.6, w) for (t1, t2), w in words])
    assert shots[0][2].startswith("Да. слово0")  # 0.6 s «Да.» is not a shot of its own
    assert [s[2].split()[-1] for s in shots] == ["слово1", "слово4,", "слово6", "слово9."]  # the comma pulls a cut
    lengths = [b - a for a, b, _t in shots]
    assert all(yf.SHOT_MIN_S <= x <= yf.SHOT_MAX_S for x in lengths)
    assert 1.5 <= sum(lengths) / len(lengths) <= 2.7  # planner rule 1: mean shot 1.5–2.7 s


SOURCES = [{"letter": "A", "times": [1, 3, 5, 9], "width": 1280, "height": 720},
           {"letter": "B", "times": [2, 4], "width": 640, "height": 480}]


def test_picks_reject_unknown_reused_and_too_close_tiles():
    data = {"videos": {"A": {"top": 0.05, "bottom": 0.9}},
            "picks": [{"i": 1, "tile": "a1", "x": 1.7, "frame": "wide"}, {"i": 2, "tile": "A1"}, {"i": 3, "tile": "A3"},
                      {"i": 4, "tile": "B9"}, {"i": 5, "tile": None}, {"i": 6, "tile": "A9", "frame": "full"},
                      {"i": 7, "tile": "B2", "frame": "full"}]}
    picks = yf.validate_picks(data, SOURCES, 8)
    assert picks[0] == {"letter": "A", "t": 1, "x": 1.0, "top": 0.05, "bottom": yf.BAND_MAX / 2, "frame": "wide"}
    assert picks[1] is None and picks[2] is None  # the same tile again; 2 s from it in the same video
    assert picks[3] is None and picks[4] is None  # a second far from any tile on the sheet; no tile
    assert picks[5]["t"] == 9 and picks[5]["frame"] == "band"  # full would enlarge 70 % of 720 px past 3.5x
    assert picks[6] == {"letter": "B", "t": 2, "x": 0.5, "top": 0, "bottom": 0, "frame": "band"}  # 480 px: 4x for full
    assert picks[7] is None  # the model skipped phrase 8


def test_a_second_between_two_tiles_snaps_to_the_nearest_one():
    picks = yf.validate_picks({"picks": [{"i": 1, "tile": "A8"}, {"i": 2, "tile": "B3"}]}, SOURCES, 2)
    assert picks[0]["t"] == 9 and picks[1]["t"] in (2, 4)


def test_framing_cuts_bands_keeps_the_subject_inside_and_measures_the_enlargement():
    # 1280x720, bottom 10 % ticker: height 648, 9:16 width 364, centred at x=0.9 but pushed back inside the frame
    assert yf.frame_geometry(1280, 720, 0.9, 0.0, 0.1, "full") == {"w": 364, "h": 646, "x": 916, "y": 0, "upscale": 2.97}
    assert yf.frame_geometry(1280, 720, 0.5, 0.0, 0.0, "band") == {"w": 576, "h": 720, "x": 352, "y": 0, "upscale": 1.88}
    assert yf.frame_geometry(640, 480, 0.0, 0.1, 0.0, "wide") == {"w": 640, "h": 432, "x": 0, "y": 48, "upscale": 1.69}
    assert yf.frame_geometry(640, 480, 0.5, 0.0, 0.0, "full")["upscale"] > yf.MAX_UPSCALE


def test_one_framing_never_runs_longer_than_the_floor():
    by_letter = {"A": SOURCES[0]}
    picks = [{"letter": "A", "t": t, "x": 0.5, "top": 0, "bottom": 0, "frame": "band"} for t in range(9)]
    frames = [p["frame"] for p in yf.vary_framing(picks, by_letter)]
    assert frames[6] != "band" and max(len(list(run)) for _f, run in itertools.groupby(frames)) <= yf.MAX_SAME_RUN


@pytest.mark.parametrize("t,length,duration,cuts,start", [
    (10, 4, 60, (), 9.5), (0, 4, 60, (), 0.0), (58, 4, 60, (), 56.0), (3, 6, 5, (), 0.0),
    (10, 3, 60, (9.8, 20.0), 9.8),    # the source cuts at 9.8: start on the cut, not before it
    (10, 3, 60, (5.0, 12.0), 9.0),    # the source cuts at 12.0: end the shot before it
    (10, 3, 60, (9.0, 11.0), 9.5),    # a 2 s scene is shorter than the shot: run on over its cut
])
def test_clip_stays_inside_the_video_and_inside_one_scene(t, length, duration, cuts, start):
    assert yf.clip_start(t, length, duration, cuts) == start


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
    assert yf.scene_cuts(src, 0, 8) == []  # a test pattern has no cuts
    out = yf.cut_clip(source, {"t": 7, "x": 0.5, "top": 0, "bottom": 0.1, "frame": "wide"}, 3.0, tmp_path / "clip.mp4")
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
