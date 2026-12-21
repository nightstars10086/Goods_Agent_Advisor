"""One read-only goods.search call. Never persist credentials or raw responses."""
import getpass
import re
import sys
from pathlib import Path
from urllib.parse import quote, quote_plus

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.services.pdd import Credentials, GATEWAY, signed


def diagnose(cfg, transport=None):
    params = signed(cfg, "search", dict(keyword="纸巾", page=1, page_size=10,
        sort_type=0, use_customized=False, with_coupon=False))
    masks = {cfg.secret.get_secret_value(), params["sign"], cfg.client_id, cfg.pid}
    def clean(value):
        value = str(value)
        for raw in sorted(filter(None, masks), key=len, reverse=True):
            for token in (raw, quote(raw, safe=""), quote_plus(raw)):
                value = re.sub(re.escape(token), "[隐藏]", value, flags=re.I)
        value = re.sub(r"(?i)(?:secret|token|sign|password|client_id|pid)\b.*", "[隐藏]", value)
        return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", value)[:300]

    with httpx.Client(transport=transport, timeout=15, follow_redirects=False) as client:
        response = client.post(GATEWAY, data=params)
    lines = [f"HTTP {response.status_code} · pdd.ddk.goods.search"]
    try:
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return lines + ["网关未返回 JSON 对象。"]
    error = body.get("error_response") or {}
    if not isinstance(error, dict):
        error = {}
    for key in ("error_code", "error_msg", "sub_code", "sub_msg", "sub_message",
                "request_id", "requestId", "trace_id"):
        val = error.get(key, body.get(key))
        if isinstance(val, (str, int)) and val != "":
            lines.append(f"{key} = {clean(val)}")
    result = body.get("goods_search_response")
    if isinstance(result, dict) and not error:
        lines.append(f"查询成功，返回 {len(result.get('goods_list') or [])} 件商品。")
    elif not any(k in error or k in body for k in ("sub_code", "sub_msg", "sub_message")):
        lines.append("响应未提供子错误字段。")
    return lines


if __name__ == "__main__":
    try:
        if not sys.stdin.isatty():
            sys.exit("请双击诊断脚本，在本机终端中运行。")
        print("仅向拼多多官方接口查询一次纸巾，不保存输入。")
        cid = input("Client ID: ").strip()
        pid = input("PID（可留空）: ").strip()
        secret = getpass.getpass("Client Secret（输入时隐藏，粘贴后回车）: ").strip()
        if not secret:
            sys.exit("密钥为空，未发起请求。")
        profile = Credentials(client_id=cid, secret=secret, pid=pid)
        print("\n--- 诊断结果 ---")
        print(*diagnose(profile), sep="\n")
    except (KeyboardInterrupt, EOFError):
        print("已取消。")
    except httpx.HTTPError:
        print("无法连接拼多多，请检查网络。")
    except Exception as exc:
        print("本地诊断失败", type(exc).__name__)

