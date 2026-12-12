from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "supportdesk_crm",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "sla-breach-sweep-every-minute": {
            "task": "app.workers.tasks.sla_breach_sweep_task",
            "schedule": 60.0,
        },
    },
)
