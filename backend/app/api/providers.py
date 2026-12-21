"""Local model profiles. Credentials never leave the selected provider endpoint."""
import asyncio
import base64
import ctypes
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from langsmith import tracing_context

from ..agent.models import DeepSeekProvider

router = APIRouter(prefix="/settings/model", tags=["settings"])


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: Literal["deepseek", "openai", "qwen", "compatible", "ollama"]
    base_url: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=160)
    api_key: SecretStr = SecretStr("")
    thinking: bool = False


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def crypt(data: bytes, decrypt=False):
    if sys.platform != "win32":
        raise OSError("Windows DPAPI required")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    result = Blob()
    api = ctypes.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def normalize(p):
    p.base_url = p.base_url.strip().rstrip("/")
    p.model = p.model.strip()
    try:
        url = urlsplit(p.base_url)
        local = url.hostname in ("127.0.0.1", "localhost", "::1")
        if (not url.hostname or url.username is not None or url.query or url.fragment
                or url.port == 0 or any(c.isspace() or c in "\\?#" for c in p.base_url)
                or url.scheme not in (("http","https") if local else ("https",))
                or (p.provider == "ollama" and not local) or not p.model
                or p.base_url.endswith("/chat/completions")):
            raise ValueError
    except ValueError:
        raise HTTPException(422,"请填写模型名和有效的 API 根地址。远程服务须用 HTTPS，Ollama 仅允许本机。") from None
    return p


class Profiles:
    def __init__(self, settings):
        self.settings = settings
        self.path = settings.database_path.parent / "model-profiles.json"
        self.warning = ""
        self.items = {}
        self.active = "deepseek"
        key = settings.deepseek_api_key
        self.items["deepseek"] = Profile(provider="deepseek", base_url=settings.deepseek_base_url.rstrip("/"),
                                         model=settings.deepseek_model, api_key=key, thinking=settings.deepseek_thinking)
        self.stored = {}
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.active = data["active"]
            self.stored = data["profiles"]
            for name, entry in self.stored.items():
                profile = normalize(Profile.model_validate(entry["config"]))
                if name != profile.provider:
                    raise ValueError
                if entry["token"]:
                    secret = json.loads(crypt(base64.b64decode(entry["token"]),True))
                    if secret[:2] != [name,profile.base_url]:
                        raise ValueError
                    profile.api_key = SecretStr(secret[2])
                self.items[name] = profile
            if self.active not in self.items:
                raise ValueError
        except (ValueError, OSError, KeyError, TypeError, AttributeError, HTTPException):
            self.active = "deepseek"
            self.stored = {}
            self.items = {"deepseek":Profile(provider="deepseek",base_url="https://api.deepseek.com",model="deepseek-v4-flash")}
            self.warning = "当前用户无法读取已保存配置，请重新设置模型。"

    def public(self):
        return {"active":self.active, "warning":self.warning, "profiles":{
            k:dict(p.model_dump(exclude={"api_key"}),has_key=bool(p.api_key.get_secret_value()))
            for k,p in self.items.items()}}

    def resolve(self, p):
        normalize(p)
        old = self.items.get(p.provider)
        key = p.api_key.get_secret_value().strip()
        if not key and old and old.base_url == p.base_url:
            key = old.api_key.get_secret_value()
        if not key and p.provider != "ollama":
            raise HTTPException(422,"请为该服务地址输入 API Key。更换厂商或地址后不会沿用其他密钥。")
        if len(key)>2048 or (key and (not key.isascii() or not key.isprintable() or " " in key)):
            raise HTTPException(422,"请检查 API Key 格式。")
        return p.model_copy(update={"api_key":SecretStr(key)})

    def client(self,p):
        return DeepSeekProvider(self.settings,profile=p)

    def save(self, p):
        config = p.model_dump(exclude={"api_key"})
        token = ""
        try:
            if p.api_key.get_secret_value():
                payload = json.dumps([p.provider,p.base_url,p.api_key.get_secret_value()]).encode()
                token = base64.b64encode(crypt(payload)).decode()
            saved = dict(self.stored)
            saved[p.provider] = {"config":config,"token":token}
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps({"active":p.provider,"profiles":saved},ensure_ascii=False),encoding="utf8")
            os.replace(temp,self.path)
        except OSError:
            raise HTTPException(500,"无法保存本机模型配置，请检查 Windows 用户权限。") from None
        self.active,self.stored,self.warning = p.provider,saved,""
        self.items[p.provider] = p


@router.get("")
async def current(request:Request):
    return request.app.state.profiles.public()


def activate(request, p):
    state = request.app.state
    if state.chat.active:
        raise HTTPException(409,"请等待当前对话结束后再切换模型。")
    try:
        client=state.profiles.client(p)
    except Exception:
        raise HTTPException(422,"无法初始化模型，请检查配置。") from None
    state.profiles.save(p)
    # The compiled graph holds the original provider object.
    state.provider.model, state.provider.ready = client.model, client.ready
    return state.profiles.public()


@router.put("")
async def update(request:Request, profile:Profile):
    return activate(request,request.app.state.profiles.resolve(profile))


@router.delete("")
async def clear(request:Request):
    manager=request.app.state.profiles
    p=manager.items[manager.active]
    return activate(request,p.model_copy(update={"api_key":SecretStr("")}))


@router.post("/test")
async def probe(request:Request,profile:Profile):
    manager=request.app.state.profiles
    p=manager.resolve(profile)
    try:
        with tracing_context(enabled=False):
            model=manager.client(p).model
            reply=await asyncio.wait_for(model.bind(max_tokens=32).ainvoke("Reply only with OK."),20)
        if not reply.content:
            raise HTTPException(502,"服务已响应但没有文本，请检查模型名称或推理设置。")
    except HTTPException:
        raise
    except Exception as exc:
        code=getattr(exc,"status_code",None)
        msg={401:"密钥无效",403:"无访问权限",404:"地址或模型不存在",429:"额度不足或请求过于频繁"}.get(code)
        raise HTTPException(502,msg or "连接测试失败，请检查网络、API 地址和模型名称。") from None
    return {"ok":True,"message":"模型已返回文本。完整导购还需要模型支持工具调用。"}

