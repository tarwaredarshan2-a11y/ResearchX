from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from typing import Any

from ..config import GEMINI_MODEL, LLM_TIMEOUT_SECONDS

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
RESEARCH_SYSTEM_PROMPT = (
    "You are ResearchX, an evidence-grounded research assistant. Answer using only the "
    "retrieved evidence provided in the user message. Never use outside knowledge or invent "
    "facts, citations, paper titles, page numbers, experimental results, or research gaps. "
    "Preserve the paper names and page references exactly as provided, and cite factual "
    "claims using those references. If the evidence does not sufficiently answer the "
    'question, return exactly: "Insufficient evidence found in the uploaded literature."'
)


class LLMClient:
    def __init__(self, model_name: str | None = None):
        self.provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if self.provider == "openrouter":
            self.model_name = (
                model_name
                or os.getenv("OPENROUTER_MODEL", OPENROUTER_DEFAULT_MODEL).strip()
                or OPENROUTER_DEFAULT_MODEL
            )
        else:
            self.model_name = model_name or GEMINI_MODEL

    @property
    def available(self) -> bool:
        if self.provider == "openrouter":
            return bool(self.openrouter_api_key)
        if self.provider == "gemini":
            return bool(self.gemini_api_key)
        return False

    def generate(self, prompt: str, system_prompt: str = RESEARCH_SYSTEM_PROMPT) -> str:
        if not self.available:
            if self.provider == "openrouter":
                raise RuntimeError("OPENROUTER_API_KEY is not configured.")
            if self.provider == "gemini":
                raise RuntimeError("GEMINI_API_KEY is not configured.")
            raise RuntimeError(f"Unsupported LLM_PROVIDER: {self.provider}")
        if self.provider == "openrouter":
            return self._generate_openrouter(prompt, system_prompt)
        if self.provider == "gemini":
            return self._generate_gemini(prompt, system_prompt)
        raise RuntimeError(f"Unsupported LLM_PROVIDER: {self.provider}")

    def _generate_openrouter(self, prompt: str, system_prompt: str) -> str:
        payload = json.dumps(
            {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode("utf-8")
        request = Request(
            OPENROUTER_API_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.openrouter_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"OpenRouter request failed with HTTP status {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError("OpenRouter request failed; check connectivity and provider configuration.") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("OpenRouter returned an invalid response.") from exc

        try:
            text = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("OpenRouter returned an unexpected response format.") from exc
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("OpenRouter returned an empty response.")
        return text.strip()

    def _generate_gemini(self, prompt: str, system_prompt: str) -> str:
        try:
            import google.generativeai as genai
        except ImportError as exc:
            raise RuntimeError("google-generativeai is not installed.") from exc
        try:
            genai.configure(api_key=self.gemini_api_key)
            model = genai.GenerativeModel(
                self.model_name,
                system_instruction=system_prompt,
            )
            response = model.generate_content(
                prompt,
                request_options={"timeout": LLM_TIMEOUT_SECONDS},
            )
            text = getattr(response, "text", "") or ""
        except Exception as exc:
            raise RuntimeError(f"Gemini request failed: {exc}") from exc
        if not text.strip():
            raise RuntimeError("Gemini returned an empty response.")
        return text.strip()

    def generate_json(
        self,
        prompt: str,
        system_prompt: str = RESEARCH_SYSTEM_PROMPT,
    ) -> dict[str, Any]:
        text = self.generate(prompt, system_prompt=system_prompt)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start >= 0 and end > start:
                return json.loads(text[start : end + 1])
            raise RuntimeError("LLM provider returned malformed JSON.")
