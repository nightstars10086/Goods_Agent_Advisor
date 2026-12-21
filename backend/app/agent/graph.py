import logging
from langchain_core.messages import AIMessage
from langgraph.config import get_stream_writer
from langgraph.graph import MessagesState, StateGraph, START, END
from ..schemas import RequirementChange
from .requirements import merge_requirements

logger = logging.getLogger("goods_agent_advisor.agent")


class ShoppingState(MessagesState):
    commerce: dict | None
    evidence_catalog: dict
    shopping_context: dict
    requirements: dict
    requirement_changes: list[dict]
    warnings: list[str]
    last_run_id: str | None
    last_trace_id: str | None


def build_graph(checkpointer, provider, tracing, research=None):
    async def extract_requirements(state):
        writer = get_stream_writer()
        writer({"event": "status", "data": {"message": "正在理解本轮需求"}})
        users = [m.content for m in state["messages"]
                 if m.type == "human" and isinstance(m.content, str)]
        try:
            patch = await provider.extract(users[-1], state.get("requirements", {}), users[-12:])
            return {"requirement_changes": [c.model_dump() for c in patch.changes], "warnings": []}
        except Exception as error:
            logger.warning("需求提取失败 type=%s", type(error).__name__)
            return {"requirement_changes": [], "warnings": ["需求摘要更新失败，已保留上一份有效内容"]}

    def merge(state):
        try:
            with tracing.span("merge_requirements", {"changes": state.get("requirement_changes", [])}) as span:
                reqs = merge_requirements(
                    state.get("requirements", {}),
                    [RequirementChange.model_validate(c) for c in state.get("requirement_changes", [])],
                    next(m.content for m in reversed(state["messages"]) if m.type == "human"),
                )
                span.end(outputs={"requirements": reqs})
            return {"requirements": reqs}
        except Exception:
            return {"warnings": ["需求摘要更新失败，已保留上一份有效内容"]}

    def route(state):
        import re
        msg=next(str(m.content) for m in reversed(state["messages"]) if m.type=="human")
        if hasattr(research,"tracking") and re.search(r"追踪|跟踪|监控价格|盯价|提醒我|定时查|任务|长期关注|每.{0,5}(小时|天|周).{0,6}(查|提醒)",msg):
            return "manage_watch"
        return "research_products"

    async def manage(state):
        writer=get_stream_writer()
        text=await research.tracking.intent(provider,state["messages"],writer)
        writer({"event":"delta","data":{"text":text}})
        return {"messages":[AIMessage(content=text)],"commerce":None}

    async def research_products(state):
        if research is None:
            return {"commerce": None}
        return await research.run(provider, state["messages"], state.get("requirements", {}),
                                  state.get("evidence_catalog", {}), get_stream_writer())

    async def respond(state):
        writer = get_stream_writer()
        writer({"event": "status", "data": {"message": "正在组织回答"}})
        question=(state.get("shopping_context") or {}).get("clarification")
        if question and not state.get("commerce"):
            writer({"event":"delta","data":{"text":question}})
            return {"messages":[AIMessage(content=question)]}
        parts = []
        if hasattr(provider, "reply_with_evidence"):
            kwargs = {}
            if getattr(provider, "supports_preferences", False):
                kwargs["context"] = state.get("shopping_context")
            stream = provider.reply_with_evidence(
                state["messages"], state.get("requirements", {}), state.get("commerce"),
                state.get("evidence_catalog", {}), **kwargs,
            )
        else:
            stream = provider.reply(state["messages"], state.get("requirements", {}))
        async for text in stream:
            parts.append(text)
            writer({"event": "delta", "data": {"text": text}})
        answer = "".join(parts)
        if not answer.strip():
            raise ValueError("模型返回空文本")
        return {"messages": [AIMessage(content=answer, additional_kwargs={"commerce": state.get("commerce")})]}

    builder = StateGraph(ShoppingState)
    builder.add_node("extract_requirements", extract_requirements)
    builder.add_node("merge_requirements", merge)
    builder.add_node("research_products", research_products)
    builder.add_node("respond_or_clarify", respond)
    builder.add_edge(START, "extract_requirements")
    builder.add_edge("extract_requirements", "merge_requirements")
    builder.add_node("manage_watch",manage)
    builder.add_conditional_edges("merge_requirements", route, ["research_products","manage_watch"])
    builder.add_edge("manage_watch",END)
    builder.add_edge("research_products", "respond_or_clarify")
    builder.add_edge("respond_or_clarify", END)
    return builder.compile(checkpointer=checkpointer, name="shopping_conversation")
