"""Open-weight model registry and the inference client.

All three evaluated models are open-weight and servable on local/on-premise
hardware; here they are accessed through DeepInfra's OpenAI-compatible API for
convenience. To reproduce with a different provider (or a local vLLM server),
change `base_url` / `api_key_env` below or point them at your endpoint.

Reasoning handling: the experiment uses a zero-shot, no-chain-of-thought
protocol. Reasoning-capable models are run with reasoning suppressed
(`reasoning="think_off"`) so the elicited output is a bare JSON decision,
matching the non-reasoning models.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass

DEEPINFRA_BASE_URL = "https://api.deepinfra.com/v1/openai"


@dataclass(frozen=True)
class ModelSpec:
    key: str
    model_name: str          # provider model identifier (pin a revision for exact reproducibility)
    developer: str
    reasoning: str           # "none" | "think_off"
    base_url: str = DEEPINFRA_BASE_URL
    api_key_env: str = "DEEPINFRA_API_KEY"
    extra_body: dict | None = None   # provider-specific options (e.g. disable thinking)


MODELS: dict[str, ModelSpec] = {
    "gemma-4-31b": ModelSpec(
        "gemma-4-31b", "google/gemma-4-31B-it", "Google", "none"),
    "qwen3.6-35b-a3b": ModelSpec(
        "qwen3.6-35b-a3b", "Qwen/Qwen3.6-35B-A3B", "Alibaba (Qwen)", "none",
        extra_body={"chat_template_kwargs": {"enable_thinking": False}}),
    "deepseek-v4-flash": ModelSpec(
        "deepseek-v4-flash", "deepseek-ai/DeepSeek-V4-Flash", "DeepSeek", "none"),
}


def make_client(spec: ModelSpec):
    from openai import OpenAI

    key = os.environ.get(spec.api_key_env)
    if not key:
        raise RuntimeError(f"Environment variable {spec.api_key_env} is not set.")
    return OpenAI(base_url=spec.base_url, api_key=key)


def system_prompt_for(spec: ModelSpec, base_prompt: str) -> str:
    if spec.reasoning == "think_off":
        return "detailed thinking off\n\n" + base_prompt
    return base_prompt


def parse_decision(raw_text: str) -> tuple[str | None, str | None]:
    """Extract (winner, confidence) from a response, tolerating reasoning traces."""
    if not raw_text:
        return None, None
    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"```(?:json)?", "", text)
    for chunk in reversed(re.findall(r"\{[^{}]*\}", text, flags=re.DOTALL)):
        try:
            obj = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        if "winner" in obj:
            return obj.get("winner"), obj.get("confidence")
    return None, None


def call(client, spec: ModelSpec, system_prompt: str, user_msg: str,
         max_tokens: int = 2048, max_attempts: int = 20) -> dict:
    """Single chat completion with patient retry for transient 429 / busy errors."""
    import random

    create_kwargs = dict(
        model=spec.model_name,
        messages=[{"role": "system", "content": system_prompt},
                  {"role": "user", "content": user_msg}],
        temperature=0,
        max_tokens=max_tokens,
    )
    if spec.extra_body:
        create_kwargs["extra_body"] = spec.extra_body
    for attempt in range(max_attempts):
        try:
            completion = client.chat.completions.create(**create_kwargs)
            raw = (completion.choices[0].message.content or "").strip()
            winner, confidence = parse_decision(raw)
            usage = completion.usage
            return {
                "winner": winner, "confidence": confidence,
                "input_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
                "output_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
                "error": None,
            }
        except Exception as exc:
            if attempt < max_attempts - 1:
                time.sleep(min(2 ** attempt, 45) + random.uniform(0, 5))
            else:
                return {"winner": None, "confidence": None, "input_tokens": 0,
                        "output_tokens": 0, "error": str(exc)[:300]}
