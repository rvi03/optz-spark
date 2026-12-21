"""Celery application configured on Valkey/Redis broker and result backend."""

from __future__ import annotations

from celery import Celery

from optz_spark.config import get_settings


def create_celery_app() -> Celery:
    """Create and configure the Optz-Spark Celery worker application.

    Returns:
        Configured Celery application instance.
    """
    settings = get_settings()
    app = Celery(
        "optz_spark",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["optz_spark.worker.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_soft_time_limit=settings.celery_soft_time_limit_seconds,
        task_time_limit=settings.celery_time_limit_seconds,
        task_always_eager=settings.celery_task_always_eager,
        task_eager_propagates=True,
        broker_connection_retry_on_startup=True,
        broker_transport_options={
            "socket_timeout": 5,
            "socket_connect_timeout": 5,
        },
    )
    return app


celery_app = create_celery_app()
