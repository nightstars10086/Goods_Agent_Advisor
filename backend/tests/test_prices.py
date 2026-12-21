import unittest, tempfile, asyncio
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.services.pricing import assess,Rules,winners,Watch
from backend.app.commerce import ProductEvidence,CommerceResult
from backend.app.services.discovery import discover
from backend.app.shopping import Preferences

def item(sku="100001",price="529",label="",stock=True,fee=0):
    return ProductEvidence(sku=sku,title="全新 2TB QLC 固态硬盘",shop="示例自营店",url="https://item.jd.com/"+sku+".html",
        prices=[dict(amount=price,condition=label,label="优惠",source_field="price.finalPrice.price" if label else "price.regularPrice")],
        specifications=[dict(name="颗粒",value="QLC")],detail_verified=True,
        observed_at="2026-12-12T12:00:00Z",stock=stock,freight=fee,reputation={"rate":"95%"})

terms=["全新","2TB","QLC","固态硬盘"]
class Source:
    ready=True
    async def search(self,q,n):
        return CommerceResult(status="ok",products=[item(),item("100002","489","PLUS"),item("100003","399","以旧换新")])
    async def detail(self,sku):
        return CommerceResult(status="ok",products=[p for p in (await self.search("",1)).products if p.sku==sku])

class Prices(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.app=create_app(Settings(_env_file=None,data_dir=Path(tmp),langsmith_tracing=False),commerce=Source())
        self.c=self.enterContext(TestClient(self.app))
        self.s=self.app.state.tracking.store
        self.c.put('/settings/desktop',json={"toast":False,"eligible":["会员"]})
        self.body=dict(name="测试",query="硬盘",hard=terms,target=50000,eligible=["会员"])
    def preview(self,**kw):
        r=self.c.post("/watch-actions",json=kw)
        self.assertEqual(r.status_code,200,r.text)
        return "/watch-actions/"+r.json()["action_id"]+"/confirm"
    def create(self):
        url=self.preview(op="create",watch=self.body)
        self.assertEqual(self.c.get("/watches").json(),[])
        one=self.c.post(url).json()
        self.assertEqual(one,self.c.post(url).json())
        return one["id"]
    def test_version_and_conflict(self):
        wid=self.create()
        a=self.preview(op="update",id=wid,watch=dict(self.body,hours=8))
        b=self.preview(op="delete",id=wid)
        self.c.post(a)
        self.assertEqual(self.c.post(b).status_code,409)
        self.assertEqual(self.c.get("/watches/"+wid).json()["version"],1)
        self.c.post(self.preview(op="update",id=wid,watch=dict(self.body,hard=["硬盘"])))
        self.assertEqual(len(self.c.get("/watches/"+wid).json()["versions"]),2)
    def test_no_shipping(self):
        for p in (item(fee=None),item(stock=None),item(stock=False)):
            p.rating=assess(p,terms,Rules())
            self.assertFalse(winners([p],Rules()))
    def test_unverified_history_recovered_without_alerts(self):
        from unittest.mock import AsyncMock
        wid=self.create()
        p=item(price="368.50",label="国补领后价",fee=None,stock=None)
        p.detail_verified=False
        p.shop=""
        p.rating=assess(p,terms,Rules())
        self.c.post("/watches/"+wid+"/run")
        with patch.object(self.app.state.tracking,"collect",AsyncMock(return_value=CommerceResult(status="ok",products=[p]))):
            self.c.portal.call(self.app.state.tracking.process)
        def history():
            return self.c.get("/watches/"+wid+"/prices").json()[0]["report"]["observed"]
        self.assertEqual(history()["conditional"]["total"],36850)
        self.assertNotIn("normal",history())
        self.assertFalse(self.c.get("/notifications").json())
        def simulate_legacy():
            with self.s.db:
                self.s.db.execute("update watch_runs set report='{}' where wid=?",(wid,))
        self.c.portal.call(simulate_legacy)
        self.assertEqual(history()["conditional"]["condition"],"国补领后价")

    def test_conflict(self):
        p=item()
        p.title="二手 2TB TLC 固态硬盘"
        self.assertFalse(assess(p,terms,Rules())["valid"])
        p=item()
        a=assess(p,terms,Rules())
        self.assertEqual(a["coverage"],85)
        self.assertGreater(a["score"],95)
    def test_prices(self):
        self.c.put('/settings/desktop',json=dict(toast=False, eligible=['会员'], details=3))
        wid=self.create()
        w=self.c.get("/watches/"+wid).json()
        self.c.post('/watches/'+wid+'/run')
        self.c.portal.call(self.app.state.tracking.process)
        data=self.c.get('/watches/'+wid+'/runs').json()
        best=data[0]["report"]["best"]
        self.assertEqual([best[k]['total'] for k in ('normal','conditional','alert')],[52900,39900,48900])
        self.assertIn("489",self.c.get("/notifications").json()[0]["message"])
        self.c.post(self.preview(op="delete",id=wid))
        self.assertEqual(len(self.c.get('/quotes?run='+data[0]['id']).json()),3)
    def test_catch_up(self):
        wid=self.create()
        def verify():
            w=self.s.list()[0]
            start=w["due"]
            with patch('backend.app.repositories.tracking.now',return_value=start+30000):
                self.s.enqueue(w)
                updated=self.s.list()[0]
                self.assertEqual(updated['due'],start+43200)
                self.assertIsNone(self.s.enqueue(updated))
        self.c.portal.call(verify)
    def test_favorites(self):
        self.c.put("/favorites/jd/100001",json=item().model_dump())
        self.assertEqual(len(self.c.get('/quotes?sku=100001').json()),1)
        self.assertEqual(self.c.get("/watches").json(),[])
    def test_move_favorite(self):
        url = "/favorites/jd/100001"
        self.c.put(url, json=item().model_dump())
        self.assertEqual(self.c.patch(url, params={"folder":"  装机 "}).json(), {"folder":"装机"})
        self.assertEqual(self.c.get("/favorites").json()[0]["folder"], "装机")
        self.assertEqual(len(self.c.get("/quotes?sku=100001").json()), 1)
        self.assertEqual(self.c.patch(url, params={"folder":" "}).status_code, 422)
        self.c.delete(url)
        self.assertEqual(self.c.patch(url, params={"folder":"测试"}).status_code, 404)

    def test_security(self):
        self.assertEqual(self.c.post("/watch-actions",headers={"sec-fetch-site":"cross-site"},json={}).status_code,403)

    def test_purge(self):
        wid=self.create()
        key='/watches/'+wid+'/archive'
        self.assertEqual(self.c.delete(key).status_code,409)
        self.c.post(self.preview(op="delete",id=wid))
        self.assertTrue(self.c.delete(key).json()['deleted'])
        self.assertEqual(self.c.get('/watches/'+wid).status_code,404)
    def test_threshold(self):
        wid=self.create()
        self.c.put('/settings/desktop',json={'track':{'score':90,'coverage':75}})
        self.assertEqual(self.c.get('/watches/'+wid).json()['version'],2)
        self.c.put('/settings/desktop',json={'track':{'score':90,'coverage':75},'alert':{'score':90,'coverage':90}})
        self.assertEqual(self.c.get('/watches/'+wid).json()['version'],2)
    def test_capacity_selected_sku_and_endurance(self):
        from backend.app.commerce import Specification
        from backend.app.services.pricing import check
        p=item()
        p.title="1TB 2TB TLC 固态硬盘"
        p.specifications.extend([Specification(name="容量",value="2TB"),Specification(name="TBW",value="1000TBW")])
        self.assertEqual(check("2TB",p),"符合")
        self.assertEqual(check("1TB",p),"冲突")
        self.assertEqual(check("QLC",p),"未知")
        p.specifications=[]
        p.title="固态硬盘 1000TBW"
        self.assertEqual(check("1000TB",p),"未知")
    def test_no_unverified_minimum(self):
        from backend.app.agent.models import DeepSeekProvider
        p=item(fee=None)
        p.title="2TB TLC 固态硬盘"
        p.rating=assess(p,terms,Rules())
        d=CommerceResult(status="access_blocked",message="未取得有效到手价",products=[p],report={"best":{}})
        async def respond():
            agent=DeepSeekProvider(Settings(_env_file=None,deepseek_api_key=""))
            return "".join([s async for s in agent.reply_with_evidence([],{},d.model_dump(),{})])
        answer=asyncio.run(respond())
        self.assertIn("QLC 未知",answer)
        self.assertIn("全新 未知",answer)
        self.assertIn("运费未知",answer)
