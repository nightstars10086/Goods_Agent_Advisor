import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from httpx import ASGITransport, AsyncClient
from backend.app.commerce import CommerceResult, ProductEvidence, PriceEvidence, ResearchDecision
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.schemas import RequirementPatch

def product(sku="100292045653", verified=False):
    return ProductEvidence(
        sku=sku, title="ThinkBook 14 测试商品", url=f"https://item.jd.com/{sku}.html",
        shop="测试店铺", observed_at="2026-12-11T12:00:00+00:00", detail_verified=verified,
        prices=[PriceEvidence(amount="5090.65", label="有条件展示价",
                              condition="国补领后价", source_field="price.finalPrice.price")])

class FakeCommerce:
    ready=True
    def __init__(self):
        self.calls=[]
        self.block=False
        self.active=0
    async def search(self, query, limit=6):
        self.calls.append(("search",query))
        if self.block:
            return CommerceResult(status="verification_required", message="请本人验证")
        return CommerceResult(status="ok", query=query, products=[product()])
    async def detail(self, sku):
        self.calls.append(("detail",sku))
        return CommerceResult(status="ok", products=[product(sku,True)])
    async def open_browser(self):
        return CommerceResult(status="ok",message="测试窗口")

class FakeAgent:
    ready=True
    def __init__(self, decisions=None):
        self.decisions=list(decisions or [
            ResearchDecision(action="search",query="ThinkBook 14"),
            ResearchDecision(action="detail",skus=["100292045653"]),
            ResearchDecision(action="answer")])
        self.evidence=None
    async def extract(self,*args):
        return RequirementPatch(changes=[])
    async def plan_research(self,*args):
        return self.decisions.pop(0) if self.decisions else ResearchDecision(action="answer")
    async def reply_with_evidence(self,messages,requirements,commerce,catalog):
        self.evidence=commerce
        yield "根据已取得的商品资料回答；国补资格待确认。"

class CommerceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.settings=Settings(_env_file=None, data_dir=Path(self.tmp.name),
                               deepseek_api_key="",langsmith_tracing=False)
        self.agent=FakeAgent()
        self.commerce=FakeCommerce()
        self.app=create_app(self.settings,self.agent,commerce=self.commerce)
        self.life=self.app.router.lifespan_context(self.app)
        await self.life.__aenter__()
        self.client=AsyncClient(transport=ASGITransport(app=self.app),base_url="http://test")
    async def asyncTearDown(self):
        await self.client.aclose()
        await self.life.__aexit__(None,None,None)
        self.tmp.cleanup()
    async def test_clarify_before_any_tool(self):
        question="主要在卧室还是客厅用？预算是多少？"
        self.agent.decisions.insert(0,ResearchDecision(action="search",query="风扇",
            readiness="missing",missing=["场景","预算"],question=question))
        self.agent.decisions[1]=ResearchDecision(action="search",query="静音落地扇",readiness="enough")
        first=(await self.client.post("/chat",json={"message":"想买家用风扇"})).json()
        self.assertFalse(self.commerce.calls)
        self.assertIn(question,str(first))
        await self.client.post("/chat",json={"session_id":first["session_id"],"message":"卧室，200元，静音落地扇"})
        self.assertEqual(self.commerce.calls[0][0],"search")

    async def test_autonomous_search_detail_and_history_restart(self):
        result=(await self.client.post("/chat",json={"message":"六千以内编程，推荐ThinkBook14"})).json()
        self.assertEqual([x[0] for x in self.commerce.calls],["search","detail"])
        p=result["commerce"]["products"][0]
        self.assertTrue(p["detail_verified"])
        self.assertEqual(p["prices"][0]["condition"],"国补领后价")
        sid=result["session_id"]
        history=(await self.client.get(f"/sessions/{sid}/messages")).json()
        self.assertEqual(history["messages"][-1]["commerce"],result["commerce"])
        # Reopen a separate app against the same on-disk checkpoint database.
        await self.client.aclose()
        await self.life.__aexit__(None,None,None)
        self.app=create_app(self.settings,FakeAgent(),commerce=FakeCommerce())
        self.life=self.app.router.lifespan_context(self.app)
        await self.life.__aenter__()
        self.client=AsyncClient(transport=ASGITransport(app=self.app),base_url="http://test")
        restored=(await self.client.get(f"/sessions/{sid}/messages")).json()
        self.assertEqual(restored["messages"][-1]["commerce"],result["commerce"])
    async def test_verification_stops_loop_and_is_not_empty_result(self):
        self.commerce.block=True
        r=await self.client.post("/chat",json={"message":"请查商品"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["commerce"]["status"],"verification_required")
        self.assertEqual(len(self.commerce.calls),1)
    async def test_unobserved_sku_is_rejected(self):
        self.agent.decisions=[ResearchDecision(action="detail",skus=["999999999999"]),
                              ResearchDecision(action="answer")]
        r=await self.client.post("/chat",json={"message":"帮我查一下"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.commerce.calls,[])
    async def test_explicit_product_link_and_sse_evidence(self):
        self.agent.decisions=[ResearchDecision(action="detail",skus=["100292045653"]),
                              ResearchDecision(action="answer")]
        r=await self.client.post("/chat/stream",json={"message":"核对 https://item.jd.com/100292045653.html"})
        self.assertIn("event: commerce",r.text)
        self.assertIn("国补领后价",r.text)
        self.assertEqual(self.commerce.calls,[("detail","100292045653")])
    async def test_repeated_actions_are_bounded(self):
        self.agent.decisions=[ResearchDecision(action="search",query="ThinkBook 14")]*3
        r=await self.client.post("/chat",json={"message":"查价格"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(self.commerce.calls),1)
    async def test_api_validation_and_official_replacement_boundary(self):
        r=await self.client.get("/commerce/products/not-a-sku")
        self.assertEqual(r.status_code,422)
        r=await self.client.post("/commerce/search",json={"query":"ThinkBook","limit":99})
        self.assertEqual(r.status_code,422)
        r=await self.client.post("/commerce/search",json={"query":"ThinkBook","limit":2})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["products"][0]["sku"],"100292045653")
    async def test_settings_gate_and_restart(self):
        url="/settings/shopping"
        opts=(await self.client.get(url)).json()
        self.assertEqual(opts["platforms"],["jd"])
        for bad in ({"platforms":["taobao"]},{"details":5},{"details":3,"candidates":2},{"typo":1}):
            self.assertEqual((await self.client.put(url,json=bad)).status_code,422)
        for choice in ({"trigger":"explicit"},{"platforms":[]}):
            opts.update(choice)
            self.assertEqual((await self.client.put(url,json=opts)).json(),opts)
            await self.client.post("/chat",json={"message":"预算7000元，编程和上课，要14英寸"})
        self.assertFalse(self.commerce.calls)
        other=create_app(self.settings,FakeAgent(),commerce=FakeCommerce())
        async with other.router.lifespan_context(other):
            self.assertEqual((await other.state.preferences.get()).platforms,[])

    async def test_limits_and_exclude(self):
        await self.client.put("/settings/shopping",json={"exclude":"测试店铺"})
        result=(await self.client.post("/chat",json={"message":"搜索电脑"})).json()
        self.assertEqual(result["commerce"]["status"],"empty")
        self.assertEqual(len(self.commerce.calls),1)

    async def test_config_changes_real_tool_arguments(self):
        seen=[]
        async def search(query,limit):
            seen.append(limit)
            return CommerceResult(status="ok",products=[product(),product("55555")])
        self.commerce.search=search
        self.agent.decisions[1]=ResearchDecision(action="detail",skus=["55555","100292045653"])
        await self.client.put("/settings/shopping",json={"candidates":3,"details":1})
        await self.client.post("/chat",json={"message":"搜索电脑"})
        self.assertEqual(seen,[3])
        self.assertEqual(self.commerce.calls,[("detail","55555")])

    def test_price_and_shop_ranking(self):
        from backend.app.shopping import Preferences,annotate,select
        a=product(verified=True)
        a.prices.append(PriceEvidence(amount="7000",label="日常价",source_field="price.regularPrice"))
        b=product("55555")
        b.prices=[PriceEvidence(amount="5500",label="搜索价",source_field="data.wareList.jdPrice")]
        b.shop="联想京东自营旗舰店"
        hard={"budget.max":{"priority":"hard","value":"6千元"}}
        self.assertIn("排除",annotate(a,Preferences(),hard))
        self.assertIn("有条件价在预算内",annotate(a,Preferences(conditional=True),hard))
        self.assertEqual(select([a,b],Preferences(shop="only"),{}),[b])
        self.assertEqual(select([a,b],Preferences(priority="price"),{}),[b,a])
        self.assertEqual(select([a,b],Preferences(shop="prefer"),{}),[b,a])

    async def test_link_sku_not_searched_as_text(self):
        self.agent.decisions=[ResearchDecision(action="search",query="100292045653")]
        await self.client.post("/chat",json={"message":"核对 https://item.jd.com/100292045653.html"})
        self.assertEqual(self.commerce.calls,[("detail","100292045653")])

    def test_negative_samples_separate_from_rate(self):
        from backend.app.reputation import attach
        item={}
        attach(item, {"negative":["屏幕有两处亮点"]*3,"filter_state":"selected",
                      "score_label":"店铺综合体验分","shop_score":"9.3"})
        self.assertEqual(item["reputation"]["negative"],["屏幕有两处亮点"])
        self.assertNotIn("rate",item["reputation"])
        self.assertIn("店铺综合体验分 9.3",item["reputation_status"])

    def test_official_metrics_only(self):
        from backend.app.reputation import attach
        row={}
        attach(row, {"rate":"98%","count":"5万+","shop_score":"99",
                     "dimensions":{"afterSaleScore":"4.9","unexpected":"5"},"samples":["内容13800000000"]})
        self.assertNotIn("shop_score",row["reputation"])
        self.assertEqual(row["reputation"]["dimensions"],{"afterSaleScore":"4.9"})
        self.assertNotIn("13800000000",str(row))
        self.assertIn("未核实",row["reputation_status"])

    async def test_plain_answer_does_not_query(self):
        self.agent.decisions=[ResearchDecision(action="answer")]
        await self.client.post("/chat",json={"message":"内存是什么"})
        self.assertEqual(self.commerce.calls,[])
