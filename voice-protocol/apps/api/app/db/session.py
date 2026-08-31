"""Engine and session management.

The API uses async sessions; Celery workers use short-lived sync sessions so a
database transaction is never held open across GPU/LLM work.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def _engine_kwargs(url: str) -> dict:
    if url.startswith("sqlite"):
        # Workers and threadpool calls share the file across threads.
        return {"echo": settings.db_echo, "connect_args": {"check_same_thread": False}}
    return {
        "echo": settings.db_echo,
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_recycle": settings.db_pool_recycle_seconds,
        "pool_pre_ping": True,
    }


@lru_cache
def get_async_engine() -> AsyncEngine:
    url = settings.async_database_url
    return create_async_engine(url, **_engine_kwargs(url))


@lru_cache
def get_sync_engine() -> Engine:
    url = settings.sync_database_url
    return create_engine(url, **_engine_kwargs(url))


@lru_cache
def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        get_async_engine(), expire_on_commit=False, autoflush=False, class_=AsyncSession
    )


@lru_cache
def get_sync_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_sync_engine(), expire_on_commit=False, autoflush=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a request-scoped async session."""
    factory = get_async_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def async_session_scope() -> AsyncIterator[AsyncSession]:
    factory = get_async_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@contextmanager
def session_scope() -> Iterator[Session]:
    """Short transactional scope for workers: open, work briefly, commit, close."""
    factory = get_sync_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_engines() -> None:
    """Used by tests when the database URL changes between cases."""
    get_async_engine.cache_clear()
    get_sync_engine.cache_clear()
    get_async_session_factory.cache_clear()
    get_sync_session_factory.cache_clear()
