"""Validate the extension's public aggregate fields. Never derive rates from samples."""
import re


def reputation(data):
    if not isinstance(data, dict):
        return {}
    result = {}
    for key, pattern in (("rate", r"\d{1,3}(?:\.\d+)?%"),
                         ("count", r"\d+(?:\.\d+)?[万亿wW]?\+?(?:条评价|条评论)?"),
                         ("shop_score", r"(?:10|[0-9])(?:\.\d{1,2})?")):
        value = data.get(key)
        if not isinstance(value, str) or len(value)>20 or not re.fullmatch(pattern, value):
            continue
        if key == "rate" and float(value[:-1]) > 100:
            continue
        if key == "shop_score" and not 0 < float(value) <= 10:
            continue
        result[key] = value
    label = data.get("score_label")
    if "shop_score" in result and label in ("店铺综合体验分","店铺综合评分","综合体验分","店铺体验分","店铺评分","店铺星级","综合评分"):
        result["score_label"] = label
    if data.get("filter_state") in ("not_seen", "no_filter", "requested", "selected"):
        result["filter_state"] = data["filter_state"]
    negatives = data.get("negative")
    if isinstance(negatives, list):
        values = []
        for text in negatives[:16]:
            if not isinstance(text, str):
                continue
            cleaned = re.sub(r"https?://\S+|\S+@\S+|[\d-]{7,}", "…", text[:200]).strip()
            if len(cleaned) >= 6 and cleaned not in values:
                values.append(cleaned)
        result["negative"] = values[:8]
    dimensions = data.get("dimensions")
    if isinstance(dimensions, dict):
        valid = {k:v for k,v in dimensions.items()
                 if k in ("evaluateScore","afterSaleScore","customServiceScore","logisticsScore")
                 and isinstance(v,str) and re.fullmatch(r"\d{1,3}(?:\.\d{1,2})?",v) and 0<float(v)<=100}
        if valid:
            result["dimensions"] = valid
    samples = data.get("samples")
    if isinstance(samples, list):
        result["samples"] = [re.sub(r"https?://\S+|\S+@\S+|\d{7,}", "…", t[:120])
                             for t in samples[:3] if isinstance(t, str) and t.strip()]
    state = data.get("comment_state")
    if state in ("not_seen", "pending", "received", "unavailable", "unreadable"):
        result["comment_state"] = state
    return result


def attach(item, raw):
    info = reputation(raw)
    item["reputation"] = info
    facts = []
    for key, label in (("count", "评价量"), ("rate", "好评率"), ("shop_score", info.get("score_label","店铺评分"))):
        if key in info:
            facts.append(label + " " + info[key])
    for key, label in (("evaluateScore","店铺评价字段"), ("afterSaleScore","售后"),
                       ("customServiceScore","客服"), ("logisticsScore","物流")):
        if key in info.get("dimensions", {}):
            facts.append(label+" "+info["dimensions"][key])
    if "shop_score" not in info or info.get("score_label") == "店铺星级":
        facts.append("店铺总分未核实")
    if "rate" not in info:
        facts.append("好评率未核实")
    item["reputation_status"] = " · ".join(facts)
