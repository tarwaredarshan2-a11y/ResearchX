import json
from unittest.mock import MagicMock

import pytest

import backend.utils.llm as llm_module
from backend.utils.llm import (
    LLMClient,
    OPENROUTER_API_URL,
    OPENROUTER_DEFAULT_MODEL,
    RESEARCH_SYSTEM_PROMPT,
)


def test_openrouter_sends_system_prompt_question_and_evidence(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-token")
    monkeypatch.setenv("OPENROUTER_MODEL", "test/model")

    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(
        {"choices": [{"message": {"content": "Supported answer [Paper A, p.3]"}}]}
    ).encode()
    urlopen = MagicMock(return_value=response)
    monkeypatch.setattr(llm_module, "urlopen", urlopen)

    client = LLMClient()
    result = client.generate(
        "Research question:\nWhat is the method?\n\nRetrieved evidence:\n"
        "[Paper A, p.3] The paper describes the method."
    )

    request = urlopen.call_args.args[0]
    payload = json.loads(request.data)
    assert request.full_url == OPENROUTER_API_URL
    assert request.get_header("Authorization") == "Bearer test-token"
    assert payload["model"] == "test/model"
    assert payload["messages"] == [
        {"role": "system", "content": RESEARCH_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": "Research question:\nWhat is the method?\n\nRetrieved evidence:\n"
            "[Paper A, p.3] The paper describes the method.",
        },
    ]
    assert result == "Supported answer [Paper A, p.3]"


def test_openrouter_uses_default_model_and_requires_its_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)

    client = LLMClient()

    assert not client.available
    assert client.model_name == OPENROUTER_DEFAULT_MODEL
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY is not configured"):
        client.generate("Question and evidence")


def test_gemini_provider_remains_available_when_configured(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-token")

    assert LLMClient().available
