"""Read-only browser worker. JSON in/out; credentials never leave the browser."""
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlsplit


ROOT = Path(__file__).resolve().parents[3]

def timestamp():
    return datetime.now(timezone.utc).isoformat()

def price(amount, label, field, condition=None):
    try:
        from decimal import Decimal
        number = Decimal(str(amount))
        if not number.is_finite() or number < 0:
            return None
    except Exception:
        return None
    return dict(amount=str(number), currency="CNY", label=label,
                condition=condition, source_field=field)

def product(sku, title, shop="", **kwargs):
    sku = str(sku or "")
    if not re.fullmatch(r"\d{5,20}", sku) or not str(title or "").strip():
        return None
    import html
    return dict(sku=sku, title=html.unescape(re.sub(r"<[^>]+>", "", str(title)))[:600],
                url=f"https://item.jd.com/{sku}.html", shop=str(shop or "")[:200],
                observed_at=timestamp(), source="jd_browser_response",
                reputation_status="未核实店铺评分和评价",
                quality_status="未核实长期质量和独立评测", **kwargs)

def search_data(data, limit):
    rows = (data.get("data") or {}).get("wareList")
    if not isinstance(rows, list):
        return None
    products, seen = [], set()
    for row in rows:
        sku = str(row.get("skuId") or row.get("wareId") or "")
        if sku in seen:
            continue
        seen.add(sku)
        p = price(row.get("jdPrice"), "搜索展示价", "data.wareList.jdPrice",
                  "可能与选中配置、优惠资格及结算价格不同")
        item = product(sku, row.get("wareName"), row.get("shopName"),
                       prices=[p] if p else [], specifications=[], detail_verified=False)
        if item:
            products.append(item)
        if len(products) >= limit:
            break
    return products

def detail_data(data, expected_sku):
    sku = str((data.get("pageConfigVO") or {}).get("skuid")
              or (data.get("price") or {}).get("id") or "")
    if sku != expected_sku:
        return None
    title = (data.get("skuHeadVO") or {}).get("skuTitle")
    attribute = data.get("productAttributeVO") or {}
    specs = []
    seen = set()
    for group in ("attributes", "coreAttributes"):
        for row in attribute.get(group, []):
            name, value = row.get("labelName"), row.get("labelValue")
            if name and value and (str(name), str(value)) not in seen:
                seen.add((str(name), str(value)))
                specs.append(dict(name=str(name)[:120], value=str(value)[:600], group=group))
    raw_price = data.get("price") or {}
    prices = []
    final = raw_price.get("finalPrice") or {}
    for amount, label, field, condition in [
        (final.get("price"), "有条件展示价", "price.finalPrice.price", final.get("priceContent")),
        (raw_price.get("regularPrice"), "页面日常价", "price.regularPrice", None),
    ]:
        p = price(amount, label, field, condition)
        if p:
            prices.append(p)
    return product(sku, title, (data.get("itemShopInfo") or {}).get("shopName"),
                   prices=prices, specifications=specs, detail_verified=bool(specs))

def function_id(response):
    host = urlsplit(response.url).hostname or ""
    if host != "api.m.jd.com":
        return ""
    return (parse_qs(urlsplit(response.url).query).get("functionId") or [""])[0]

async def blocked(page):
    host = urlsplit(page.url).hostname or ""
    if host == "passport.jd.com":
        return "login_required", "请在专用京东窗口完成登录，然后重新查询。"
    # Inspect only enough text to detect a gate; do not return or log page content.
    text = await page.locator("body").inner_text(timeout=2000)
    if any(word in text for word in ("拖动滑块", "请完成验证", "安全验证", "访问过于频繁")):
        return "verification_required", "京东要求安全验证，请在专用窗口处理后重新查询。"
    return "access_blocked", "未取得预期商品响应。可打开京东窗口检查登录或访问状态后重试。"

async def run(command):
    from browser_runtime import ensure_validation_edge
    from playwright.async_api import async_playwright
    op = command.get("operation")
    if op not in ("search", "detail", "open_browser"):
        return dict(status="error", message="不支持的采集操作", products=[])
    query = str(command.get("query") or "").strip()
    sku = str(command.get("sku") or "")
    if op == "search" and not (1 <= len(query) <= 120):
        return dict(status="error", message="检索词长度不正确", products=[])
    if op == "detail" and not re.fullmatch(r"\d{5,20}", sku):
        return dict(status="error", message="商品编号不正确", products=[])
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(ensure_validation_edge(ROOT))
        context = browser.contexts[0]
        # Reuse one dedicated collection tab; never navigate a daily browser profile.
        page = next((p for p in reversed(context.pages)
                     if (urlsplit(p.url).hostname or "").endswith(".jd.com")), None)
        page = page or await context.new_page()
        if op == "open_browser":
            await page.goto("https://www.jd.com/", wait_until="domcontentloaded", timeout=25000)
            await page.bring_to_front()
            return dict(status="ok", message="已打开专用京东窗口；需要时请本人登录或处理验证码。", products=[])
        function = "pc_search_searchWare" if op == "search" else "pc_detailpage_wareBusiness"
        url = "https://search.jd.com/Search?keyword=" + quote_plus(query) if op == "search" else f"https://item.jd.com/{sku}.html"
        def matches_response(response):
            if function_id(response) != function:
                return False
            if op == "search":
                keyword = parse_qs(urlsplit(response.request.url).query).get("keyword", [""])[0]
                return keyword == query
            return True
        try:
            async with page.expect_response(matches_response, timeout=20000) as event:
                await page.goto(url, wait_until="commit", timeout=25000)
            response = await event.value
            if response.status in (401, 403, 429):
                return dict(status="access_blocked", message="京东暂时拒绝访问，未自动反复请求。", products=[], query=query or None)
            raw = await response.json()
            if not isinstance(raw, dict):
                raise ValueError("Unexpected response type")
            if op == "search":
                items = search_data(raw, max(1, min(int(command.get("limit", 6)), 12)))
            else:
                item = detail_data(raw, sku)
                items = [item] if item else None
            if items is None:
                state, message = await blocked(page)
                return dict(status=state, message=message, products=[], query=query or None)
            return dict(status="ok" if items else "empty", products=items,
                        query=query or None, observed_at=timestamp(),
                        message="来自京东正常页面商品响应；价格资格和库存以结算页为准。" if items else "本次响应没有商品。")
        except Exception as exc:
            if type(exc).__name__ == "TimeoutError":
                state, message = await blocked(page)
                return dict(status=state, message=message, products=[], query=query or None)
            # Exception text may contain signed URLs; return only a generic message.
            return dict(status="error", message="商品响应读取失败，请检查京东窗口后重试。", products=[], query=query or None)

if __name__ == "__main__":
    try:
        command = json.loads(sys.stdin.read(4096))
        result = asyncio.run(run(command))
    except Exception:
        result = dict(status="error", message="专用浏览器不可用，请检查 Edge 安装或重新启动服务。", products=[])
    print(json.dumps(result, ensure_ascii=True), flush=True)
