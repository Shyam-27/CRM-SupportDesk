import logging
import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AppException
from app.models.ai_analysis import AIAnalysis
from app.repositories import ai_repository
from app.services.ai.base import (
    AIClassificationResult,
    AIDraftPreviewResult,
    AIProvider,
    AIProviderError,
    PublicCommentContext,
    SameCompanyResolvedContext,
    TicketAIContext,
)
from app.services.ai.fallback_provider import RuleBasedFallbackProvider
from app.services.ai.gemini_provider import GeminiProvider

logger = logging.getLogger(__name__)


class AIService:
    """Orchestrates Gemini inference with safe tenant scoping and deterministic fallback."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        primary_provider: AIProvider | None = None,
        fallback_provider: AIProvider | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.fallback_provider = fallback_provider or RuleBasedFallbackProvider()
        self.primary_provider = primary_provider or self._build_primary_provider()

    def _build_primary_provider(self) -> AIProvider | None:
        provider_name = self.settings.AI_PROVIDER.strip().lower()
        api_key = self.settings.AI_API_KEY.strip()
        if provider_name != "gemini" or not api_key:
            return None
        return GeminiProvider(
            api_key=api_key,
            model_name=self.settings.AI_MODEL,
            timeout_seconds=self.settings.AI_TIMEOUT_SECONDS,
        )

    def build_ticket_context(
        self, db: Session, *, ticket_id: uuid.UUID
    ) -> TicketAIContext:
        """Build a tenant-isolated AI context strictly excluding internal notes."""
        ticket = ai_repository.get_ticket_for_ai(db, ticket_id)
        if ticket is None:
            raise AppException(
                code="TICKET_NOT_FOUND",
                message="Ticket not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        public_comments = ai_repository.get_public_comments(db, ticket.id)
        # Defense-in-depth guard: verify no internal notes enter AI prompt context.
        safe_comments = [
            PublicCommentContext(
                author_role=comment.author.role.value if comment.author else "unknown",
                author_name=comment.author.full_name if comment.author else "User",
                body=comment.body,
                created_at_iso=comment.created_at.isoformat(),
            )
            for comment in public_comments
            if not comment.is_internal
        ]

        resolved_rows = ai_repository.get_same_company_resolved_tickets(
            db,
            company_id=ticket.company_id,
            exclude_ticket_id=ticket.id,
            limit=3,
        )
        safe_resolved = [
            SameCompanyResolvedContext(
                ticket_number=item.ticket_number,
                title=item.title,
                category=item.category.value,
                resolution_summary=(last_reply or item.description)[:280],
            )
            for item, last_reply in resolved_rows
            if item.company_id == ticket.company_id
        ]

        return TicketAIContext(
            ticket_id=str(ticket.id),
            ticket_number=ticket.ticket_number,
            company_id=str(ticket.company_id),
            company_name=ticket.company.name if ticket.company else "Customer Company",
            contact_name=ticket.contact.full_name if ticket.contact else "Customer",
            title=ticket.title,
            description=ticket.description,
            current_category=ticket.category,
            current_priority=ticket.priority,
            public_comments=safe_comments,
            same_company_resolved_tickets=safe_resolved,
        )

    def predict_draft(self, *, title: str, description: str) -> AIDraftPreviewResult:
        """Predict category and priority for an unsaved ticket draft."""
        if self.primary_provider is not None:
            try:
                return self.primary_provider.preview_triage(
                    title=title, description=description
                )
            except AIProviderError as exc:
                logger.warning("Primary AI draft prediction failed; using fallback (%s)", exc)
            except Exception as exc:
                logger.warning(
                    "Unexpected AI draft prediction error (%s); using fallback",
                    type(exc).__name__,
                )
                fallback = self.fallback_provider.preview_triage(
                    title=title, description=description
                )
                return AIDraftPreviewResult(
                    suggested_category=fallback.suggested_category,
                    suggested_priority=fallback.suggested_priority,
                    sentiment=fallback.sentiment,
                    is_urgent_flagged=fallback.is_urgent_flagged,
                    confidence=fallback.confidence,
                    provider_used=fallback.provider_used,
                    model_name=fallback.model_name,
                    is_fallback=True,
                    reasoning=f"{fallback.reasoning} [Fallback after provider error]",
                )
            fallback = self.fallback_provider.preview_triage(
                title=title, description=description
            )
            return AIDraftPreviewResult(
                suggested_category=fallback.suggested_category,
                suggested_priority=fallback.suggested_priority,
                sentiment=fallback.sentiment,
                is_urgent_flagged=fallback.is_urgent_flagged,
                confidence=fallback.confidence,
                provider_used=fallback.provider_used,
                model_name=fallback.model_name,
                is_fallback=True,
                reasoning=f"{fallback.reasoning} [Fallback after provider unavailability]",
            )

        return self.fallback_provider.preview_triage(
            title=title, description=description
        )

    def analyze_ticket(self, db: Session, *, ticket_id: uuid.UUID) -> AIAnalysis:
        """Run ticket triage & reply suggestion and persist results to ai_analyses."""
        context = self.build_ticket_context(db, ticket_id=ticket_id)
        result = self._execute_with_fallback(
            lambda provider: provider.analyze_ticket(context)
        )
        return ai_repository.create_analysis(db, ticket_id=ticket_id, result=result)

    def suggest_reply(
        self,
        db: Session,
        *,
        ticket_id: uuid.UUID,
        tone: str | None = None,
        instructions: str | None = None,
    ) -> AIAnalysis:
        """Generate an editable draft reply and persist results to ai_analyses."""
        context = self.build_ticket_context(db, ticket_id=ticket_id)
        result = self._execute_with_fallback(
            lambda provider: provider.suggest_reply(
                context, tone=tone, instructions=instructions
            )
        )
        return ai_repository.create_analysis(db, ticket_id=ticket_id, result=result)

    def list_analyses(
        self,
        db: Session,
        *,
        ticket_id: uuid.UUID,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[AIAnalysis], int]:
        """Return persisted analyses for an existing ticket."""
        ticket = ai_repository.get_ticket_for_ai(db, ticket_id)
        if ticket is None:
            raise AppException(
                code="TICKET_NOT_FOUND",
                message="Ticket not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return ai_repository.list_analyses_for_ticket(
            db, ticket_id, skip=skip, limit=limit
        )

    def _execute_with_fallback(
        self,
        runner,
    ) -> AIClassificationResult:
        if self.primary_provider is not None:
            try:
                return runner(self.primary_provider)
            except AIProviderError as exc:
                logger.warning("Primary AI provider failed; falling back (%s)", exc)
                fallback_result = runner(self.fallback_provider)
                return AIClassificationResult(
                    suggested_category=fallback_result.suggested_category,
                    suggested_priority=fallback_result.suggested_priority,
                    sentiment=fallback_result.sentiment,
                    is_urgent_flagged=fallback_result.is_urgent_flagged,
                    suggested_reply=fallback_result.suggested_reply,
                    confidence=fallback_result.confidence,
                    provider_used=fallback_result.provider_used,
                    model_name=fallback_result.model_name,
                    is_fallback=True,
                    reasoning=f"{fallback_result.reasoning} [Fallback reason: {exc}]",
                )
            except Exception as exc:
                logger.warning(
                    "Unexpected AI provider exception (%s); falling back",
                    type(exc).__name__,
                )
                fallback_result = runner(self.fallback_provider)
                return AIClassificationResult(
                    suggested_category=fallback_result.suggested_category,
                    suggested_priority=fallback_result.suggested_priority,
                    sentiment=fallback_result.sentiment,
                    is_urgent_flagged=fallback_result.is_urgent_flagged,
                    suggested_reply=fallback_result.suggested_reply,
                    confidence=fallback_result.confidence,
                    provider_used=fallback_result.provider_used,
                    model_name=fallback_result.model_name,
                    is_fallback=True,
                    reasoning=f"{fallback_result.reasoning} [Fallback reason: {type(exc).__name__}]",
                )

        return runner(self.fallback_provider)
