"""Real clips from YouTube, one per phrase of the voice-over (route/decisions/005).

1. phrases_from_captions: the voice-over split into phrases (sentences, long ones halved), covering the whole audio.
2. plan_footage: one text call — YouTube search queries for the story, and per phrase what should be on screen.
3. find_sources: search, download ≤720p without sound (cached in .cache/youtube), one labelled frame sheet per video.
4. pick_moments: one call with the sheets — the model names a frame («B34» = video B, second 34) for each phrase.
5. cut_clip: ffmpeg cuts the moment, trims burned-in bars, crops 9:16 around the subject, 1080x1920.
Phrases the model leaves without a frame get a stock clip (the engine does that).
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
PHRASE_MAX_S, PHRASE_MIN_S = 6.5, 1.5   # videogen clips are 1.5–6 s
SAME_VIDEO_GAP_S = 4         # two phrases never get moments closer than this in one video
BAND_MAX = 0.5               # at most this share of the frame is cut off at the top and at the bottom together
                             # (a 4:3 news upload: black letterbox plus a ticker ≈ 0.2 at the bottom, 2026-11-14)
SENTENCE_END = re.compile(r"[.!?…]$")
TILE = re.compile(r"^([A-Z])(\d+)$")
FORMAT = "bv*[height<=720][vcodec^=avc1]/bv*[height<=720]/b[height<=720]"


# 1. Phrases ------------------------------------------------------------------------------------------------------

def phrases_from_captions(timed_captions, audio_end=None):
    """[[t1, t2, text], ...]: one phrase per sentence; longer than PHRASE_MAX_S is split at the caption boundary
    nearest its middle, shorter than PHRASE_MIN_S joins its neighbour. Phrases touch each other and cover
    0..audio_end, so there is never a moment without a clip."""
    groups, current = [], []
    for (t1, t2), text in timed_captions:
        current.append((float(t1), float(t2), text))
        if SENTENCE_END.search(text.strip()):
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    def split(group):
        if group[-1][1] - group[0][0] <= PHRASE_MAX_S or len(group) < 2:
            return [group]
        middle = (group[0][0] + group[-1][1]) / 2
        cut = min(range(1, len(group)), key=lambda k: abs(group[k][0] - middle))
        return split(group[:cut]) + split(group[cut:])

    phrases = [[g[0][0], g[-1][1], " ".join(c[2] for c in g)] for group in groups for g in split(group)]
    merged = []
    for p in phrases:
        if merged and (p[1] - p[0] < PHRASE_MIN_S or merged[-1][1] - merged[-1][0] < PHRASE_MIN_S):
            merged[-1] = [merged[-1][0], p[1], merged[-1][2] + " " + p[2]]
        else:
            merged.append(list(p))
    if not merged:
        return []
    merged[0][0] = 0.0
    for prev, nxt in zip(merged, merged[1:]):
        nxt[0] = prev[1]
    if audio_end:
        merged[-1][1] = max(merged[-1][1], float(audio_end))
    return [[round(a, 3), round(b, 3), t] for a, b, t in merged]


# 2. Plan ---------------------------------------------------------------------------------------------------------

PLAN_PROMPT = """You find real footage on YouTube for a short vertical video. The narrator's script is split into numbered phrases.

Story facts:
{story}

Phrases:
{phrases}

Reply with JSON only:
{{"queries": ["...", "..."], "phrases": [{{"i": 1, "see": "...", "stock": "..."}}]}}

queries: 3 or 4 YouTube searches that find videos of THIS story: the real people, animal, place or event by name
(news reports, documentaries, amateur footage). English, plus one in the story's own language if it happened outside
the English-speaking world. Not generic stock searches.
see: for every phrase, what should be on screen while it is spoken, in concrete visual English (who or what, doing what).
stock: for every phrase, a 1-2 word English stock-footage search for the same picture (used if YouTube has nothing).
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

For each numbered phrase of the voice-over choose the tile whose moment should play while the phrase is spoken.
Phrases (what is said | what should be seen):
{phrases}

Rules:
- The tile must show what the phrase is about: the same person, animal, place, object or action. The real people and
  places of the story beat generic look-alikes. If no tile fits the phrase at all, give null (a stock clip is used).
- Never a news anchor or studio, a title card, a text screen, a map graphic, a dark, blurred or black frame, or a
  presenter talking to the camera, unless the phrase is about exactly that.
- Avoid tiles with burned-in subtitles or big words over the picture: they clash with our own captions. A clean
  tile that fits a little less beats a tile with text on it.
- Every tile at most once; two phrases from the same video at least 3 tiles apart. Prefer variety across videos.
- x: where the main subject is across the tile, 0 = left edge, 1 = right edge (the vertical crop keeps a narrow band).

For each video also give top and bottom: the share of the frame height, measured from that edge, that must be cut off
so that no burned-in bar, ticker, channel logo, subtitle or black border is left (0 if none, at most 0.25 each).
Measure from the very edge of the tile: a black border plus the ticker above it count together.

Reply with JSON only:
{{"videos": {{"A": {{"top": 0, "bottom": 0.12}}}}, "picks": [{{"i": 1, "tile": "B34", "x": 0.5}}, {{"i": 2, "tile": null}}]}}
"""


def _image_part(path):
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}}


def _tile_step(times):
    return (times[-1] - times[0]) / (len(times) - 1) / 2 if len(times) > 1 else 0


def validate_picks(data, sources, n_phrases):
    """Model answer -> one entry per phrase: {letter, t, x, top, bottom} or None. Unknown tiles, reused tiles and
    moments too close to an earlier pick in the same video become None."""
    by_letter = {s["letter"]: s for s in sources}
    bands = data.get("videos") or {}
    picks = {}
    for p in data.get("picks") or []:
        try:
            picks[int(p["i"])] = p
        except (KeyError, TypeError, ValueError):
            continue
    out, taken = [], []
    for i in range(1, n_phrases + 1):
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

        def num(value, low, high, default):
            try:
                return min(high, max(low, float(value)))
            except (TypeError, ValueError):
                return default
        out.append({"letter": letter, "t": t, "x": num(p.get("x"), 0, 1, 0.5),
                    "top": num(band.get("top"), 0, BAND_MAX / 2, 0), "bottom": num(band.get("bottom"), 0, BAND_MAX / 2, 0)})
    return out


def pick_moments(sources, phrases, plan, model=None):
    listing = "\n".join(f"{i}. {text} | {plan[i - 1]['see']}" for i, (_a, _b, text) in enumerate(phrases, 1))
    content = [{"type": "text", "text": PICK_PROMPT.format(n=len(sources), phrases=listing)}]
    for s in sources:
        content.append({"type": "text", "text": f"Video {s['letter']}: {s['title']} ({int(s['duration'])} s)"})
        content.append(_image_part(s["sheet"]))
    last = None
    for _ in range(2):
        try:
            raw = gpt_utils.llm_completion(conversation=[{"role": "user", "content": content}], temp=0.2,
                                           max_tokens=3000, remove_nl=False, timeout=120, model=model)
            return validate_picks(_json(raw), sources, len(phrases))
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # a cut answer is not asked again: it would be paid again
            last = f"{type(e).__name__}: {e}"
    raise Exception(f"Could not pick footage moments: {last}")


# 5. Cut ----------------------------------------------------------------------------------------------------------

def crop_filter(width, height, x, top, bottom, size=(1080, 1920), fps=30):
    """ffmpeg filter: cut the burned-in bands, then the widest 9:16 window centred on x, scaled to `size`."""
    out_w, out_h = size
    y0 = int(height * top) // 2 * 2
    ch = int(height * (1 - top - bottom)) // 2 * 2
    cw = min(width, int(ch * out_w / out_h)) // 2 * 2
    cx = int(min(max(x * width - cw / 2, 0), width - cw)) // 2 * 2
    return f"crop={cw}:{ch}:{cx}:{y0},scale={out_w}:{out_h},setsar=1,fps={fps}"


def clip_start(t, length, source_duration):
    """Start the clip half a second before the chosen frame, so the frame is in it; keep the clip inside the video."""
    start = max(0.0, t - 0.5)
    if start + length > source_duration:
        start = max(0.0, source_duration - length)
    return round(start, 2)


def cut_clip(source, pick, length, out_path):
    start = clip_start(pick["t"], length, source["duration"])
    vf = crop_filter(source["width"], source["height"], pick["x"], pick["top"], pick["bottom"])
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{start}", "-t", f"{length:.2f}", "-i", source["path"],
                    "-map", "0:v:0", "-an", "-dn", "-map_metadata", "-1", "-vf", vf, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out_path)], check=True)
    return str(out_path)
