import asyncio
import logging
import sys
from contextlib import contextmanager, ExitStack
from uuid import UUID
from langsmith import Client, agent_address, trace, tracing_context

logger = logging.getLogger("goods_agent_advisor.tracing")


class SafeRun:
    def __init__(self, run=None):
        self.run = run

    def end(self, **kwargs):
        if self.run is not None:
            try:
                self.run.end(**kwargs)
            except Exception:
                logger.warning("追踪结果未确认，不影响本地回答")


class Tracing:
    """Explicit application values only; telemetry failures cannot fail a chat."""
    def __init__(self, settings):
        self.client = None
        self.enabled = False
        self.reason = "追踪已关闭"
        self.destination = {}
        self.detail_urls = {}
        if not settings.langsmith_tracing:
            return
        if not settings.langsmith_api_key.get_secret_value():
            self.reason = "缺少 LANGSMITH_API_KEY"
            return
        try:
            if settings.langsmith_agent_id:
                self.destination = {"address": agent_address(
                    settings.langsmith_agent_id, settings.langsmith_agent_environment
                )}
            elif settings.langsmith_project:
                self.destination = {"project_name": settings.langsmith_project}
            else:
                self.reason = "缺少 LANGSMITH_AGENT_ID 或 LANGSMITH_PROJECT"
                return
            self.client = Client(
                api_key=settings.langsmith_api_key.get_secret_value(),
                api_url=settings.langsmith_endpoint,
                workspace_id=settings.langsmith_workspace_id or None,
                timeout_ms=(1500, 2500),
            )
            self.enabled = True
            self.reason = "追踪已配置，远端接收情况请在 LangSmith 核对"
        except Exception as error:
            self.reason = "追踪初始化失败，已关闭：" + type(error).__name__
            logger.warning(self.reason)

    @contextmanager
    def _scope(self, name, inputs, context=None, run_id=None):
        stack = ExitStack()
        run = None
        try:
            if context is not None:
                stack.enter_context(context)
            options = {"run_id": UUID(run_id)} if run_id else {}
            run = stack.enter_context(trace(name, inputs=inputs or {}, **options))
        except Exception:
            logger.warning("追踪节点初始化失败，继续本地执行")
            try:
                stack.close()
            except Exception:
                pass
            stack = ExitStack()
            stack.enter_context(tracing_context(enabled=False))
        try:
            yield SafeRun(run)
        except BaseException:
            # Preserve business/cancellation errors, even if trace finalization also fails.
            info = sys.exc_info()
            try:
                stack.__exit__(*info)
            except Exception:
                logger.warning("追踪异常提交未确认")
            raise
        else:
            try:
                stack.close()
            except Exception:
                logger.warning("追踪提交未确认，不影响本地回答")

    def request(self, run_id, session_id, message):
        context = tracing_context(
            enabled=self.enabled, client=self.client, parent=False, **self.destination,
            metadata={"session_id": session_id, "thread_id": session_id, "run_id": run_id},
        )
        return self._scope("chat_request", {"message": message, "session_id": session_id},
                           context=context, run_id=run_id)

    def span(self, name, inputs=None):
        return self._scope(name, inputs)


    async def detail(self, trace_id):
        """Resolve a private detail URL only after the remote run is readable."""
        if not self.enabled or self.client is None:
            return {"status": "disabled", "trace_url": None, "message": self.reason}
        if not trace_id:
            return {"status": "no_trace", "trace_url": None,
                    "message": "本轮没有记录追踪；开启后发送新消息即可"}
        cached = self.detail_urls.get(trace_id)
        if cached:
            return {"status": "ready", "trace_url": cached, "message": "查看本轮 Trace"}

        def lookup():
            from urllib.parse import urlsplit
            run = self.client.read_run(UUID(trace_id))
            if str(run.id) != str(UUID(trace_id)):
                raise ValueError("Trace identifier mismatch")
            # SDK resolves tenant, project and region. Never guess or publish a share URL.
            url = self.client.get_run_url(run=run)
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.netloc or parts.username or parts.password:
                raise ValueError("Invalid trace detail URL")
            return url

        try:
            url = await asyncio.wait_for(asyncio.to_thread(lookup), timeout=12)
        except Exception as error:
            from langsmith.utils import LangSmithNotFoundError
            pending = isinstance(error, LangSmithNotFoundError)
            return {"status": "pending" if pending else "unavailable", "trace_url": None,
                    "message": "追踪尚未可见，请稍后重新获取" if pending
                    else "暂时无法确认详情链接，请检查 LangSmith 凭据、权限与网络"}
        if len(self.detail_urls) >= 128:
            self.detail_urls.pop(next(iter(self.detail_urls)))
        self.detail_urls[trace_id] = url
        return {"status": "ready", "trace_url": url, "message": "查看本轮 Trace"}

    async def close(self):
        if self.client:
            try:
                await asyncio.wait_for(asyncio.to_thread(self.client.flush), timeout=5)
            except Exception:
                logger.warning("退出时追踪提交未确认")
