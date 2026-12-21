import asyncio
from functools import wraps
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from ..core.database import SessionRecord, SectionRecord


class RecordMissing(Exception):
    pass


class RecordLocked(Exception):
    pass


class SectionConflict(Exception):
    pass


def summary(record):
    return {
        "session_id": record.session_id, "title": record.title,
        "created_at": record.created_at, "updated_at": record.updated_at,
        "section_id": record.section_id, "is_pinned": record.is_pinned,
        "is_locked": record.is_locked,
    }


def organization_write(method):
    @wraps(method)
    async def serialized(self, *args, **kwargs):
        async with self.organization_lock:
            return await method(self, *args, **kwargs)
    return serialized


class SessionRepository:
    def __init__(self, database):
        self.database = database
        self.organization_lock = asyncio.Lock()

    async def save(self, session_id: str, title: str, is_new: bool):
        now = datetime.now(timezone.utc).isoformat()
        statement = insert(SessionRecord).values(
            session_id=session_id, title=title,
            created_at=now if is_new else None, updated_at=now,
        ).on_conflict_do_update(
            index_elements=["session_id"], set_={"updated_at": now}
        )
        async with self.database.sessions() as db:
            await db.execute(statement)
            await db.commit()

    async def get(self, session_id):
        async with self.database.sessions() as db:
            record = await db.get(SessionRecord, session_id)
            return summary(record) if record else None

    async def list(self) -> list[dict]:
        statement = select(SessionRecord).order_by(
            SessionRecord.is_pinned.desc(),
            SessionRecord.updated_at.desc(), SessionRecord.session_id,
        )
        async with self.database.sessions() as db:
            return [summary(r) for r in (await db.execute(statement)).scalars()]

    @organization_write
    async def change(self, session_id, changes):
        async with self.database.sessions() as db:
            record = await db.get(SessionRecord, session_id)
            if record is None:
                raise RecordMissing()
            if record.is_locked and set(changes) != {"is_locked"}:
                raise RecordLocked()
            section_id = changes.get("section_id")
            if section_id is not None and await db.get(SectionRecord, section_id) is None:
                raise RecordMissing("section")
            for name, value in changes.items():
                setattr(record, name, value)
            # Organization changes do not change the last conversation time.
            await db.commit()
            return summary(record)

    async def import_record(self, session_id: str, title: str):
        statement = insert(SessionRecord).values(
            session_id=session_id, title=title, created_at=None, updated_at=None,
        ).on_conflict_do_nothing(index_elements=["session_id"])
        async with self.database.sessions() as db:
            await db.execute(statement)
            await db.commit()

    async def delete(self, session_id: str) -> bool:
        async with self.database.sessions() as db:
            record = await db.get(SessionRecord, session_id)
            if record is None:
                return False
            if record.is_locked:
                raise RecordLocked()
            await db.delete(record)
            await db.commit()
            return True

    async def sections(self):
        async with self.database.sessions() as db:
            records = (await db.execute(select(SectionRecord).order_by(
                SectionRecord.name, SectionRecord.section_id
            ))).scalars()
            return [{"section_id": r.section_id, "name": r.name} for r in records]

    @organization_write
    async def create_section(self, name):
        async with self.database.sessions() as db:
            record = SectionRecord(section_id=str(uuid4()), name=name)
            db.add(record)
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                raise SectionConflict() from None
            return {"section_id": record.section_id, "name": record.name}

    @organization_write
    async def rename_section(self, section_id, name):
        async with self.database.sessions() as db:
            record = await db.get(SectionRecord, section_id)
            if record is None:
                raise RecordMissing()
            record.name = name
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                raise SectionConflict() from None
            return {"section_id": section_id, "name": record.name}

    @organization_write
    async def delete_section(self, section_id):
        async with self.database.sessions() as db:
            record = await db.get(SectionRecord, section_id)
            if record is None:
                raise RecordMissing()
            locked = (await db.execute(select(SessionRecord.session_id).where(
                SessionRecord.section_id == section_id, SessionRecord.is_locked.is_(True)
            ))).first()
            if locked:
                raise RecordLocked()
            await db.execute(update(SessionRecord).where(
                SessionRecord.section_id == section_id
            ).values(section_id=None))
            await db.delete(record)
            await db.commit()
