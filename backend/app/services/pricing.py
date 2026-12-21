"""Deterministic, SKU-specific checks. Unknown values never count as zero."""
import re
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator

class Rule(BaseModel):
    score: int = Field(ge=0, le=100)
    coverage: int = Field(ge=0, le=100)

class Rules(BaseModel):
    display: Rule = Rule(score=60, coverage=40)
    recommend: Rule = Rule(score=80, coverage=70)
    track: Rule = Rule(score=75, coverage=65)
    alert: Rule = Rule(score=85, coverage=80)
    show_low: bool = False
    eligible: list[str] = []
    auto_edge: bool = False
    toast: bool = True
    interval_seconds: int = Field(default=15, ge=10, le=60)
    max_per_ten_minutes: int = Field(default=6, ge=1, le=12)
    cache_seconds: int = Field(default=300, ge=0, le=900)
    pages: int = Field(default=1, ge=1, le=8)
    details: int = Field(default=2, ge=1, le=20)

class Watch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1,max_length=120)
    query: str = Field(default="",max_length=120)
    platform: Literal["jd","pdd"] = "jd"
    sku: str = Field(default="", pattern=r"^(\d{5,20}|pdd_[A-Za-z0-9_-]{1,256})?$")
    hard: list[str] = Field(default_factory=list,max_length=24)
    hours: int = Field(default=6,ge=1,le=720)
    target: int = Field(default=0,ge=0,le=10**11,description="分，0 关闭提醒")
    inclusive: bool = True
    eligible: list[str] | None = None
    track: Rule | None = None
    alert: Rule | None = None
    @model_validator(mode="after")
    def valid(self):
        if self.sku and self.sku.startswith("pdd_") != (self.platform=="pdd"):
            raise ValueError("商品编号与平台不匹配")
        if self.platform=="pdd" and self.target:
            raise ValueError("拼多多仅记录商品起价，暂不支持到手价提醒")
        if not self.sku and (not self.query or not self.hard):
            raise ValueError("条件任务需填写搜索词和至少一个硬条件（含品类）")
        if any(not s.strip() or len(s)>100 for s in self.hard):
            raise ValueError("请拆分硬条件")
        return self

class Action(BaseModel):
    op: Literal["create","update","pause","resume","delete","list","clarify"]
    id: str = ""
    watch: Watch | None = None
    question: str = ""

def canon(s):
    return re.sub(r"\s+", "", s.upper()).replace("固态硬盘","SSD").replace("2T硬盘","2TB硬盘")

def check(term, p):
    k = canon(term)
    title = canon(p.title)
    values = [title]+[canon(s.name+" "+s.value) for s in p.specifications if p.source!="pdd_ddk"]
    if k in ("全新","全新未拆封"):
        if any(re.search("翻新|二手|拆机|准新|九成新|官换|非全新|已使用",s) for s in values):
            return "冲突"
        return "符合" if any(k in s and "全新升级" not in s for s in values) else "未知"
    if k in ("QLC","TLC","MLC","SLC"):
        if any("非"+k in s or "不含"+k in s for s in values):
            return "冲突"
        kinds = {t for s in values for t in re.findall("[QTMS]LC",s) if "缓存" not in s}
        if kinds != {k}:
            return "冲突" if kinds and k not in kinds else "未知"
    if k in ("自营","京东自营"):
        return "符合" if "京东自营" in p.shop else "未知"
    if re.fullmatch(r"\d+(?:\.\d+)?[TG]B",k):
        # Prefer the selected SKU's capacity, not other variants or endurance (TBW).
        sizes = {canon(s.value) for s in p.specifications
                 if s.name.strip() in ("容量","硬盘容量","存储容量","固态硬盘容量")
                 and re.fullmatch(r"\d+(?:\.\d+)?[TG]B",canon(s.value))}
        if not sizes:
            sizes={canon(x) for x in re.findall(r"(?<![\d.])\d+(?:\.\d+)?\s*[TG]B(?!W|/)",p.title.upper())}
        if len(sizes)!=1:
            return "未知"
        return "符合" if k in sizes else "冲突"
    if k in ("SSD","硬盘") and any(x in title for x in ("SSD盒","硬盘盒","硬盘包","硬盘架","转接卡","硬盘线")):
        return "冲突"
    return "符合" if any(k in s and "非"+k not in s and "不支持"+k not in s for s in values) else "未知"

def cents(s):
    if not re.fullmatch(r"\d{1,9}(\.\d{1,2})?",str(s)):
        return None
    return int(Decimal(str(s))*100)

def assess(p, terms, rules):
    checks = {k:check(k,p) for k in terms}
    rep = p.reputation
    weights = {"详情":25,"规格":25,"价格":15,"店铺":15,"好评率":10,"库存":5,"运费":5}
    points = {}
    if p.detail_verified:
        points["详情"]=100
    if checks:
        points["规格"]=100*list(checks.values()).count("符合")/len(checks)
    elif p.specifications and p.source!="pdd_ddk":
        points["规格"]=100
    if p.source=="pdd_ddk" and p.shop and any(v.name in ("描述分","服务分","物流分") for v in p.specifications):
        # Availability of merchant data does not imply a positive score.
        weights["店铺资料"]=5
        weights["店铺"]=10
        points["店铺资料"]=100
    if rep.get("rate"):
        points["好评率"]=float(rep["rate"].strip("%"))
    if rep.get("shop_score") and rep.get("scale") in (5,10):
        points["店铺"]=min(100,float(rep["shop_score"])*100/rep["scale"])
    if p.stock is not None:
        points["库存"]=100 if p.stock else 0
    if p.freight is not None:
        points["运费"]=100
    offers=[]
    for price in p.prices:
        amount=cents(price.amount)
        if not amount or price.source_field=="data.wareList.jdPrice":
            continue
        condition=price.condition or ""
        if price.source_field=="price.finalPrice.price" and not condition:
            condition="优惠资格待确认"
        if condition in ("无门槛券后价","无门槛优惠券后价"):
            condition=""
        points["价格"]=100
        offers.append(dict(base=amount, condition=condition, source=price.source_field,
                           total=None if p.freight is None else amount+p.freight))
    coverage=sum(weights[k] for k in points)
    score=round(sum(weights[k]*v for k,v in points.items())/coverage) if coverage else None
    def passes(r):
        return score is not None and score>=r.score and coverage>=r.coverage
    valid=p.detail_verified and all(v=="符合" for v in checks.values()) and p.stock is not False
    if p.source=="pdd_ddk":
        # No SKU-specific freight or stock. Reference prices never enter checkout winners.
        offers=[]
    return dict(show_low=rules.show_low,score=score, coverage=coverage, checks=checks, missing=list(weights.keys()-points.keys()),
                offers=offers, visible=passes(rules.display), valid=valid,
                recommend=valid and p.source!="pdd_ddk" and passes(rules.recommend), track=valid and passes(rules.track),
                alert=valid and p.source!="pdd_ddk" and passes(rules.alert), points=points)

def eligible(label, allowed):
    if not label:
        return True
    groups=[v for k,v in [('PLUS|会员','会员'),('国补|补贴','补贴'),('以旧换新|回收','以旧换新'),
                          ('券','优惠券'),('新人|新客','新人')] if re.search(k,label,re.I)]
    return bool(groups) and all(g in allowed for g in groups) and not re.search("待确认|满减|定金|分期|银行卡|限地区",label)

def winners(products, rules):
    out={}
    for p in products:
        a=p.rating
        if not a or p.stock is not True or not p.shop:
            continue
        for offer in a['offers']:
            amount=offer['total']
            if not amount or offer['condition']=="优惠资格待确认":
                continue
            keys=[]
            if a['track']:
                keys.append("conditional" if offer['condition'] else "normal")
            if a['alert'] and eligible(offer['condition'],rules.eligible):
                keys.append("alert")
            for key in keys:
                if key not in out or amount < out[key]['total']:
                    out[key]=dict(**offer,sku=p.sku,title=p.title,shop=p.shop,at=p.observed_at,
                                  score=a['score'],coverage=a['coverage'],freight=p.freight)
    return out

def observed_prices(products):
    """Minimum page quotes per kind. Never used to trigger a notification."""
    values={}
    for product in products:
        for price in product.get("prices") or []:
            amount=cents(price.get("amount"))
            if not amount or price.get("currency","CNY")!="CNY":
                continue
            source=price.get("source_field","")
            condition=price.get("condition") or ""
            if source=="min_normal_price":
                kind="single"
            elif source=="min_group_price":
                kind="group"
            elif source=="price.finalPrice.price" or condition and source!="data.wareList.jdPrice":
                kind="conditional"
            else:
                kind="normal"
            if amount>=values.get(kind,{}).get("total",float("inf")):
                continue
            values[kind]=dict(total=amount,sku=product.get("sku"),title=product.get("title"),
                shop=product.get("shop") or "",at=product.get("observed_at"),source=source,
                condition=condition or ("优惠条件未标注" if kind=="conditional" else ""))
    return values
