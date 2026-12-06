import pytest


@pytest.mark.parametrize("service", ["openai", "gemini"])
def test_mock_is_bounded_private_and_charges_an_atomic_allowance(service):
    from apps.api.external_provider import Limits, MockExternalProvider

    def transport(endpoint, headers, payload, timeout):
        assert endpoint.startswith("https://") and timeout == 2
        assert "local-student" not in str(payload)
        assert "ECO1101" not in str(payload)
        assert headers.get("Authorization") or headers.get("x-goog-api-key")
        if service == "openai":
            assert payload["store"] is False
            return {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"choice":"1"}'},
            ]}], "usage": {"input_tokens": 12, "output_tokens": 5}}
        return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"choice":"1"}'}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5, "totalTokenCount": 17}}

    adapter = MockExternalProvider(service, "verified-model", "synthetic-token", Limits(512, 32, 1, 1, 1200, 2, 3),
                                   transport=transport, timeout=2)
    options = ("schedule", "graduation")
    assert adapter.choose("local-student", options) == ("graduation", 12, 5)
    assert adapter.choose("local-student", options) is None


def test_provider_refuses_to_send_when_budget_does_not_cover_maximum():
    from apps.api.external_provider import Limits, MockExternalProvider

    def transport(*_args):
        pytest.fail("budget did not permit a request")

    adapter = MockExternalProvider("openai", "verified-model", "synthetic-token", Limits(512, 32, 2, 2, 10, 2, 3),
                                   transport=transport, timeout=2)
    assert adapter.choose("local-student", ("schedule", "graduation")) is None
