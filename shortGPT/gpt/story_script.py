"""Story facts -> Russian narrator script by the owner's videogen `script_rules` (prompt_templates/story_script.yaml).

The model writes; a program counts what can be counted (no dashes, length, sentence lengths, fragments, numbers,
a first-person stance) and sends the script back with the problems, up to MAX_REWRITES times.
"""
import json
import os
import re
import statistics

from shortGPT.audio.audio_utils import NUMBER_WORD
from shortGPT.gpt import gpt_utils

MAX_REWRITES = 4  # a rewrite costs ≈ $0.003 on claude-haiku-5.5; the voice is paid once, after the script
WORDS_MIN, WORDS_MAX = 100, 130          # rule 24 asks 110–125; a few words either side is not a beat
MEDIAN_MIN, MEDIAN_MAX = 8, 12           # rule 21
FRAGMENT_WORDS, FRAGMENT_SHARE = 4, 0.125  # rule 21: ≤ 4 words, at most 12 % of sentences (one in eight)
NUMBERS_MAX = 4                          # rule 21
DASH = re.compile(r"[—–]|\s-\s|^-|-$")
ASIDES_MIN = 2                           # rule 21: 2–3 asides
ASIDE = re.compile(r"(?<![\w-])(кстати|если что|по сути|представьте|как вы знаете|напомню|между прочим|кто не в курсе|"
                   r"честно говоря|к слову|по факту|на минуточку|прикиньте)(?![\w-])", re.IGNORECASE)
# a first-person pronoun, or a first-person verb as in rule 1's own example «по-другому объяснить не могу»
FIRST_PERSON = re.compile(r"(?<![\w-])(я|мне|меня|мной|мой|моя|моё|мое|мои|по-моему|по мне|могу|скажу|считаю|думаю|"
                          r"понимаю|признаюсь|сказал бы|честно скажу)(?![\w-])", re.IGNORECASE)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]


def words(text):
    return re.findall(r"\w[\w-]*", text)


def count_numbers(text):
    """Digits and runs of number words each count as one number («восемьдесят тысяч» = 1)."""
    count, in_run = 0, False
    for w in words(text.lower()):
        is_num = w.isdigit() or bool(NUMBER_WORD.match(w))
        if is_num and not in_run:
            count += 1
        in_run = is_num
    return count


def script_stats(text):
    sents = sentences(text)
    lengths = [len(words(s)) for s in sents]
    return {
        "words": sum(lengths),
        "chars": len(text),
        "sentences": len(sents),
        "median_words": statistics.median(lengths) if lengths else 0,
        "fragments": sum(1 for n in lengths if n <= FRAGMENT_WORDS),
        "numbers": count_numbers(text),
        "digits": len(re.findall(r"\d+", text)),
        "dashes": len(DASH.findall(text)),
        "first_person": len(FIRST_PERSON.findall(text)),
        "asides": len(ASIDE.findall(text)),
    }


def stats_line(text):
    """Every counted value next to its target, so a rewrite fixing one rule keeps the others."""
    s = script_stats(text)
    return (f"слов {s['words']} (нужно 110–125); медиана предложения {s['median_words']} (8–12); "
            f"обрывков ≤ 4 слов {s['fragments']} из {s['sentences']} (не больше одного на восемь); "
            f"вставок {s['asides']} (2–3); чисел {s['numbers']} (≤ {NUMBERS_MAX}); цифр {s['digits']} (0); "
            f"тире {s['dashes']} (0); первое лицо {s['first_person']} (≥ 1)")


def check_script(text):
    """Problems with the counted rules, in Russian words the model is asked to fix; [] when the script passes."""
    s = script_stats(text)
    problems = []
    if s["dashes"]:
        problems.append(f"в тексте {s['dashes']} тире или дефиса с пробелами: замени запятой, двоеточием или раздели фразу")
    if not WORDS_MIN <= s["words"] <= WORDS_MAX:
        problems.append(f"слов {s['words']}, нужно 110–125: {'вырежи целый эпизод' if s['words'] > WORDS_MAX else 'добавь картинку или причину, не воду'}")
    if not MEDIAN_MIN <= s["median_words"] <= MEDIAN_MAX:
        problems.append(f"медиана предложения {s['median_words']} слов, нужно 8–12")
    if s["sentences"] and s["fragments"] / s["sentences"] > FRAGMENT_SHARE:
        problems.append(f"обрывков в {FRAGMENT_WORDS} слова и короче: {s['fragments']} из {s['sentences']} предложений, можно не больше одного на восемь")
    if s["numbers"] > NUMBERS_MAX:
        problems.append(f"чисел {s['numbers']}, можно не больше {NUMBERS_MAX}")
    if s["digits"]:
        problems.append(f"цифр в тексте: {s['digits']}, пиши числа словами, как их произносят")
    if s["asides"] < ASIDES_MIN:
        problems.append(f"вставок вроде «кстати», «по сути», «представьте», «как вы знаете»: {s['asides']}, нужно 2–3")
    if not s["first_person"]:
        problems.append("нет позиции рассказчика от первого лица (я, мне, по-моему)")
    return problems


def _ask(story, feedback=""):
    chat, system = gpt_utils.load_local_yaml_prompt("prompt_templates/story_script.yaml")
    prompt = chat.replace("<<FEEDBACK>>", feedback).replace("<<STORY>>", story)  # the story's own text is never re-substituted
    raw = gpt_utils.llm_completion(chat_prompt=prompt, system=system, temp=0.8, max_tokens=12000, remove_nl=False,
                                   reasoning=True,
                                   model=os.environ.get("SHORTGPT_SCRIPT_MODEL") or None, timeout=120)
    data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    script = re.sub(r"\s+", " ", str(data["script"])).strip()
    if not script:
        raise ValueError("the model returned an empty script")
    return {"script": script, "stance": data.get("stance", ""), "retelling": data.get("retelling", [])}


def write_script(story, log=print):
    """Returns {'script', 'stance', 'retelling', 'problems', 'attempts'}: the attempt with the fewest problems."""
    best, feedback = None, ""
    for attempt in range(1, MAX_REWRITES + 2):
        try:
            result = _ask(story, feedback)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, gpt_utils.CutAnswerError) as e:
            log(f"Script attempt {attempt}: unreadable answer ({type(e).__name__}), asking again")
            feedback = "\nПрошлый ответ не разобрался. Ответь одним объектом JSON с полями retelling, stance, script."
            continue
        result["problems"], result["attempts"] = check_script(result["script"]), attempt
        if best is None or len(result["problems"]) < len(best["problems"]):
            best = result
        if not result["problems"]:
            break
        log(f"Script attempt {attempt}: " + "; ".join(result["problems"]))
        feedback = ("\nТвой прошлый сценарий:\n" + result["script"] +
                    "\nПрограмма посчитала: " + stats_line(result["script"]) +
                    "\nИсправь нарушения, не сломав остальные значения:\n- " + "\n- ".join(result["problems"]))
    if best is None:
        raise Exception("the model gave no readable script")
    return best
