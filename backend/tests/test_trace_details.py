import tempfile
import unittest
from types import SimpleNamespace
from uuid import uuid4
from httpx import AsyncClient, ASGITransport
from langsmith.utils import LangSmithNotFoundError
from backend.app.main import create_app
from backend.app.core.tracing import Tracing
from backend.tests.test_app import FakeProvider, settings


class LookupClient:
    def __init__(self):
        self.calls = 0
        self.error = None
        self.url = "https://smith.langchain.com/o/test/projects/p/project/r/run?poll=true"
        self.wrong_id = False

    def read_run(self, run_id):
        self.calls += 1
        if self.error:
            raise self.error
        return SimpleNamespace(id=uuid4() if self.wrong_id else run_id)

    def get_run_url(self, *, run):
        return self.url


class TraceLookupTests(unittest.IsolatedAsyncioTestCase):
    def tracker(self):
        t = Tracing(settings("unused-test-directory"))
        t.enabled = True
        t.client = LookupClient()
        return t

    async def test_verified_private_url_is_cached(self):
        tracker = self.tracker()
        trace_id = str(uuid4())
        result = await tracker.detail(trace_id)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["trace_url"], tracker.client.url)
        await tracker.detail(trace_id)
        self.assertEqual(tracker.client.calls, 1)

    async def test_not_found_can_be_retried(self):
        tracker = self.tracker()
        trace_id = str(uuid4())
        tracker.client.error = LangSmithNotFoundError("not visible yet")
        result = await tracker.detail(trace_id)
        self.assertEqual(result["status"], "pending")
        self.assertIsNone(result["trace_url"])
        tracker.client.error = None
        self.assertEqual((await tracker.detail(trace_id))["status"], "ready")

    async def test_lookup_failure_never_exposes_exception_or_link(self):
        tracker = self.tracker()
        tracker.client.error = RuntimeError("secret-value-must-not-leak")
        result = await tracker.detail(str(uuid4()))
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["trace_url"])
        self.assertNotIn("secret-value", str(result))

    async def test_unsafe_or_mismatched_detail_is_rejected(self):
        tracker = self.tracker()
        tracker.client.url = "javascript:alert(1)"
        self.assertEqual((await tracker.detail(str(uuid4())))["status"], "unavailable")
        tracker.client.url = "https://smith.langchain.com/example"
        tracker.client.wrong_id = True
        self.assertEqual((await tracker.detail(str(uuid4())))["status"], "unavailable")

    async def test_disabled_or_missing_trace_does_not_call_remote(self):
        tracker = self.tracker()
        self.assertEqual((await tracker.detail(None))["status"], "no_trace")
        tracker.enabled = False
        result = await tracker.detail(str(uuid4()))
        self.assertEqual(result["status"], "disabled")
        self.assertIsNone(result["trace_url"])
        self.assertEqual(tracker.client.calls, 0)


class TraceHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_latest_run_belongs_to_session_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            config = settings(directory)
            app = create_app(config, FakeProvider())
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    first = (await client.post("/chat", json={"message": "第一轮"})).json()
                    other = (await client.post("/chat", json={"message": "另一会话"})).json()
                    last = (await client.post("/chat", json={
                        "message": "第二轮", "session_id": first["session_id"],
                    })).json()
                    for result in [last, other]:
                        detail = (await client.get("/sessions/"+result["session_id"]+"/trace")).json()
                        self.assertEqual(detail["run_id"], result["run_id"])
                        self.assertEqual(detail["status"], "disabled")
                        self.assertIsNone(detail["trace_url"])
                    self.assertEqual((await client.get("/sessions/missing/trace")).status_code, 404)
            app = create_app(config, FakeProvider())
            async with app.router.lifespan_context(app):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    detail = (await client.get("/sessions/"+first["session_id"]+"/trace")).json()
                    self.assertEqual(detail["run_id"], last["run_id"])


if __name__ == "__main__":
    unittest.main()
