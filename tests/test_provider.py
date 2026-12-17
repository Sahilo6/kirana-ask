import pytest

from app import provider
from app.provider import BedrockProvider, FakeProvider, Reply, build_prompt, facts_from_prompt

FACTS = {"item": "rice", "period": "March 2026", "units": 1280, "amount_inr": 79360}


class RecordingClient:
    """Stands in for boto3's bedrock-runtime client: records the call, answers in Converse's shape."""

    def __init__(self):
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": " Rice sold well. "}]}},
            "usage": {"inputTokens": 90, "outputTokens": 12, "totalTokens": 102},
            "stopReason": "end_turn",
        }


def test_prompt_carries_the_facts_as_json():
    prompt = build_prompt(FACTS)
    assert facts_from_prompt(prompt) == FACTS


def test_fake_gives_the_same_reply_twice():
    fake = FakeProvider()
    one, two = fake.write(build_prompt(FACTS)), fake.write(build_prompt(FACTS))
    assert one == two
    assert "79,360" in one.text and "March 2026" in one.text


def test_bedrock_makes_one_converse_call_with_no_network():
    client = RecordingClient()
    p = BedrockProvider(client=client, model_id="google.gemma-3-12b-it")
    reply = p.write("hello")
    assert reply == Reply(text="Rice sold well.", input_tokens=90, output_tokens=12)
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["modelId"] == "google.gemma-3-12b-it"
    assert call["messages"] == [{"role": "user", "content": [{"text": "hello"}]}]
    assert call["inferenceConfig"] == {"maxTokens": 120}


def test_model_id_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("MODEL_ID", "apac.amazon.nova-lite-v1:0")
    assert BedrockProvider(client=RecordingClient()).model == "apac.amazon.nova-lite-v1:0"


@pytest.mark.parametrize(
    ("env", "kind"), [(None, FakeProvider), ("fake", FakeProvider), ("bedrock", BedrockProvider)]
)
def test_get_provider_reads_provider(monkeypatch, env, kind):
    if env is None:
        monkeypatch.delenv("PROVIDER", raising=False)
    else:
        monkeypatch.setenv("PROVIDER", env)
    provider.get_provider.cache_clear()
    try:
        assert isinstance(provider.get_provider(), kind)
    finally:
        provider.get_provider.cache_clear()


def test_unknown_provider_is_an_error(monkeypatch):
    monkeypatch.setenv("PROVIDER", "openai")
    provider.get_provider.cache_clear()
    try:
        with pytest.raises(ValueError):
            provider.get_provider()
    finally:
        provider.get_provider.cache_clear()
