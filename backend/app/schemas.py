from typing import Literal, Any
from .commerce import CommerceResult
from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    session_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("message")
    @classmethod
    def meaningful_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("消息不能只有空白")
        return value

    @field_validator("session_id")
    @classmethod
    def safe_session_id(cls, value: str | None) -> str | None:
        if value is not None and (not value.strip() or any(c in value for c in "/\\?#")):
            raise ValueError("会话编号不能含路径分隔符、问号或井号")
        return value


class Requirement(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=500)
    priority: Literal["hard", "preference", "unknown"] = "preference"
    source: str = Field(min_length=1, max_length=1000)


class RequirementChange(BaseModel):
    operation: Literal["upsert", "remove"]
    key: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=80)
    value: str = Field(default="", max_length=500)
    priority: Literal["hard", "preference", "unknown"] = "preference"
    source: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def valid_value(self):
        if self.operation == "upsert" and (not self.label.strip() or not self.value.strip()):
            raise ValueError("新增或更新需求必须包含名称与内容")
        return self


class RequirementPatch(BaseModel):
    changes: list[RequirementChange] = Field(default_factory=list, max_length=50)


class ChatResponse(BaseModel):
    commerce: CommerceResult | None = None
    session_id: str
    run_id: str
    answer: str
    index_saved: bool
    elapsed_seconds: float = Field(ge=0)
    requirements: list[Requirement] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    trace_id: str | None = None


class SessionSummary(BaseModel):
    session_id: str
    title: str
    created_at: str | None
    updated_at: str | None
    section_id: str | None = None
    is_pinned: bool = False
    is_locked: bool = False


class SessionList(BaseModel):
    sessions: list[SessionSummary]


class HistoryMessage(BaseModel):
    commerce: CommerceResult | None = None
    role: str
    content: str | list[Any]


class SessionHistory(BaseModel):
    session_id: str
    messages: list[HistoryMessage]
    requirements: list[Requirement] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RequirementsResponse(BaseModel):
    session_id: str
    requirements: list[Requirement]
    warnings: list[str] = Field(default_factory=list)


class SessionTrace(BaseModel):
    session_id: str
    run_id: str | None = None
    trace_id: str | None = None
    trace_url: str | None = None
    status: Literal["disabled", "no_trace", "pending", "ready", "unavailable"]
    message: str


class DeleteResponse(BaseModel):
    session_id: str
    deleted: bool


class SessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    section_id: str | None = Field(default=None, min_length=1, max_length=128)
    is_pinned: bool | None = None
    is_locked: bool | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError("至少提供一个要修改的字段")
        for name in ("title", "is_pinned", "is_locked"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(name + " 不能为 null")
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                raise ValueError("标题不能只有空白")
        return self


class SectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def meaningful_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("分区名称不能只有空白")
        return value


class SectionSummary(BaseModel):
    section_id: str
    name: str


class SectionList(BaseModel):
    sections: list[SectionSummary]
