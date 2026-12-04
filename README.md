# 🚀🎬 ShortGPT 
## AI video automation framework
<p align="center">
  <a href="https://discord.gg/uERx39ru3R">
    <img src="https://dcbadge.vercel.app/api/server/uERx39ru3R?compact=true&style=flat">
  </a>
  <a href="https://star-history.com/#rayventura/shortgpt)">
    <img src="https://img.shields.io/github/stars/rayventura/shortgpt?style=social">
  </a>
  <a href="https://pypi.org/project/shortgpt/">
    <img src="https://static.pepy.tech/personalized-badge/shortgpt?period=month&units=international_system&left_color=blue&right_color=green&left_text=Downloads/month">
  </a>
  <a href="https://docs.shortgpt.ai/">
    <img src="https://img.shields.io/badge/docs-visit-blue">
  </a>  
</p>

<div align="center" style="border-radius: 20px;" width="18%">
    <img src="https://github.com/RayVentura/ShortGPT/assets/121462835/083c8dc3-bac5-42c1-a08d-3ff9686d18c5" alt="ShortGPT-logo" style="border-radius: 20px;" width="18%"/>
</div>
<div align="center">
  <a href="https://discord.gg/uERx39ru3R">
    <img src="https://img.shields.io/discord/1126042224979886160?color=7289da&logo=discord&logoColor=blue&labelColor=white&color=cyan" alt="Join our Discord" height="34">
  </a>
</div>

<div align="center">
⚡ Automating video and short content creation with AI ⚡
</div>
</br>

Follow the installation steps below for running the web app locally (running the google Colab is highly recommanded). 
Please read "installation-notes.md" for more details.
## 🎥 Showcase ([Full video on YouTube](https://youtu.be/hpoSHq-ER8U))

https://github.com/RayVentura/ShortGPT/assets/121462835/a802faad-0fd7-4fcb-aa82-6365c27ea5fe
## 🎥 Voice Dubbing


https://github.com/RayVentura/ShortGPT/assets/121462835/06f51b2d-f8b1-4a23-b299-55e0e18902ef

## 🌟 Show Your Support
We hope you find ShortGPT helpful! If you do, let us know by giving us a star ⭐ on the repo. It's easy, just click on the 'Star' button at the top right of the page. Your support means a lot to us and keeps us motivated to improve and expand ShortGPT. Thank you and happy content creating! 🎉 

[![GitHub star chart](https://img.shields.io/github/stars/rayventura/shortgpt?style=social)](https://github.com/RayVentura/ShortGPT/stargazers)
## 🛠️ How it works
![alt text](https://github.com/RayVentura/ShortGPT/assets/121462835/fcee74d4-f856-4481-949f-244558bf3bfa)
## 📝 Introduction to ShortGPT 
ShortGPT is a powerful framework for automating content creation. It simplifies video creation, footage sourcing, voiceover synthesis, and editing tasks. Of the most popular use-cases of ShortGPT is youtube automation and Tiktok creativity program automation.

- 🎞️ **Automated editing framework**: Streamlines the video creation process with an LLM oriented video editing language.

- 📃 **Scripts and Prompts**: Provides ready-to-use scripts and prompts for various LLM automated editing processes.

- 🗣️ **Voiceover / Content Creation**: Supports multiple languages including English 🇺🇸, Spanish 🇪🇸, Arabic 🇦🇪, French 🇫🇷, Polish 🇵🇱, German 🇩🇪, Italian 🇮🇹, Portuguese 🇵🇹, Russian 🇷🇺, Mandarin Chinese 🇨🇳, Japanese 🇯🇵, Hindi 🇮🇳,Korean 🇰🇷, and way over 30 more languages (with EdgeTTS)

- 🔗 **Caption Generation**: Automates the generation of video captions.

- 🌐🎥 **Asset Sourcing**: Sources images and video footage from the internet, connecting with the web and the Pixabay API as necessary.

- 🧠 **Memory and persistency**: Ensures long-term persistency of automated editing variables with TinyDB.

## This fork

A revived fork of [RayVentura/ShortGPT](https://github.com/RayVentura/ShortGPT) (MIT, © 2024 Ray Ventura), for personal use
on a Mac. Changes: Python 3.13 with `uv`, dependencies without known vulnerabilities, a one-command terminal entry
instead of the Gradio web UI, OpenRouter for LLM calls; the narrator script is written from story facts by the rules of
the owner's videogen project; ElevenLabs voice by id (edge-tts as a free option) levelled to −14 LUFS; word times with
mlx-whisper (no torch); captions are the script's own words, Cyrillic font; real footage: a YouTube moment per shot
(yt-dlp ≤720p, the model picks the frame and the framing from contact sheets), cut by the words — a shot per clause,
mean ≈2.2 s; Pixabay stock clips as a fallback (Pexels stopped issuing keys); the hanging YouTube-metadata step removed.
A video costs ≈ $0.07 (voice ≈ $0.06, model ≈ $0.01) and takes ≈3.5 min.
The Colab notebook, Docker image and docs site of the original are not maintained here. Plan and state: `ROUTE.md`.

## Quick start (macOS)

Needs [`uv`](https://docs.astral.sh/uv/), `ffmpeg` and `deno` (yt-dlp solves YouTube's challenge with it):
`brew install uv ffmpeg deno`. Apple Silicon only (mlx-whisper).

```bash
uv sync
uv run pytest -q          # offline check: renders a test video without keys
```

Create `.env` in the project folder:

```bash
OPENROUTER_API_KEY=...    # https://openrouter.ai/keys — set a credit limit; model: SHORTGPT_MODEL (default anthropic/claude-haiku-5.5)
PIXABAY_API_KEY=...       # log in at pixabay.com, the key is shown on https://pixabay.com/api/docs/ — free
ELEVENLABS_API_KEY=...    # https://elevenlabs.io — text-to-speech permission is enough; set a credit limit (~$0.06 per video)
# optional: ELEVENLABS_VOICE_ID (default: «Dmitry» kwajW3Xh5svCeKU5ky2S), ELEVENLABS_MODEL (default eleven_multilingual_v2)
```

Make a vertical video from the facts of a story (Russian by default; the model writes the narrator script):

```bash
uv run shortgpt -f story.txt
uv run shortgpt --as-is -f script.txt                    # voice this text exactly as written
uv run shortgpt -f story.txt --tts edge --voice female   # free edge-tts voice, often throttled
uv run shortgpt --resume <id>                            # continue a run that stopped, without paying again
```

The video lands in `videos/`, with a `.txt` next to it: the script, where every shot comes from, and the price.

## Framework overview

- 🎬 The `ContentShortEngine` is designed for creating shorts, handling tasks from script generation to final rendering, including adding YouTube metadata.

- 🎥 The `ContentVideoEngine` is ideal for longer videos, taking care of tasks like generating audio, automatically sourcing background video footage, timing captions, and preparing background assets.

- 🗣️ The `ContentTranslationEngine` is designed to dub and translate entire videos, from mainstream languages to more specific target languages. It takes a video file, or youtube link, transcribe it's audio, translates the content, voices it in a target language, adds captions , and gives back a new video, in a totally different language.

- 🎞️ The automated `EditingEngine`, using Editing Markup Language and JSON, breaks down the editing process into manageable and customizable blocks, comprehensible to Large Language Models.

💡 ShortGPT offers customization options to suit your needs, from language selection to watermark addition.

🔧 As a framework, ShortGPT is adaptable and flexible, offering the potential for efficient, creative content creation.

More documentation incomming, please be patient.


## Technologies Used

ShortGPT utilizes the following technologies to power its functionality:

- **Moviepy**: Moviepy is used for video editing, allowing ShortGPT to make video editing and rendering

- **Openai**: Openai is used for automating the entire process, including generating scripts and prompts for LLM automated editing processes.

- **ElevenLabs**: ElevenLabs is used for voice synthesis, supporting multiple languages for voiceover creation.

- **EdgeTTS**: Microsoft's FREE EdgeTTS is used for voice synthesis, supporting way many more language than ElevenLabs currently.

- **Pixabay**: Pixabay is used for sourcing background footage, allowing ShortGPT to connect with the web and access a wide range of images and videos.

- **Bing Image**: Bing Image is used for sourcing images, providing a comprehensive database for ShortGPT to retrieve relevant visuals.

These technologies work together to provide a seamless and efficient experience in automating video and short content creation with AI.

## 💁 Contributing

As an open-source project in a rapidly developing field, we are extremely open to contributions, whether it would be in the form of a new feature, improved infrastructure, or better documentation.
<p align="center">
  <a href="https://star-history.com/#RayVentura/ShortGPT&Date">
    <img src="https://api.star-history.com/svg?repos=RayVentura/ShortGPT&type=Date" alt="Star History Chart">
  </a>
</p>

## Как ведётся работа (этот форк)

Форк [RayVentura/ShortGPT](https://github.com/RayVentura/ShortGPT). Своя работа идёт только в `origin`
(`Unk1nd77/shortgpt`); в `upstream` ничего не отправляется — ни push, ни pull request. Из `upstream` только читаем
(`git fetch upstream`). Ведёт один человек: законченное изменение — отдельный коммит, версии — аннотированные теги
`vX.Y.Z`, временные ветки и worktree после работы удаляются.

## Как ведётся работа

Форк [RayVentura/ShortGPT](https://github.com/RayVentura/ShortGPT). Своя работа идёт только в `origin`
(`Unk1nd77/shortgpt`); в `upstream` ничего не отправляется — ни push, ни pull request. Из `upstream` только читаем
(`git fetch upstream`).

- Главная ветка здесь — `revive` (вместо `main`); `stable` — прежняя рабочая линия, не развивается.
- Мелкое законченное изменение — отдельный коммит в `revive`; большая переделка — в короткой ветке и pull request в `revive`.
- Версии — аннотированные теги `vX.Y.Z` с описанием.
- Push, слияние и выкладка — только по команде владельца и после того, как прошли проверки.
- Временные ветки и worktree после работы удаляются.
