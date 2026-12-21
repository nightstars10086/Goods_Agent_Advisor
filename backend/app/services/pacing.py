"""Local rolling budget for the single desktop extension connection."""
import asyncio
import json
import math
import time


class PageBudget:
    def __init__(self, directory):
        self.path = directory / "jd-traffic.json"
        self.clock = time.time
        self.sleep = asyncio.sleep
        self.cache = {}
        self.starts = []
        try:
            times = json.loads(self.path.read_text(encoding="ascii"))
            if not isinstance(times, list) or not all(
                type(t) in (int, float) and math.isfinite(t) for t in times
            ):
                raise ValueError
            self.starts = sorted(times)
        except FileNotFoundError:
            pass
        except (ValueError, OSError, OverflowError):
            # Unknown recent usage. Wait out one full window before writing again.
            self.starts = [self.clock()] * 12

    def status(self, rules):
        now = self.clock()
        self.starts = [min(t, now) for t in self.starts if t > now - 600]
        cap = rules.max_per_ten_minutes
        remaining = max(0, cap - len(self.starts))
        wait = self.starts[-1] + rules.interval_seconds - now if self.starts else 0
        if not remaining:
            wait = max(wait, self.starts[-cap] + 600 - now)
        return dict(remaining=remaining, wait_seconds=max(0, math.ceil(wait)))

    async def reserve(self, get_rules):
        # Caller holds the adapter lock across waiting, reservation and delivery.
        while True:
            state = self.status(get_rules())
            delay = state["wait_seconds"]
            if not state["remaining"]:
                return f"已达到本地 10 分钟页面上限，约 {delay} 秒后可再查。本次未打开新页面。"
            if not delay:
                break
            await self.sleep(delay)
        starts = self.starts + [self.clock()]
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(starts), encoding="ascii")
            tmp.replace(self.path)
        except OSError:
            return "无法保存京东访问计数，已停止查询，请检查本地数据目录。"
        self.starts = starts

    def lookup(self, key, ttl):
        now = self.clock()
        self.cache = {k: v for k, v in self.cache.items() if 0 <= now - v[0] < ttl}
        if key in self.cache:
            stamp, value = self.cache[key]
            result = value.model_copy(deep=True)
            result.report["cached"] = True
            result.message = f"复用 {int(now - stamp)} 秒前的页面结果，价格以结算为准。"
            return result
