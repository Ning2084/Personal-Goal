from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from goalos.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(settings.database_url, echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db() -> None:
    from goalos.db import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if settings.is_postgres:
            # 兼容已有库：补齐 Life Goal / 任务专属 Memory 列
            for stmt in (
                "ALTER TABLE goals ADD COLUMN IF NOT EXISTS kind VARCHAR(64) DEFAULT 'news_brief'",
                "ALTER TABLE goals ADD COLUMN IF NOT EXISTS life_config JSON DEFAULT '{}'::json",
                "ALTER TABLE memories ADD COLUMN IF NOT EXISTS task_id VARCHAR(64)",
                "ALTER TABLE memories ADD COLUMN IF NOT EXISTS namespace VARCHAR(128)",
            ):
                try:
                    await conn.execute(text(stmt))
                except Exception:
                    pass
            if settings.use_pgvector:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                dims = int(settings.embedding_dims)
                await conn.execute(
                    text(
                        f"""
                        ALTER TABLE memories
                        ADD COLUMN IF NOT EXISTS embedding_vec vector({dims})
                        """
                    )
                )
                try:
                    await conn.execute(
                        text(
                            """
                            CREATE INDEX IF NOT EXISTS ix_memories_embedding_vec
                            ON memories USING hnsw (embedding_vec vector_cosine_ops)
                            """
                        )
                    )
                except Exception:
                    pass

    from goalos.db.seed import ensure_demo_user

    await ensure_demo_user()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
