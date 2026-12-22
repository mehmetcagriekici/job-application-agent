import asyncio
import os
import weakref

import httpx
from ollama import AsyncClient, ChatResponse, ResponseError

# Ollama host - defaults to localhost:11434 for local development
# When running in Docker, set OLLAMA_HOST env var to http://ollama:11434
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")

# qwen3:30b-a3b-instruct-2507-q4_K_M (~18 GB) -- switched 2026-12-22 from
# qwen2.5:14b, after the resume moved to code-written facts (the fixes stay
# whatever the model). A mixture-of-experts model: all 30B weights sit in RAM,
# but only ~3B are active per token, so it generates faster than the dense 14B
# on CPU. The Instruct-2507 build has no thinking mode, which would otherwise
# spend output tokens (NUM_PREDICT) before the JSON. Fits this machine's 30 GB
# with NUM_CTX below: 20 GB loaded (the 14B: 12 GB), measured 2026-12-22, along
# with the same token count for the same prompt (MIN_CHARS_PER_TOKEN still holds).
# History: qwen2.5:latest (7.6B) -> qwen2.5:14b on 2026-09-30, after the 7B
# ignored prompt-only honesty rules about half the time.
DEFAULT_MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"

# Hard cap on generated tokens per call. This, not the timeout below, is what
# actually stops a runaway generation: a client-side timeout only abandons the
# request on the Python side, while the Ollama server keeps generating and keeps
# holding its only slot (Ollama serving one request at a time: observed as -np 1
# on this machine, pinned via OLLAMA_NUM_PARALLEL=1 per ../../README.md), stalling every other call
# queued behind it. A generous guess for the largest output (the resume JSON),
# not a measured bound -- tune once real output lengths have been logged.
NUM_PREDICT = 2048

# Context window per call, in tokens (prompt + output). Ollama loaded
# qwen2.5 with 4096 by default and silently dropped whatever didn't fit: a
# 2026-09-30 cover-letter prompt of ~25,700 characters had only 2,050 prompt
# tokens evaluated, so the job posting itself never reached the model (it
# invented the company name). 16384 fits a ~7k-token prompt plus NUM_PREDICT
# with room to spare; both qwen2.5 and qwen3 support at least 32768. Costs ~1 GB more RAM for
# the KV cache and slower prompt processing on CPU.
NUM_CTX = 16384

# Seconds before the Python side gives up on a call. Deliberately generous
# (slow is accepted for this pipeline: the 14B took ~17-49 min per call). The
# clock starts only once the call holds the one-call-at-a-time slot (see
# _ollama_slot below), so waiting behind other calls doesn't count against it.
TIMEOUT_SECONDS = 3600

# Ollama never errors on an oversized prompt -- it silently drops the start
# (see NUM_CTX). Its reported prompt_eval_count can't reliably detect that
# afterwards, since a prefix reused from Ollama's cache isn't counted, so the
# check happens before sending, on a conservative estimate: a token covers at
# least ~3 characters. Measured on real prompts here: ~5.6 characters/token
# (JSON-heavy English), so this only trips well before a real truncation.
MIN_CHARS_PER_TOKEN = 3.0


class OllamaError(Exception):
    """Raised when an Ollama chat call fails for an infrastructure reason -- an
    error response (e.g. the model isn't pulled), an unreachable host, a
    timeout (the likely case in practice: CPU-only inference).
    Anything else -- a bug in this code, a misuse of the client -- propagates
    as itself instead of being disguised as an Ollama problem. (Output cut off
    at NUM_PREDICT is OutputTooLongError, not this.)"""


class OutputTooLongError(Exception):
    """The model hit NUM_PREDICT before finishing -- the JSON is cut off. Not
    an OllamaError: with temperature 0.2 and the same facts, the same posting
    would most likely overflow again, so it's a property of the posting (a
    content failure), not of the server."""


class PromptTooLongError(Exception):
    """The prompt (system + user) may not fit in NUM_CTX minus the output cap,
    so Ollama would silently drop part of it. Raised before anything is sent.
    Not an OllamaError: it's a property of this posting's prompt, not of the
    server, and would fail the same way every run."""


# One LLM call at a time across the whole Python service. Every orchestrator
# instance's generation goes through this one process, and Ollama serves one
# request at a time anyway -- so calls wait here, *before* the request is sent
# and the HTTP timeout starts. Without it, a call queued behind another
# instance's hour-long generation could hit TIMEOUT_SECONDS while still
# waiting, and be reported as an infrastructure failure that stops the run.
# One semaphore per event loop: an asyncio.Semaphore belongs to the loop it
# was first used on (the service runs one long-lived loop; scripts that call
# asyncio.run() repeatedly get a fresh one each time).
_slots: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _ollama_slot() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _slots:
        _slots[loop] = asyncio.Semaphore(1)
    return _slots[loop]


# Whether a prompt fits the context budget, by the same conservative estimate
# llm_ollama() enforces -- so callers can shrink a prompt before sending it.
def prompt_fits(system_prompt: str, user_prompt: str) -> bool:
    prompt_chars = len(system_prompt) + len(user_prompt)
    return prompt_chars / MIN_CHARS_PER_TOKEN <= NUM_CTX - NUM_PREDICT


# async function to get llm response from ollama.
# response_schema: JSON schema the output is constrained to (Ollama structured
# outputs) -- every call in this pipeline expects JSON, so it's required rather
# than optional. Constraining decoding rules out code fences, prose around the
# JSON, and keys outside the schema, instead of only detecting them afterwards.
async def llm_ollama(
    user_prompt: str,
    system_prompt: str,
    response_schema: dict,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.2,
) -> str:
    if not prompt_fits(system_prompt, user_prompt):
        raise PromptTooLongError(
            f"prompt is {len(system_prompt) + len(user_prompt)} characters, which may "
            f"exceed the {NUM_CTX - NUM_PREDICT}-token prompt budget "
            f"(num_ctx={NUM_CTX} - num_predict={NUM_PREDICT})"
        )

    # A client per call, not one module-level client: its pooled httpx
    # connections belong to the event loop that opened them, so a shared client
    # failed with "Event loop is closed" on the second asyncio.run() -- and that
    # bug was reported as an OllamaError. One extra connection setup per
    # ~15-minute call costs nothing.
    try:
        async with _ollama_slot(), AsyncClient(host=OLLAMA_HOST, timeout=TIMEOUT_SECONDS) as client:
            response: ChatResponse = await client.chat(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                format=response_schema,
                options={
                    "temperature": temperature,
                    "num_predict": NUM_PREDICT,
                    "num_ctx": NUM_CTX,
                },
            )
    # Infrastructure failures only: an error response from the server
    # (ResponseError), an unreachable host (the ollama library raises the
    # builtin ConnectionError), or a transport failure/timeout (httpx). Not
    # logged here -- "from e" keeps the original on __cause__, so whoever
    # catches and logs this (see tailoring/generate.py) gets the full chain once.
    except (ResponseError, ConnectionError, httpx.HTTPError) as e:
        raise OllamaError(f"{type(e).__name__}: {e}") from e

    # Hitting the cap means the JSON was cut off mid-object. Raised here as its
    # own failure rather than left to surface later as a confusing INVALID_JSON.
    if response.done_reason == "length":
        raise OutputTooLongError(f"output cut off at num_predict={NUM_PREDICT} tokens")

    if response.message.content is None:
        raise OllamaError("no llm response message content")

    return response.message.content
