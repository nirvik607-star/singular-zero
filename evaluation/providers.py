"""Optional one-shot connections for the public fixtures. No live observer."""
import http.client
import json
import os

ENDPOINTS = {
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/models/{model}:generateContent", "GEMINI_API_KEY"),
    "openai": ("api.openai.com", "/v1/responses", "OPENAI_API_KEY"),
    "anthropic": ("api.anthropic.com", "/v1/messages", "ANTHROPIC_API_KEY"),
    "nim": ("integrate.api.nvidia.com", "/v1/chat/completions", "NVIDIA_API_KEY"),
}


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
    if not all(type(n) is int and n >= 0 for n in (inp, out, thought)):
        raise ProviderError("invalid_usage")
    return text, dict(input_tokens=inp, output_tokens=out + thought, thinking_tokens=thought)


def request(provider, model, system, prompt, *, key=None):
    host, path, variable = ENDPOINTS[provider]
    if key is None:
        key = os.getenv(variable)
    if not key:
        raise ProviderError("missing_key")
    headers = {"Content-Type": "application/json"}
    messages = [{"role": "user", "content": prompt}]
    if provider == "gemini":
        if model != "gemini-3.8-flash":
            raise ProviderError("unsupported_model")
        path = path.format(model=model)
        headers["x-goog-api-key"] = key
        body = dict(systemInstruction={"parts": [{"text": system}]},
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    generationConfig=dict(maxOutputTokens=512, responseMimeType="application/json",
                                          thinkingConfig={"thinkingLevel": "LOW"}))
    elif provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = dict(model=model, system=system, messages=messages, max_tokens=256)
    else:
        headers["Authorization"] = "Bearer " + key
        if provider == "openai":
            body = dict(model=model, instructions=system, input=prompt,
                        max_output_tokens=256, store=False)
        else:
            messages.insert(0, {"role": "system", "content": system})
            body = dict(model=model, messages=messages, max_tokens=256, stream=False)
    conn = http.client.HTTPSConnection(host, timeout=30)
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
            return gemini_response(obj)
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
        return text, counts
    except (KeyError, TypeError, AttributeError, http.client.HTTPException, RecursionError) as err:
        raise ValueError("invalid provider response") from err
    finally:
        conn.close()
