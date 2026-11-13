"""Real clips from YouTube, a shot per clause of the voice-over (route/decisions/005, 006).

1. shots_from_captions: the voice-over cut into shots by its words — a new shot at every sentence or clause, mean
   1.5–2.7 s, never longer than 3.7 s (videogen planner rules 1, 4, 17; darwin format `cuts`, `composition`).
2. plan_footage: one text call — YouTube search queries for the story, and per shot what should be on screen.
3. find_sources: search, download ≤720p without sound (cached in .cache/youtube), one labelled frame sheet per video.
4. pick_moments: one call with the sheets — the model names a frame («B34» = video B, second 34) and a framing per shot.
5. cut_clip: ffmpeg cuts the moment inside one scene of the source, trims burned-in bars, frames it 1080x1920.
Shots the model leaves without a frame get a stock clip (the engine does that).
"""
import base64
import io
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from shortGPT.gpt import gpt_utils

CACHE_DIR = Path(".cache/youtube")
MAX_VIDEOS = 5               # videogen footage: at most 4–6 downloads per story
RESULTS_PER_QUERY = 6
SOURCE_MIN_S, SOURCE_MAX_S = 15, 1800
HEAD_S = 300                 # of a longer video only the first 5 minutes are downloaded
FRAME_EVERY_S = 2            # videogen contact sheets: a frame every 2 s
FRAMES_MAX = 48              # one sheet per video: 6 x 8 tiles
TILE_W, COLS = 256, 6
# videogen darwin format: cuts.lead_s 0.1, composition.max_unchanged_s 3.7 (no stretch without a change, and our
# shots have no camera moves; it is below cuts.max_shot_s 4.5); planner rule 1: a new shot
# at every sentence or clause, mean 1.5–2.7 s; rule 17: no shot under 1 s; owner's milestone: shots 1.3–4.5 s.
LEAD_S = 0.1
SHOT_MIN_S, SHOT_TARGET_S, SHOT_MAX_S = 1.3, 2.2, 3.7
SHOT_CLAUSE_PULL_S = 0.4
SAME_VIDEO_GAP_S = 4         # two shots never get moments closer than this in one video
BAND_MAX = 0.5               # at most this share of the frame is cut off at the top and at the bottom together
                             # (a 4:3 news upload: black letterbox plus a ticker ≈ 0.2 at the bottom, 2026-11-14)
MAX_UPSCALE = 3.5            # darwin format framing.max_upscale: canvas px per source px
MAX_SAME_RUN = 6             # darwin format composition.max_same_run: at most 6 shots in a row framed the same way
FRAMES = ("full", "band", "wide")
SCENE_THRESHOLD = 0.3        # ffmpeg scene score above which the source cuts to another shot
SENTENCE_END = re.compile(r"[.!?…]$")
CLAUSE_END = re.compile(r"[,:;.!?…]$")
TILE = re.compile(r"^([A-Z])(\d+)$")
FORMAT = "bv*[height<=720][vcodec^=avc1]/bv*[height<=720]/b[height<=720]"


# 1. Shots --------------------------------------------------------------------------------------------------------

def _sentences(timed_captions):
    """Captions grouped by sentence (captions never run over a sentence end); a sentence shorter than SHOT_MIN_S
    joins the next one (the last one joins the one before)."""
    groups, current = [], []
    for (t1, t2), text in timed_captions:
        current.append((float(t1), float(t2), text))
        if SENTENCE_END.search(text.strip()):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    joined = []
    for g in groups:
        if joined and joined[-1][-1][1] - joined[-1][0][0] < SHOT_MIN_S:
            joined[-1] = joined[-1] + g
        else:
            joined.append(g)
    if len(joined) > 1 and joined[-1][-1][1] - joined[-1][0][0] < SHOT_MIN_S:
        joined[-2:] = [joined[-2] + joined[-1]]
    return joined


def _split_sentence(group, screen_end, screen_start=None):
    """A sentence into n near-equal shots (mean SHOT_TARGET_S, none over SHOT_MAX_S, none under SHOT_MIN_S), each cut
    at the caption boundary nearest its target time; a clause end (comma, colon) counts as SHOT_CLAUSE_PULL_S nearer.
    `screen_end` is when the next sentence's shot starts: a pause after the sentence stays on this sentence's picture;
    `screen_start` (the first sentence: 0) counts the silence before it the same way."""
    start = group[0][0] if screen_start is None else screen_start
    span = screen_end - start
    n = max(1, round(span / SHOT_TARGET_S))
    while span / n > SHOT_MAX_S:
        n += 1
    n = min(n, len(group), max(1, int(span // SHOT_MIN_S)))
    cuts, last = [], 0
    for j in range(1, n):
        target = start + j * span / n
        options = [k for k in range(last + 1, len(group))
                   if group[k][0] - group[last][0] >= SHOT_MIN_S and screen_end - group[k][0] >= SHOT_MIN_S * (n - j)]
        if not options:
            break
        k = min(options, key=lambda k: abs(group[k][0] - target)
                - (SHOT_CLAUSE_PULL_S if CLAUSE_END.search(group[k - 1][2].strip()) else 0))
        cuts.append(k)
        last = k
    bounds = [0] + cuts + [len(group)]
    return [group[a:b] for a, b in zip(bounds, bounds[1:])]


def shots_from_captions(timed_captions, audio_end=None):
    """[[t1, t2, text], ...]: a new shot at every sentence; a sentence longer than a shot is cut at clauses and
    caption boundaries into near-equal shots of about SHOT_TARGET_S, never over SHOT_MAX_S unless a single caption is
    that long. Each cut sits LEAD_S before its first word; shots touch each other and cover 0..audio_end, so there is
    never a moment without a picture."""
    sentences = _sentences(timed_captions)
    ends = [nxt[0][0] for nxt in sentences[1:]] + [max(sentences[-1][-1][1], float(audio_end or 0))] if sentences else []
    groups = [part for k, (sentence, end) in enumerate(zip(sentences, ends))
              for part in _split_sentence(sentence, end, 0.0 if k == 0 else None)]
    shots = [[g[0][0] - LEAD_S, g[-1][1], " ".join(c[2] for c in g)] for g in groups]
    if not shots:
        return []
    shots[0][0] = 0.0
    for prev, nxt in zip(shots, shots[1:]):
        nxt[0] = max(nxt[0], prev[0] + 0.5)
        prev[1] = nxt[0]
    if audio_end:
        shots[-1][1] = max(shots[-1][1], float(audio_end))
    return [[round(a, 3), round(b, 3), t] for a, b, t in shots]


# 2. Plan ---------------------------------------------------------------------------------------------------------

PLAN_PROMPT = """You find real footage on YouTube for a short vertical video. The narrator's script is cut into numbered shots (a clause or part of a sentence each).

Story facts:
{story}

Shots:
{phrases}

Reply with JSON only:
{{"queries": ["...", "..."], "phrases": [{{"i": 1, "see": "...", "stock": "..."}}]}}

queries: 3 or 4 YouTube searches that find videos of THIS story: the real people, animal, place or event by name
(news reports, documentaries, amateur footage). English, plus one in the story's own language if it happened outside
the English-speaking world. Not generic stock searches.
see: for every shot, what should be on screen while it is spoken, in concrete visual English (who or what, doing what):
the person, animal, thing or place its words name (videogen planner rule 2).
stock: for every shot, a 1-2 word English stock-footage search for the same picture (used if YouTube has nothing).
"""


def _json(text):
    return json.loads(text[text.find("{"):text.rfind("}") + 1])


def plan_footage(story, phrases):
    listing = "\n".join(f"{i}. {text}" for i, (_a, _b, text) in enumerate(phrases, 1))
    prompt = PLAN_PROMPT.format(story=story.strip(), phrases=listing)
    last = None
    for _ in range(3):
        try:
            data = _json(gpt_utils.llm_completion(chat_prompt=prompt, temp=0.3, max_tokens=3000, remove_nl=False,
                                                  timeout=60))
            queries = [q.strip() for q in data["queries"] if isinstance(q, str) and q.strip()][:4]
            by_i = {int(p["i"]): p for p in data["phrases"]}
            plan = [{"see": str(by_i.get(i, {}).get("see") or text),
                     "stock": str(by_i.get(i, {}).get("stock") or "nature")} for i, (_a, _b, text) in enumerate(phrases, 1)]
            if queries:
                return {"queries": queries, "phrases": plan}
            last = "no queries"
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # a cut answer is not asked again: it would be paid again
            last = f"{type(e).__name__}: {e}"
    raise Exception(f"Could not plan the footage search: {last}")


# 3. Sources ------------------------------------------------------------------------------------------------------

def search_youtube(queries, log=print):
    """Up to MAX_VIDEOS distinct videos, taken in turn from each query's results (best results first)."""
    import yt_dlp
    lists = []
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}) as ydl:
        for q in queries:
            try:
                info = ydl.extract_info(f"ytsearch{RESULTS_PER_QUERY}:{q}", download=False)
            except Exception as e:  # yt-dlp raises many kinds; one failed search must not stop the others
                log(f"YouTube search failed for {q!r}: {type(e).__name__}")
                continue
            lists.append([e for e in info.get("entries") or []
                          if e and e.get("id") and SOURCE_MIN_S <= (e.get("duration") or 0) <= SOURCE_MAX_S
                          and e.get("live_status") not in ("is_live", "is_upcoming")])
    chosen, seen = [], set()
    for rank in range(RESULTS_PER_QUERY):
        for entries in lists:
            if rank < len(entries) and entries[rank]["id"] not in seen and len(chosen) < MAX_VIDEOS:
                seen.add(entries[rank]["id"])
                chosen.append({"id": entries[rank]["id"], "title": entries[rank].get("title") or "",
                               "duration": float(entries[rank]["duration"])})
    return chosen


def _cached(video_id):
    files = [p for p in CACHE_DIR.glob(f"{video_id}.*") if p.suffix in (".mp4", ".webm", ".mkv")]
    return files[0] if files else None


def download(video, log=print):
    """Local file of the video (≤720p, no sound; first HEAD_S seconds of a long one), or None if YouTube refused."""
    found = _cached(video["id"])
    if found:
        return found
    import yt_dlp
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "format": FORMAT, "noplaylist": True,
            "outtmpl": str(CACHE_DIR / "%(id)s.%(ext)s")}
    if video["duration"] > HEAD_S:
        opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(0, HEAD_S)])
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video['id']}"])
    except Exception as e:
        log(f"YouTube download failed for {video['id']}: {type(e).__name__}")
        return None
    return _cached(video["id"])


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)],
                         check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"]), float(data["format"]["duration"])


def frame_times(duration):
    """Seconds of the frames on a video's sheet: every FRAME_EVERY_S, at most FRAMES_MAX spread over the video."""
    count = max(1, min(FRAMES_MAX, int(duration // FRAME_EVERY_S)))
    step = max(FRAME_EVERY_S, duration / count)
    return [int(round(step * k + step / 2)) for k in range(count) if step * k + step / 2 < duration]


def make_sheet(path, letter, times, out_path):
    """Tile the frames at `times` into one image, each labelled «<letter><second>»."""
    tiles = []
    for t in times:
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                              "-vf", f"scale={TILE_W}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                             capture_output=True).stdout
        if raw:
            tiles.append((t, Image.open(io.BytesIO(raw)).convert("RGB")))
    if not tiles:
        return None
    w, h = tiles[0][1].size
    rows = (len(tiles) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * w, rows * h), "black")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=18)
    for k, (t, tile) in enumerate(tiles):
        x, y = (k % COLS) * w, (k // COLS) * h
        sheet.paste(tile.resize((w, h)), (x, y))
        label = f"{letter}{t}"
        draw.rectangle([x, y, x + 12 * len(label) + 6, y + 22], fill="black")
        draw.text((x + 3, y + 1), label, fill="yellow", font=font)
    sheet.save(out_path, quality=80)
    return [t for t, _tile in tiles]


def find_sources(queries, work_dir, log=print):
    """Downloaded videos with their sheets: [{letter, id, title, path, width, height, duration, times, sheet}]."""
    sources = []
    for video in search_youtube(queries, log=log):
        path = download(video, log=log)
        if not path:
            continue
        try:
            width, height, duration = probe(path)
        except (subprocess.CalledProcessError, KeyError, IndexError, ValueError):
            log(f"Unreadable download skipped: {video['id']}")
            continue
        letter = chr(ord("A") + len(sources))
        sheet = Path(work_dir) / f"sheet_{letter}.jpg"
        times = make_sheet(path, letter, frame_times(duration), sheet)
        if times:
            sources.append({**video, "letter": letter, "path": str(path), "width": width, "height": height,
                            "duration": duration, "times": times, "sheet": str(sheet)})
    return sources


# 4. Pick ---------------------------------------------------------------------------------------------------------

PICK_PROMPT = """You are the picture editor of a short vertical video. Below are contact sheets of {n} YouTube videos.
Each tile is labelled with the video's letter and the second it was taken at: «B34» = video B, second 34.

For each numbered shot of the voice-over choose the tile whose moment plays while the shot's words are spoken.
Shots (what is said | what should be seen):
{phrases}

Rules:
- The tile shows what the shot's words name: the same person, animal, place, object or action. The real people and
  places of the story beat generic look-alikes. If no tile fits the shot at all, give null (a stock clip is used).
- Shot 1 is the hero of the story or the event itself, as close as the sheets allow: no wide shot of small people,
  no title.
- Never a news anchor or studio, a title card, a text screen, a map graphic, a dark, blurred or black frame, or a
  presenter talking to the camera, unless the shot is about exactly that.
- Avoid tiles with burned-in subtitles or big words over the picture: they clash with our own captions. A clean
  tile that fits a little less beats a tile with text on it.
- Every tile at most once; two shots from the same video at least 3 tiles apart. Prefer variety across videos.
- x: where the main subject is across the tile, 0 = left edge, 1 = right edge.
- frame: how the moment fills the vertical screen —
  "full": cropped to the whole screen around x — a face, an animal, one figure, a peak moment;
  "band": a tall 4:5 window around x over a blurred copy — a person with their surroundings, two figures, a detail;
  "wide": the whole picture as a band over a blurred copy — a scene where who is where matters, a landscape.
  Change the framing between neighbouring shots now and then.

For each video also give top and bottom: the share of the frame height, measured from that edge, that must be cut off
so that no burned-in bar, ticker, channel logo, subtitle or black border is left (0 if none, at most 0.25 each).
Measure from the very edge of the tile: a black border plus the ticker above it count together.

Reply with JSON only:
{{"videos": {{"A": {{"top": 0, "bottom": 0.12}}}}, "picks": [{{"i": 1, "tile": "B34", "x": 0.5, "frame": "full"}}, {{"i": 2, "tile": null}}]}}
"""


def _image_part(path):
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}}


def _tile_step(times):
    return (times[-1] - times[0]) / (len(times) - 1) / 2 if len(times) > 1 else 0


def _num(value, low, high, default):
    try:
        return min(high, max(low, float(value)))
    except (TypeError, ValueError):
        return default


def validate_picks(data, sources, n_shots):
    """Model answer -> one entry per shot: {letter, t, x, top, bottom, frame} or None. Unknown tiles, reused tiles
    and moments too close to an earlier pick in the same video become None; a framing the source is too small for
    is replaced, and no framing runs more than MAX_SAME_RUN shots in a row."""
    by_letter = {s["letter"]: s for s in sources}
    bands = data.get("videos") or {}
    picks = {}
    for p in data.get("picks") or []:
        try:
            picks[int(p["i"])] = p
        except (KeyError, TypeError, ValueError):
            continue
    out, taken = [], []
    for i in range(1, n_shots + 1):
        p = picks.get(i) or {}
        m = TILE.match(str(p.get("tile") or "").strip().upper())
        if not m or m.group(1) not in by_letter:
            out.append(None)
            continue
        letter, times = m.group(1), by_letter[m.group(1)]["times"]
        # the model sometimes names a second between two tiles: take the nearest tile, if it is that close
        t = min(times, key=lambda x: abs(x - int(m.group(2))))
        if abs(t - int(m.group(2))) > _tile_step(times):
            out.append(None)
            continue
        if any(letter == l2 and abs(t - t2) < SAME_VIDEO_GAP_S for l2, t2 in taken):
            out.append(None)
            continue
        taken.append((letter, t))
        band = bands.get(letter) or {}
        pick = {"letter": letter, "t": t, "x": _num(p.get("x"), 0, 1, 0.5),
                "top": _num(band.get("top"), 0, BAND_MAX / 2, 0), "bottom": _num(band.get("bottom"), 0, BAND_MAX / 2, 0)}
        pick["frame"] = fitting_frame(by_letter[letter], pick, str(p.get("frame") or "band"))
        out.append(pick)
    return vary_framing(out, by_letter)


def fitting_frame(source, pick, wanted):
    """`wanted` if the source is big enough for it (≤ MAX_UPSCALE), else the next wider framing."""
    order = FRAMES[FRAMES.index(wanted):] if wanted in FRAMES else FRAMES[1:]
    for frame in order:
        if frame_geometry(source["width"], source["height"], pick["x"], pick["top"], pick["bottom"], frame)["upscale"] <= MAX_UPSCALE:
            return frame
    return "wide"


def vary_framing(picks, by_letter):
    """Breaks runs longer than MAX_SAME_RUN of one framing by giving the next shot another framing that fits."""
    run_frame, run = None, 0
    for pick in picks:
        if not pick:
            run_frame, run = None, 0
            continue
        if pick["frame"] == run_frame and run >= MAX_SAME_RUN:
            for other in FRAMES:
                if other != run_frame and fitting_frame(by_letter[pick["letter"]], pick, other) == other:
                    pick["frame"] = other
                    break
        run = run + 1 if pick["frame"] == run_frame else 1
        run_frame = pick["frame"]
    return picks


def pick_moments(sources, shots, plan, model=None):
    listing = "\n".join(f"{i}. {text} | {plan[i - 1]['see']}" for i, (_a, _b, text) in enumerate(shots, 1))
    content = [{"type": "text", "text": PICK_PROMPT.format(n=len(sources), phrases=listing)}]
    for s in sources:
        content.append({"type": "text", "text": f"Video {s['letter']}: {s['title']} ({int(s['duration'])} s)"})
        content.append(_image_part(s["sheet"]))
    last = None
    for _ in range(2):
        try:
            raw = gpt_utils.llm_completion(conversation=[{"role": "user", "content": content}], temp=0.2,
                                           max_tokens=4000, remove_nl=False, timeout=120, model=model)
            return validate_picks(_json(raw), sources, len(shots))
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # a cut answer is not asked again: it would be paid again
            last = f"{type(e).__name__}: {e}"
    raise Exception(f"Could not pick footage moments: {last}")


# 5. Cut ----------------------------------------------------------------------------------------------------------

def _even(v):
    return int(v) // 2 * 2


def frame_geometry(width, height, x, top, bottom, frame, size=(1080, 1920)):
    """Window of the source to show (after cutting the bands) and how much it is enlarged on the canvas.
    full: 9:16 window around x filling the canvas; band: 4:5 window around x, canvas-wide; wide: the whole picture."""
    out_w, out_h = size
    y0, ch = _even(height * top), _even(height * (1 - top - bottom))
    if frame == "full":
        cw = _even(min(width, ch * out_w / out_h))
        ch2 = _even(min(ch, cw * out_h / out_w))
    elif frame == "band":
        cw = _even(min(width, ch * 4 / 5))
        ch2 = _even(min(ch, cw * 5 / 4))
    else:
        cw, ch2 = _even(width), ch
    cx = _even(min(max(x * width - cw / 2, 0), width - cw))
    cy = y0 + _even((ch - ch2) / 2)
    upscale = out_h / ch2 if frame == "full" else out_w / cw
    return {"w": cw, "h": ch2, "x": cx, "y": cy, "upscale": round(upscale, 2)}


def frame_filter(width, height, pick, size=(1080, 1920), fps=30):
    """ffmpeg -filter_complex for the pick: a full-screen crop, or the window as a band over its own blurred copy
    (videogen planner rule 4: fit_blur / band around a focus / full-bleed)."""
    out_w, out_h = size
    frame = pick.get("frame", "full")  # picks saved before framing existed were full-screen crops
    g = frame_geometry(width, height, pick["x"], pick["top"], pick["bottom"], frame, size)
    crop = f"crop={g['w']}:{g['h']}:{g['x']}:{g['y']}"
    if frame == "full":
        return f"[0:v]{crop},scale={out_w}:{out_h},setsar=1,fps={fps}[v]"
    y0, ch = _even(height * pick["top"]), _even(height * (1 - pick["top"] - pick["bottom"]))
    return (f"[0:v]split[a][b];"
            f"[a]crop={_even(width)}:{ch}:0:{y0},scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},boxblur=24:2,eq=brightness=-0.08[bg];"
            f"[b]{crop},scale={out_w}:-2[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps}[v]")


def scene_cuts(path, start, end):
    """Seconds (in the source) where the source itself cuts to another shot, between start and end."""
    start = max(0.0, start)
    out = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}", "-i", str(path),
                          "-an", "-vf", f"select='gt(scene,{SCENE_THRESHOLD})',metadata=print:file=-", "-f", "null", "-"],
                         capture_output=True, text=True).stdout
    return [round(start + float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", out)]


def clip_start(t, length, source_duration, cuts=()):
    """Start half a second before the chosen frame, inside the source's scene that holds the frame: the shot must not
    run over a cut of the source (it would look like two shots). A scene shorter than the shot runs on over its cut."""
    before = [c for c in cuts if c <= t]
    after = [c for c in cuts if c > t]
    lo = max(before) if before else 0.0
    hi = min(after) if after else source_duration
    if hi - lo < length:
        hi = source_duration  # the scene is too short: start on its cut and run on
    start = min(max(t - 0.5, lo), hi - length)
    return round(max(0.0, min(start, source_duration - length)), 2)


def cut_clip(source, pick, length, out_path):
    t = pick["t"]
    cuts = scene_cuts(source["path"], t - length - 1, t + length + 1)
    start = clip_start(t, length, source["duration"], cuts)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{start}", "-t", f"{length:.2f}", "-i", source["path"],
                    "-filter_complex", frame_filter(source["width"], source["height"], pick), "-map", "[v]",
                    "-an", "-dn", "-map_metadata", "-1", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out_path)], check=True)
    return str(out_path)
