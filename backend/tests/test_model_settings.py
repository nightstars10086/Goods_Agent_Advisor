import json
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.core.config import Settings

class ModelSettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.cfg = Settings(_env_file=None, data_dir=Path(tmp), langsmith_tracing=False,
                            deepseek_api_key="test-initial", deepseek_base_url="https://api.deepseek.com")
        self.body = dict(provider="compatible",base_url="https://unit.invalid/v1",model="sample",api_key="dummy-not-real")
        self.url = "/settings/model"

    def test_profile_switch(self):
        app=create_app(self.cfg)
        with TestClient(app) as client:
            self.assertNotIn("test-initial",client.get(self.url).text)
            ref=app.state.provider
            r=client.put(self.url,json=self.body)
            self.assertEqual(r.status_code,200,r.text)
            self.assertNotIn("dummy-not-real",r.text)
            self.assertIs(ref,app.state.provider)
            self.assertEqual(ref.model.model_name,"sample")
            self.assertEqual(client.get("/status").json()["model"],"sample")
            self.assertNotIn("dummy-not-real",(self.cfg.data_dir/"model-profiles.json").read_text(encoding="utf8"))
        with TestClient(create_app(self.cfg)) as client:
            self.assertEqual(client.get("/status").json()["provider"],"compatible")
            self.assertTrue(client.get(self.url).json()["profiles"]["compatible"]["has_key"])
            r=client.put(self.url,json=dict(self.body,api_key="",model="sample2"))
            self.assertEqual(r.status_code,200)
            self.assertEqual(client.delete(self.url).status_code,200)
            self.assertFalse(client.get("/status").json()["model_ready"])
        with TestClient(create_app(self.cfg)) as client:
            self.assertFalse(client.get("/status").json()["model_ready"])

    def test_change_host_requires_key(self):
        with TestClient(create_app(self.cfg)) as client:
            for addr in ["https://different.invalid","https://api.deepseek.com/untrusted","https://api.deepseek.com/?q=1","http://example.org"]:
                r=client.post(self.url+"/test",json=dict(self.body,provider="deepseek",api_key="",base_url=addr))
                self.assertEqual(r.status_code,422)
            r=client.put(self.url,json=dict(self.body,provider="bad"))
            self.assertEqual(r.status_code,422)
            self.assertNotIn("dummy-not-real",r.text)
            self.assertEqual(client.put(self.url,json=self.body,headers={"origin":"https://other.invalid"}).status_code,403)

    def test_ollama_no_key(self):
        with TestClient(create_app(self.cfg)) as client:
            body=dict(provider="ollama",base_url="http://127.0.0.1:11434/v1",model="qwen3")
            self.assertEqual(client.put(self.url,json=body).status_code,200)
            self.assertTrue(client.get("/status").json()["model_ready"])

    def test_probe_never_saves(self):
        with TestClient(create_app(self.cfg)) as client:
            with patch("backend.app.api.providers.Profiles.client") as make:
                model=make.return_value.model.bind.return_value
                model.ainvoke=AsyncMock(return_value=SimpleNamespace(content="OK"))
                r=client.post(self.url+"/test",json=self.body)
                self.assertEqual(r.status_code,200)
                model.ainvoke=AsyncMock(side_effect=RuntimeError("dummy-not-real"))
                r=client.post(self.url+"/test",json=self.body)
                self.assertEqual(r.status_code,502)
                self.assertNotIn("dummy-not-real",r.text)
                self.assertEqual(client.get("/status").json()["provider"],"deepseek")
                self.assertFalse((self.cfg.data_dir/"model-profiles.json").exists())

