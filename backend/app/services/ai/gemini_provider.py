import json
from typing import Any

from google import genai
from pydantic import BaseModel, Field, ValidationError

from app.models.enums import SentimentType, TicketCategory, TicketPriority
from app.services.ai.base import (
    AIClassificationResult,
    AIDraftPreviewResult,
    AIProvider,
    AIProviderError,
    TicketAIContext,
)


class _GeminiTriagePayload(BaseModel):
    suggested_category: TicketCategory
    suggested_priority: TicketPriority
    sentiment: SentimentType
    is_urgent_flagged: bool
    confidence: float = Field(..., ge=0.0, le=1.0)
    reasoning: str = Field(..., min_length=3, max_length=2000)


class _GeminiFullAnalysisPayload(_GeminiTriagePayload):
    suggested_reply: str = Field(..., min_length=10, max_length=8000)


_TRIAGE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "suggested_category": {
            "type": "string",
            "enum": [item.value for item in TicketCategory],
        },
        "suggested_priority": {
            "type": "string",
            "enum": [item.value for item in TicketPriority],
        },
        "sentiment": {
            "type": "string",
            "enum": [item.value for item in SentimentType],
        },
        "is_urgent_flagged": {"type": "boolean"},
        "confidence": {"type": "number"},
        "reasoning": {"type": "string"},
    },
    "required": [
        "suggested_category",
        "suggested_priority",
        "sentiment",
        "is_urgent_flagged",
        "confidence",
        "reasoning",
    ],
}

_FULL_ANALYSIS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        **_TRIAGE_JSON_SCHEMA["properties"],
        "suggested_reply": {"type": "string"},
    },
    "required": [*_TRIAGE_JSON_SCHEMA["required"], "suggested_reply"],
}


def _extract_interaction_text(interaction: Any) -> str:
    """Safely extract text output from a google-genai Interaction object."""
    output_text = getattr(interaction, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    steps = getattr(interaction, "steps", None) or []
    for step in reversed(steps):
        if getattr(step, "type", None) == "model_output":
            for block in getattr(step, "content", None) or []:
                text = getattr(block, "text", None)
                if isinstance(text, str) and text.strip():
                    return text.strip()
    raise AIProviderError("Gemini response contained no output text.")


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


class GeminiProvider(AIProvider):
    """Google Gemini Interactions API provider with structured JSON output validation."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-4-hydrogen",
        timeout_seconds: float = 15.0,
        client: Any | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise AIProviderError("AI_API_KEY is not configured.")
        self.api_key = api_key.strip()
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _invoke_json(
        self,
        *,
        system_instruction: str,
        prompt: str,
        json_schema: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            client = self._get_client()
            interaction = client.interactions.create(
                model=self.model_name,
                system_instruction=system_instruction,
                input=prompt,
                store=False,
                response_format=json_schema,
                response_mime_type="application/json",
                timeout=self.timeout_seconds,
            )
        except AIProviderError:
            raise
        except TimeoutError as exc:
            raise AIProviderError("Gemini request timed out.") from exc
        except Exception as exc:
            raise AIProviderError(f"Gemini request failed: {type(exc).__name__}") from exc

        raw_text = _extract_interaction_text(interaction)
        cleaned = _strip_code_fences(raw_text)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise AIProviderError("Gemini returned invalid JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("Gemini JSON output must be an object.")
        return parsed

    def preview_triage(self, *, title: str, description: str) -> AIDraftPreviewResult:
        system_instruction = (
            "You are a support-ticket triage assistant for a multi-company SaaS CRM. "
            "Classify category, priority, customer sentiment, and urgency strictly using the provided draft. "
            "Return only valid JSON matching the requested schema."
        )
        prompt = (
            f"Ticket Draft Title: {title}\n"
            f"Ticket Draft Description:\n{description}\n"
        )
        raw = self._invoke_json(
            system_instruction=system_instruction,
            prompt=prompt,
            json_schema=_TRIAGE_JSON_SCHEMA,
        )
        try:
            validated = _GeminiTriagePayload.model_validate(raw)
        except ValidationError as exc:
            raise AIProviderError("Gemini triage JSON failed schema validation.") from exc

        return AIDraftPreviewResult(
            suggested_category=validated.suggested_category,
            suggested_priority=validated.suggested_priority,
            sentiment=validated.sentiment,
            is_urgent_flagged=validated.is_urgent_flagged,
            confidence=round(float(validated.confidence), 3),
            provider_used=self.provider_name,
            model_name=self.model_name,
            is_fallback=False,
            reasoning=validated.reasoning,
        )

    def analyze_ticket(self, context: TicketAIContext) -> AIClassificationResult:
        return self._run_ticket_analysis(context, tone=None, instructions=None)

    def suggest_reply(
        self,
        context: TicketAIContext,
        *,
        tone: str | None = None,
        instructions: str | None = None,
    ) -> AIClassificationResult:
        return self._run_ticket_analysis(context, tone=tone, instructions=instructions)

    def _run_ticket_analysis(
        self,
        context: TicketAIContext,
        *,
        tone: str | None,
        instructions: str | None,
    ) -> AIClassificationResult:
        system_instruction = (
            "You are a senior technical support assistant inside SupportDesk CRM. "
            "Analyze the customer ticket below and produce: suggested_category, suggested_priority, "
            "sentiment, is_urgent_flagged, confidence (0.0-1.0), short reasoning, and an editable "
            "customer-facing draft reply. Never invent facts or reference any other company."
        )
        prompt = _format_ticket_prompt(context, tone=tone, instructions=instructions)
        raw = self._invoke_json(
            system_instruction=system_instruction,
            prompt=prompt,
            json_schema=_FULL_ANALYSIS_JSON_SCHEMA,
        )
        try:
            validated = _GeminiFullAnalysisPayload.model_validate(raw)
        except ValidationError as exc:
            raise AIProviderError("Gemini analysis JSON failed schema validation.") from exc

        return AIClassificationResult(
            suggested_category=validated.suggested_category,
            suggested_priority=validated.suggested_priority,
            sentiment=validated.sentiment,
            is_urgent_flagged=validated.is_urgent_flagged,
            suggested_reply=validated.suggested_reply,
            confidence=round(float(validated.confidence), 3),
            provider_used=self.provider_name,
            model_name=self.model_name,
            is_fallback=False,
            reasoning=validated.reasoning,
        )


def _format_ticket_prompt(
    context: TicketAIContext,
    *,
    tone: str | None,
    instructions: str | None,
) -> str:
    comments_block = "\n".join(
        f"- [{c.created_at_iso}] {c.author_name} ({c.author_role}): {c.body}"
        for c in context.public_comments
    ) or "None yet."

    resolved_block = "\n".join(
        f"- {ref.ticket_number} ({ref.category}): {ref.title} -> {ref.resolution_summary}"
        for ref in context.same_company_resolved_tickets
    ) or "None available."

    extra_lines: list[str] = []
    if tone:
        extra_lines.append(f"Requested Reply Tone: {tone}")
    if instructions:
        extra_lines.append(f"Agent Drafting Instructions: {instructions}")
    extra_section = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

    return (
        f"Company: {context.company_name}\n"
        f"Customer Contact: {context.contact_name}\n"
        f"Ticket Number: {context.ticket_number}\n"
        f"Current Category: {context.current_category.value}\n"
        f"Current Priority: {context.current_priority.value}\n"
        f"Title: {context.title}\n"
        f"Description:\n{context.description}\n\n"
        f"Public Conversation History (internal notes strictly excluded):\n{comments_block}\n\n"
        f"Same-Company Previously Resolved Tickets:\n{resolved_block}"
        f"{extra_section}\n"
    )
