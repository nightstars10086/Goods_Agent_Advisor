import hashlib
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs
import httpx
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.services.pdd import Pdd
from backend.tests.test_commerce import FakeAgent,FakeCommerce


class PddTests(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings=Settings(_env_file=None,data_dir=root,langsmith_tracing=False)
        self.jd=FakeCommerce()
        self.app=create_app(self.settings,FakeAgent(),commerce=self.jd)
        self.c=self.enterContext(TestClient(self.app))
        self.pdd=self.app.state.pdd
        self.calls=[]
        self.pdd.transport=httpx.MockTransport(self.gateway)
        self.body=dict(client_id="example",secret="private-test-only",pid="12_345",interval=2)
        self.item=dict(goods_sign="id_123-abc",goods_name="ThinkBook 14",min_group_price=299999,
                       min_normal_price=325000,desc_txt="高",mall_name="示例店铺")
        self.c.put("/settings/shopping",json={"platforms":["pdd"]})
        self.saved=self.c.put("/settings/pdd",json=self.body)
        self.assertEqual(self.saved.status_code,200,self.saved.text)

    def gateway(self,req):
        args={k:v[0] for k,v in parse_qs(req.content.decode()).items()}
        sig=args.pop("sign")
        secret=self.body["secret"]
        source=secret+"".join(k+v for k,v in sorted(args.items()))+secret
        self.assertEqual(sig,hashlib.md5(source.encode()).hexdigest().upper())
        self.assertNotIn(secret,req.content.decode())
        self.assertEqual(args["pid"],"12_345")
        self.calls.append(args)
        self.pdd.next_call=0
        if args["type"].endswith(".search"):
            return httpx.Response(200,json={"goods_search_response":{"goods_list":[self.item]}})
        return httpx.Response(200,json={"goods_detail_response":{"goods_details":[self.item]}})

    def test_product_link(self):
        path = "/commerce/pdd/products/pdd_id_123-abc/link"
        url = "https://mobile.yangkeduo.com/duo_coupon_landing.html?x=1"
        def gateway(req):
            args = {k:v[0] for k,v in parse_qs(req.content.decode()).items()}
            self.assertEqual(args["type"],"pdd.ddk.goods.promotion.url.generate")
            self.assertEqual(args["p_id"],"12_345")
            self.assertNotIn("pid",args)
            self.assertEqual(args["goods_sign_list"],'["id_123-abc"]')
            self.pdd.next_call = 0
            return httpx.Response(200,json={"goods_promotion_url_generate_response":{
                "goods_promotion_url_list":[{"url":url}]}})
        self.pdd.transport = httpx.MockTransport(gateway)
        self.assertEqual(self.c.post(path).json(), {"url":url})
        url = "https://mobile.yangkeduo.com.example.org/wrong"
        self.assertEqual(self.c.post(path).status_code,502)
        self.assertEqual(self.c.post(path.replace("pdd_", "jd_")).status_code,422)
        self.pdd.config.pid = ""
        self.assertIn("PID", self.c.post(path).json()["detail"])

    def test_settings(self):
        self.assertNotIn(self.body["secret"],self.saved.text)
        self.assertNotIn(self.body["secret"].encode(),self.pdd.path.read_bytes())
        restored=Pdd(self.pdd.path.parent,self.pdd.crypt)
        self.assertEqual(restored.config.secret.get_secret_value(),self.body["secret"])
        self.assertEqual(self.c.put("/settings/pdd",json={"client_id":"new"}).status_code,422)
        self.assertEqual(self.c.post("/settings/pdd/test",json=self.body).status_code,200)
        self.assertEqual(self.calls[0]["page_size"],"10")
        self.assertFalse(self.c.delete("/settings/pdd").json()["has_secret"])

    def test_small_search_keeps_full_cached_page(self):
        rows=[dict(self.item,goods_sign=f"item_{n}") for n in range(10)]
        def gateway(req):
            self.gateway(req)
            return httpx.Response(200,json={"goods_search_response":{"goods_list":rows}})
        self.pdd.transport=httpx.MockTransport(gateway)
        for limit in (1, 6, 2):
            result=self.c.post("/commerce/pdd/search",json={"query":"纸巾","limit":limit})
            self.assertEqual(len(result.json()["products"]),limit)
        self.assertEqual([c["page_size"] for c in self.calls],["10"])

    def test_chat_and_favorite(self):
        r=self.c.post("/chat",json={"message":"帮我查一下拼多多 ThinkBook 14"})
        self.assertNotIn(self.body["secret"],r.text)
        p=r.json()["commerce"]["products"][0]
        self.assertEqual(p["sku"],"pdd_id_123-abc")
        self.assertEqual(p["prices"][1]["amount"],"2999.99")
        self.assertFalse(p["rating"]["recommend"])
        self.assertFalse(self.jd.calls)
        uri="/favorites/pdd/"+p["sku"]
        self.assertEqual(self.c.put(uri,json=p).status_code,200)
        self.assertEqual(self.c.patch(uri,params={"folder":"电脑"}).status_code,200)
        self.assertEqual(self.c.delete(uri).status_code,200)

    def test_scheduled_reference_when_jd_paused(self):
        self.jd.paused=True
        watch={"platform":"pdd","name":"电脑","query":"ThinkBook","hard":["ThinkBook"]}
        action=self.c.post("/watch-actions",json=dict(op="create",watch=watch)).json()
        wid=self.c.post("/watch-actions/"+action["action_id"]+"/confirm").json()["id"]
        self.c.post("/watches/"+wid+"/run")
        self.c.portal.call(self.app.state.tracking.process)
        report=self.c.get("/watches/"+wid+"/prices").json()[0]["report"]
        self.assertEqual(report["reference"]["group"]["total"],299999)
        self.assertNotIn("best", report)
        self.assertEqual(self.calls[0]["sort_type"],"3")
        self.assertEqual(self.c.get("/notifications").json(),[])
        self.assertFalse(self.jd.calls)

    def test_cache_and_mismatch(self):
        uri="/commerce/pdd/products/pdd_id_123-abc"
        self.assertEqual(self.c.get(uri).json()["status"],"ok")
        self.assertTrue(self.c.get(uri).json()["report"]["cached"])
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.c.get("/commerce/pdd/products/pdd_other").json()["status"],"error")

    def test_no_downgrade_to_jd(self):
        self.c.put("/settings/shopping",json={"platforms":["jd"]})
        self.c.post("/chat",json={"message":"拼多多查一下电脑"})
        self.assertFalse(self.jd.calls)
        self.assertFalse(self.calls)

    def test_authority_read_only(self):
        url="/settings/pdd/test?check_binding=true"
        self.assertEqual(self.c.post(url,json={**self.body,"pid":""}).status_code,422)
        for bound in (0,1):
            def authority(req):
                self.gateway(req)
                return httpx.Response(200,json={"authority_query_response":{"bind":bound}})
            self.pdd.transport=httpx.MockTransport(authority)
            r=self.c.post(url,json=self.body)
            self.assertIs(r.json()["bound"],bool(bound))
            self.assertEqual(self.calls[-1]["type"],"pdd.ddk.member.authority.query")
            self.assertNotIn("page_size",self.calls[-1])
            self.assertNotIn(self.body["secret"],r.text)

    def test_correct_configuration_without_lockout(self):
        self.pdd.transport=httpx.MockTransport(lambda _:httpx.Response(200,json={"error_response":{
            "error_code":50001,"sub_code":"60001","request_id":"00000000000000001",
            "sub_msg":self.body["secret"]}}))
        r=self.c.post("/settings/pdd/test",json=self.body)
        self.assertEqual(r.status_code,502)
        self.assertIn("50001 / 60001",r.text)
        self.assertIn("00000000000000001",r.text)
        self.assertNotIn(self.body["secret"],r.text)
        self.pdd.transport=httpx.MockTransport(self.gateway)
        self.assertEqual(self.c.post("/settings/pdd/test",json=self.body).status_code,200)

    def test_search_shop_for_same_sign(self):
        def response(req):
            r=self.gateway(req)
            if self.calls[-1]["type"].endswith(".detail"):
                return httpx.Response(200,json={"goods_detail_response":{"goods_details":[
                    dict(self.item,mall_name="",min_group_price=12345)]}})
            return r
        self.pdd.transport=httpx.MockTransport(response)
        data=self.c.post("/chat",json={"message":"帮我查一下拼多多 ThinkBook 14"}).json()
        p=data["commerce"]["products"][0]
        self.assertEqual(p["shop"],self.item["mall_name"])
        self.assertEqual(p["prices"][1]["amount"],"123.45")
        self.assertFalse(self.jd.calls)

    def test_broaden_drive_without_relaxing_constraints(self):
        from backend.app.services.pdd import collect_pdd
        from backend.app.services.pricing import Watch,Rules
        from backend.app.shopping import Preferences
        def gateway(req):
            params=parse_qs(req.content.decode())
            self.pdd.next_call=0
            if "keyword" in params:
                rows=[]
                if params["keyword"]==["2TB硬盘"]:
                    rows=[dict(self.item,goods_name="机械硬盘 2TB",goods_sign="hdd"),
                          dict(self.item,goods_name="移动固态硬盘 2TB",goods_sign="portable")]
                return httpx.Response(200,json={"goods_search_response":{"goods_list":rows}})
            self.assertEqual(params["goods_sign"],["portable"])
            return httpx.Response(200,json={"goods_detail_response":{"goods_details":[
                dict(self.item,goods_name="移动固态硬盘 2TB",goods_sign="portable")]}})
        self.pdd.transport=httpx.MockTransport(gateway)
        for internal in [False,True]:
            watch=Watch(platform="pdd",name="test",query="2TB 固态硬盘",
                        hard=["固态硬盘","2TB","QLC"]+(["内置"] if internal else []))
            r=self.c.portal.call(collect_pdd,self.pdd,watch,Rules(),Preferences(platforms=["pdd"]))
            self.assertEqual(len(r.products),0 if internal else 1)
            self.assertFalse(r.report.get("reference"))
            self.assertEqual(r.report["attempts"][0]["returned"],0)
            self.assertIn("2TB硬盘",r.message)

    def test_block_and_redaction(self):
        self.pdd.transport=httpx.MockTransport(lambda _:httpx.Response(429,text="private-test-only"))
        r=self.c.post("/settings/pdd/test",json=self.body)
        self.assertEqual(r.status_code,502)
        self.assertNotIn("private-test-only",r.text)
        self.assertIn("限流",self.c.post("/settings/pdd/test",json=self.body).text)

