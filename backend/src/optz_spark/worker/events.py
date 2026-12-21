"""Redis Pub/Sub + in-process SSE event stream broker for live run updates."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import redis

from optz_spark.config import Settings, get_settings
from optz_spark.logging_utils import get_logger

logger = get_logger(__name__)

_MEMORY_HISTORY: dict[str, list[dict[str, Any]]] = {}


def _channel_name(run_id: str) -> str:
    """Return Redis Pub/Sub channel name for a Spark diagnosis run."""
    return f"optz:run:{run_id}:events"


def _history_key(run_id: str) -> str:
    """Return Redis list key storing replayable SSE events for a run."""
    return f"optz:run:{run_id}:history"


def _get_redis(settings: Settings) -> redis.Redis[str] | None:
    """Return a live Redis/Valkey client or None if unreachable."""
    try:
        client: redis.Redis[str] = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=2.0,
        )
        client.ping()
        return client
    except Exception:
        return None


def publish_run_event(
    run_id: str,
    event_type: str,
    payload: dict[str, Any],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Publish a structured SSE event for ``run_id`` to Redis and local history.

    Args:
        run_id: Run identifier.
        event_type: SSE event name (``stage``, ``agent_step``, ``complete``,
            ``error``).
        payload: JSON-serializable event payload.
        settings: Optional Settings override.

    Returns:
        Envelope dictionary written to the event stream.
    """
    cfg = settings or get_settings()
    envelope: dict[str, Any] = {
        "run_id": run_id,
        "event": event_type,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": payload,
    }
    _MEMORY_HISTORY.setdefault(run_id, []).append(envelope)

    client = _get_redis(cfg)
    if client is not None:
        try:
            encoded = json.dumps(envelope)
            client.rpush(_history_key(run_id), encoded)
            client.expire(_history_key(run_id), 3600)
            client.publish(_channel_name(run_id), encoded)
        except Exception as exc:
            logger.warning(
                "sse_redis_publish_failed", run_id=run_id, error=str(exc)
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()
    return envelope


def get_run_event_history(
    run_id: str, settings: Settings | None = None
) -> list[dict[str, Any]]:
    """Read stored SSE event history for replay on reconnect.

    Args:
        run_id: Run identifier.
        settings: Optional Settings override.

    Returns:
        Ordered list of SSE event envelopes.
    """
    cfg = settings or get_settings()
    client = _get_redis(cfg)
    if client is not None:
        try:
            raw_items = client.lrange(_history_key(run_id), 0, -1)
            if raw_items:
                return [json.loads(item) for item in raw_items]
        except Exception as exc:
            logger.warning(
                "sse_redis_history_failed", run_id=run_id, error=str(exc)
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()
    return list(_MEMORY_HISTORY.get(run_id, []))


async def stream_run_events(
    run_id: str,
    settings: Settings | None = None,
    timeout_seconds: float = 120.0,
) -> AsyncIterator[dict[str, str]]:
    """Yield live SSE events for ``run_id`` until terminal state or timeout.

    First replays persisted events so late-joining clients see the full
    stepper progression, then tails Redis Pub/Sub until ``complete`` or
    ``error``.

    Args:
        run_id: Run identifier to stream.
        settings: Optional Settings override.
        timeout_seconds: Hard stream lifetime cap.

    Yields:
        Dicts formatted for ``sse_starlette.EventSourceResponse``.
    """
    cfg = settings or get_settings()
    seen = 0
    terminal = False

    history = get_run_event_history(run_id, cfg)
    for item in history:
        seen += 1
        ev_name = str(item.get("event", "message"))
        yield {"event": ev_name, "data": json.dumps(item)}
        if ev_name in ("complete", "error"):
            terminal = True

    if terminal:
        return

    client = _get_redis(cfg)
    if client is None:
        # In-process polling fallback when Redis is absent in unit tests.
        elapsed = 0.0
        while elapsed < min(timeout_seconds, 5.0):
            current = _MEMORY_HISTORY.get(run_id, [])
            while seen < len(current):
                item = current[seen]
                seen += 1
                ev_name = str(item.get("event", "message"))
                yield {"event": ev_name, "data": json.dumps(item)}
                if ev_name in ("complete", "error"):
                    return
            await asyncio.sleep(0.1)
            elapsed += 0.1
        return

    pubsub = client.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(_channel_name(run_id))
    elapsed = 0.0
    try:
        while elapsed < timeout_seconds:
            msg = await asyncio.to_thread(pubsub.get_message, timeout=0.5)
            if msg and msg.get("type") == "message":
                raw = str(msg["data"])
                item = json.loads(raw)
                ev_name = str(item.get("event", "message"))
                yield {"event": ev_name, "data": raw}
                if ev_name in ("complete", "error"):
                    return
            else:
                await asyncio.sleep(0.05)
            elapsed += 0.55
    finally:
        with contextlib.suppress(Exception):
            pubsub.close()
        with contextlib.suppress(Exception):
            client.close()
