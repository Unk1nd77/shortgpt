import difflib
import json
import math
import os
import re
import subprocess
import time

import yt_dlp

from shortGPT.audio.audio_duration import get_asset_duration

CONST_CHARS_PER_SEC = 20.5  # Arrived to this result after whispering a ton of shorts and calculating the average number of characters per second of speech.

def downloadYoutubeAudio(url, outputFile):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "no_call_home": True,
        "no_check_certificate": True,
        "format": "bestaudio/best", 
        "outtmpl": outputFile
    }

    attempts = 0
    max_attempts = 4
    while attempts < max_attempts:
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                dictMeta = ydl.extract_info(
                    url,
                    download=True)
                if (not os.path.exists(outputFile)):
                    raise Exception("Audio Download Failed")
                return outputFile, dictMeta['duration']
        except Exception as e:
            attempts += 1
            if attempts == max_attempts:
                raise Exception(f"Failed downloading audio from the following video/url for url {url}", e.args[0])
            time.sleep(1)
            continue
    return None

def speedUpAudio(tempAudioPath, outputFile, expected_duration=None):
    tempAudioPath, duration = get_asset_duration(tempAudioPath, False)
    if not expected_duration:
        if (duration > 57):
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', tempAudioPath, '-af', f'atempo={(duration/57):.5f}', outputFile])
        else:
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', tempAudioPath, outputFile])
    else:
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', tempAudioPath, '-af', f'atempo={(duration/expected_duration):.5f}', outputFile])
    if (os.path.exists(outputFile)):
        return outputFile

def ChunkForAudio(alltext, chunk_size=2500):
    alltext_list = alltext.split('.')
    chunks = []
    curr_chunk = ''
    for text in alltext_list:
        if len(curr_chunk) + len(text) <= chunk_size:
            curr_chunk += text + '.'
        else:
            chunks.append(curr_chunk)
            curr_chunk = text + '.'
    if curr_chunk:
        chunks.append(curr_chunk)
    return chunks


# Word times on Apple Silicon without torch (route/decisions/004). Override with SHORTGPT_WHISPER_MODEL.
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"
VOICE_LUFS = -14.0  # integrated loudness of the voice; YouTube plays shorts at about this level (decisions/004)
VOICE_TRUE_PEAK = -1.5


def audioToText(filename, language=None, initial_prompt=None):
    """Transcribe with word times: {'text', 'language', 'segments': [{'start', 'end', 'text', 'words': [{'text', 'start', 'end'}]}]}.
    `initial_prompt` takes the known script, so names and spelling follow it."""
    import mlx_whisper
    result = mlx_whisper.transcribe(str(filename), path_or_hf_repo=os.environ.get("SHORTGPT_WHISPER_MODEL") or WHISPER_MODEL,
                                    word_timestamps=True, language=language, initial_prompt=initial_prompt,
                                    condition_on_previous_text=False, verbose=None)
    return to_timed_words(result)


def to_timed_words(result):
    """mlx-whisper names a word «word» with a leading space; the caption code reads «text»."""
    segments = []
    for seg in result.get("segments", []):
        words = [{"text": w["word"].strip(), "start": float(w["start"]), "end": float(w["end"])}
                 for w in seg.get("words", []) if w["word"].strip()]
        segments.append({"start": float(seg["start"]), "end": float(seg["end"]), "text": seg["text"], "words": words})
    return {"text": result.get("text", "").strip(), "language": result.get("language"), "segments": segments}


def _norm_words(text):
    return re.findall(r"[\wё]+", text.lower().replace("ё", "е"))


def speech_match(script, heard):
    """Share of the script's words the recogniser heard, in order (0..1). Whisper writes numbers as digits,
    so number words and digits are left out on both sides."""
    def spoken(text):
        return [w for w in _norm_words(text) if not w.isdigit() and not NUMBER_WORD.match(w) and not ORDINAL_WORD.match(w)]
    a, b = spoken(script), spoken(heard)
    if not a:
        return 1.0
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()) / len(a)


# Russian cardinal number words (exact forms; «один/одна» left out: mostly not a number in speech).
NUMBER_WORD = re.compile(
    r"^(два|две|двух|двум|двумя|три|тр[её]х|тр[её]м|тремя|четыре|четыр[её]х|четырьмя|пять|пяти|пятью|шесть|шести|"
    r"семь|семи|восемь|восьми|девять|девяти|десять|десяти|\w+надцат(ь|и|ью)|(двадцат|тридцат)(ь|и|ью)|сорок|сорока|"
    r"(пять|шесть|семь|восемь)десят|(пяти|шести|семи|восьми)десяти|девяносто|девяноста|сто|ста|сотни|двести|двухсот|"
    r"триста|тр[её]хсот|четыреста|четыр[её]хсот|(пят|шест|сем|восем|девят)ьсот|(пяти|шести|семи|восьми|девяти)сот|"
    r"тысяч\w*|миллион\w*|миллиард\w*|полтора|полторы)$")


ORDINAL_WORD = re.compile(r"^(перв|втор|трет|четверт|пят|шест|седьм|восьм|девят|десят|\w+надцат|двадцат|тридцат|сороков|"
                          r"\w+десят|девяност|сот|\w+сот|тысячн|миллионн)(ый|ой|ая|ое|ого|ому|ом|ую|ые|ых|ым|ыми|ий|ья|ье|ьи|ьего|ьей|ьем)$")


def audio_seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def normalize_loudness(input_path, output_path, lufs=VOICE_LUFS, true_peak=VOICE_TRUE_PEAK):
    """Two-pass ffmpeg loudnorm: measure, then apply one linear gain (no pumping inside a phrase)."""
    target = f"I={lufs}:TP={true_peak}:LRA=11"
    probe = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(input_path), "-af",
                            f"loudnorm={target}:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, check=True).stderr
    m = json.loads(probe[probe.rindex("{"):probe.rindex("}") + 1])
    if not math.isfinite(float(m["input_i"])):
        raise Exception(f"The voice-over is silent, nothing to level: {input_path}")
    rate = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                           "-of", "csv=p=0", str(input_path)], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(input_path), "-af",
                    f"loudnorm={target}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                    f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
                    "-ar", rate or "44100", str(output_path)], check=True)
    return output_path


def getWordsPerSec(filename):
    a = audioToText(filename)
    return len(a['text'].split()) / a['segments'][-1]['end']


def getCharactersPerSec(filename):
    a = audioToText(filename)
    return len(a['text']) / a['segments'][-1]['end']

def run_background_audio_split(sound_file_path):
    try:
        # Run spleeter command
        # Get absolute path of sound file 
        output_dir = os.path.dirname(sound_file_path)
        command = f"spleeter separate -p spleeter:2stems -o '{output_dir}' '{sound_file_path}'"

        process = subprocess.run(command, shell=True, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        # If spleeter runs successfully, return the path to the background music file
        if process.returncode == 0:
            return os.path.join(output_dir, sound_file_path.split("/")[-1].split(".")[0], "accompaniment.wav")
        else:
            return None
    except Exception:
        # If spleeter crashes, return None
        return None
