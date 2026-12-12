import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.ai import (
    AIAnalysisListResponse,
    AIAnalysisResponse,
    AIDraftPredictionResponse,
    AIPredictDraftRequest,
    AISuggestReplyRequest,
)
from app.services.ai import AIService

router = APIRouter(prefix="/ai", tags=["AI Assistant"])


def get_ai_service() -> AIService:
    """Dependency returning configured AIService (Gemini with deterministic fallback)."""
    return AIService()


@router.post("/predict", response_model=AIDraftPredictionResponse)
def predict_ticket_draft(
    payload: AIPredictDraftRequest,
    _current_user: User = Depends(get_current_user),
    ai_service: AIService = Depends(get_ai_service),
) -> AIDraftPredictionResponse:
    """Predict advisory category, priority, and sentiment from an unsaved ticket draft."""
    result = ai_service.predict_draft(
        title=payload.title,
        description=payload.description,
    )
    return AIDraftPredictionResponse(
        suggested_category=result.suggested_category,
        suggested_priority=result.suggested_priority,
        sentiment=result.sentiment,
        is_urgent_flagged=result.is_urgent_flagged,
        confidence=result.confidence,
        provider_used=result.provider_used,
        model_name=result.model_name,
        is_fallback=result.is_fallback,
        reasoning=result.reasoning,
    )


@router.post("/tickets/{ticket_id}/analyze", response_model=AIAnalysisResponse)
def analyze_ticket(
    ticket_id: uuid.UUID,
    _staff_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
    ai_service: AIService = Depends(get_ai_service),
) -> AIAnalysisResponse:
    """Run ticket classification, sentiment, urgency analysis, and draft reply generation."""
    record = ai_service.analyze_ticket(db, ticket_id=ticket_id)
    return AIAnalysisResponse.model_validate(record)


@router.get("/tickets/{ticket_id}/analyses", response_model=AIAnalysisListResponse)
def list_ticket_analyses(
    ticket_id: uuid.UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    _staff_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
    ai_service: AIService = Depends(get_ai_service),
) -> AIAnalysisListResponse:
    """Retrieve persisted AI analyses for a ticket ordered newest first."""
    items, total = ai_service.list_analyses(
        db, ticket_id=ticket_id, skip=skip, limit=limit
    )
    return AIAnalysisListResponse(
        items=[AIAnalysisResponse.model_validate(item) for item in items],
        total=total,
    )


@router.post("/tickets/{ticket_id}/suggest-reply", response_model=AIAnalysisResponse)
def suggest_ticket_reply(
    ticket_id: uuid.UUID,
    payload: AISuggestReplyRequest | None = None,
    _staff_user: User = Depends(
        require_roles(UserRole.AGENT, UserRole.TEAM_LEAD, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
    ai_service: AIService = Depends(get_ai_service),
) -> AIAnalysisResponse:
    """Generate an editable draft response using same-company context without internal notes."""
    tone = payload.tone if payload else "professional"
    instructions = payload.instructions if payload else None
    record = ai_service.suggest_reply(
        db,
        ticket_id=ticket_id,
        tone=tone,
        instructions=instructions,
    )
    return AIAnalysisResponse.model_validate(record)
