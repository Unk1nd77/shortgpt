import asyncio
import os
import time

import edge_tts

from shortGPT.audio.voice_module import VoiceModule
from shortGPT.config.languages import (EDGE_TTS_VOICENAME_MAPPING,
                                       LANGUAGE_ACRONYM_MAPPING, Language)


RETRY_PAUSES_S = (2, 5, 10)


class EdgeTTSVoiceModule(VoiceModule):
    def __init__(self, voiceName):
        self.voiceName = voiceName
        super().__init__()

    def update_usage(self):
        return None

    def get_remaining_characters(self):
        return 999999999999

    def generate_voice(self, text, outputfile):
        # The edge-tts service intermittently returns no audio (rany2/edge-tts#473, open on 2026-11-13):
        # retry a bounded number of times, then fail loudly instead of passing on an empty file.
        last_error = None
        for attempt, pause_s in enumerate(RETRY_PAUSES_S + (None,), start=1):
            try:
                asyncio.run(self.async_generate_voice(text, outputfile))
            except Exception as e:
                last_error = e
            if os.path.exists(outputfile) and os.path.getsize(outputfile) > 0:
                return outputfile
            if pause_s is None:
                break
            print(f"edge-tts returned no audio for voice {self.voiceName} (attempt {attempt}), retrying in {pause_s}s")
            time.sleep(pause_s)
        raise Exception(f"edge-tts returned no audio for voice {self.voiceName} after {attempt} attempts; "
                        f"the service may be throttling, try again later or use the other voice (--voice). "
                        f"Last error: {last_error}")

    async def async_generate_voice(self, text, outputfile):
        try:
            communicate = edge_tts.Communicate(text, self.voiceName)
            with open(outputfile, "wb") as file:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        file.write(chunk["data"])
        except Exception as e:
            print("Error generating audio using edge_tts", e)
            raise Exception("An error happened during edge_tts audio generation, no output audio generated", e)
        return outputfile
