from fastapi import APIRouter

from app.api.v1 import (
    ai,
    analytics,
    auth,
    companies,
    contacts,
    health,
    notifications,
    sla,
    tickets,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(companies.router)
api_router.include_router(contacts.router)
api_router.include_router(tickets.router)
api_router.include_router(sla.router)
api_router.include_router(notifications.router)
api_router.include_router(ai.router)
api_router.include_router(analytics.router)
