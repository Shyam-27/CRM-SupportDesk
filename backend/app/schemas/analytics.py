import uuid

from pydantic import BaseModel

from app.models.enums import TicketCategory, TicketPriority, TicketStatus, UserRole
from app.schemas.ticket import TicketSummaryResponse


class StatusCountItem(BaseModel):
    status: TicketStatus
    count: int


class PriorityCountItem(BaseModel):
    priority: TicketPriority
    count: int
    open_count: int


class CategoryCountItem(BaseModel):
    category: TicketCategory
    count: int


class AgentWorkloadItem(BaseModel):
    user_id: uuid.UUID
    full_name: str
    role: UserRole
    is_active: bool
    is_available: bool
    open_tickets: int
    resolved_tickets: int
    breached_tickets: int


class TicketTrendPoint(BaseModel):
    date: str
    created_count: int
    resolved_count: int


class AnalyticsDashboardResponse(BaseModel):
    """Server-computed SQL dashboard metrics scoped to the caller's role and tenant."""

    scope_company_id: uuid.UUID | None
    total_tickets: int
    open_tickets: int
    resolved_tickets: int
    closed_tickets: int
    avg_resolution_hours: float | None
    sla_compliance_percentage: float
    first_response_breaches: int
    resolution_breaches: int
    tickets_by_status: list[StatusCountItem]
    tickets_by_priority: list[PriorityCountItem]
    tickets_by_category: list[CategoryCountItem]
    agent_workload: list[AgentWorkloadItem]
    ticket_trends: list[TicketTrendPoint]
    recent_activity: list[TicketSummaryResponse]
