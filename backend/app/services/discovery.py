"""Shared interactive and scheduled price discovery."""
import asyncio, re, time
from urllib.parse import urlsplit
import httpx
from bs4 import BeautifulSoup
from ..commerce import CommerceResult, Specification
from ..shopping import select, hard_limit
from .pricing import assess, winners, canon

# Only verified manufacturer hosts. Search results are hints, never evidence.
BRANDS = {"samsung.com":"三星|samsung","kingston.com":"金士顿|kingston",
 "crucial.com":"英睿达|crucial","wd.com":"西部数据|western digital",
 "sandisk.com":"闪迪|sandisk","lexar.com":"雷克沙|lexar","lenovo.com":"联想|lenovo",
 "mi.com":"小米|redmi","huawei.com":"华为|huawei","apple.com":"苹果|apple",
 "asus.com":"华硕|asus","dell.com":"戴尔|dell","hp.com":"惠普|hp",
 "kioxia.com":"铠侠|kioxia","seagate.com":"希捷|seagate","solidigm.com":"solidigm|索利达"}

async def lookup(p, missing):
    domain=next((d for d,n in BRANDS.items() if re.search(n,p.title,re.I)),None)
    model=next((s.value.strip() for s in p.specifications if s.name in ("商品型号","型号","产品型号")
                and re.fullmatch(r"(?=.*\d)[a-zA-Z0-9./_-]{5,45}",s.value.strip())),None)
    if not domain or not model:
        return
    async with httpx.AsyncClient(timeout=4,follow_redirects=False,trust_env=False) as client:
        res=await client.get("https://www.bing.com/search",params={"q":f'site:{domain} "{model}"',"format":"rss"})
        urls=re.findall(r"<link>(https://[^<]+)</link>",res.text)[:6]
        for url in urls:
            host=urlsplit(url).hostname or ""
            if host!=domain and not host.endswith("."+domain):
                continue
            async with client.stream('GET',url) as resp:
                if resp.status_code!=200 or 'text/html' not in resp.headers.get('content-type',''):
                    continue
                data=bytearray()
                async for chunk in resp.aiter_bytes():
                    data.extend(chunk)
                    if len(data)>2000000:
                        break
            soup=BeautifulSoup(bytes(data),"html.parser")
            for node in soup.select("tr,li,article,p"):
                text=node.get_text(" ",strip=True)
                if len(text)>350 or not re.search(r'(?<![\w-])'+re.escape(model)+r'(?![\w-])',text,re.I):
                    continue
                for term in missing:
                    if term in ("全新","自营","京东自营","全新未拆封") or canon(term) not in canon(text):
                        continue
                    p.official.append(dict(url=url,excerpt=text,model=model,term=term,at=p.observed_at))
                    p.specifications.append(Specification(name="厂商原文",value=text))
                if p.official:
                    return

async def rate(p, terms, rules):
    p.rating=assess(p,terms,rules)
    missing=[k for k,v in p.rating["checks"].items() if v=="未知" and k not in ("全新","自营","京东自营")]
    if missing and "冲突" not in p.rating["checks"].values():
        try:
            await asyncio.wait_for(lookup(p,missing),6)
        except (TimeoutError,httpx.HTTPError,ValueError):
            pass
        p.rating=assess(p,terms,rules)

async def discover(commerce,watch,rules,prefs,phase=lambda _:None,background=True,requirements=None):
    seen=set()
    products=[]
    cached=False
    pages=0
    reason="达到检索上限"
    status="ok"
    deadline=time.monotonic()+(480 if background else 105)
    bridge=hasattr(commerce,"budget")
    paged=getattr(commerce,"paging",False)
    terms=watch.hard
    opts=prefs.model_copy(update={"candidates":12,"priority":"price"})
    for page in range(1,rules.pages+1):
        if watch.sku:
            ids=[watch.sku]
        else:
            phase(f"京东 · 正在查找第 {page} 批候选")
            batch=await (commerce.call("search",query=watch.query,limit=12,page=page,ascending=True,
                                        background=background) if paged else
                         commerce.call("search",query=watch.query,limit=12,background=background)
                         if bridge else commerce.search(watch.query,12))
            cached |= bool(batch.report.get("cached"))
            pages+=1
            if batch.status!="ok":
                reason=batch.message or "没有更多候选"
                status=batch.status if batch.status!="empty" or not products else "ok"
                break
            ids=[p.sku for p in select(batch.products,opts,requirements or {}) if p.sku not in seen]
        if not ids:
            reason="未发现新候选"
            break
        if paged and not watch.sku and page < rules.pages:
            # Spread the detail budget across pages, even for 12-result responses.
            ids=ids[:max(1,(rules.details-len(seen)+1)//2)]
        for sku in ids:
            if len(seen)>=rules.details or time.monotonic()>deadline:
                break
            seen.add(sku)
            phase(f"核实 {len(seen)} · SKU {sku}")
            result=await (commerce.call("detail",sku=sku,background=background) if paged or bridge else commerce.detail(sku))
            cached |= bool(result.report.get("cached"))
            if result.status!="ok":
                status,reason=result.status,result.message
                break
            if len(result.products)!=1 or result.products[0].sku!=sku:
                status,reason="error","商品编号不一致"
                break
            p=result.products[0]
            if not watch.sku and not select([p],opts,requirements or {}):
                continue
            await rate(p,terms,rules)
            cap=hard_limit(requirements or {})
            if cap is not None:
                p.rating['offers']=[o for o in p.rating['offers'] if o['total'] and o['total']<=cap*100]
            products.append(p)
            await asyncio.sleep(0)
        if status!="ok" or len(seen)>=rules.details or time.monotonic()>deadline:
            break
        if watch.sku or not paged:
            reason="指定商品" if watch.sku else "当前扩展仅支持首批"
            break
        if len([p for p in products if p.rating["track"]])>=3 and winners(products,rules).get("normal"):
            reason="已核实多款有效候选"
            break
    best=winners(products,rules)
    if status not in ("ok","empty"):
        best={}
    verified=sum(p.rating["valid"] for p in products)
    if not watch.sku and not seen and status=="ok":
        status="empty"
    report=dict(cached=cached,pages=pages,checked=len(seen),verified=verified,reason=reason,best=best)
    msg=f"京东本轮尝试 {len(seen)} 件，取得 {len(products)} 件详情，硬条件通过 {verified} 件。{reason.rstrip('。')}。"
    for kind,label in [('normal','普通'),('conditional','条件')]:
        if kind in best:
            w=best[kind]
            msg+=f" {label}最低到手 ¥{w['total']/100:.2f} · {w['shop']} {w['condition']}"
    if not best.get("normal") and not best.get("conditional"):
        msg+=" 无可核实到手价，参考报价不参与正式比价。"
    if cached:
        msg+=" 本轮含缓存结果，不作为新的历史采样。"
    return CommerceResult(status=status,products=products,query=watch.query,report=report,message=msg)

