import json
from fastapi import APIRouter,Request,HTTPException
from ..services.pricing import Rules,Action,observed_prices
from ..commerce import ProductEvidence
from ..repositories.tracking import now
router=APIRouter(tags=["tracking"])

def store(request):
    return request.app.state.tracking.store

@router.get("/settings/desktop")
async def config(request:Request):
    return store(request).rules()

@router.put("/settings/desktop")
async def configure(request:Request,rules:Rules):
    store(request).settings(rules)
    return rules

@router.get("/watches")
async def watches(request:Request):
    return store(request).list(True)

@router.post("/watch-actions")
async def preview(request:Request,a:Action):
    return store(request).preview(a)

@router.post("/watch-actions/{key}/confirm")
async def confirm(request:Request,key:str):
    return store(request).decide(key)

@router.post("/watch-actions/{key}/cancel")
async def cancel(request:Request,key:str):
    return store(request).decide(key,True)

@router.get("/watches/{wid}")
async def watch(request:Request,wid:str):
    w=next((x for x in store(request).list(True) if x['id']==wid),None)
    if not w:
        raise HTTPException(404,"任务不存在")
    w['versions']=[dict(r,spec=json.loads(r['spec'])) for r in store(request).rows("select * from watch_versions where wid=? order by v desc",wid)]
    return w

@router.post("/watches/{wid}/run",status_code=202)
async def run(request:Request,wid:str):
    w=await watch(request,wid)
    if w["state"]!="active":
        raise HTTPException(409,"请先恢复任务")
    return {"run_id":store(request).enqueue(w,True)}

@router.get("/watches/{wid}/runs")
@router.get("/watches/{wid}/prices")
async def history(request:Request,wid:str,version:int=0,days:int=0):
    rows=store(request).rows("select * from watch_runs where wid=? and (?=0 or v=?) and ts>=? order by ts desc,rowid desc",wid,version,version,now()-days*86400 if days else 0)
    for row in rows:
        row["report"]=json.loads(row["report"])
    legacy={r["id"]:[] for r in rows if "observed" not in r["report"]}
    ids=list(legacy)
    for start in range(0,len(ids),400):
        batch=ids[start:start+400]
        query="select run,data from quotes where run in ("+",".join("?" for _ in batch)+")"
        for q in store(request).rows(query,*batch):
            legacy[q["run"]].append(json.loads(q["data"]))
    for row in rows:
        if row["id"] in legacy:
            row["report"]["observed"]=observed_prices(legacy[row["id"]])
    return rows

@router.get("/quotes")
async def quotes(request:Request,run:str="",sku:str=""):
    return [dict(r,data=json.loads(r['data'])) for r in store(request).rows(
        "select * from quotes where run=? or sku=? order by ts desc limit 200",run,sku)]

@router.get("/quotes/{key}")
async def quote(request:Request,key:str):
    rows=store(request).rows("select data from quotes where id=?",key)
    if not rows:
        raise HTTPException(404,"报价不存在")
    return json.loads(rows[0]["data"])

@router.get("/notifications")
async def notifications(request:Request):
    return store(request).rows("select * from notifications order by ts desc limit 300")

@router.patch("/notifications/{key}")
async def read(request:Request,key:str):
    db=store(request).db
    with db:
        db.execute("update notifications set seen=1 where id=?",(key,))
    return {"seen":True}

@router.get("/favorites")
async def favorites(request:Request):
    return store(request).rows("select * from favorites order by rowid desc")

@router.put("/favorites/{platform}/{sku}")
async def star(platform: str, request:Request,sku:str,item:ProductEvidence,folder:str="默认"):
    if platform not in ("pdd","jd") or (platform=="pdd")!=sku.startswith("pdd_"):
        raise HTTPException(422,"平台与商品编号不匹配")
    if item.sku!=sku:
        raise HTTPException(422,"SKU 不一致")
    s=store(request)
    with s.db:
        s.db.execute("insert or replace into favorites values(?,?,?)",(sku,item.title,folder[:30]))
        if item.detail_verified:
            s.quote(item)
    return {"saved":True}

@router.patch("/favorites/{platform}/{sku}")
async def move_favorite(platform: str, request: Request, sku: str, folder: str):
    if platform not in ("pdd","jd") or (platform=="pdd")!=sku.startswith("pdd_"):
        raise HTTPException(422,"平台与商品编号不匹配")
    folder = folder.strip()
    if not folder or len(folder) > 30:
        raise HTTPException(422, "分组名称需为 1 至 30 个字符")
    db = store(request).db
    with db:
        changed = db.execute("update favorites set folder=? where sku=?", (folder, sku))
        if not changed.rowcount:
            raise HTTPException(404, "商品已取消收藏")
    return {"folder": folder}


@router.delete("/favorites/{platform}/{sku}")
async def unstar(platform: str, request:Request,sku:str):
    if platform not in ("pdd","jd") or (platform=="pdd")!=sku.startswith("pdd_"):
        raise HTTPException(422,"平台与商品编号不匹配")
    db=store(request).db
    with db:
        db.execute("delete from favorites where sku=?",(sku,))
    return {"saved":False}


@router.delete("/watches/{wid}/archive")
async def purge(request:Request,wid:str):
    w=await watch(request,wid)
    s=store(request)
    if w["state"]!="deleted" or s.rows("select 1 from watch_runs where wid=? and status='running'",wid):
        raise HTTPException(409,"请先删除任务并等待当前采集结束")
    with s.db:
        s.db.execute("delete from quotes where run in (select id from watch_runs where wid=?)",(wid,))
        for table in ("watch_runs","notifications","watch_versions"):
            s.db.execute(f"delete from {table} where wid=?",(wid,))
        s.db.execute("delete from watches where id=?",(wid,))
    return {"deleted":True}
