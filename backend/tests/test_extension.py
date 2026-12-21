import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.services.extension import ORIGIN


class BridgeTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        settings = Settings(_env_file=None, data_dir=Path(tmp), langsmith_tracing=False)
        app = create_app(settings)
        self.http = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000",
                                                 client=("127.0.0.1", 51727)))
        budget = app.state.commerce.budget
        self.now = 10000
        budget.clock = lambda: self.now
        async def advance(seconds):
            self.now += seconds
        budget.sleep = advance
        self.pool = self.enterContext(ThreadPoolExecutor(1))

    def connect(self, origin=ORIGIN):
        return self.http.websocket_connect("ws://127.0.0.1:8000/commerce/extension",
                                           headers={"origin": origin})

    def test_stage_whitelist(self):
        from backend.app.services.extension import normalize
        self.assertIn("[EVT]", normalize({}, {"status": "error", "stage": "EVT"}).message)
        self.assertNotIn("secret", normalize({}, {"status": "error", "stage": "secret"}).message)

    def test_denied(self):
        with self.assertRaises(WebSocketDisconnect), self.connect("https://example.org"):
            self.fail()
        self.assertFalse(self.http.get("/commerce/status").json()["ready"])
        self.assertEqual(self.http.post("/commerce/browser/open").json()["status"], "unavailable")

    def test_query(self):
        with self.connect() as ws:
            ws.send_text("ping")
            self.assertEqual(ws.receive_text(), "pong")
            self.assertTrue(self.http.get("/status").json()["commerce_ready"])
            f = self.pool.submit(self.http.post, "/commerce/search", json={"query": "笔记本"})
            task = ws.receive_json()
            self.assertEqual(task["query"], "笔记本")
            ws.send_json({"id": "stale", "status": "error"})
            ws.send_json({"id": task["id"], "status": "ok", "data": {"data": {
                "wareList": [{"skuId": "12345", "wareName": "样例", "jdPrice": "5999"}]}}})
            p = f.result(3).json()["products"][0]
            self.assertEqual((p["sku"], p["source"]), ("12345", "jd_edge_extension"))
            for sku, expected in [("98765", "error"), ("12345", "ok")]:
                f = self.pool.submit(self.http.get, "/commerce/products/12345")
                task = ws.receive_json()
                ws.send_json({"id": task["id"], "status": "ok", "data": {
                    "pageConfigVO": {"skuid": sku}, "skuHeadVO": {"skuTitle": "样例"}}})
                self.assertEqual(f.result(3).json()["status"], expected)

    def test_disconnect(self):
        with self.connect() as ws:
            f = self.pool.submit(self.http.post, "/commerce/browser/open")
            ws.receive_json()
            ws.close()
            self.assertEqual(f.result(3).json()["status"], "error")

    def test_block_stops_queue_across_connections_and_restarts(self):
        from backend.app.services.extension import ExtensionCommerce
        import asyncio
        with self.connect() as ws:
            f=self.pool.submit(self.http.get,"/commerce/products/100001")
            task=ws.receive_json()
            other=self.pool.submit(self.http.post,"/commerce/search",json={"query":"硬盘"})
            ws.send_json({"id":task["id"],"status":"access_blocked"})
            self.assertEqual(f.result(3).json()["status"],"access_blocked")
            self.assertEqual(other.result(3).json()["status"],"access_blocked")
            self.assertTrue(self.http.get("/commerce/status").json()["paused"])
            self.assertTrue(ExtensionCommerce(self.http.app.state.settings).paused)
            self.assertEqual(self.http.post("/commerce/resume",headers={"origin":"https://other.invalid"}).status_code,403)
            self.assertEqual(self.http.post("/commerce/resume").json(),{"paused":False})
            self.assertFalse(ExtensionCommerce(self.http.app.state.settings).paused)
            ws.send_text("ping")
            self.assertEqual(ws.receive_text(),"pong")
