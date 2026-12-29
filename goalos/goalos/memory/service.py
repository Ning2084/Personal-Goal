from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.config import settings
from goalos.db.models import MemoryRow
from goalos.memory.embeddings import cosine, embed_text
from goalos.schemas.enums import MemoryLayer


class MemoryService:
    """四层记忆 + pgvector 向量检索（验收默认 PostgreSQL+pgvector）。"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def write(
        self,
        goal_id: str,
        layer: MemoryLayer | str,
        content: str,
        source: str | None = None,
        importance: float = 0.5,
        metadata: dict[str, Any] | None = None,
        *,
        task_id: str | None = None,
        namespace: str | None = None,
    ) -> MemoryRow:
        layer_value = layer.value if isinstance(layer, MemoryLayer) else layer
        embedding = embed_text(content)
        meta = dict(metadata or {})
        if namespace:
            meta.setdefault("namespace", namespace)

        if layer_value == MemoryLayer.SEMANTIC.value:
            existing = await self.search(
                goal_id, content[:80], layers=[MemoryLayer.SEMANTIC], limit=3, namespace=namespace
            )
            for row in existing:
                if self._similar(row.content, content):
                    row.content = f"{row.content}\n[updated] {content}"
                    row.importance = max(row.importance, importance)
                    row.source = source or row.source
                    row.embedding = embedding
                    if task_id:
                        row.task_id = task_id
                    if namespace:
                        row.namespace = namespace
                    row.metadata_json = {**(row.metadata_json or {}), **meta}
                    await self.session.flush()
                    await self._sync_pgvector(row.id, embedding)
                    return row

        row = MemoryRow(
            goal_id=goal_id,
            task_id=task_id,
            namespace=namespace,
            layer=layer_value,
            content=content,
            source=source,
            importance=importance,
            metadata_json=meta,
            embedding=embedding,
        )
        self.session.add(row)
        await self.session.flush()
        await self._sync_pgvector(row.id, embedding)
        return row

    async def _sync_pgvector(self, memory_id: str, embedding: list[float]) -> None:
        if not (settings.is_postgres and settings.use_pgvector):
            return
        vec = "[" + ",".join(str(float(x)) for x in embedding) + "]"
        await self.session.execute(
            text("UPDATE memories SET embedding_vec = CAST(:v AS vector) WHERE id = :id"),
            {"v": vec, "id": memory_id},
        )

    async def search(
        self,
        goal_id: str,
        query: str,
        layers: list[MemoryLayer] | None = None,
        limit: int = 10,
        namespace: str | None = None,
    ) -> list[MemoryRow]:
        q_emb = embed_text(query)
        if settings.is_postgres and settings.use_pgvector:
            return await self._search_pgvector(goal_id, q_emb, query, layers, limit, namespace=namespace)
        return await self._search_json(goal_id, q_emb, query, layers, limit, namespace=namespace)

    async def _search_pgvector(
        self,
        goal_id: str,
        q_emb: list[float],
        query: str,
        layers: list[MemoryLayer] | None,
        limit: int,
        namespace: str | None = None,
    ) -> list[MemoryRow]:
        vec = "[" + ",".join(str(float(x)) for x in q_emb) + "]"
        layer_filter = ""
        ns_filter = ""
        params: dict[str, Any] = {"goal_id": goal_id, "v": vec, "limit": limit}
        if layers:
            values = [l.value if isinstance(l, MemoryLayer) else l for l in layers]
            layer_filter = "AND layer = ANY(:layers)"
            params["layers"] = values
        if namespace:
            ns_filter = "AND namespace = :namespace"
            params["namespace"] = namespace
        sql = text(
            f"""
            SELECT id FROM memories
            WHERE goal_id = :goal_id AND embedding_vec IS NOT NULL
            {layer_filter}
            {ns_filter}
            ORDER BY embedding_vec <=> CAST(:v AS vector)
            LIMIT :limit
            """
        )
        ids = [r[0] for r in (await self.session.execute(sql, params)).all()]
        if not ids:
            return await self._search_json(goal_id, q_emb, query, layers, limit, namespace=namespace)
        rows = (
            await self.session.execute(select(MemoryRow).where(MemoryRow.id.in_(ids)))
        ).scalars().all()
        by_id = {r.id: r for r in rows}
        return [by_id[i] for i in ids if i in by_id]

    async def _search_json(
        self,
        goal_id: str,
        q_emb: list[float],
        query: str,
        layers: list[MemoryLayer] | None,
        limit: int,
        namespace: str | None = None,
    ) -> list[MemoryRow]:
        stmt = select(MemoryRow).where(MemoryRow.goal_id == goal_id)
        if layers:
            values = [l.value if isinstance(l, MemoryLayer) else l for l in layers]
            stmt = stmt.where(MemoryRow.layer.in_(values))
        if namespace:
            stmt = stmt.where(MemoryRow.namespace == namespace)
        rows = (await self.session.execute(stmt)).scalars().all()
        q = query.lower()
        scored: list[tuple[float, MemoryRow]] = []
        for row in rows:
            emb = row.embedding or []
            semantic = cosine(emb, q_emb) if emb else 0.0
            lexical = self._score(row.content.lower(), q)
            score = semantic * 0.35 + lexical * 0.25 + row.importance * 0.10 + 0.30
            scored.append((score, row))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored[:limit]]

    async def delete(self, memory_id: str) -> bool:
        row = await self.session.get(MemoryRow, memory_id)
        if not row:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True

    async def read_layers(self, goal_id: str) -> dict[str, list[MemoryRow]]:
        rows = (await self.session.execute(select(MemoryRow).where(MemoryRow.goal_id == goal_id))).scalars().all()
        out: dict[str, list[MemoryRow]] = {l.value: [] for l in MemoryLayer}
        for row in rows:
            out.setdefault(row.layer, []).append(row)
        return out

    async def context_bundle(self, goal_id: str, query: str = "") -> dict[str, Any]:
        layers = await self.read_layers(goal_id)
        ranked = await self.search(goal_id, query or "goal", limit=8) if query else []
        return {
            "working": [self._ser(r) for r in layers.get("working", [])[-5:]],
            "episodic": [self._ser(r) for r in layers.get("episodic", [])[-8:]],
            "semantic": [self._ser(r) for r in layers.get("semantic", [])[:10]],
            "procedural": [self._ser(r) for r in layers.get("procedural", [])[:10]],
            "ranked": [self._ser(r) for r in ranked],
            "embedding_dims": settings.embedding_dims,
            "backend": "pgvector" if settings.is_postgres and settings.use_pgvector else "json",
        }

    @staticmethod
    def _ser(row: MemoryRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "layer": row.layer,
            "content": row.content,
            "source": row.source,
            "importance": row.importance,
        }

    @staticmethod
    def _score(text: str, query: str) -> float:
        if not query:
            return 0.0
        hits = sum(1 for tok in query.split() if tok and tok in text)
        return float(hits)

    @staticmethod
    def _similar(a: str, b: str) -> bool:
        sa, sb = set(a.lower().split()), set(b.lower().split())
        if not sa or not sb:
            return False
        return len(sa & sb) / len(sa | sb) > 0.55
