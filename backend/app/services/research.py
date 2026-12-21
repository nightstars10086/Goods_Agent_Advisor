"""Plan a query, shortlist relevant SKUs, then verify them before recommending."""
import re
from ..reputation import attach
from ..commerce import CommerceResult
from ..shopping import annotate, select, reference, hard_limit


class ResearchService:
    def __init__(self, commerce, tracing, preferences):
        self.commerce, self.tracing, self.preferences = commerce, tracing, preferences

    async def run(self, provider, messages, requirements, catalog, writer):
        catalog = dict(list((catalog or {}).items())[-18:])
        prefs = await self.preferences.get()
        latest = next((str(m.content) for m in reversed(messages) if m.type == "human"), "")
        explicit = set(re.findall(r"item\.jd\.com/(\d{5,20})", latest))
        platforms=set(prefs.platforms)
        pdd_ids=set(re.findall(r"pdd_[A-Za-z0-9_-]{1,256}",latest)) & set(catalog)
        wants_pdd=bool(pdd_ids or re.search(r"拼多多|多多进宝|PDD|yangkeduo\.com|pinduoduo\.com",latest,re.I))
        wants_jd=bool(explicit or "京东" in latest)
        if wants_pdd!=wants_jd:
            platforms &= {"pdd" if wants_pdd else "jd"}
        if re.search(r"(?:不要|别|不用|不查|排除)(?:查|搜|用)?京东",latest):
            platforms.discard("jd")
        if re.search(r"(?:不要|别|不用|不查|排除)(?:查|搜|用)?拼多多",latest):
            platforms.discard("pdd")
        jd="jd" in platforms and self.commerce.ready
        pdd="pdd" in platforms and hasattr(self,"pdd") and self.pdd.ready
        options = prefs.model_dump()
        options["platforms"]=sorted(platforms)
        snapshot = None
        clarification = ""

        def finish():
            return {"commerce": snapshot.model_dump() if snapshot else None,
                    "evidence_catalog": dict(list(catalog.items())[-18:]),
                    "shopping_context": {"settings": options, "connected": jd or pdd, "clarification": clarification}}

        def publish():
            snapshot.preferences = options
            for item in snapshot.products:
                item.assessment = annotate(item, prefs, requirements)
                catalog.pop(item.sku, None)
                catalog[item.sku] = item.model_dump()
            writer({"event": "commerce", "data": snapshot.model_dump()})

        def phase(text):
            writer({"event": "status", "data": {"message": text}})

        if not prefs.platforms or not hasattr(provider, "plan_research"):
            return finish()
        if re.search(r"(?:不要|不必|不用|无需|别|禁止|不再|暂不)(?:再|去|重新|上)?(?:联网|搜|查询|查价|检索|查京东)", latest):
            return finish()
        if prefs.trigger == "explicit" and not (explicit or re.search(
                r"搜|查|检索|刷新|核对|找一找|联网|比价|看一下京东|京东看看", latest)):
            return finish()

        if not jd and not pdd:
            if wants_pdd:
                snapshot=CommerceResult(status="unavailable",message="请在「检索平台」配置并启用拼多多。",report={"platform":"pdd"})
                publish()
            return finish()
        feedback = [{"settings": options}]
        phase("正在判断需求是否足够选购")
        try:
            decision = await provider.plan_research(messages, requirements, list(catalog.values()), feedback)
        except Exception:
            snapshot = CommerceResult(status="error", message="无法判断本轮检索需求，尚未取得新证据。")
            publish()
            return finish()

        if pdd_ids and pdd:
            decision=decision.model_copy(update={"action":"detail","skus":sorted(pdd_ids)[:4]})
        if not (explicit or pdd_ids) and (decision.action=="clarify" or
                decision.action in ("search","detail") and decision.readiness not in ("skip","exact")
                and (decision.readiness=="missing" or decision.missing or decision.question.strip())):
            clarification=decision.question.strip()
            if not clarification and decision.missing:
                clarification="可以补充一下"+"和".join(decision.missing[:2])+"吗？"
            if not clarification:
                clarification="你主要打算在什么场景下使用？预算大概是多少？"
            return finish()
        if decision.action in ("answer", "clarify"):
            return finish()
        if explicit and decision.action == "search" and decision.query.strip() in explicit:
            decision = decision.model_copy(update={"action":"detail","skus":[decision.query.strip()]})
        from .pricing import Watch,Rules
        from .discovery import discover,rate
        store=self.tracking.store if hasattr(self,"tracking") else None
        rules=store.rules() if store else Rules()
        if pdd and decision.action=="search" and decision.query.strip():
            from .pdd import collect_pdd
            query=decision.query.strip()
            if len(query)>120:
                return finish()
            phase("正在查询多多进宝")
            with self.tracing.span("pdd_discovery",{"query":query}) as span:
                watch=Watch(name="拼多多即时查询",platform="pdd",query=query,hard=decision.hard or [query])
                snapshot=await collect_pdd(self.pdd,watch,rules,prefs,fresh=bool(re.search("重新|再查|再搜|重试|刷新|再.*查一次",latest)),
                    broader=decision.broader_query,phase=phase,
                    requirements=requirements,ascending=bool(re.search("最低|最便宜|比价|底价",latest) or prefs.priority=="price"))
                span.end(outputs=snapshot.report)
            if store and not snapshot.report.get("cached"):
                store.save_selected(snapshot.products)
            if jd:
                with self.tracing.span("jd_discovery",{"query":query}) as span:
                    other=await discover(self.commerce,watch.model_copy(update={"platform":"jd"}),rules,prefs,phase,False,requirements)
                    span.end(outputs=other.report)
                if store and not other.report.get("cached"):
                    store.save_selected(other.products)
                snapshot.report.update(platform="mixed",jd=other.report,jd_status=other.status,pdd_status=snapshot.status)
                snapshot.products.extend(other.products)
                snapshot.message+=" "+other.message
                if other.products and other.status=="ok":
                    snapshot.status="ok"
            publish()
            return finish()
        if decision.action=="search" and decision.query and (re.search("最低|最便宜|比价|底价",latest) or prefs.priority=="price" and decision.hard):
            watch=Watch(name="即时查询",query=decision.query,hard=decision.hard or [decision.query])
            with self.tracing.span("dynamic_discovery",{"query":decision.query}) as span:
                snapshot=await discover(self.commerce,watch,rules,prefs,phase,False,requirements)
                span.end(outputs=snapshot.report)
            if store and not snapshot.report.get("cached"):
                store.save_selected(snapshot.products)
            snapshot.preferences=options
            for p in snapshot.products:
                catalog[p.sku]=p.model_dump()
            writer({"event":"commerce","data":snapshot.model_dump()})
            return finish()
        if decision.action == "search":
            query = decision.query.strip()
            if not query:
                return finish()
            phase("正在京东搜索：" + query)
            # Read extra rows only when local filtering or sorting needs a wider pool.
            limit = 12 if prefs.shop != "any" or prefs.exclude or prefs.priority == "price" else prefs.candidates
            with self.tracing.span("jd_search_products", {"query": query, "limit": limit}) as span:
                snapshot = await self.commerce.search(query, limit)
                span.end(outputs=snapshot.model_dump())
            if snapshot.status == "ok":
                snapshot.products = select(snapshot.products, prefs, requirements)
                if not snapshot.products:
                    snapshot.status = "empty"
                    snapshot.message = "本批结果均被店铺或排除词设置过滤，可放宽筛选。"
            publish()
            if snapshot.status != "ok":
                return finish()
            current = {p.sku: p for p in snapshot.products}
            phase("正在按用途、配置和预算筛选候选")
            feedback.append({"operation": "search", "hard":decision.hard, "query": query, "candidate_skus": list(current)})
            try:
                shortlist = await provider.plan_research(
                    messages, requirements, [p.model_dump() for p in current.values()], feedback)
                wanted = shortlist.skus if shortlist.action == "detail" else []
            except Exception:
                # Preserve search evidence even when the reranker is unavailable.
                wanted = list(current)
            wanted = list(dict.fromkeys(k for k in wanted if k in current))
            if not wanted:
                snapshot.message = "本批仅有搜索线索，没有筛出可进一步核对的匹配款。"
                publish()
                return finish()
            if prefs.priority == "price" or prefs.shop == "prefer":
                wanted = [k for k in current if k in wanted]
        else:
            wanted = list(dict.fromkeys(k for k in decision.skus if k in catalog or k in explicit))
            current = {}

        wanted=[s for s in wanted if (pdd if s.startswith("pdd_") else jd)]
        targets = wanted[:min(prefs.details, rules.details)]
        cached = bool(snapshot and snapshot.report.get("cached"))
        for index, sku in enumerate(targets, 1):
            phase(f"正在核对商品 {index}/{len(targets)} · 价格条件与规格")
            is_pdd=sku.startswith("pdd_")
            with self.tracing.span("pdd_product_detail" if is_pdd else "jd_product_detail", {"sku": sku}) as span:
                result = await (self.pdd if is_pdd else self.commerce).detail(sku)
                span.end(outputs=result.model_dump())
            if result.status == "ok" and (len(result.products) != 1 or result.products[0].sku != sku):
                result = CommerceResult(status="error", message="详情编号不匹配，已停止本轮核对。")
            if result.status == "ok":
                detail = result.products[0]
                if sku in current:
                    combined = {**current[sku].reputation, **detail.reputation}
                    if current[sku].shop != detail.shop and not detail.reputation.get("shop_score"):
                        combined.pop("shop_score", None)
                    merged = {}
                    attach(merged, combined)
                    detail = detail.model_copy(update=merged)
                if is_pdd:
                    from .pricing import assess
                    detail.rating=assess(detail,decision.hard,rules)
                else:
                    await rate(detail,decision.hard,rules)
                if store and not result.report.get("cached"):
                    store.save_selected([detail])
                current[sku] = detail
            cached = cached or bool(result.report.get("cached"))
            snapshot = CommerceResult(status=result.status, message=result.message + (" 本轮含缓存结果。" if cached else ""),
                                      report={**result.report, "cached": cached},
                                      query=snapshot.query if snapshot else None,
                                      observed_at=result.observed_at,
                                      products=list(current.values()))
            cap = hard_limit(requirements)

            def order(item):
                price = reference(item, prefs)
                over = cap is not None and price is not None and price > cap
                return (not item.detail_verified, over, price is None,
                        price if prefs.priority == "price" else 0,
                        targets.index(item.sku) if item.sku in targets else len(targets))

            snapshot.products.sort(key=order)
            publish()
            if result.status != "ok":
                break
        return finish()
