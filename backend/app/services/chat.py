import asyncio
import logging
from contextlib import aclosing, contextmanager
from time import perf_counter
from uuid import uuid4
from fastapi import HTTPException
from langchain_core.messages import HumanMessage
from langsmith import uuid7
from ..repositories.sessions import RecordLocked

logger = logging.getLogger("goods_agent_advisor.chat")


class SessionBusy(Exception):
    pass


class ChatService:
    def __init__(self, graph, sessions, repository, tracing, settings):
        self.graph, self.sessions = graph, sessions
        self.repository, self.tracing, self.settings = repository, tracing, settings
        self.active = set()

    @contextmanager
    def claim(self, session_id):
        # Single process/event-loop ownership: no await between check and claim.
        if session_id in self.active:
            raise SessionBusy()
        self.active.add(session_id)
        try:
            yield
        finally:
            self.active.discard(session_id)

    async def stream(self, body):
        sid = body.session_id or str(uuid4())
        run_id = str(uuid7())
        started = perf_counter()
        trace_id = run_id if self.tracing.enabled else None
        yield {"event": "start", "data": {
            "session_id": sid, "run_id": run_id, "trace_id": trace_id,
        }}
        try:
            with self.claim(sid), self.tracing.request(run_id, sid, body.message) as root:
                record = await self.repository.get(sid)
                if record and record["is_locked"]:
                    raise RecordLocked()
                logger.info("run_id=%s session_id=%s stage=started", run_id, sid)
                try:
                    async with asyncio.timeout(self.settings.turn_timeout):
                        with self.tracing.span("load_session", {"session_id": sid}) as span:
                            previous = await self.sessions.state(sid)
                            span.end(outputs={"exists": previous is not None})
                        config = {
                            "configurable": {"thread_id": sid},
                            "metadata": {"session_id": sid, "thread_id": sid, "run_id": run_id},
                            "recursion_limit": 12,
                        }
                        async with aclosing(self.graph.astream(
                            {"messages": [HumanMessage(content=body.message)],
                             "warnings": [], "requirement_changes": [],
                             "last_run_id": run_id, "last_trace_id": trace_id},
                            config=config, stream_mode="custom",
                        )) as events:
                            async for event in events:
                                yield event
                        with self.tracing.span("read_saved_state", {"session_id": sid}):
                            state = await self.sessions.state(sid)
                        if not state or not state.get("messages"):
                            raise RuntimeError("未保存完整回答")
                        last = state["messages"][-1]
                        if last.type != "ai" or not isinstance(last.content, str):
                            raise RuntimeError("未保存完整回答")
                        first = next(
                            (m.content for m in state["messages"]
                             if m.type == "human" and isinstance(m.content, str)), body.message,
                        )
                        index_saved = True
                        try:
                            with self.tracing.span("save_session_index", {"session_id": sid}):
                                await self.repository.save(
                                    sid, " ".join(first.split())[:80] or "未命名会话",
                                    is_new=previous is None,
                                )
                        except Exception:
                            index_saved = False
                            logger.exception("run_id=%s stage=index_failed", run_id)
                        warnings = list(state.get("warnings", []))
                        if not index_saved:
                            warnings.append("回答已保存，会话目录更新失败，请检查存储后刷新")
                        result = {
                            "session_id": sid, "run_id": run_id, "answer": last.content,
                            "requirements": list(state.get("requirements", {}).values()),
                            "warnings": warnings, "index_saved": index_saved,
                            "elapsed_seconds": round(perf_counter() - started, 3),
                            "commerce": state.get("commerce"),
                            "trace_id": trace_id,
                        }
                        root.end(outputs=result)
                        yield {"event": "requirements", "data": {
                            "requirements": result["requirements"], "warnings": warnings,
                        }}
                        yield {"event": "done", "data": result}
                        logger.info("run_id=%s session_id=%s stage=completed", run_id, sid)
                except Exception as error:
                    # Deliberately keep provider exception text out of client and trace root.
                    root.end(error=type(error).__name__)
                    raise
        except RecordLocked:
            yield {"event": "error", "data": {
                "message": "会话已锁定，请先解锁再发送消息", "code": 423,
                "session_id": sid, "run_id": run_id,
            }}
        except SessionBusy:
            yield {"event": "error", "data": {
                "message": "此会话正在处理请求，请等待结束后再操作", "code": 409,
                "session_id": sid, "run_id": run_id,
            }}
        except Exception as error:
            logger.exception("run_id=%s session_id=%s stage=failed", run_id, sid)
            yield {"event": "error", "data": {
                "message": "本轮请求超时，请检查历史后再决定是否重试"
                if isinstance(error, TimeoutError) else "模型或存储执行失败，请查看后端日志",
                "code": 504 if isinstance(error, TimeoutError) else 502,
                "session_id": sid, "run_id": run_id,
            }}

    async def complete(self, body):
        result = None
        async with aclosing(self.stream(body)) as events:
            async for event in events:
                if event["event"] == "done":
                    result = event["data"]
                if event["event"] == "error":
                    data = event["data"]
                    raise HTTPException(status_code=data["code"], detail=data)
        if result is None:
            raise HTTPException(status_code=502, detail="请求未完成")
        return result
