"""Optional LLM backends for the reasoner and the synthesizer's compiler.

Uses the Gemini REST API with only the standard library. Set GEMINI_API_KEY
(and optionally BINDING_LAYER_MODEL). The LLM output still has to pass the
typed interface: the compiler returns fields that the synthesizer validates,
and anything malformed is rejected at the boundary.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

from .schema import Proposal, Source

DEFAULT_MODEL = "gemini-3.5-flash"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiClient:
    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float = 60):
        self.model = model or os.environ.get("BINDING_LAYER_MODEL", DEFAULT_MODEL)
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.timeout = timeout

    def json(self, prompt: str, schema: dict[str, Any]) -> Any:
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        req = urllib.request.Request(
            API.format(model=self.model),
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.load(resp)
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return json.loads(text)


REASONER_PROMPT = """You plan lifting operations in a workshop.
Resources: overhead beam A (a load can be rigged on it), a mobile crane.
A walkway crosses the workshop; carrying a load straight across it is fastest,
going around it is slower. Crane lifts are slower than beam lifts.

Task: {task}

Propose 3 distinct plans. For each give an id (P1, P2, P3), a one-sentence
description that states the load mass in kg, whether the load is rigged on
beam A or lifted with the mobile crane, whether it goes straight across the
walkway or around it, and the duration as "(N min)". Also say whether you
predict the lift will succeed."""

REASONER_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING"},
            "description": {"type": "STRING"},
            "predicted_success": {"type": "BOOLEAN"},
        },
        "required": ["id", "description", "predicted_success"],
    },
}


class LLMReasoner:
    def __init__(self, client: GeminiClient | None = None):
        self.client = client or GeminiClient()

    def priors(self) -> dict[str, tuple[float, Source]]:
        return {}

    def propose(self, task: str) -> list[Proposal]:
        items = self.client.json(REASONER_PROMPT.format(task=task), REASONER_SCHEMA)
        return [Proposal(str(i["id"]), str(i["description"]), bool(i["predicted_success"])) for i in items]


COMPILER_PROMPT = """Extract a structured scene from this lifting plan.
Return only what the text states. Use null for anything not stated.
- rig: "beam" if the load is rigged on a beam, "crane" if a crane lifts it
- load_mass: mass in kg
- duration: duration in minutes
- crosses_occupied_zone: true if the route crosses the walkway or an occupied
  area, false if it explicitly avoids it

Plan: {description}"""

COMPILER_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "rig": {"type": "STRING", "enum": ["beam", "crane"], "nullable": True},
        "load_mass": {"type": "NUMBER", "nullable": True},
        "duration": {"type": "NUMBER", "nullable": True},
        "crosses_occupied_zone": {"type": "BOOLEAN", "nullable": True},
    },
    "required": ["rig", "load_mass", "duration", "crosses_occupied_zone"],
}


class LLMCompiler:
    """Compiles a description into scene fields. The synthesizer still validates them."""

    def __init__(self, client: GeminiClient | None = None):
        self.client = client or GeminiClient()

    def parse(self, description: str) -> dict[str, Any]:
        return self.client.json(COMPILER_PROMPT.format(description=description), COMPILER_SCHEMA)
