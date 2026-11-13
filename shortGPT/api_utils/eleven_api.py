import time

import requests

API_BASE = "https://api.elevenlabs.io/v1/"
# Same model and voice settings as the owner's videogen narrator (checked 2026-11-13); override the model
# with ELEVENLABS_MODEL after reading the live list (GET /v1/models) — model ids change.
DEFAULT_MODEL = "eleven_multilingual_v2"
DEFAULT_SETTINGS = {"stability": 0.4, "similarity_boost": 0.75, "speed": 1.15}
RETRY_PAUSES_S = (2, 5)


class ElevenLabsAPI:
    """Text to speech by voice id. Needs only the text-to-speech permission on the key."""

    def __init__(self, api_key, model_id=DEFAULT_MODEL, voice_settings=None):
        self.api_key = api_key
        self.model_id = model_id
        self.voice_settings = voice_settings or DEFAULT_SETTINGS

    def _headers(self):
        return {"accept": "audio/mpeg", "xi-api-key": self.api_key, "Content-Type": "application/json"}

    def get_voices(self):
        """Name -> id of the account's voices (needs the voices_read permission; not used by generation)."""
        response = requests.get(API_BASE + "voices", headers={"xi-api-key": self.api_key}, timeout=30)
        response.raise_for_status()
        return {voice["name"]: voice["voice_id"] for voice in response.json()["voices"]}

    def get_remaining_characters(self):
        """Characters left on the plan (needs the user_read permission; not used by generation)."""
        response = requests.get(API_BASE + "user", headers={"xi-api-key": self.api_key}, timeout=30)
        response.raise_for_status()
        sub = response.json()["subscription"]
        return sub["character_limit"] - sub["character_count"]

    def generate_voice(self, text, voice_id, filename):
        """Write mp3 speech for text to filename. Retries only rate limits and server errors."""
        url = f"{API_BASE}text-to-speech/{voice_id}?output_format=mp3_44100_128"
        body = {"text": text, "model_id": self.model_id, "voice_settings": self.voice_settings}
        for pause_s in RETRY_PAUSES_S + (None,):
            response = requests.post(url, headers=self._headers(), json=body, timeout=120)
            if response.status_code == 200 and response.content:
                with open(filename, "wb") as f:
                    f.write(response.content)
                return filename
            if response.status_code not in (429, 500, 502, 503, 504) or pause_s is None:
                break
            time.sleep(pause_s)
        # The error body is ElevenLabs' JSON message; it never contains the key.
        raise Exception(f"ElevenLabs text-to-speech failed: HTTP {response.status_code} {response.text[:300]}")
