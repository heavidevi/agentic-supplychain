"""Optional LLM flavour text. Works with NO key (returns fallback). Owner: Dev4.
Set LLM_API_KEY (+ optional LLM_BASE_URL, LLM_MODEL) to enable any OpenAI-compatible API (Groq, OpenAI...).
Negotiation LOGIC is rule-based on purpose: demo never fails because of an API."""
import os

import httpx


async def say(prompt: str, fallback: str) -> str:
    key = os.getenv("LLM_API_KEY")
    if not key:
        return fallback
    base = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    model = os.getenv("LLM_MODEL", "llama-3.1-8b-instant")
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.post(base + "/chat/completions",
                             headers={"Authorization": f"Bearer {key}"},
                             json={"model": model, "max_tokens": 60,
                                   "messages": [{"role": "system", "content": "One short professional negotiation sentence. No numbers other than those given."},
                                                {"role": "user", "content": prompt}]})
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return fallback
