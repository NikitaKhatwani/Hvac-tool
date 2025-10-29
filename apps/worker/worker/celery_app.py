"""Celery application configuration."""

from celery import Celery
from celery.schedules import crontab

from core.config import get_settings
from core.logging import configure_logging

# Configure logging on worker startup
configure_logging()

settings = get_settings()

app = Celery(
    "worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["worker.tasks"],
)

# Celery configuration
app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=3600,  # 1 hour hard limit
    task_soft_time_limit=3300,  # 55 minutes soft limit
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=10,
    result_expires=3600 * 24,  # 24 hours
)

# Beat schedule (periodic tasks)
app.conf.beat_schedule = {
    "cleanup-old-runs": {
        "task": "worker.tasks.cleanup_old_runs",
        "schedule": crontab(hour="2", minute="0"),  # Daily at 2 AM
    },
}

if __name__ == "__main__":
    app.start()
