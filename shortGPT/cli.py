"""shortgpt — make a vertical video from a ready story text in one command.

    uv run shortgpt "Текст истории..."
    uv run shortgpt -f story.txt [--voice female] [--language Russian]
    uv run shortgpt --resume <id>     # continue a run that stopped, without paying again for finished steps

Needs ffmpeg, OPENROUTER_API_KEY (search queries for clips) and PIXABAY_API_KEY (stock clips) in .env.
"""
import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_KEYS = ("PIXABAY_API_KEY",)
LLM_KEYS = ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY")


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="shortgpt", description="Story text -> vertical video (voice, captions, stock clips).")
    parser.add_argument("text", nargs="?", help="story text; or use -f")
    parser.add_argument("-f", "--file", type=Path, help="read the story text from this file")
    parser.add_argument("--language", default="Russian", help="language of the text and voice (default: Russian)")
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


def missing_keys(environ):
    missing = [k for k in REQUIRED_KEYS if not environ.get(k)]
    if not any(environ.get(k) for k in LLM_KEYS):
        missing.append(" or ".join(LLM_KEYS))
    return missing


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)  # resolve -f before changing directory
    os.chdir(PROJECT_ROOT)  # the engine uses paths relative to the project (.env, fonts/, .database/, videos/)

    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    missing = missing_keys(os.environ)
    if missing:
        print("Missing in .env: " + ", ".join(missing), file=sys.stderr)
        return 2

    from shortGPT.audio.edge_voice_module import EdgeTTSVoiceModule
    from shortGPT.config.languages import EDGE_TTS_VOICENAME_MAPPING, Language
    from shortGPT.engine.content_video_engine import ContentVideoEngine

    try:
        language = Language(args.language)
    except ValueError:
        print(f"Unknown language: {args.language}", file=sys.stderr)
        return 2
    voice = EdgeTTSVoiceModule(EDGE_TTS_VOICENAME_MAPPING[language][args.voice])
    engine = ContentVideoEngine(voiceModule=voice, script=args.text or "", id=args.resume or "", isVerticalFormat=True,
                                language=language, script_in_target_language=True)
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
