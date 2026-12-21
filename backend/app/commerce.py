"""Transport-independent commerce contracts shared by API, agent and adapters."""
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

class PriceEvidence(BaseModel):
    amount: str
    currency: str = "CNY"
    label: str
    condition: str | None = None
    source_field: str

class Specification(BaseModel):
    name: str
    value: str
    group: str = ""

class ProductEvidence(BaseModel):
    sku: str = Field(pattern=r"^(\d{5,20}|pdd_[A-Za-z0-9_-]{1,256})$")
    title: str
    url: str
    shop: str = ""
    prices: list[PriceEvidence] = Field(default_factory=list)
    specifications: list[Specification] = Field(default_factory=list)
    observed_at: str
    source: str = "jd_browser_response"
    detail_verified: bool = False
    freight: int | None = Field(None,ge=0)
    stock: bool | None = None
    rating: dict = Field(default_factory=dict)
    official: list[dict] = Field(default_factory=list)
    assessment: str = ""
    reputation: dict = Field(default_factory=dict)
    reputation_status: str = "未核实店铺评分和评价"
    quality_status: str = "未核实长期质量和独立评测"

class CommerceResult(BaseModel):
    status: Literal["ok", "empty", "login_required", "verification_required",
                    "access_blocked", "unavailable", "error"]
    message: str = ""
    query: str | None = None
    report: dict = Field(default_factory=dict)
    preferences: dict | None = None
    products: list[ProductEvidence] = Field(default_factory=list)
    observed_at: str | None = None

class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=120)
    limit: int = Field(default=6, ge=1, le=12)

class ResearchDecision(BaseModel):
    readiness: Literal["missing", "enough", "exact", "skip"] | None = None
    missing: list[str] = Field(default_factory=list, max_length=4)
    question: str = Field(default="", max_length=350)
    broader_query: str = Field(default="", max_length=80)
    action: Literal["answer", "clarify", "search", "detail"]
    query: str = Field(default="", max_length=120)
    hard: list[str] = Field(default_factory=list,max_length=24)
    skus: list[str] = Field(default_factory=list, max_length=4)
