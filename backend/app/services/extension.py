"""Single-user, loopback-only Edge extension transport."""
import asyncio
import secrets
import json
import logging
import re
from ..reputation import attach
from .pacing import PageBudget
from .pricing import Rules
from datetime import datetime, timezone
from fastapi import WebSocket, WebSocketDisconnect
from ..commerce import CommerceResult
from ..integrations.jd_worker import search_data, detail_data

ORIGIN = "chrome-extension://bnpmhnblmkjdhjaanbphnedljhoajkce"
ERRORS = {
    "login_required": "请在 Edge 中登录京东后重试。",
    "verification_required": "请在 Edge 中完成京东验证后重试。",
    "access_blocked": "京东拒绝访问，请在 Edge 中检查页面。",
    "error": "未取得可核实的京东商品响应，请检查 Edge 标签页。",
}


STAGES = {
    "TAB": "创建临时标签页失败", "ATT": "无法连接 Edge 调试器",
    "NET": "启用网络监听失败", "PAGE": "启用页面监听失败",
    "NAV": "标签页导航失败", "DET": "调试会话已断开",
    "TIME": "未等到匹配的京东响应", "BODY": "无法读取商品响应正文",
    "JSON": "商品响应无法解析为 JSON", "DATA": "商品字段缺失或 SKU 不匹配",
    "EVT": "处理浏览器事件失败", "RED": "标签页发生意外跳转",
}


def normalize(task, reply):
    status = reply.get("status")
    if status in ERRORS:
        message = ERRORS[status]
        stage = reply.get("stage")
        if status == "error" and isinstance(stage, str) and stage in STAGES:
            message = f"京东扩展 [{stage}] {STAGES[stage]}。"
        return CommerceResult(status=status, message=message, query=task.get("query"))
    if status != "ok":
        raise ValueError
    if task["operation"] == "open_browser":
        return CommerceResult(status="ok", message="已在 Edge 中打开京东，请本人处理登录或验证。")
    payload = reply["data"]
    if task["operation"] == "search":
        items = search_data(payload, task["limit"])
        if items is None or (not items and payload["data"]["wareList"]):
            raise ValueError
    else:
        product = detail_data(payload, task["sku"])
        if not product:
            raise ValueError
        shipping=payload.get("shipping") or {}
        if type(shipping.get("stock")) is bool:
            product["stock"]=shipping["stock"]
        if type(shipping.get("freight")) is int and 0<=shipping["freight"]<=10000000:
            product["freight"]=shipping["freight"]
        items = [product]
    by_sku = {str(row.get("skuId")): row.get("reputation") for row in
              payload["data"]["wareList"]} if task["operation"] == "search" else {}
    fields = set()
    for item in items:
        raw = by_sku.get(item["sku"]) if task["operation"] == "search" else payload.get("reputation")
        if isinstance(raw, dict):
            attach(item, raw)
            fields.update(k for k in raw.get("fields", [])[:40] if isinstance(k, str)
                          and re.fullmatch("[A-Za-z]{1,45}", k))
        item["source"] = "jd_edge_extension"
    if fields:
        logging.getLogger("goods_agent_advisor").info("JD metric keys: %s", sorted(fields)[:40])
    return CommerceResult(status="ok" if items else "empty", products=items,
                          query=task.get("query"), observed_at=datetime.now(timezone.utc).isoformat(),
                          message="京东页面展示信息，优惠资格和价格以结算为准。" if items else "京东未返回匹配商品。")


class ExtensionCommerce:
    source = "jd_edge_extension"

    def __init__(self, settings):
        self.enabled = settings.commerce_enabled
        self.socket = self.pending = None
        self.lock = asyncio.Lock()
        self.rules = Rules
        self.budget = PageBudget(settings.database_path.parent)
        self.pause_file = settings.database_path.parent / "jd-paused"
        self.paused = self.pause_file.exists()

    def pause(self):
        self.paused = True
        self.budget.cache.clear()
        try:
            self.pause_file.write_text("access_blocked", encoding="ascii")
        except OSError:
            logging.warning("京东暂停标记写入失败，当前进程仍暂停")

    async def resume(self):
        async with self.lock:
            self.pause_file.unlink(missing_ok=True)
            self.paused = False

    @property
    def ready(self):
        return self.enabled and self.socket is not None

    async def connect(self, ws: WebSocket):
        if (not self.enabled or self.socket is not None or ws.headers.get("origin") != ORIGIN
                or ws.headers.get("host") != "127.0.0.1:8000"
                or not ws.client or ws.client.host != "127.0.0.1"):
            await ws.close(code=1008)
            return
        self.paging = False
        self.socket = ws
        try:
            await ws.accept()
            while True:
                msg = await asyncio.wait_for(ws.receive_text(), 50)
                if msg == "ping":
                    await ws.send_text("pong")
                    continue
                if len(msg) > 250000:
                    await ws.close(code=1009)
                    return
                reply = json.loads(msg)
                if reply == {"capability":"paging-v1"}:
                    self.paging=True
                    continue
                if isinstance(reply, dict) and self.pending:
                    key, future = self.pending
                    if reply.get("id") == key and not future.done():
                        future.set_result(reply)
        except (WebSocketDisconnect, TimeoutError, ValueError, RuntimeError, OSError):
            if ws.client_state.name == "CONNECTED":
                try:
                    await ws.close()
                except (RuntimeError, OSError):
                    pass
        finally:
            self.socket = None
            self.budget.cache.clear()
            if self.pending and not self.pending[1].done():
                self.pending[1].set_result({"status": "error"})

    async def call(self, operation, **args):
        async with self.lock:
            if self.paused:
                return CommerceResult(status="access_blocked", message="京东查询已暂停，未打开页面。请等京东恢复后，在导购页手动解除暂停。")
            if not self.ready:
                return CommerceResult(status="unavailable", message="请连接 Edge 京东扩展。")
            connection = self.socket
            cache_key = (operation, tuple(sorted((k, v) for k, v in args.items() if k != "background")))
            reusable = operation in ("search", "detail") and not args.get("background")
            if reusable:
                cached = self.budget.lookup(cache_key, self.rules().cache_seconds)
                if cached:
                    return cached
            reason = await self.budget.reserve(self.rules)
            if reason:
                return CommerceResult(status="unavailable", message=reason, report={"limited": True})
            if self.socket is not connection:
                return CommerceResult(status="unavailable", message="扩展连接已变更，本次未打开页面。")
            key = secrets.token_hex(16)
            task = dict(id=key, operation=operation, **args)
            future = asyncio.get_running_loop().create_future()
            self.pending = (key, future)
            try:
                await self.socket.send_json(task)
                result = normalize(task, await asyncio.wait_for(future, 30))
                if result.status in ("ok", "empty") and operation in ("search", "detail"):
                    self.budget.cache.pop(cache_key, None)
                    if self.rules().cache_seconds and self.socket is connection:
                        self.budget.cache[cache_key] = (self.budget.clock(), result.model_copy(deep=True))
                if result.status == "access_blocked":
                    self.pause()
                    result.message = "京东拒绝访问，已暂停全部京东查询。请等待恢复，勿连续重试。"
                return result
            except TimeoutError:
                return CommerceResult(status="error", message="京东扩展响应超时。")
            except (ValueError, TypeError, AttributeError, KeyError, RuntimeError, OSError, WebSocketDisconnect):
                return CommerceResult(status="error", message="京东扩展已断开或商品数据不匹配。")
            finally:
                self.pending = None

    async def search(self, query, limit=6):
        return await self.call("search", query=query, limit=limit)

    async def detail(self, sku):
        return await self.call("detail", sku=sku)

    async def open_browser(self):
        return await self.call("open_browser")
