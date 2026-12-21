"""Offline integration tests: real FastAPI/LangGraph/SQLite, injected model, isolated data."""
import asyncio
import json
import tempfile
import unittest
from contextlib import aclosing
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import MessagesState, StateGraph, START, END
from langsmith import Client
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.core.tracing import Tracing
from backend.app.schemas import RequirementChange, RequirementPatch
from backend.app.agent.requirements import merge_requirements


FIRST = "预算最好六千，最多七千，也玩游戏"
REMOVE = "不玩游戏了，其他不变"


class FakeProvider:
    ready = True
    def __init__(self):
        self.slow = False
        self.fail_extract = False
        self.fail_reply = False
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def extract(self, message, requirements, history):
        if self.fail_extract:
            raise ValueError("invalid structured output")
        changes = []
        if message == FIRST:
            for key, label, value, priority, source in [
                ("budget.preferred", "预算偏好", "6000元", "preference", "最好六千"),
                ("budget.max", "预算上限", "7000元", "hard", "最多七千"),
                ("purpose.game", "游戏用途", "游戏", "preference", "玩游戏"),
            ]:
                changes.append(dict(operation="upsert", key=key, label=label,
                                    value=value, priority=priority, source=source))
        elif message == REMOVE:
            changes.append(dict(operation="remove", key="purpose.game", source="不玩游戏了"))
        elif message == "预算改成八千":
            changes.append(dict(operation="upsert", key="budget.max", label="预算上限",
                                value="8000元", priority="hard", source=message))
        return RequirementPatch(changes=changes)

    async def reply(self, messages, requirements):
        self.started.set()
        if self.slow:
            await self.release.wait()
        if self.fail_reply:
            raise RuntimeError("test upstream failed")
        for part in ["已记录你的需求。", "主要使用哪些软件？"]:
            yield part
            await asyncio.sleep(0)


def settings(directory, **kwargs):
    return Settings(_env_file=None, data_dir=Path(directory), deepseek_api_key="",
                    langsmith_tracing=False, **kwargs)


class RecordingClient(Client):
    def __init__(self):
        super().__init__(api_key="test-not-real", auto_batch_tracing=False)
        self.created = []
        self.updated = []
    def create_run(self, *args, **kwargs):
        self.created.append(kwargs)
    def update_run(self, *args, **kwargs):
        self.updated.append(kwargs)
    def flush(self):
        pass


class MergeTests(unittest.TestCase):
    def test_explicit_update_remove_and_preserve(self):
        original = {"purpose.code": dict(key="purpose.code", label="用途",
                    value="编程", priority="preference", source="编程")}
        result = merge_requirements(original, [
            RequirementChange(operation="upsert", key="budget.max", label="预算",
                              value="7000元", priority="hard", source="最多七千")
        ], FIRST)
        self.assertIn("purpose.code", result)
        self.assertEqual(result["budget.max"]["priority"], "hard")
        self.assertNotIn("budget.max", original)
        self.assertEqual(merge_requirements(result, [], "谢谢"), result)
        removed = merge_requirements(result, [RequirementChange(
            operation="remove", key="budget.max", source="不要预算限制"
        )], "不要预算限制")
        self.assertNotIn("budget.max", removed)
        self.assertIn("purpose.code", removed)

    def test_reject_unfounded_source(self):
        with self.assertRaises(ValueError):
            merge_requirements({}, [RequirementChange(
                operation="upsert", key="gpu", label="显卡", value="旗舰",
                source="用户没说过的内容"
            )], "你好")


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.provider = FakeProvider()
        self.app = create_app(settings(self.directory.name), self.provider)
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        self.directory.cleanup()

    async def chat(self, text=FIRST, sid=None):
        response = await self.client.post("/chat", json={"message": text, "session_id": sid})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_multiturn_requirements_history_and_delete(self):
        first = await self.chat()
        sid = first["session_id"]
        self.assertTrue(first["index_saved"])
        self.assertEqual(len(first["requirements"]), 3)
        self.assertIsNone(first["trace_id"])
        second = await self.chat(REMOVE, sid)
        self.assertEqual(len(second["requirements"]), 2)
        self.assertNotEqual(first["run_id"], second["run_id"])
        third = await self.chat("预算改成八千", sid)
        reqs = {r["key"]: r for r in third["requirements"]}
        self.assertEqual(reqs["budget.max"]["value"], "8000元")
        self.assertEqual(reqs["budget.preferred"]["value"], "6000元")
        history = (await self.client.get(f"/sessions/{sid}/messages")).json()
        self.assertEqual(len(history["messages"]), 6)
        self.assertEqual(len(history["requirements"]), 2)
        read_req = (await self.client.get(f"/sessions/{sid}/requirements")).json()
        self.assertEqual(read_req["requirements"], history["requirements"])
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertEqual(records[0]["session_id"], sid)
        self.assertIsNotNone(records[0]["created_at"])
        self.assertEqual(records[0]["title"], FIRST)
        self.assertEqual((await self.client.delete(f"/sessions/{sid}")).status_code, 200)
        self.assertEqual((await self.client.get(f"/sessions/{sid}/messages")).status_code, 404)
        self.assertEqual((await self.client.delete(f"/sessions/{sid}")).status_code, 404)

    async def test_sse_order_and_saved_completion(self):
        response = await self.client.post("/chat/stream", json={"message": FIRST})
        self.assertIn("text/event-stream", response.headers["content-type"])
        frames = []
        for frame in response.text.strip().split("\n\n"):
            lines = frame.splitlines()
            frames.append((lines[0].split(": ", 1)[1], json.loads(lines[1][6:])))
        names = [n for n, _ in frames]
        self.assertEqual(names[0], "start")
        self.assertEqual(names[-1], "done")
        self.assertLess(names.index("delta"), names.index("requirements"))
        done = frames[-1][1]
        self.assertEqual("".join(d["text"] for n, d in frames if n == "delta"), done["answer"])
        h = await self.client.get("/sessions/" + done["session_id"] + "/messages")
        self.assertEqual(h.json()["messages"][-1]["content"], done["answer"])

    async def test_validation_never_calls_model(self):
        for payload in [{}, {"message": ""}, {"message": "   "},
                        {"message": "hi", "session_id": "bad/id"},
                        {"message": "x" * 5001}]:
            self.assertEqual((await self.client.post("/chat", json=payload)).status_code, 422)
        malformed = await self.client.post("/chat", content='{"message":"hi",}',
                                          headers={"Content-Type": "application/json"})
        self.assertEqual(malformed.status_code, 422)
        self.assertFalse(self.provider.started.is_set())

    async def test_extraction_failure_preserves_summary(self):
        first = await self.chat()
        self.provider.fail_extract = True
        result = await self.chat("新消息", first["session_id"])
        self.assertEqual(result["requirements"], first["requirements"])
        self.assertTrue(result["warnings"])
        self.assertTrue(result["answer"])

    async def test_model_failure_does_not_save_complete_answer(self):
        self.provider.fail_reply = True
        response = await self.client.post("/chat/stream", json={"message": FIRST})
        self.assertIn("event: error", response.text)
        self.assertNotIn("event: done", response.text)
        self.assertEqual(self.app.state.chat.active, set())
        response = await self.client.post("/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 502)
        self.assertIn("run_id", response.json()["detail"])

    async def test_index_failure_preserves_answer(self):
        self.app.state.repository.save = AsyncMock(side_effect=RuntimeError("db unavailable"))
        result = await self.chat()
        self.assertFalse(result["index_saved"])
        h = await self.client.get("/sessions/" + result["session_id"] + "/messages")
        self.assertEqual(h.json()["messages"][-1]["content"], result["answer"])

    async def test_busy_delete_and_concurrent_chat(self):
        self.provider.slow = True
        task = asyncio.create_task(self.client.post("/chat", json={"message": FIRST, "session_id": "busy"}))
        await asyncio.wait_for(self.provider.started.wait(), timeout=5)
        try:
            self.assertEqual((await self.client.delete("/sessions/busy")).status_code, 409)
            self.assertEqual((await self.client.post("/chat", json={"message": "hi", "session_id": "busy"})).status_code, 409)
        finally:
            self.provider.release.set()
            response = await task
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.app.state.chat.active)

    async def test_timeout_releases_session(self):
        self.provider.slow = True
        self.app.state.chat.settings.turn_timeout = 0.05
        response = await self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(response.status_code, 504)
        self.assertFalse(self.app.state.chat.active)

    async def test_cancel_generator_releases_session(self):
        stream = self.app.state.chat.stream(
            __import__("backend.app.schemas", fromlist=["ChatRequest"]).ChatRequest(message=FIRST, session_id="cancel")
        )
        async with aclosing(stream):
            first = await anext(stream)
            self.assertEqual(first["event"], "start")
            await anext(stream)
            self.assertIn("cancel", self.app.state.chat.active)
        self.assertNotIn("cancel", self.app.state.chat.active)

    async def test_delete_cleans_index_only_remainder(self):
        result = await self.chat()
        sid = result["session_id"]
        await self.app.state.checkpointer.adelete_thread(sid)
        response = await self.client.delete(f"/sessions/{sid}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.client.get("/sessions")).json()["sessions"], [])

    async def test_custom_id_gets_creation_time(self):
        result = await self.chat(FIRST, "my-custom-id")
        records = (await self.client.get("/sessions")).json()["sessions"]
        self.assertEqual(result["session_id"], "my-custom-id")
        self.assertIsNotNone(records[0]["created_at"])

    async def test_status_static_and_openapi(self):
        self.assertEqual((await self.client.get("/health")).json(), {"status": "ok"})
        self.assertTrue((await self.client.get("/status")).json()["model_ready"])
        self.assertEqual((await self.client.get("/not-an-api")).status_code, 404)
        schema = (await self.client.get("/openapi.json")).json()
        self.assertIn("/chat/stream", schema["paths"])
        self.assertIn("/sessions/{session_id}/requirements", schema["paths"])
        if (self.app.state.settings.frontend_dist / "index.html").exists():
            self.assertEqual((await self.client.get("/")).status_code, 200)


class PersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart_and_legacy_checkpoint_backfill(self):
        with tempfile.TemporaryDirectory() as directory:
            config = settings(directory)
            async with AsyncSqliteSaver.from_conn_string(str(config.database_path)) as saver:
                await saver.setup()
                builder = StateGraph(MessagesState)
                async def old_model(state):
                    return {"messages": [AIMessage(content="旧回答")]}
                builder.add_node("call_model", old_model)
                builder.add_edge(START, "call_model")
                builder.add_edge("call_model", END)
                graph = builder.compile(checkpointer=saver)
                await graph.ainvoke({"messages": [HumanMessage(content="旧会话")]},
                                    {"configurable": {"thread_id": "legacy"}})
            app = create_app(config, FakeProvider())
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    h = (await client.get("/sessions/legacy/messages")).json()
                    self.assertEqual(len(h["messages"]), 2)
                    self.assertEqual(h["requirements"], [])
                    records = (await client.get("/sessions")).json()["sessions"]
                    self.assertIsNone(records[0]["created_at"])
                    response = await client.post("/chat", json={"message": FIRST, "session_id": "legacy"})
                    self.assertEqual(response.status_code, 200)
            app = create_app(config, FakeProvider())
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    h = (await client.get("/sessions/legacy/messages")).json()
                    self.assertEqual(len(h["messages"]), 4)
                    self.assertEqual(len(h["requirements"]), 3)

    async def test_missing_model_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(settings(directory))
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    self.assertFalse((await client.get("/status")).json()["model_ready"])
                    self.assertEqual((await client.post("/chat/stream", json={"message": "hi"})).status_code, 503)

    async def test_trace_failures_do_not_fail_chat(self):
        with tempfile.TemporaryDirectory() as directory:
            config = settings(directory)
            tracker = Tracing(config)
            tracker.enabled = True
            app = create_app(config, FakeProvider(), tracing=tracker)
            with patch("backend.app.core.tracing.trace", side_effect=ConnectionError("offline")):
                async with app.router.lifespan_context(app):
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        response = await client.post("/chat", json={"message": FIRST})
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(len(response.json()["requirements"]), 3)

    async def test_trace_client_initialization_failure_disables_tracking(self):
        config = Settings(_env_file=None, langsmith_tracing=True,
                          langsmith_api_key="test-not-real", langsmith_project="offline")
        with patch("backend.app.core.tracing.Client", side_effect=ConnectionError("offline")):
            tracker = Tracing(config)
        self.assertFalse(tracker.enabled)
        self.assertIn("ConnectionError", tracker.reason)

    async def test_local_trace_tree_and_disable(self):
        with tempfile.TemporaryDirectory() as directory:
            config = settings(directory)
            tracker = Tracing(config)
            recorder = RecordingClient()
            tracker.client, tracker.enabled = recorder, True
            tracker.destination = {"project_name": "offline-test"}
            provider = FakeProvider()
            model = FakeListChatModel(responses=["离线模型回复"])
            async def reply_with_instrumented_model(messages, requirements):
                async for chunk in model.astream(messages):
                    if chunk.content:
                        yield chunk.content
            provider.reply = reply_with_instrumented_model
            app = create_app(config, provider, tracing=tracker)
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post("/chat", json={"message": FIRST})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["trace_id"], response.json()["run_id"])
                    calls = recorder.created
                    names = {c.get("name") for c in calls}
                    self.assertTrue({"chat_request", "merge_requirements", "save_session_index",
                                     "shopping_conversation", "extract_requirements",
                                     "respond_or_clarify", "FakeListChatModel"}.issubset(names), names)
                    llm = next(c for c in calls if c.get("name") == "FakeListChatModel")
                    respond = next(c for c in calls if c.get("name") == "respond_or_clarify")
                    self.assertEqual(str(llm["parent_run_id"]), str(respond["id"]))
                    self.assertEqual(llm["extra"]["metadata"]["session_id"], response.json()["session_id"])
                    root = next(c for c in calls if c.get("name") == "chat_request")
                    child = next(c for c in calls if c.get("name") == "save_session_index")
                    self.assertEqual(str(child["parent_run_id"]), str(root["id"]))
                    recorder.created.clear()
                    tracker.enabled = False
                    response = await client.post("/chat", json={"message": "hi"})
                    self.assertEqual(response.status_code, 200)
                    self.assertIsNone(response.json()["trace_id"])
                    self.assertEqual(recorder.created, [])


if __name__ == "__main__":
    unittest.main()
