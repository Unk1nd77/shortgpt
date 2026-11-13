import difflib
import re

def getSpeechBlocks(whispered, silence_time=0.8):
    text_blocks, (st, et, txt) = [], (0,0,"")
    for i, seg in enumerate(whispered['segments']):
        if seg['start'] - et > silence_time:
            if txt: text_blocks.append([[st, et], txt])
            (st, et, txt) = (seg['start'], seg['end'], seg['text'])
        else: 
            et, txt = seg['end'], txt + seg['text']

    if txt: text_blocks.append([[st, et], txt]) # For last text block

    return text_blocks

def cleanWord(word):
    return re.sub(r'[^\w\s\-_"\'\']', '', word)

def interpolateTimeFromDict(word_position, d):
    for key, value in d.items():
        if key[0] <= word_position <= key[1]:
            return value
    return None

def getTimestampMapping(whisper_analysis):
    index = 0
    locationToTimestamp = {}
    for segment in whisper_analysis['segments']:
        for word in segment['words']:
            newIndex = index + len(word['text'])+1
            locationToTimestamp[(index, newIndex)] = word['end']
            index = newIndex
    return locationToTimestamp


def splitWordsBySize(words, maxCaptionSize):
    halfCaptionSize = maxCaptionSize / 2
    captions = []
    while words:
        caption = words[0]
        words = words[1:]
        while words and len(caption + ' ' + words[0]) <= maxCaptionSize:
            caption += ' ' + words[0]
            words = words[1:]
            if len(caption) >= halfCaptionSize and words:
                break
        captions.append(caption)
    return captions

def getCaptionsWithTime(transcriptions, maxCaptionSize=15, considerPunctuation=True):
    time_splits = []
    current_caption = []
    current_length = 0
    
    # Ensure we only work with transcriptions that have word-level timing
    segments = [seg for seg in transcriptions['segments'] if 'words' in seg]
    
    # Flatten all words from all segments
    all_words = []
    for segment in segments:
        all_words.extend(segment['words'])
    
    for i, word in enumerate(all_words):
        word_text = word['text']
        
        # Check if this word would exceed maxCaptionSize
        new_length = current_length + len(word_text) + (1 if current_caption else 0)
        
        # Determine if we should split here
        should_split = (
            new_length > maxCaptionSize or
            (considerPunctuation and word_text.rstrip('.,!?') != word_text and current_caption) or
            i == len(all_words) - 1 or
            len(current_caption) >= 5
        )
        
        # Add word to current caption if we're not splitting yet
        if not should_split:
            current_caption.append(word_text)
            current_length = new_length
            continue
            
        # Handle the split
        if current_caption:
            # Add current word if this is the last one
            if i == len(all_words) - 1 and new_length <= maxCaptionSize:
                current_caption.append(word_text)
                
            caption_text = ' '.join(current_caption)
            start_time = all_words[i - len(current_caption)]['start']
            end_time = word['end'] if word_text in current_caption else all_words[i - 1]['end']
            time_splits.append(((start_time, end_time), caption_text))
            
        # Handle current word if it wasn't added to the previous caption
        if word_text not in current_caption and i == len(all_words) - 1:
            time_splits.append(((word['start'], word['end']), word_text))
            
        # Reset for next caption
        current_caption = []
        current_length = 0
        
        # Start new caption with current word if it wasn't the last one
        if i < len(all_words) - 1:
            current_caption.append(word_text)
            current_length = len(word_text)
    
    return time_splits

def _norm(word):
    return re.sub(r"[^\w]", "", word.lower()).replace("ё", "е")


def _spread(words, start, end):
    """Times for words inside [start, end], each word's share by its length."""
    end = max(end, start)
    total = sum(len(w) for w in words) or 1
    out, t = [], start
    for w in words:
        dt = (end - start) * len(w) / total
        out.append({"text": w, "start": round(t, 3), "end": round(t + dt, 3)})
        t += dt
    return out


def align_to_script(whisper_analysis, script, audio_end=None):
    """The script's own words, each with a time taken from the recogniser's words.
    The recogniser only gives the timing: a misheard word («Падрио» for «под Рио») never reaches the captions."""
    heard = [w for seg in whisper_analysis["segments"] for w in seg.get("words", [])]
    said = [w for w in script.split() if _norm(w)]  # a lone «—» or «...» is not a word to show
    if not heard:
        raise Exception("The recogniser heard no words in the voice-over")
    matcher = difflib.SequenceMatcher(None, [_norm(w) for w in said], [_norm(w["text"]) for w in heard], autojunk=False)
    timed = [None] * len(said)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                timed[i1 + k] = {"text": said[i1 + k], "start": heard[j1 + k]["start"], "end": heard[j1 + k]["end"]}
        elif tag == "replace":
            for k, w in enumerate(_spread(said[i1:i2], heard[j1]["start"], heard[j2 - 1]["end"])):
                timed[i1 + k] = w
    # script words nobody heard share the gap between their heard neighbours
    i = 0
    while i < len(timed):
        if timed[i] is not None:
            i += 1
            continue
        j = i
        while j < len(timed) and timed[j] is None:
            j += 1
        start = timed[i - 1]["end"] if i else 0.0
        end = timed[j]["start"] if j < len(timed) else max(start, heard[-1]["end"])
        if end <= start:
            end = start + 0.25 * (j - i)
        timed[i:j] = _spread(said[i:j], start, end)
        i = j
    # Whisper's word times sometimes step back; captions and clips need them in order and inside the voice-over.
    prev_end = 0.0
    for w in timed:
        w["start"] = max(w["start"], prev_end)
        w["end"] = max(w["end"], w["start"])
        if audio_end is not None:
            w["start"], w["end"] = min(w["start"], audio_end), min(w["end"], audio_end)
        prev_end = w["end"]
    return timed


def captions_from_words(words, max_chars=15, join_gap_s=0.35):
    """Group timed words into captions of up to `max_chars` characters. A caption never runs over a sentence end;
    after a comma it breaks once it is half full. A short silence (< join_gap_s) keeps the caption on screen."""
    groups, current = [], []
    for w in words:
        if current and len(" ".join(x["text"] for x in current + [w])) > max_chars:
            groups.append(current)
            current = []
        current.append(w)
        text = " ".join(x["text"] for x in current)
        last = w["text"].rstrip("»\"')")[-1:]
        if last in (".", "!", "?", "…") or (last in (",", ":", ";") and len(text) >= max_chars / 2):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    captions = [[[g[0]["start"], g[-1]["end"]], " ".join(x["text"] for x in g)] for g in groups]
    for prev, nxt in zip(captions, captions[1:]):
        if 0 <= nxt[0][0] - prev[0][1] < join_gap_s:
            prev[0][1] = nxt[0][0]
    return captions
