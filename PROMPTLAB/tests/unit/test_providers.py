import json

import httpx
import pytest

from promptlab.core.providers.base import (
    AuthenticationError, GenerationRequest, NetworkError, ProviderTimeout, RateLimitError, ResponseFormatError,
    ServerError, TokenLimitError,
)
from promptlab.core.providers.registry import create_adapter

REQ = GenerationRequest("sys", "usr", 0.5, 100, 5)
KEY = "sk-test-0123456789abcdef"


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_openai_request_shape_and_parse():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "length"}],
                                         "usage": {"prompt_tokens": 7, "completion_tokens": 3}})

    resp = create_adapter("openai", "gpt-x", api_key=KEY, client=client(handler)).generate(REQ)
    assert (resp.text, resp.input_tokens, resp.output_tokens, resp.truncated) == ("ok", 7, 3, True)
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["max_completion_tokens"] == 100 and seen["body"]["messages"][0]["role"] == "system"
    assert seen["url"].endswith("/v1/chat/completions")


def test_openai_retries_without_temperature_when_rejected():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append("temperature" in body)
        if "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature' does not support 0.5"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "fine"}}]})

    assert create_adapter("openai", "m", api_key=KEY, client=client(handler)).generate(REQ).text == "fine"
    assert calls == [True, False]


def test_openai_compatible_requires_endpoint_and_allows_no_key():
    from promptlab.core.providers.base import ProviderError
    with pytest.raises(ProviderError):
        create_adapter("openai_compatible", "m")
    seen = {}

    def handler(request):
        seen["has_auth"] = "authorization" in request.headers
        seen["tokens"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    create_adapter("openai_compatible", "m", endpoint="http://localhost:1234/v1", client=client(handler)).generate(REQ)
    assert seen["has_auth"] is False and "max_tokens" in seen["tokens"]


def test_anthropic_shape():
    seen = {}

    def handler(request):
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}],
                                         "usage": {"input_tokens": 4, "output_tokens": 2}, "stop_reason": "end_turn"})

    resp = create_adapter("anthropic", "claude-x", api_key=KEY, client=client(handler)).generate(REQ)
    assert resp.text == "ab" and resp.input_tokens == 4
    assert seen["headers"]["x-api-key"] == KEY and seen["headers"]["anthropic-version"]
    assert seen["body"]["system"] == "sys" and seen["body"]["max_tokens"] == 100


def test_gemini_shape_and_block_handling():
    def handler(request):
        assert request.headers["x-goog-api-key"] == KEY
        assert ":generateContent" in str(request.url) and KEY not in str(request.url)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hi"}]}, "finishReason": "MAX_TOKENS"}],
                                         "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 1}})

    resp = create_adapter("gemini", "gemini-x", api_key=KEY, client=client(handler)).generate(REQ)
    assert resp.text == "hi" and resp.truncated and resp.output_tokens == 1

    def blocked(request):
        return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})

    with pytest.raises(ResponseFormatError, match="SAFETY"):
        create_adapter("gemini", "g", api_key=KEY, client=client(blocked)).generate(REQ)


def test_ollama_shape():
    def handler(request):
        body = json.loads(request.content)
        assert body["stream"] is False and body["options"]["num_predict"] == 100
        return httpx.Response(200, json={"message": {"content": "local"}, "prompt_eval_count": 5, "eval_count": 2})

    resp = create_adapter("ollama", "llama", client=client(handler)).generate(REQ)
    assert resp.text == "local" and resp.input_tokens == 5


@pytest.mark.parametrize("status,body,exc", [
    (401, {"error": {"message": "bad key"}}, AuthenticationError),
    (403, {"error": {"message": "forbidden"}}, AuthenticationError),
    (429, {"error": {"message": "slow down"}}, RateLimitError),
    (400, {"error": {"message": "maximum context length is 8192 tokens"}}, TokenLimitError),
    (413, {"error": {"message": "too big"}}, TokenLimitError),
    (503, {"error": {"message": "overloaded"}}, ServerError),
])
def test_http_errors_map_to_types(status, body, exc):
    adapter = create_adapter("openai", "m", api_key=KEY, client=client(lambda r: httpx.Response(status, json=body)))
    with pytest.raises(exc):
        adapter.generate(REQ)


def test_rate_limit_retry_after_parsed():
    adapter = create_adapter("openai", "m", api_key=KEY, client=client(
        lambda r: httpx.Response(429, json={"error": {"message": "x"}}, headers={"retry-after": "7"})))
    with pytest.raises(RateLimitError) as info:
        adapter.generate(REQ)
    assert info.value.retry_after == 7.0


def test_timeout_network_and_bad_json():
    def timeout(request):
        raise httpx.ReadTimeout("slow")

    def network(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderTimeout):
        create_adapter("openai", "m", api_key=KEY, client=client(timeout)).generate(REQ)
    with pytest.raises(NetworkError):
        create_adapter("openai", "m", api_key=KEY, client=client(network)).generate(REQ)
    with pytest.raises(ResponseFormatError):
        create_adapter("openai", "m", api_key=KEY, client=client(lambda r: httpx.Response(200, text="<html>"))).generate(REQ)
    with pytest.raises(ResponseFormatError):
        create_adapter("openai", "m", api_key=KEY, client=client(lambda r: httpx.Response(200, json={"choices": []}))).generate(REQ)


def test_missing_key_is_authentication_error_before_any_request():
    def handler(request):
        raise AssertionError("no request should be made")

    with pytest.raises(AuthenticationError):
        create_adapter("anthropic", "m", client=client(handler)).generate(REQ)


def test_errors_and_repr_never_contain_the_key():
    adapter = create_adapter("openai", "m", api_key=KEY, client=client(
        lambda r: httpx.Response(401, json={"error": {"message": f"Incorrect API key provided: {KEY}"}})))
    with pytest.raises(AuthenticationError) as info:
        adapter.generate(REQ)
    assert KEY not in str(info.value) and KEY not in repr(adapter)


def test_validate_connection_and_metadata():
    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-x"}]})
        return httpx.Response(200, json={"id": "gpt-x", "owned_by": "me"})

    adapter = create_adapter("openai", "gpt-x", api_key=KEY, client=client(handler))
    assert adapter.validate_connection().ok
    assert adapter.get_model_metadata()["id"] == "gpt-x"


def test_mock_adapter_is_deterministic():
    a = create_adapter("mock", "mock-a")
    assert a.generate(REQ).text == a.generate(REQ).text
