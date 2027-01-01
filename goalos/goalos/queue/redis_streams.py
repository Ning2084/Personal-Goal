from __future__ import annotations

import json
import logging
from typing import Any

from goalos.config import settings

log = logging.getLogger("goalos.queue")

STREAM_TASK_READY = "goalos:queue:task_ready"
STREAM_TASK_RETRY = "goalos:queue:task_retry"
STREAM_GROUP = "goalos-workers"
KEY_LEASE = "goalos:task:{task_id}:lease"
KEY_CANCEL = "goalos:task:{task_id}:cancel"
KEY_RUN_EVENTS = "goalos:run:{run_id}:events"
KEY_GOAL_STREAM = "goalos:goal:{goal_id}:stream"
KEY_APPROVAL = "goalos:approval:{approval_id}:pending"
KEY_RATE = "goalos:rate_limit:{user_id}:{tool_name}"
KEY_WORKER_HB = "goalos:worker:{worker_id}:heartbeat"


class RedisUnavailable(RuntimeError):
    """验收：Redis 必须可用，禁止静默跳过。"""


class RedisQueue:
    """Redis Streams + key helpers（Harness §16）。"""

    def __init__(self) -> None:
        self._client = None

    @property
    def enabled(self) -> bool:
        return bool(settings.redis_enabled)

    def connect(self):
        if self._client is not None:
            return self._client
        if not self.enabled:
            if settings.require_stack:
                raise RedisUnavailable("验收要求 Redis（GOALOS_REDIS_ENABLED=true）")
            return None
        try:
            import redis

            self._client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
            self._client.ping()
            return self._client
        except Exception as exc:  # noqa: BLE001
            self._client = None
            if settings.require_stack:
                raise RedisUnavailable(f"Redis 不可用: {exc}") from exc
            log.warning("Redis unavailable (relaxed mode): %s", exc)
            return None

    def enqueue_task(self, task_id: str, goal_id: str, stream: str = STREAM_TASK_READY) -> bool:
        client = self.connect()
        if not client:
            return False
        client.xadd(stream, {"task_id": task_id, "goal_id": goal_id})
        return True

    def ensure_group(self, stream: str) -> None:
        client = self.connect()
        if not client:
            return
        try:
            client.xgroup_create(stream, STREAM_GROUP, id="0", mkstream=True)
        except Exception as exc:  # noqa: BLE001
            if "BUSYGROUP" not in str(exc):
                log.warning("xgroup_create %s failed: %s", stream, exc)

    def claim_tasks(self, stream: str, consumer: str, count: int = 5) -> list[dict[str, Any]]:
        """消费者组拉取新消息。没有 Redis 时返回空列表。"""
        client = self.connect()
        if not client:
            return []
        self.ensure_group(stream)
        try:
            rows = client.xreadgroup(STREAM_GROUP, consumer, {stream: ">"}, count=count, block=1)
        except Exception as exc:  # noqa: BLE001
            log.warning("xreadgroup %s failed: %s", stream, exc)
            return []
        out: list[dict[str, Any]] = []
        for _stream, messages in rows or []:
            for msg_id, fields in messages:
                out.append({"id": msg_id, "stream": stream, **fields})
        return out

    def ack_task(self, stream: str, message_id: str) -> None:
        client = self.connect()
        if not client or not message_id:
            return
        try:
            client.xack(stream, STREAM_GROUP, message_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("xack %s failed: %s", message_id, exc)

    def read_tasks(self, stream: str = STREAM_TASK_READY, count: int = 5, block_ms: int = 1000) -> list[dict[str, Any]]:
        client = self.connect()
        if not client:
            return []
        rows = client.xread({stream: "$"}, count=count, block=block_ms)
        out: list[dict[str, Any]] = []
        for _stream, messages in rows or []:
            for msg_id, fields in messages:
                out.append({"id": msg_id, **fields})
        return out

    def set_lease(self, task_id: str, owner: str, ttl_seconds: int = 60) -> None:
        client = self.connect()
        if not client:
            return
        client.setex(KEY_LEASE.format(task_id=task_id), ttl_seconds, owner)

    def heartbeat(self, worker_id: str, ttl_seconds: int = 30) -> None:
        client = self.connect()
        if not client:
            return
        client.setex(KEY_WORKER_HB.format(worker_id=worker_id), ttl_seconds, "1")

    def publish_goal_event(self, goal_id: str, event: dict[str, Any]) -> None:
        client = self.connect()
        if not client:
            return
        client.publish(KEY_GOAL_STREAM.format(goal_id=goal_id), json.dumps(event, default=str))
        client.xadd(KEY_GOAL_STREAM.format(goal_id=goal_id) + ":log", {k: str(v) for k, v in event.items()})

    def claim_once(self, key: str, ttl_seconds: int) -> bool:
        """同一键在 ttl 内只成功一次。Redis 不可用时放行，避免把功能停死。"""
        client = self.connect()
        if not client:
            return True
        return bool(client.set(key, "1", nx=True, ex=ttl_seconds))

    def remember_urls(self, goal_id: str, urls: list[str]) -> None:
        client = self.connect()
        clean = [u.strip() for u in urls if u and u.strip()]
        if not client or not clean:
            return
        client.sadd(f"goalos:seen:{goal_id}", *clean)

    def seen_urls(self, goal_id: str) -> set[str]:
        client = self.connect()
        if not client:
            return set()
        return set(client.smembers(f"goalos:seen:{goal_id}"))

    def enqueue_mail(self, payload: dict[str, Any]) -> bool:
        client = self.connect()
        if not client:
            return False
        client.xadd("goalos:queue:mail", {k: str(v) for k, v in payload.items()})
        return True

    def rate_limit(self, user_id: str, tool_name: str, limit: int = 60, window: int = 60) -> bool:
        client = self.connect()
        if not client:
            return True
        key = KEY_RATE.format(user_id=user_id, tool_name=tool_name)
        n = client.incr(key)
        if n == 1:
            client.expire(key, window)
        return n <= limit


redis_queue = RedisQueue()
