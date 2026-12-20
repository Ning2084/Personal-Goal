from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.config import settings
from goalos.db.models import MemoryRow
from goalos.memory.embeddings import cosine, embed_text
from goalos.schemas.enums import MemoryLayer


class MemoryService:
    """Four-layer memory with vector retrieval (Harness §14 / §23 pgvector)."""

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
    ) -> MemoryRow:
        layer_value = layer.value if isinstance(layer, MemoryLayer) else layer
        embedding = embed_text(content)

        if layer_value == MemoryLayer.SEMANTIC.value:
            existing = await self.search(goal_id, content[:80], layers=[MemoryLayer.SEMANTIC], limit=3)
            for row in existing:
                if self._similar(row.content, content):
                    row.content = f"{row.content}\n[updated] {content}"
                    row.importance = max(row.importance, importance)
                    row.source = source or row.source
                    row.embedding = embedding
                    await self.session.flush()
                    return row

        row = MemoryRow(
            goal_id=goal_id,
            layer=layer_value,
            content=content,
            source=source,
            importance=importance,
            metadata_json=metadata or {},
            embedding=embedding,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def search(
        self,
        goal_id: str,
        query: str,
        layers: list[MemoryLayer] | None = None,
        limit: int = 10,
    ) -> list[MemoryRow]:
        stmt = select(MemoryRow).where(MemoryRow.goal_id == goal_id)
        if layers:
            values = [l.value if isinstance(l, MemoryLayer) else l for l in layers]
            stmt = stmt.where(MemoryRow.layer.in_(values))
        rows = (await self.session.execute(stmt)).scalars().all()
        q_emb = embed_text(query)
        q = query.lower()
        scored: list[tuple[float, MemoryRow]] = []
        for row in rows:
            emb = row.embedding or []
            # Harness retrieval_score mix
            semantic = cosine(emb, q_emb) if emb else 0.0
            lexical = self._score(row.content.lower(), q)
            score = (
                semantic * 0.35
                + lexical * 0.25
                + row.importance * 0.10
                + 0.20  # task_relevance placeholder
                + 0.10  # recency placeholder
            )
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
