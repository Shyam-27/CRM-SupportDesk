import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import TenantScope, get_tenant_scope
from app.db.session import get_db
from app.schemas.analytics import AnalyticsDashboardResponse
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", response_model=AnalyticsDashboardResponse)
def get_dashboard_analytics(
    company_id: uuid.UUID | None = None,
    trend_days: int = Query(default=14, ge=7, le=30),
    tenant: TenantScope = Depends(get_tenant_scope),
    db: Session = Depends(get_db),
) -> AnalyticsDashboardResponse:
    """Return SQL-aggregated dashboard KPIs, SLA rates, workload, and trend metrics."""
    return analytics_service.get_dashboard_analytics(
        db,
        tenant=tenant,
        requested_company_id=company_id,
        trend_days=trend_days,
    )
