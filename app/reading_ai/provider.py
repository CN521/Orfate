import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import Protocol


class Provider(Protocol):
    def generate(
        self, purpose: str, inputs: Mapping, stream: bool
    ) -> AsyncIterator[str]: ...


class FixtureProvider:
    """Local, deterministic prose used to exercise the live writing contract."""

    def __init__(self, model: str, prompt: str):
        self.model = model
        self.prompt = prompt

    async def generate(self, purpose, inputs, stream):
        if purpose != "reading" or not self.prompt or not self.model:
            raise ValueError("Unsupported interpretation configuration")
        tiers = inputs["tiers_display"]
        element = next(
            (name.capitalize() for name, tier in tiers.items() if tier == "yong"), None
        )
        subject = "you" if inputs["subject"] == "you" else "this person"
        prose = [
            "Local preview · ",
            f"The reading points to {element} as a source of support for {subject}. "
            if element
            else "This reading leaves the source of support open. ",
            "Begin by noticing how the elements show up in the composition. ",
            "When a detail is uncertain, give more weight to the patterns that hold across the possible charts."
            if inputs["robust"]
            else "Let the composition guide your attention to the balance between the elements.",
        ]
        if not stream:
            yield "".join(prose)
            return
        for part in prose:
            await asyncio.sleep(0.3)
            yield part
