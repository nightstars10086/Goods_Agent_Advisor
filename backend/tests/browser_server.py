"""Browser verification server. Always uses temporary data; --live opts into real model calls."""
import argparse
import tempfile
from pathlib import Path
import uvicorn
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.tests.test_app import FakeProvider


class BrowserProvider(FakeProvider):
    async def reply(self, messages, requirements):
        import asyncio
        if messages[-1].content == "测试长对话":
            for index in range(120):
                yield f"\n### 长回答第 {index+1} 段\n\n这是用于验证滚动区域的较长正文。预算与使用场景需要分别考虑，输入框和左右区域应始终保持在原位。\n"
                await asyncio.sleep(0.01)
            return
        if messages[-1].content == "测试失败":
            raise RuntimeError("test-only injected failure")
        if messages[-1].content == "测试停止":
            for _ in range(100):
                yield "这是一段用于检查停止功能的测试文本。"
                await asyncio.sleep(0.3)
            return
        for text in ["已记录你的需求。", "主要使用哪些软件？"]:
            yield text
            await asyncio.sleep(0.25)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="goods-agent-browser-") as directory:
        config = Settings(data_dir=Path(directory), langsmith_tracing=False)
        app = create_app(config, None if args.live else BrowserProvider())
        uvicorn.run(app, host="127.0.0.1", port=args.port)
