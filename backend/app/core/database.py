from sqlalchemy import String, Boolean, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SessionRecord(Base):
    __tablename__ = "sessions"
    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    section_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('0'), nullable=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('0'), nullable=False)


class SectionRecord(Base):
    __tablename__ = 'sections'
    section_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(40, collation='NOCASE'), unique=True, nullable=False)


class Database:
    def __init__(self, path):
        self.engine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=str(path)),
            connect_args={"timeout": 15},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def setup(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            from .migrations import migrate_session_controls
            await migrate_session_controls(connection)

    async def close(self):
        await self.engine.dispose()
