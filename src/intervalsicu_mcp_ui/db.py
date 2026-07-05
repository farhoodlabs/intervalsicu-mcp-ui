"""
Database access for the portal.

The ``users`` table schema is owned by the MCP server's Alembic migrations; this
module maps the same table so the portal can read/write it. API keys are stored
encrypted (see :mod:`crypto`); ``enabled`` is the admin-approval gate.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, LargeBinary, String, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from intervalsicu_mcp_ui import crypto


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    sub: Mapped[str] = mapped_column(String(255), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    athlete_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    api_key_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def has_credentials(self) -> bool:
        return bool(self.athlete_id and self.api_key_enc)


_sessionmaker: async_sessionmaker | None = None


def configure(url: str, **kwargs) -> None:
    global _sessionmaker  # noqa: PLW0603
    engine = create_async_engine(url, **kwargs)
    _sessionmaker = async_sessionmaker(engine, expire_on_commit=False)


def sessionmaker() -> async_sessionmaker:
    if _sessionmaker is None:
        raise RuntimeError("db.configure() was not called")
    return _sessionmaker


# --------------------------------------------------------------------------- #
# operations
# --------------------------------------------------------------------------- #
async def upsert_login(session: AsyncSession, sub: str, email: str, name: str | None) -> User:
    """Create the user (disabled) on first login; refresh profile otherwise."""
    user = await session.get(User, sub)
    now = datetime.now(timezone.utc)
    if user is None:
        user = User(sub=sub, email=email, name=name, enabled=False, last_login_at=now)
        session.add(user)
    else:
        user.email = email
        user.name = name
        user.last_login_at = now
    await session.commit()
    return user


async def get_user(session: AsyncSession, sub: str) -> User | None:
    return await session.get(User, sub)


async def list_users(session: AsyncSession) -> list[User]:
    result = await session.execute(select(User).order_by(User.created_at.desc()))
    return list(result.scalars().all())


async def set_credentials(session: AsyncSession, sub: str, athlete_id: str, api_key: str) -> bool:
    user = await session.get(User, sub)
    if user is None:
        return False
    user.athlete_id = athlete_id
    user.api_key_enc = crypto.encrypt(api_key)
    await session.commit()
    return True


async def clear_credentials(session: AsyncSession, sub: str) -> bool:
    user = await session.get(User, sub)
    if user is None:
        return False
    user.athlete_id = None
    user.api_key_enc = None
    await session.commit()
    return True


async def set_enabled(session: AsyncSession, sub: str, enabled: bool) -> bool:
    user = await session.get(User, sub)
    if user is None:
        return False
    user.enabled = enabled
    await session.commit()
    return True


async def delete_user(session: AsyncSession, sub: str) -> bool:
    user = await session.get(User, sub)
    if user is None:
        return False
    await session.delete(user)
    await session.commit()
    return True
