from fastapi import APIRouter, HTTPException, Request
from pydantic import SecretStr
from ..services.pdd import Credentials, SIGN
from ..commerce import SearchRequest, CommerceResult

router=APIRouter(tags=["pdd"])


def resolve(client, profile):
    raw=profile.secret.get_secret_value().strip()
    if not raw and client.ready and client.config.client_id==profile.client_id:
        raw=client.config.secret.get_secret_value()
    if not raw or len(raw)>512 or profile.sort not in (0,3,6,9):
        raise HTTPException(422,"请检查应用凭据和排序。")
    return profile.model_copy(update={"secret":SecretStr(raw)})


@router.get("/settings/pdd")
async def profile(request:Request):
    return request.app.state.pdd.public()


@router.put("/settings/pdd")
async def save_profile(request:Request,body:Credentials):
    client=request.app.state.pdd
    async with client.lock:
        cfg=resolve(client,body)
        plain=cfg.model_dump()
        plain["secret"]=cfg.secret.get_secret_value()
        try:
            import json
            tmp=client.path.with_suffix(".tmp")
            tmp.write_bytes(client.crypt(json.dumps(plain).encode()))
            tmp.replace(client.path)
        except OSError:
            raise HTTPException(503,"Windows 加密保存失败。") from None
        client.config=cfg
        client.warning=""
        client.cache.clear()
        return client.public()


@router.delete("/settings/pdd")
async def clear_profile(request:Request):
    client=request.app.state.pdd
    async with client.lock:
        client.path.unlink(missing_ok=True)
        client.config=None
        client.warning=""
        client.cache.clear()
        return client.public()


@router.post("/settings/pdd/test")
async def probe(request:Request,body:Credentials,check_binding:bool=False):
    client=request.app.state.pdd
    cfg=resolve(client,body)
    if check_binding:
        if not cfg.pid:
            raise HTTPException(422,"请填写推广位 PID。")
        status=await client.request("authority",config=cfg)
        if status.status!="ok":
            raise HTTPException(502,status.message)
        return {"message":status.message,"bound":status.report["bound"]}
    result=await client.search("纸巾",1,config=cfg)
    if result.status=="error":
        raise HTTPException(502,result.message)
    return {"message":"搜索成功，已验证商品数据。" if result.products else "接口已响应，未返回商品，请检查推广位与备案。"}


@router.post("/commerce/pdd/search",response_model=CommerceResult)
async def search(request:Request,body:SearchRequest):
    return await request.app.state.pdd.search(body.query.strip(),body.limit)


@router.post("/commerce/pdd/products/{sku}/link")
async def product_link(request: Request, sku: str):
    if not sku.startswith("pdd_") or not SIGN.fullmatch(sku[4:]):
        raise HTTPException(422, "拼多多商品编号无效。")
    result = await request.app.state.pdd.request(
        "promotion.url.generate", goods_sign_list=[sku[4:]], generate_short_url=False
    )
    if result.status != "ok":
        raise HTTPException(502, result.message)
    return {"url": result.report["url"]}


@router.get("/commerce/pdd/products/{sku}",response_model=CommerceResult)
async def detail(request:Request,sku:str):
    return await request.app.state.pdd.detail(sku)

