import re

from app.models.enums import SentimentType, TicketCategory, TicketPriority
from app.services.ai.base import (
    AIClassificationResult,
    AIDraftPreviewResult,
    AIProvider,
    TicketAIContext,
)

CATEGORY_KEYWORDS: dict[TicketCategory, tuple[str, ...]] = {
    TicketCategory.BILLING: (
        "invoice",
        "billing",
        "payment",
        "charge",
        "refund",
        "subscription",
        "card",
        "tax",
        "receipt",
        "csv",
    ),
    TicketCategory.BUG: (
        "bug",
        "crash",
        "exception",
        "traceback",
        "500",
        "broken",
        "null",
        "freeze",
        "unresponsive",
        "fail",
    ),
    TicketCategory.ACCOUNT: (
        "login",
        "password",
        "sso",
        "saml",
        "mfa",
        "2fa",
        "permission",
        "role",
        "locked",
        "access",
        "seat",
    ),
    TicketCategory.TECHNICAL: (
        "api",
        "webhook",
        "timeout",
        "latency",
        "ssl",
        "tls",
        "dns",
        "docker",
        "database",
        "sync",
        "export",
        "integration",
    ),
    TicketCategory.FEATURE_REQUEST: (
        "feature",
        "enhancement",
        "request",
        "roadmap",
        "would be nice",
        "support for",
        "dark mode",
        "add option",
    ),
}

URGENT_KEYWORDS: tuple[str, ...] = (
    "outage",
    "production down",
    "system down",
    "entire team blocked",
    "data loss",
    "security breach",
    "unauthorized access",
    "cannot login",
    "critical outage",
    "p0",
    "sev1",
    "immediately",
    "down for all",
)

HIGH_KEYWORDS: tuple[str, ...] = (
    "blocked",
    "failing",
    "payment failed",
    "error 500",
    "500 error",
    "timeout",
    "broken",
    "sla",
    "urgent",
    "asap",
    "deadline",
    "unable to export",
)

LOW_KEYWORDS: tuple[str, ...] = (
    "typo",
    "cosmetic",
    "minor",
    "whenever",
    "question",
    "how do i",
    "feature request",
    "suggestion",
    "nice to have",
)

ANGRY_KEYWORDS: tuple[str, ...] = (
    "unacceptable",
    "furious",
    "terrible",
    "worst",
    "useless",
    "lawsuit",
    "ridiculous",
    "cancel our contract",
    "cancel subscription",
    "demand a refund",
    "completely broken",
    "wasting our time",
)

FRUSTRATED_KEYWORDS: tuple[str, ...] = (
    "frustrated",
    "still broken",
    "still waiting",
    "again",
    "days without",
    "stuck",
    "disappointed",
    "annoying",
    "blocking our",
    "multiple times",
)

POSITIVE_KEYWORDS: tuple[str, ...] = (
    "thank you",
    "thanks",
    "appreciate",
    "great job",
    "awesome",
    "love the",
    "helpful",
    "resolved quickly",
)


def _classify_category(text: str) -> tuple[TicketCategory, list[str]]:
    lowered = text.lower()
    best_cat = TicketCategory.GENERAL
    best_hits: list[str] = []
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = [kw for kw in keywords if kw in lowered]
        if len(hits) > len(best_hits):
            best_cat = category
            best_hits = hits
    return best_cat, best_hits


def _classify_priority(text: str) -> tuple[TicketPriority, list[str]]:
    lowered = text.lower()
    urgent_hits = [kw for kw in URGENT_KEYWORDS if kw in lowered]
    if urgent_hits:
        return TicketPriority.URGENT, urgent_hits

    high_hits = [kw for kw in HIGH_KEYWORDS if kw in lowered]
    if high_hits:
        return TicketPriority.HIGH, high_hits

    low_hits = [kw for kw in LOW_KEYWORDS if kw in lowered]
    if low_hits:
        return TicketPriority.LOW, low_hits

    return TicketPriority.MEDIUM, []


def _classify_sentiment(text: str) -> tuple[SentimentType, list[str]]:
    lowered = text.lower()
    angry_hits = [kw for kw in ANGRY_KEYWORDS if kw in lowered]
    exclamations = text.count("!")
    caps_words = len(re.findall(r"\b[A-Z]{4,}\b", text))
    if angry_hits or (exclamations >= 3 and caps_words >= 2):
        return SentimentType.ANGRY, angry_hits or ["emphatic punctuation/caps"]

    frustrated_hits = [kw for kw in FRUSTRATED_KEYWORDS if kw in lowered]
    if frustrated_hits or exclamations >= 2:
        return SentimentType.FRUSTRATED, frustrated_hits or ["repeated emphasis"]

    positive_hits = [kw for kw in POSITIVE_KEYWORDS if kw in lowered]
    if positive_hits:
        return SentimentType.POSITIVE, positive_hits

    return SentimentType.NEUTRAL, []


def _build_combined_text(context: TicketAIContext) -> str:
    comment_text = " ".join(c.body for c in context.public_comments if c.author_role == "customer")
    return f"{context.title}\n{context.description}\n{comment_text}".strip()


class RuleBasedFallbackProvider(AIProvider):
    """Deterministic keyword and heuristic fallback AI provider requiring no API keys."""

    provider_name = "fallback_rules"
    model_name = "deterministic-v1"

    def preview_triage(self, *, title: str, description: str) -> AIDraftPreviewResult:
        combined = f"{title}\n{description}"
        category, cat_hits = _classify_category(combined)
        priority, prio_hits = _classify_priority(combined)
        sentiment, sent_hits = _classify_sentiment(combined)
        is_urgent = priority == TicketPriority.URGENT or sentiment == SentimentType.ANGRY

        reason_parts = [
            f"Rule-based classification chose category='{category.value}'"
            + (f" (matched: {', '.join(cat_hits[:3])})" if cat_hits else " (default general)"),
            f"priority='{priority.value}'"
            + (f" (matched: {', '.join(prio_hits[:3])})" if prio_hits else " (default medium)"),
            f"sentiment='{sentiment.value}'"
            + (f" (signals: {', '.join(sent_hits[:3])})" if sent_hits else ""),
        ]
        confidence = 0.78 if (cat_hits or prio_hits or sent_hits) else 0.58

        return AIDraftPreviewResult(
            suggested_category=category,
            suggested_priority=priority,
            sentiment=sentiment,
            is_urgent_flagged=is_urgent,
            confidence=confidence,
            provider_used=self.provider_name,
            model_name=self.model_name,
            is_fallback=True,
            reasoning="; ".join(reason_parts) + ".",
        )

    def analyze_ticket(self, context: TicketAIContext) -> AIClassificationResult:
        return self._evaluate(context, tone=None, instructions=None)

    def suggest_reply(
        self,
        context: TicketAIContext,
        *,
        tone: str | None = None,
        instructions: str | None = None,
    ) -> AIClassificationResult:
        return self._evaluate(context, tone=tone, instructions=instructions)

    def _evaluate(
        self,
        context: TicketAIContext,
        *,
        tone: str | None,
        instructions: str | None,
    ) -> AIClassificationResult:
        combined = _build_combined_text(context)
        category, cat_hits = _classify_category(combined)
        priority, prio_hits = _classify_priority(combined)
        sentiment, sent_hits = _classify_sentiment(combined)
        is_urgent = priority == TicketPriority.URGENT or sentiment == SentimentType.ANGRY

        first_name = context.contact_name.split()[0] if context.contact_name else "there"
        tone_prefix = ""
        if sentiment in (SentimentType.ANGRY, SentimentType.FRUSTRATED) or tone == "empathetic":
            tone_prefix = (
                "We sincerely apologize for the disruption and frustration this has caused your team. "
                "We are prioritizing your case immediately.\n\n"
            )
        elif tone == "concise":
            tone_prefix = "Thanks for flagging this — here is our immediate update.\n\n"

        next_steps_by_category: dict[TicketCategory, str] = {
            TicketCategory.BILLING: (
                "Our billing and engineering team is reviewing your invoice, export, and payment logs. "
                "Please confirm any affected invoice numbers or approximate timestamps if available."
            ),
            TicketCategory.TECHNICAL: (
                "We are inspecting system logs, timeouts, and integration telemetry for your workspace. "
                "If you have request IDs or recent error logs (.log/.json/.txt), feel free to attach them here."
            ),
            TicketCategory.ACCOUNT: (
                "We are checking your organization's authentication, SSO, and user-permission settings. "
                "Please share the affected account email(s) so we can verify access safely."
            ),
            TicketCategory.BUG: (
                "Our engineers are reproducing this behavior against your workspace configuration. "
                "Please let us know any exact reproduction steps or browser/API responses you observed."
            ),
            TicketCategory.FEATURE_REQUEST: (
                "Thank you for sharing this workflow feedback. We have logged your use case with our product "
                "and solutions team and will follow up with any supported configuration workarounds."
            ),
            TicketCategory.GENERAL: (
                "We have reviewed your request and assigned it to our support team for investigation. "
                "We will share a concrete update shortly."
            ),
        }

        ref_snippet = ""
        if context.same_company_resolved_tickets:
            ref = context.same_company_resolved_tickets[0]
            ref_snippet = (
                f"\n\nNote from your organization's prior resolved ticket {ref.ticket_number} "
                f"({ref.title}): {ref.resolution_summary}"
            )

        instruction_note = (
            f"\n\nAdditional context addressed: {instructions.strip()}"
            if instructions and instructions.strip()
            else ""
        )

        reply = (
            f"Hi {first_name},\n\n"
            f"Thank you for reaching out regarding {context.ticket_number} (\"{context.title}\").\n\n"
            f"{tone_prefix}"
            f"{next_steps_by_category[category]}"
            f"{ref_snippet}"
            f"{instruction_note}\n\n"
            f"Best regards,\nSupportDesk CRM Support Team"
        )

        signals = [
            f"category={category.value}" + (f" ({', '.join(cat_hits[:3])})" if cat_hits else ""),
            f"priority={priority.value}" + (f" ({', '.join(prio_hits[:3])})" if prio_hits else ""),
            f"sentiment={sentiment.value}" + (f" ({', '.join(sent_hits[:3])})" if sent_hits else ""),
        ]
        confidence = 0.8 if (cat_hits or prio_hits or sent_hits) else 0.62

        return AIClassificationResult(
            suggested_category=category,
            suggested_priority=priority,
            sentiment=sentiment,
            is_urgent_flagged=is_urgent,
            suggested_reply=reply,
            confidence=confidence,
            provider_used=self.provider_name,
            model_name=self.model_name,
            is_fallback=True,
            reasoning="Deterministic rule-based analysis: " + "; ".join(signals) + ".",
        )
