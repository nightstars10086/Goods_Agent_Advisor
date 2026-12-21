"""Local shopping preferences and deterministic evidence checks."""
import re
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import String, Text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Mapped, mapped_column
from .core.database import Base


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    platforms: list[Literal["jd","pdd"]] = Field(default_factory=lambda: ["jd"], max_length=2)
    trigger: Literal["auto", "explicit"] = "auto"
    priority: Literal["value", "price", "performance"] = "value"
    shop: Literal["any", "prefer", "only"] = "any"
    candidates: int = Field(default=6, ge=1, le=12)
    details: int = Field(default=2, ge=1, le=4)
    conditional: bool = False
    exclude: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def valid_limits(self):
        if len(set(self.platforms))!=len(self.platforms):
            raise ValueError("平台重复")
        if self.details > self.candidates:
            raise ValueError("详情核对数量不能超过候选数量")
        return self


class PreferenceRow(Base):
    __tablename__ = "shopping_preferences"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class PreferenceStore:
    def __init__(self, sessions):
        self.sessions = sessions

    async def get(self):
        async with self.sessions() as db:
            row = await db.get(PreferenceRow, "local")
            return Preferences.model_validate_json(row.value) if row else Preferences()

    async def save(self, prefs):
        value = prefs.model_dump_json()
        async with self.sessions.begin() as db:
            await db.execute(insert(PreferenceRow).values(key="local", value=value)
                             .on_conflict_do_update(index_elements=["key"], set_={"value": value}))
        return prefs


def hard_limit(requirements):
    budget = requirements.get("budget.max", {})
    if budget.get("priority") != "hard":
        return None
    raw = budget["value"].replace(",", "").replace("，", "")
    numbers = re.findall(r"(\d+(?:\.\d+)?)\s*([万千kK]?)", raw)
    if len(numbers) == 1:
        number, unit = numbers[0]
        return Decimal(number) * (10000 if unit == "万" else 1000 if unit else 1)
    return None


def reference(item, prefs):
    prices = [Decimal(p.amount) for p in item.prices if re.fullmatch(r"\d+(?:\.\d+)?", p.amount)
              and Decimal(p.amount) > 0 and (prefs.conditional or p.source_field not in ("price.finalPrice.price","min_group_price"))]
    return min(prices, default=None)


def select(items, prefs, requirements, *, relevance=None):
    excluded = [s.strip().casefold() for s in re.split("[,，、;；]", prefs.exclude) if s.strip()]
    cap = hard_limit(requirements)
    def self_run(p):
        return "京东自营" in p.shop
    def rank(p):
        amount = reference(p, prefs)
        over = cap is not None and amount is not None and amount > cap
        return (relevance(p) if relevance else 0, over, prefs.shop == "prefer" and not self_run(p),
                (amount or Decimal("Infinity")) if prefs.priority == "price" else 0)
    keep = [p for p in items if (p.source=="pdd_ddk" or prefs.shop != "only" or self_run(p))
            and not any(word in (p.title+" "+p.shop).casefold() for word in excluded)]
    return sorted(keep, key=rank)[:prefs.candidates]


def annotate(item, prefs, requirements):
    if item.source=="pdd_ddk":
        return "商品起价 · 指定规格待确认"
    amount = reference(item, prefs)
    cap = hard_limit(requirements)
    if not item.detail_verified:
        return "仅有线索，配置待核实"
    if amount is None:
        return "仅有优惠价，资格待确认" if item.prices else "缺少价格"
    conditional = any(p.source_field == "price.finalPrice.price" and Decimal(p.amount) == amount
                      for p in item.prices)
    label = "有条件价" if conditional else "日常价"
    if cap is None:
        return label + "可供比较"
    return label + ("超出预算上限 · 排除" if amount > cap else "在预算内")
