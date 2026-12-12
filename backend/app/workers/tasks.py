import logging

from app.db.session import SessionLocal
from app.services.sla_service import run_sla_breach_sweep
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.worker_heartbeat")
def worker_heartbeat() -> dict[str, str]:
    """Heartbeat task verifying Celery worker registration."""
    return {"status": "ok"}


@celery_app.task(
    name="app.workers.tasks.sla_breach_sweep_task",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
    acks_late=True,
)
def sla_breach_sweep_task(self) -> dict[str, int | bool]:
    """Periodic Celery Beat task detecting and escalating SLA breaches."""
    with SessionLocal() as db:
        result = run_sla_breach_sweep(db, use_distributed_lock=True)
        logger.info("SLA breach sweep completed: %s", result)
        return result
