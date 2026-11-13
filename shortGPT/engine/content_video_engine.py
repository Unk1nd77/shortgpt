import datetime
import os
import re
import shutil

from shortGPT.api_utils.pixabay_api import getBestVideo
from shortGPT.audio import audio_utils
from shortGPT.audio.audio_duration import get_asset_duration
from shortGPT.audio.voice_module import VoiceModule
from shortGPT.config.asset_db import AssetDatabase
from shortGPT.config.languages import LANGUAGE_ACRONYM_MAPPING, Language
from shortGPT.editing_framework.editing_engine import (EditingEngine,
                                                       EditingStep)
from shortGPT.editing_utils import captions
from shortGPT.editing_utils.handle_videos import make_vertical_clip
from shortGPT.engine.abstract_content_engine import AbstractContentEngine
from shortGPT.gpt import gpt_editing, gpt_translate, story_script


# The default caption font (LuckiestGuy) has no Cyrillic glyphs; Roboto-Bold does (checked 2026-11-13).
CYRILLIC_CAPTION_FONT = "fonts/Roboto-Bold.ttf"
CYRILLIC_LANGUAGES = {Language.RUSSIAN.value, Language.UKRAINIAN.value}
SPEECH_MATCH_MIN = 0.9  # share of script words the recogniser must hear; below it the voice or the timing is suspect


def fill_missing_clips(timed_urls):
    """A segment with no clip reuses its nearest neighbour's clip; no clip at all is an error raised here,
    before the step is marked done, so --resume searches again instead of rendering an empty path."""
    found = [url for _t, url in timed_urls if url]
    if not found:
        raise Exception("No stock clips found for any segment (check PIXABAY_API_KEY and the search queries)")
    filled, last = [], None
    for times, url in timed_urls:
        last = url or last
        filled.append([times, url or last])
    first = found[0]
    return [[times, url or first] for times, url in filled]


class ContentVideoEngine(AbstractContentEngine):

    def __init__(self, voiceModule: VoiceModule, script: str, background_music_name="", id="",
                 watermark=None, isVerticalFormat=False, language: Language = Language.ENGLISH,
                 script_in_target_language=False, story=""):
        """Give `script` to voice a text as is, or `story` (facts) to have the narrator script written first."""
        super().__init__(id, "general_video", language, voiceModule)
        if not id:
            if story:
                self._db_story = story
            if (watermark):
                self._db_watermark = watermark
            if background_music_name:
                self._db_background_music_name = background_music_name
            self._db_script = script
            self._db_format_vertical = isVerticalFormat
            self._db_script_in_target_language = script_in_target_language

        self.stepDict = {
            1:  self._writeScript,
            2:  self._generateTempAudio,
            3:  self._levelAudio,
            4:  self._timeCaptions,
            5:  self._generateVideoSearchTerms,
            6:  self._generateVideoUrls,
            7:  self._chooseBackgroundMusic,
            8:  self._prepareBackgroundAssets,
            9: self._prepareCustomAssets,
            10: self._editAndRenderShort,
            11: self._moveToVideosFolder
        }

    def _writeScript(self):
        if self._db_script:
            return
        if not self._db_story:
            raise Exception("Nothing to voice: give a story or a ready script")
        result = story_script.write_script(self._db_story, log=self.logger)
        self._db_script_in_target_language = True  # set before the script: a crash in between must not translate it
        self._db_script = result["script"]
        self._db_script_stance = result["stance"]
        self._db_script_retelling = result["retelling"]
        self._db_script_problems = result["problems"]
        self.logger("Script: " + result["script"])
        if result["problems"]:
            self.logger("Script still breaks counted rules: " + "; ".join(result["problems"]))

    def _generateTempAudio(self):
        if not self._db_script:
            raise NotImplementedError("generateScript method must set self._db_script.")
        if (self._db_temp_audio_path):
            return
        self.verifyParameters(text=self._db_script)
        script = self._db_script
        # Records made before this flag existed have no value: None -> translate, as before.
        if self._db_language != Language.ENGLISH.value and not (self._db_script_in_target_language or False):
            self._db_translated_script = gpt_translate.translateContent(script, self._db_language)
            script = self._db_translated_script
        self._db_temp_audio_path = self.voiceModule.generate_voice(
            script, self.dynamicAssetDir + "temp_audio_path.wav")

    def _levelAudio(self):
        if (self._db_audio_path):
            return
        self.verifyParameters(tempAudioPath=self._db_temp_audio_path)
        # The voice comes out of the TTS at about -25 LUFS; level it so the short is as loud as others (decisions/004).
        self._db_audio_path = audio_utils.normalize_loudness(self._db_temp_audio_path, self.dynamicAssetDir + "voice_level.wav")

    def _timeCaptions(self):
        self.verifyParameters(audioPath=self._db_audio_path)
        spoken = self._db_translated_script or self._db_script  # the text that was actually voiced
        # No script as a prompt: the recogniser must hear the voice on its own, or the speech check proves nothing.
        whisper_analysis = audio_utils.audioToText(self._db_audio_path, language=LANGUAGE_ACRONYM_MAPPING.get(Language(self._db_language)))
        self._db_speech_match = round(audio_utils.speech_match(spoken, whisper_analysis["text"]), 3)
        self.logger(f"Speech check: {self._db_speech_match:.0%} of the script heard")
        if self._db_speech_match < SPEECH_MATCH_MIN:
            self.logger(f"WARNING: the recogniser heard only {self._db_speech_match:.0%} of the script. Heard: {whisper_analysis['text']}")
        max_len = 15
        if not self._db_format_vertical:
            max_len = 30
        # Caption text is the script itself; the recogniser only gives each word its time.
        self._db_timed_captions = captions.captions_from_words(
            captions.align_to_script(whisper_analysis, spoken, audio_end=audio_utils.audio_seconds(self._db_audio_path)),
            max_chars=max_len)

    def _generateVideoSearchTerms(self):
        self.verifyParameters(captionsTimed=self._db_timed_captions)
        # Returns a list of pairs of timing (t1,t2) + 3 search video queries, such as: [[t1,t2], [search_query_1, search_query_2, search_query_3]]
        self._db_timed_video_searches = gpt_editing.getVideoSearchQueriesTimed(self._db_timed_captions)

    def _generateVideoUrls(self):
        timed_video_searches = self._db_timed_video_searches
        self.verifyParameters(captionsTimed=timed_video_searches)
        timed_video_urls = []
        used_links = []
        for i, ((t1, t2), search_terms) in enumerate(timed_video_searches):
            url = ""
            for query in reversed(search_terms):
                url = getBestVideo(query, orientation_landscape=not self._db_format_vertical, used_vids=used_links,
                                   min_duration_s=t2 - t1)
                if url:
                    break
            if url and self._db_format_vertical:
                # Stock clips are mostly horizontal: crop each to 1080x1920 so the canvas stays vertical.
                url = make_vertical_clip(url, f"{self.dynamicAssetDir}clip_{i:02d}.mp4", max_duration_s=(t2 - t1) + 1)
            timed_video_urls.append([[t1, t2], url])
        self._db_timed_video_urls = fill_missing_clips(timed_video_urls)

    def _chooseBackgroundMusic(self):
        if self._db_background_music_name:
            self._db_background_music_url = AssetDatabase.get_asset_link(self._db_background_music_name)

    def _prepareBackgroundAssets(self):
        self.verifyParameters(voiceover_audio_url=self._db_audio_path)
        if not self._db_voiceover_duration:
            self.logger("Rendering short: (1/4) preparing voice asset...")
            self._db_audio_path, self._db_voiceover_duration = get_asset_duration(
                self._db_audio_path, isVideo=False)

    def _prepareCustomAssets(self):
        self.logger("Rendering short: (3/4) preparing custom assets...")
        pass

    def _editAndRenderShort(self):
        self.verifyParameters(
            voiceover_audio_url=self._db_audio_path)

        outputPath = self.dynamicAssetDir+"rendered_video.mp4"
        if not (os.path.exists(outputPath)):
            self.logger("Rendering short: Starting automated editing...")
            videoEditor = EditingEngine()
            videoEditor.addEditingStep(EditingStep.ADD_VOICEOVER_AUDIO, {
                                       'url': self._db_audio_path})
            if (self._db_background_music_url):
                videoEditor.addEditingStep(EditingStep.ADD_BACKGROUND_MUSIC, {'url': self._db_background_music_url,
                                                                              'loop_background_music': self._db_voiceover_duration,
                                                                              "volume_percentage": 0.08})
            for (t1, t2), video_url in self._db_timed_video_urls:
                videoEditor.addEditingStep(EditingStep.ADD_BACKGROUND_VIDEO, {'url': video_url,
                                                                              'set_time_start': t1,
                                                                              'set_time_end': t2})
            if (self._db_format_vertical):
                caption_type = EditingStep.ADD_CAPTION_SHORT_ARABIC if self._db_language == Language.ARABIC.value else EditingStep.ADD_CAPTION_SHORT
            else:
                caption_type = EditingStep.ADD_CAPTION_LANDSCAPE_ARABIC if self._db_language == Language.ARABIC.value else EditingStep.ADD_CAPTION_LANDSCAPE

            caption_font = {'font': CYRILLIC_CAPTION_FONT} if self._db_language in CYRILLIC_LANGUAGES else {}
            for (t1, t2), text in self._db_timed_captions:
                videoEditor.addEditingStep(caption_type, {'text': text.upper(),
                                                          'set_time_start': t1,
                                                          'set_time_end': t2,
                                                          **caption_font})

            videoEditor.renderVideo(outputPath, logger= self.logger if self.logger is not self.default_logger else None)

        self._db_video_path = outputPath

    def _moveToVideosFolder(self):
        super()._moveToVideosFolder()
        # The script next to the video, so it can be read without opening the database.
        notes = [self._db_script]
        if self._db_script_stance:
            notes.append("Позиция: " + self._db_script_stance)
        if self._db_speech_match is not None:
            notes.append(f"Распознано: {self._db_speech_match:.0%} слов сценария")
        if self._db_script_problems:
            notes.append("Нарушены счётные правила: " + "; ".join(self._db_script_problems))
        with open(os.path.splitext(self._db_video_path)[0] + ".txt", "w", encoding="utf-8") as f:
            f.write("\n\n".join(notes) + "\n")
