import uuid

from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.models.enums import TicketCategory, TicketPriority, TicketStatus, UserRole
from app.repositories import analytics_repository
from app.schemas.analytics import (
    AgentWorkloadItem,
    AnalyticsDashboardResponse,
    CategoryCountItem,
    PriorityCountItem,
    StatusCountItem,
    TicketTrendPoint,
)
from app.services import ticket_service


def get_dashboard_analytics(
    db: Session,
    *,
    tenant: TenantScope,
    requested_company_id: uuid.UUID | None = None,
    trend_days: int = 14,
) -> AnalyticsDashboardResponse:
    """Return SQL-aggregated dashboard metrics strictly scoped by role and company."""
    scoped_company_id = tenant.resolve_company_filter(requested_company_id)

    summary = analytics_repository.get_ticket_summary_aggregates(
        db, company_id=scoped_company_id
    )
    status_counts = analytics_repository.get_status_counts(
        db, company_id=scoped_company_id
    )
    priority_counts = analytics_repository.get_priority_counts(
        db, company_id=scoped_company_id
    )
    category_counts = analytics_repository.get_category_counts(
        db, company_id=scoped_company_id
    )
    sla_metrics = analytics_repository.get_sla_aggregates(
        db, company_id=scoped_company_id
    )

    if tenant.is_customer:
        workload_rows: list[dict] = []
    elif tenant.user.role == UserRole.AGENT:
        workload_rows = analytics_repository.get_agent_workload(
            db, company_id=scoped_company_id, only_user_id=tenant.user.id
        )
    else:
        workload_rows = analytics_repository.get_agent_workload(
            db, company_id=scoped_company_id, only_user_id=None
        )

    trends = analytics_repository.get_ticket_trends(
        db, company_id=scoped_company_id, days=trend_days
    )
    recent_tickets = analytics_repository.get_recent_tickets(
        db, company_id=scoped_company_id, limit=5
    )

    return AnalyticsDashboardResponse(
        scope_company_id=scoped_company_id,
        total_tickets=int(summary["total_tickets"] or 0),
        open_tickets=int(summary["open_tickets"] or 0),
        resolved_tickets=int(summary["resolved_tickets"] or 0),
        closed_tickets=int(summary["closed_tickets"] or 0),
        avg_resolution_hours=(
            float(summary["avg_resolution_hours"])
            if summary["avg_resolution_hours"] is not None
            else None
        ),
        sla_compliance_percentage=float(sla_metrics["sla_compliance_percentage"]),
        first_response_breaches=int(sla_metrics["first_response_breaches"]),
        resolution_breaches=int(sla_metrics["resolution_breaches"]),
        tickets_by_status=[
            StatusCountItem(status=st, count=status_counts.get(st, 0))
            for st in TicketStatus
        ],
        tickets_by_priority=[
            PriorityCountItem(
                priority=prio,
                count=priority_counts.get(prio, (0, 0))[0],
                open_count=priority_counts.get(prio, (0, 0))[1],
            )
            for prio in TicketPriority
        ],
        tickets_by_category=[
            CategoryCountItem(category=cat, count=category_counts.get(cat, 0))
            for cat in TicketCategory
        ],
        agent_workload=[AgentWorkloadItem(**row) for row in workload_rows],
        ticket_trends=[TicketTrendPoint(**point) for point in trends],
        recent_activity=[
            ticket_service.serialize_ticket_summary(ticket)
            for ticket in recent_tickets
        ],
    )
