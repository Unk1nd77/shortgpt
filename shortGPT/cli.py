"""shortgpt — make a vertical video from a story in one command.

    uv run shortgpt "Факты истории..."        # the narrator script is written by the model (videogen script_rules)
    uv run shortgpt --as-is -f script.txt     # voice this text exactly as written
    uv run shortgpt -f story.txt [--tts edge --voice female] [--language Russian]
    uv run shortgpt --resume <id>     # continue a run that stopped, without paying again for finished steps

Clips: a real YouTube moment per phrase (yt-dlp; the model picks the frame from contact sheets), a Pixabay stock
clip where YouTube has none. Needs ffmpeg, deno (yt-dlp solves YouTube's challenge with it) and in .env:
OPENROUTER_API_KEY (script, searches, frame picking), PIXABAY_API_KEY (stock clips),
ELEVENLABS_API_KEY (voice; optional ELEVENLABS_VOICE_ID, ELEVENLABS_MODEL). `--tts edge` uses the free edge-tts voice.
Optional: SHORTGPT_SCRIPT_MODEL (OpenRouter model for the script), SHORTGPT_PICK_MODEL (frame picking),
SHORTGPT_WHISPER_MODEL (word times).
The script, the source of every clip and the price of the video are saved next to it as a .txt file.
"""
import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_KEYS = ("PIXABAY_API_KEY",)
TTS_KEYS = {"elevenlabs": ("ELEVENLABS_API_KEY",), "edge": ()}
# «Dmitry» from the ElevenLabs Voice Library — the narrator chosen by ear in the owner's videogen (2026-11-01).
DEFAULT_ELEVENLABS_VOICE_ID = "kwajW3Xh5svCeKU5ky2S"
LLM_KEYS = ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY")


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="shortgpt", description="Story text -> vertical video (voice, captions, real YouTube clips).")
    parser.add_argument("text", nargs="?", help="the story (facts); or use -f")
    parser.add_argument("-f", "--file", type=Path, help="read the story from this file")
    parser.add_argument("--as-is", action="store_true", help="voice the text exactly as written, no script writing")
    parser.add_argument("--language", default="Russian", help="language of the text and voice (default: Russian)")
    parser.add_argument("--tts", choices=("elevenlabs", "edge"), default="elevenlabs",
                        help="voice engine: elevenlabs (paid, reliable; default) or edge (free edge-tts, often throttled)")
    parser.add_argument("--voice", choices=("male", "female"), default="male", help="edge-tts voice gender (default: male)")
    parser.add_argument("--resume", metavar="ID", help="continue the run with this id (printed when a run fails)")
    args = parser.parse_args(argv)
    if args.file:
        args.text = args.file.expanduser().resolve().read_text(encoding="utf-8")
    if args.resume:
        return args
    if not args.text or not args.text.strip():
        parser.error("give the story text as an argument or with -f FILE")
    args.text = args.text.strip()
    return args


def missing_keys(environ, tts="elevenlabs"):
    missing = [k for k in REQUIRED_KEYS + TTS_KEYS[tts] if not environ.get(k)]
    if not any(environ.get(k) for k in LLM_KEYS):
        missing.append(" or ".join(LLM_KEYS))
    return missing


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)  # resolve -f before changing directory
    os.chdir(PROJECT_ROOT)  # the engine uses paths relative to the project (.env, fonts/, .database/, videos/)

    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    missing = missing_keys(os.environ, args.tts)
    if missing:
        print("Missing in .env: " + ", ".join(missing), file=sys.stderr)
        return 2

    from shortGPT.api_utils.eleven_api import DEFAULT_MODEL
    from shortGPT.audio.edge_voice_module import EdgeTTSVoiceModule
    from shortGPT.audio.eleven_voice_module import ElevenLabsVoiceModule
    from shortGPT.config.languages import EDGE_TTS_VOICENAME_MAPPING, Language
    from shortGPT.engine.content_video_engine import ContentVideoEngine

    try:
        language = Language(args.language)
    except ValueError:
        print(f"Unknown language: {args.language}", file=sys.stderr)
        return 2
    if args.tts == "elevenlabs":
        voice = ElevenLabsVoiceModule(os.environ["ELEVENLABS_API_KEY"],
                                      os.environ.get("ELEVENLABS_VOICE_ID") or DEFAULT_ELEVENLABS_VOICE_ID,
                                      os.environ.get("ELEVENLABS_MODEL") or DEFAULT_MODEL)
    else:
        voice = EdgeTTSVoiceModule(EDGE_TTS_VOICENAME_MAPPING[language][args.voice])
    text = args.text or ""
    engine = ContentVideoEngine(voiceModule=voice, script=text if args.as_is else "", story="" if args.as_is else text,
                                id=args.resume or "", isVerticalFormat=True, language=language,
                                script_in_target_language=True)
    engine.set_logger(lambda message: print(message, flush=True))  # script checks and the speech check are shown
    try:
        for _step, message in engine.makeContent():
            print(message, flush=True)
    except Exception as e:
        print(f"Failed: {e}\nContinue with: uv run shortgpt --resume {engine.id}", file=sys.stderr)
        return 1
    print(PROJECT_ROOT / engine.get_video_output_path())
    return 0


if __name__ == "__main__":
    sys.exit(main())
