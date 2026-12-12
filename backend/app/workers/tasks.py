from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.worker_heartbeat")
def worker_heartbeat() -> dict[str, str]:
    """Minimal Day 1 heartbeat task verifying Celery worker registration."""
    return {"status": "ok"}
