"""Replaceable commerce adapter; no browser credentials cross this boundary."""
import asyncio
import json
import os
from pathlib import Path
from ..commerce import CommerceResult

class BrowserCommerce:
    def __init__(self, settings):
        self.settings = settings
        self.lock = asyncio.Lock()

    @property
    def ready(self):
        return self.settings.commerce_enabled and self.settings.commerce_python.is_file()

    async def call(self, operation, **arguments):
        if not self.ready:
            return CommerceResult(status="unavailable", message="商品采集环境未安装或已关闭，请运行 scripts/setup_commerce.ps1。")
        async with self.lock:
            return await self._worker(operation, arguments)

    async def _worker(self, operation, arguments):
        # asyncio subprocess cancellation kills the worker, avoiding a second
        # worker navigating the shared tab while an old request still runs.
        process = None
        try:
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("LANGSMITH_", "LANGCHAIN_", "DEEPSEEK_"))}
            env["PYTHONIOENCODING"] = "utf-8"
            process = await asyncio.create_subprocess_exec(
                str(self.settings.commerce_python), "-B",
                str(Path(__file__).resolve().parents[1] / "integrations" / "jd_worker.py"),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, env=env,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            payload = json.dumps({"operation": operation, **arguments}, ensure_ascii=True).encode()
            stdout, _ = await asyncio.wait_for(process.communicate(payload), timeout=35)
            if process.returncode:
                return CommerceResult(status="error", message="商品采集进程未正常完成。")
            return CommerceResult.model_validate_json(stdout)
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            return CommerceResult(status="error", message="商品查询超时，未取得新结果。")
        except Exception:
            return CommerceResult(status="error", message="商品采集连接失败，请检查采集环境和专用浏览器。")
        finally:
            if process is not None and process.returncode is None:
                process.kill()
                await process.communicate()

    async def search(self, query, limit=6):
        return await self.call("search", query=query, limit=limit)

    async def detail(self, sku):
        return await self.call("detail", sku=sku)

    async def open_browser(self):
        return await self.call("open_browser")
