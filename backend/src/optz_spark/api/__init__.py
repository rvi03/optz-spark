"""FastAPI backend exports for Optz-Spark."""

from optz_spark.api.app import create_app, get_asgi_app

__all__ = ["create_app", "get_asgi_app"]
