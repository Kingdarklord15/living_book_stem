from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx

from ..config import (
    GEMINI_MODELS,
    LLM_TEMPERATURE,
    LLM_TIMEOUT_SECONDS,
    LLM_TOTAL_BUDGET_SECONDS,
    get_gemini_keys,
)

logger = logging.getLogger("living_book.llm")


class LLMUnavailableError(RuntimeError):
    pass


def _extract_json_block(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(text[start : end + 1])
        start_arr = text.find("[")
        end_arr = text.rfind("]")
        if start_arr != -1 and end_arr != -1 and end_arr > start_arr:
            return json.loads(text[start_arr : end_arr + 1])
        raise


def call_gemini(
    system_prompt: str,
    user_prompt: str,
    temperature: float | None = None,
    expect_json: bool = False,
    model_offset: int = 0,
) -> tuple[str, str]:
    """`model_offset` rotates the start of the model fallback chain, so a retry after an
    unparseable response is not sent straight back to the model that produced it."""
    keys = get_gemini_keys()
    if not keys:
        raise LLMUnavailableError("No Gemini API keys configured in backend/.env")

    temp = LLM_TEMPERATURE if temperature is None else temperature
    errors: list[str] = []

    gen_config: dict[str, Any] = {
        "temperature": temp,
        "maxOutputTokens": 8192,
    }
    if expect_json:
        gen_config["responseMimeType"] = "application/json"

    deadline = time.monotonic() + LLM_TOTAL_BUDGET_SECONDS
    off = model_offset % len(GEMINI_MODELS) if GEMINI_MODELS else 0
    for model in GEMINI_MODELS[off:] + GEMINI_MODELS[:off]:
        for idx, api_key in enumerate(keys):
            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                errors.append("total LLM time budget exhausted")
                raise LLMUnavailableError(f"All Gemini attempts failed: {'; '.join(errors[:6])}")
            # Key goes in a header, never in the URL (URLs end up in proxy/HTTP-client logs).
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": gen_config,
            }
            # gemma models sometimes reject systemInstruction or responseMimeType
            if model.startswith("gemma"):
                payload = {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}],
                        }
                    ],
                    "generationConfig": {
                        "temperature": temp,
                        "maxOutputTokens": 8192,
                    },
                }

            try:
                resp = httpx.post(
                    url,
                    json=payload,
                    headers={"x-goog-api-key": api_key},
                    timeout=min(LLM_TIMEOUT_SECONDS, remaining),
                )
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts).strip()
                        if text:
                            return text, model
                    errors.append(f"{model} key#{idx+1}: empty candidates")
                else:
                    errors.append(f"{model} key#{idx+1}: HTTP {resp.status_code}")
                    logger.warning("Gemini %s key#%d returned HTTP %s", model, idx + 1, resp.status_code)
                    if resp.status_code in (429, 503):
                        time.sleep(0.8)
            except Exception as exc:
                errors.append(f"{model} key#{idx+1}: {type(exc).__name__}")
                logger.warning("Gemini %s key#%d failed: %s", model, idx + 1, type(exc).__name__)

    raise LLMUnavailableError(f"All Gemini attempts failed: {'; '.join(errors[:6])}")


def call_gemini_json(
    system_prompt: str,
    user_prompt: str,
    temperature: float | None = 0.1,
) -> tuple[Any, str]:
    last_err: Exception | None = None
    for attempt in range(3):
        prompt = user_prompt
        if attempt:
            # The previous response was not valid JSON: ask again on a different model with an
            # explicit repair instruction instead of repeating the identical request.
            prompt = (
                f"{user_prompt}\n\nIMPORTANT: your previous reply could not be parsed as JSON. "
                "Reply with a single valid JSON object only — no prose, no markdown fences, no trailing commas."
            )
        raw, model = call_gemini(
            system_prompt=system_prompt,
            user_prompt=prompt,
            temperature=temperature,
            expect_json=True,
            model_offset=attempt,
        )
        try:
            parsed = _extract_json_block(raw)
            return parsed, model
        except Exception as exc:
            logger.warning("Unparseable JSON from %s (attempt %d/3)", model, attempt + 1)
            last_err = exc
    raise RuntimeError(f"Failed to parse Gemini JSON after 3 attempts: {last_err}")
