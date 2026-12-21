import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.services.extension import ExtensionCommerce
from backend.app.services.pricing import Rules
from backend.app.services.tracking import Tracking


class PacingTest(IsolatedAsyncioTestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.settings = SimpleNamespace(database_path=directory/"app.db", commerce_enabled=True)
        self.now = 1000
        self.starts = []
        self.rules = Rules()
        self.restart()

    def restart(self):
        self.c = ExtensionCommerce(self.settings)
        self.c.socket = self
        self.c.rules = lambda: self.rules
        self.c.budget.clock = lambda: self.now
        self.c.budget.sleep = self.advance

    async def advance(self, seconds):
        self.now += seconds

    async def send_json(self, task):
        self.starts.append(self.now)
        data = {"pageConfigVO": {"skuid": task.get("sku")}, "skuHeadVO": {"skuTitle": "样例"}}
        if task["operation"] == "search":
            data = {"data": {"wareList": [{"skuId": "12345", "wareName": "样例", "jdPrice": "99"}]}}
        self.c.pending[1].set_result({"status": "ok", "data": data})

    async def test_concurrent_cache_and_tracking(self):
        first, second = await asyncio.gather(self.c.detail("12345"), self.c.detail("12345"))
        self.assertTrue(second.report["cached"])
        self.assertEqual(first.observed_at, second.observed_at)
        first.products.clear()
        self.assertEqual(len(second.products), 1)
        live = await self.c.call("detail", sku="12345", background=True)
        self.assertFalse(live.report.get("cached"))
        self.assertEqual(self.starts, [1000, 1015])
        self.now += 300
        await self.c.detail("12345")
        self.assertEqual(self.starts[-1], 1315)

    async def test_window_restart_and_resume(self):
        self.rules.max_per_ten_minutes = 2
        await self.c.search("测试")
        await self.c.detail("12345")
        self.c.pause()
        self.restart()
        await self.c.resume()
        self.assertEqual((await self.c.search("测试")).status, "unavailable")
        self.assertEqual(self.c.budget.status(self.rules), dict(wait_seconds=585, remaining=0))
        self.now = 1600
        await self.c.detail("12345")
        self.assertEqual(self.starts, [1000, 1015, 1600])

    async def test_query_keys_and_disabled_cache(self):
        await self.c.search("测试")
        await self.c.search("测试")
        await self.c.call("search", query="测试", limit=6, page=2)
        self.rules.cache_seconds = 0
        await self.c.search("测试")
        self.assertEqual(self.starts, [1000, 1015, 1030])

    async def test_scheduler_skips_busy_window(self):
        await self.c.detail("12345")
        state = SimpleNamespace(commerce=self.c)
        tracker = SimpleNamespace(state=state, store=SimpleNamespace(rules=self.c.rules))
        await Tracking.tick(tracker)
        self.assertEqual(self.starts, [1000])

    async def test_damaged_counter_fails_closed(self):
        self.c.budget.path.write_text("broken")
        self.restart()
        self.assertEqual((await self.c.detail("12345")).status, "unavailable")
        self.assertEqual(self.starts, [])
