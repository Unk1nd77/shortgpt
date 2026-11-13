from shortGPT.api_utils.eleven_api import DEFAULT_MODEL, ElevenLabsAPI
from shortGPT.audio.voice_module import VoiceModule


class ElevenLabsVoiceModule(VoiceModule):
    """ElevenLabs voice by id. Credits are not checked up front: set a credit limit on the key instead."""

    def __init__(self, api_key, voice_id, model_id=DEFAULT_MODEL):
        self.voice_id = voice_id
        self.eleven_labs_api = ElevenLabsAPI(api_key, model_id=model_id)
        super().__init__()

    def update_usage(self):
        return None

    def get_remaining_characters(self):
        return None

    def generate_voice(self, text, outputfile):
        return self.eleven_labs_api.generate_voice(text=text, voice_id=self.voice_id, filename=outputfile)
