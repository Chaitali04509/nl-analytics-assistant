"""LLM SQL generation with Claude, grounded on retrieved dictionary context."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import anthropic

from nlqa.prompts import OUTPUT_SCHEMA, PROMPT_VERSION, SYSTEM_PROMPT, USER_TEMPLATE


@dataclass
class Generation:
    sql: str
    explanation: str
    tables_used: list[str]
    ambiguities: list[str]
    model_confidence: float
    model: str
    prompt_version: str = PROMPT_VERSION
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str | None = None
    notes: list[str] = field(default_factory=list)


class GenerationError(RuntimeError):
    pass


class SQLGenerator:
    def __init__(self, model: str, effort: str = "medium", client: anthropic.Anthropic | None = None):
        # Zero-arg client: picks up ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def generate(self, question: str, context: str) -> Generation:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": USER_TEMPLATE.format(context=context, question=question)}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
                },
                # If the primary model declines, the API re-runs on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as e:
            raise GenerationError(f"rate limited: {e}") from e
        except anthropic.APIStatusError as e:
            raise GenerationError(f"API error {e.status_code}: {e}") from e
        except anthropic.APIConnectionError as e:
            raise GenerationError(f"connection error: {e}") from e

        if response.stop_reason != "end_turn":
            raise GenerationError(f"no usable output (stop_reason={response.stop_reason})")
        text = next((b.text for b in reversed(response.content) if b.type == "text"), None)
        if text is None:
            raise GenerationError("response had no text block")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise GenerationError(f"model returned invalid JSON: {e}") from e

        notes = []
        if response.model != self.model:
            notes.append(f"served by fallback model {response.model}")
        return Generation(
            sql=data["sql"].strip(),
            explanation=data["explanation"],
            tables_used=[t.upper() for t in data["tables_used"]],
            ambiguities=list(data["ambiguities"]),
            model_confidence=max(0.0, min(1.0, float(data["confidence"]))),
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            stop_reason=response.stop_reason,
            notes=notes,
        )
