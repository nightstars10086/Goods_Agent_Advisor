"""Read-only DuoDuoKe gateway. All product identifiers use the pdd_ namespace."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import re
import time
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from ..commerce import CommerceResult, ProductEvidence
from .pricing import assess, cents, check, canon

GATEWAY = "https://gw-api.pinduoduo.com/api/router"
SIGN = re.compile(r"[A-Za-z0-9_-]{1,256}")


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, str_strip_whitespace=True)
    client_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    secret: SecretStr = SecretStr("")
    pid: str = Field(default="", pattern=r"^([0-9]+_[0-9]+)?$", max_length=80)
    sort: int = Field(default=0)
    with_coupon: bool = False
    sku_info: bool = False
    interval: int = Field(default=5, ge=2, le=120)
    ttl: int = Field(default=300, ge=0, le=1800)


def signed(config, method, args):
    api = "pdd.ddk.member.authority.query" if method == "authority" else "pdd.ddk.goods."+method
    data = dict(type=api, client_id=config.client_id,
                timestamp=str(int(time.time())), data_type="JSON")
    if config.pid:
        data["p_id" if method == "promotion.url.generate" else "pid"] = config.pid
    for k, v in args.items():
        data[k] = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    key = config.secret.get_secret_value()
    raw = key + "".join(k + data[k] for k in sorted(data)) + key
    data["sign"] = hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest().upper()
    return data


def parse(row, detail, stamp):
    sign, name = row.get("goods_sign"), row.get("goods_name")
    if not isinstance(sign, str) or not SIGN.fullmatch(sign) or not isinstance(name,str) or not name.strip():
        return None
    prices = []
    for key, label, condition in (("min_normal_price","单买起价",None),("min_group_price","拼团起价","需成团")):
        n = row.get(key)
        if type(n) is int and 0 < n <= 10**11:
            prices.append(dict(amount=f"{n//100}.{n%100:02}",label=label,condition=condition,source_field=key))
    specs = []
    for key,label in (("sales_tip","销量"),("desc_txt","描述分"),("lgst_txt","物流分"),("serv_txt","服务分")):
        if row.get(key):
            specs.append(dict(name=label,value=str(row[key])[:60]))
    if row.get('has_coupon') and type(row.get("coupon_discount")) is int:
        specs.append(dict(name="优惠券",value=f"面额 ¥{row['coupon_discount']/100:.2f}，使用条件以平台为准"))
    # Specs from separate variants must never be combined for matching.
    for variant in (row.get("sku_list") or [])[:30]:
        values = " / ".join(str(x["spec_value"]) for x in variant.get("spec_list") or [] if x.get("spec_value"))
        price = variant.get("min_group_price")
        if values and type(price) is int and price > 0:
            specs.append(dict(name="可选规格",value=f"{values[:120]} · 拼团 ¥{price/100:.2f}"))
    gid = str(row.get("goods_id") or "")
    url = "https://mobile.yangkeduo.com/goods.html?goods_id="+gid if re.fullmatch(r"[0-9]{1,22}",gid) else ""
    return ProductEvidence(sku="pdd_"+sign, title=name[:300], shop=str(row.get("mall_name") or "")[:128],
        url=url, observed_at=stamp, prices=prices, source="pdd_ddk", specifications=specs,
        detail_verified=detail, reputation_status="平台分项见商品资料",quality_status="起价对应最低价规格")


def failure(message):
    return CommerceResult(status="error",message=message,report={"platform":"pdd"})


class Pdd:
    def __init__(self, directory, crypt):
        self.path = directory / "pdd-profile.bin"
        self.crypt = crypt
        self.config = None
        self.lock = asyncio.Lock()
        self.next_call = 0
        self.cache = {}
        self.transport = None
        self.warning = ""
        if self.path.exists():
            try:
                self.config = Credentials.model_validate_json(crypt(self.path.read_bytes(), True))
            except (ValueError,OSError):
                self.warning = "无法读取拼多多配置，请重新保存。"

    @property
    def ready(self):
        return self.config is not None

    def public(self):
        data = self.config.model_dump(exclude={"secret"}) if self.ready else {}
        return dict(**data, has_secret=self.ready, warning=self.warning)

    async def request(self, method, *, config=None, fresh=False, **args):
        async with self.lock:
            cfg = config or self.config
            if not cfg:
                return failure("请在检索平台配置多多进宝。")
            if method == "promotion.url.generate" and not cfg.pid:
                return failure("请先在检索平台填写拼多多推广位 PID。")
            key = (method, json.dumps(args, sort_keys=True))
            now = time.monotonic()
            if config is None and not fresh and key in self.cache:
                ts, value = self.cache[key]
                if now-ts < cfg.ttl:
                    cached = value.model_copy(deep=True)
                    cached.report["cached"] = True
                    cached.message += " 已复用近期查询。"
                    return cached
            if self.next_call-now > cfg.interval+1:
                return failure("多多进宝暂时限流，请稍后重试。")
            await asyncio.sleep(max(0,self.next_call-now))
            self.next_call = time.monotonic()+cfg.interval
            try:
                async with httpx.AsyncClient(timeout=12, transport=self.transport, follow_redirects=False) as client:
                    r = await client.post(GATEWAY, data=signed(cfg,method,args))
                if r.status_code in (403,429):
                    self.next_call = time.monotonic()+600
                    return failure("拼多多限制访问，已暂停请求 10 分钟。")
                r.raise_for_status()
                data = r.json()
                if "error_response" in data:
                    err = data["error_response"]
                    code = str(err.get("sub_code") or err.get("error_code") or "")
                    code = code if code.isdigit() and len(code)<=10 else "未知"
                    if code in ("70036",):
                        self.next_call=time.monotonic()+600
                    hint = {"60001":"请使用已授权备案的 PID 或对应的自定义参数",
                            "20001":"请检查多多进宝账号与应用 ID 的绑定",
                            "20004":"签名验证失败，请核对同一应用的 ID 和密钥","20031":"请检查接口权限","70036":"请检查调用额度",
                            "3000000":"请检查查询参数",
                            "10016":"应用已下线或 Client ID 不正确，请勿填写推广位 PID"}.get(code,"请检查签名、权限与账号状态")
                    main = str(err.get("error_code", ""))
                    label = f"{main} / {code}" if main.isdigit() and len(main)<=10 and main!=code else code
                    rid = str(err.get("request_id", ""))
                    suffix = f" 请求编号 {rid}" if config and re.fullmatch(r"[0-9]{10,24}",rid) else ""
                    return failure(f"多多进宝 {label} · {hint}。{suffix}")
                if method == "promotion.url.generate":
                    rows = data["goods_promotion_url_generate_response"]["goods_promotion_url_list"]
                    if not isinstance(rows, list) or len(rows) != 1:
                        return failure("拼多多未返回该商品的链接。")
                    row = rows[0]
                    for field in ("url", "mobile_url", "short_url", "mobile_short_url"):
                        url = row.get(field)
                        if not isinstance(url, str) or not url.startswith("https://"):
                            continue
                        host = urlsplit(url).netloc.lower()
                        if re.fullmatch(r"(?:[a-z0-9-]+\.)*(?:yangkeduo|pinduoduo)\.com", host):
                            return CommerceResult(status="ok", report={"url":url})
                    return failure("拼多多未返回有效的商品链接。")
                if method == "authority":
                    bound = str(data["authority_query_response"]["bind"])
                    if bound not in ("0","1"):
                        raise ValueError
                    return CommerceResult(status="ok", report={"platform":"pdd","bound":bound=="1"},
                        message="推广位已备案。" if bound=="1" else "推广位尚未备案，请先完成推手授权。")
                detail = method=="detail"
                payload = data["goods_"+method+"_response"]
                rows = payload["goods_details" if detail else "goods_list"]
                if not isinstance(rows,list):
                    raise ValueError
                stamp = datetime.now(timezone.utc).isoformat()
                items = {}
                for row in rows[:args.get("page_size",1)]:
                    p = parse(row,detail,stamp)
                    if p and (not detail or p.sku=="pdd_"+args["goods_sign"]):
                        items[p.sku]=p
                if rows and not items:
                    raise ValueError
                result = CommerceResult(status="ok" if items else "empty",products=list(items.values()),
                    query=args.get("keyword"),observed_at=stamp,report={"platform":"pdd","returned":len(rows)},
                    message="拼多多商品起价，具体规格及运费待确认。" if items else "多多进宝暂无匹配商品。")
                if config is None and cfg.ttl and items:
                    if len(self.cache)>=64:
                        self.cache.pop(next(iter(self.cache)))
                    self.cache[key]=(time.monotonic(),result.model_copy(deep=True))
                return result
            except (httpx.HTTPError,TypeError,KeyError,ValueError,AttributeError):
                return failure("多多进宝请求失败或返回的商品标识不匹配。")

    async def search(self, query, limit, *, ascending=False, fresh=False, config=None):
        cfg=config or self.config
        result=await self.request("search",config=config,fresh=fresh,keyword=query,page=1,
            page_size=max(10,min(50,limit)),sort_type=3 if ascending else getattr(cfg,"sort",0),
            use_customized=False,with_coupon=getattr(cfg,"with_coupon",False))

        # The gateway requires at least 10 rows. Keep a full page in cache.
        return result.model_copy(update={"products":result.products[:limit]})

    async def detail(self,sku,*,fresh=False):
        if not sku.startswith("pdd_") or not SIGN.fullmatch(sku[4:]):
            return failure("拼多多商品标识无效。")
        params={"goods_sign":sku[4:]}
        if self.config and self.config.sku_info:
            params["need_sku_info"]=True
        return await self.request("detail",fresh=fresh,**params)


async def collect_pdd(client, watch, rules, prefs, *, fresh=True, requirements=None, ascending=True, broader="", phase=None):
    from ..shopping import select
    items=[]
    by_id={}
    attempts=[]
    summary="多多进宝推广商品 · "
    cached=False
    if watch.sku:
        ids=[watch.sku]
    else:
        criteria=" ".join([watch.query,*watch.hard])
        drive=bool(re.search(r"固态硬盘|SSD",criteria,re.I))
        size=re.search(r"(?<![\d.])\d+(?:\.\d+)?\s*[TG]B(?!W)",criteria,re.I)
        variants=[watch.query]
        if drive and size:
            variants.append(canon(size.group())+"硬盘")
        if broader.strip():
            variants.append(broader.strip())
        compact=re.sub(r"\s+","",watch.query)
        if compact:
            variants.append(compact)
        terms=list(watch.hard)
        if drive:
            if not any(canon(t)=="SSD" for t in terms):
                terms.append("SSD")
            if size and not any(canon(t)==canon(size.group()) for t in terms):
                terms.append(canon(size.group()))
        terms=list(dict.fromkeys(terms))
        opts=prefs.model_copy(update={"priority":"price"}) if ascending else prefs
        def rank(p):
            return -sum(check(t,p)=="符合" for t in terms)
        def eligible(p):
            title=canon(p.title)
            if drive and ("SSD" not in title or re.search("硬盘盒|硬盘包|散热片|硬盘架|转接卡|硬盘线|SSD盒",title)):
                return False
            if drive and re.search("内置|内接",criteria) and re.search("移动|外置|PSSD",title):
                return False
            return not any(check(t,p)=="冲突" for t in terms)
        ids=[]
        for q in list(dict.fromkeys(variants))[:3]:
            wider=bool(attempts)
            if wider and phase:
                phase("多多进宝换词检索："+q)
            batch=await client.search(q,50 if wider else prefs.candidates,
                ascending=ascending and not wider,fresh=fresh)
            if batch.status not in ("ok","empty"):
                return batch
            reused=bool(batch.report.get("cached"))
            cached |= reused
            count=batch.report.get("returned",len(batch.products))
            attempts.append(dict(query=q,returned=count,cached=reused))
            summary+="「"+q+"」"+str(count)+" 件"+("（缓存）" if reused else "")+"；"
            pool=[p for p in batch.products if eligible(p)]
            selected=select(pool,opts,requirements or {},relevance=rank)
            if selected:
                by_id={p.sku:p for p in selected}
                ids=list(by_id)[:min(rules.details,prefs.details)]
                break
        if not ids:
            reason="本批候选未通过条件筛选。" if any(a["returned"] for a in attempts) else "本轮没有返回商品。"
            return CommerceResult(status="empty",query=watch.query,observed_at=batch.observed_at,
                message=summary+reason+"范围仅限多多进宝，不代表拼多多商城无货。",
                report=dict(platform="pdd",attempts=attempts,cached=cached,checked=0))
    for sku in ids:
        detail=await client.detail(sku,fresh=fresh)
        if detail.status!="ok":
            return detail
        cached |= bool(detail.report.get("cached"))
        p=detail.products[0]
        # Only carry metadata across exact goods_sign matches. Prices come from detail.
        if not p.url and sku in by_id and by_id[sku].url:
            p=p.model_copy(update={"url":by_id[sku].url})
        if not p.shop and sku in by_id and by_id[sku].shop:
            p=p.model_copy(update={"shop":by_id[sku].shop})
        if not watch.sku and not eligible(p):
            continue
        p.rating=assess(p,watch.hard if watch.sku else terms,rules)
        items.append(p)
    refs={}
    for p in items:
        if not p.rating["valid"] or (not watch.sku and not p.rating["track"]):
            continue
        for price in p.prices:
            key="single" if price.source_field=="min_normal_price" else "group"
            total=cents(price.amount)
            if key not in refs or total<refs[key]["total"]:
                refs[key]=dict(total=total,shop=p.shop,sku=p.sku,title=p.title,at=p.observed_at,condition=price.condition)
    return CommerceResult(status="ok" if items else "empty",query=watch.query,products=items,
        report=dict(platform="pdd",reference=refs,cached=cached,attempts=attempts,checked=len(items)),
        message=summary+f"核对 {len(items)} 件。仅记录商品起价，未核实指定规格到手价。"+(" 含缓存。" if cached else ""))

