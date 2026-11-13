import json
import os
import re
from time import sleep, time

import openai
import tiktoken
import yaml

from shortGPT.config.api_db import ApiKeyManager


def num_tokens_from_messages(texts, model="gpt-4o-mini"):
    """Returns the number of tokens used by a list of messages."""
    try:
        encoding = tiktoken.encoding_for_model(model)
    except KeyError:
        encoding = tiktoken.get_encoding("cl100k_base")
    if model == "gpt-4o-mini":  # note: future models may deviate from this
        if isinstance(texts, str):
            texts = [texts]
        score = 0
        for text in texts:
            score += 4 + len(encoding.encode(text))
        return score
    else:
        raise NotImplementedError(f"""num_tokens_from_messages() is not presently implemented for model {model}.
        See https://github.com/openai/openai-python/blob/main/chatml.md for information""")


def extract_biggest_json(string):
    json_regex = r"\{(?:[^{}]|(?R))*\}"
    json_objects = re.findall(json_regex, string)
    if json_objects:
        return max(json_objects, key=len)
    return None


def get_first_number(string):
    pattern = r'\b(0|[1-9]|10)\b'
    match = re.search(pattern, string)
    if match:
        return int(match.group())
    else:
        return None


def load_yaml_file(file_path: str) -> dict:
    """Reads and returns the contents of a YAML file as dictionary"""
    return yaml.safe_load(open_file(file_path))


def load_json_file(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        json_data = json.load(f)
    return json_data

from pathlib import Path

def load_local_yaml_prompt(file_path):
    _here = Path(__file__).parent
    _absolute_path = (_here / '..' / file_path).resolve()
    json_template = load_yaml_file(str(_absolute_path))
    return json_template['chat_prompt'], json_template['system_prompt']


def open_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as infile:
        return infile.read()
from openai import OpenAI

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Checked against https://openrouter.ai/api/v1/models on 2026-11-13; override with SHORTGPT_MODEL.
OPENROUTER_DEFAULT_MODEL = "anthropic/claude-haiku-5.5"


class CutAnswerError(Exception):
    """The model returned nothing or hit the token limit."""


# Dollars the model calls of this process cost, as OpenRouter reports them in `usage.cost` (0 for other providers).
SPENT = {"usd": 0.0}


def _add_cost(response):
    cost = getattr(getattr(response, "usage", None), "cost", None)
    if isinstance(cost, (int, float)):
        SPENT["usd"] += cost


def llm_completion(chat_prompt="", system="", temp=0.7, max_tokens=2000, remove_nl=True, conversation=None, model=None,
                   timeout=30, reasoning=False):
    """`model` picks an OpenRouter model for this call (else SHORTGPT_MODEL, else the default).
    `reasoning=False` turns off hidden thinking on OpenRouter: with it on, claude-haiku-5.5 spent the whole 2000-token
    limit thinking and returned an empty or cut answer for the clip search queries (2026-11-13)."""
    openrouter_key = ApiKeyManager.get_api_key("OPENROUTER_API_KEY")
    openai_key= ApiKeyManager.get_api_key("OPENAI_API_KEY")
    gemini_key = ApiKeyManager.get_api_key("GEMINI_API_KEY")
    extra_body = None
    if openrouter_key:
        client = OpenAI(api_key=openrouter_key, base_url=OPENROUTER_BASE_URL)
        extra_body = {"reasoning": {"enabled": bool(reasoning)}}
        model = model or os.environ.get("SHORTGPT_MODEL") or OPENROUTER_DEFAULT_MODEL
    elif gemini_key:
        client = OpenAI( 
            api_key=gemini_key,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
        )
        model="gemini-2.0-flash-lite-preview-02-05"
    elif openai_key:
        client = OpenAI( api_key=openai_key)
        model="gpt-4o-mini"
    else:
        raise Exception("No OPENROUTER_API_KEY, GEMINI_API_KEY or OPENAI_API_KEY found for LLM request")
    max_retry = 5
    retry = 0
    error = ""
    for i in range(max_retry):
        try:
            if conversation:
                messages = conversation
            else:
                messages = [
                    {"role": "system", "content": system},
                    {"role": "user", "content": chat_prompt}
                ]
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temp,
                timeout=timeout,
                extra_body=extra_body
                )
            _add_cost(response)  # a cut answer is paid for too
            choice = response.choices[0]
            if not choice.message.content or choice.finish_reason == "length":
                # Asking again would pay again for the same cut answer.
                raise CutAnswerError(f"empty or cut answer (finish_reason={choice.finish_reason}, limit {max_tokens} tokens)")
            text = choice.message.content.strip()
            if remove_nl:
                text = re.sub(r'\s+', ' ', text)
            filename = '%s_llm_completion.txt' % time()
            if not os.path.exists('.logs/gpt_logs'):
                os.makedirs('.logs/gpt_logs')
            with open('.logs/gpt_logs/%s' % filename, 'w', encoding='utf-8') as outfile:
                outfile.write(f"System prompt: ===\n{system}\n===\n"+f"Chat prompt: ===\n{chat_prompt}\n===\n" + f'RESPONSE:\n====\n{text}\n===\n')
            return text
        except CutAnswerError:
            raise
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as oops:
            # A wrong key or model id does not get better with retries.
            raise Exception(f"LLM request rejected ({type(oops).__name__}) for model {model}: check the key and SHORTGPT_MODEL") from oops
        except Exception as oops:
            retry += 1
            print('Error communicating with the LLM endpoint:', oops)
            error = str(oops)
            sleep(1)
    raise Exception(f"Error communicating with LLM Endpoint Completion errored more than error: {error}")