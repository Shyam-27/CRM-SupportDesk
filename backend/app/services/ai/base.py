from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.models.enums import SentimentType, TicketCategory, TicketPriority


class AIProviderError(Exception):
    """Raised when an external AI provider fails, times out, or returns invalid output."""


@dataclass(frozen=True, slots=True)
class PublicCommentContext:
    """Customer-safe public comment entry used inside AI prompts (never internal notes)."""

    author_role: str
    author_name: str
    body: str
    created_at_iso: str


@dataclass(frozen=True, slots=True)
class SameCompanyResolvedContext:
    """Resolved reference ticket strictly belonging to the same company."""

    ticket_number: str
    title: str
    category: str
    resolution_summary: str


@dataclass(frozen=True, slots=True)
class TicketAIContext:
    """Tenant-isolated, internal-note-free ticket payload passed to AI providers."""

    ticket_id: str
    ticket_number: str
    company_id: str
    company_name: str
    contact_name: str
    title: str
    description: str
    current_category: TicketCategory
    current_priority: TicketPriority
    public_comments: list[PublicCommentContext] = field(default_factory=list)
    same_company_resolved_tickets: list[SameCompanyResolvedContext] = field(
        default_factory=list
    )


@dataclass(frozen=True, slots=True)
class AIClassificationResult:
    """Structured ticket intelligence and reply suggestion output."""

    suggested_category: TicketCategory
    suggested_priority: TicketPriority
    sentiment: SentimentType
    is_urgent_flagged: bool
    suggested_reply: str | None
    confidence: float
    provider_used: str
    model_name: str | None
    is_fallback: bool
    reasoning: str


@dataclass(frozen=True, slots=True)
class AIDraftPreviewResult:
    """Structured triage prediction output for an unsaved ticket draft."""

    suggested_category: TicketCategory
    suggested_priority: TicketPriority
    sentiment: SentimentType
    is_urgent_flagged: bool
    confidence: float
    provider_used: str
    model_name: str | None
    is_fallback: bool
    reasoning: str


class AIProvider(ABC):
    """Abstract interface implemented by external LLM providers and deterministic fallback."""

    provider_name: str

    @abstractmethod
    def analyze_ticket(self, context: TicketAIContext) -> AIClassificationResult:
        """Classify ticket category, priority, sentiment, urgency, and draft reply."""

    @abstractmethod
    def suggest_reply(
        self,
        context: TicketAIContext,
        *,
        tone: str | None = None,
        instructions: str | None = None,
    ) -> AIClassificationResult:
        """Generate an editable support agent draft reply alongside triage signals."""

    @abstractmethod
    def preview_triage(self, *, title: str, description: str) -> AIDraftPreviewResult:
        """Predict category, priority, sentiment, and urgency before ticket submission."""
