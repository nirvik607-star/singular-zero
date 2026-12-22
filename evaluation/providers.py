"""Optional one-shot connections for the public fixtures. No live observer."""
import http.client
import json
import os
import re

ENDPOINTS = {
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/models/{model}:generateContent", "GEMINI_API_KEY"),
    "openai": ("api.openai.com", "/v1/responses", "OPENAI_API_KEY"),
    "anthropic": ("api.anthropic.com", "/v1/messages", "ANTHROPIC_API_KEY"),
    "nim": ("integrate.api.nvidia.com", "/v1/chat/completions", "NVIDIA_API_KEY"),
}
SAFE_MODEL_ID = re.compile(r"[a-z0-9][a-z0-9._-]{1,63}")
THINKING_LEVELS = frozenset({"MINIMAL", "LOW", "MEDIUM", "HIGH"})


class ProviderError(ValueError):
    """Safe categorical status, never an upstream body."""


def gemini_response(obj):
    candidate, = obj["candidates"]
    if candidate["finishReason"] != "STOP":
        raise ProviderError("truncated" if candidate["finishReason"] == "MAX_TOKENS" else "blocked")
    text, = [part["text"] for part in candidate["content"]["parts"] if not part.get("thought")]
    meta = obj["usageMetadata"]
    inp, out, thought = (meta["promptTokenCount"], meta["candidatesTokenCount"],
                         meta.get("thoughtsTokenCount", 0))
    cached = meta.get("cachedContentTokenCount")
    nums = (inp, out, thought) + ((cached,) if cached is not None else ())
    if not all(type(n) is int and n >= 0 for n in nums):
        raise ProviderError("invalid_usage")
    usage = dict(input_tokens=inp, output_tokens=out + thought, thinking_tokens=thought)
    if cached is not None:
        usage["cached_tokens"] = cached
    return text, usage


def request(provider, model, system, prompt, *, key=None, thinking_level="LOW",
            cache_write_opt_out=False, max_output_tokens=None, ledger=None):
    host, path, variable = ENDPOINTS[provider]
    if key is None:
        key = os.getenv(variable)
    if not key:
        raise ProviderError("missing_key")
    headers = {"Content-Type": "application/json"}
    messages = [{"role": "user", "content": prompt}]
    out_limit = (512 if provider == "gemini" else 256) if max_output_tokens is None else int(max_output_tokens)
    if provider == "gemini":
        if not SAFE_MODEL_ID.fullmatch(model):
            raise ProviderError("unsupported_model")
        if thinking_level not in THINKING_LEVELS:
            raise ProviderError("invalid_thinking_level")
        path = path.format(model=model)
        headers["x-goog-api-key"] = key
        if cache_write_opt_out:
            # Header flag for Gemini 4 single-turn implicit cache write opt-out.
            headers["x-goog-cache-write-opt-out"] = "true"
        body = dict(systemInstruction={"parts": [{"text": system}]},
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    generationConfig=dict(maxOutputTokens=out_limit, responseMimeType="application/json",
                                          thinkingConfig={"thinkingLevel": thinking_level}))
    elif provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = dict(model=model, system=system, messages=messages, max_tokens=out_limit)
    else:
        headers["Authorization"] = "Bearer " + key
        if provider == "openai":
            body = dict(model=model, instructions=system, input=prompt,
                        max_output_tokens=out_limit, store=False)
        else:
            messages.insert(0, {"role": "system", "content": system})
            body = dict(model=model, messages=messages, max_tokens=out_limit, stream=False)
    rid = None
    if ledger is not None:
        est_in = max(1, (len(system) + len(prompt)) // 4 + 32)
        rid = ledger.reserve(model, est_in, out_limit, cache_write_opt_out=cache_write_opt_out)
    conn = http.client.HTTPSConnection(host, timeout=30)
    committed = False
    try:
        conn.request("POST", path, json.dumps(body).encode(), headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ProviderError(f"http_{response.status}")
        data = response.read(65537)
        if len(data) > 65536:
            raise ValueError("oversized response")
        obj = json.loads(data)
        if provider == "gemini":
            text, counts = gemini_response(obj)
        else:
            if provider == "openai":
                if obj["status"] != "completed":
                    raise ValueError("incomplete")
                text, = [c["text"] for m in obj["output"] if m["type"] == "message"
                         for c in m["content"] if c["type"] == "output_text"]
            elif provider == "anthropic":
                if obj["stop_reason"] != "end_turn":
                    raise ValueError("incomplete")
                text, = [c["text"] for c in obj["content"] if c["type"] == "text"]
            else:
                choice, = obj["choices"]
                if choice["finish_reason"] != "stop":
                    raise ValueError("incomplete")
                text = choice["message"]["content"]
            counts = {k: v for k, v in obj.get("usage", {}).items() if type(v) is int and
                      k in ("input_tokens", "output_tokens", "prompt_tokens", "completion_tokens")}
        if ledger is not None and rid is not None:
            ledger.commit(
                rid,
                input_tokens=counts.get("input_tokens", counts.get("prompt_tokens", 0)),
                output_tokens=counts.get("output_tokens", counts.get("completion_tokens", 0)),
                cached_tokens=counts.get("cached_tokens", 0),
                thinking_tokens=counts.get("thinking_tokens", 0),
                cache_write_opt_out=cache_write_opt_out,
            )
            committed = True
        return text, counts
    except TimeoutError:
        if ledger is not None and rid is not None and not committed:
            ledger.release(rid, billed_on_timeout=True)
            committed = True
        raise
    except (KeyError, TypeError, AttributeError, http.client.HTTPException, RecursionError) as err:
        raise ValueError("invalid provider response") from err
    finally:
        if ledger is not None and rid is not None and not committed:
            ledger.release(rid, billed_on_timeout=False)
        conn.close()

