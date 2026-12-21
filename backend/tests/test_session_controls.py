from contextlib import closing
import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from httpx import ASGITransport, AsyncClient
from backend.app.main import create_app
from backend.tests.test_app import FakeProvider, settings


class SessionControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.provider = FakeProvider()
        await self.open_app()

    async def open_app(self):
        self.app = create_app(settings(self.directory.name), self.provider)
        self.life = self.app.router.lifespan_context(self.app)
        await self.life.__aenter__()
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.life.__aexit__(None, None, None)
        self.directory.cleanup()

    async def create_session(self, message="会话一"):
        response = await self.client.post("/chat", json={"message": message})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["session_id"]

    async def patch_session(self, sid, **changes):
        return await self.client.patch("/sessions/" + sid, json=changes)

    async def section(self, name="选购计划"):
        response = await self.client.post("/sections", json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["section_id"]

    async def test_rename_preserves_title_after_chat_and_conversation_time(self):
        sid = await self.create_session()
        before = (await self.client.get("/sessions")).json()["sessions"][0]
        renamed = await self.patch_session(sid, title="  我的笔记本  ")
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["title"], "我的笔记本")
        self.assertEqual(renamed.json()["updated_at"], before["updated_at"])
        await self.client.post("/chat", json={"message": "继续咨询", "session_id": sid})
        after = (await self.client.get("/sessions")).json()["sessions"][0]
        self.assertEqual(after["title"], "我的笔记本")

    async def test_validation_and_missing_targets(self):
        sid = await self.create_session()
        for payload in [{}, {"title": ""}, {"title": "  "}, {"title": None},
                        {"is_locked": None}, {"is_pinned": None}, {"surprise": True}]:
            response = await self.client.patch("/sessions/" + sid, json=payload)
            self.assertEqual(response.status_code, 422, (payload, response.text))
        self.assertEqual((await self.patch_session("missing", title="标题")).status_code, 404)
        self.assertEqual((await self.patch_session(sid, section_id="missing")).status_code, 404)
        self.assertEqual((await self.client.post("/sections", json={"name": " "})).status_code, 422)

    async def test_sections_move_rename_delete_and_no_message_loss(self):
        sid = await self.create_session()
        section_id = await self.section()
        self.assertEqual((await self.section_request("选购计划")).status_code, 409)
        self.assertEqual((await self.patch_session(sid, section_id=section_id)).status_code, 200)
        renamed = await self.client.patch("/sections/" + section_id, json={"name": "电脑选购"})
        self.assertEqual(renamed.json()["name"], "电脑选购")
        deleted = await self.client.delete("/sections/" + section_id)
        self.assertEqual(deleted.status_code, 200)
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertIsNone(records[0]["section_id"])
        self.assertEqual((await self.client.get("/sessions/" + sid + "/messages")).status_code, 200)
        self.assertEqual((await self.client.delete("/sections/" + section_id)).status_code, 404)

    async def section_request(self, name):
        return await self.client.post("/sections", json={"name": name})

    async def test_pinned_sort_and_unpin(self):
        first = await self.create_session("较早会话")
        second = await self.create_session("较新会话")
        await self.patch_session(first, is_pinned=True)
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertEqual(records[0]["session_id"], first)
        await self.patch_session(first, is_pinned=False)
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertEqual(records[0]["session_id"], second)

    async def test_locked_conversation_is_read_only_until_unlock(self):
        sid = await self.create_session()
        self.assertEqual((await self.patch_session(sid, is_locked=True)).status_code, 200)
        for changes in [{"title": "不能改"}, {"is_pinned": True}, {"section_id": None},
                        {"is_locked": False, "title": "不能同时改"}]:
            self.assertEqual((await self.patch_session(sid, **changes)).status_code, 423)
        self.assertEqual((await self.client.delete("/sessions/" + sid)).status_code, 423)
        for path in ["/chat", "/chat/stream"]:
            response = await self.client.post(path, json={"message": "不能发送", "session_id": sid})
            self.assertEqual(response.status_code, 423)
        self.assertEqual((await self.client.get("/sessions/" + sid + "/messages")).status_code, 200)
        self.assertEqual((await self.client.get("/sessions/" + sid + "/requirements")).status_code, 200)
        self.assertEqual((await self.patch_session(sid, is_locked=False)).status_code, 200)
        self.assertEqual((await self.client.post("/chat", json={"message": "已解锁", "session_id": sid})).status_code, 200)

    async def test_group_with_locked_record_cannot_be_deleted(self):
        sid = await self.create_session()
        section_id = await self.section()
        await self.patch_session(sid, section_id=section_id, is_locked=True)
        self.assertEqual((await self.client.delete("/sections/" + section_id)).status_code, 423)
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertEqual(records[0]["section_id"], section_id)
        await self.patch_session(sid, is_locked=False)
        self.assertEqual((await self.client.delete("/sections/" + section_id)).status_code, 200)

    async def test_metadata_and_sections_survive_restart(self):
        sid = await self.create_session()
        section_id = await self.section()
        await self.patch_session(sid, title="长期咨询", section_id=section_id,
                                 is_pinned=True, is_locked=True)
        await self.client.aclose()
        await self.life.__aexit__(None, None, None)
        await self.open_app()
        record = (await self.client.get("/sessions")).json()["sessions"][0]
        self.assertEqual(record["title"], "长期咨询")
        self.assertEqual(record["section_id"], section_id)
        self.assertTrue(record["is_pinned"])
        self.assertTrue(record["is_locked"])
        sections = (await self.client.get("/sections")).json()["sections"]
        self.assertEqual(sections[0]["section_id"], section_id)

    async def test_active_conversation_rejects_metadata_changes(self):
        sid = await self.create_session()
        self.provider.started.clear()
        self.provider.slow = True
        task = asyncio.create_task(self.client.post("/chat", json={"message": "生成中", "session_id": sid}))
        await asyncio.wait_for(self.provider.started.wait(), timeout=3)
        try:
            self.assertEqual((await self.patch_session(sid, title="生成中改名")).status_code, 409)
            self.assertEqual((await self.patch_session(sid, is_locked=True)).status_code, 409)
        finally:
            self.provider.release.set()
            self.assertEqual((await task).status_code, 200)

    async def test_chat_preserves_organization_fields(self):
        sid = await self.create_session()
        section_id = await self.section()
        await self.patch_session(sid, title="手动名称", section_id=section_id, is_pinned=True)
        await self.client.post("/chat", json={"message": "第二轮", "session_id": sid})
        record = (await self.client.get("/sessions")).json()["sessions"][0]
        self.assertEqual(record["title"], "手动名称")
        self.assertEqual(record["section_id"], section_id)
        self.assertTrue(record["is_pinned"])


class SessionMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_database_upgrade_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "business.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE sessions (session_id VARCHAR(128) PRIMARY KEY, "
                           "title VARCHAR(200) NOT NULL, created_at VARCHAR(40), updated_at VARCHAR(40))")
                db.execute("INSERT INTO sessions VALUES ('old','原始标题',NULL,NULL)")
                db.commit()
            for _ in range(2):
                app = create_app(settings(directory), FakeProvider())
                async with app.router.lifespan_context(app):
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        record = (await client.get("/sessions")).json()["sessions"][0]
                        self.assertEqual(record["title"], "原始标题")
                        self.assertIsNone(record["section_id"])
                        self.assertFalse(record["is_pinned"])
                        self.assertFalse(record["is_locked"])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM schema_migrations WHERE version=1").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
