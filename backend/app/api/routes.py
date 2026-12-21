import json
from contextlib import aclosing
from typing import Annotated
from fastapi import APIRouter, HTTPException, Request, Path
from fastapi.responses import StreamingResponse
from ..schemas import (
    ChatRequest, ChatResponse, SessionList, SessionHistory,
    RequirementsResponse, DeleteResponse,
)
from ..commerce import CommerceResult, SearchRequest
from ..shopping import Preferences
from ..services.chat import SessionBusy
from ..repositories.sessions import RecordMissing, RecordLocked, SectionConflict
from ..schemas import SessionUpdate, SessionSummary, SectionRequest, SectionSummary, SectionList, SessionTrace

SessionId = Annotated[str, Path(min_length=1, max_length=128)]

router = APIRouter()


def require_model(request):
    if not request.app.state.provider.ready:
        raise HTTPException(status_code=503, detail="请到设置 → 模型服务配置 API Key 和模型")


@router.get("/health", tags=["system"])
def health():
    return {"status": "ok"}


@router.get("/status", tags=["system"])
def status(request: Request):
    state = request.app.state
    return {
        "model_ready": state.provider.ready,
        "commerce_ready": state.commerce.ready,
        "commerce_source": getattr(state.commerce, "source", "jd_browser_response"),
        "model": state.profiles.items[state.profiles.active].model,
        "provider": state.profiles.active,
        "tracing_enabled": state.tracing.enabled,
        "tracing_status": state.tracing.reason,
        "frontend_ready": (state.settings.frontend_dist / "index.html").exists(),
    }


@router.post("/chat", response_model=ChatResponse, tags=["chat"], responses={
    423: {"description": "会话已锁定"}, 409: {"description": "会话正在执行"}, 502: {"description": "模型或存储执行失败"},
    503: {"description": "模型未配置"}, 504: {"description": "本轮超时"},
})
async def chat(body: ChatRequest, request: Request):
    if body.session_id:
        record = await request.app.state.repository.get(body.session_id)
        if record and record['is_locked']:
            raise HTTPException(status_code=423, detail='会话已锁定，请先解锁')
    require_model(request)
    return await request.app.state.chat.complete(body)


@router.post("/chat/stream", tags=["chat"], response_class=StreamingResponse,
             responses={423: {"description": "会话已锁定"}, 409: {"description": "会话正在执行"}, 503: {"description": "模型未配置"},
                        200: {"content": {"text/event-stream": {}},
                              "description": "SSE: start/status/commerce/delta/requirements/done/error"}})
async def chat_stream(body: ChatRequest, request: Request):
    if body.session_id:
        record = await request.app.state.repository.get(body.session_id)
        if record and record['is_locked']:
            raise HTTPException(status_code=423, detail='会话已锁定，请先解锁')
    require_model(request)
    if body.session_id in request.app.state.chat.active:
        raise HTTPException(status_code=409, detail="此会话正在处理请求")

    async def generate():
        async with aclosing(request.app.state.chat.stream(body)) as events:
            async for event in events:
                yield ("event: " + event["event"] + "\ndata: "
                       + json.dumps(event["data"], ensure_ascii=False) + "\n\n")
    return StreamingResponse(
        generate(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/sessions", response_model=SessionList, tags=["sessions"])
async def list_sessions(request: Request):
    return {"sessions": await request.app.state.repository.list()}


@router.get("/sessions/{session_id}/messages", response_model=SessionHistory, tags=["sessions"], responses={404: {"description": "会话不存在"}})
async def messages(session_id: SessionId, request: Request):
    history = await request.app.state.sessions.history(session_id)
    if history is None:
        raise HTTPException(status_code=404, detail="未找到会话消息")
    return history


@router.get("/sessions/{session_id}/requirements", response_model=RequirementsResponse, tags=["sessions"], responses={404: {"description": "会话不存在"}})
async def requirements(session_id: SessionId, request: Request):
    history = await messages(session_id, request)
    return {key: history[key] for key in ("session_id", "requirements", "warnings")}


@router.delete("/sessions/{session_id}", response_model=DeleteResponse, tags=["sessions"], responses={404: {"description": "会话不存在"}, 409: {"description": "会话正在执行"}, 423: {"description": "会话已锁定"}})
async def delete_session(session_id: SessionId, request: Request):
    try:
        with request.app.state.chat.claim(session_id):
            record = await request.app.state.repository.get(session_id)
            if record and record['is_locked']:
                raise HTTPException(status_code=423, detail='会话已锁定，请先解锁再删除')
            deleted = await request.app.state.sessions.delete(session_id)
    except SessionBusy:
        raise HTTPException(status_code=409, detail="会话正在生成回答，结束后再删除") from None
    if not deleted:
        raise HTTPException(status_code=404, detail="未找到会话消息")
    return {"session_id": session_id, "deleted": True}


@router.patch("/sessions/{session_id}", response_model=SessionSummary, tags=["sessions"],
              responses={404: {"description": "会话或分区不存在"},
                         409: {"description": "会话正在执行"}, 423: {"description": "会话已锁定"}})
async def update_session(session_id: SessionId, body: SessionUpdate, request: Request):
    try:
        with request.app.state.chat.claim(session_id):
            return await request.app.state.repository.change(
                session_id, body.model_dump(exclude_unset=True)
            )
    except SessionBusy:
        raise HTTPException(status_code=409, detail="会话正在执行，结束后再操作") from None
    except RecordMissing:
        raise HTTPException(status_code=404, detail="会话或目标分区不存在") from None
    except RecordLocked:
        raise HTTPException(status_code=423, detail="会话已锁定，请先解锁") from None


@router.get("/sections", response_model=SectionList, tags=["sections"])
async def list_sections(request: Request):
    return {"sections": await request.app.state.repository.sections()}


@router.post("/sections", response_model=SectionSummary, status_code=201, tags=["sections"])
async def create_section(body: SectionRequest, request: Request):
    try:
        return await request.app.state.repository.create_section(body.name)
    except SectionConflict:
        raise HTTPException(status_code=409, detail="此分区名称已存在") from None


@router.patch("/sections/{section_id}", response_model=SectionSummary, tags=["sections"])
async def rename_section(section_id: SessionId, body: SectionRequest, request: Request):
    try:
        return await request.app.state.repository.rename_section(section_id, body.name)
    except RecordMissing:
        raise HTTPException(status_code=404, detail="分区不存在") from None
    except SectionConflict:
        raise HTTPException(status_code=409, detail="此分区名称已存在") from None


@router.delete("/sections/{section_id}", tags=["sections"])
async def delete_section(section_id: SessionId, request: Request):
    # Changing the grouping of an active conversation is intentionally deferred.
    if request.app.state.chat.active:
        raise HTTPException(status_code=409, detail="有会话正在执行，请稍后删除分区")
    try:
        await request.app.state.repository.delete_section(section_id)
    except RecordMissing:
        raise HTTPException(status_code=404, detail="分区不存在") from None
    except RecordLocked:
        raise HTTPException(status_code=423, detail="分区内有锁定会话，请先解锁或保留分区") from None
    return {"section_id": section_id, "deleted": True}


@router.get("/sessions/{session_id}/trace", response_model=SessionTrace, tags=["sessions"],
            responses={404: {"description": "会话不存在"}})
async def latest_trace(session_id: SessionId, request: Request):
    state = await request.app.state.sessions.state(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="未找到会话消息")
    trace_id = state.get("last_trace_id")
    detail = await request.app.state.tracing.detail(trace_id)
    return {"session_id": session_id, "run_id": state.get("last_run_id"),
            "trace_id": trace_id, **detail}


@router.get("/settings/shopping", response_model=Preferences, tags=["settings"])
async def shopping_settings(request: Request):
    """读取本机所有会话共用的导购偏好。"""
    return await request.app.state.preferences.get()


@router.put("/settings/shopping", response_model=Preferences, tags=["settings"])
async def save_shopping_settings(body: Preferences, request: Request):
    """完整替换导购偏好，从下一轮对话生效。"""
    return await request.app.state.preferences.save(body)


@router.get("/commerce/status", tags=["commerce"])
async def commerce_status(request: Request):
    adapter = request.app.state.commerce
    budget = getattr(adapter, "budget", None)
    return {"traffic": budget.status(adapter.rules()) if budget else None,
            "ready": request.app.state.commerce.ready,
            "paused": getattr(request.app.state.commerce,"paused",False),
            "paging": getattr(request.app.state.commerce,"paging",False),
            "source": getattr(request.app.state.commerce, "source", "jd_browser_response"),
            "message": "京东查询已暂停" if getattr(request.app.state.commerce,"paused",False) else "就绪仅表示采集环境可用，登录与平台验证会在查询时检查。"}


@router.post("/commerce/resume", tags=["commerce"])
async def resume_commerce(request: Request):
    adapter = request.app.state.commerce
    if not hasattr(adapter,"resume"):
        raise HTTPException(409,"当前采集模式不支持解除暂停")
    try:
        await adapter.resume()
    except OSError:
        raise HTTPException(503,"未能清除本机暂停状态，请检查本机目录权限") from None
    return {"paused": False}


@router.post("/commerce/browser/open", response_model=CommerceResult, tags=["commerce"])
async def open_commerce_browser(request: Request):
    return await request.app.state.commerce.open_browser()


@router.post("/commerce/search", response_model=CommerceResult, tags=["commerce"])
async def search_products(body: SearchRequest, request: Request):
    return await request.app.state.commerce.search(body.query.strip(), body.limit)


@router.get("/commerce/products/{sku}", response_model=CommerceResult, tags=["commerce"])
async def product_detail(sku: Annotated[str, Path(pattern=r"^\d{5,20}$")], request: Request):
    return await request.app.state.commerce.detail(sku)
