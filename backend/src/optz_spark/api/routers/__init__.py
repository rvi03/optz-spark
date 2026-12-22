"""FastAPI router modules for the Optz-Spark API."""

from optz_spark.api.routers.ask_ai import router as ask_ai_router
from optz_spark.api.routers.auth import router as auth_router
from optz_spark.api.routers.knowledge import router as knowledge_router
from optz_spark.api.routers.runs import router as runs_router
from optz_spark.api.routers.system import build_static_spa_router
from optz_spark.api.routers.system import router as system_router
from optz_spark.api.routers.telemetry import router as telemetry_router

__all__ = [
    "ask_ai_router",
    "auth_router",
    "build_static_spa_router",
    "knowledge_router",
    "runs_router",
    "system_router",
    "telemetry_router",
]
