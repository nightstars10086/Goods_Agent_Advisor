import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, WebSocket
from .services.extension import ExtensionCommerce
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from .core.config import Settings
from .core.database import Database
from .core.tracing import Tracing
from .agent.models import DeepSeekProvider
from .agent.graph import build_graph
from .repositories.sessions import SessionRepository
from .services.sessions import SessionService
from .services.chat import ChatService
from .api.routes import router
from .services.tracking import Tracking
from .api.tracking import router as watch_router
from .api.providers import Profiles, router as model_router
from .services.commerce import BrowserCommerce
from .services.research import ResearchService
from .shopping import PreferenceStore
from .api.providers import crypt
from .api.pdd import router as pdd_router
from .services.pdd import Pdd


def create_app(settings: Settings | None = None, provider=None, tracing=None, commerce=None):
    settings = settings or Settings()
    logger = logging.getLogger("goods_agent_advisor")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.propagate = False

    @asynccontextmanager
    async def lifespan(app):
        settings.database_path.parent.mkdir(parents=True, exist_ok=True)
        database = Database(settings.business_database_path)
        tracker = tracing or Tracing(settings)
        app.state.settings = settings
        app.state.tracing = tracker
        profiles = app.state.profiles = Profiles(settings)
        app.state.provider = provider or profiles.client(profiles.items[profiles.active])
        try:
            await database.setup()
            async with AsyncSqliteSaver.from_conn_string(str(settings.database_path)) as saver:
                await saver.setup()
                app.state.commerce = commerce or (ExtensionCommerce(settings) if settings.commerce_extension else BrowserCommerce(settings))
                app.state.pdd = Pdd(settings.database_path.parent,crypt)
                app.state.preferences = PreferenceStore(database.sessions)
                research = ResearchService(app.state.commerce, tracker, app.state.preferences)
                app.state.tracking = Tracking(app.state)
                if isinstance(app.state.commerce, ExtensionCommerce):
                    app.state.commerce.rules = app.state.tracking.store.rules
                research.pdd = app.state.pdd
                research.tracking = app.state.tracking
                graph = build_graph(saver, app.state.provider, tracker, research)
                repository = SessionRepository(database)
                sessions = SessionService(graph, saver, repository)
                app.state.chat_graph = graph
                app.state.checkpointer = saver
                app.state.repository = repository
                app.state.sessions = sessions
                app.state.chat = ChatService(graph, sessions, repository, tracker, settings)
                await sessions.backfill()
                logger.info("startup model_ready=%s tracing=%s", app.state.provider.ready, tracker.enabled)
                try:
                    yield
                finally:
                    await app.state.tracking.close()
        finally:
            await tracker.close()
            await database.close()

    app = FastAPI(
        title="Goods Agent Advisor", version="3.2.1", lifespan=lifespan,
        description="本地聊天、需求摘要、京东扩展与多多进宝检索。可配置模型服务；商品价格与参数保留采集来源及时间。",
    )
    # Cross-site page loads must not trigger commerce jobs in the local profile.
    from fastapi.responses import JSONResponse

    @app.middleware("http")
    async def local_tasks(request, call_next):
        if request.url.path.startswith(("/commerce/", "/chat", "/settings/", "/watch", "/favorites", "/quotes", "/notifications")) and (
            request.headers.get("sec-fetch-site") == "cross-site" or
            (request.method not in ("GET","HEAD") and request.headers.get("origin") is not None
             and request.headers["origin"] != str(request.base_url).rstrip("/")) or
            request.url.hostname not in ("127.0.0.1", "localhost", "testserver", "test")
        ):
            return JSONResponse({"detail": "仅限本机导购页面调用"}, status_code=403)
        response=await call_next(request)
        if request.url.path.startswith("/settings/pdd"):
            if response.status_code==422:
                return JSONResponse({"detail":"请检查 Client ID、密钥、PID 和频率设置。"},status_code=422,headers={"Cache-Control":"no-store"})
            response.headers["Cache-Control"]="no-store"
        if request.url.path.startswith("/settings/model"):
            if response.status_code==422:
                return JSONResponse({"detail":"请检查服务商、API 根地址、模型名称及密钥。更换地址时须重新填写密钥。"},status_code=422)
            response.headers["Cache-Control"]="no-store"
        return response

    app.include_router(router)
    app.include_router(watch_router)
    app.include_router(model_router)
    app.include_router(pdd_router)

    @app.websocket("/commerce/extension")
    async def extension_bridge(ws: WebSocket):
        adapter = ws.app.state.commerce
        if isinstance(adapter, ExtensionCommerce):
            await adapter.connect(ws)
        else:
            await ws.close(code=1008)

    dist = settings.frontend_dist

    @app.get("/", include_in_schema=False)
    async def index():
        if not (dist / "index.html").is_file():
            raise HTTPException(status_code=503, detail="前端尚未构建，请运行 scripts/build.ps1")
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    return app


app = create_app()

