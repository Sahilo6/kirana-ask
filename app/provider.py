"""The provider seam: ONE small interface for "turn facts into a sentence".

    FakeProvider     tests and CI: a fixed sentence, no network, no cost
    BedrockProvider  the real model: one Bedrock Converse call (Gemma 3 12B by default)

The rest of the app only calls provider.write(prompt). It never knows which one it got.
"""

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

DEFAULT_MODEL_ID = "google.gemma-3-12b-it"
DEFAULT_REGION = "ap-south-1"
FACTS_PREFIX = "FACTS_JSON:"


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    """Anything with a .model name and a write(prompt) -> Reply method fits."""

    model: str

    def write(self, prompt: str) -> Reply: ...


def build_prompt(facts: dict) -> str:
    """The instructions, then the facts as JSON on their own line, after FACTS_JSON:."""
    return (
        "You write one short, plain English sentence for a shop manager at Kesar Kirana Stores.\n"
        "Use ONLY the facts below. Write every number exactly as it appears in the facts.\n"
        "Do not round, add, compare or work out any other number. No other numbers at all.\n"
        f"{FACTS_PREFIX} {json.dumps(facts)}"
    )


def facts_from_prompt(prompt: str) -> dict:
    """Read the facts back out of a prompt (the fake uses this)."""
    for line in prompt.splitlines():
        if line.startswith(FACTS_PREFIX):
            return json.loads(line[len(FACTS_PREFIX) :])
    raise ValueError("prompt has no FACTS_JSON line")


class FakeProvider:
    """A stand-in model for tests and CI: same facts in, same sentence out, every time."""

    model = "fake"

    def write(self, prompt: str) -> Reply:
        f = facts_from_prompt(prompt)
        text = (
            f"In {f['period']}, Kesar Kirana sold {f['units']:,} units of {f['item']} "
            f"worth Rs {f['amount_inr']:,}."
        )
        return Reply(text=text)


class BedrockProvider:
    """The real model: ONE Converse call per write(). The boto3 client is made on first use."""

    def __init__(self, client=None, model_id: str | None = None, region: str | None = None):
        self.model = model_id or os.environ.get("MODEL_ID", DEFAULT_MODEL_ID)
        self.region = region or os.environ.get("AWS_REGION", DEFAULT_REGION)
        self._client = client

    def _get_client(self):
        if self._client is None:
            import boto3  # imported here so tests with the fake never need AWS set up

            self._client = boto3.client("bedrock-runtime", region_name=self.region)
        return self._client

    def write(self, prompt: str) -> Reply:
        resp = self._get_client().converse(
            modelId=self.model,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 120},
        )
        return Reply(
            text=resp["output"]["message"]["content"][0]["text"].strip(),
            input_tokens=resp["usage"]["inputTokens"],
            output_tokens=resp["usage"]["outputTokens"],
        )


def provider_name() -> str:
    return os.environ.get("PROVIDER", "fake")


@lru_cache(maxsize=1)
def get_provider() -> Provider:
    """PROVIDER=fake (the default) or PROVIDER=bedrock. Made once, then reused."""
    name = provider_name()
    if name == "fake":
        return FakeProvider()
    if name == "bedrock":
        return BedrockProvider()
    raise ValueError(f"PROVIDER must be fake or bedrock, not {name!r}")
